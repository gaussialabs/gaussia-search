"""Progress events on stderr: short text lines for people, or JSON Lines for a node.

With ``--progress jsonl`` every event is one JSON object per line on stderr, e.g.

    {"elapsed_s": 0.412, "event": "fetch", "obs_id": "...", "sector": 61, "status": "cached"}

Events: ``fetch`` (sector, obs_id, status = cached | downloading), ``segment`` (name, sector,
n_input, n_after_quality, n_used), ``grid`` (n_points, n_periods, period_min_days,
period_max_days), ``peak`` (rank, period_days, t0, depth_ppm, snr, sde, flags),
``result`` (result_hash, out), ``error`` (message, exit_code). Progress is not part of
the result and not hashed; ``elapsed_s`` is wall time since start.
"""

from __future__ import annotations

import json
import math
import sys
import time
from typing import TextIO


class Progress:
    def __init__(self, mode: str = "text", stream: TextIO | None = None):
        if mode not in ("text", "jsonl", "none"):
            raise ValueError(f"unknown progress mode {mode!r}")
        self.mode = mode
        self.stream = stream if stream is not None else sys.stderr
        self.t0 = time.monotonic()

    def __call__(self, event: str, **fields) -> None:
        if self.mode == "none":
            return
        if self.mode == "jsonl":
            rec = {"event": event, "elapsed_s": round(time.monotonic() - self.t0, 3), **fields}
            self.stream.write(json.dumps(rec, sort_keys=True, allow_nan=False, default=str) + "\n")
            self.stream.flush()
            return
        line = self._text(event, fields)
        if line:
            print(line, file=self.stream)

    @staticmethod
    def _text(event: str, f: dict) -> str | None:
        if event == "fetch":
            return f"sector {f['sector']}: {f['status']} {f['obs_id']}"
        if event == "error":
            return f"error: {f['message']}"
        return None  # the text summary is printed once at the end instead


def nan_to_none(x):
    """JSON Lines cannot hold NaN; progress events report it as null."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x
