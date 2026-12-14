"""Tests for text_styles.py (character formatting runs in refs.text_styles).

Run:  python tests/test_text_styles.py
Exit: 0 all pass | 1 a rule failed

Pure cases use synthetic titles. The replay case reads the live library through a
read-only connection (skipped when the library is absent) and checks that every stored
text_styles value round-trips byte for byte and passes validation.
"""

import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, SKILL)
import text_styles as ts  # noqa: E402

DB = os.path.expanduser(r"~\Documents\Example Library.Data\sdb\sdb.eni")
failures = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  - " + detail) if detail and not ok else ""))
    if not ok:
        failures.append(label)


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ts.StyleError:
        return True
    except Exception as exc:  # wrong exception type is a failure too
        print("        unexpected %r" % exc)
        return False
    return False


TITLE = "Growth of Bacillus subtilis on a model substrate"


def main():
    # ---- build: fresh field -------------------------------------------------------------
    xml = ts.build_text_styles("", {"title": TITLE},
                               [{"text": "Bacillus subtilis", "face": "italic"}])
    s = TITLE.index("Bacillus subtilis")
    e = s + len("Bacillus subtilis")
    want = '<record><field id="4"><run start="0" /><run face="italic" start="%d" /><run start="%d" /></field></record>' % (s, e)
    check("fresh field gets plain/italic/plain runs", xml == want, xml)
    check("built XML validates", ts.validate_text_styles(xml, {"title": TITLE}) == [])

    # ---- idempotent ----------------------------------------------------------------------
    again = ts.build_text_styles(xml, {"title": TITLE}, [{"text": "Bacillus subtilis", "face": "italic"}])
    check("re-applying the same span is a no-op", again == xml, again)

    # ---- merge with existing runs of the same field -------------------------------------
    t2 = "Lactate oxidase from Lactobacillus plantarum is NAD+ dependent"
    existing = '<record><field id="4"><run start="0" /><run face="italic" start="20" /><run start="43" /></field><field id="20"><run face="underline" start="0" /></field></record>'
    out = ts.build_text_styles(existing, {"title": t2, "url": "http://x"},
                               [{"within": "NAD+", "text": "+", "face": "superscript"}])
    check("existing italic run kept", 'face="italic" start="20"' in out, out)
    check("other field untouched", '<field id="20"><run face="underline" start="0" /></field>' in out, out)
    plus = t2.index("NAD+") + 3
    check("superscript added at the plus sign",
          ('face="superscript" start="%d"' % plus) in out and ('<run start="%d" />' % (plus + 1)) in out, out)
    check("merged XML validates", ts.validate_text_styles(out, {"title": t2, "url": "http://x"}) == [])

    # ---- a conflicting face on the same characters is refused ----------------------------
    check("overlap with a different face refused",
          raises(ts.build_text_styles, existing, {"title": t2, "url": "x"},
                 [{"text": "Lactobacillus", "face": "superscript"}]))

    # ---- charset runs survive a merge ----------------------------------------------------
    cs = '<record><field id="4"><run start="0" /><run charset="161" start="5" /><run start="6" /></field></record>'
    out = ts.build_text_styles(cs, {"title": "abcdeα Escherichia coli"},
                               [{"text": "Escherichia coli", "face": "italic"}])
    check("charset run preserved", 'charset="161" start="5"' in out, out)

    # ---- span resolution rules -----------------------------------------------------------
    check("missing word refused", raises(ts.build_text_styles, "", {"title": TITLE},
                                         [{"text": "Escherichia", "face": "italic"}]))
    dup = "E. coli and E. coli again"
    check("ambiguous word refused without nth/all", raises(ts.build_text_styles, "", {"title": dup},
                                                           [{"text": "E. coli", "face": "italic"}]))
    out = ts.build_text_styles("", {"title": dup}, [{"text": "E. coli", "face": "italic", "all": True}])
    check("all=true styles every occurrence", out.count('face="italic"') == 2, out)
    out = ts.build_text_styles("", {"title": dup}, [{"text": "E. coli", "face": "italic", "nth": 2}])
    check("nth=2 styles the second occurrence only",
          ('face="italic" start="%d"' % dup.rindex("E. coli")) in out and out.count('face="italic"') == 1, out)
    check("bad face refused", raises(ts.build_text_styles, "", {"title": TITLE},
                                     [{"text": "Bacillus subtilis", "face": "strikeout"}]))
    check("empty text refused", raises(ts.build_text_styles, "", {"title": TITLE},
                                       [{"text": "", "face": "italic"}]))

    # ---- offsets are UTF-16 code units ---------------------------------------------------
    astral = "\U0001D400 Escherichia coli"       # one astral char = two UTF-16 units
    out = ts.build_text_styles("", {"title": astral}, [{"text": "Escherichia coli", "face": "italic"}])
    check("astral character counts as two units", 'face="italic" start="3"' in out, out)
    check("astral XML validates", ts.validate_text_styles(out, {"title": astral}) == [])

    # ---- validator refusals --------------------------------------------------------------
    texts = {"title": "abcdef"}
    bad = {
        "not well formed": '<record><field id="4"><run start="0" />',
        "wrong root": '<records></records>',
        "unknown field id": '<record><field id="999"><run start="0" /></field></record>',
        "field text missing": '<record><field id="20"><run start="0" /></field></record>',
        "start past the text": '<record><field id="4"><run start="0" /><run face="italic" start="9" /></field></record>',
        "start equal to length": '<record><field id="4"><run start="0" /><run face="italic" start="6" /></field></record>',
        "runs not ascending": '<record><field id="4"><run start="0" /><run face="italic" start="4" /><run start="2" /></field></record>',
        "duplicate start": '<record><field id="4"><run start="0" /><run face="italic" start="2" /><run start="2" /></field></record>',
        "first run not at 0": '<record><field id="4"><run face="italic" start="2" /></field></record>',
        "face not allowed": '<record><field id="4"><run start="0" /><run face="strikeout" start="2" /></field></record>',
        "unknown attribute": '<record><field id="4"><run start="0" size="9" /></field></record>',
        "non-integer start": '<record><field id="4"><run start="x" /></field></record>',
        "negative start": '<record><field id="4"><run start="-1" /></field></record>',
        "duplicate field": '<record><field id="4"><run start="0" /></field><field id="4"><run start="0" /></field></record>',
        "stray element": '<record><field id="4"><run start="0" /><b/></field></record>',
    }
    for name, x in bad.items():
        check("validator refuses: " + name, ts.validate_text_styles(x, texts) != [], x)
    for good in ('', None):
        check("validator accepts empty value %r" % (good,), ts.validate_text_styles(good, texts) == [])
    for face in ("italic", "bold", "superscript", "subscript", "underline"):
        x = '<record><field id="4"><run start="0" /><run face="%s" start="2" /></field></record>' % face
        check("validator accepts face " + face, ts.validate_text_styles(x, texts) == [], x)

    # ---- replay on the live library (read-only) ------------------------------------------
    if os.path.exists(DB):
        con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
        rows = con.execute("SELECT id, text_styles, author, title, url, keywords, abstract "
                           "FROM refs WHERE text_styles IS NOT NULL AND text_styles != ''").fetchall()
        con.close()
        n_rt = n_ok = 0
        bad_rows = []
        for rid, tsx, author, title, url, kw, ab in rows:
            texts = {"author": author, "title": title, "url": url, "keywords": kw, "abstract": ab}
            if ts.roundtrip(tsx) == tsx:
                n_rt += 1
            probs = ts.validate_text_styles(tsx, texts)
            if not probs:
                n_ok += 1
            else:
                bad_rows.append((rid, probs))
        check("replay: %d stored values round-trip byte for byte" % len(rows), n_rt == len(rows),
              "%d/%d" % (n_rt, len(rows)))
        check("replay: %d stored values validate" % len(rows), n_ok == len(rows), str(bad_rows[:3]))
    else:
        print("  [SKIP] replay (library not present)")

    print("\n%s" % ("ALL PASS" if not failures else "%d FAILED: %s" % (len(failures), failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
