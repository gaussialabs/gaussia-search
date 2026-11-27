import pytest

from gaussia_search.pipeline import Config, run

from .synth import make_lc


@pytest.mark.parametrize(
    "period,t0,duration,depth",
    [(3.3, 1.2, 0.1, 2e-3), (1.7, 0.4, 0.06, 1.5e-3), (6.25, 2.9, 0.15, 2.5e-3)],
)
def test_injected_transit_is_recovered(period, t0, duration, depth):
    lc = make_lc(period=period, t0=t0, duration=duration, depth=depth)
    doc = run([lc], Config())
    best = doc["peaks"][0]
    assert best["period_days"] == pytest.approx(period, rel=2e-3)
    # t0 is reported as the first epoch after the data start; compare modulo period.
    dt = (best["t0"] - t0) % period
    assert min(dt, period - dt) < 0.02
    assert best["depth"] == pytest.approx(depth, rel=0.25)
    assert best["duration_days"] == pytest.approx(duration, rel=0.6)
    assert best["snr"] > 10


def test_no_transit_gives_low_snr():
    lc = make_lc(depth=0.0)
    doc = run([lc], Config())
    assert doc["peaks"][0]["snr"] < 8


def test_two_planets_are_both_found():
    from .synth import box_dips

    lc = make_lc(period=3.3, t0=1.2, duration=0.1, depth=2e-3)
    lc.flux = lc.flux - 1000.0 * box_dips(lc.time, 7.9, 4.1, 0.14, 1.8e-3)
    doc = run([lc], Config())
    found = sorted(p["period_days"] for p in doc["peaks"][:2])
    assert found[0] == pytest.approx(3.3, rel=2e-3)
    assert found[1] == pytest.approx(7.9, rel=2e-3)


def test_quality_flags_are_masked():
    lc = make_lc()
    lc.quality[:1000] = 128
    lc.flux[:1000] = 0.0  # would wreck the search if not masked
    doc = run([lc], Config())
    assert doc["inputs"][0]["n_after_quality"] == lc.time.size - 1000
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.3, rel=2e-3)
