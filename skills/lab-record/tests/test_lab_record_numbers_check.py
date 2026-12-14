"""RULE10: opt-in `numbers_check:` recomputes written numbers from the CSVs a record cites."""
from __future__ import annotations

from test_lab_record import lint  # noqa: F401
from test_lab_record_hardening import exp, proj  # noqa: F401

CSV = "sample,arm,h,reaction_mM\n1,A,8,5.0\n2,A,8,6.0\n3,B,8,1.0\n"
CSV_RAW = ["@/q.csv"]


def setup(root, check, csv_text=CSV, **spec):
    q = root.parent / "Proj" / "q.csv"
    if csv_text is not None:
        q.write_text(csv_text, encoding="utf-8")
    nc = {"csv": CSV_RAW, "checks": [check], **spec}
    exp(root, raw_data=["@/q.csv"] if csv_text is not None else [], status="draft", numbers_check=nc)


def r10(lines):
    return [x for x in lines if x.startswith("RULE10")]


def test_matching_mean_passes(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"arm": "A", "h": 8}, "stat": "mean", "expect": 5.5})
    assert not r10(lint(cfg, capsys)[1])


def test_mismatch_is_flagged(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"arm": "A", "h": 8}, "stat": "mean", "expect": 7.0})
    code, lines, _ = lint(cfg, capsys)
    assert code != 0 and len(r10(lines)) == 1 and "5.5" in r10(lines)[0]


def test_missing_csv_is_blind_not_pass(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"arm": "A"}, "stat": "n", "expect": 2}, csv_text=None)
    assert any("BLIND" in x for x in r10(lint(cfg, capsys)[1]))


def test_no_matching_rows_and_sd_needs_two(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"arm": "Z"}, "stat": "mean", "expect": 1})
    assert any("no rows match" in x for x in r10(lint(cfg, capsys)[1]))
    setup(root, {"where": {"arm": "B"}, "stat": "sd", "expect": 0})
    assert any("n >= 2" in x for x in r10(lint(cfg, capsys)[1]))


def test_sample_in_selects_by_sample_id(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"sample_in": [1, 3]}, "stat": "max", "expect": 5.0})
    assert not r10(lint(cfg, capsys)[1])


def test_bad_spec_is_reported(proj, capsys):
    root, cfg = proj
    setup(root, {"where": {"arm": "A"}, "stat": "mean"})   # no `expect`
    assert any("bad spec" in x for x in r10(lint(cfg, capsys)[1]))
