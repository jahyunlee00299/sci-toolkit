"""argument_plan.py: the level above the paragraph (claims, section length, display items).

Every test starts from fixtures/argument_plan/{manuscript.md,plan.yaml}, a pair that agrees, and
breaks one thing. The breaks are the failure modes this skill documents, rebuilt on a neutral
text: a section that grows across branches while each branch reports "same as the parent"
(narrative_pass_workflow.md), one claim stated with two scopes (writing_voice_extended.md A19/A21), a
three-term promise paid off in two terms (section_revision_protocol.md Step 5), an Abstract that
never states the answer, a citation in the Conclusions (A37), several names for one thing (A19).
"""
import json
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import argument_plan as ap  # noqa: E402
import paper_profile as pp  # noqa: E402

FIX = HERE / "fixtures" / "argument_plan"
DOC = (FIX / "manuscript.md").read_text(encoding="utf-8")
PLAN = (FIX / "plan.yaml").read_text(encoding="utf-8")
OPTS = {"tol_words": 20, "growth_words": 40}


def run(tmp_path, doc=DOC, plan=PLAN, base=None, **opts):
    (tmp_path / "m.md").write_text(doc, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(plan, encoding="utf-8")
    base_doc = None
    if base is not None:
        (tmp_path / "b.md").write_text(base, encoding="utf-8")
        base_doc = ap.Doc(tmp_path / "b.md")
    res = ap.run_check(ap.load_plan(tmp_path / "p.yaml"), ap.Doc(tmp_path / "m.md"), base_doc,
                       dict(OPTS, **opts))
    return res


def codes(res):
    return sorted({f["code"] for f in res["findings"]})


def swap(text, old, new):
    assert old in text, old
    return text.replace(old, new)


def test_the_agreeing_pair_is_clean(tmp_path):
    res = run(tmp_path)
    assert res["findings"] == []
    assert (res["claims_traced"], res["claims"]) == (3, 3)


# ------------------------------------------------- length: target, baseline, order ----

GROWTH_STEPS = [
    " A second variant fixes the number of dry days from the longest spell on record instead.",
    " Design guides in three regions print the dry-day figure as a table by climate zone and roof type.",
    " The rule was written for cisterns filled by tanker and carries that origin in its safety margin.",
    " None of the guides states the reliability that the tabulated dry-day figure is meant to deliver.",
    " A household that follows the guide therefore buys storage whose performance it cannot look up.",
]


def test_growth_over_branches_is_silent_per_branch_and_caught_against_the_canonical(tmp_path):
    """Many branches can each report `same as the parent` while section 2
    grew by a third. Five steps of under 10% each reproduce it."""
    anchor = "stays partly empty under a small roof."
    versions = [DOC]
    for step in GROWTH_STEPS:
        versions.append(swap(versions[-1], anchor, anchor + step))
        anchor = anchor + step
    plan = swap(PLAN, 'confirmed: "240101"\n', "")       # no confirmed target: BUDGET stays out of it
    for parent, child in zip(versions, versions[1:]):
        res = run(tmp_path, doc=child, plan=plan, base=parent, growth_words=20)
        assert "LENGTH-DRIFT" not in codes(res)             # every branch: "same as the parent"
    res = run(tmp_path, doc=versions[-1], plan=plan, base=versions[0], growth_words=20)
    drift = [f for f in res["findings"] if f["code"] == "LENGTH-DRIFT"]
    assert {f["where"] for f in drift} == {"body", "2 Storage sizing", "2.1 Demand-side methods"}
    grew = next(f for f in drift if f["where"] == "2 Storage sizing")
    assert "180 ->" in grew["msg"] and "%" in grew["msg"]


def test_budget_fires_beyond_tolerance_only(tmp_path):
    long_doc = swap(DOC, "The operating cost is set by pump hours.",
                    "The operating cost is set by pump hours. " + "Pumps of this class draw little power. " * 8)
    assert [f["where"] for f in run(tmp_path, doc=long_doc)["findings"] if f["code"] == "BUDGET"] \
        == ["4 Cost", "4.2 Operating cost"]
    near = swap(DOC, "The operating cost is set by pump hours.",
                "The operating cost is set by pump hours in every case.")
    assert codes(run(tmp_path, doc=near)) == []


def test_abstract_limit(tmp_path):
    res = run(tmp_path, plan=swap(PLAN, "abstract: 100", "abstract: 80"))
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("BUDGET", "Abstract")]


