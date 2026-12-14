"""Adversarial tests for the Zotero / Mendeley path: csl_fields.py, en_fields.py, csl_guard.py.

Run:  python tests/test_csl_guard.py
Exit: 0 all pass | 1 a detector missed its case

Fixtures are hand-built from the managers' documented field formats (no add-in installed): a Zotero ZOTERO_ITEM CSL_CITATION field split over several instrText runs, a Mendeley
Desktop CSL_CITATION field, and a Mendeley Cite content control. The same SHIFT / RESURRECTION
shapes the EndNote guard is tested on are rebuilt here, plus the cases that must NOT fire.
"""

import base64
import json
import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import cite_core  # noqa: E402
import csl_fields  # noqa: E402
import csl_guard  # noqa: E402
import en_fields  # noqa: E402

ITEMS = {1: ("Alpha", "2001", "10.1000/a1"), 2: ("Beta", "2002", "10.1000/b2"),
         3: ("Delta", "2003", "10.1000/d3"), 4: ("Epsilon", "2004", "")}
failures = []
tmp = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  — %s" % detail) if detail and not ok else ""))
    if not ok:
        failures.append(label)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def citation(ids, rendered, manager="zotero", cid="c1", uri=True, override=False, plain=None):
    items = []
    for i in ids:
        a, y, doi = ITEMS[i]
        ci = {"id": i, "itemData": {"id": i, "type": "article-journal", "title": "Paper %d" % i,
                                    "author": [{"family": a, "given": "A."}],
                                    "issued": {"date-parts": [[y]]}}}
        if doi:
            ci["itemData"]["DOI"] = doi
        if uri:
            ci["uris"] = ["http://zotero.org/users/local/x/items/I%04d" % i]
        items.append(ci)
    obj = {"citationID": cid, "citationItems": items,
           "schema": "https://github.com/citation-style-language/schema/raw/master/csl-citation.json"}
    shown = plain if plain is not None else rendered
    if manager == "zotero":
        obj["properties"] = {"formattedCitation": shown, "plainCitation": shown, "noteIndex": 0}
        if override:
            obj["properties"]["dontUpdate"] = True
    else:
        obj["properties"] = {"noteIndex": 0}
        obj["mendeley"] = {"formattedCitation": shown, "plainTextFormattedCitation": shown}
        if override:
            obj["manualOverride"] = {"isManuallyOverridden": True, "citeprocText": shown,
                                     "manualOverrideText": rendered}
    return json.dumps(obj)


def field(ids, rendered, manager="zotero", deleted=False, split=True, raw=None, **kw):
    it = "w:delInstrText" if deleted else "w:instrText"
    tt = "w:delText" if deleted else "w:t"
    head = "ADDIN ZOTERO_ITEM CSL_CITATION " if manager == "zotero" else "ADDIN CSL_CITATION "
    instr = " " + head + (raw if raw is not None else citation(ids, rendered, manager, **kw))
    if manager == "zotero":
        instr += " "
    chunks = [instr[i:i + 40] for i in range(0, len(instr), 40)] if split else [instr]
    body = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            + "".join('<w:r><%s xml:space="preserve">%s</%s></w:r>' % (it, esc(c), it) for c in chunks)
            + '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><%s>%s</%s></w:r>'
              '<w:r><w:fldChar w:fldCharType="end"/></w:r>' % (tt, esc(rendered), tt))
    return '<w:del w:id="1" w:author="t">%s</w:del>' % body if deleted else body


def sdt(ids, rendered, **kw):
    tag = csl_fields.SDT_PREFIX + base64.b64encode(citation(ids, rendered, "mendeley", **kw).encode()).decode()
    return ('<w:sdt><w:sdtPr><w:tag w:val="%s"/><w:id w:val="1"/></w:sdtPr><w:sdtContent>'
            '<w:r><w:t>%s</w:t></w:r></w:sdtContent></w:sdt>' % (tag, esc(rendered)))


def text(s):
    return '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % esc(s)


def D(*paras):
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="%s"><w:body>%s'
           '</w:body></w:document>' % (en_fields.W, "".join("<w:p>%s</w:p>" % p for p in paras)))
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    tmp.append(path)
    return path


def codes(findings):
    return [f[1] for f in findings]


print("-- parsing")
cs = en_fields.docx_citations(D(text("A ") + field([1, 2], "(Alpha, 2001; Beta, 2002)") + text(" b ")
                                + sdt([3], "(Delta, 2003)"),
                                field([4], "(Epsilon, 2004)", manager="mendeley", split=False)))
check("three managers' shapes read in order", [c["manager"] for c in cs] == ["zotero", "mendeley", "mendeley"],
      [c["manager"] for c in cs])
check("split Zotero instrText reassembled", [x["author"] for x in cs[0]["cites"]] == ["Alpha", "Beta"], cs[0])
check("key = item URI", cs[0]["cites"][0]["key"].endswith("/items/I0001"), cs[0]["cites"][0])
check("year and DOI decoded", (cs[0]["cites"][1]["year"], cs[0]["cites"][1]["doi"]) == ("2002", "10.1000/b2"))
check("Mendeley Cite content control decoded", cs[1]["cites"][0]["author"] == "Delta" and cs[1]["rendered"] == "(Delta, 2003)",
      cs[1])
