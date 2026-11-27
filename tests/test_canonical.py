import hashlib
import json
import math
import os

import numpy as np
import pytest

from gaussia_search.canonical import (
    canonical_json,
    format_float,
    pretty_json,
    result_hash,
    seal,
)

HERE = os.path.join(os.path.dirname(__file__), "vectors")


def load_cases():
    with open(os.path.join(HERE, "canonical.json"), encoding="ascii") as f:
        return json.load(f)


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c["canonical"][:30])
def test_canonical_vectors(case):
    obj = eval(case["input_python_repr"], {"nan": math.nan, "inf": math.inf})  # noqa: S307
    c = canonical_json(obj)
    assert c == case["canonical"]
    assert hashlib.sha256(c.encode("ascii")).hexdigest() == case["sha256"]


def test_float_rules():
    assert format_float(1.0) == "1.0000000e+00"
    assert format_float(-0.0) == "0.0000000e+00"
    assert format_float(2.25311361) == "2.2531136e+00"
    assert format_float(1e-300) == "1.0000000e-300"
    assert format_float(math.nan) == "null"


def test_keys_sorted_and_compact():
    assert canonical_json({"b": [1, 2], "a": {"d": None, "c": True}}) == (
        '{"a":{"c":true,"d":null},"b":[1,2]}'
    )


def test_numpy_scalars_encode_like_python():
    assert canonical_json({"x": np.float64(0.5), "n": np.int64(3)}) == canonical_json(
        {"x": 0.5, "n": 3}
    )


def test_non_string_keys_rejected():
    with pytest.raises(TypeError):
        canonical_json({1: 2})


def test_pretty_round_trip_keeps_hash():
    doc = seal({"period": 2.253113612345, "depth": 1.234e-4, "n": 7, "flags": []})
    again = json.loads(pretty_json(doc))
    assert result_hash(again) == doc["result_hash"]


def test_hash_ignores_its_own_field():
    doc = {"a": 1.5}
    assert result_hash(doc) == result_hash({**doc, "result_hash": "sha256:whatever"})