def test_inversion_between_siblings_unless_the_author_confirmed_it(tmp_path):
    """4.2 (importance C) outgrows 4.1 (importance A)."""
    filler = "Pumped systems pay for electricity every day of the year. " * 14
    doc = swap(DOC, "The operating cost is set by pump hours.", "The operating cost is set by pump hours. " + filler)
    res = run(tmp_path, doc=doc)
    assert "INVERSION" in codes(res)
    inv = next(f for f in res["findings"] if f["code"] == "INVERSION")
    assert inv["where"] == "4.2 Operating cost" and "4.1 Capital cost" in inv["msg"]
    draft = swap(PLAN, 'confirmed: "240101"\n', "")
    assert "INVERSION" not in codes(run(tmp_path, doc=doc, plan=draft))   # drafted importance: no verdict
    agreed = swap(swap(PLAN, "importance: C, words: 30", "importance: C, words: 170"),
                  'importance: A, words: 145, needs', 'importance: A, words: 290, needs')
    assert "INVERSION" not in codes(run(tmp_path, doc=doc, plan=agreed))


def test_term_used_before_the_section_that_introduces_it(tmp_path):
    doc = swap(DOC, "and reliability falls by several points",
               "first-flush diversion is assumed in every run, and reliability falls by several points")
    res = run(tmp_path, doc=doc)
    order = [f for f in res["findings"] if f["code"] == "ORDER"]
    assert len(order) == 1 and order[0]["where"] == "2.2 Supply-side methods"


def test_a_section_that_needs_a_later_one(tmp_path):
    res = run(tmp_path, plan=swap(PLAN, 'introduces: ["first-flush diversion"]',
                                  'introduces: ["first-flush diversion"], needs: ["4"]'))
    assert [f["where"] for f in res["findings"] if f["code"] == "ORDER"] == ["3 Treatment"]


def test_unplanned_and_missing_sections(tmp_path):
    doc = swap(DOC, "5. Conclusions", "5. Outlook\n\nTank prices are expected to fall as moulding plants "
               "scale, and the ranking should be recalculated then.\n\n6. Conclusions")
    titled = swap(PLAN, '{id: "5", job', '{id: "5", title: Conclusions, job')
    res = run(tmp_path, doc=doc, plan=titled)      # the title carries the plan through a renumbering
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("SECTION-MOVED", "5"),
                                                                 ("SECTION-UNPLANNED", "5 Outlook")]
    res = run(tmp_path, plan=swap(PLAN, '{id: "4.2", job', '{id: "4.3", job'))
    assert ("SECTION-MISSING", "4.3") in [(f["code"], f["where"]) for f in res["findings"]]


def test_job_missing_and_unconfirmed(tmp_path):
    res = run(tmp_path, plan=swap(PLAN, 'job: "what sets the operating cost", ', ""))
    assert codes(res) == ["JOB-MISSING"] and "4.2 Operating cost" in res["findings"][0]["msg"]
    res = run(tmp_path, plan=swap(PLAN, 'confirmed: "240101"\n', ""))
    assert codes(res) == ["PLAN-UNCONFIRMED"]
    part = swap(swap(PLAN, 'confirmed: "240101"\n', ""), "importance: C, words: 130}",
                'importance: C, words: 130, confirmed: "240101"}')
    msg = run(tmp_path, plan=part)["findings"][0]["msg"]
    assert "sections [Abstract, 2, 2.1" in msg and "claims [C1, C2, C3]" in msg


# ----------------------------------------------------------------- claims ----

def test_one_claim_two_scopes(tmp_path):
    """The Abstract said `first cost comparison of ... systems`, the Introduction said `first cost
    assessment of ... systems`. Same claim, two scopes."""
    doc = swap(DOC, "This review gives the first cost comparison per cubic metre of delivered water.",
               "This review gives the first cost assessment of household harvesting.")
    res = run(tmp_path, doc=doc)
    assert codes(res) == ["SCOPE"]
    assert "1 Introduction" in res["findings"][0]["msg"]