nouri = en_fields.docx_citations(D(field([3], "(Delta, 2003)", uri=False)))
check("no URI -> doi key", nouri[0]["cites"][0]["key"] == "doi:10.1000/d3", nouri)
nouri = en_fields.docx_citations(D(field([4], "(Epsilon, 2004)", uri=False)))
check("no URI, no DOI -> id key", nouri[0]["cites"][0]["key"] == "id:4", nouri)
check("DOI url prefix normalised", csl_fields.norm_doi("https://doi.org/10.1000/AB") == "10.1000/ab")
mixed = en_fields.docx_citations(D(text("x {Alpha, 2001 #7} y") + field([2], "(Beta, 2002)")))
check("EndNote marker and Zotero field coexist", [c["manager"] for c in mixed] == ["endnote", "zotero"]
      and mixed[0]["cites"][0]["key"] == "en:7", mixed)
bibl = en_fields.docx_citations(D('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>'
                                  ' ADDIN ZOTERO_BIBL {"uncited":[]} CSL_BIBLIOGRAPHY </w:instrText></w:r>'
                                  '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>Alpha A. 2001.'
                                  '</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'))
check("bibliography field is not a citation", bibl == [], bibl)

print("-- precheck")
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)") + sdt([2], "(Beta, 2002)", cid="c2")))
check("clean document: no findings", f == [], f)
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)", deleted=True) + field([2], "(Beta, 2002)", cid="c2")))
check("tracked-deleted field BLOCKs", ("BLOCK", "deleted-field") in [(x[0], x[1]) for x in f], f)
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)", raw='{"citationID": "x", "citationItems": [')))
check("truncated json BLOCKs as malformed", "malformed" in codes(f), f)
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)", raw='{"citationID": "x", "citationItems": []}')))
check("empty citationItems BLOCKs as malformed", "malformed" in codes(f), f)
_, f = csl_guard.precheck(D(field([1], "(Alpha et al., 2001)", plain="(Alpha, 2001)")))
check("hand-edited rendering WARNs", "hand-edited" in codes(f), f)
_, f = csl_guard.precheck(D(field([1], "(see Alpha)", override=True)))
check("Zotero dontUpdate WARNs overridden, not hand-edited", codes(f) == ["overridden"], f)
_, f = csl_guard.precheck(D(sdt([1], "(see Alpha)", override=True, plain="(Alpha, 2001)")))
check("Mendeley manualOverride WARNs overridden", codes(f) == ["overridden"], f)
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)", uri=False)))
check("item without URI WARNs unlinked", codes(f) == ["unlinked"], f)
_, f = csl_guard.precheck(D(field([1], "(Alpha, 2001)") + field([2], "(Beta, 2002)")))
check("copy-pasted citationID WARNs", "duplicate-id" in codes(f), f)
_, f = csl_guard.precheck(D(text("{Alpha, 2001 #7} ") + field([2], "(Beta, 2002)")))
check("EndNote + CSL in one document WARNs", "mixed-managers" in codes(f), f)
check("CLI precheck exits 1 on BLOCK", csl_guard.main(["precheck", D(field([1], "(A, 2001)", deleted=True))]) == 1)
check("CLI --force exits 0", csl_guard.main(["precheck", "--force", D(field([1], "(A, 2001)", deleted=True))]) == 0)

print("-- verify")
before = D(field([1], "(Alpha, 2001)") + field([2], "(Beta, 2002)", cid="c2"),
           field([3], "(Delta, 2003)", cid="c3") + field([4], "(Epsilon, 2004)", cid="c4"))
snap = csl_guard.snapshot(before)
check("identical refresh passes", csl_guard.verify(snap, before) == [])
merged = D(field([2, 1], "(Beta, 2002; Alpha, 2001)"), field([3], "(Delta, 2003)", cid="c3")
           + field([4], "(Epsilon, 2004)", cid="c4"))
check("adjacent merge + reorder inside a group passes", csl_guard.verify(snap, merged) == [])
shifted = D(field([2], "(Beta, 2002)") + field([3], "(Delta, 2003)", cid="c2"),
            field([4], "(Epsilon, 2004)", cid="c3") + field([1], "(Alpha, 2001)", cid="c4"))
p = csl_guard.verify(snap, shifted)
check("SHIFT by one position fails", any(x.startswith("position 0") for x in p), p)
wrong = D(field([1], "(Delta, 2003)") + field([2], "(Beta, 2002)", cid="c2"),
          field([3], "(Delta, 2003)", cid="c3") + field([4], "(Epsilon, 2004)", cid="c4"))
p = csl_guard.verify(snap, wrong)
check("rendering naming another record's author fails", any("does not name 'Alpha'" in x for x in p), p)

before = D(field([1], "(Alpha, 2001)", deleted=True) + field([3], "(Delta, 2003)", cid="c3"))
snap = csl_guard.snapshot(before)
check("snapshot records the deleted item", len(snap["deleted_keys"]) == 1 and snap["deleted_keys"][0].endswith("I0001"))
back = D(field([1, 3], "(Alpha, 2001; Delta, 2003)"))
p = csl_guard.verify(snap, back)
check("RESURRECTION fails", p and p[0].startswith("RESURRECTED"), p)
check("replacement done right passes", csl_guard.verify(snap, D(field([3], "(Delta, 2003)", cid="c3"))) == [])
check("numbered style skips author check", csl_guard.verify(snap, D(field([3], "[1]", cid="c3"))) == [])
check("EndNote citations are ignored by csl verify",
      csl_guard.verify(snap, D(field([3], "(Delta, 2003)", cid="c3") + text(" {Zeta, 1990 #5}"))) == [])

print("-- core is manager-neutral")
check("align on string keys", cite_core.align([("a",), ("b",)], [("b", "a")]) == [])
check("align reports a shift", cite_core.align([("a",), ("b",)], [("b",), ("a",)]) != [])

for t in tmp:
    os.remove(t)
print("\n%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
