"""cohesion_lint.py: ranks paragraphs by unlinked / vague / bare-demonstrative prose."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cohesion_lint as cl  # noqa: E402

OPTS = {"connective_rate": 0.3, "connective_min": 2, "run_min": 3, "pronouns": False, "min_score": 3}

PLAIN = ("The reactor held 5 L. Cells were grown at 30 C. Glucose was fed at 2 g/L. "
         "Samples were taken hourly. Titers were measured by HPLC.")
LINKED = ("The reactor held 5 L of culture. Because the culture was fed glucose, the cells grew "
          "quickly. Growth of the cells raised the oxygen demand. This demand was met by agitation.")
OVER = ("The yield fell, however, and the titer fell, therefore the cost rose. Thus the margin "
        "shrank. Moreover the volume rose. Consequently the price rose. Hence demand fell.")


def ids(sentence):
    return [v for v, _ in cl.vague_hits(sentence)]


def test_unlinked_sequence_is_flagged_and_linked_prose_is_not():
    r = cl.analyse_paragraph(PLAIN, OPTS)
    assert len(r["unlinked_runs"]) == 1 and r["score"] >= 3
    r2 = cl.analyse_paragraph(LINKED, OPTS)
    assert r2["unlinked_runs"] == [] and r2["score"] < 3


def test_connective_budget_ceiling():
    assert cl.analyse_paragraph(OVER, OPTS)["conn_over"] >= 1
    assert cl.analyse_paragraph(LINKED, OPTS)["conn_over"] == 0
    assert len(cl.POOL_RE.findall("The pH fell, so growth stopped, so that we added base.")) == 1


def test_bare_demonstrative_openers():
    assert cl.bare_pronoun_open("This indicates that the rate falls.") == "This"
    assert cl.bare_pronoun_open("It also lowers the rate of the reaction.") == "It"
    assert cl.bare_pronoun_open("This process lowers the rate.") is None
    assert cl.count_demonstratives("These titers matched those of the control.") == 2
    assert cl.count_demonstratives("Sugars such as glucose rose.") == 0
    assert cl.count_demonstratives("We found that the yield rose.") == 0


def test_vague_expression_hits_and_clean_counterparts():
    assert "various" in ids("Various enzymes were tested.")
    assert "significant" in ids("The increase was significant.")
    assert "significant" not in ids("The increase was significant (p < 0.01).")
    assert "hedge-stack" in ids("This may possibly reflect a lower uptake.")
    assert any(v.startswith("unanchored") for v in ids("The titer was high in the reactor."))
    assert not any(v.startswith("unanchored") for v in ids("The titer was higher than the control, 12 vs 9 mM."))


def test_profile_pronoun_switch_and_short_paragraph():
    text = "The cell grew. Its titer rose in the tank. The tank held 5 L."
    assert cl.analyse_paragraph(text, dict(OPTS, pronouns=True))["pronoun_sentences"]
    assert not cl.analyse_paragraph(text, OPTS)["pronoun_sentences"]
    assert cl.analyse_paragraph("Only one sentence here today.", OPTS) is None


def test_heading_detection():
    assert cl.heading_level("3.2 Effect of pH on the cascade") == 2
    assert cl.heading_level("Conclusions") == 1
    assert cl.heading_level("The yield rose to 80% at pH 7.") == 0
    assert cl.heading_level("50 mM phosphate buffer") == 0


def test_structure_pass_boundary_thin_and_drift():
    items = [("1. Introduction", False),
             ("Ethanol is released in large amounts by yeast fermentation of the feedstock. "
              "The fermentation broth carries acetate and glycerol beside the ethanol.", False),
             ("Acetate and glycerol in the broth inhibit the dehydrogenase that follows. "
              "Distillation removes both. The treated broth supports full conversion of ethanol.", False),
             ("Membrane reactors retain cofactors behind a charged film. Retention above 99% was "
              "reported for NADH at neutral pH. Loss per residence time stays below 1%.", False)]
    blocks = cl.to_blocks(items, 10)
    by = {r["index"]: r for r in cl.run(blocks, dict(OPTS, structure=True))["rows"]}
    assert by[1]["thin"] and by[2]["boundary"] != "BOUNDARY" and by[3]["boundary"] == "BOUNDARY"
    drift = ("Enzyme stability limits the process. Glucose was fed at 2 g/L. Samples were taken "
             "hourly. Titers were measured by HPLC. Agitation was held at 300 rpm.")
    assert cl.run([drift], dict(OPTS, structure=True))["rows"][0]["drift"] is not None
    held = ("Enzyme stability limits the process. The enzyme lost half its activity in 2 h. "
            "Stability rose when glycerol was added. The stabilized enzyme ran for 10 h.")
    assert cl.run([held], dict(OPTS, structure=True))["rows"][0]["drift"] is None


def _cli(*a):
    return subprocess.run([sys.executable, str(SCRIPTS / "cohesion_lint.py"), *map(str, a)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_cli_exit_codes(tmp_path):
    bad = tmp_path / "bad.md"
    bad.write_text(PLAIN + "\n\n" + OVER + "\n", encoding="utf-8")
    good = tmp_path / "good.md"
    good.write_text(LINKED + "\n", encoding="utf-8")
    assert _cli(bad, "--min-words", 5, "--no-structure").returncode == 1
    r = _cli(good, "--min-words", 5, "--no-structure", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["flagged"] == 0
    blank = tmp_path / "blank.md"
    blank.write_text("Short.\n", encoding="utf-8")
    assert _cli(blank).returncode == 2
    assert _cli(tmp_path / "missing.md").returncode == 2
