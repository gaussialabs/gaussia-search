import numpy as np
import pytest

from gaussia_search.detrend import sliding_biweight, sliding_median
from gaussia_search.pipeline import Config, run

from .synth import make_lc


def flat(seed=3, n=4000, noise=1e-3):
    rng = np.random.default_rng(seed)
    t = np.arange(n) * (2.0 / 1440.0)
    return t, 1.0 + noise * rng.standard_normal(n)


def test_biweight_matches_median_on_clean_noise():
    t, f = flat()
    m = sliding_median(t, f, 1.0)
    b = sliding_biweight(t, f, 1.0)
    assert np.max(np.abs(m - b)) < 3e-4


def test_biweight_ignores_a_bright_excursion_better_than_median():
    t, f = flat()
    burst = (t > 2.0) & (t < 2.15)  # 3.6 h at +1%
    f = f.copy()
    f[burst] += 1e-2
    near = (t > 1.75) & (t < 1.95)  # just outside, inside the 1-day window
    m_err = np.max(np.abs(sliding_median(t, f, 1.0)[near] - 1.0))
    b_err = np.max(np.abs(sliding_biweight(t, f, 1.0)[near] - 1.0))
    assert b_err < m_err / 2


def test_biweight_trend_follows_slow_variability():
    t, f = flat(noise=5e-4)
    f = f + 3e-3 * np.sin(2 * np.pi * t / 4.0)
    b = sliding_biweight(t, f, 1.0)
    mid = (t > 0.6) & (t < t[-1] - 0.6)
    assert np.std((f / b)[mid]) < 6e-4


def test_search_with_biweight_recovers_transit():
    doc = run([make_lc(period=3.3, depth=2e-3)], Config(detrend="biweight"))
    assert doc["config"]["detrend"] == "biweight"
    assert doc["config"]["biweight_c"] == 5.0
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.3, rel=2e-3)


def test_unknown_detrend_is_rejected():
    from gaussia_search.pipeline import SearchError

    with pytest.raises(SearchError):
        run([make_lc()], Config(detrend="spline"))
