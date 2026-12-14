# lang-gate: skip-file  (test data carries seeded errors on purpose)
"""CLI exit contract (0 clean / 1 findings / 2 BLIND), JSON output, fix dry-run vs --apply."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "lang_gate.py"


def run(*args):
    p = subprocess.run([sys.executable, str(CLI), *map(str, args)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


def write(p: Path, text: str) -> Path:
    p.write_text(text, encoding="utf-8", newline="")
    return p


def test_clean_file_exits_0(tmp_path):
    f = write(tmp_path / "clean.md", "# Title\n\nThe enzyme was purified. 효소를 정제했다.\n")
    code, out = run("check", f)
    assert code == 0, out
    assert "1 file(s) checked" in out


def test_findings_exit_1(tmp_path):
    f = write(tmp_path / "bad.md", "The colour changed. 반응이 시작되요.\n")
    code, out = run("check", f)
    assert code == 1 and "en-british" in out and "ko-doe-dwae" in out


def test_foreign_script_exit_1_even_with_fail_on_critical(tmp_path):
    f = write(tmp_path / "jp.md", "Line " + "".join(map(chr, (0x3053, 0x308C))) + "\n")
    code, out = run("check", f, "--fail-on", "critical")
    assert code == 1 and "CRITICAL foreign-script" in out
    g = write(tmp_path / "warn.md", "The colour changed.\n")
    assert run("check", g, "--fail-on", "critical")[0] == 0


@pytest.mark.parametrize("setup", ["empty_dir", "missing", "only_skipped", "binary_ext"])
def test_blind_exits_2(tmp_path, setup):
    if setup == "empty_dir":
        target = tmp_path
    elif setup == "missing":
        target = tmp_path / "nope.md"
    elif setup == "only_skipped":
        target = write(tmp_path / "s.md", "<!-- lang-gate: skip-file -->\nThe colour.\n")
    else:
        (tmp_path / "img.png").write_bytes(b"\x89PNG")
        target = tmp_path
    code, out = run("check", target)
    assert code == 2, out
    assert "BLIND" in out


def test_json_output_parses(tmp_path):
    f = write(tmp_path / "a.md", "The colour changed.\n")
    code, out = run("check", f, "--format", "json")
    d = json.loads(out)
    assert code == 1 and d["counts"]["WARNING"] == 1
    assert d["findings"][0]["fix"] == "color" and d["findings"][0]["certain"] is True


def test_fix_dry_run_does_not_write(tmp_path):
    f = write(tmp_path / "a.md", "The colour changed.\n")
    code, out = run("fix", f)
    assert code == 1 and "+The color changed." in out
    assert f.read_text(encoding="utf-8") == "The colour changed.\n"


def test_fix_apply_writes_only_certain_and_never_code_or_quotes(tmp_path):
    src = ("The colour and grey bars.\r\n"
           "반응이 시작되요. 효소을 넣었다.\r\n"
           "```\r\ncolour = 1\r\n```\r\n"
           'Title: "Colour of behaviour".\r\n'
           "Müller et al. (2020) optimised the titre.\r\n")
    f = write(tmp_path / "a.md", src)
    code, _ = run("fix", f, "--apply")
    assert code == 0
    with open(f, encoding="utf-8", newline="") as fh:
        new = fh.read()
    assert new.startswith("The color and gray bars.\r\n")
    assert "반응이 시작돼요. 효소을 넣었다." in new          # 효소을 is review-only
    assert "colour = 1" in new and '"Colour of behaviour"' in new
    assert "optimised the titre" in new                       # citation line untouched
    assert new.count("\r\n") == src.count("\r\n")             # newline style kept
    # second run: the certain findings are gone
    code, out = run("fix", f)
    assert "(no certain fixes)" in out


def test_text_subcommand_and_stdin():
    code, out = run("text", "Plain English and 한국어 only.")
    assert code == 0
    p = subprocess.run([sys.executable, str(CLI), "text", "-"], input="몇일 뒤",
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 1 and "며칠" in p.stdout


def test_pragmas(tmp_path):
    f = write(tmp_path / "p.md",
              "The colour.  <!-- lang-gate: ignore -->\n"
              "<!-- lang-gate: off -->\nThe grey.\n<!-- lang-gate: on -->\n"
              "Kana " + "".join(map(chr, (0x3053, 0x308C))) + " <!-- lang-gate: off -->\n"
              "Again " + "".join(map(chr, (0x3053, 0x308C))) + " <!-- lang-gate: allow-foreign -->\n")
    code, out = run("check", f, "--format", "json")
    d = json.loads(out)
    assert [(x["line"], x["category"]) for x in d["findings"]] == [(5, "foreign-script")]
