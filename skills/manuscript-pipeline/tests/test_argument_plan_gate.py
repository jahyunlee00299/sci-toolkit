"""argument_plan.py: the level above the paragraph (claims, section budget, display items).

Own synthetic pair (a six-sentence enzyme paper and its plan) that agrees; every test breaks one thing.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
pytest.importorskip("yaml")
import argument_plan as ap  # noqa: E402

DOC = """Coupled malate dehydrogenase cascades

Abstract

Cofactor regeneration limits malate oxidation in vitro. Coupling malate dehydrogenase to an NADH oxidase reaches 90% conversion with a tenfold lower cofactor load. The coupled cascade removes the cofactor bottleneck.

1. Introduction

Malate dehydrogenase converts malate to oxaloacetate and consumes a stoichiometric amount of NAD+. The cofactor is expensive, so the reaction is rarely run without regeneration. Coupling to an oxidase regenerates NAD+ in situ and removes the bottleneck. The coupled cascade removes the cofactor bottleneck, and this paper measures how far.

2. Results

Conversion of malate rose with oxidase loading and plateaued near 90% conversion at the highest loading (Fig. 1). The plateau reflects the equilibrium of the oxidation, which lies on the side of malate.

Fig. 1. Conversion against oxidase loading.

The cofactor load needed for that plateau fell tenfold when the oxidase was present, as Table 1 lists for three loadings. Without the oxidase the cofactor was consumed within minutes.

Table 1. Cofactor load at three oxidase loadings.

3. Conclusions

The coupled cascade removes the cofactor bottleneck. Conversion reached 90% conversion with a tenfold lower cofactor load.
"""

PLAN = """confirmed: "240101"
central_claim: "The coupled cascade removes the cofactor bottleneck."
sections:
  - {id: Abstract, job: "state the result"}
  - {id: "1", job: "gap and promise", importance: C, words: 60}
  - {id: "2", job: "conversion and cofactor load", importance: A, words: 75}
  - {id: "3", job: "restate the result", importance: C, words: 20}
claims:
  - id: C1
    text: "Coupling reaches 90% conversion."
    importance: A
    owner: "2"
    stated_in: [Abstract, "3"]
    marker: "90% conversion"
    display: ["Fig. 1"]
  - id: C2
    text: "The coupled cascade removes the cofactor bottleneck."
    importance: B
    owner: "3"
    stated_in: [Abstract, "1", "3"]
    marker: "removes the cofactor bottleneck"
    display: none
display:
  - {id: "Fig. 1", shows: "conversion against loading", owner: "2", claims: [C1]}
  - {id: "Table 1", shows: "cofactor load", owner: "2", role: overview}
style:
  person: no-we
