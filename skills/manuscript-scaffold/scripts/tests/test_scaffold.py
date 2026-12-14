"""Pipeline contract: collect -> scaffold -> questions, with and without a ledger."""
import json
import os
import subprocess
import sys

import pytest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

import build_scaffold as bs  # noqa: E402
import collect_materials as cm  # noqa: E402
import ledger_adapter as la  # noqa: E402


def run(script, *args):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                       capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return r.returncode, r.stdout + r.stderr


def make_project(root):
    """A synthetic malate dehydrogenase project folder; empty files are enough."""
    names = ["Fig1_conversion.png", "Fig2_time_course.png", "Fig2_time_course.csv",
             "rawdata_activity.csv", "Smith_1989_Journal_Topic.pdf", "talk.pptx",
             "NOTES.md", "refs.bib"]
    for n in names:
        open(os.path.join(root, n), "w").close()
    return names


def inv_of(root, tmp):
    out = os.path.join(tmp, "inv.json")
    rc, _ = run("collect_materials.py", root, "--json", out)
    assert rc == 0
    return out, json.load(open(out, encoding="utf-8"))


def test_pdf_is_literature_not_figure(tmp_path):
    make_project(str(tmp_path))
    assert cm.classify_role("Smith_1989_Journal_Topic.pdf") == "literature"


def test_missing_uses_role_counts(tmp_path):
    only = tmp_path / "p"
    only.mkdir()
    (only / "lib.ris").write_text("x")
    _, inv = inv_of(str(only), str(tmp_path))
    assert not any("reference" in m for m in inv["missing"])
    assert any("rawdata" in m for m in inv["missing"])


