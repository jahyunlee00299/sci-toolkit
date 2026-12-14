"""
jterms_update.py - guarded add / complete of Journals term-list entries (table `jterms`).

The bibliography abbreviates a journal only when `refs.secondary_title` matches a term-list row,
so a journal that prints in full needs a row: full name -> Abbreviation 1 (with periods) ->
Abbreviation 2 (without periods). This tool is the sanctioned path for that edit
(references/endnote-sqlite-update-rules.md, "ENCI_Base + REINDEX"); never type SQL at the live library.

Pipeline (same shape as safe_refs_update.py):
    0. refuse while EndNote.exe runs (exit 3)
    1. plan: every wanted row is an insert / update (abbreviations differ) / noop; a row whose term
       differs from an existing one only by letter case is a CONFLICT (exit 2), never a duplicate
    2. rehearse on a throwaway copy: INSERT/UPDATE -> REINDEX jterms -> integrity_check -> verify
    3. back up sdb.eni, repeat on the live file, VACUUM, verify again; restore the backup on failure
verify() proves: integrity_check ok, jterms == (old rows + planned edits) exactly, packed_term
follows the stored formula, and `refs` / `refs_ord` are byte-identical (fingerprint).

Spec (JSON). `aliases` are extra terms that must map to the same abbreviations, e.g. a record whose
Journal field holds an abbreviation ("Biochem. J.") - each alias is its own row, which is how this
library already stores `J Sample Eng` / `J. Sample Eng.` / `Journal of Sample Engineering`.

    {"entries": [
        {"term": "Journal of Example Science", "abbr1": "J. Example Sci.", "abbr2": "J Example Sci"},
        {"term": "Biochemical Journal", "abbr1": "Biochem. J.", "aliases": ["Biochem. J."]}
    ]}

`abbr2` defaults to `abbr1` with the periods removed (and must not contain a period).

Usage:   python jterms_update.py --spec terms.json            # rehearsal only
         python jterms_update.py --spec terms.json --apply    # rehearse, back up, apply, verify
Exit:    0 ok | 1 verification failed / aborted | 2 bad input or conflict | 3 EndNote running
"""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from en_make_sort_key import register  # noqa: E402
from safe_refs_update import DEFAULT_DB, endnote_running, log  # noqa: E402


class SpecError(ValueError):
    pass


# ---------------------------------------------------------------- spec
def pack(term, abbr1, abbr2, abbr3):
    """packed_term as EndNote stores it: tab-joined fields with trailing empties dropped."""
    parts = [term, abbr1, abbr2, abbr3]
    while parts and parts[-1] == "":
        parts.pop()
    return "\t".join(parts)


def _clean_field(name, val, required=False):
    if val is None:
        val = ""
    if not isinstance(val, str):
        raise SpecError("%s must be a string, got %r" % (name, val))
    if val != val.strip():
        raise SpecError("%s %r has leading/trailing whitespace" % (name, val))
    if any(c in val for c in "\t\r\n"):
        raise SpecError("%s %r contains a tab or line break" % (name, val))
    if required and not val:
        raise SpecError("%s is required" % name)
    return val


def normalize_entry(ent):
    if not isinstance(ent, dict):
        raise SpecError("entry must be an object, got %r" % (ent,))
    term = _clean_field("term", ent.get("term"), required=True)
    abbr1 = _clean_field("abbr1 of %r" % term, ent.get("abbr1"), required=True)
    abbr2 = _clean_field("abbr2 of %r" % term, ent.get("abbr2")) or abbr1.replace(".", "")
    if "." in abbr2:
        raise SpecError("abbr2 %r of %r must not contain a period" % (abbr2, term))
    abbr3 = _clean_field("abbr3 of %r" % term, ent.get("abbr3"))
    aliases = ent.get("aliases") or []
    if not isinstance(aliases, list):
        raise SpecError("aliases of %r must be a list" % term)
    for a in aliases:
        if not isinstance(a, str):
            raise SpecError("alias %r of %r must be a string" % (a, term))
        _clean_field("alias of %r" % term, a, required=True)
    return {"term": term, "abbr1": abbr1, "abbr2": abbr2, "abbr3": abbr3, "aliases": list(aliases)}


def load_spec(path):
    """-> flat list of wanted rows (entries first, then their aliases), de-duplicated by exact term."""
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    ents = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(ents, list) or not ents:
        raise SpecError("spec needs a non-empty 'entries' list")
    rows, seen = [], {}
    for ent in ents:
        e = normalize_entry(ent)
        for term in [e["term"]] + e["aliases"]:
            row = {"term": term, "abbr1": e["abbr1"], "abbr2": e["abbr2"], "abbr3": e["abbr3"]}
            if term in seen:
                if seen[term] != row:
                    raise SpecError("term %r is given twice with different abbreviations" % term)
                continue
            seen[term] = row
            rows.append(row)
    return rows


