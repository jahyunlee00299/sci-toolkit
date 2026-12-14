"""Tests for the text_styles column of safe_refs_update.py.

Run:  python tests/test_safe_refs_text_styles.py
Exit: 0 all pass | 1 a rule failed

Everything runs against a temporary COPY of the live library (the live file is only read).
The refusal cases go through the CLI with --db <copy>; they exit 2 before the EndNote guard, so
they pass whether or not EndNote is open. Skipped when the library is absent.
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, SKILL)
import safe_refs_update as sru  # noqa: E402
import text_styles as ts  # noqa: E402

LIVE = os.path.expanduser(r"~\Documents\Example Library.Data\sdb\sdb.eni")
TOOL = os.path.join(SKILL, "safe_refs_update.py")
failures = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  - " + detail) if detail and not ok else ""))
    if not ok:
        failures.append(label)


def cli(db, spec_obj, *extra):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(spec_obj, fh)
    try:
        p = subprocess.run([sys.executable, TOOL, "--spec", path, "--db", db] + list(extra),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        os.remove(path)


def main():
    if not os.path.exists(LIVE):
        print("SKIP - library not present")
        return 0
    tmp = tempfile.mkdtemp(prefix="sru_ts_")
    db = os.path.join(tmp, "sdb.eni")
    shutil.copy2(LIVE, db)
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
        row = con.execute("SELECT id, title FROM refs WHERE title LIKE '%Bacillus subtilis%' "
                          "AND (text_styles IS NULL OR text_styles='') AND trash_state=0 LIMIT 1").fetchone()
        con.close()
        if not row:
            print("SKIP - no unstyled test record")
            return 0
        rid, title = row
        spec = {rid: {"text_styles": {"spans": [{"text": "Bacillus subtilis", "face": "italic"}]}}}

        # ---- happy path: resolve -> rehearse -> apply on the copy ---------------------------
        before = sru.read_rows(db, [rid])
        errs = sru.resolve_styles(spec, before)
        check("spans resolve to XML", errs == [] and isinstance(spec[rid]["text_styles"], str), str(errs))
        problems, n, n_refs = sru.rehearse(db, spec, before)
        check("rehearsal on the copy passes", problems == [] and n == 1, str(problems))
        sru.apply_to(db, spec)
        problems, _ = sru.verify(db, spec, before)
        check("post-apply verification passes", problems == [], str(problems))
        after = sru.read_rows(db, [rid])[rid]
        check("title text unchanged", after["title"] == title)
        check("italic span reads the species name",
              ts.spans_of(after["text_styles"], after["title"]) == [("italic", "Bacillus subtilis")],
              str(ts.spans_of(after["text_styles"], after["title"])))
        check("other columns unchanged",
              all(after[c] == before[rid][c] for c in before[rid] if c != "text_styles"))

        # ---- the unchanged-column guard fires -----------------------------------------------
        con = sqlite3.connect(db)
        sru.register(con)
        con.execute("UPDATE refs SET volume=? WHERE id=?", ("zz-tamper", rid))
        con.commit()
        con.close()
        problems, _ = sru.verify(db, spec, before)
        check("a changed column outside the spec is caught", any("volume" in p for p in problems), str(problems))

        # ---- title + text_styles together: offsets follow the NEW title ----------------------
        shutil.copy2(LIVE, db)
        new_title = "Prefix words " + title
        spec2 = {rid: {"title": new_title,
                       "text_styles": {"spans": [{"text": "Bacillus subtilis", "face": "italic"}]}}}
        before = sru.read_rows(db, [rid])
        check("spans resolve against the new title", sru.resolve_styles(spec2, before) == [])
        problems, n, _ = sru.rehearse(db, spec2, before)
        check("title+styles rehearsal passes", problems == [], str(problems))
        sru.apply_to(db, spec2)
        a = sru.read_rows(db, [rid])[rid]
        check("styled word follows the new title",
              ts.spans_of(a["text_styles"], a["title"]) == [("italic", "Bacillus subtilis")])

        # ---- CLI refusals (exit 2) ----------------------------------------------------------
        shutil.copy2(LIVE, db)
        L = len(title)
        cases = [
            ("malformed XML", {str(rid): {"text_styles": "<record><field"}}, "well-formed"),
            ("start outside the title",
             {str(rid): {"text_styles": '<record><field id="4"><run start="0" /><run face="italic" start="%d" /></field></record>' % (L + 5)}},
             "outside the text"),
            ("face not allowed",
             {str(rid): {"text_styles": '<record><field id="4"><run start="0" /><run face="strikeout" start="2" /></field></record>'}},
             "not allowed"),
            ("runs not ascending",
             {str(rid): {"text_styles": '<record><field id="4"><run start="0" /><run face="italic" start="5" /><run start="3" /></field></record>'}},
             "ascend"),
            ("unknown field id",
             {str(rid): {"text_styles": '<record><field id="77"><run start="0" /></field></record>'}},
             "not a known field"),
            ("word absent from the title",
             {str(rid): {"text_styles": {"spans": [{"text": "Zymomonas mobilis", "face": "italic"}]}}},
             "not found"),
            ("spans object without a list", {str(rid): {"text_styles": {"x": 1}}}, "spans"),
        ]
        for name, sp, frag in cases:
            code, out = cli(db, sp)
            check("CLI refuses: " + name, code == 2 and frag.lower() in out.lower(), "exit %s: %s" % (code, out.strip()[:200]))
        # nothing was written by any refusal
        check("refusals left the copy untouched",
              sru.read_rows(db, [rid])[rid]["text_styles"] in (None, ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%s" % ("ALL PASS" if not failures else "%d FAILED: %s" % (len(failures), failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
