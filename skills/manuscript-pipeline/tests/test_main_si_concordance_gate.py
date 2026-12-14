"""main_si_concordance.py: Main vs SI wording on rate-law terms (flag one-sided terms and opposite polarity)."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import main_si_concordance as msc  # noqa: E402
from _msa_docx import make_docx  # noqa: E402


def run(main_doc, si_doc, *extra):
    return subprocess.run([sys.executable, str(SCRIPTS / "main_si_concordance.py"), str(main_doc), str(si_doc), *extra],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_opposite_polarity_is_flagged_with_contradiction_message(tmp_path):
    m = make_docx(tmp_path / "m.docx", ["MDH follows a reversible ordered Bi-Bi mechanism."])
    s = make_docx(tmp_path / "s.docx", ["MDH follows an irreversible ordered Bi-Bi mechanism."])
    r = run(m, s)
    assert r.returncode == 1
    assert "[CONTRADICTION]" in r.stdout


def test_agreement_passes(tmp_path):
    text = ["MDH follows a reversible ordered Bi-Bi mechanism with a Haldane constraint."]
    m = make_docx(tmp_path / "m.docx", text)
    s = make_docx(tmp_path / "s.docx", text)
    r = run(m, s)
    assert r.returncode == 0 and "[OK]" in r.stdout


def test_term_present_on_one_side_only_is_flagged(tmp_path):
    m = make_docx(tmp_path / "m.docx", ["The Haldane relationship constrains the parameters."])
    s = make_docx(tmp_path / "s.docx", ["Kinetics were measured at 30 C."])
    r = run(m, s, "--terms", "Haldane")
    assert r.returncode == 1 and "present on only ONE side" in r.stdout
    assert run(m, m, "--terms", "Haldane").returncode == 0


def test_terms_override_limits_the_probe(tmp_path):
    m = make_docx(tmp_path / "m.docx", ["A reversible step."])
    s = make_docx(tmp_path / "s.docx", ["An irreversible step."])
    # polarity check still runs, probe list only changes the term table
    assert run(m, s, "--terms", "glucose").returncode == 1


def test_unreadable_input_is_an_error_not_a_pass(tmp_path):
    m = make_docx(tmp_path / "m.docx", ["text"])
    assert run(m, tmp_path / "missing.docx").returncode == 2
    assert run(m, m).returncode in (0, 1)
    assert subprocess.run([sys.executable, str(SCRIPTS / "main_si_concordance.py")],
                          capture_output=True, text=True).returncode == 2


def test_contexts_returns_bounded_snippets():
    text = "alpha reversible beta. " * 10
    got = msc.contexts(text, "reversible", width=5, limit=3)
    assert len(got) == 3 and all("reversible" in g for g in got)
    assert msc.contexts("nothing here", "Haldane") == []
