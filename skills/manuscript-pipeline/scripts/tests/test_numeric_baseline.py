"""--baseline: a carried finding stays a finding; only its novelty is reported."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numeric_consistency_check as ncc


def _report(values, never_cited=()):
    return {"conflicts": [{"label": "titer", "unit": "g/L", "distinct_values": v} for v in values],
            "float_issues": {"cited_without_caption": [],
                             "captioned_but_never_cited": [{"kind": "Table", "number": n} for n in never_cited]}}


def test_delta_separates_new_carried_gone(tmp_path):
    base = tmp_path / "base.json"
    base.write_text(json.dumps(_report([[9.0, 80.0], [1.0, 2.0]])), encoding="utf-8")
    new, carried, gone = ncc.baseline_delta(_report([[80.0, 9.0], [9.0, 30.0, 80.0]], never_cited=[3]), str(base))
    assert carried == ["CONFLICT|titer|g/L|[9.0, 80.0]"]          # value order does not matter
    assert new == ["CONFLICT|titer|g/L|[9.0, 30.0, 80.0]", "NEVER_CITED|Table|3"]
    assert gone == ["CONFLICT|titer|g/L|[1.0, 2.0]"]


def test_unreadable_baseline_is_not_a_clean_delta(tmp_path):
    assert ncc.baseline_delta(_report([]), str(tmp_path / "missing.json")) is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert ncc.baseline_delta(_report([]), str(bad)) is None
