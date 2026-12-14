#!/usr/bin/env python
"""
docx_text.py — the ONE way manuscript-pipeline reads a .docx.

Why this module exists (a measured need, not a style preference).
`docx_paragraphs()` had been copy-pasted into many QC scripts, and the copies did
not agree with each other: some leaked raw markup into the text they analysed,
because `<w:t[^>]*>` also matches `<w:tbl>`, `<w:tc>`, `<w:top>`, `<w:tblPr>`.
On a typical 500-paragraph manuscript that is over a hundred paragraphs
polluted, and roughly a third of what those tools "read" was XML attributes, not
prose -- which is where phantom punctuation findings came from. Different
character totals for one file is the plain statement of the problem: the QC tools
were reasoning about different documents.

A parser fix applied in one copy never reached the others. That is the
whole argument for this module (SRP: applying a rule is a script's job, parsing
a .docx is not; DIP: leaf rules should ask for "paragraphs", not know about
zipfile and regex).

THREE VIEWS, because callers genuinely need different things (ISP -- one
function with flags beats three private variants):

  paragraphs(path)                      literal text, formatting flattened
  paragraphs(path, drop_superscript=1)  citation superscripts removed; use this
                                        whenever you reason about NUMBERS
  runs(path)                            (text, formatting) per run; the only way
                                        to answer a superscript/subscript/italic
                                        question at all

🔴 The formatting rule that keeps biting: superscript and subscript are RUN
properties. Joining <w:t> nodes throws them away, so a correctly typeset NAD⁺
reads as the literal string "NAD+", and a correct kcat/Km reads as "kcat/KM".
A plain-text rule for those produces false positives on every correctly
typeset instance. If your question is about formatting, use
runs(); never regex the joined text.

Tracked changes are resolved to the post-accept view (<w:del> dropped, <w:ins>
kept) -- python-docx silently drops <w:ins> and fabricates gaps.

Read-only. Never writes.
"""
import re
import zipfile

__all__ = ["paragraphs", "runs", "document_xml", "body_items", "is_superscript",
           "is_subscript", "is_italic", "EQ_TOKEN"]

# Anchored on the tag boundary. `<w:t[^>]*>` is the bug described above.
_W_T = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)
_W_P = re.compile(r"<w:p(?:\s[^>]*)?>.*?</w:p>", re.S)
_W_R = re.compile(r"<w:r(?:\s[^>]*)?>.*?</w:r>", re.S)
_W_DEL = re.compile(r"<w:del\b.*?</w:del>", re.S)
_OMATH = re.compile(r"<m:oMath[ >].*?</m:oMath>", re.S)

_SUP = re.compile(r'<w:vertAlign\s[^>]*w:val="superscript"')
_SUB = re.compile(r'<w:vertAlign\s[^>]*w:val="subscript"')
_ITAL = re.compile(r"<w:i\s*/>|<w:i\s[^>]*/>")

# Placeholder for an inline equation. An <m:oMath> keeps its text in <m:t>, not
# <w:t>, so a sentence built around one collapses ("To calculate the , the ...")
# and reads as a punctuation error -- a document with many equations produces
# a flood of such findings. Opaque on purpose: it
# marks that something was there without pretending to parse the maths
# (an optional external docx skill has a real OMML reader when the content matters).
EQ_TOKEN = "⌘EQ⌘"


def _unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'")
             .replace("&amp;", "&"))          # ampersand LAST


def is_superscript(run_xml):
    return bool(_SUP.search(run_xml))


def is_subscript(run_xml):
    return bool(_SUB.search(run_xml))


def is_italic(run_xml):
    return bool(_ITAL.search(run_xml))


