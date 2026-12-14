"""Citation-hole loop and pool-only citing (dictate mode), through the CLIs.

The decisive check of an absent source reopens the hole, a stored source closes it.
Synthetic fixture only (tests/fixtures/dictate_cascade/citations/)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
FIX = TESTS / "fixtures" / "dictate_cascade"
CITE = SCRIPTS / "dictate_cite.py"
GROUND = SCRIPTS / "draft_ground.py"
PACKET = SCRIPTS / "dictate_packet.py"
STATE = SCRIPTS / "dictate_state.py"
GATE = SCRIPTS / "dictate_gate.py"
IN = "introduction"
H25 = ("[[HOLE:cite:I25|A regenerating enzyme is commonly coupled so that the cofactor "
       "is reused]]")
P01 = ("<!-- src: I24 -->\nCofactors such as NADH are costly to supply fresh for every reaction "
       "[[HOLE:cite:I24|Cofactors such as NADH are costly to supply fresh for every reaction]].\n")
P02_HOLE = (f"<!-- src: I25,I13 -->\nA regenerating enzyme is commonly coupled so that the "
            f"cofactor is reused {H25}. A similar earlier study exists "
            "[[HOLE:cite:I13|A similar earlier study exists; the author cannot name it]].\n")
P02_MARK = P02_HOLE.replace(f"commonly coupled so that the cofactor is reused {H25}",
                            "coupled so that the cofactor is reused {Aster, 2019 #9001}")
P03 = ("<!-- src: I26,I27 -->\nHowever, few studies appear to have run the dehydrogenase and "
       "regeneration reactions together in the same vessel and reported the yield "
       "[[HOLE:cite:I26|Few studies seem to have run the two reactions together (hedged by the "
       "author)]]. In this work, both reactions were run together in the same vessel.\n")


def _run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _new_run(tmp_path, pool=True, slices=True):
    run = tmp_path / "run"
    (run / "sections" / IN).mkdir(parents=True)
    shutil.copy(FIX / "golden" / "ledger.json", run / "ledger.json")
    for name, text in (("p01.md", P01), ("p02.md", P02_HOLE), ("p03.md", P03)) if slices else ():
        (run / "sections" / IN / name).write_text(text, encoding="utf-8")
    if pool:
        shutil.copytree(FIX / "citations", run / "citations")
    return run


def _rows(run):
    out = _run(CITE, "holes", run, "--json", run / "holes.json")
    assert out.returncode in (0, 1), out.stdout + out.stderr
    data = json.loads((run / "holes.json").read_text(encoding="utf-8"))
    return {r["hole"]: r for r in data["holes"]}


def test_no_pool_every_cite_hole_open_and_next_is_cite_loop(tmp_path):
    run = _new_run(tmp_path, pool=False, slices=False)
    rows = _rows(run)
    assert {k for k, r in rows.items() if r["state"] == "OPEN"} >= {"I13", "I24", "I25", "I26"}
    r = _run(STATE, "next", run)
    assert r.returncode == 1 and "cite-loop" in r.stdout


def test_stored_source_closes_only_its_hole(tmp_path):
    run = _new_run(tmp_path)
    rows = _rows(run)
    assert rows["I25"]["state"] == "CLOSE-PENDING"
    assert rows["I24"]["state"] == "OPEN" and "no stored source" in rows["I24"]["why"]
    assert rows["I13"]["state"] == "OPEN"
    r = _run(CITE, "resolve", run, "--apply")
    assert r.returncode == 0 and "CLOSE   I25" in r.stdout
    led = {i["id"]: i for i in json.loads((run / "ledger.json").read_text(encoding="utf-8"))["items"]}
    assert led["I25"]["cites"] == ["R1"] and "cites" not in led["I24"]
    assert _rows(run)["I25"]["state"] == "CLOSED"
    r = _run(STATE, "next", run)
    assert r.returncode == 1 and "redraft-slice sections/introduction/p02.md" in r.stdout


def test_marker_passes_both_gates_only_while_the_source_is_stored(tmp_path):
    run = _new_run(tmp_path)
    assert _run(CITE, "resolve", run, "--apply").returncode == 0
    (run / "sections" / IN / "p02.md").write_text(P02_MARK, encoding="utf-8")
    pool = run / "citations" / "pool.json"
    g = _run(GROUND, run / "sections" / IN, "--ledger", run / "ledger.json", "--pool", pool)
    assert g.returncode == 0, g.stdout
    c = _run(PACKET, run, "--section", IN, "--check")
    assert c.returncode == 0, c.stdout
    (run / "citations" / "sources" / "R1_aster_2019.txt").rename(run / "R1_moved.txt")
    g = _run(GROUND, run / "sections" / IN, "--ledger", run / "ledger.json", "--pool", pool)
    assert g.returncode == 1 and "CITE-UNSTORED" in g.stdout
    assert _rows(run)["I25"]["state"] == "REOPENED"
    r = _run(STATE, "next", run)
    assert "redraft-slice sections/introduction/p02.md" in r.stdout and "CITE-UNSTORED" in r.stdout


def test_invented_marker_cannot_pass(tmp_path):
    run = _new_run(tmp_path)
    assert _run(CITE, "resolve", run, "--apply").returncode == 0
    for marker, code in (("{Aster, 2019 #9999}", "CITE-UNPOOLED"),
                         ("{Bram, 2021 #9002}", "CITE-UNSTORED"),
                         ("{Aster, 2020 #9001}", "CITE-MISMATCH")):
        (run / "sections" / IN / "p02.md").write_text(
            P02_MARK.replace("{Aster, 2019 #9001}", marker), encoding="utf-8")
        g = _run(GROUND, run / "sections" / IN, "--ledger", run / "ledger.json",
                 "--pool", run / "citations" / "pool.json")
        assert g.returncode == 1 and code in g.stdout, (marker, g.stdout)
    # with no pool at all every marker is unpooled
    (run / "sections" / IN / "p02.md").write_text(P02_MARK, encoding="utf-8")
    g = _run(GROUND, run / "sections" / IN, "--ledger", run / "ledger.json", "--pool", "none")
    assert g.returncode == 1 and "CITE-UNPOOLED" in g.stdout


def test_pool_change_makes_the_gate_record_stale(tmp_path):
    run = _new_run(tmp_path)
    assert _run(GATE, run, "--record").returncode in (0, 1)
    assert "STALE-POOL" not in _run(GATE, run).stdout
    (run / "citations" / "sources" / "R1_aster_2019.txt").rename(run / "R1_moved.txt")
    v = _run(GATE, run)
    assert v.returncode == 1 and "STALE-POOL" in v.stdout


def test_needs_and_ingest_supply_seam(tmp_path):
    run = _new_run(tmp_path)
    r = _run(CITE, "needs", run, "--out", run / "needs.json")
    assert r.returncode == 1  # holes still need candidates
    needs = json.loads((run / "needs.json").read_text(encoding="utf-8"))
    by = {n["hole"]: n for n in needs["needs"]}
    assert "I13" in by and "I25" not in by and by["I13"]["statement"]
    cand = {"schema": 1, "from": "synthetic search", "records": [
        {"key": "R3", "recnum": 9003, "first_author": "Corvin", "year": 2018,
         "title": "A synthetic study", "doi": "10.0000/synth.0003",
         "supports": [{"hole": "I13", "quote": "an earlier one-pot study coupled both enzymes",
                       "loc": "p. 1"}]}]}
    (run / "cand.json").write_text(json.dumps(cand), encoding="utf-8")
    r = _run(CITE, "ingest", run, run / "cand.json")
    assert r.returncode == 0 and "1 added" in r.stdout
    rows = _rows(run)
    assert rows["I13"]["state"] == "OPEN" and "no stored source" in rows["I13"]["why"]


def test_missing_ledger_is_blind(tmp_path):
    r = _run(CITE, "holes", tmp_path / "nothing")
    assert r.returncode == 2
