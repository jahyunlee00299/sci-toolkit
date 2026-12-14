import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "calculate_scores.py"
sys.path.insert(0, str(SCRIPT.parent))
import calculate_scores as cs  # noqa: E402


def test_uniform_scores_give_same_average():
    scores = {k: 4.0 for k in cs.DEFAULT_WEIGHTS}
    assert abs(cs.calculate_weighted_average(scores, cs.DEFAULT_WEIGHTS) - 4.0) < 1e-9


def test_partial_scores_renormalize():
    avg = cs.calculate_weighted_average({"methodology": 3.0, "writing": 3.0}, cs.DEFAULT_WEIGHTS)
    assert abs(avg - 3.0) < 1e-9


def test_quality_levels_have_no_gaps():
    for s in (1.0, 1.95, 2.95, 3.45, 3.95, 4.45, 5.0):
        assert cs.get_quality_level(s)[0] != "Unknown"
    assert cs.get_quality_level(4.5)[0] == "Exceptional"
    assert cs.get_quality_level(4.45)[0] == "Strong"


def test_cli_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"methodology": 4.0, "writing": 5.0}))
    r = subprocess.run([sys.executable, str(SCRIPT), "--scores", str(p)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "Overall Score" in r.stdout


def test_out_of_range_rejected(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"methodology": 7}))
    r = subprocess.run([sys.executable, str(SCRIPT), "--scores", str(p)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0