"""


def swap(text, old, new):
    assert old in text, old
    return text.replace(old, new)


def run(tmp_path, doc=DOC, plan=PLAN):
    (tmp_path / "m.md").write_text(doc, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(plan, encoding="utf-8")
    return ap.run_check(ap.load_plan(tmp_path / "p.yaml"), ap.Doc(tmp_path / "m.md"), None,
                        {"tol_words": 50, "growth_words": 100})


def codes(res):
    return sorted({f["code"] for f in res["findings"]})


def cli(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "argument_plan.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_agreeing_pair_is_clean(tmp_path):
    res = run(tmp_path)
    assert res["findings"] == []
    assert (res["claims_traced"], res["claims"]) == (2, 2)


def test_claim_the_owner_section_never_states_is_not_stated(tmp_path):
    doc = swap(DOC, "The coupled cascade removes the cofactor bottleneck. Conversion reached",
               "Conversion reached")
    assert "NOT-STATED" in codes(run(tmp_path, doc=doc))


def test_claim_stated_outside_its_planned_places_is_restated(tmp_path):
    plan = swap(PLAN, 'stated_in: [Abstract, "1", "3"]', 'stated_in: [Abstract, "3"]')
    res = run(tmp_path, plan=plan)
    assert "RESTATED" in codes(res)


def test_scope_phrase_must_travel_with_the_claim(tmp_path):
    plan = swap(PLAN, 'marker: "90% conversion"', 'marker: "90% conversion"\n    scope: "per mg of enzyme"')
    assert "SCOPE" in codes(run(tmp_path, plan=plan))


def test_planned_section_missing_and_unplanned_section(tmp_path):
    gone = swap(PLAN, '  - {id: "3", job: "restate the result", importance: C, words: 20}',
                '  - {id: "3", job: "restate the result", importance: C, words: 20}\n'
                '  - {id: "4", job: "outlook", importance: C, words: 20}')
    assert "SECTION-MISSING" in codes(run(tmp_path, plan=gone))
    extra = DOC + "\n4. Outlook\n\nFuture work covers other dehydrogenases and other oxidases in detail here.\n"
    assert "SECTION-UNPLANNED" in codes(run(tmp_path, doc=extra))


def test_budget_fires_beyond_tolerance_only(tmp_path):
    long_doc = swap(DOC, "Without the oxidase the cofactor was consumed within minutes.",
                    "Without the oxidase the cofactor was consumed within minutes. " + "Each run used fresh buffer. " * 20)
    res = run(tmp_path, doc=long_doc)
    assert [f["where"] for f in res["findings"] if f["code"] == "BUDGET"] == ["2 Results"]


def test_display_item_findings(tmp_path):
    unplanned = swap(DOC, "Table 1. Cofactor load at three oxidase loadings.",
                     "Table 1. Cofactor load at three oxidase loadings.\n\nTable 2. Extra data nobody planned.")
    assert "DISPLAY-UNPLANNED" in codes(run(tmp_path, doc=unplanned))
    nocaption = swap(DOC, "Fig. 1. Conversion against oxidase loading.\n\n", "")
    assert "DISPLAY-MISSING" in codes(run(tmp_path, doc=nocaption))


def test_citation_in_conclusions_is_flagged(tmp_path):
    doc = swap(DOC, "tenfold lower cofactor load.\n", "tenfold lower cofactor load [12].\n")
    assert "CONCLUSION-CITES" in codes(run(tmp_path, doc=doc))


def test_unconfirmed_plan_and_untraceable_claims(tmp_path):
    assert "PLAN-UNCONFIRMED" in codes(run(tmp_path, plan=swap(PLAN, 'confirmed: "240101"\n', "")))
    nomarker = PLAN.replace('    marker: "90% conversion"\n', "").replace(
        '    marker: "removes the cofactor bottleneck"\n', "")
    assert "CLAIM-UNTRACED" in codes(run(tmp_path, plan=nomarker))


def test_plan_validation_rejects_bad_regex_importance_and_shape(tmp_path):
    p = tmp_path / "p.yaml"
    p.write_text(swap(PLAN, 'marker: "90% conversion"', 'marker: "90% (conversion"'), encoding="utf-8")
    with pytest.raises(ValueError, match="regular expression"):
        ap.load_plan(p)
    p.write_text(swap(PLAN, "importance: A", "importance: Z"), encoding="utf-8")
    with pytest.raises(ValueError, match="importance"):
        ap.load_plan(p)
    p.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ap.load_plan(p)


def test_pure_display_helpers():
    assert ap.norm_display("Figure 2a") == "Fig. 2"
    assert ap.norm_display("table s1") == "Table S1"
    assert ap.caption_id("Fig. 3. Something plotted.") == "Fig. 3"
    assert ap.caption_id("Figure shows nothing") is None
    assert set(ap.cited_displays("as in Figs. 1 and 2 and Table 3")) >= {"Fig. 1", "Fig. 2", "Table 3"}
    assert ap.nwords("one two  three") == 3


def test_cli_check_exit_codes_json_and_blind(tmp_path):
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(PLAN, encoding="utf-8")
    r = cli("check", tmp_path / "m.md", "--plan", tmp_path / "p.yaml")
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout
    (tmp_path / "bad.md").write_text(swap(DOC, "The coupled cascade removes the cofactor bottleneck. Conversion",
                                          "Conversion"), encoding="utf-8")
    r = cli("check", tmp_path / "bad.md", "--plan", tmp_path / "p.yaml", "--json")
    assert r.returncode == 1 and "NOT-STATED" in json.dumps(json.loads(r.stdout), ensure_ascii=False)
    assert cli("check", tmp_path / "missing.md", "--plan", tmp_path / "p.yaml").returncode == 2
    assert cli("check", tmp_path / "m.md", "--plan", tmp_path / "missing.yaml").returncode == 2
    assert cli().returncode == 2


def test_cli_budget_brief_and_anchoring(tmp_path):
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(PLAN, encoding="utf-8")
    assert cli("budget", tmp_path / "m.md", "--plan", tmp_path / "p.yaml", "--total", 200).returncode == 0
    r = cli("brief", tmp_path / "m.md", "--plan", tmp_path / "p.yaml", "2")
    assert r.returncode == 0 and "C1" in r.stdout
    assert cli("anchoring", tmp_path / "m.md").returncode == 0
    unanchored = swap(DOC, "(Fig. 1)", "").replace("as Table 1 lists for three loadings", "as listed")
    unanchored = unanchored.replace("2. Results\n", "2. Results\n\n" + ("Each paragraph here reports a measured value without citing any display item at all. " * 3 + "\n\n") * 3)
    (tmp_path / "u.md").write_text(unanchored, encoding="utf-8")
    assert cli("anchoring", tmp_path / "u.md").returncode == 1


def test_cli_init_drafts_a_plan_and_refuses_a_placeholder_skeleton(tmp_path):
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    out = tmp_path / "draft.yaml"
    r = cli("init", tmp_path / "m.md", "--out", out)
    assert r.returncode == 0 and out.is_file()
    assert "sections:" in out.read_text(encoding="utf-8")
    assert cli("init", tmp_path / "m.md", "--out", out).returncode != 0          # no silent overwrite
    skeleton = ("Abstract\n\n[TO WRITE] One paragraph.\n\n1. Introduction\n\n[TO WRITE] Context.\n\n"
                "2. Results\n\n[TO WRITE] Findings.\n\n3. Conclusions\n\n[TO WRITE] Summary.\n")
    (tmp_path / "s.md").write_text(skeleton, encoding="utf-8")
    r = cli("init", tmp_path / "s.md", "--out", tmp_path / "s.yaml")
    assert r.returncode == 2 and not (tmp_path / "s.yaml").exists()