def test_three_terms_promised_two_paid(tmp_path):
    """The Introduction promises three terms; the cost section comes back to two. A match of the
    third term in another sense must not count as payment (the plan's lookbehind)."""
    doc = swap(DOC, "Filter lifetime sets how often", "Pump lifetime sets how often")
    res = run(tmp_path, doc=doc)
    assert codes(res) == ["PROMISE-UNPAID"]
    assert "lifetime" in res["findings"][0]["msg"] and "4 Cost" in res["findings"][0]["msg"]


def test_abstract_never_states_the_answer(tmp_path):
    doc = swap(DOC, " First-flush diversion removes most of the sediment load before storage. The review",
               " The review")
    res = run(tmp_path, doc=doc)
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("NOT-STATED", "C3")]
    assert "Abstract never states" in res["findings"][0]["msg"]


def test_claim_restated_outside_its_planned_places(tmp_path):
    doc = swap(DOC, "The operating cost is set by pump hours.",
               "Supply-side sizing reaches 90% reliability, and the operating cost is set by pump hours.")
    res = run(tmp_path, doc=doc)
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("RESTATED", "C2")]


def test_claims_without_markers_are_reported_as_unread(tmp_path):
    import re
    plan = re.sub(r"\n    marker: .*", "", PLAN)
    res = run(tmp_path, plan=plan)
    assert codes(res) == ["CLAIM-UNTRACED"] and res["claims_traced"] == 0


def test_claim_owner_must_exist(tmp_path):
    res = run(tmp_path, plan=swap(PLAN, 'owner: "2.2"\n    stated_in', 'owner: "2.7"\n    stated_in'))
    assert ("CLAIM-OWNER", "C2") in [(f["code"], f["where"]) for f in res["findings"]]


def test_conclusions_carry_a_citation(tmp_path):
    """A37: Conclusions restate what the body established, with no new source."""
    for cite in ("{Doe, 2024 #41}", "[12]", "(Doe et al., 2024)"):
        doc = swap(DOC, "First-flush diversion protects the filter.",
                   "First-flush diversion protects the filter %s." % cite)
        assert codes(run(tmp_path, doc=doc)) == ["CONCLUSION-CITES"], cite


# ---------------------------------------------- tables, figures and schemes ----

def test_owner_section_stops_citing_its_table(tmp_path):
    doc = swap(DOC, "ranks the four system types (Table 2).", "ranks the four system types.")
    res = run(tmp_path, doc=doc)
    assert codes(res) == ["DISPLAY-ELSEWHERE", "DISPLAY-OWNER-UNCITED"]


def test_new_figure_without_a_place_in_the_plan(tmp_path):
    doc = swap(DOC, "4.2 Operating cost", "Fig. 2. Capital cost against tank volume for two tank materials."
               "\n\n4.2 Operating cost")
    res = run(tmp_path, doc=doc)
    assert sorted((f["code"], f["where"]) for f in res["findings"]) == [("DISPLAY-COUNT", "manuscript"),
                                                                       ("DISPLAY-UNPLANNED", "Fig. 2")]


def test_planned_item_with_no_caption_yet(tmp_path):
    plan = swap(PLAN, "display:\n  - {id: \"Table 1\"",
                "display:\n  - {id: \"Fig. 2\", shows: \"cost against volume\", owner: \"4.1\", claims: [C1]}\n"
                "  - {id: \"Table 1\"")
    res = run(tmp_path, plan=plan)
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("DISPLAY-MISSING", "Fig. 2")]


def test_evidence_item_that_no_claim_uses(tmp_path):
    res = run(tmp_path, plan=swap(PLAN, 'owner: "2", role: overview}', 'owner: "2"}'))
    assert [(f["code"], f["where"]) for f in res["findings"]] == [("DISPLAY-NO-CLAIM", "Table 1")]


def test_key_claim_without_a_display_item(tmp_path):
    bare = swap(swap(PLAN, '    marker: "90% reliability"\n    display: ["Fig. 1"]',
                     '    marker: "90% reliability"'), 'owner: "2.2", claims: [C2]}', 'owner: "2.2", role: overview}')
    assert codes(run(tmp_path, plan=bare)) == ["CLAIM-NO-DISPLAY"]
    text_only = swap(bare, '    marker: "90% reliability"', '    marker: "90% reliability"\n    display: none')
    assert codes(run(tmp_path, plan=text_only)) == []


