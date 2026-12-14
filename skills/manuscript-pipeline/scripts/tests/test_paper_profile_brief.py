"""Tests for `paper_profile.py brief`: temp folder + temp profile.

The script is pointed at the fixtures through PAPER_PROFILE_DIR / PAPER_PROFILE_HOME."""
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "paper_profile.py"

PROFILE = """id: tp
folder_glob: "papers/tp"
kind: review
lang: en
version_dir: manuscript
roles:
  main: '^Main\\.docx$'
  branch: '^work_(?P<ver>\\d{6})_[A-Za-z0-9_]*?_?r(?P<rev>\\d+)\\.docx$'
manifest: MANIFEST.md
decisions:
  - "240102: closed decision"
  - "OPEN, author decision: something pending"
"""


def _setup(tmp_path, branches, main_bytes, manifest=True):
    home = tmp_path / "home"
    ms = home / "papers" / "tp" / "manuscript"
    ms.mkdir(parents=True)
    (ms / "Main.docx").write_bytes(main_bytes)
    for name, data in branches.items():
        (ms / name).write_bytes(data)
    if manifest:
        (home / "papers" / "tp" / "MANIFEST.md").write_text(
            "# log\n\nCurrent canonical: Main.docx (r2)\nother\n", encoding="utf-8")
    prof = tmp_path / "profiles"
    prof.mkdir()
    (prof / "tp.yaml").write_text(PROFILE, encoding="utf-8")
    return home, prof


def _run(home, prof, *args):
    env = dict(os.environ, PAPER_PROFILE_DIR=str(prof), PAPER_PROFILE_HOME=str(home),
               PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPT), "brief", "tp", *args],
                       capture_output=True, env=env, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout


def test_happy_path_main_equals_newest(tmp_path):
    home, prof = _setup(tmp_path, {"work_240101_a_r1.docx": b"old",
                                   "work_240102_b_r2.docx": b"MAIN"}, b"MAIN")
    code, out = _run(home, prof)
    assert code == 0, out
    assert "main_equals: work_240102_b_r2.docx" in out
    assert "open_branches: 0" in out
    assert "newest_branch: work_240102_b_r2.docx" in out
    assert "manifest_head: Current canonical" in out
    assert "OPEN, author decision" in out


def test_open_branches_after_promotion(tmp_path):
    home, prof = _setup(tmp_path, {"work_240101_a_r1.docx": b"old",
                                   "work_240102_b_r2.docx": b"MAIN",
                                   "work_240103_c_r3.docx": b"new3",
                                   "work_240104_d_r10.docx": b"new10"}, b"MAIN")
    code, out = _run(home, prof)
    assert code == 1
    assert "main_equals: work_240102_b_r2.docx" in out
    assert "open_branches: 2 work_240103_c_r3.docx, work_240104_d_r10.docx" in out
    assert "newest_branch: work_240104_d_r10.docx" in out  # numeric, not lexical, rev order


def test_main_matches_no_branch(tmp_path):
    home, prof = _setup(tmp_path, {"work_240101_a_r1.docx": b"x"}, b"MAIN")
    code, out = _run(home, prof)
    assert code == 1
    assert "main_equals: none" in out
    assert "open_branches: unknown (main matches no branch)" in out


def test_missing_folder_is_blind(tmp_path):
    home, prof = _setup(tmp_path, {}, b"M")
    (tmp_path / "empty").mkdir()
    code, out = _run(tmp_path / "empty", prof)
    assert code == 2
    assert "folder: NOT FOUND" in out


def test_manifest_missing_still_prints(tmp_path):
    home, prof = _setup(tmp_path, {"work_240101_a_r1.docx": b"MAIN"}, b"MAIN", manifest=False)
    code, out = _run(home, prof)
    assert code == 0
    assert "manifest_head: manifest missing" in out


def test_json_parses(tmp_path):
    home, prof = _setup(tmp_path, {"work_240101_a_r1.docx": b"MAIN"}, b"MAIN")
    code, out = _run(home, prof, "--json")
    data = json.loads(out)
    assert code == 0 and data["exit_code"] == 0
    assert data["main_equals"] == "work_240101_a_r1.docx"
    assert data["decisions_open"][0].startswith("OPEN")
