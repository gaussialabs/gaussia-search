"""The search pipeline: quality mask, normalize, detrend, clip, iterative BLS, vetting.

Every step is listed in SPEC.md with its exact parameters. Nothing here reads a
clock, a random number generator or the environment, so the same input and the
same pinned library versions give the same numbers.
"""

from __future__ import annotations

import math
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

import numpy as np

from . import __version__
from .canonical import seal
from .detrend import BIWEIGHT_C, sliding_biweight, sliding_median
from .lightcurve import InputError, LightCurve
from .progress import nan_to_none

SCHEMA = "gaussia-search/result/v1"

# Robust sigma from the median absolute deviation, for Gaussian noise.
MAD_TO_SIGMA = 1.4826

# Default box durations in days (1 h to 6 h).
DEFAULT_DURATIONS = (0.04, 0.06, 0.08, 0.10, 0.125, 0.15, 0.20, 0.25)


@dataclass(frozen=True)
class Config:
    quality_mask: str = "nonzero"  # drop every cadence whose QUALITY flag is not 0
    detrend: str = "sliding_median"  # or "biweight"
    detrend_window_days: float = 1.0
    clip_upper_sigma: float = 4.0  # drop upward outliers (flares, cosmic rays) only
    period_min_days: float = 0.5
    period_max_days: float = 20.0  # also capped at half the baseline (>= 2 transits)
    durations_days: tuple[float, ...] = DEFAULT_DURATIONS
    period_oversample: float = 3.0
    bls_objective: str = "likelihood"
    bls_method: str = "fast"
    bls_bin_oversample: int = 10
    top_n: int = 3
    mask_width_factor: float = 2.0  # mask +-(factor/2)*duration around each found transit
    max_periods: int = 2_000_000
    min_points: int = 500
    vet_sigma: float = 3.0
    single_event_fraction: float = 0.8

    def __post_init__(self) -> None:
        def finite_pos(name: str) -> None:
            v = getattr(self, name)
            if not (isinstance(v, (int, float)) and math.isfinite(v) and v > 0):
                raise InputError(f"{name} must be a finite number > 0, got {v!r}")

        for name in (
            "detrend_window_days",
            "clip_upper_sigma",
            "period_min_days",
            "period_max_days",
            "period_oversample",
            "mask_width_factor",
            "vet_sigma",
        ):
            finite_pos(name)
        if self.period_max_days <= self.period_min_days:
            raise InputError("period_max_days must be larger than period_min_days")
        if not self.durations_days or not all(
            math.isfinite(d) and d > 0 for d in self.durations_days
        ):
            raise InputError("durations_days must be a non-empty list of numbers > 0")
        for name in ("top_n", "bls_bin_oversample", "max_periods", "min_points"):
            if int(getattr(self, name)) < 1:
                raise InputError(f"{name} must be at least 1")
        if not 0 < self.single_event_fraction <= 1:
            raise InputError("single_event_fraction must be in (0, 1]")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["durations_days"] = [float(x) for x in self.durations_days]
        if self.detrend == "biweight":
            d["biweight_c"] = BIWEIGHT_C
        return d


class SearchError(RuntimeError):
    """The search cannot run on this input with this configuration."""


def tool_versions() -> dict:
    import astropy

    return {
        "gaussia_search": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "astropy": astropy.__version__,
    }


def robust_sigma(x: np.ndarray) -> float:
    med = np.median(x)
    return float(MAD_TO_SIGMA * np.median(np.abs(x - med)))


def prepare(lc: LightCurve, cfg: Config) -> tuple[np.ndarray, np.ndarray, dict]:
    """Quality-mask, normalize, detrend and clip one segment."""
    n_in = int(lc.time.size)
    good = np.isfinite(lc.time) & np.isfinite(lc.flux)
    if cfg.quality_mask == "nonzero":
        good &= lc.quality == 0
    t = lc.time[good]
    f = lc.flux[good]
    order = np.argsort(t, kind="stable")
    t, f = t[order], f[order]
    n_q = int(t.size)
    stats = {"n_input": n_in, "n_after_quality": n_q, "n_used": 0}
    if n_q == 0:
        return t, f, stats
    med = np.median(f)
    if not med > 0:
        raise InputError(f"{lc.source['name']}: median flux is not positive")
    f = f / med
    if cfg.detrend == "sliding_median":
        trend = sliding_median(t, f, cfg.detrend_window_days)
    elif cfg.detrend == "biweight":
        trend = sliding_biweight(t, f, cfg.detrend_window_days, BIWEIGHT_C)
    else:
        raise SearchError(f"unknown detrend method {cfg.detrend!r}")
    r = f / trend
    sig = robust_sigma(r)
    keep = r <= 1.0 + cfg.clip_upper_sigma * sig if sig > 0 else np.ones(r.size, dtype=bool)
    t, r = t[keep], r[keep]
    stats["n_used"] = int(t.size)
    return t, r, stats