def test_figures_are_units_and_rawdata_attaches(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    make_project(str(proj))
    _, inv = inv_of(str(proj), str(tmp_path))
    units, unattached = bs.infer_result_units(inv, None)
    labels_ = [u["label"] for u in units]
    assert labels_ == ["Figure 1", "Figure 2"]
    fig2 = next(u for u in units if u["label"] == "Figure 2")
    assert any(f.endswith("Fig2_time_course.csv") for f in fig2["files"])
    assert [u["name"] for u in unattached] == ["rawdata_activity.csv", "talk.pptx"]


def test_no_fabricated_claims(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    make_project(str(proj))
    inv_path, _ = inv_of(str(proj), str(tmp_path))
    out = str(tmp_path / "scaffold.md")
    rc, _ = run("build_scaffold.py", "--inventory", inv_path, "--out", out)
    text = open(out, encoding="utf-8").read()
    assert rc == 0
    rows = [ln for ln in text.splitlines() if ln.startswith("| 3.")]
    assert len(rows) == 2 and all("[?]" in r and "OPEN" in r for r in rows)


def test_merged_discussion(tmp_path):
    inv = tmp_path / "inv.json"
    inv.write_text(json.dumps({"n_files": 0, "by_role": {}, "role_counts": {}}))
    out = str(tmp_path / "s.md")
    run("build_scaffold.py", "--inventory", str(inv), "--out", out)
    heads = [ln for ln in open(out, encoding="utf-8") if ln.startswith("## ")]
    assert any("Results and discussion" in h for h in heads)
    assert not any(h.strip().lower().endswith("discussion") and "Results" not in h for h in heads)


def test_review_type_is_thematic(tmp_path):
    inv = tmp_path / "inv.json"
    inv.write_text(json.dumps({"n_files": 0, "by_role": {}}))
    out = str(tmp_path / "s.md")
    rc, _ = run("build_scaffold.py", "--inventory", str(inv), "--out", out, "--type", "review")
    text = open(out, encoding="utf-8").read()
    assert rc == 0 and "Outlook" in text and "2. Experimental section" not in text


def test_unnumbered_figures_do_not_collide():
    inv = {"by_role": {"figure": [{"path": "/p/plot_a.png", "name": "plot_a.png"},
                                  {"path": "/p/plot_b.png", "name": "plot_b.png"}]}}
    units, _ = bs.infer_result_units(inv, None)
    assert len(units) == 2


def test_question_bank_e2e(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    make_project(str(proj))
    inv_path, _ = inv_of(str(proj), str(tmp_path))
    sc, q = str(tmp_path / "s.md"), str(tmp_path / "q.md")
    run("build_scaffold.py", "--inventory", inv_path, "--out", sc)
    rc, out = run("build_questions.py", "--inventory", inv_path, "--scaffold", sc, "--out", q)
    text = open(q, encoding="utf-8").read()
    assert rc == 0 and "### S1." in text and "### R1." in text and "### R2." in text
    assert "Slot it fills" in text and "unknown" in text


LEDGER = {"items": [
    {"id": "I01", "kind": "claim", "slot": "front.claim", "author_stated": True,
     "en": "The coupled system converts glucose to the product."},
    {"id": "I02", "kind": "observation", "slot": "results.display.fig1", "display": "Fig. 1",
     "author_stated": True, "en": "Specific activity fell to 61% after 48 h.",
     "numbers": [{"nid": "N01", "status": "verified", "source": "raw:Fig1_activity.csv#B2"}]},
    {"id": "I03", "kind": "observation", "slot": "results.display.fig2", "display": "Fig. 2",
     "en": "The Km was 0.4 mM.",
     "numbers": [{"nid": "N02", "status": "conflict"}]},
    {"id": "I04", "kind": "observation", "slot": "results.display.fig2", "display": "Fig. 2",
     "en": "old", "supersedes": ["I03"]},
    {"id": "I05", "kind": "context", "slot": "discussion.limitation.a",
     "en": "Only one replicate."},
]}


def write_ledger(tmp_path):
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps(LEDGER), encoding="utf-8")
    return str(p)


def test_ledger_units_attach_rawdata():
    inv = {"by_role": {"rawdata": [{"path": "/p/Fig1_activity.csv", "name": "Fig1_activity.csv"}]}}
    _, unattached = bs.infer_result_units(inv, None)
    assert len(unattached) == 1
    units, unattached = bs.infer_result_units(inv, la.evidence(LEDGER))
    assert not unattached
    by = {u["label"]: u for u in units}
    assert set(by) == {"Figure 1", "Figure 2"}
    assert by["Figure 1"]["confidence"] == bs.KNOWN
    assert [os.path.basename(f) for f in by["Figure 1"]["files"]] == ["Fig1_activity.csv"]


def test_ledger_never_shows_a_disputed_number():
    claims = {c["label"]: c for c in la.evidence(LEDGER)["claims"] if "claim" in c}
    assert "61%" in claims["Figure 1"]["claim"]
    la_ledger = dict(LEDGER)
    la_ledger["items"] = [dict(i) for i in LEDGER["items"]]
    la_ledger["items"][3] = {"id": "I04", "kind": "observation", "slot": "results.display.fig2",
                             "display": "Fig. 2", "en": "x", "numbers": [
                                 {"nid": "N09", "status": "no-source"}]}
    la_ledger["items"].pop(2)
    c2 = [c for c in la.evidence(la_ledger)["claims"] if c["label"] == "Figure 2"][0]
    assert "number pending" in c2["claim"] and "0.4 mM" not in c2["claim"]


def test_filled_and_superseded():
    live = {i["id"] for i in la.live_items(LEDGER)}
    assert "I03" not in live
    filled = la.filled(LEDGER)
    assert "S1" in filled and "F4" in filled and "S4" in filled


def test_question_bank_does_not_reask_dictation(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    inv_path = str(tmp_path / "inv.json")
    json.dump({"n_files": 0, "by_role": {}, "missing": []}, open(inv_path, "w"))
    led = write_ledger(tmp_path)
    sc, q = str(tmp_path / "s.md"), str(tmp_path / "q.md")
    rc, _ = run("build_scaffold.py", "--inventory", inv_path, "--ledger", led, "--out", sc)
    assert rc == 0
    rc, _ = run("build_questions.py", "--inventory", inv_path, "--scaffold", sc,
                "--ledger", led, "--out", q)
    text = open(q, encoding="utf-8").read()
    assert rc == 0 and "### S1." not in text and "### F4." not in text
    assert "### S2." in text and "Answered in the dictation" in text


def test_unreadable_ledger_exits_2(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    inv = tmp_path / "inv.json"
    inv.write_text(json.dumps({"by_role": {}}))
    rc, out = run("build_scaffold.py", "--inventory", str(inv), "--ledger", str(bad),
                  "--out", str(tmp_path / "s.md"))
    assert rc == 2 and "BLIND" in out and not (tmp_path / "s.md").exists()
