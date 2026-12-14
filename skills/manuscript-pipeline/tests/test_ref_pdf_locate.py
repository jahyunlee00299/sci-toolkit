"""ref_pdf_locate.py: find the collected PDF of a reference (DOI or 'Author Year')."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ref_pdf_locate as P  # noqa: E402

SCRIPT = SCRIPTS / "ref_pdf_locate.py"
NAMES = ["Smith_2004_10.1016_j.example.2004.01.pdf", "01_Jones_2010.pdf", "notes.txt"]


def _run(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env)


def test_parse_query_kinds_and_rejection():
    assert P.parse_query("10.1016/j.example.2004.01")["kind"] == "doi"
    q = P.parse_query("Smith 2004")
    assert q["kind"] == "ay" and q["year"] == "2004"
    with pytest.raises(ValueError):
        P.parse_query("malate dehydrogenase")


def test_match_names_doi_author_year_and_negatives():
    assert P.match_names(NAMES, P.parse_query("10.1016/j.example.2004.01")) == [NAMES[0]]
    assert P.match_names(NAMES, P.parse_query("Smith 2004")) == [NAMES[0]]
    assert P.match_names(NAMES, P.parse_query("Jones 2010")) == [NAMES[1]]   # NN_ prefix
    assert P.match_names(NAMES, P.parse_query("Brown 2004")) == []
    # the author must be a whole token, not the tail of a longer name
    assert P.match_names(["Blacksmith_2004_x.pdf"], P.parse_query("Smith 2004")) == []
    # non-PDF never matches
    assert P.match_names(["Smith_2004.txt"], P.parse_query("Smith 2004")) == []


def _store(tmp_path):
    d = tmp_path / "store"
    d.mkdir()
    for n in NAMES:
        (d / n).write_bytes(b"%PDF-1.4")
    return d


def test_cli_found_missing_and_blind(tmp_path):
    store = _store(tmp_path)
    found = _run("Smith 2004", "--refs-dir", store)
    assert found.returncode == 0 and found.stdout.startswith("STORE | Smith 2004")
    missing = _run("Smith 2004", "Brown 1999", "--refs-dir", store)
    assert missing.returncode == 1 and "MISSING | Brown 1999" in missing.stdout
    blind = _run("Smith 2004", "--refs-dir", tmp_path / "no_such_folder")
    assert blind.returncode == 2 and "BLIND" in blind.stdout
    assert _run("Smith 2004").returncode == 2        # no store given at all


def test_secondary_store_is_labelled_refs_pdf(tmp_path):
    canon = tmp_path / "canon"
    canon.mkdir()
    second = tmp_path / "second"
    second.mkdir()
    (second / "Jones_2010_x.pdf").write_bytes(b"%PDF")
    r = _run("Jones 2010", "--refs-dir", canon, "--refs-dir", second)
    assert r.returncode == 0 and r.stdout.startswith("refs_pdf | Jones 2010")


def test_endnote_lookup_reads_recnum_and_attachments(tmp_path):
    db = tmp_path / "sdb.eni"
    conn = sqlite3.connect(db)
    conn.execute("create table refs (id integer, trash_state integer, "
                 "electronic_resource_number text, author text, year text)")
    conn.execute("create table file_res (refs_id integer)")
    conn.execute("insert into refs values (7, 0, '10.1016/j.example.2004.01', 'Smith, J', '2004')")
    conn.execute("insert into file_res values (7)")
    conn.commit()
    conn.close()
    rid, n, _ = P.endnote_info(P.parse_query("10.1016/j.example.2004.01"), str(db))
    assert (rid, n) == (7, 1)
    rid2, n2, _ = P.endnote_info(P.parse_query("Smith 2004"), str(db))
    assert (rid2, n2) == (7, 1)
    assert P.endnote_info(P.parse_query("Brown 1999"), str(db))[0] is None
    # unreadable / absent DB is reported, never raised
    assert P.endnote_info(P.parse_query("Smith 2004"), str(tmp_path / "gone.eni"))[0] is None
