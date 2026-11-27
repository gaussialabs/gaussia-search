"""Detrending filters. Each returns a trend with the same shape as ``flux``."""

from __future__ import annotations

import numpy as np


def sliding_median(time: np.ndarray, flux: np.ndarray, window: float) -> np.ndarray:
    """Centered running median over a time window (not a cadence count).

    For each point i the trend is the median of every flux value with
    ``|t_j - t_i| <= window / 2``. Gaps simply leave fewer points in the window.
    ``time`` must be sorted.
    """
    half = window / 2.0
    lo = np.searchsorted(time, time - half, side="left")
    hi = np.searchsorted(time, time + half, side="right")
    trend = np.empty_like(flux)
    for i in range(time.size):
        trend[i] = np.median(flux[lo[i] : hi[i]])
    return trend


BIWEIGHT_C = 5.0
BIWEIGHT_MAX_ITER = 10
BIWEIGHT_TOL = 1e-10


def _biweight_location(x: np.ndarray, c: float) -> float:
    """Tukey biweight location, starting from the median, at most 10 iterations.

    Each step: u = (x - loc) / (c * MAD); weights (1 - u^2)^2 for |u| < 1, else 0;
    loc = weighted mean. Stops when loc moves by less than 1e-10 (relative flux).
    """
    loc = np.median(x)
    mad = np.median(np.abs(x - loc))
    if mad == 0:
        return float(loc)
    for _ in range(BIWEIGHT_MAX_ITER):
        u = (x - loc) / (c * mad)
        w = np.where(np.abs(u) < 1.0, (1.0 - u * u) ** 2, 0.0)
        new = float(np.dot(w, x) / w.sum())
        if abs(new - loc) < BIWEIGHT_TOL:
            return new
        loc = new
    return float(loc)


def sliding_biweight(
    time: np.ndarray, flux: np.ndarray, window: float, c: float = BIWEIGHT_C
) -> np.ndarray:
    """Centered running Tukey biweight location over a time window.

    Same window rule as :func:`sliding_median`. The biweight gives zero weight to
    points far from the local level, so a transit dip pulls the trend down less than
    it pulls a median, and the fitted depth is less biased.
    """
    half = window / 2.0
    lo = np.searchsorted(time, time - half, side="left")
    hi = np.searchsorted(time, time + half, side="right")
    trend = np.empty_like(flux)
    for i in range(time.size):
        trend[i] = _biweight_location(flux[lo[i] : hi[i]], c)
    return trend