def document_xml(path, accept_revisions=True):
    """Raw word/document.xml, with <w:del> removed by default."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    return _W_DEL.sub("", xml) if accept_revisions else xml


def runs(path, accept_revisions=True):
    """[(paragraph_index, [(text, run_xml), ...]), ...] — formatting preserved.

    The only view that can answer a superscript / subscript / italic question.
    paragraph_index is 1-based to match how the other tools report locations.
    """
    xml = document_xml(path, accept_revisions)
    out = []
    for i, para in enumerate(_W_P.findall(xml)):
        rs = []
        for r in _W_R.findall(para):
            t = "".join(_unescape(x) for x in _W_T.findall(r))
            rs.append((t, r))
        out.append((i + 1, rs))
    return out


def _equation_aware(para_xml, joined):
    """Insert EQ_TOKEN where each inline equation sat, preserving order."""
    parts, pos = [], 0
    for m in _OMATH.finditer(para_xml):
        seg = para_xml[pos:m.start()]
        parts.append("".join(_unescape(x) for x in _W_T.findall(seg)))
        parts.append(EQ_TOKEN)
        pos = m.end()
    parts.append("".join(_unescape(x) for x in _W_T.findall(para_xml[pos:])))
    rebuilt = "".join(parts)
    # sanity: stripping the tokens must reproduce the original text exactly
    return rebuilt if rebuilt.replace(EQ_TOKEN, "") == joined else joined


def _para_text(para, drop_superscript, mark_equations):
    if drop_superscript:
        t = "".join(
            "".join(_unescape(x) for x in _W_T.findall(r))
            for r in _W_R.findall(para) if not is_superscript(r))
        t = re.sub(r"\s+([.,;:)\]])", r"\1", t)
    else:
        t = "".join(_unescape(x) for x in _W_T.findall(para))
    if mark_equations and "<m:oMath" in para:
        t = _equation_aware(para, t)
    return t


def paragraphs(path, drop_superscript=False, accept_revisions=True,
               mark_equations=True, keep_empty=False):
    """Paragraph text.

    drop_superscript -- omit superscript runs. Numeric citations ARE
        superscripts, so joining them turns "70.0%" + cite "4-6" into
        "70.0%4-6", which reads as a number-glued-to-unit error (a false
        positive). Turn this on whenever the caller reasons about numbers.
        The space that belonged to the citation is absorbed too, so a dropped
        run cannot leave "D-glucose ." looking like space-before-punctuation.
    mark_equations -- substitute EQ_TOKEN for inline <m:oMath> (see EQ_TOKEN).
    keep_empty -- keep whitespace-only paragraphs (default: drop, as every
        predecessor did).
    """
    xml = document_xml(path, accept_revisions)
    out = []
    for para in _W_P.findall(xml):
        t = _para_text(para, drop_superscript, mark_equations)
        if keep_empty or t.strip():
            out.append(t)
    return out


_TBL_EDGE = re.compile(r"<w:tbl(?:\s[^>]*)?>|</w:tbl>")
_P_STYLE = re.compile(r'<w:pStyle\s[^>]*w:val="([^"]+)"')
_OUTLINE = re.compile(r'<w:outlineLvl\s[^>]*w:val="(\d+)"')


def body_items(path, drop_superscript=True, accept_revisions=True):
    """Paragraphs in document order WITH their place: the view a section-level
    question needs (how many words of prose does section 2 hold?).

    Returns [{"text", "in_table", "style", "heading_depth"}]. `in_table` is
    True for a paragraph inside any <w:tbl>, so a caller can keep table cells
    out of a prose count: paragraphs() returns them as ordinary paragraphs,
    which is right for a number check and wrong for a word budget.
    `heading_depth` is 1-based from a `Heading N` style or <w:outlineLvl>
    (0 = no heading style). Empty paragraphs are dropped.
    """
    xml = document_xml(path, accept_revisions)
    edges, depth = [], 0
    for m in _TBL_EDGE.finditer(xml):
        depth += -1 if m.group(0).startswith("</") else 1
        edges.append((m.start(), depth))
    out, k, cur = [], 0, 0
    for m in _W_P.finditer(xml):
        while k < len(edges) and edges[k][0] < m.start():
            cur = edges[k][1]
            k += 1
        para = m.group(0)
        t = _para_text(para, drop_superscript, True)
        if not t.strip():
            continue
        sm = _P_STYLE.search(para)
        style = sm.group(1) if sm else ""
        hd = 0
        hm = re.match(r"(?i)heading\s*(\d)", style)
        om = _OUTLINE.search(para)
        if hm:
            hd = int(hm.group(1))
        elif om and int(om.group(1)) < 9:
            hd = int(om.group(1)) + 1
        elif re.match(r"(?i)title$", style):
            hd = 1
        out.append({"text": t, "in_table": cur > 0, "style": style, "heading_depth": hd})
    return out


# ─────────────────────────────────────────────────────────────── self-test ──
def _mk(path, paras):
    """paras = list of list-of-(text, rpr_xml)."""
    body = []
    for rs in paras:
        body.append("<w:p>%s</w:p>" % "".join(
            "<w:r>%s<w:t xml:space='preserve'>%s</w:t></w:r>"
            % (rpr, t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
            for t, rpr in rs))
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'"
           " xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'>"
           "<w:body>%s</w:body></w:document>" % "".join(body))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


def _run_self_test():
    import os, sys, tempfile
    td = tempfile.mkdtemp()
    ok = True
    SUP = '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
    SUB = '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr>'

    def check(name, cond, detail=""):
        nonlocal ok
        print("  %s  %s%s" % ("PASS" if cond else "FAIL", name,
                              "" if cond else "   <- " + detail))
        if not cond:
            ok = False

    # 🔴 the regression this module exists for: a table must not leak markup.
    tbl = os.path.join(td, "tbl.docx")
    doc = ("<?xml version='1.0'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body><w:tbl><w:tblPr><w:tblW w:w='5000' w:type='pct'/></w:tblPr>"
           "<w:tr><w:tc><w:tcPr><w:top w:val='single' w:sz='4'/></w:tcPr>"
           "<w:p><w:r><w:t>Cell text</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
           "<w:p><w:r><w:t>Body text</w:t></w:r></w:p></w:body></w:document>")
    with zipfile.ZipFile(tbl, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    ps = paragraphs(tbl)
    check("table markup does not leak into text",
          not any("<w:" in p for p in ps), str(ps))
    check("table cell text is still read", any("Cell text" in p for p in ps), str(ps))

    # tracked changes: <w:ins> kept, <w:del> dropped
    trk = os.path.join(td, "trk.docx")
    doc = ("<?xml version='1.0'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body><w:p>"
           "<w:del><w:r><w:delText>OLD </w:delText></w:r></w:del>"
           "<w:ins><w:r><w:t>NEW </w:t></w:r></w:ins>"
           "<w:r><w:t>tail</w:t></w:r></w:p></w:body></w:document>")
    with zipfile.ZipFile(trk, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    t = paragraphs(trk)[0]
    check("insertion kept, deletion dropped", t == "NEW tail", repr(t))

    # superscript view
    sup = os.path.join(td, "sup.docx")
    _mk(sup, [[("yields reached 70.0%", ""), ("4-6", SUP), (". Next.", "")]])
    check("default keeps the citation", "70.0%4-6" in paragraphs(sup)[0],
          repr(paragraphs(sup)[0]))
    check("drop_superscript removes it",
          paragraphs(sup, drop_superscript=True)[0] == "yields reached 70.0%. Next.",
          repr(paragraphs(sup, drop_superscript=True)[0]))

    # dropping a run must not create space-before-punctuation
    sp = os.path.join(td, "sp.docx")
    _mk(sp, [[("reported for D-glucose ", ""), ("5", SUP), (". The next", "")]])
    check("no space-before-punctuation artifact",
          " ." not in paragraphs(sp, drop_superscript=True)[0],
          repr(paragraphs(sp, drop_superscript=True)[0]))

    # runs() exposes formatting the joined text cannot
    r = runs(sup)[0][1]
    check("runs() reports superscript",
          any(is_superscript(x) for _, x in r) and
          not all(is_superscript(x) for _, x in r), str([(t, is_superscript(x)) for t, x in r]))
    sb = os.path.join(td, "sb.docx")
    _mk(sb, [[("K", ""), ("m", SUB)]])
    check("runs() reports subscript",
          any(is_subscript(x) for _, x in runs(sb)[0][1]))

    # equations
    eq = os.path.join(td, "eq.docx")
    doc = ("<?xml version='1.0'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'"
           " xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'>"
           "<w:body><w:p><w:r><w:t xml:space='preserve'>To calculate the </w:t></w:r>"
           "<m:oMath><m:r><m:t>TTN</m:t></m:r></m:oMath>"
           "<w:r><w:t xml:space='preserve'>, the solution held NADH.</w:t></w:r>"
           "</w:p></w:body></w:document>")
    with zipfile.ZipFile(eq, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    et = paragraphs(eq)[0]
    check("equation gap is marked, not collapsed",
          EQ_TOKEN in et and " , " not in et, repr(et))
    check("mark_equations=False restores old behavior",
          EQ_TOKEN not in paragraphs(eq, mark_equations=False)[0])

    # Entity handling: &amp; must decode LAST. Written raw (not via _mk, which
    # escapes) so the file really contains `&amp;lt;` -- decoding & first would
    # turn that into "<" and silently inject markup into the text.
    amp = os.path.join(td, "amp.docx")
    doc = ("<?xml version='1.0'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body><w:p><w:r><w:t>Tris &amp; HCl, literal &amp;lt;tag&amp;gt;</w:t></w:r>"
           "</w:p></w:body></w:document>")
    with zipfile.ZipFile(amp, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    got = paragraphs(amp)[0]
    check("ampersand decoded last (no injected markup)",
          got == "Tris & HCl, literal &lt;tag&gt;", repr(got))

    # empty paragraphs dropped by default (matches every predecessor)
    emp = os.path.join(td, "emp.docx")
    _mk(emp, [[("real", "")], [("   ", "")], [("also real", "")]])
    check("blank paragraphs dropped by default", len(paragraphs(emp)) == 2)
    check("keep_empty=True keeps them", len(paragraphs(emp, keep_empty=True)) == 3)

    # body_items: table cells are marked, heading depth comes from the style
    bi = os.path.join(td, "bi.docx")
    doc = ("<?xml version='1.0'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body>"
           "<w:p><w:pPr><w:pStyle w:val=\"Heading2\"/></w:pPr><w:r><w:t>Routes</w:t></w:r></w:p>"
           "<w:p><w:r><w:t>Prose before the table.</w:t></w:r></w:p>"
           "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell one</w:t></w:r></w:p>"
           "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Nested cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
           "<w:p><w:r><w:t>Cell tail</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
           "<w:p><w:r><w:t>Prose after the table.</w:t></w:r></w:p>"
           "</w:body></w:document>")
    with zipfile.ZipFile(bi, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    items = body_items(bi)
    check("body_items marks table cells, nested ones too",
          [i["in_table"] for i in items] == [False, False, True, True, True, False], str(items))
    check("body_items reads heading depth from the style",
          items[0]["heading_depth"] == 2 and items[1]["heading_depth"] == 0, str(items[:2]))

    print("\n%s" % ("ALL PASS" if ok else "SELF-TEST FAILED"))
    return ok


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if "--self-test" in sys.argv:
        sys.exit(0 if _run_self_test() else 1)
    print(__doc__)
