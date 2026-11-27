import json
import os

import pytest

from gaussia_search.canonical import pretty_json, result_hash
from gaussia_search.lightcurve import read_any
from gaussia_search.pipeline import Config, run, tool_versions

VEC = os.path.join(os.path.dirname(__file__), "vectors")
CSV = os.path.join(VEC, "synthetic.csv")


def test_same_input_same_bytes():
    a = pretty_json(run([read_any(CSV)], Config()))
    b = pretty_json(run([read_any(CSV)], Config()))
    assert a == b


def test_result_hash_matches_content():
    doc = run([read_any(CSV)], Config())
    assert doc["result_hash"] == result_hash(doc)
    assert doc["result_hash"].startswith("sha256:") and len(doc["result_hash"]) == 71


def test_any_change_changes_hash():
    doc = run([read_any(CSV)], Config())
    tampered = json.loads(pretty_json(doc))
    tampered["peaks"][0]["period_days"] += 1e-6
    assert result_hash(tampered) != doc["result_hash"]


def test_config_is_part_of_the_hash():
    a = run([read_any(CSV)], Config())
    b = run([read_any(CSV)], Config(top_n=2))
    assert a["result_hash"] != b["result_hash"]


def test_golden_vector():
    """Byte-identical output against the committed vector, with the pinned versions."""
    with open(os.path.join(VEC, "synthetic.expected.json"), encoding="ascii") as f:
        expected_text = f.read()
    expected = json.loads(expected_text)
    have = tool_versions()
    want = expected["tool"]
    for lib in ("numpy", "astropy", "python"):
        if have[lib] != want[lib]:
            pytest.skip(f"{lib} {have[lib]} != pinned {want[lib]}; run `uv sync --frozen`")
    assert have["gaussia_search"] == want["gaussia_search"], (
        "vector is from another release: run tests/vectors/make_vectors.py"
    )
    doc = run([read_any(CSV)], Config())
    assert pretty_json(doc) == expected_text
    assert doc["result_hash"] == expected["result_hash"]


@pytest.mark.parametrize("workers", [2, 3, 8])
def test_threads_do_not_change_result(workers):
    one = pretty_json(run([read_any(CSV)], Config(), workers=1))
    many = pretty_json(run([read_any(CSV)], Config(), workers=workers))
    assert one == many