def period_grid(baseline: float, cfg: Config) -> np.ndarray:
    """Log-uniform period grid.

    Adjacent periods differ by a factor ``exp(step)`` with
    ``step = min(durations) / (oversample * baseline)``, so over the full baseline
    a transit drifts by at most ``min(durations) / oversample`` between grid points.
    Built with Python's ``math.exp`` element by element (not numpy's vectorized exp)
    so the grid does not depend on which SIMD code path numpy picks on a CPU.
    """
    pmin = cfg.period_min_days
    pmax = min(cfg.period_max_days, baseline / 2.0)
    if pmax <= pmin:
        raise SearchError(
            f"baseline {baseline:.2f} d is too short: need period_max ({pmax:.2f} d) "
            f"> period_min ({pmin:.2f} d)"
        )
    if max(cfg.durations_days) >= pmin:
        raise SearchError("the longest duration must be shorter than period_min_days")
    step = min(cfg.durations_days) / (cfg.period_oversample * baseline)
    n = int(math.floor(math.log(pmax / pmin) / step)) + 1
    if n > cfg.max_periods:
        raise SearchError(
            f"period grid would have {n} periods (limit {cfg.max_periods}); the baseline "
            f"({baseline:.1f} d) is too long. Search fewer or contiguous sectors."
        )
    return np.array([pmin * math.exp(k * step) for k in range(n)], dtype=np.float64)


def _pair(v) -> tuple[float, float]:
    return float(v[0]), float(v[1])


def sde(power: np.ndarray) -> float:
    """Signal detection efficiency: (max - mean) / std of the periodogram.

    Sums use ``math.fsum`` (exactly rounded), so the value does not depend on how
    numpy vectorizes a reduction on a given CPU. std is the population std (ddof 0).
    """
    p = [float(x) for x in power]
    n = len(p)
    mean = math.fsum(p) / n
    var = math.fsum((x - mean) ** 2 for x in p) / n
    return (max(p) - mean) / math.sqrt(var) if var > 0 else float("nan")


def _sigma(depth: float, err: float) -> float:
    return depth / err if err > 0 and math.isfinite(err) else float("nan")


def default_workers() -> int:
    return max(1, min(os.cpu_count() or 1, 16))


def bls_power(bls, periods: np.ndarray, durations: np.ndarray, cfg: Config, workers: int):
    """BLS power over the period grid, split into contiguous chunks across threads.

    astropy's BLS core releases the GIL, and each period is computed independently of
    every other period, so the chunks merged back in grid order are bit-identical to a
    single call over the full grid (tested). ``workers`` is not part of the result.
    """
    kw = {
        "objective": cfg.bls_objective,
        "method": cfg.bls_method,
        "oversample": cfg.bls_bin_oversample,
    }
    if workers <= 1 or periods.size < 4 * workers:
        r = bls.power(periods, durations, **kw)
        return r.power, r.period, r.duration, r.transit_time, r.depth, r.depth_err
    chunks = np.array_split(periods, workers * 4)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        parts = list(ex.map(lambda p: bls.power(p, durations, **kw), chunks))
    return tuple(
        np.concatenate([getattr(r, k) for r in parts])
        for k in ("power", "period", "duration", "transit_time", "depth", "depth_err")
    )


def _quiet(event: str, **fields) -> None:
    return None


