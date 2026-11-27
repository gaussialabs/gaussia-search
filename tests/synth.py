"""Synthetic light curves for offline tests. Seeded, so every run is the same."""

from __future__ import annotations

import hashlib

import numpy as np

from gaussia_search.lightcurve import LightCurve


def box_dips(t, period, t0, duration, depth):
    """Box-shaped dips of ``depth`` (relative) lasting ``duration`` days."""
    phase = np.mod(t - t0 + 0.5 * period, period) - 0.5 * period
    return np.where(np.abs(phase) < 0.5 * duration, depth, 0.0)


def make_lc(
    *,
    seed=0,
    days=27.0,
    cadence_min=2.0,
    noise=1e-3,
    period=3.3,
    t0=1.2,
    duration=0.1,
    depth=2e-3,
    secondary_depth=0.0,
    alt_depth=None,
    trend_amp=2e-3,
    trend_period=5.0,
    start=0.0,
    name="synthetic",
):
    """Return a LightCurve with an injected transit train.

    ``secondary_depth`` adds a second dip at phase 0.5. ``alt_depth`` makes every
    other primary dip this deep instead (an eclipsing binary seen at twice its period
    looks like this).
    """
    rng = np.random.default_rng(seed)
    t = start + np.arange(0.0, days, cadence_min / 1440.0)
    rel = 1.0 + noise * rng.standard_normal(t.size)
    rel += trend_amp * np.sin(2 * np.pi * t / trend_period)
    if alt_depth is None:
        rel -= box_dips(t, period, t0, duration, depth)
    else:
        rel -= box_dips(t, 2 * period, t0, duration, depth)
        rel -= box_dips(t, 2 * period, t0 + period, duration, alt_depth)
    if secondary_depth:
        rel -= box_dips(t, period, t0 + 0.5 * period, duration, secondary_depth)
    fake_sha = hashlib.sha256(f"{name}:{seed}:{start}".encode()).hexdigest()
    source = {
        "kind": "csv",
        "name": name,
        "sha256": fake_sha,
        "bytes": 0,
        "tic": None,
        "sector": None,
    }
    return LightCurve(
        time=t, flux=1000.0 * rel, quality=np.zeros(t.size, dtype=np.int64), source=source
    )
