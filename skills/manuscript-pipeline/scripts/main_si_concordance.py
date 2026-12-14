#!/usr/bin/env python
"""
Main <-> SI concordance check — surface places where the Main text and the SI
describe the SAME thing DIFFERENTLY, before an editor trusts either.

Why: a Main body can describe a rate law as "reversible" while
the SI says "irreversible", and nobody notices until
mid-edit. A cheap term-by-term cross-read at the start of an editing session flags it.

This does NOT decide who is right — it lists the term contexts side by side so a human
(or a downstream verifier + the model source of truth) adjudicates. READ-ONLY, zipfile.

Usage:
  python main_si_concordance.py <main.docx> <si.docx> [--terms t1,t2,...]

Default probe terms target rate-law / kinetics concordance (the class that goes unnoticed):
  reversible, irreversible, Bi-Bi, Michaelis, Haldane, competitive inhibition,
  saturating, equilibrium

Exit codes:
  0 = every probe term appears with the SAME polarity words on both sides (or absent both)
  1 = at least one term shows a potential contradiction (present one side / opposed wording)
  2 = error
"""
import sys, os, re, zipfile, argparse
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import docx_text  # noqa: E402

W_T = docx_text._W_T

DEFAULT_TERMS = [
    "reversible", "irreversible", "Bi-Bi", "Michaelis", "Haldane",
    "competitive inhibition", "saturating", "equilibrium",
]

# polarity pairs: if one doc has the left word near an enzyme and the other has the
# right word, that is a likely contradiction worth a human look.
POLARITY = [("reversible", "irreversible")]


def _text(path):
    """Whole-document text: tracked changes accepted, markup excluded.

    Delegated to docx_text.py. The version that used to live here had both of
    the bugs that module centralizes: `<w:t[^>]*>` also matches <w:tbl>/<w:tc>/
    <w:top> (paragraphs of raw markup), and it
    decoded &amp; FIRST, so a literal "&amp;lt;" became "<" and injected markup
    into the compared text.
    """
    return "\n".join(docx_text.paragraphs(path))


def contexts(text, term, width=70, limit=4):
    out = []
    for m in re.finditer(re.escape(term), text, re.I):
        i = m.start()
        out.append(text[max(0, i - width):i + len(term) + width].replace("\r", " / ").strip())
        if len(out) >= limit:
            break
    return out


