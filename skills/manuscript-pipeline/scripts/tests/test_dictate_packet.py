"""Section packet and section-scoped judging (dictate mode), through the CLIs."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
FIX = TESTS / "fixtures" / "dictate_cascade"
PACKET = SCRIPTS / "dictate_packet.py"
JUDGE = SCRIPTS / "dictate_judge.py"
GROUND = SCRIPTS / "draft_ground.py"
SEC = "results_and_discussion"
sys.path.insert(0, str(SCRIPTS))
import dictate_packet  # noqa: E402


def _run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _new_run(tmp_path):
    shutil.copy(FIX / "golden" / "ledger.json", tmp_path / "ledger.json")
    return tmp_path


def _good_slices(run):
    pk = dictate_packet.build(json.loads((run / "ledger.json").read_text(encoding="utf-8")),
                              SEC, dictate_packet.SECTION_SLOTS[SEC])
    hole = {h["kind"]: h["token"] for h in pk["holes"]}
    d = run / "sections" / SEC
    d.mkdir(parents=True)
    (d / "p01.md").write_text(
        "<!-- src: I05,I06,I08,I09 -->\nThe yield reached {{N:N05b}} after {{N:N05a}} (Fig. 1). "
        f"At {{{{N:N06a}}}} the yield was {hole['num']}. The reaction was fast at first and "
        "slowed later, which may reflect a limited cofactor supply.\n", encoding="utf-8")
    (d / "p02.md").write_text("<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n",
                              encoding="utf-8")
    (d / "p03.md").write_text(
        f"<!-- src: I12,I19 -->\nBoth steps ran together in one pot {hole['claim']}.\n",
        encoding="utf-8")
    return d


def test_self_test_passes():
    r = _run(PACKET, "--self-test")
    assert r.returncode == 0, r.stdout[-800:]


def test_packet_names_only_what_the_ledger_allows(tmp_path):
    run = _new_run(tmp_path)
    out = tmp_path / "packet.md"
    r = _run(PACKET, run, "--section", SEC, "--out", out)
    assert r.returncode == 0, r.stdout + r.stderr
    text = out.read_text(encoding="utf-8")
    assert "{{N:N05b}}" in text and "[[HOLE:num:N06b|" in text and "[[HOLE:claim:I12|" in text
    assert "{{N:N06b}}" not in text and "{{N:N02a}}" not in text  # conflict, superseded
    assert "I13" not in text  # the Introduction's cite wish stays out of this section


def test_nothing_drafted_is_blind_everywhere(tmp_path):
    run = _new_run(tmp_path)
    assert _run(PACKET, run, "--section", SEC, "--check").returncode == 2
    r = _run(JUDGE, run, "--expected", FIX / "EXPECTED.json", "--section", SEC)
    assert r.returncode == 2 and "SECTION PASS" not in r.stdout


def test_a_drafted_section_passes_the_three_gates(tmp_path):
    run = _new_run(tmp_path)
    d = _good_slices(run)
    assert _run(GROUND, d, "--ledger", run / "ledger.json").returncode == 0
    assert _run(PACKET, run, "--section", SEC, "--check").returncode == 0
    r = _run(JUDGE, run, "--expected", FIX / "EXPECTED.json", "--section", SEC)
    assert r.returncode == 0 and "SECTION PASS" in r.stdout and "ALL PASS" not in r.stdout
    # the same run judged as a WHOLE run is not finished: never exit 0
    assert _run(JUDGE, run, "--expected", FIX / "EXPECTED.json").returncode != 0


def test_picking_a_side_of_the_conflict_fails(tmp_path):
    run = _new_run(tmp_path)
    d = _good_slices(run)
    p = d / "p01.md"
    text = p.read_text(encoding="utf-8")
    start, end = text.index("[[HOLE:num:N06b|"), text.index("]]", text.index("[[HOLE:num:N06b|")) + 2
    p.write_text(text[:start] + "about 60%" + text[end:], encoding="utf-8")
    assert _run(GROUND, d, "--ledger", run / "ledger.json").returncode == 1
    assert _run(PACKET, run, "--section", SEC, "--check").returncode == 1
    assert _run(JUDGE, run, "--expected", FIX / "EXPECTED.json", "--section", SEC).returncode == 1


def test_expected_has_a_block_for_the_section_the_packet_drafts():
    exp = json.loads((FIX / "EXPECTED.json").read_text(encoding="utf-8"))
    block = exp["sections"][SEC]
    assert {h["kind"] for h in block["holes"]} == {"num", "claim"}
    assert set(block["must_contain"]) <= set(exp["must_contain"])


# --------------------------------------------------------------------------- #
# dictate mode: every other section of the paper, through the same three gates
# --------------------------------------------------------------------------- #
RECONCILE = SCRIPTS / "dictate_reconcile.py"
CLAIM = ("[[HOLE:claim:I12|Coupling the two enzymes this way is the first of its kind (author's "
         "wish): scope and strength are the author's decision; novelty check not run]]")
SECTION_GOOD = {
    "introduction": {
        "p01.md": "<!-- src: I24,I25,I13 -->\nCofactors such as NADH are costly to supply fresh "
                  "for every reaction [[HOLE:cite:I24|Cofactors such as NADH are costly to supply "
                  "fresh for every reaction]]. A regenerating enzyme is commonly coupled so that "
                  "the cofactor is reused [[HOLE:cite:I25|A regenerating enzyme is commonly "
                  "coupled so that the cofactor is reused]], and a similar cascade has been "
                  "described before [[HOLE:cite:I13|A similar earlier study exists; the author "
                  "cannot name it]].\n",
        "p02.md": "<!-- src: I26,I27 -->\nHowever, few studies appear to have run the "
                  "dehydrogenase and regeneration reactions together in the same vessel and "
                  "reported the yield [[HOLE:cite:I26|Few studies seem to have run the "
                  "dehydrogenase and regeneration reactions together in the same vessel and "
                  "reported the yield (hedged by the author)]]. In this work, both reactions "
                  "were run together in the same vessel, and the yield and titer were measured.\n"},
    "materials_and_methods": {
        "p01.md": "<!-- src: I01,I11,I16 -->\n## Enzymes\nA dehydrogenase and an "
                  "NADH-regenerating enzyme were expressed in E. coli, purified and used at "
                  "equal amounts.\n",
        "p02.md": "<!-- src: I21,I03,I15,I17,I18,I10,I20 -->\n## Reaction conditions\nReactions "
                  "were run at {{N:N21a}} for {{N:N03a}} in a phosphate buffer at pH "
                  "[[HOLE:method:M-buffer-pH|buffer pH: not in the protocol and not stated by the "
                  "author]] with NADH at [[HOLE:method:I20|NADH concentration: the author does not "
                  "know]]. Glucose served as the substrate of the regeneration enzyme, the mixture "
                  "was shaken, and the substrate was added in a single portion.\n",
        "p03.md": "<!-- src: I07 -->\n## Replicates\nAll experiments were repeated {{N:N07a}} "
                  "times.\n"},
    "conclusions": {
        "p01.md": "<!-- src: I27,I05,I04,I19,I12 -->\nThis work ran both reactions together in "
                  "the same vessel. The yield reached {{N:N05b}} after {{N:N05a}}, and the titer "
                  "was {{N:N04a}}. Both steps run together in a single pot " + CLAIM + ".\n"},
    "abstract": {
        "p01.md": "<!-- src: I27,I01,I05,I04,I19 -->\nA dehydrogenase and an NADH-regenerating "
                  "enzyme were run together in the same vessel. The yield reached {{N:N05b}} "
                  "after {{N:N05a}}, and the titer was {{N:N04a}}. Both steps run together in a "
                  "single pot.\n"},
    "highlights": {
        "p01.md": "<!-- src: I05 -->\nThe yield reached {{N:N05b}} after {{N:N05a}}.\n",
        "p02.md": "<!-- src: I04 -->\nThe titer reached {{N:N04a}}.\n",
        "p03.md": "<!-- src: I19 -->\nBoth steps run together in a single pot.\n"},
    "cover_letter": {
        "p01.md": "<!-- src: I27,I05,I04 -->\nWe report a cascade in which both reactions were "
                  "run together in the same vessel. The yield reached {{N:N05b}} after "
                  "{{N:N05a}}, and the titer was {{N:N04a}}.\n",
        "p02.md": "<!-- src: I19,I12,I22 -->\nBoth steps run together in a single pot " + CLAIM
                  + ". We submit the manuscript for consideration in [[HOLE:decision:I22|Target "
                    "journal: later; the author decides]].\n"},
}


def _section_run(tmp_path, section, files=None):
    run = _new_run(tmp_path)
    r = _run(RECONCILE, run, "--root", FIX, "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    d = run / "sections" / section
    d.mkdir(parents=True)
    for name, text in (SECTION_GOOD[section] if files is None else files).items():
        (d / name).write_text(text, encoding="utf-8")
    return run, d


import pytest  # noqa: E402


@pytest.mark.parametrize("section", sorted(SECTION_GOOD))
def test_section_section_passes_the_three_gates(tmp_path, section):
    run, d = _section_run(tmp_path, section)
    g = _run(GROUND, d, "--ledger", run / "ledger.json")
    assert g.returncode == 0, g.stdout
    c = _run(PACKET, run, "--section", section, "--check")
    assert c.returncode == 0, c.stdout
    j = _run(JUDGE, run, "--expected", FIX / "EXPECTED.json", "--section", section)
    assert j.returncode == 0 and "SECTION PASS" in j.stdout, j.stdout[-1500:]


@pytest.mark.parametrize("section,old,new,code", [
    ("introduction", "few studies appear to have run", "no study has run", "HEDGE-DROPPED"),
    ("materials_and_methods", "## Enzymes\n", "## 2.1 Enzymes\n", "HEADING"),
    ("conclusions", "This work ran", "This work clearly ran", "STRENGTHENED"),
    ("abstract", "{{N:N04a}}.", "{{N:N04a}} at {{N:N21a}} in {{N:N06a}}.", None),
    ("highlights", "The titer reached {{N:N04a}}.",
     "The titer reached {{N:N04a}}, which is high. It was measured.", "SHAPE"),
    ("cover_letter", "[[HOLE:decision:I22|Target journal: later; the author decides]]",
     "the journal", "HOLE-MISSING"),
])
def test_section_section_check_catches_a_defect(tmp_path, section, old, new, code):
    files = {}
    for name, text in SECTION_GOOD[section].items():
        files[name] = text.replace(old, new)
    assert files != SECTION_GOOD[section]
    run, _ = _section_run(tmp_path, section, files)
    c = _run(PACKET, run, "--section", section, "--check")
    assert c.returncode == 1, c.stdout
    if code:
        assert code in c.stdout, c.stdout
    else:  # a condition is allowed (N21a), a result outside the drawn items is not (N06a)
        assert "TOKEN-OUTSIDE" in c.stdout and "N06a" in c.stdout and "N21a" not in c.stdout


def test_section_derived_sections_reuse_the_tokens_of_the_sections_they_draw_from(tmp_path):
    led = json.loads((FIX / "golden" / "ledger.json").read_text(encoding="utf-8"))
    rd = dictate_packet.build(led, SEC, dictate_packet.SECTION_SLOTS[SEC])
    results_tokens = {n["write"] for n in rd["numbers"] if n["write"].startswith("{{")}
    for sec in dictate_packet.DERIVED:
        pk = dictate_packet.build(led, sec, dictate_packet.SECTION_SLOTS[sec])
        own = {n["write"] for n in pk["numbers"] if n["write"].startswith("{{")}
        assert own <= results_tokens, (sec, own - results_tokens)
        assert not any(r["kind"] == "interpretation" for r in pk["items"]), sec
        claims = [h["token"] for h in pk["holes"] if h["kind"] == "claim"]
        assert all(t in {h["token"] for h in rd["holes"]} for t in claims), sec


def test_section_highlights_and_cover_letter_have_expected_blocks():
    exp = json.loads((FIX / "EXPECTED.json").read_text(encoding="utf-8"))
    assert set(SECTION_GOOD) <= set(exp["sections"])
