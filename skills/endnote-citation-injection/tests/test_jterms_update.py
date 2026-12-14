"""Tests for jterms_update.py (guarded edits of the Journals term list).

Run:  python tests/test_jterms_update.py
Exit: 0 all pass | 1 a rule failed

Works on a temporary COPY of the library; the original is only read. The copy's Journals term list
is first put into a known state (seed()), so the result does not depend on what the library already
holds. The EndNote guard is exercised by patching the process check, so the suite passes whether or
not EndNote is open. Skipped when the library is absent.
"""

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, SKILL)
import jterms_update as ju  # noqa: E402
import safe_refs_update as sru  # noqa: E402
from en_make_sort_key import register  # noqa: E402

LIVE = os.path.expanduser(r"~\Documents\Example Library.Data\sdb\sdb.eni")
failures = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  - " + detail) if detail and not ok else ""))
    if not ok:
        failures.append(label)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def write_spec(tmp, obj, name="spec.json"):
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    return p


def rows(db):
    con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    register(con)
    out = con.execute("SELECT list_id, packed_term, term, abbr1, abbr2, abbr3 FROM jterms").fetchall()
    con.close()
    return out


SEED_TERMS = {"Journal of Example Science", "J Example Sci", "Journal of Sample Engineering",
              "Chemical Engineering Journal", "Biochemical Journal", "Biochem. J.",
              "Chemical Engineering Science", "Green Chemistry"}
SEED_ROWS = [("Journal of Sample Engineering", "J. Sample Eng.", "J Sample Eng"),
             ("Chemical Engineering Journal", "Chem. Eng. J.", ""),          # abbr2 still empty
             ("Chemical Engineering Science", "Chem. Eng. Sci.", "Chem Eng Sci"),
             ("Green Chemistry", "Green Chem.", "Green Chem")]


def seed(db):
    """Put the copy's term list into the state the cases below assume; return the list id."""
    con = sqlite3.connect(db)
    register(con)
    lid = ju._list_id(con)
    marks = ",".join("?" * len(SEED_TERMS))
    con.execute("DELETE FROM jterms WHERE list_id=? AND term IN (%s)" % marks, [lid] + sorted(SEED_TERMS))
    for term, a1, a2 in SEED_ROWS:
        con.execute("INSERT INTO jterms (list_id, packed_term, term, abbr1, abbr2, abbr3) VALUES (?,?,?,?,?,?)",
                    (lid, ju.pack(term, a1, a2, ""), term, a1, a2, ""))
    con.commit()
    con.execute("REINDEX jterms")
    con.commit()
    con.close()
    return lid


