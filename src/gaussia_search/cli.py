"""Command line interface: ``gaussia-search file|hash``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

from . import __version__, cache
from .canonical import HASH_FIELD, pretty_json, result_hash
from .lightcurve import InputError, read_any, read_spoc_fits
from .mast import FetchError, download, list_products, parse_sectors
from .pipeline import Config, SearchError, default_workers, run
from .progress import Progress

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_USAGE = 2
EXIT_DATA = 3


def _add_search_options(p: argparse.ArgumentParser) -> None:
    d = Config()
    p.add_argument("--json", metavar="OUT", help="write the result JSON here (default: stdout)")
    p.add_argument("--top", type=int, default=d.top_n, help=f"peaks to return (default {d.top_n})")
    p.add_argument(
        "--period-min",
        type=float,
        default=d.period_min_days,
        help=f"shortest period in days (default {d.period_min_days})",
    )
    p.add_argument(
        "--period-max",
        type=float,
        default=d.period_max_days,
        help=f"longest period in days, also capped at baseline/2 (default {d.period_max_days})",
    )
    p.add_argument(
        "--window",
        type=float,
        default=d.detrend_window_days,
        help=f"detrend window in days (default {d.detrend_window_days})",
    )
    p.add_argument(
        "--progress",
        choices=["text", "jsonl", "none"],
        default="text",
        help="stderr progress: short text (default), JSON Lines for a node, or none",
    )
    p.add_argument(
        "--detrend",
        choices=["sliding_median", "biweight"],
        default=d.detrend,
        help=f"detrend filter (default {d.detrend})",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=default_workers(),
        help="threads for the BLS period grid; does not change the result (default: CPUs, max 16)",
    )


def _config(a: argparse.Namespace) -> Config:
    return Config(
        top_n=a.top,
        period_min_days=a.period_min,
        period_max_days=a.period_max,
        detrend_window_days=a.window,
        detrend=a.detrend,
    )


def _summary(doc: dict) -> str:
    lines = [
        f"points {doc['data']['n_points']}  baseline {doc['data']['baseline_days']:.2f} d  "
        f"noise {doc['data']['noise_ppm']:.0f} ppm  periods searched {doc['grid']['n_periods']}"
    ]
    for p in doc["peaks"]:
        lines.append(
            f"#{p['rank']}  P={p['period_days']:.5f} d  t0={p['t0']:.4f}  "
            f"dur={p['duration_days'] * 24:.2f} h  depth={p['depth_ppm']:.0f} ppm  "
            f"SNR={p['snr']:.1f}  SDE={p['sde']:.1f}  transits={p['n_transits']}"
            + (f"  flags={','.join(p['flags'])}" if p["flags"] else "")
        )
    lines.append(doc[HASH_FIELD])
    return "\n".join(lines)


def _emit(doc: dict, out: str | None, progress: Progress) -> None:
    text = pretty_json(doc)
    if out:
        with open(out, "w", encoding="ascii") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    progress("result", result_hash=doc[HASH_FIELD], out=out)
    if progress.mode == "text":
        print(_summary(doc), file=progress.stream)


def _check_workers(a: argparse.Namespace) -> None:
    if a.workers < 1:
        raise InputError("--workers must be at least 1")


def cmd_file(a: argparse.Namespace) -> int:
    _check_workers(a)
    cfg = _config(a)
    lcs = [read_any(p) for p in a.paths]
    _emit(run(lcs, cfg, workers=a.workers, progress=a.progress), a.json, a.progress)
    return EXIT_OK


def fetch_tic(
    tic: int,
    sectors: list[int] | None,
    cache_root: str,
    offline: bool = False,
    progress: Progress | None = None,
) -> list[str]:
    """Return local paths of the SPOC 2-min light curves of ``tic`` (all sectors if None).

    When sectors are given and all of them are already cached, MAST is not contacted.
    Otherwise the product list is fetched and only missing files are downloaded.
    """
    progress = progress or Progress("none")
    dest = cache.mast_dir(cache_root)
    if sectors is not None:
        hits = {s: cache.cached_sector(cache_root, tic, s) for s in sectors}
        if all(hits.values()):
            for s in sectors:
                progress("fetch", sector=s, obs_id=hits[s], status="cached")
            return [os.path.join(dest, f"{hits[s]}_lc.fits") for s in sectors]
        if offline:
            missing = [s for s, h in hits.items() if not h]
            raise FetchError(f"--offline: sector(s) {missing} of TIC {tic} are not cached")
    elif offline:
        raise FetchError("--offline needs --sectors (the sector list comes from MAST)")
    available = list_products(tic)
    if not available:
        raise FetchError(f"MAST lists no SPOC 2-minute light curves for TIC {tic}")
    if sectors is None:
        sectors = sorted(available)
    missing = [s for s in sectors if s not in available]
    if missing:
        raise FetchError(
            f"TIC {tic} has no SPOC 2-minute light curve in sector(s) {missing}; "
            f"available: {sorted(available)}"
        )
    paths = []
    for s in sectors:
        hit = cache.cached_path(cache_root, available[s])
        if hit:
            progress("fetch", sector=s, obs_id=available[s], status="cached")
            paths.append(hit)
        else:
            progress("fetch", sector=s, obs_id=available[s], status="downloading")
            paths.append(download(available[s], dest))
    return paths


def cmd_tic(a: argparse.Namespace) -> int:
    _check_workers(a)
    cfg = _config(a)
    if a.tic <= 0:
        raise InputError("TIC ID must be a positive integer")
    sectors = parse_sectors(a.sectors) if a.sectors else None
    if a.no_cache:
        with tempfile.TemporaryDirectory(prefix="gaussia-search-") as tmp:
            paths = fetch_tic(a.tic, sectors, tmp, progress=a.progress)
            lcs = [read_spoc_fits(p) for p in paths]
    else:
        root = a.cache_dir or cache.default_dir()
        paths = fetch_tic(a.tic, sectors, root, offline=a.offline, progress=a.progress)
        lcs = [read_spoc_fits(p) for p in paths]
    for lc in lcs:
        if lc.source["tic"] != a.tic:
            raise InputError(f"{lc.source['name']}: header TICID {lc.source['tic']} != {a.tic}")
    target = {
        "tic": a.tic,
        "sectors_requested": sectors,
        "product": "TESS SPOC 2-min PDCSAP_FLUX",
    }
    doc = run(lcs, cfg, target=target, workers=a.workers, progress=a.progress)
    _emit(doc, a.json, a.progress)
    return EXIT_OK


def cmd_hash(a: argparse.Namespace) -> int:
    try:
        with open(a.result, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {a.result}: {e}", file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(doc, dict):
        print("error: result must be a JSON object", file=sys.stderr)
        return EXIT_USAGE
    h = result_hash(doc)
    print(h)
    stored = doc.get(HASH_FIELD)
    if stored is None:
        print("note: file has no result_hash field", file=sys.stderr)
        return EXIT_OK
    if stored != h:
        print(f"MISMATCH: file says {stored}", file=sys.stderr)
        return EXIT_MISMATCH
    print("ok: matches result_hash in file", file=sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gaussia-search",
        description="Deterministic BLS transit search over TESS light curves (Gaussia node step).",
    )
    p.add_argument("--version", action="version", version=f"gaussia-search {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser(
        "file", help="search local SPOC FITS or CSV light curves (several = stitched)"
    )
    pf.add_argument("paths", nargs="+", metavar="path")
    _add_search_options(pf)
    pf.set_defaults(func=cmd_file)

    pt = sub.add_parser("tic", help="fetch a TIC's SPOC 2-min light curves from MAST and search")
    pt.add_argument("tic", type=int)
    pt.add_argument(
        "--sectors", help="sectors to use, e.g. 61-65 or 2,5,8 (default: all available)"
    )
    pt.add_argument("--cache-dir", help="download cache (default: ~/.cache/gaussia-search)")
    pt.add_argument(
        "--offline", action="store_true", help="use cached files only, never contact MAST"
    )
    pt.add_argument("--no-cache", action="store_true", help="download to a temp dir, keep nothing")
    _add_search_options(pt)
    pt.set_defaults(func=cmd_tic)

    ph = sub.add_parser("hash", help="recompute and check the result_hash of a result JSON")
    ph.add_argument("result")
    ph.set_defaults(func=cmd_hash)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    a.progress = Progress(getattr(a, "progress", "text"))
    try:
        return a.func(a)
    except InputError as e:
        code, msg = EXIT_USAGE, str(e)
    except (FetchError, SearchError) as e:
        code, msg = EXIT_DATA, str(e)
    if a.progress.mode == "none":
        print(f"error: {msg}", file=sys.stderr)
    else:
        a.progress("error", message=msg, exit_code=code)
    return code


if __name__ == "__main__":
    sys.exit(main())
