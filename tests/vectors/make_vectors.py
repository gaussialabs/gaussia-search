"""Regenerate the test vectors. Run from the repo root:

    uv run python tests/vectors/make_vectors.py

- canonical.json: hand-picked values with their canonical JSON and sha256. These
  only depend on the canonical JSON rules, not on numpy or astropy.
- synthetic.csv: a fixed 20-day light curve (10-min cadence) with a 2.8 d transit.
  Written once; it is not rewritten if it exists, so its sha256 stays fixed.
- synthetic.expected.json: the full result of `gaussia-search file synthetic.csv`
  with this repo's pinned versions. Regenerate after any change that is meant to
  change results (new version, new fields), and say so in CHANGELOG.md.
"""

import hashlib
import json
import os

import numpy as np

from gaussia_search.canonical import canonical_json, pretty_json
from gaussia_search.lightcurve import read_any
from gaussia_search.pipeline import Config, run

HERE = os.path.dirname(os.path.abspath(__file__))

CANONICAL_CASES = [
    {"b": 1, "a": 2},
    {"pi": 3.141592653589793, "e": 2.718281828459045},
    [0.1, -0.0, 1e-9, 123456789.0, -2.5e-310],
    {"nan": float("nan"), "inf": float("inf"), "ninf": float("-inf")},
    {"s": 'Gaussía "quoted" \\ \n', "t": True, "f": False, "n": None},
    {"nested": {"z": [1, 2, {"y": 0.5}], "a": []}, "empty": {}},
    {"int_vs_float": [1, 1.0, 10, 10.0]},
]


def write_canonical():
    cases = []
    for obj in CANONICAL_CASES:
        c = canonical_json(obj)
        cases.append(
            {
                "input_python_repr": repr(obj),
                "canonical": c,
                "sha256": hashlib.sha256(c.encode("ascii")).hexdigest(),
            }
        )
    with open(os.path.join(HERE, "canonical.json"), "w", encoding="ascii") as f:
        json.dump(cases, f, indent=2, ensure_ascii=True)
        f.write("\n")


def write_csv(path):
    rng = np.random.default_rng(20261127)
    t = np.arange(0.0, 20.0, 10.0 / 1440.0)
    rel = 1.0 + 8e-4 * rng.standard_normal(t.size) + 1.5e-3 * np.sin(2 * np.pi * t / 6.0)
    phase = np.mod(t - 0.9 + 1.4, 2.8) - 1.4
    rel[np.abs(phase) < 0.06] -= 1.6e-3
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("time,flux,quality\n")
        for ti, fi in zip(t, rel, strict=True):
            f.write(f"{ti:.6f},{fi:.7f},0\n")


def main():
    write_canonical()
    csv_path = os.path.join(HERE, "synthetic.csv")
    if not os.path.exists(csv_path):
        write_csv(csv_path)
    doc = run([read_any(csv_path)], Config())
    with open(os.path.join(HERE, "synthetic.expected.json"), "w", encoding="ascii") as f:
        f.write(pretty_json(doc))
    print(doc["result_hash"])


if __name__ == "__main__":
    main()