def test_a_body_sentence_opening_with_a_label_is_prose_not_a_caption(tmp_path):
    """`Table 5 ranks ...` can enter the body and read as a caption."""
    doc = swap(DOC, "The first cost comparison per cubic metre of delivered water ranks the four system "
               "types (Table 2).", "Table 2 ranks the four system types in the first cost comparison per "
               "cubic metre of delivered water.")
    (tmp_path / "m.md").write_text(doc, encoding="utf-8")
    d = ap.Doc(tmp_path / "m.md")
    assert d.captions["Table 2"]["text"].startswith("Table 2. Cost per cubic metre")
    assert d.cites(d.find("4"))["Table 2"] == 1


# ------------------------------- paragraphs written around a display item ----

ANCHORED_4 = ('  - {id: "4", job: "all systems on one cost basis", importance: A, words: 145, needs: ["2", "3"]}',
              '  - {id: "4", job: "all systems on one cost basis", importance: A, words: 145, needs: ["2", "3"],\n'
              '     display_anchored: true}')
THIRD = ("\n\nMaintenance visits are priced per call in every region surveyed, and the price of a call does not "
         "depend on the size of the tank or on the volume delivered in that year.")


def test_three_results_paragraphs_in_a_row_without_a_display_item(tmp_path):
    """In finished papers nearly every Results paragraph cites a display item and no run of three goes
    without one; a draft can have several such runs."""
    plan = swap(PLAN, *ANCHORED_4)
    res = run(tmp_path, plan=plan)
    assert "DISPLAY-UNANCHORED" not in codes(res)             # a run of two is a reading prompt
    row = res["anchoring"]["rows"][0]
    assert (row["label"], row["paras"], row["citing"], len(row["single"])) == ("4 Cost", 3, 1, 2)
    doc = swap(DOC, "in proportion to the volume delivered.", "in proportion to the volume delivered." + THIRD)
    hits = [f for f in run(tmp_path, doc=doc, plan=plan)["findings"] if f["code"] == "DISPLAY-UNANCHORED"]
    assert len(hits) == 1 and hits[0]["where"] == "4.1 Capital cost" and "3 consecutive" in hits[0]["msg"]
    cited = swap(doc, "The operating cost is set by pump hours.", "The operating cost is set by pump hours (Table 2).")
    assert "DISPLAY-UNANCHORED" not in codes(run(tmp_path, doc=cited, plan=plan))


def test_a_section_that_is_text_by_design_is_exempt_and_only_results_are_read_by_default(tmp_path):
    doc = swap(DOC, "in proportion to the volume delivered.", "in proportion to the volume delivered." + THIRD)
    assert run(tmp_path, doc=doc)["anchoring"]["rows"] == []   # no title says Results, no plan setting
    exempt = swap(swap(PLAN, *ANCHORED_4), 'importance: C, words: 30}', 'importance: C, words: 30, display_anchored: false}')
    assert "DISPLAY-UNANCHORED" not in codes(run(tmp_path, doc=doc, plan=exempt))
    titled = swap(doc, "4. Cost", "4. Results")
    res = run(tmp_path, doc=titled, plan=swap(PLAN, 'id: "4", job', 'id: "4", title: Results, job'))
    assert "DISPLAY-UNANCHORED" in codes(res)