def search_arrays(
    t: np.ndarray, y: np.ndarray, cfg: Config, workers: int = 1, progress=_quiet
) -> tuple[list[dict], dict]:
    """Iterative BLS: find the best peak, mask its transits, search again, top_n times."""
    from astropy.timeseries import BoxLeastSquares

    baseline = float(t[-1] - t[0])
    periods = period_grid(baseline, cfg)
    durations = np.array(cfg.durations_days, dtype=np.float64)
    sigma = robust_sigma(y)
    if not sigma > 0:
        raise SearchError("flux has zero scatter after detrending")
    grid = {
        "n_periods": int(periods.size),
        "period_min_days": float(periods[0]),
        "period_max_days": float(periods[-1]),
        "log_step": float(math.log(periods[1] / periods[0])) if periods.size > 1 else 0.0,
    }
    progress(
        "grid",
        n_points=int(t.size),
        n_periods=grid["n_periods"],
        period_min_days=grid["period_min_days"],
        period_max_days=grid["period_max_days"],
    )
    peaks: list[dict] = []
    active = np.ones(t.size, dtype=bool)
    for rank in range(1, cfg.top_n + 1):
        tt, yy = t[active], y[active]
        if tt.size < cfg.min_points:
            break
        dy = np.full(tt.size, sigma)
        bls = BoxLeastSquares(tt, yy, dy)
        power, r_period, r_duration, r_t0, r_depth, r_depth_err = bls_power(
            bls, periods, durations, cfg, workers
        )
        i = int(np.argmax(power))
        period = float(r_period[i])
        duration = float(r_duration[i])
        t0 = float(r_t0[i])
        stats = bls.compute_stats(period, duration, t0)
        # Report the first transit epoch at or after the start of the data.
        t0 = t0 + period * math.ceil((float(t[0]) - t0) / period)
        depth, depth_err = float(r_depth[i]), float(r_depth_err[i])
        d_odd, e_odd = _pair(stats["depth_odd"])
        d_even, e_even = _pair(stats["depth_even"])
        d_sec, e_sec = _pair(stats["depth_phased"])
        oe_err = math.hypot(e_odd, e_even)
        oe_sigma = abs(d_odd - d_even) / oe_err if oe_err > 0 else float("nan")
        sec_sigma = _sigma(d_sec, e_sec)
        flags = []
        if math.isfinite(oe_sigma) and oe_sigma > cfg.vet_sigma:
            flags.append("odd_even_mismatch")
        if math.isfinite(sec_sigma) and sec_sigma > cfg.vet_sigma:
            flags.append("secondary_eclipse")
        counts = np.asarray(stats["per_transit_count"])
        ll = [float(x) for x in stats["per_transit_log_likelihood"]]
        ll_pos = math.fsum(x for x in ll if x > 0)
        max_frac = max(ll) / ll_pos if ll_pos > 0 else float("nan")
        n_transits = int(np.count_nonzero(counts > 0))
        if n_transits < 2 or (math.isfinite(max_frac) and max_frac > cfg.single_event_fraction):
            flags.append("single_transit")
        peaks.append(
            {
                "rank": rank,
                "period_days": period,
                "t0": t0,
                "duration_days": duration,
                "depth": depth,
                "depth_err": depth_err,
                "depth_ppm": depth * 1e6,
                "snr": _sigma(depth, depth_err),
                "power": float(power[i]),
                "sde": sde(power),
                "n_transits": n_transits,
                "n_in_transit": int(counts.sum()),
                "vetting": {
                    "depth_odd": d_odd,
                    "depth_odd_err": e_odd,
                    "depth_even": d_even,
                    "depth_even_err": e_even,
                    "odd_even_sigma": oe_sigma,
                    "secondary_depth": d_sec,
                    "secondary_depth_err": e_sec,
                    "secondary_sigma": sec_sigma,
                    "max_transit_fraction": max_frac,
                },
                "flags": flags,
            }
        )
        p = peaks[-1]
        progress(
            "peak",
            rank=rank,
            period_days=period,
            t0=t0,
            depth_ppm=p["depth_ppm"],
            snr=nan_to_none(p["snr"]),
            sde=nan_to_none(p["sde"]),
            flags=flags,
        )
        width = cfg.mask_width_factor * duration
        active &= ~bls.transit_mask(t, period, width, t0)
    return peaks, {"grid": grid, "noise_ppm": sigma * 1e6}


def run(
    lcs: list[LightCurve],
    cfg: Config,
    target: dict | None = None,
    workers: int = 1,
    progress=_quiet,
) -> dict:
    """Search one or more segments (e.g. TESS sectors) together.

    Each segment is masked, normalized, detrended and clipped on its own, so flux
    offsets between sectors and trends near sector edges do not leak across. The
    cleaned segments are then merged into one time series for the BLS search.
    The result does not depend on the order the segments are given in.
    """
    if not lcs:
        raise InputError("no light curves to search")
    hashes = [lc.source["sha256"] for lc in lcs]
    if len(set(hashes)) != len(hashes):
        raise InputError("the same file was given more than once")
    ts, ys, segs = [], [], []
    for lc in lcs:
        t, y, st = prepare(lc, cfg)
        ts.append(t)
        ys.append(y)
        segs.append({**lc.source, **st})
        progress("segment", name=lc.source["name"], sector=lc.source.get("sector"), **st)
    t = np.concatenate(ts)
    y = np.concatenate(ys)
    order = np.lexsort((y, t))  # by time, ties by flux: independent of input order
    t, y = t[order], y[order]
    if t.size < cfg.min_points:
        raise SearchError(f"only {t.size} usable points (need {cfg.min_points})")
    peaks, info = search_arrays(t, y, cfg, workers=workers, progress=progress)
    sectors = sorted({s["sector"] for s in segs if s.get("sector") is not None})
    doc = {
        "schema": SCHEMA,
        "tool": tool_versions(),
        "target": target,
        "inputs": sorted(segs, key=lambda s: (s["sha256"], s["name"])),
        "config": cfg.to_dict(),
        "data": {
            "n_segments": len(segs),
            "n_points": int(t.size),
            "time_start": float(t[0]),
            "time_end": float(t[-1]),
            "baseline_days": float(t[-1] - t[0]),
            "noise_ppm": info["noise_ppm"],
            "sectors": sectors,
        },
        "grid": info["grid"],
        "peaks": peaks,
    }
    return seal(doc)
