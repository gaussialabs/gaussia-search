import io
import json
import math
import os

from gaussia_search.cli import main
from gaussia_search.progress import Progress, nan_to_none

CSV = os.path.join(os.path.dirname(__file__), "vectors", "synthetic.csv")


def events(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_jsonl_stream_has_every_stage(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert main(["file", CSV, "--json", str(out), "--progress", "jsonl"]) == 0
    evs = events(capsys.readouterr().err)
    kinds = [e["event"] for e in evs]
    assert kinds == ["segment", "grid", "peak", "peak", "peak", "result"]
    assert all("elapsed_s" in e for e in evs)
    doc = json.loads(out.read_text())
    assert evs[-1]["result_hash"] == doc["result_hash"]
    # progress carries full precision; the result is rounded to 8 significant digits
    assert abs(evs[2]["period_days"] - doc["peaks"][0]["period_days"]) < 1e-6


def test_progress_does_not_change_result(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert main(["file", CSV, "--json", str(a), "--progress", "jsonl"]) == 0
    assert main(["file", CSV, "--json", str(b), "--progress", "none"]) == 0
    assert a.read_text() == b.read_text()


def test_error_event_carries_exit_code(capsys):
    assert main(["file", "/nonexistent.csv", "--progress", "jsonl"]) == 2
    (ev,) = events(capsys.readouterr().err)
    assert ev["event"] == "error" and ev["exit_code"] == 2


def test_none_mode_is_silent_on_success(tmp_path, capsys):
    assert main(["file", CSV, "--json", str(tmp_path / "r.json"), "--progress", "none"]) == 0
    assert capsys.readouterr().err == ""


def test_nan_becomes_null():
    buf = io.StringIO()
    Progress("jsonl", buf)("peak", snr=nan_to_none(math.nan))
    assert json.loads(buf.getvalue())["snr"] is None
