"""paper_profile.py: profile schema, folder resolution, newest-version choice, resume brief."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
pytest.importorskip("yaml")
import paper_profile as pp  # noqa: E402

PROFILE = """\
id: toy-paper
folder_glob: "papers/mdh-toy"
kind: research
lang: en
journal: "Toy Journal"
version_dir: manuscript
roles:
  main: '^(?P<date>\\d{6})_MDH_Main_v(?P<ver>\\d+(?:\\.\\d+)*)\\.docx$'
  branch: '^work_(?P<date>\\d{6})_[A-Za-z0-9_]*?_?r(?P<rev>\\d+)\\.docx$'
manifest: MANIFEST.md
decisions:
  - "240102: report kcat at 30 C only"
  - "OPEN, author decision: keep the inhibition series in the main text?"
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A profile dir with one synthetic profile and a fake home holding its paper folder."""
    pdir = tmp_path / "profiles"
    pdir.mkdir()
    (pdir / "toy-paper.yaml").write_text(PROFILE, encoding="utf-8")
    home = tmp_path / "home"
    vdir = home / "papers" / "mdh-toy" / "manuscript"
    vdir.mkdir(parents=True)
    monkeypatch.setattr(pp, "PROFILE_DIR", pdir)
    monkeypatch.setenv("PAPER_PROFILE_HOME", str(home))
    monkeypatch.setenv("PAPER_PROFILE_DIR", str(pdir))
    return {"pdir": pdir, "home": home, "vdir": vdir}


def touch(vdir, name, data=b"x"):
    (vdir / name).write_bytes(data)


def test_shipped_example_profile_is_valid_and_loads():
    assert pp.validate() == []
    prof = pp.load("example-paper")
    assert prof["kind"] == "research" and "main" in prof["roles"]
    assert pp.load_all()["example-paper"]["_file"] == "example-paper.yaml"


def test_unknown_profile_id_raises_keyerror(env):
    with pytest.raises(KeyError):
        pp.load("nope")


def test_validate_passes_for_good_profile_and_flags_each_defect(env):
    assert pp.validate() == []
    bad = env["pdir"] / "bad-one.yaml"
    bad.write_text("id: bad-one\nkind: novel\nlang: en\nweird_key: 1\n"
                   "roles:\n  main: '([unclosed'\n", encoding="utf-8")
    msgs = " | ".join(pp.validate())
    assert "missing required key folder_glob" in msgs
    assert "kind must be one of" in msgs
    assert "unknown keys ['weird_key']" in msgs
    assert "bad regex" in msgs
    (env["pdir"] / "other-name.yaml").write_text(PROFILE.replace("toy-paper", "mismatch"), encoding="utf-8")
    assert any("file name must be <id>.yaml" in m for m in pp.validate())


def test_validate_semver_branch_name_requires_group_and_baseline(env):
    (env["pdir"] / "sv.yaml").write_text(
        "id: sv\nfolder_glob: x\nkind: research\nlang: en\nbranch_name: 'work_{ver}.docx'\n"
        "roles:\n  branch: '^work_r(?P<rev>\\d+)\\.docx$'\n", encoding="utf-8")
    msgs = " | ".join(pp.validate())
    assert "(?P<semver>" in msgs and "legacy_baseline or version_major" in msgs


def test_resolve_folder_and_detect(env):
    prof = pp.load("toy-paper")
    root = pp.resolve_folder(prof)
    assert root == env["home"] / "papers" / "mdh-toy"
    assert pp.resolve_sub(prof, "version_dir") == root / "manuscript"
    inside = env["vdir"] / "240101_MDH_Main_v1.docx"
    touch(env["vdir"], inside.name)
    assert pp.detect(inside) == "toy-paper"
    assert pp.detect(env["home"] / "elsewhere.docx") is None


def test_current_picks_newest_by_version_numbers_not_name_order(env):
    for n in ("240101_MDH_Main_v2.docx", "240101_MDH_Main_v10.docx", "240301_MDH_Main_v9.docx",
              "work_240301_alpha_r5.docx", "work_240201_zeta_r6.docx", "work_240201_beta_r7.docx"):
        touch(env["vdir"], n)
    cur = pp.current(pp.load("toy-paper"))
    assert cur["branch"] == "work_240201_beta_r7.docx"      # r7 beats r6 and later-dated r5
    assert cur["main"] == "240101_MDH_Main_v10.docx"         # v10 > v9 numerically; name order says v9


def test_semver_helpers_and_branch_ordering():
    assert pp.parse_semver("v1.2.3") == (1, 2, 3) and pp.parse_semver("1.2") is None
    assert pp.fmt_semver((1, 0, 4)) == "v1.0.4"
    assert pp.semver_tokens("see v1.2.3 and v2.0.0, not v1.2.34.5") == {(1, 2, 3), (2, 0, 0)}
    bre = re.compile(r"^work_(?P<date>\d{6})_(?:r(?P<rev>\d+)|v(?P<semver>\d+\.\d+\.\d+))\.docx$")
    legacy = pp.branch_key(bre, "work_990101_r999.docx")
    modern = pp.branch_key(bre, "work_240101_v1.0.0.docx")
    assert legacy < modern                                    # every semver outranks every legacy name
    assert pp.branch_key(bre, "unrelated.docx") is None
    assert pp.branch_label(bre, "work_240101_v1.0.0.docx") == "v1.0.0"
    assert pp.branch_label(bre, "work_240101_r12.docx") == "r12"


def test_canonical_version_record_baseline_and_missing(tmp_path):
    vdir = tmp_path / "v"
    (vdir / "_lineage").mkdir(parents=True)
    prof = {"legacy_baseline": {"rev": 12, "ver": "1.0.0"}}
    assert pp.canonical_version(prof, vdir) == ((1, 0, 0), "baseline r12")
    (vdir / "_lineage" / pp.CANONICAL_VERSION_FILE).write_text(json.dumps({"version": "1.3.0"}), encoding="utf-8")
    assert pp.canonical_version(prof, vdir) == ((1, 3, 0), "record")
    (vdir / "_lineage" / pp.CANONICAL_VERSION_FILE).write_text("{not json", encoding="utf-8")
    assert pp.canonical_version(prof, vdir)[0] is None
    assert pp.canonical_version({}, tmp_path / "empty")[0] is None
    assert pp.branch_base({"version_major": 2}, (1, 4, 0)) == (2, 0)
    assert pp.branch_base({"version_major": 1}, (1, 4, 0)) == (1, 4)


def test_brief_reports_open_branches_exit_1_and_clean_state_exit_0(env):
    touch(env["vdir"], "240101_MDH_Main_v1.docx", b"canonical text")
    touch(env["vdir"], "work_240101_a_r1.docx", b"canonical text")     # same bytes as main
    touch(env["vdir"], "work_240102_b_r2.docx", b"edited later")
    info, code = pp.brief(pp.load("toy-paper"))
    assert code == 1 and info["main_equals"] == "work_240101_a_r1.docx"
    assert info["open_branches_count"] == 1 and "work_240102_b_r2.docx" in info["open_branches"]
    assert info["decisions_open"][0].startswith("OPEN")
    assert info["manifest_head"] == "manifest missing"
    (env["vdir"] / "work_240102_b_r2.docx").unlink()
    (env["home"] / "papers" / "mdh-toy" / "MANIFEST.md").write_text("canonical = v1\n", encoding="utf-8")
    info, code = pp.brief(pp.load("toy-paper"))
    assert code == 0 and info["open_branches_count"] == 0 and "canonical" in info["manifest_head"]


def test_brief_is_blind_when_folder_missing_and_main_missing_is_exit_1(env, monkeypatch):
    info, code = pp.brief(pp.load("toy-paper"))
    assert code == 1 and info["main"] == "NOT FOUND in version_dir"
    monkeypatch.setenv("PAPER_PROFILE_HOME", str(env["home"] / "nowhere"))
    info, code = pp.brief(pp.load("toy-paper"))
    assert code == 2 and "BLIND" in info["folder"]


def _cli(env, *a):
    import os
    e = dict(os.environ, PAPER_PROFILE_DIR=str(env["pdir"]), PAPER_PROFILE_HOME=str(env["home"]))
    return subprocess.run([sys.executable, str(SCRIPTS / "paper_profile.py"), *map(str, a)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=e)


def test_cli_validate_list_field_detect_and_blind(env, tmp_path):
    r = _cli(env, "validate")
    assert r.returncode == 0 and "0 problems" in r.stdout
    assert "toy-paper" in _cli(env, "list").stdout
    assert json.loads(_cli(env, "field", "toy-paper", "journal").stdout) == "Toy Journal"
    touch(env["vdir"], "240101_MDH_Main_v1.docx")
    assert _cli(env, "detect", env["vdir"] / "240101_MDH_Main_v1.docx").stdout.strip() == "toy-paper"
    assert _cli(env, "detect", tmp_path / "zzz.docx").returncode == 1
    assert _cli(env, "field", "missing-id", "x").returncode == 1
    (env["pdir"] / "bad.yaml").write_text("id: bad\nkind: x\n", encoding="utf-8")
    assert _cli(env, "validate").returncode == 1
    env2 = dict(env, pdir=tmp_path / "no-such-dir")
    assert _cli(env2, "list").returncode == 2