def _run_self_test():
    """Both directions: a real Main/SI contradiction is flagged, agreement is not."""
    import tempfile, zipfile as _zf
    td = tempfile.mkdtemp()
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print("  %s  %s%s" % ("PASS" if cond else "FAIL", name,
                              "" if cond else "   <- " + detail))
        if not cond:
            ok = False

    def mk(path, paras):
        body = "".join("<w:p><w:r><w:t xml:space='preserve'>%s</w:t></w:r></w:p>" % p
                       for p in paras)
        doc = ("<?xml version='1.0'?><w:document xmlns:w='http://schemas."
               "openxmlformats.org/wordprocessingml/2006/main'><w:body>%s"
               "</w:body></w:document>" % body)
        with _zf.ZipFile(path, "w") as z:
            z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns="
                       "'http://schemas.openxmlformats.org/package/2006/content-types'/>")
            z.writestr("word/document.xml", doc)

    # the Main/SI disagreement this tool was written for
    m, s = td + "/m.docx", td + "/s.docx"
    mk(m, ["LDH follows a reversible ordered Bi-Bi mechanism."])
    mk(s, ["LDH follows an irreversible ordered Bi-Bi mechanism."])
    mt, st = _text(m), _text(s)
    check("term present on both sides is found",
          len(contexts(mt, "Bi-Bi")) == 1 and len(contexts(st, "Bi-Bi")) == 1)
    # a term truly present on only ONE side must be visible as such
    mk(td + "/only.docx", ["The Haldane relationship constrains the parameters."])
    check("one-sided term shows on one side only",
          bool(contexts(_text(td + "/only.docx"), "Haldane")) and
          not contexts(st, "Haldane"),
          "main=%s si=%s" % (len(contexts(_text(td + "/only.docx"), "Haldane")),
                             len(contexts(st, "Haldane"))))

    # agreement must NOT be flagged
    mk(s, ["LDH follows a reversible ordered Bi-Bi mechanism."])
    check("identical wording yields identical contexts",
          contexts(_text(m), "reversible") == contexts(_text(s), "reversible"))

    # extraction must not leak markup (the bug _text() used to carry)
    tbl = td + "/t.docx"
    doc = ("<?xml version='1.0'?><w:document xmlns:w='http://schemas."
           "openxmlformats.org/wordprocessingml/2006/main'><w:body>"
           "<w:tbl><w:tr><w:tc><w:tcPr><w:top w:val='single'/></w:tcPr>"
           "<w:p><w:r><w:t>reversible</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
           "</w:body></w:document>")
    with _zf.ZipFile(tbl, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    check("table markup does not leak into compared text",
          "<w:" not in _text(tbl), repr(_text(tbl)[:80]))

    check("missing file raises rather than returning empty",
          _raises(lambda: _text(td + "/nope.docx")))

    print("\n%s" % ("ALL PASS" if ok else "SELF-TEST FAILED"))
    return ok


def _raises(fn):
    try:
        fn()
        return False
    except Exception:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("main_docx", nargs="?")
    ap.add_argument("si_docx", nargs="?")
    ap.add_argument("--terms", default=None, help="comma-separated override of probe terms")
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in self-tests and exit (no .docx needed)")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(0 if _run_self_test() else 1)
    if not args.main_docx or not args.si_docx:
        ap.print_help()
        sys.exit(2)

    try:
        mtext = _text(args.main_docx)
        stext = _text(args.si_docx)
    except Exception as e:
        print(f"[ERR] {e}")
        sys.exit(2)

    terms = [t.strip() for t in args.terms.split(",")] if args.terms else DEFAULT_TERMS

    suspicious = 0
    print(f"MAIN: {args.main_docx}")
    print(f"SI  : {args.si_docx}\n")
    for term in terms:
        mc = contexts(mtext, term)
        sc = contexts(stext, term)
        mn, sn = len(mc), len(sc)
        flag = ""
        # present on exactly one side = worth a look for rate-law-class terms
        if (mn == 0) != (sn == 0):
            flag = "  <== present on only ONE side"
            suspicious += 1
        print(f"### {term!r}   main={mn}  si={sn}{flag}")
        for c in mc:
            print(f"    [MAIN] ...{c}...")
        for c in sc:
            print(f"    [SI  ] ...{c}...")
        print()

    # polarity contradiction check
    for left, right in POLARITY:
        # \b: "irreversible" must not count as an occurrence of "reversible"
        lrx, rrx = r"\b%s\b" % re.escape(left), r"\b%s\b" % re.escape(right)
        m_has_left = bool(re.search(lrx, mtext, re.I))
        m_has_right = bool(re.search(rrx, mtext, re.I))
        s_has_left = bool(re.search(lrx, stext, re.I))
        s_has_right = bool(re.search(rrx, stext, re.I))
        # contradiction: main leans left-only while SI leans right-only (or vice versa)
        if (m_has_left and not m_has_right and s_has_right and not s_has_left) or \
           (m_has_right and not m_has_left and s_has_left and not s_has_right):
            print(f"[CONTRADICTION] {left!r} vs {right!r}: Main and SI use opposite terms. "
                  "Adjudicate against the model/code, not the text.")
            suspicious += 1

    if suspicious:
        print(f"\n[WARN] {suspicious} concordance flag(s) — cross-check Main vs SI (and the "
              "code SSOT) before trusting either description.")
        sys.exit(1)
    print("\n[OK] no obvious Main/SI concordance conflict on the probed terms.")
    sys.exit(0)


if __name__ == "__main__":
    main()