def main():
    if not os.path.exists(LIVE):
        print("SKIP - library not present")
        return 0
    tmp = tempfile.mkdtemp(prefix="ju_")
    db = os.path.join(tmp, "sdb.eni")
    shutil.copy2(LIVE, db)
    lid = seed(db)
    try:
        # ---- pure rules -----------------------------------------------------------------
        check("packed_term trims trailing empties",
              ju.pack("A B", "A. B.", "A B", "") == "A B\tA. B.\tA B" and ju.pack("A B", "A. B.", "", "") == "A B\tA. B.")
        check("abbr2 derived from abbr1", ju.normalize_entry({"term": "X Y", "abbr1": "X. Y."})["abbr2"] == "X Y")
        for name, ent in [("missing abbr1", {"term": "X"}),
                          ("tab in a field", {"term": "X", "abbr1": "A\tB"}),
                          ("newline in a field", {"term": "X", "abbr1": "A\nB"}),
                          ("abbr2 with a period", {"term": "X", "abbr1": "A.", "abbr2": "A."}),
                          ("padded term", {"term": " X ", "abbr1": "A."}),
                          ("empty term", {"term": "", "abbr1": "A."}),
                          ("alias not a string", {"term": "X", "abbr1": "A.", "aliases": [3]})]:
            try:
                ju.normalize_entry(ent)
                ok = False
            except ju.SpecError:
                ok = True
            check("normalize refuses: " + name, ok)

        # ---- plan classification --------------------------------------------------------
        spec = {"entries": [
            {"term": "Journal of Example Science", "abbr1": "J. Example Sci.", "aliases": ["J Example Sci"]},
            {"term": "Journal of Sample Engineering", "abbr1": "J. Sample Eng.", "abbr2": "J Sample Eng"},
            {"term": "Chemical Engineering Journal", "abbr1": "Chem. Eng. J.", "abbr2": "Chem Eng J"},
            {"term": "Biochemical Journal", "abbr1": "Biochem. J.", "aliases": ["Biochem. J."]},
        ]}
        entries = ju.load_spec(write_spec(tmp, spec))
        plan = ju.make_plan(db, entries)
        kinds = {(p["term"]): p["action"] for p in plan["ops"]}
        check("new term -> insert", kinds.get("Journal of Example Science") == "insert", str(kinds))
        check("alias row -> insert", kinds.get("J Example Sci") == "insert", str(kinds))
        check("identical row -> noop", kinds.get("Journal of Sample Engineering") == "noop", str(kinds))
        check("empty abbr2 completed -> update", kinds.get("Chemical Engineering Journal") == "update", str(kinds))
        check("conflict list empty", plan["conflicts"] == [], str(plan["conflicts"]))

        clash = ju.make_plan(db, ju.load_spec(write_spec(tmp, {"entries": [
            {"term": "chemical engineering science", "abbr1": "Chem. Eng. Sci."}]}, "clash.json")))
        check("case variant of an existing term is a conflict, not a duplicate row",
              len(clash["conflicts"]) == 1, str(clash))

        # ---- rehearse + apply on the copy ----------------------------------------------
        before_rows = rows(db)
        before_fp = ju.refs_fingerprint(db)
        problems, counts = ju.rehearse(db, plan)
        check("rehearsal passes", problems == [], str(problems))
        check("rehearsal counts", counts == {"insert": 4, "update": 1, "noop": 1}, str(counts))
        check("rehearsal left the copy untouched", rows(db) == before_rows)
        ju.apply_plan(db, plan)
        problems = ju.verify(db, plan, before_rows, before_fp)
        check("post-apply verification passes", problems == [], str(problems))
        after_rows = rows(db)
        check("row count = before + inserts", len(after_rows) == len(before_rows) + 4)
        want = ("Journal of Example Science\tJ. Example Sci.\tJ Example Sci", "Journal of Example Science",
                "J. Example Sci.", "J Example Sci", "")
        check("inserted row exact", (lid,) + want in after_rows, str([r for r in after_rows if "Example" in r[2]]))
        check("alias row shares the abbreviations",
              any(r[2] == "J Example Sci" and r[3] == "J. Example Sci." and r[4] == "J Example Sci" for r in after_rows))
        check("updated row completed",
              any(r[2] == "Chemical Engineering Journal" and r[3:5] == ("Chem. Eng. J.", "Chem Eng J") for r in after_rows))
        check("packed_term formula holds on every row",
              all(r[1] == ju.pack(r[2], r[3], r[4], r[5]) for r in after_rows))
        check("refs untouched", ju.refs_fingerprint(db) == before_fp)
        con = sqlite3.connect(db)
        register(con)
        check("integrity_check ok", con.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        con.close()

        # ---- idempotent ----------------------------------------------------------------
        plan2 = ju.make_plan(db, entries)
        check("second plan is all noop", {p["action"] for p in plan2["ops"]} == {"noop"}, str(plan2["ops"]))

        # ---- verify catches tampering --------------------------------------------------
        con = sqlite3.connect(db)
        register(con)
        con.execute("UPDATE jterms SET abbr1='Tampered' WHERE term='Green Chemistry'")
        con.commit()
        con.close()
        problems = ju.verify(db, plan, before_rows, before_fp)
        check("an unrelated changed term row is caught", any("Green Chemistry" in p for p in problems), str(problems))

        # ---- CLI paths, EndNote guard patched ------------------------------------------
        shutil.copy2(LIVE, db)
        seed(db)
        spec_path = write_spec(tmp, spec)
        orig = ju.endnote_running
        try:
            ju.endnote_running = lambda: True
            check("EndNote running -> exit 3", ju.main(["--spec", spec_path, "--db", db]) == 3)
            ju.endnote_running = lambda: False
            h = md5(db)
            check("dry run exits 0", ju.main(["--spec", spec_path, "--db", db]) == 0)
            check("dry run leaves the file byte-identical", md5(db) == h)
            bad = write_spec(tmp, {"entries": [{"term": "X"}]}, "bad.json")
            check("bad spec -> exit 2", ju.main(["--spec", bad, "--db", db]) == 2)
            check("conflicting spec -> exit 2", ju.main(
                ["--spec", write_spec(tmp, {"entries": [{"term": "chemical engineering science", "abbr1": "Chem. Eng. Sci."}]}, "c.json"),
                 "--db", db]) == 2)
            check("--apply exits 0", ju.main(["--spec", spec_path, "--db", db, "--apply"]) == 0)
            check("apply wrote a backup next to the file",
                  any(".bak_" in f for f in os.listdir(tmp)))
            check("applied file has the new term",
                  any(r[2] == "Journal of Example Science" for r in rows(db)))
            check("re-apply is a no-op exit 0", ju.main(["--spec", spec_path, "--db", db, "--apply"]) == 0)
        finally:
            ju.endnote_running = orig
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%s" % ("ALL PASS" if not failures else "%d FAILED: %s" % (len(failures), failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