# ---------------------------------------------------------------- database access
def _connect(db, readonly=True):
    if readonly:
        con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    else:
        con = sqlite3.connect(db)
    register(con)
    return con


def _list_id(con, want=None):
    ids = [r[0] for r in con.execute("SELECT DISTINCT list_id FROM jterms")]
    if want is not None:
        return want
    if len(ids) != 1:
        raise SpecError("jterms holds list ids %s; pass --list-id" % ids)
    return ids[0]


def read_rows(db):
    con = _connect(db)
    out = con.execute("SELECT list_id, packed_term, term, abbr1, abbr2, abbr3 FROM jterms").fetchall()
    con.close()
    return out


def refs_fingerprint(db):
    """sha256 over every refs and refs_ord row (ordered), to prove a term-list edit left them alone."""
    con = _connect(db)
    h = hashlib.sha256()
    for table, order in (("refs", "id"), ("refs_ord", "ro_id")):
        for row in con.execute("SELECT * FROM %s ORDER BY %s" % (table, order)):
            h.update(repr(row).encode("utf-8", "surrogatepass"))
    con.close()
    return h.hexdigest()


# ---------------------------------------------------------------- plan
def make_plan(db, wanted, list_id=None):
    con = _connect(db)
    lid = _list_id(con, list_id)
    existing = con.execute("SELECT rowid, term, abbr1, abbr2, abbr3 FROM jterms WHERE list_id=?", (lid,)).fetchall()
    con.close()
    by_term = {}
    by_fold = {}
    for rowid, term, a1, a2, a3 in existing:
        by_term.setdefault(term, []).append((rowid, term, a1, a2, a3))
        by_fold.setdefault(term.casefold(), []).append(term)
    ops, conflicts = [], []
    for w in wanted:
        hits = by_term.get(w["term"], [])
        if len(hits) > 1:
            conflicts.append("%r already occurs %d times in the term list (remove the duplicates first)"
                             % (w["term"], len(hits)))
            continue
        if hits:
            rowid, _, a1, a2, a3 = hits[0]
            same = (a1, a2, a3) == (w["abbr1"], w["abbr2"], w["abbr3"])
            ops.append(dict(w, action="noop" if same else "update", rowid=rowid, old=(a1, a2, a3)))
            continue
        variants = [t for t in by_fold.get(w["term"].casefold(), []) if t != w["term"]]
        if variants:
            conflicts.append("%r differs only by letter case from existing %r" % (w["term"], variants[0]))
            continue
        ops.append(dict(w, action="insert", rowid=None, old=None))
    return {"list_id": lid, "ops": ops, "conflicts": conflicts}


def counts_of(plan):
    c = {"insert": 0, "update": 0, "noop": 0}
    for op in plan["ops"]:
        c[op["action"]] += 1
    return c


# ---------------------------------------------------------------- apply / verify
def apply_plan(db, plan):
    con = _connect(db, readonly=False)
    cur = con.cursor()
    lid = plan["list_id"]
    for op in plan["ops"]:
        packed = pack(op["term"], op["abbr1"], op["abbr2"], op["abbr3"])
        if op["action"] == "insert":
            cur.execute("INSERT INTO jterms (list_id, packed_term, term, abbr1, abbr2, abbr3) VALUES (?,?,?,?,?,?)",
                        (lid, packed, op["term"], op["abbr1"], op["abbr2"], op["abbr3"]))
        elif op["action"] == "update":
            cur.execute("UPDATE jterms SET packed_term=?, abbr1=?, abbr2=?, abbr3=? WHERE rowid=?",
                        (packed, op["abbr1"], op["abbr2"], op["abbr3"], op["rowid"]))
    con.commit()
    cur.execute("REINDEX jterms")
    con.commit()
    con.close()


