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
