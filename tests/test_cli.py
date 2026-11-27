import json
import os

from gaussia_search.cli import main

VEC = os.path.join(os.path.dirname(__file__), "vectors")
CSV = os.path.join(VEC, "synthetic.csv")


def test_file_then_hash_round_trip(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert main(["file", CSV, "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["peaks"][0]["rank"] == 1
    capsys.readouterr()
    assert main(["hash", str(out)]) == 0
    assert capsys.readouterr().out.strip() == doc["result_hash"]


def test_hash_detects_tampering(tmp_path):
    out = tmp_path / "r.json"
    assert main(["file", CSV, "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    doc["peaks"][0]["depth"] = 0.5
    out.write_text(json.dumps(doc))
    assert main(["hash", str(out)]) == 1


def test_stdout_when_no_json_flag(capsys):
    assert main(["file", CSV, "--top", "1"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert len(doc["peaks"]) == 1


def test_missing_file_is_usage_error():
    assert main(["file", "/nonexistent/lc.csv"]) == 2


def test_bad_csv_is_usage_error(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("a,b\n1,2\n")
    assert main(["file", str(p)]) == 2
