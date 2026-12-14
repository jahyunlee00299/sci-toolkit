"""proposal_lint.py: candidate wording is checked before it is shown to the author."""
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "proposal_lint.py"
sys.path.insert(0, str(SCRIPT.parent))
import proposal_lint  # noqa: E402


def run(text, *args):
    p = subprocess.run([sys.executable, str(SCRIPT), *args], input=text.encode("utf-8"),
                       capture_output=True, timeout=180)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def test_rejected_term_literal_respects_word_boundary():
    terms = [{"term": "best suited to", "date": "240103", "why": "overclaim"}]
    assert len(proposal_lint.rejected_hits("It is Best Suited To pentoses.", terms)) == 1
    assert proposal_lint.rejected_hits("It is best suited together.", terms) == []


def test_rejected_term_regex_and_use_instead():
    terms = [{"term": r"\b(a|an|the) (later|earlier) ([a-z-]+ )?cascade", "regex": True,
              "use_instead": "name the study"}]
    hits = proposal_lint.rejected_hits("An earlier dehydrogenase cascade gave 70.0%.", terms)
    assert [h["matched"] for h in hits] == ["An earlier dehydrogenase cascade"]
    assert hits[0]["use_instead"] == "name the study"
    assert proposal_lint.rejected_hits("Xu et al. (2024) ran the cascade.", terms) == []


def test_malformed_entry_is_an_error_not_a_pass():
    try:
        proposal_lint.rejected_hits("text", [{"why": "no term"}])
    except ValueError:
        return
    raise AssertionError("an entry without 'term' must not be skipped silently")


def _profile_env(tmp_path):
    prof = tmp_path / "profiles"
    prof.mkdir()
    (prof / "tp.yaml").write_text(
        "id: tp\nfolder_glob: 'nowhere'\nkind: research\nlang: en\n"
        "rejected_terms:\n"
        "  - {term: 'workarounds', why: 'vague', date: '240104'}\n"
        "  - {term: '\\b(a|an|the) (later|earlier) ([a-z-]+ )?cascade', regex: true, why: 'name the study'}\n",
        encoding="utf-8")
    return dict(os.environ, PAPER_PROFILE_DIR=str(prof), PYTHONIOENCODING="utf-8")


def run_env(env, text, *args):
    p = subprocess.run([sys.executable, str(SCRIPT), *args], input=text.encode("utf-8"),
                       capture_output=True, timeout=180, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def test_cli_profile_flags_rejected_words(tmp_path):
    env = _profile_env(tmp_path)
    code, out = run_env(env, "A later cascade reached 70.0% pyruvate and the workarounds differ.",
                        "--paper", "tp", "--json")
    d = json.loads(out)
    assert code == 1 and d["status"] == "findings"
    assert {h["matched"].lower() for h in d["profile"]} == {"a later cascade", "workarounds"}


def test_cli_citation_sentence_is_clean(tmp_path):
    """A plain cited sentence with no rejected word and no AI tell exits 0."""
    env = _profile_env(tmp_path)
    code, out = run_env(env, "Xu et al. (2024) reached 9.0 g/L lactate without a phosphorylation step.",
                        "--paper", "tp")
    assert code == 0, out


def test_cli_blind_paths(tmp_path):
    env = _profile_env(tmp_path)
    assert run_env(env, "", "--paper", "tp")[0] == 2
    assert run_env(env, "some text here", "--paper", "no-such-paper")[0] == 2


def test_self_test_passes():
    assert subprocess.run([sys.executable, str(SCRIPT), "--self-test"], capture_output=True).returncode == 0
