import pytest

from gaussia_search.pipeline import Config, run

from .synth import make_lc


def test_clean_transit_raises_no_flags():
    doc = run([make_lc(period=3.3, depth=2e-3)], Config())
    best = doc["peaks"][0]
    assert best["flags"] == []
    assert best["vetting"]["odd_even_sigma"] < 3
    assert best["vetting"]["secondary_sigma"] < 3


def test_eclipsing_binary_with_unequal_eclipses_is_flagged():
    """A binary with 1% and 0.3% eclipses, half an orbit (2.1 d) apart.

    BLS may lock onto the true 4.2 d period (then the 0.3% eclipse sits at phase 0.5)
    or onto 2.1 d (then alternating dips differ in depth). Either way one of the two
    vetting metrics has to fire.
    """
    lc = make_lc(period=2.1, t0=0.7, duration=0.12, depth=1e-2, alt_depth=3e-3, noise=1e-3)
    best = run([lc], Config())["peaks"][0]
    if best["period_days"] == pytest.approx(2.1, rel=2e-3):
        assert "odd_even_mismatch" in best["flags"]
        assert best["vetting"]["odd_even_sigma"] > 10
    else:
        assert best["period_days"] == pytest.approx(4.2, rel=2e-3)
        assert "secondary_eclipse" in best["flags"]
        assert best["vetting"]["secondary_sigma"] > 10


def test_odd_even_fires_at_half_the_binary_period():
    """Force the 2.1 d fold (period_max below 4.2 d): alternating depths must be caught."""
    lc = make_lc(period=2.1, t0=0.7, duration=0.12, depth=1e-2, alt_depth=3e-3, noise=1e-3)
    best = run([lc], Config(period_max_days=3.0))["peaks"][0]
    assert best["period_days"] == pytest.approx(2.1, rel=2e-3)
    assert "odd_even_mismatch" in best["flags"]
    assert best["vetting"]["depth_odd"] != pytest.approx(best["vetting"]["depth_even"], rel=0.5)


def test_eclipsing_binary_with_secondary_flags_secondary():
    """A 1% primary and a 0.4% secondary eclipse at phase 0.5 of a 4.4 d orbit."""
    lc = make_lc(period=4.4, t0=1.0, duration=0.15, depth=1e-2, secondary_depth=4e-3)
    best = run([lc], Config())["peaks"][0]
    assert best["period_days"] == pytest.approx(4.4, rel=2e-3)
    assert "secondary_eclipse" in best["flags"]
    assert best["vetting"]["secondary_depth"] == pytest.approx(4e-3, rel=0.3)


def test_single_deep_event_is_flagged():
    """One 0.6% dip (a lone event or a systematic) in otherwise flat data."""
    from .synth import box_dips

    lc = make_lc(depth=0.0)
    lc.flux = lc.flux - 1000.0 * box_dips(lc.time, 1000.0, 13.4, 0.12, 6e-3)
    best = run([lc], Config())["peaks"][0]
    assert "single_transit" in best["flags"]
    assert best["vetting"]["max_transit_fraction"] > 0.8


def test_periodic_transit_is_not_single():
    best = run([make_lc(period=3.3, depth=2e-3)], Config())["peaks"][0]
    assert "single_transit" not in best["flags"]
    assert best["vetting"]["max_transit_fraction"] < 0.4


def test_sde_separates_signal_from_noise():
    sig = run([make_lc(period=3.3, depth=2e-3)], Config())["peaks"][0]["sde"]
    noise = run([make_lc(depth=0.0)], Config())["peaks"][0]["sde"]
    assert sig > 10
    assert noise < sig / 2


def test_sde_formula():
    import numpy as np

    from gaussia_search.pipeline import sde

    p = np.array([1.0, 2.0, 3.0, 10.0])
    mean, std = p.mean(), p.std()
    assert sde(p) == pytest.approx((10.0 - mean) / std, rel=1e-12)
