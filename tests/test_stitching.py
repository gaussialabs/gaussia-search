import json

import pytest

from gaussia_search.canonical import pretty_json
from gaussia_search.cli import main
from gaussia_search.lightcurve import InputError
from gaussia_search.pipeline import Config, run

from .synth import make_lc


def two_sectors(**kw):
    # Two 25-day "sectors" with a 30-day gap and very different flux levels.
    a = make_lc(seed=1, days=25.0, start=0.0, cadence_min=6.0, name="s1", **kw)
    b = make_lc(seed=2, days=25.0, start=55.0, cadence_min=6.0, name="s2", **kw)
    b.flux = b.flux * 3.7
    a.source = {**a.source, "sha256": "a" * 64, "sector": 1}
    b.source = {**b.source, "sha256": "b" * 64, "sector": 2}
    return a, b


def test_two_sectors_are_stitched_and_recovered():
    a, b = two_sectors(period=4.1, t0=2.0, duration=0.1, depth=1.2e-3)
    doc = run([a, b], Config())
    best = doc["peaks"][0]
    assert doc["data"]["n_segments"] == 2
    assert doc["data"]["sectors"] == [1, 2]
    assert doc["data"]["baseline_days"] > 75
    assert best["period_days"] == pytest.approx(4.1, rel=5e-4)
    assert best["depth"] == pytest.approx(1.2e-3, rel=0.25)


def test_stitched_period_is_more_precise():
    a, b = two_sectors(period=4.1, t0=2.0, duration=0.1, depth=1.2e-3)
    one = run([a], Config())["peaks"][0]["period_days"]
    both = run([a, b], Config())["peaks"][0]["period_days"]
    assert one == pytest.approx(4.1, rel=3e-3)
    assert both == pytest.approx(4.1, rel=3e-4)


def test_order_of_segments_does_not_change_result():
    a, b = two_sectors()
    assert pretty_json(run([a, b], Config())) == pretty_json(run([b, a], Config()))


def test_same_file_twice_is_rejected():
    a, _ = two_sectors()
    with pytest.raises(InputError):
        run([a, a], Config())


def test_cli_accepts_several_files(tmp_path):
    paths = []
    for i, start in enumerate((0.0, 40.0)):
        lc = make_lc(seed=10 + i, days=20.0, start=start, cadence_min=10.0)
        p = tmp_path / f"s{i}.csv"
        rows = ["time,flux"] + [f"{t:.6f},{f:.5f}" for t, f in zip(lc.time, lc.flux, strict=True)]
        p.write_text("\n".join(rows) + "\n")
        paths.append(str(p))
    out = tmp_path / "r.json"
    assert main(["file", *paths, "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert [i["name"] for i in sorted(doc["inputs"], key=lambda x: x["name"])] == [
        "s0.csv",
        "s1.csv",
    ]
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.3, rel=1e-3)