def verify(db, plan, before_rows, before_fp):
    """-> list of problems (empty = verified)."""
    problems = []
    con = _connect(db)
    res = [r[0] for r in con.execute("PRAGMA integrity_check")]
    con.close()
    if res != ["ok"]:
        problems.append("integrity_check: %s" % res[:3])

    lid = plan["list_id"]
    expected = {}
    for row in before_rows:
        expected.setdefault(row[2], []).append(row)
    for op in plan["ops"]:
        new = (lid, pack(op["term"], op["abbr1"], op["abbr2"], op["abbr3"]), op["term"],
               op["abbr1"], op["abbr2"], op["abbr3"])
        if op["action"] == "insert":
            expected.setdefault(op["term"], []).append(new)
        elif op["action"] == "update":
            expected[op["term"]] = [new]
    want = sorted(r for rows_ in expected.values() for r in rows_)
    have = sorted(read_rows(db))
    if want != have:
        wset, hset = set(want), set(have)
        for r in sorted(hset - wset)[:5]:
            problems.append("unexpected jterms row: %r" % (r[2],) + " %r" % (r,))
        for r in sorted(wset - hset)[:5]:
            problems.append("missing jterms row: %r" % (r[2],) + " %r" % (r,))
        if len(want) != len(have):
            problems.append("jterms has %d rows, expected %d" % (len(have), len(want)))
    for r in have:
        if r[1] != pack(r[2], r[3], r[4], r[5]):
            problems.append("packed_term formula broken for %r" % (r[2],))
    if refs_fingerprint(db) != before_fp:
        problems.append("refs / refs_ord changed (they must not)")
    return problems


def rehearse(db, plan):
    """Run the plan on a copy of `db`; the copy is always removed. -> (problems, counts)."""
    before_rows, before_fp = read_rows(db), refs_fingerprint(db)
    copy = db + ".rehearsal_%s" % time.strftime("%y%m%d_%H%M%S")
    shutil.copy2(db, copy)
    try:
        apply_plan(copy, plan)
        problems = verify(copy, plan, before_rows, before_fp)
    finally:
        if os.path.exists(copy):
            os.remove(copy)
    return problems, counts_of(plan)


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--list-id", type=int, default=None)
    ap.add_argument("--apply", action="store_true", help="write to the live library (default: rehearsal only)")
    args = ap.parse_args(argv)

    if not os.path.exists(args.db):
        log("[ERR] library not found: %s" % args.db)
        return 2
    try:
        wanted = load_spec(args.spec)
        plan = make_plan(args.db, wanted, args.list_id)
    except (SpecError, OSError, ValueError) as exc:
        log("[ERR] bad spec: %s" % exc)
        return 2
    if plan["conflicts"]:
        for c in plan["conflicts"]:
            log("[ERR] conflict: %s" % c)
        return 2
    if endnote_running():
        log("[ERR] EndNote.exe is running. Close EndNote first (the library must be unlocked).")
        return 3

    log("=== plan (%d row(s), list %s) ===" % (len(plan["ops"]), plan["list_id"]))
    for op in plan["ops"]:
        extra = "  (was %r)" % (op["old"],) if op["action"] == "update" else ""
        log("  %-6s %s -> %s | %s%s" % (op["action"], op["term"], op["abbr1"], op["abbr2"], extra))
    counts = counts_of(plan)
    log("  insert %(insert)d | update %(update)d | noop %(noop)d" % counts)

    log("\n=== rehearsal on a copy ===")
    try:
        problems, _ = rehearse(args.db, plan)
    except Exception as exc:
        log("[ABORT] rehearsal raised: %s" % exc)
        return 1
    if problems:
        log("[ABORT] rehearsal verification failed:")
        for p in problems:
            log("    - %s" % p)
        return 1
    log("  integrity_check: ok | jterms == old rows + plan | refs/refs_ord unchanged")

    if counts["insert"] + counts["update"] == 0:
        log("\nNOTHING TO DO - every wanted row is already in the term list.")
        return 0
    if not args.apply:
        log("\nDRY RUN - the live library was not touched. Re-run with --apply to commit.")
        return 0

    before_rows, before_fp = read_rows(args.db), refs_fingerprint(args.db)
    backup = args.db + ".bak_%s_jterms" % time.strftime("%y%m%d_%H%M%S")
    shutil.copy2(args.db, backup)
    log("\n=== applying to the live library ===\n  backup: %s" % backup)
    try:
        apply_plan(args.db, plan)
        con = _connect(args.db, readonly=False)
        con.execute("VACUUM")
        con.close()
        problems = verify(args.db, plan, before_rows, before_fp)
    except Exception as exc:
        log("[FAIL] %s - restoring backup" % exc)
        shutil.copy2(backup, args.db)
        return 1
    if problems:
        log("[FAIL] post-apply verification failed - restoring backup:")
        for p in problems:
            log("    - %s" % p)
        shutil.copy2(backup, args.db)
        return 1
    log("  verified. DONE. Open EndNote to confirm (Tools > Open Term Lists > Journals Term List), then "
        "the pre-submission Update Citations and Bibliography.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