def test_anchoring_runs_without_a_plan(tmp_path, capsys):
    m = tmp_path / "m.md"
    m.write_text(DOC, encoding="utf-8")
    assert ap.main(["anchoring", str(m)]) == 2               # nothing titled Results: BLIND, not a pass
    assert "BLIND" in capsys.readouterr().out
    m.write_text(swap(DOC, "4. Cost", "4. Results"), encoding="utf-8")
    assert ap.main(["anchoring", str(m)]) == 0
    assert "3 paragraphs,   1 cite" in capsys.readouterr().out
    assert ap.main(["anchoring", str(m), "--run", "2"]) == 1
    m.write_text(swap(DOC, "4. Cost", "4. Results").replace("in proportion to the volume delivered.",
                                                            "in proportion to the volume delivered." + THIRD),
                 encoding="utf-8")
    capsys.readouterr()
    assert ap.main(["anchoring", str(m), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [(r["label"], r["n"]) for r in data["runs"]] == [("4.1 Capital cost", 3)]


GA = '\ngraphical_abstract: {shows: "sizing decides the cost", claims: [C1, C2]}\n'


def test_graphical_abstract_shows_only_what_the_abstract_states(tmp_path):
    assert codes(run(tmp_path, plan=PLAN + GA)) == []
    doc = swap(DOC, "Supply-side sizing reaches 90% reliability with a tank one third smaller than demand-side "
               "sizing requires. First-flush", "First-flush")
    res = run(tmp_path, doc=doc, plan=PLAN + GA)
    assert ("GA-NOT-IN-ABSTRACT", "C2") in [(f["code"], f["where"]) for f in res["findings"]]
    assert codes(run(tmp_path, plan=PLAN + GA.replace("[C1, C2]", "[C9]"))) == ["GA-NO-CLAIM"]
    assert codes(run(tmp_path, plan=PLAN + GA.replace("claims: [C1, C2]", "claims: []"))) == ["GA-NO-CLAIM"]
    required = swap(PLAN, "limits: {abstract: 100, display_items: 4}",
                    "limits: {abstract: 100, display_items: 4, graphical_abstract: required}")
    assert codes(run(tmp_path, plan=required)) == ["GA-NO-CLAIM"]
    unread = swap(PLAN, '    marker: "90% reliability"\n', "") + GA
    assert "GA-NOT-IN-ABSTRACT" in codes(run(tmp_path, plan=unread))


# ------------------------------------------------------------------ style ----

def test_second_and_third_name_for_one_thing(tmp_path):
    """A19: one scenario can carry many names in a manuscript; here three."""
    doc = swap(swap(DOC, "Supply-side methods simulate", "Yield-based sizing and balance sizing simulate"),
               "because it uses the roof area", "because simulation sizing uses the roof area")
    res = run(tmp_path, doc=doc)
    assert codes(res) == ["ONE-NAME"] and len(res["findings"]) == 3
    assert "2.2 Supply-side methods x1" in res["findings"][0]["msg"]


def test_first_person_against_the_style_sheet(tmp_path):
    doc = swap(DOC, "Every system was recalculated", "We recalculated every system")
    res = run(tmp_path, doc=doc)
    assert codes(res) == ["PERSON"] and "4 Cost x1" in res["findings"][0]["msg"]
    assert codes(run(tmp_path, doc=doc, plan=swap(PLAN, "person: no-we", "person: we"))) == []


def test_a_section_written_unlike_the_rest_is_a_prompt_not_a_finding(tmp_path):
    """A62 (as narrowed): a rate never justifies a cut, but a section whose form differs from its
    siblings is worth reading. Exact test, corrected for the number of tests, counts printed."""
    hedged = " ".join("The filter may last %d years in this climate zone." % n for n in range(3, 27))
    plain = " ".join("The tank holds %d cubic metres in this design case." % n for n in range(3, 27))
    doc = swap(swap(DOC, "Chlorination or ultraviolet", hedged + " Chlorination or ultraviolet"),
               "Its weakness is that", plain + " Its weakness is that")
    res = run(tmp_path, doc=doc, plan=swap(PLAN, 'confirmed: "240101"\n', "status: draft\n"))
    prompts = res["style"]["prompts"]
    assert [(p["label"], p["metric"]) for p in prompts] == [("3 Treatment", "hedged")]
    assert prompts[0]["here"] == "24/28"
    methods = swap(doc, "3. Treatment", "3. Methods")
    labels = [p["label"] for p in run(tmp_path, doc=methods)["style"]["prompts"]]
    assert "3 Methods" not in labels                      # a Methods section is never compared
    assert "STYLE" not in " ".join(codes(res))            # reading prompt only
    assert run(tmp_path)["style"]["prompts"] == []       # short sections are not tested


def test_exact_test_values():
    assert ap.fisher_two_sided(3, 0, 0, 3) == pytest.approx(0.1)
    assert ap.fisher_two_sided(1, 9, 11, 3) == pytest.approx(0.002759, abs=1e-5)
    assert ap.fisher_two_sided(0, 0, 4, 5) == 1.0


# ------------------------------------------------------ budget, brief, init ----

def test_budget_recommendation_follows_importance_and_keeps_confirmed_targets(tmp_path):
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(swap(PLAN, 'confirmed: "240101"\n', ""), encoding="utf-8")
    doc = ap.Doc(tmp_path / "m.md")
    rows = {r["label"].split()[0]: r for r in ap.recommend(ap.View(ap.load_plan(tmp_path / "p.yaml"), doc),
                                                           total=1000)}
    assert rows["4"]["recommended"] > rows["3"]["recommended"] > rows["1"]["recommended"]
    assert rows["4.1"]["recommended"] > rows["4.2"]["recommended"]
    tops = sum(rows[k]["recommended"] for k in "12345")
    assert abs(tops - 1000) <= 30
    import re
    flat = re.sub(r"importance: [ABC], words", "words", swap(PLAN, 'confirmed: "240101"\n', ""))
    (tmp_path / "p.yaml").write_text(flat, encoding="utf-8")      # sections carry no importance:
    rows = {r["label"].split()[0]: r for r in ap.recommend(ap.View(ap.load_plan(tmp_path / "p.yaml"), doc),
                                                           total=1000)}    # the claims alone decide
    assert rows["4"]["recommended"] > rows["3"]["recommended"] > rows["1"]["recommended"]
    assert rows["4"]["weight"] == 3.5 and rows["3"]["weight"] == 2.5 and rows["1"]["weight"] == 1.0
    part = swap(swap(PLAN, 'confirmed: "240101"\n', ""), "importance: C, words: 130}",
                'importance: C, words: 130, confirmed: "240101"}')
    (tmp_path / "p.yaml").write_text(part, encoding="utf-8")
    rows = {r["label"].split()[0]: r for r in ap.recommend(ap.View(ap.load_plan(tmp_path / "p.yaml"), doc),
                                                           total=1000)}
    assert rows["1"]["recommended"] == 130 and rows["1"]["fixed"]
    assert abs(sum(rows[k]["recommended"] for k in "12345") - 1000) <= 30


def test_brief_shows_what_the_section_has_to_hold(tmp_path, capsys):
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    (tmp_path / "p.yaml").write_text(PLAN, encoding="utf-8")
    rc = ap.main(["brief", str(tmp_path / "m.md"), "--plan", str(tmp_path / "p.yaml"), "4"])
    out = capsys.readouterr().out
    assert rc == 0
    for needle in ("job: all systems on one cost basis", "target 145", "* 2 Storage sizing", "* 3 Treatment",
                   "introduces first-flush diversion", "C1 [A]", "scope `per cubic metre of delivered water`",
                   "Table 2", "cited x1 here", "hands over to: 5 Conclusions", "write `supply-side sizing`",
                   "sub 4.1 Capital cost", '1 Introduction         "This review gives the first cost'):
        assert needle in out, needle
    rc = ap.main(["brief", str(tmp_path / "m.md"), "--plan", str(tmp_path / "p.yaml"), "5"])
    out = capsys.readouterr().out
    assert "claims only stated here, one sentence each" in out and "C2 [A]" in out
    assert ap.main(["brief", str(tmp_path / "m.md"), "--plan", str(tmp_path / "p.yaml"), "9.9"]) == 2


def test_init_drafts_a_plan_the_checker_can_read(tmp_path, capsys):
    import yaml
    (tmp_path / "m.md").write_text(DOC, encoding="utf-8")
    out = tmp_path / "ARGUMENT_PLAN.yaml"
    assert ap.main(["init", str(tmp_path / "m.md")]) == 0
    draft = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert draft["status"] == "draft"
    assert [s["id"] for s in draft["sections"]] == ["Abstract", "1", "2", "2.1", "2.2", "3", "4", "4.1", "4.2", "5"]
    assert draft["sections"][3]["title"] == "Demand-side methods"
    owners = {d["id"]: d["owner"] for d in draft["display"]}
    assert owners == {"Table 1": "2", "Fig. 1": "2.2", "Scheme 1": "3", "Table 2": "4"}
    by_owner = {c["owner"]: c for c in draft["claims"]}
    assert by_owner["2.2"]["importance"] == "A" and by_owner["2.2"]["display"] == ["Fig. 1"]
    imp = {s["id"]: s.get("importance") for s in draft["sections"]}
    assert imp["2"] == "A" and imp["1"] == "C"
    assert draft["style"]["person"] == "no-we"
    text = out.read_text(encoding="utf-8")
    assert "# Priority claims" in text and "No review has compared the systems on one basis" in text
    assert ap.main(["init", str(tmp_path / "m.md")]) == 1          # never overwrites a plan
    capsys.readouterr()
    assert ap.main(["check", str(tmp_path / "m.md"), "--plan", str(out)]) == 1   # a draft is not a pass
    assert "PLAN-UNCONFIRMED" in capsys.readouterr().out


# ---------------------------------------------------------------- CLI, docx ----

def test_cli_exit_codes_and_section_scope(tmp_path, capsys):
    m, p = tmp_path / "m.md", tmp_path / "p.yaml"
    m.write_text(swap(DOC, "Every system was recalculated", "We recalculated every system"), encoding="utf-8")
    p.write_text(PLAN, encoding="utf-8")
    args = ["--plan", str(p), "--tol-words", "20"]
    assert ap.main(["check", str(m)] + args) == 1
    assert "[baseline] none: LENGTH-DRIFT was not checked" in capsys.readouterr().out
    assert ap.main(["check", str(m)] + args + ["--section", "2"]) == 0
    assert ap.main(["check", str(m)] + args + ["--section", "4"]) == 1
    capsys.readouterr()
    assert ap.main(["check", str(m)] + args + ["--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [f["code"] for f in data["findings"]] == ["PERSON"]
    assert ap.main(["check", str(tmp_path / "absent.md")] + args) == 2
    assert ap.main(["check", str(m), "--plan", str(tmp_path / "absent.yaml")]) == 2
    p.write_text("sections: [oops", encoding="utf-8")
    assert ap.main(["check", str(m), "--plan", str(p)]) == 2
    (tmp_path / "flat.md").write_text("One paragraph and no heading anywhere in this file.", encoding="utf-8")
    p.write_text(PLAN, encoding="utf-8")
    assert ap.main(["check", str(tmp_path / "flat.md"), "--plan", str(p)]) == 2


def test_a_plan_that_cannot_be_read_is_blind_with_the_field_named(tmp_path, capsys):
    m, p = tmp_path / "m.md", tmp_path / "p.yaml"
    m.write_text(DOC, encoding="utf-8")
    for old, new, needle in (('marker: "90% reliability"', 'marker: "90% (reliability"', "claim C2: `marker`"),
                             ("importance: B, words: 65", "importance: high, words: 65", "section 3: importance"),
                             ("importance: C, words: 130", "importance: C, words: about 130", "section 1: `words`")):
        p.write_text(swap(PLAN, old, new), encoding="utf-8")
        assert ap.main(["check", str(m), "--plan", str(p)]) == 2
        assert needle in capsys.readouterr().out, needle


def test_singular_and_plural_section_names_meet(tmp_path):
    doc = swap(DOC, "5. Conclusions", "5. Conclusion")
    plan = swap(swap(PLAN, 'stated_in: [Abstract, "1", "5"]', "stated_in: [Abstract, \"1\", Conclusions]"),
                '{id: "5", job', "{id: Conclusions, job")
    assert codes(run(tmp_path, doc=doc, plan=plan)) == []


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats"
                   ".org/package/2006/content-types'/>")
        z.writestr("word/document.xml", "<?xml version='1.0'?><w:document xmlns:w='%s'><w:body>%s</w:body>"
                   "</w:document>" % (W, body))


def _p(text, style=None, sup=None):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    tail = ('<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>%s</w:t></w:r>' % sup) if sup else ""
    return "<w:p>%s<w:r><w:t xml:space='preserve'>%s</w:t></w:r>%s</w:p>" % (ppr, text, tail)


def test_docx_counts_prose_only(tmp_path):
    """Table cells, captions with their panel lines, superscript citations, unformatted EndNote
    markers and tracked deletions are not prose words; an unnumbered heading is found by its style."""
    body = (_p("Abstract") + _p("Tanks store roof runoff for the dry season in this short abstract.")
            + _p("Storage sizing", style="Heading1")
            + _p("Supply-side sizing needs the smaller tank {Doe, 2024 #41} in every case", sup="12,13")
            + "<w:p><w:r><w:t>Table 1 lists the methods</w:t></w:r>"
              "<w:del><w:r><w:delText> and four words more</w:delText></w:r></w:del></w:p>"
            + _p("Table 1. Sizing methods.")
            + "<w:tbl><w:tr><w:tc>%s</w:tc><w:tc>%s</w:tc></w:tr></w:tbl>"
              % (_p("Method one two three"), _p("Data four five six seven"))
            + _p("Demand side", style="Heading2") + _p("Demand-side sizing counts dry days only.")
            + _p("Fig. 1. Reliability against volume.") + _p("(a) Small roof with four people.")
            + _p("Cost", style="Heading1") + _p("Cost falls with tank volume in every type."))
    _docx(tmp_path / "m.docx", body)
    d = ap.Doc(tmp_path / "m.docx")
    assert [(d.label(s["i"]), s["depth"]) for s in d.secs[1:]] == [("Abstract", 1), ("Storage sizing", 1),
                                                                   ("Demand side", 2), ("Cost", 1)]
    sizing = d.find("Storage sizing")
    assert d.own_words(sizing) == 9 + 5 and d.words(sizing) == 14 + 6
    assert d.secs[sizing]["table_words"] == 9 and d.secs[sizing]["cap_words"] == 4
    assert d.secs[d.find("Demand side")]["cap_words"] == 5 + 6
    assert d.cites(sizing) == {"Table 1": 1}
    assert sorted(d.captions) == ["Fig. 1", "Table 1"]


def test_paper_profile_supplies_plan_manuscript_and_canonical_baseline(tmp_path, monkeypatch, capsys):
    """With --paper, the plan comes from the paper folder and a branch is compared with the canonical."""
    prof_dir, home = tmp_path / "profiles", tmp_path / "home"
    folder = home / "papers" / "demo"
    (folder / "manuscript").mkdir(parents=True)
    prof_dir.mkdir()
    (prof_dir / "demo.yaml").write_text(
        "id: demo\nfolder_glob: papers/demo\nkind: review\nlang: en\nversion_dir: manuscript\n"
        "limits: {abstract: 80}\nargument_plan: PLAN.yaml\n"
        "roles:\n  main: '^Demo_Main\\.md$'\n  branch: '^work_(?P<ver>\\d{6})_r(?P<rev>\\d+)\\.md$'\n",
        encoding="utf-8")
    monkeypatch.setattr(pp, "PROFILE_DIR", prof_dir)
    monkeypatch.setenv("PAPER_PROFILE_HOME", str(home))
    assert pp.validate() == []
    (folder / "PLAN.yaml").write_text(swap(PLAN, "limits: {abstract: 100, display_items: 4}", "limits: {}"),
                                      encoding="utf-8")
    grown = swap(DOC, "stays partly empty under a small roof.",
                 "stays partly empty under a small roof." + "".join(GROWTH_STEPS))
    (folder / "manuscript" / "work_240101_r2.md").write_text(grown, encoding="utf-8")
    monkeypatch.setattr(pp, "current", lambda prof: {"main": "Demo_Main.md", "branch": "work_240101_r2.md"})
    (folder / "manuscript" / "Demo_Main.md").write_text(DOC, encoding="utf-8")
    rc = ap.main(["check", str(folder / "manuscript" / "work_240101_r2.md"), "--paper", "demo",
                  "--growth-words", "40"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "[baseline] %s" % (folder / "manuscript" / "Demo_Main.md") in out
    assert "LENGTH-DRIFT" in out and "2 Storage sizing: 180 ->" in out
    assert "Abstract: 89 words against a limit of 80" in out        # the profile's journal limit
    rc = ap.main(["check", "--paper", "demo"])                       # no docx named: the canonical itself
    out = capsys.readouterr().out
    assert "[docx] %s" % (folder / "manuscript" / "Demo_Main.md") in out and "LENGTH-DRIFT was not checked" in out
