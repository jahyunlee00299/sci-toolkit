"""Adversarial tests for csl_style.py on a synthetic CSL style and hand-broken copies of it.

Run:  python tests/test_csl_style.py [DIR_WITH_REAL_STYLES]
Exit: 0 all pass | 1 a check missed its case

With a directory argument every *.csl in it must also lint without ERROR (the official
repository's styles are the reference: github.com/citation-style-language/styles).
"""

import glob
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import csl_style  # noqa: E402

failures = []
tmp = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  — %s" % detail) if detail and not ok else ""))
    if not ok:
        failures.append(label)


BASE = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
  <info><title>Test Style</title><id>http://example.org/styles/test</id>
    <updated>2025-01-15T00:00:00+00:00</updated></info>
  <macro name="author"><names variable="author"><name form="short" and="symbol"/></names></macro>
  <macro name="year"><date variable="issued"><date-part name="year"/></date></macro>
  <macro name="sort-year"><date variable="issued"><date-part name="year"/></date></macro>
  <citation><sort><key macro="sort-year"/></sort>
    <layout prefix="(" suffix=")" delimiter="; "><group delimiter=", ">
      <text macro="author"/><text macro="year"/></group></layout></citation>
  <bibliography><layout><text macro="author"/><text variable="title" prefix=". "/></layout></bibliography>
</style>"""

DEPENDENT = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0" default-locale="en-US">
  <info><title>Child</title><id>http://example.org/styles/child</id>
    <link href="http://example.org/styles/test" rel="independent-parent"/>
    <updated>2025-01-15T00:00:00+00:00</updated></info>
</style>"""


def S(text, name="s.csl", d=None):
    d = os.path.realpath(d or tempfile.mkdtemp())
    if os.path.basename(name) != name or name in ("", ".", ".."):
        raise ValueError("style name must be a bare file name: %r" % name)
    p = os.path.join(d, name)
    if os.path.dirname(os.path.realpath(p)) != d:
        raise ValueError("style path escapes its temp dir: %r" % p)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    tmp.append(p)
    return p


def codes(path, parent_dir=None):
    return [(f.level, f.code) for f in csl_style.lint(path, parent_dir)]


print("-- lint")
check("valid style: no findings", codes(S(BASE)) == [], codes(S(BASE)))
check("macro used only by <key> counts as used", ("WARN", "macro-unused") not in codes(S(BASE)))
check("not XML", ("ERROR", "not-xml") in codes(S(BASE[:200])))
check("wrong root", ("ERROR", "not-csl") in codes(S("<html/>")))
check("version 0.8", ("ERROR", "version") in codes(S(BASE.replace('class="in-text" version="1.0"', 'class="in-text" version="0.8"'))))
check("missing id", ("ERROR", "info-id") in codes(S(BASE.replace("<id>http://example.org/styles/test</id>", ""))))
check("missing updated WARNs", ("WARN", "info-updated") in codes(S(BASE.replace(
    "<updated>2025-01-15T00:00:00+00:00</updated>", ""))))
check("bad class", ("ERROR", "class") in codes(S(BASE.replace('class="in-text"', 'class="footnote"'))))
no_cit = BASE[:BASE.index("<citation>")] + BASE[BASE.index("</citation>") + len("</citation>"):]
check("independent style without citation", ("ERROR", "no-citation") in codes(S(no_cit)))
check("undefined macro", ("ERROR", "macro-undefined") in codes(S(BASE.replace('<text macro="year"/>',
                                                                            '<text macro="yaer"/>'))))
check("undefined sort-key macro", ("ERROR", "macro-undefined") in codes(S(BASE.replace('<key macro="sort-year"/>',
                                                                                     '<key macro="nope"/>'))))
dup = BASE.replace('<macro name="sort-year">', '<macro name="year">')
check("duplicate macro", ("ERROR", "macro-duplicate") in codes(S(dup)))
cyc = BASE.replace('<macro name="year"><date', '<macro name="year"><text macro="author"/><date').replace(
    '<macro name="author"><names', '<macro name="author"><text macro="year"/><names')
check("macro cycle", ("ERROR", "macro-cycle") in codes(S(cyc)), codes(S(cyc)))
check("unused macro WARNs", ("WARN", "macro-unused") in codes(S(BASE.replace(
    "</style>", '<macro name="orphan"><text variable="title"/></macro></style>'))))
check("unknown variable WARNs", ("WARN", "variable-unknown") in codes(S(BASE.replace(
    'variable="title"', 'variable="journal"'))))
check("bibliography without layout", ("ERROR", "bib-no-layout") in codes(S(BASE.replace(
    '<bibliography><layout><text macro="author"/><text variable="title" prefix=". "/></layout></bibliography>',
    "<bibliography/>"))))
d = tempfile.mkdtemp()
S(BASE, "test.csl", d)
child = S(DEPENDENT, "child.csl", d)
check("dependent style with parent present: clean", codes(child, d) == [], codes(child, d))
check("dependent style, parent missing WARNs", ("WARN", "parent-missing") in codes(S(DEPENDENT), tempfile.mkdtemp()))
check("dependent style carrying a citation", ("ERROR", "dependent-has-body") in codes(S(DEPENDENT.replace(
    "</style>", "<citation><layout/></citation></style>"))))
check("CLI lint exits 1 on ERROR", csl_style.main(["lint", S(BASE[:200])]) == 1)
check("CLI lint exits 0 on a valid style", csl_style.main(["lint", S(BASE)]) == 0)

print("-- diff")
edited = BASE.replace('and="symbol"', 'and="text"').replace('delimiter="; "', 'delimiter=", "')
ch = csl_style.diff(S(BASE), S(edited))
check("diff names the changed macro and layout", "macro changed: author" in ch and "citation/layout changed" in ch, ch)
check("identical styles: no change", csl_style.diff(S(BASE), S(BASE)) == [])

print("-- render")
try:
    import citeproc  # noqa: F401
    items = [{"id": "x", "type": "article-journal", "title": "A title", "author": [{"family": "Kim", "given": "M."}],
              "issued": {"date-parts": [[2021]]}}]
    c, b = csl_style.render(S(BASE), items)
    check("render author-date citation", c == ["(Kim, 2021)"], c)
    check("render bibliography", b and b[0].startswith("Kim"), b)
    c, _ = csl_style.render(child, items, d)
    check("dependent style renders through its parent", c == ["(Kim, 2021)"], c)
    try:
        csl_style.render(S(DEPENDENT), items, tempfile.mkdtemp())
        check("dependent without parent refuses", False)
    except FileNotFoundError:
        check("dependent without parent refuses", True)
except ImportError:
    print("  [SKIP] citeproc-py not installed")

if len(sys.argv) > 1:
    print("-- real styles in %s" % sys.argv[1])
    for p in sorted(glob.glob(os.path.join(sys.argv[1], "*.csl"))):
        errs = [f for f in csl_style.lint(p, sys.argv[1]) if f.level == "ERROR"]
        check("lint %s" % os.path.basename(p), not errs, errs)

for t in tmp:
    os.remove(t)
print("\n%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
