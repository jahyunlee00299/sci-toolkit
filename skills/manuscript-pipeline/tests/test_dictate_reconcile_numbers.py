"""dictate_reconcile.py: spoken numbers against rawdata (match / rounding / conflict / no-source).

Synthetic rawdata and ledger; the script never picks a winner, it only labels the gap.
Complements scripts/tests/test_dictate_reconcile.py."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dictate_reconcile as R  # noqa: E402

SCRIPT = SCRIPTS / "dictate_reconcile.py"


def _spoken(nid, value, unit, **kw):
    return {"nid": nid, "said": str(value), "value": value, "unit": unit, "source": None,
            "status": "spoken", **kw}


def _ledger():
    return {"items": [
        {"id": "I01", "kind": "observation", "src": ["T01.S001"], "display": "Fig. 1",
         "numbers": [_spoken("N01a", 90, "%"), _spoken("N01b", 24, "h")]},
        {"id": "I02", "kind": "observation", "src": ["T01.S002"], "display": "Fig. 1",
         "numbers": [_spoken("N02a", 6, "h"), _spoken("N02b", 60, "%")]},
        {"id": "I03", "kind": "observation", "src": ["T01.S003"], "display": "Fig. 2",
         "numbers": [_spoken("N03a", 4.5, "mM")]}]}


def _make(root, ledger=None, with_raw=True):
    (root / "ledger.json").write_text(json.dumps(ledger or _ledger()), encoding="utf-8")
    if with_raw:
        (root / "raw").mkdir()
        (root / "raw" / "fig1_conversion.csv").write_text(
            "time_h,conversion_pct\n0,0\n6,41.2\n24,89.8\n", encoding="utf-8")
        (root / "raw" / "fig2_titer.csv").write_text(
            "sample,titer_mM\n1,4.5\n", encoding="utf-8")
    return root


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_tolerance_rules():
    assert R.verdict_for(78, 77.97, False) == "rounding"
    assert R.verdict_for(78, 77.4, False) == "conflict"
    assert R.verdict_for(12.5, 12.5, False) == "match"
    assert R.verdict_for(12.5, 12.44, False) == "conflict"      # one stated decimal
    assert R.verdict_for(60, 56, True) == "rounding"            # "about 60"
    assert R.verdict_for(60, 56, False) == "conflict"           # no hedge, no slack


def test_dry_run_labels_without_writing(tmp_path):
    root = _make(tmp_path)
    r = _cli(root)
    assert r.returncode == 1                                    # pending: --apply not given
    assert "conflict    N02b" in r.stdout
    assert "rounding    N01a" in r.stdout and "match       N03a" in r.stdout
    assert not (root / "reconcile.json").exists() and not (root / "DECISIONS.md").exists()


def test_apply_writes_ledger_reconcile_and_decision_line_then_is_stable(tmp_path):
    root = _make(tmp_path)
    ap = _cli(root, "--apply")
    assert ap.returncode == 0, ap.stdout
    rec = {i["nid"]: i for i in json.loads((root / "reconcile.json").read_text(encoding="utf-8"))["items"]
           if "nid" in i}
    assert rec["N02b"]["verdict"] == "conflict" and rec["N02b"]["raw_value"] == 41.2
    assert rec["N01a"]["verdict"] == "rounding"
    dec = (root / "DECISIONS.md").read_text(encoding="utf-8")
    assert "[spoken vs source]" in dec and "60" in dec and "41.2" in dec
    led = {n["nid"]: n for it in json.loads((root / "ledger.json").read_text(encoding="utf-8"))["items"]
           for n in it["numbers"]}
    assert led["N02b"]["status"] == "conflict" and led["N02b"]["source"]
    assert _cli(root).returncode == 0                           # second pass: nothing pending


def test_apply_keeps_foreign_decision_lines(tmp_path):
    root = _make(tmp_path)
    (root / "DECISIONS.md").write_text("- D9 [journal] Confirm the journal.\n", encoding="utf-8")
    _cli(root, "--apply")
    dec = (root / "DECISIONS.md").read_text(encoding="utf-8")
    assert "D9 [journal]" in dec and "[spoken vs source]" in dec


def test_blind_without_sources_ledger_or_numbers(tmp_path):
    no_raw = _make(tmp_path / "a", with_raw=False) if (tmp_path / "a").mkdir() is None else None
    r = _cli(no_raw)
    assert r.returncode == 2 and "BLIND" in r.stdout
    empty = tmp_path / "b"
    empty.mkdir()
    assert _cli(empty).returncode == 2                          # no ledger
    nonum = tmp_path / "c"
    nonum.mkdir()
    _make(nonum, ledger={"items": [{"id": "I01", "kind": "claim", "src": ["S1"], "numbers": []}]})
    assert _cli(nonum).returncode == 2                          # nothing to reconcile


def test_physical_number_without_any_candidate_is_no_source(tmp_path):
    led = {"items": [{"id": "I01", "kind": "method", "src": ["S1"],
                      "numbers": [_spoken("N01a", 37, "degC")]}]}
    root = _make(tmp_path, ledger=led)
    r = _cli(root)
    assert r.returncode in (0, 1) and "no-source" in r.stdout
