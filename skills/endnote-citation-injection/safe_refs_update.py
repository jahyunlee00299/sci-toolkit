"""
safe_refs_update.py — edit existing rows in an EndNote 2025 library from Python without
corrupting the refs_ord sort index.

The plain `UPDATE refs ...` route fails (`no such collation sequence: ENCIN_ko_KR`) or,
worse, succeeds with an approximated collation and leaves the sort index disagreeing with
EndNote's own ordering. This tool registers the reproduced EN_MAKE_SORT_KEY / ENCIN_ko_KR /
ENCI_Base (see en_make_sort_key.py) and runs the whole edit through a rehearsal-first
pipeline:

    0. refuse if EndNote is running (the library would be locked / half-written)
    1. back up sdb.eni
    2. REHEARSE on a throwaway copy: REINDEX -> UPDATE -> REINDEX -> integrity_check
       and re-derive every sort key; abort if anything disagrees
    3. only then apply the same steps to the live file, VACUUM, verify again
    4. on any post-apply failure, restore the backup automatically

Usage
-----
    python safe_refs_update.py --spec fix.json              # dry run (rehearsal only)
    python safe_refs_update.py --spec fix.json --apply      # rehearse, then apply

Spec format (JSON): record id -> column -> value. A list value for `author` is joined
with \\r, which is the separator EndNote expects.

    {
      "101": {"author": ["Alpha, A. B.", "Beta, C.", "Gamma, D."]},
      "102": {"author": ["Delta, Echo Foxtrot", "Golf, Hotel India"]}
    }

Character formatting: "text_styles" takes {"spans": [{"text": "Bacillus subtilis", "face":
"italic"}, {"within": "NAD+", "text": "+", "face": "superscript"}]} (merged with the record's existing
runs) or a raw XML string; see text_styles.py. Columns outside the spec must stay unchanged.

Exit codes: 0 ok | 1 verification failed / aborted | 2 bad input | 3 EndNote running
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from en_make_sort_key import en_make_sort_key, register  # noqa: E402
import text_styles  # noqa: E402

DEFAULT_DB = os.path.expanduser(r"~\Documents\Example Library.Data\sdb\sdb.eni")
ALLOWED_COLUMNS = {"author", "year", "title", "secondary_title", "volume", "number",
                   "pages", "electronic_resource_number", "reference_type", "url", "label",
                   "text_styles", "access_date", "publisher", "place_published"}
# `publisher` and `place_published` added. A Report-type record by an
# organization keeps the short corporate name in `author` and the full organization name in
# `publisher` (e.g. author FAO, publisher Food and Agriculture Organization); an empty publisher
# renders as a trailing ", ." in the reference list. Both columns
# take no part in the refs_ord sort key, which EN_MAKE_SORT_KEY builds from reference_type,
# author and year only (en_make_sort_key.py docstring), so they are safe for this pipeline --
# the same justification already recorded for `url` and `label` below.
# `access_date` added (plain text, printed by web-reference templates as "accessed <date>").
# `text_styles` added (italic genus/species, superscript +, subscript 2 in titles). The
# value is the XML EndNote keeps outside the text (see text_styles.py). A spec gives either the XML
# string or {"spans": [...]}, which is merged with the runs the record already has. Validation:
# well-formed XML, known field ids, every start inside the field text, faces italic/bold/
# superscript/subscript/underline, strictly ascending runs. Every column NOT named in the spec
# (the title above all) must be unchanged afterwards, in the rehearsal and on the live file.
# `url` added. A record can carry another paper's link while its DOI field is
# correct, and the url
# column takes no part in the refs_ord sort key, so it is safe for this pipeline.
# `label` added for per-manuscript tagging ("projectA; projectB" = the manuscript ids
# that cite the record).
# refs_ord keys are reference type, author and year only, so label is outside the sort key.
# A Smart Group "Label contains <id>" then shows one paper's references in EndNote.


def log(msg):
    print(msg, flush=True)


def endnote_running():
    # Decode as bytes, never text=True: on a Korean Windows tasklist emits cp949,
    # and an inherited PYTHONIOENCODING=utf-8 makes the decode raise. The stdout
    # attribute is then None and the membership test below dies with TypeError --
    # i.e. the crash lands INSIDE the "is EndNote open?" safety check, which is the
    # one place a failure must never be silent. Match on bytes to stay codec-free.
    try:
        out = subprocess.run(["tasklist"], capture_output=True, timeout=20).stdout
    except Exception:
        # Cannot tell whether EndNote is open. Assume it IS: refusing to run is the
        # safe direction, since writing to a library Word/EndNote has open corrupts it.
        return True
    if not out:
        return True
    return b"endnote.exe" in out.lower()


def load_spec(path):
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    spec = {}
    for rid, cols in raw.items():
        if not isinstance(cols, dict) or not cols:
            raise ValueError("record %s: expected a non-empty object of columns" % rid)
        clean = {}
        for col, val in cols.items():
            if col not in ALLOWED_COLUMNS:
                raise ValueError("record %s: column %r is not allowed" % (rid, col))
            if col == "text_styles":
                if isinstance(val, list):
                    val = {"spans": val}
                if not (val is None or isinstance(val, (str, dict))):
                    raise ValueError("record %s: text_styles must be an XML string or {\"spans\": [...]}" % rid)
                if isinstance(val, dict) and not isinstance(val.get("spans"), list):
                    raise ValueError("record %s: text_styles object needs a 'spans' list" % rid)
                clean[col] = val
                continue
            clean[col] = "\r".join(val) if isinstance(val, list) else val
        spec[int(rid)] = clean
    return spec


STYLE_TEXT_COLUMNS = tuple(sorted(set(text_styles.COLUMN_FIELDS)))


def read_rows(db, ids):
    """Full refs rows (column -> value) for `ids`, read-only."""
    con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    cur = con.cursor()
    cols = [r[1] for r in cur.execute("PRAGMA table_info(refs)")]
    rows = {}
    for rid in ids:
        cur.execute("SELECT * FROM refs WHERE id=?", (rid,))
        row = cur.fetchone()
        if row:
            rows[rid] = dict(zip(cols, row))
    con.close()
    return rows


def resolve_styles(spec, rows):
    """Turn every {"spans": [...]} text_styles value into XML (merged with the runs the record
    already has) and validate every text_styles value against the text it will format.
    Returns a list of error strings (empty = fine)."""
    errors = []
    for rid, cols in spec.items():
        if "text_styles" not in cols or rid not in rows:
            continue
        row = rows[rid]
        texts = {c: (cols[c] if isinstance(cols.get(c), str) else row.get(c)) for c in STYLE_TEXT_COLUMNS}
        val = cols["text_styles"]
        try:
            if isinstance(val, dict):
                cols["text_styles"] = text_styles.build_text_styles(row.get("text_styles") or "", texts,
                                                                    val["spans"])
            else:
                probs = text_styles.validate_text_styles(val, texts)
                if probs:
                    raise text_styles.StyleError("; ".join(probs))
        except text_styles.StyleError as exc:
            errors.append("#%s text_styles: %s" % (rid, exc))
    return errors


def read_targets(db, ids):
    con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    cur = con.cursor()
    found = {}
    for rid in ids:
        cur.execute("SELECT id, trash_state, reference_type, author, year FROM refs WHERE id=?", (rid,))
        row = cur.fetchone()
        if row:
            found[rid] = row
    con.close()
    return found


def apply_to(db, spec):
    """REINDEX -> UPDATE -> REINDEX on `db` (already a copy or the live file)."""
    con = sqlite3.connect(db)
    register(con)
    cur = con.cursor()
    cur.execute("REINDEX refs_ord_keys_index")
    n = 0
    for rid, cols in spec.items():
        sets = ", ".join("%s=?" % c for c in cols)
        cur.execute("UPDATE refs SET %s WHERE id=?" % sets, list(cols.values()) + [rid])
        n += cur.rowcount
    con.commit()
    cur.execute("REINDEX refs_ord_keys_index")
    con.commit()
    con.close()
    return n


def verify(db, spec, before=None):
    """integrity_check under the real collations + sort keys match a fresh derivation.
    `before` (read_rows output taken before the edit) additionally proves that every column NOT
    named in the spec is unchanged - the title included when only text_styles was edited."""
    con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    register(con)
    cur = con.cursor()
    problems = []

    cur.execute("PRAGMA integrity_check")
    res = [r[0] for r in cur.fetchall()]
    if res != ["ok"]:
        problems.append("integrity_check: %s" % res[:3])

    cur.execute("SELECT COUNT(*) FROM refs")
    n_refs = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM refs_ord")
    n_ord = cur.fetchone()[0]
    if n_refs != n_ord:
        problems.append("refs=%d but refs_ord=%d" % (n_refs, n_ord))

    for rid, cols in spec.items():
        cur.execute("SELECT trash_state, reference_type, author, year FROM refs WHERE id=?", (rid,))
        row = cur.fetchone()
        if not row:
            problems.append("#%s vanished" % rid)
            continue
        trash, rtype, author, year = row
        for col, want in cols.items():
            cur.execute("SELECT %s FROM refs WHERE id=?" % col, (rid,))
            got = cur.fetchone()[0]
            if got != want:
                problems.append("#%s.%s not written" % (rid, col))
        cur.execute("SELECT ro_trash_state, ro_key_1, ro_key_2, ro_key_3 FROM refs_ord WHERE ro_id=?", (rid,))
        ord_row = cur.fetchone()
        if not ord_row:
            problems.append("#%s missing from refs_ord" % rid)
            continue
        expect = (trash, en_make_sort_key(rtype, 1), en_make_sort_key(author, 2), en_make_sort_key(year, 3))
        if tuple(ord_row) != expect:
            problems.append("#%s sort key mismatch:\n      stored %r\n      expect %r" % (rid, tuple(ord_row), expect))
    con.close()
    after = read_rows(db, list(spec))
    if before is not None:
        for rid, cols in spec.items():
            for col, old in before.get(rid, {}).items():
                if col not in cols and after.get(rid, {}).get(col) != old:
                    problems.append("#%s.%s changed but is not in the spec" % (rid, col))
    for rid, cols in spec.items():
        if "text_styles" in cols and rid in after:
            row = after[rid]
            problems += ["#%s stored text_styles: %s" % (rid, p) for p in
                         text_styles.validate_text_styles(row.get("text_styles"),
                                                          {c: row.get(c) for c in STYLE_TEXT_COLUMNS})]
    return problems, n_refs


def rehearse(db, spec, before=None):
    """Copy `db`, run the whole edit on the copy and verify it; the copy is always removed.
    Returns (problems, rows_updated, n_refs). Raises on an SQLite error."""
    copy = db + ".rehearsal_%s" % time.strftime("%y%m%d_%H%M%S")
    shutil.copy2(db, copy)
    try:
        n = apply_to(copy, spec)
        problems, n_refs = verify(copy, spec, before)
    finally:
        if os.path.exists(copy):
            os.remove(copy)
    return problems, n, n_refs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True, help="JSON file: id -> column -> value")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--apply", action="store_true", help="write to the live library (default: rehearsal only)")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        log("[ERR] library not found: %s" % args.db)
        return 2
    try:
        spec = load_spec(args.spec)
    except Exception as exc:
        log("[ERR] bad spec: %s" % exc)
        return 2
    if not spec:
        log("[no-op] spec is empty — nothing to do")
        return 0
    # Read-only checks first (a bad spec is exit 2 whether or not EndNote is open); the EndNote
    # guard still fires before anything is copied or written.
    targets = read_targets(args.db, spec)
    missing = sorted(set(spec) - set(targets))
    if missing:
        log("[ERR] record id(s) not in the library: %s" % missing)
        return 2
    before = read_rows(args.db, list(spec))
    style_errors = resolve_styles(spec, before)
    if style_errors:
        for e in style_errors:
            log("[ERR] %s" % e)
        return 2
    if endnote_running():
        log("[ERR] EndNote.exe is running. Close EndNote first (the library must be unlocked).")
        return 3

    log("=== plan (%d record(s)) ===" % len(spec))
    for rid in sorted(spec):
        _, _, rtype, author, year = targets[rid]
        log("  #%s  (%s)" % (rid, year))
        for col, want in spec[rid].items():
            cur_val = author if col == "author" else None
            if col == "author":
                log("     before: %r" % (cur_val or "")[:88])
                log("     after : %s" % " | ".join(want.split("\r")))
            elif col == "text_styles":
                title = spec[rid].get("title", before[rid].get("title"))
                log("     text_styles: %s" % (text_styles.spans_of(want, title) or "(cleared)"))
            else:
                log("     %s -> %r" % (col, want))

    stamp = time.strftime("%y%m%d_%H%M%S")
    log("\n=== rehearsal on a copy ===")
    try:
        problems, n, n_refs = rehearse(args.db, spec, before)
    except Exception as exc:
        log("[ABORT] rehearsal raised: %s" % exc)
        return 1
    log("  rows updated: %d | refs: %d" % (n, n_refs))
    if problems:
        log("[ABORT] rehearsal verification failed:")
        for p in problems:
            log("    - %s" % p)
        return 1
    log("  integrity_check: ok | sort keys re-derived and matching | columns outside the spec unchanged")

    if not args.apply:
        log("\nDRY RUN — the live library was not touched. Re-run with --apply to commit.")
        return 0

    backup = args.db + ".bak_%s" % stamp
    shutil.copy2(args.db, backup)
    log("\n=== applying to the live library ===")
    log("  backup: %s" % backup)
    try:
        n = apply_to(args.db, spec)
        con = sqlite3.connect(args.db)
        register(con)
        con.execute("VACUUM")
        con.close()
        problems, n_refs = verify(args.db, spec, before)
    except Exception as exc:
        log("[FAIL] %s — restoring backup" % exc)
        shutil.copy2(backup, args.db)
        return 1
    if problems:
        log("[FAIL] post-apply verification failed — restoring backup:")
        for p in problems:
            log("    - %s" % p)
        shutil.copy2(backup, args.db)
        return 1

    log("  rows updated: %d | refs: %d | integrity_check: ok | sort keys verified" % (n, n_refs))
    log("\nDONE. Open EndNote to confirm, then re-run Word ▸ EndNote ▸ Update Citations and Bibliography.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
