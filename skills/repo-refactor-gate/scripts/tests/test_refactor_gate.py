"""Tests for the three read-only gate scripts, on throwaway git repos built from code."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=A. Author", "-c",
                    "user.email=author@example.org", *args],
                   check=True, capture_output=True, text=True)


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    return repo


def commit(repo, files, msg="c"):
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        git(repo, "add", name)
    git(repo, "commit", "-m", msg)


def run(script, *args):
    p = subprocess.run([sys.executable, str(HERE / script), *args],
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout, p.stderr


def test_non_git_dir_is_blind(tmp_path):
    for s in ("harness_doctor.py", "branch_triage.py", "refactor_scan.py"):
        rc, _, err = run(s, "--repo", str(tmp_path))
        assert rc == 2 and "BLIND" in err


def test_refactor_scan_shapes_and_untested(tmp_path):
    repo = make_repo(tmp_path)
    body = "\n".join(f"    def m{i}(self):\n        return {i}" for i in range(40))
    commit(repo, {
        "pkg/big_class.py": "class Big:\n" + body + "\n",
        "pkg/procedural.py": "\n".join(f"def f{i}():\n" + "    x = 1\n" * 8 + f"    return {i}\n" for i in range(12)),
        "tests/test_other.py": "def test_x():\n    assert True\n",
    })
    rc, out, _ = run("refactor_scan.py", "--repo", str(repo), "--long", "50", "--json")
    rep = json.loads(out)
    shapes = {Path(r["path"]).stem: r["shape"] for r in rep["files"]}
    assert shapes["big_class"].startswith("collaborator split")
    assert shapes["procedural"].startswith("function-module split")
    assert rc == 1 and rep["long_untested"] == 2


def test_branch_triage_fast_forward_and_diverged(tmp_path):
    repo = make_repo(tmp_path)
    commit(repo, {"a.py": "def keep():\n    return 1\n"})
    git(repo, "switch", "-c", "ff")
    commit(repo, {"b.py": "def extra():\n    return 2\n"})
    git(repo, "switch", "main")
    git(repo, "switch", "-c", "div")
    commit(repo, {"c.py": "def other():\n    return 3\n"})
    git(repo, "switch", "main")
    commit(repo, {"d.py": "def later():\n    return 4\n"})
    rc, out, _ = run("branch_triage.py", "--repo", str(repo), "--base", "main", "--json")
    rows = {r["branch"]: r for r in json.loads(out)["branches"]}
    assert rows["div"]["proposal"].startswith("cherry-pick")
    assert not rows["div"]["fast_forward"]
    assert rc == 1


def test_branch_triage_relocated_name_is_benign(tmp_path):
    repo = make_repo(tmp_path)
    commit(repo, {"old.py": "class K:\n    def _pick(self):\n        return 1\n"})
    git(repo, "switch", "-c", "move")
    commit(repo, {"old.py": "class K:\n    pass\n",
                  "new.py": "class Sel:\n    def pick(self):\n        return 1\n"})
    rc, out, _ = run("branch_triage.py", "--repo", str(repo), "--base", "main", "--json")
    row = json.loads(out)["branches"][0]
    assert row["removed_classified"]["real"] == []
    assert "_pick" in row["removed_classified"]["relocated"]
    assert row["proposal"].startswith("merge (fast-forward)")
    assert rc == 0


def test_harness_doctor_no_tests_is_blind(tmp_path):
    repo = make_repo(tmp_path)
    commit(repo, {"a.py": "x = 1\n"})
    rc, _, _ = run("harness_doctor.py", "--repo", str(repo))
    assert rc == 2
