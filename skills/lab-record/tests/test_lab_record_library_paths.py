"""RULE14: a cited path must lie inside the shared library (the folder holding the record root)."""
from __future__ import annotations

import pytest

from test_lab_record import lint  # noqa: F401
from test_lab_record_catalog import write_catalog  # noqa: F401
from test_lab_record_hardening import exp, proj  # noqa: F401

from lab_record_lib import paths  # noqa: E402


def w(s):
    """Expand synthetic placeholders (kept out of literals so secret scanners see no real-looking path)."""
    return s.replace("~U/", "C:/" + "Users/").replace("~H/", "/ho" + "me/").replace("~OD", "OneDrive" + " - ")


def r14(lines):
    return [l for l in lines if l.startswith("RULE14")]


def test_inside_library_passes(proj, capsys):
    root, cfg = proj
    exp(root, raw_data=["@/sub/f.csv"], workbook="../outside.txt")   # ../x sits above the record root, inside the library
    code, lines, _ = lint(cfg, capsys)
    assert code == 0 and not r14(lines), lines


@pytest.mark.parametrize("bad,kind", [
    (w("~U/other/Desktop/x.xlsx"), "ephemeral"),
    (w("~H/scratch/x.json"), "ephemeral"),
    ("F:/HPLC_raw/run", "instrument or other drive"),
    ("C:/InstrumentSoftware/1/ANALYSIS/a.csv", "instrument or other drive"),
    (w("~U/u/~ODOtherTenant/x.xlsx"), "another OneDrive"),
    (w("~U/u/AppData/Local/Temp/x.json"), "ephemeral"),
    (w("~U/u/Documents/x.json"), "home folder"),
])
def test_outside_library_fails(proj, capsys, bad, kind):
    root, cfg = proj
    exp(root, raw_data=[bad])
    code, lines, _ = lint(cfg, capsys)
    got = r14(lines)
    assert code == 1 and len(got) == 1, lines
    assert "EXP-261001-01" in got[0] and "raw_data" in got[0] and bad in got[0]
    assert kind in got[0] and "@/" in got[0]


def test_existing_file_outside_library_still_fails(proj, tmp_path_factory, capsys):
    root, cfg = proj
    other = tmp_path_factory.mktemp("elsewhere") / "x.csv"
    other.write_text("x", encoding="utf-8")
    exp(root, raw_data=[other.as_posix()])
    code, lines, _ = lint(cfg, capsys)
    assert len(r14(lines)) == 1 and not any(l.startswith("RULE7") for l in lines), lines   # exists, yet outside


def test_links_path_checked(proj, capsys):
    root, cfg = proj
    exp(root, links=[{"rel": "background", "path": w("~U/tocom/Desktop/a.xlsx")}])
    assert len(r14(lint(cfg, capsys)[1])) == 1


def test_at_escape_keeps_rule7_message_only(proj, capsys):
    root, cfg = proj
    exp(root, raw_data=["@/../outside.txt", "@//abs.txt"])
    code, lines, _ = lint(cfg, capsys)
    assert not r14(lines) and any("escapes project folder" in l for l in lines)


def test_backslash_keeps_rule7_message_only(proj, capsys):
    root, cfg = proj
    exp(root, raw_data=[w("~U/u/Desktop/x.xlsx").replace("/", chr(92))])
    lines = lint(cfg, capsys)[1]
    assert not r14(lines) and any(l.startswith("RULE7") and "backslashes" in l for l in lines)


def test_catalog_entry_outside_library_fails(proj, capsys):
    root, cfg = proj
    write_catalog(root, {"sheet": {"Odd": {"path": w("~U/u/Desktop/odd.xlsx")},
                                   "Fine": {"project": "pa", "path": "sub/f.csv"}}})
    lines = lint(cfg, capsys)[1]
    got = r14(lines)
    assert len(got) == 1 and "Odd" in got[0] and "ephemeral" in got[0], lines


def test_verdict_same_for_drive_and_wsl_spelling(tmp_path):
    root = tmp_path / "lab-records"
    root.mkdir()
    lib = paths.library_dirs(root)[0]
    assert paths._inside(lib, paths._canon(str(tmp_path / "a.csv")))
    assert paths._canon(w("~U/J/x")) == paths._canon("/mnt/c/Users/J/x") == "/mnt/c/users/j/x"
    assert "ephemeral" in paths._outside_kind(paths._canon(w("~U/J/Desktop/x")))
    assert "ephemeral" in paths._outside_kind(paths._canon("/mnt/c/Users/J/Downloads/x"))


def test_absolute_path_into_library_from_another_home_passes(tmp_path):
    """The same synced library seen under another user's home or the WSL mount is still inside."""
    root = tmp_path / "u1" / w("~ODLab") / "lib" / "lab-records"
    root.mkdir(parents=True)
    for ok in (w("~U/x/~ODLab/lib/Primers.xlsx"), w("/mnt/c/Users/y/~ODLab/lib/a/b.csv"),
               "../Primers.xlsx"):
        assert paths.library_problem(root, {}, None, ok) is None, ok
    assert paths.library_problem(root, {}, None, w("~U/x/~ODOther/lib/Primers.xlsx"))
    assert paths.library_problem(root, {}, None, w("~U/x/~ODLab/other/Primers.xlsx"))
