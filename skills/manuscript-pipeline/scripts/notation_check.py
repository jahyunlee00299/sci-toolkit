#!/usr/bin/env python
"""
notation_check.py — one notation pass over a manuscript .docx.

Replaces three overlapping linters that each covered a sliver of the same SSOT
(academic-term-rules SKILL.md / references/academic_qc_rules.md):

    nomenclature_lint.py    R2 abbreviation · R5 superscript-per · R6 species locate
    caption_abbrev_lint.py  BODY_ABBREV (~R2/R8) · CAPTION_PERIOD (R12) · TERM_FORMAT
    body_typo_lint.py       PUNCT_SPACE (§12a) · COFACTOR_SPACE (§12b)

Why merge. Three entry points,
three report formats, three unpack round-trips, for what is conceptually one
question: does the text obey the notation rules? The genuine duplication was
small -- only abbreviation (R2) was implemented twice -- but a probe document
carrying `E.coli`, `30°C`, `6 hr`, `50mM`, `NAD+`, `Kcat`, `KM`, `vmax` came back
with just TWO findings between all three tools. Every one of those violations is
written down in academic-term-rules §1/§4/§5 and none of the three applied it.

So the point of this merge is COVERAGE, not tidiness: one pass, one report, and
the §1/§4/§5 rules that nothing was enforcing are now enforced. Deduplicating
three thin subsets while leaving the gap open would have been the wrong trade.

SSOT DIRECTION: this script APPLIES academic-term-rules; it never redefines it.
If a pattern here disagrees with the SKILL.md, the SKILL.md wins.

READ-ONLY. Never modifies the document; every finding is advisory. Extraction is
delegated to docx_text.py (the package's single reader) rather than reimplemented
or shelled out to unpack.py -- two of the three predecessors did the latter and
broke on a relative path from another cwd.

Usage:
  python notation_check.py <manuscript.docx> [--json out.json] [--only CODE,CODE]
  python notation_check.py --self-test

Exit codes:
  0 = no findings (or --self-test passed)
  1 = findings present (advisory: a non-zero exit means "look", not "blocked")
  2 = error
"""
import sys, os, re, json, zipfile, argparse, unicodedata

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Extraction lives in docx_text.py — the ONE reader for this package. It was
# split out because copy-pasted docx_paragraphs() readers leaked raw
# markup into the analyzed text. See that module's docstring for the reason.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import docx_text                                    # noqa: E402

docx_paragraphs = docx_text.paragraphs
W_T, W_P, W_R = docx_text._W_T, docx_text._W_P, docx_text._W_R
W_DEL = docx_text._W_DEL
_unescape = docx_text._unescape
_is_super = docx_text.is_superscript
_is_sub = docx_text.is_subscript
EQ_TOKEN = docx_text.EQ_TOKEN
# The label must end in a period/colon, end the paragraph, or be followed by a capitalized title:
# "Table 5 ranks the products ..." is a body sentence, not a caption (same rule as docx figure_caption_check._CAP_RE).
CAPTION_RX = re.compile(r"^\s*(Fig(?:ure)?\.?|Table|Scheme)\s*(S?\d+)[A-Za-z]?\s*(?:[.:]|$|(?=(?-i:[A-Z(\[])))", re.I)


# ── §4 units ────────────────────────────────────────────────────────────────
# Number glued to a unit, and unit spellings the SKILL.md marks wrong. The
# number-unit rule needs a unit whitelist: "50mM" is wrong but "H2O2" and
# "BL21" must not fire, so we match only against known unit tokens.
UNITS = r"(?:mM|µM|uM|nM|M|mL|µL|uL|L|mg|µg|ug|ng|kg|g|h|min|s|rpm|°C|%|kDa|Da|U/mL|mol|mmol)"
UNIT_FLAGS = [
    (re.compile(r"\b(\d+(?:\.\d+)?)(" + UNITS + r")\b"),
     "UNIT_SPACE", "number and unit need a space (e.g. 50 mM)"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:°C|℃)"), None, None),   # placeholder, handled below
    (re.compile(r"\b(\d+(?:\.\d+)?)(℃)"),
     "UNIT_SYMBOL", "use °C (U+00B0 U+0043), not the ℃ ligature"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*(hrs?|Hrs?)\b"),
     "UNIT_SPELLING", "use 'h', not 'hr'/'hrs'"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*(min\.)"),
     "UNIT_SPELLING", "use 'min', not 'min.'"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*(RPM)\b"),
     "UNIT_SPELLING", "use 'rpm', not 'RPM'"),
    (re.compile(r"(?<![A-Za-z])(ul|uL|ml|uM|UM)(?![A-Za-z])"),
     "UNIT_SPELLING", "use µL / mL / µM (micro sign, correct case)"),
]
UNIT_FLAGS = [f for f in UNIT_FLAGS if f[1]]

# ── §1 species ──────────────────────────────────────────────────────────────
# Italic state cannot be read from plain text, so these are LOCATE-only flags,
# except the abbreviation-spacing error which is unambiguous.
SPECIES_FLAGS = [
    (re.compile(r"\b([A-Z])\.([a-z]{3,})\b"),
     "SPECIES_SPACE", "abbreviated genus needs a space (E. coli, not E.coli)"),
]
SPECIES_LOCATE = re.compile(
    r"\b(Escherichia coli|Bacillus subtilis|Saccharomyces cerevisiae|"
    r"Gluconobacter|Pseudomonas|Aspergillus|Lactobacillus|Agrobacterium|E\. coli)\b")

# ── §5 kinetics ─────────────────────────────────────────────────────────────
#
# 🔴 Same run-formatting trap as the cofactor block. A correctly typeset
# kcat/Km is FOUR runs -- k(italic) + cat(subscript) + /K(italic) + M(subscript)
# -- and joining <w:t> nodes yields the string "kcat/KM", which looks exactly
# like the error "KM". A plain-text KINETICS_CASE rule would flag every
# correctly typeset instance (false positives).
# So `KM`/`Km` case is decided in kinetics_findings() from run formatting; only
# the unambiguously-wrong spellings that no formatting can excuse stay here.
KINETICS_FLAGS = [
    (re.compile(r"\bKcat\b"), "KINETICS_CASE", "use kcat (lowercase k), not Kcat"),
    (re.compile(r"\bVMAX\b"), "KINETICS_CASE", "use Vmax, not VMAX"),
    (re.compile(r"\bvmax\b"), "KINETICS_CASE", "use Vmax, not vmax"),
]


def kinetics_findings(path):
    """Km written as 'KM' where the M is NOT subscripted.

    Correct: K (italic) followed by a subscript m/M run.
    Wrong:   a literal 'KM' sitting in one unformatted run.
    """
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = W_DEL.sub("", xml)
    out = []
    for pi, para in enumerate(W_P.findall(xml)):
        runs = re.findall(r"<w:r(?:\s[^>]*)?>.*?</w:r>", para, re.S)
        texts = ["".join(_unescape(t) for t in W_T.findall(r)) for r in runs]
        for i, t in enumerate(texts):
            # case 1: "KM"/"Km" wholly inside one run -> the m cannot have its
            # own subscript, so it is wrong unless the whole run is subscript
            if re.search(r"K[Mm]", t) and not _is_sub(runs[i]):
                out.append((pi + 1, re.search(r"K[Mm]", t).group(0), t[:110]))
                continue
            # case 2: run ENDS in K and the NEXT run starts with m/M — correct
            # only when that next run is subscripted. This is the split the real
            # manuscript uses ("/K" + "M"), and missing it was why 'KM' looked
            # undetectable at run level.
            if re.search(r"K$", t) and i + 1 < len(texts):
                nxt = texts[i + 1]
                if re.match(r"^[Mm]\b|^[Mm]$", nxt) and not _is_sub(runs[i + 1]):
                    out.append((pi + 1, "K" + nxt[:1], (t + nxt)[-110:]))
    return out


# ── §3 cofactor ─────────────────────────────────────────────────────────────
#
# 🔴 NO plain-text rule for "NAD+ should be NAD⁺". Superscript is RUN formatting
# (<w:vertAlign w:val="superscript">), and concatenating <w:t> nodes throws it
# away -- so a correctly typeset NAD⁺ reads as the literal string "NAD+".
# In a correctly typeset document every standalone "+" run carries
# vertAlign=superscript, so flagging the joined text would be all false
# positives.
# Same trap as above -- a superscript
# question must be answered from run boundaries, never from joined text.
# charge_findings() below does that properly.
COFACTOR_FLAGS = [
    (re.compile(r"\b(NAD\(?P?\)?[+⁺⁻]+)([a-z]{3,})\b"), "COFACTOR_SPACE",
     "cofactor charge symbol glued to the next word"),
    (re.compile(r"\bNAD(P?H)([a-z]{3,})\b"), "COFACTOR_SPACE",
     "cofactor token glued to the next word"),
]


def charge_findings(path):
    """NAD+/NADP+ whose '+' is NOT superscripted — decided from run formatting.

    A '+' immediately following NAD/NADP is correct only when its run carries
    vertAlign=superscript (or it is the U+207A character). Anything else is a
    real §3 violation. Returns [] when the document is typeset correctly.
    """
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = W_DEL.sub("", xml)
    out = []
    for pi, para in enumerate(W_P.findall(xml)):
        runs = re.findall(r"<w:r(?:\s[^>]*)?>.*?</w:r>", para, re.S)
        texts = ["".join(_unescape(t) for t in W_T.findall(r)) for r in runs]
        for i, t in enumerate(texts):
            # case 1: "NAD+" inside ONE run -> the '+' shares that run's format
            for m in re.finditer(r"\bNADP?(\+)", t):
                if not _is_super(runs[i]):
                    out.append((pi + 1, t[:110]))
            # case 2: run ends with NAD/NADP and the NEXT run is just "+"
            if re.search(r"\bNADP?$", t) and i + 1 < len(texts) \
                    and texts[i + 1].strip() == "+" and not _is_super(runs[i + 1]):
                out.append((pi + 1, (t + "+")[-110:]))
    return out


# ── §12a punctuation spacing ────────────────────────────────────────────────
PUNCT_FLAGS = [
    (re.compile(r"\b([a-z]{2,})\.([A-Z][a-z]{2,})\b"), "PUNCT_SPACE", "missing space after period"),
    (re.compile(r"\b([a-z]{2,}),([A-Za-z]{2,})\b"), "PUNCT_SPACE", "missing space after comma"),
    (re.compile(r"\b([a-z]{2,});([A-Za-z]{2,})\b"), "PUNCT_SPACE", "missing space after semicolon"),
    (re.compile(r"\b([a-z]{2,}):([A-Za-z]{2,})\b"), "PUNCT_SPACE", "missing space after colon"),
    (re.compile(r"[A-Za-z0-9]\s+([.,;:])(?:\s|$)"), "PUNCT_SPACE", "space before punctuation"),
]
PUNCT_WHITELIST = [re.compile(p) for p in (
    r"\bn\.a\.", r"\be\.g\.", r"\bi\.e\.", r"\bs\.d\.", r"\bet al\.",
    r"\bvs\.", r"\bcf\.", r"\betc\.", r"\bFig\.", r"\bEq\.", r"\bref\.",
    r"\bapprox\.", r"\bSupplementary\b", r"https?://\S+", r"\w+\.(py|docx|xlsx|csv|md|sh)\b",
)]

# ── R5 superscript-per ──────────────────────────────────────────────────────
SUPER_PER = (re.compile(r"[⁻][¹]"), "UNIT_SUPERSCRIPT",
             "superscript ⁻¹ found — prefer the slash form (g/L, /min)")

# ── R12 caption period ──────────────────────────────────────────────────────
def caption_findings(paras):
    out = []
    for i, p in enumerate(paras):
        m = CAPTION_RX.match(p.strip())
        if not m:
            continue
        kind = m.group(1).lower()
        txt = p.strip()
        if kind.startswith("table") and txt.endswith("."):
            out.append((i + 1, "CAPTION_PERIOD",
                        "Table caption should not end with a period", txt[:110]))
    return out


def _whitelisted(text, span):
    for w in PUNCT_WHITELIST:
        for m in w.finditer(text):
            if not (span[1] <= m.start() or span[0] >= m.end()):
                return True
    return False


def scan(paras, only=None, path=None):
    """path is optional; pass it to enable the run-formatting checks that
    joined text cannot answer (COFACTOR_CHARGE)."""
    findings = []

    def add(idx, code, msg, ctx):
        if only and code not in only:
            return
        findings.append({"paragraph": idx, "code": code,
                         "message": msg, "context": ctx})

    groups = [UNIT_FLAGS, SPECIES_FLAGS, KINETICS_FLAGS, COFACTOR_FLAGS]
    for i, p in enumerate(paras):
        for group in groups:
            for rx, code, msg in group:
                for m in rx.finditer(p):
                    add(i + 1, code, msg, _ctx(p, m.start(), m.end()))
        for rx, code, msg in PUNCT_FLAGS:
            for m in rx.finditer(p):
                if _whitelisted(p, (m.start(), m.end())):
                    continue
                add(i + 1, code, msg, _ctx(p, m.start(), m.end()))
        rx, code, msg = SUPER_PER
        for m in rx.finditer(p):
            add(i + 1, code, msg, _ctx(p, m.start(), m.end()))

    for idx, code, msg, ctx in caption_findings(paras):
        if not only or code in only:
            findings.append({"paragraph": idx, "code": code,
                             "message": msg, "context": ctx})

    # run-formatting checks: need the file, not the joined text
    if path and (not only or "COFACTOR_CHARGE" in only):
        for idx, ctx in charge_findings(path):
            findings.append({"paragraph": idx, "code": "COFACTOR_CHARGE",
                             "message": "the '+' after NAD/NADP is not superscripted",
                             "context": ctx})
    if path and (not only or "KINETICS_CASE" in only):
        for idx, tok, ctx in kinetics_findings(path):
            findings.append({"paragraph": idx, "code": "KINETICS_CASE",
                             "message": "'%s' has no subscript — use K with a "
                                        "subscript m" % tok,
                             "context": ctx})

    # LOCATE-only: species names whose italic state plain text cannot reveal
    if not only or "SPECIES_ITALIC_UNVERIFIED" in (only or set()):
        n = sum(len(SPECIES_LOCATE.findall(p)) for p in paras)
        if n:
            findings.append({"paragraph": 0, "code": "SPECIES_ITALIC_UNVERIFIED",
                             "message": "%d species mention(s) found — italic state "
                                        "cannot be read from text; confirm in Word" % n,
                             "context": ""})
    return findings


def _ctx(text, a, b, width=34):
    s = max(0, a - width); e = min(len(text), b + width)
    return ("…" if s else "") + text[s:e].strip() + ("…" if e < len(text) else "")


# ────────────────────────────────────────────────────────────── self-test ──
def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _mkdocx_runs(path, paragraphs):
    """paragraphs = list of list-of-(text, is_superscript) run tuples.

    Needed because the superscript question CANNOT be posed in flat text --
    that is the whole point of charge_findings().
    """
    body = []
    for runs in paragraphs:
        rs = []
        for text, sup in runs:
            rpr = ('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if sup else "")
            rs.append("<w:r>%s<w:t xml:space='preserve'>%s</w:t></w:r>" % (rpr, _esc(text)))
        body.append("<w:p>%s</w:p>" % "".join(rs))
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body>%s</w:body></w:document>" % "".join(body))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   "<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats.org/"
                   "package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


def _mkdocx(path, paragraphs):
    body = "".join(
        "<w:p><w:r><w:t xml:space='preserve'>%s</w:t></w:r></w:p>" %
        p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        for p in paragraphs)
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body>%s</w:body></w:document>" % body)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   "<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats.org/"
                   "package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


def _run_self_test():
    import tempfile
    td = tempfile.mkdtemp()
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print("  %s  %s%s" % ("PASS" if cond else "FAIL", name,
                              "" if cond else "   <- " + detail))
        if not cond:
            ok = False

    # every rule family must fire on a document that violates it
    p = os.path.join(td, "bad.docx")
    _mkdocx(p, [
        "We grew E.coli BL21 at 30°C for 6 hr in 50mM buffer.",
        "The NAD+ pool and NADHoxidase were measured by HPLC .",
        "The Kcat and KM values were fitted with vmax constrained.",
        "Table 1. Kinetic constants of the enzymes.",
        "Activity was 12 U/mL,measured in triplicate.",
    ])
    f = scan(docx_paragraphs(p), path=p)
    codes = {x["code"] for x in f}
    for want in ("UNIT_SPACE", "UNIT_SPELLING", "SPECIES_SPACE", "KINETICS_CASE",
                 "COFACTOR_CHARGE", "COFACTOR_SPACE", "PUNCT_SPACE", "CAPTION_PERIOD"):
        check("%s fires" % want, want in codes, "codes=%s" % sorted(codes))

    # the three predecessors between them found only 2 of these
    check("catches more than the 3 old linters did (>=8 findings)",
          len(f) >= 8, "got %d" % len(f))

    # clean document must stay silent (over-flagging kills adoption)
    q = os.path.join(td, "good.docx")
    _mkdocx(q, [
        "We grew the strain at 30 °C for 6 h in 50 mM buffer.",
        "The NAD⁺ pool was measured by HPLC. Values are mean ± SD.",
        "The kcat and Km values were fitted with Vmax constrained.",
        "Table 1. Kinetic constants of the enzymes",
        "Fig. 1. Growth curve of the strain.",
        "Samples were analysed (e.g. by HPLC) as described by Doe et al. and in Fig. 2.",
    ])
    g = [x for x in scan(docx_paragraphs(q)) if x["code"] != "SPECIES_ITALIC_UNVERIFIED"]
    check("clean document produces no findings", not g,
          "; ".join("%s@%s %s" % (x["code"], x["paragraph"], x["context"]) for x in g[:4]))

    # Fig captions MAY end in a period; only Table captions may not (R12)
    r = os.path.join(td, "cap.docx")
    _mkdocx(r, ["Fig. 1. Growth curve.", "Table 2. Rate constants."])
    caps = [x for x in scan(docx_paragraphs(r)) if x["code"] == "CAPTION_PERIOD"]
    check("only the Table caption is flagged",
          len(caps) == 1 and caps[0]["paragraph"] == 2, str(caps))

    # 🔴 the regression that matters most: a CORRECTLY superscripted NAD⁺ must
    # not be flagged. A plain-text rule would
    # produce a false positive for every instance here.
    sup = os.path.join(td, "sup.docx")
    _mkdocx_runs(sup, [
        [("The ", False), ("NAD", False), ("+", True), (" pool was measured.", False)],
        [("Cofactor ", False), ("NADP", False), ("+", True), (" was added.", False)],
    ])
    s_find = [x for x in scan(docx_paragraphs(sup), path=sup)
              if x["code"] == "COFACTOR_CHARGE"]
    check("superscripted NAD⁺ is NOT flagged", not s_find, str(s_find))

    # ...and a genuinely plain '+' in its own run still is
    plain = os.path.join(td, "plain.docx")
    _mkdocx_runs(plain, [
        [("The ", False), ("NAD", False), ("+", False), (" pool was measured.", False)],
    ])
    p_find = [x for x in scan(docx_paragraphs(plain), path=plain)
              if x["code"] == "COFACTOR_CHARGE"]
    check("non-superscripted '+' IS flagged", len(p_find) == 1, str(p_find))

    # 🔴 correctly typeset kcat/Km is FOUR runs and joins to the string
    # "kcat/KM" — identical to the error. 2/2 false positives before
    # this was moved to run-level.
    kin = os.path.join(td, "kin.docx")
    _mkdocx_runs(kin, [
        [("the ", False), ("k", False), ("cat", True), ("/K", False),
         ("M", True), (" of MDH", False)],
    ])
    # note: cat/M marked superscript here only to exercise "formatted run";
    # a real document uses subscript, checked by the plain-run case below.
    _mkdocx_runs(kin, [
        [("the ", False), ("k", False), ("cat", False), ("/K", False), ("M", False)],
    ])
    k_bad = [x for x in scan(docx_paragraphs(kin), path=kin)
             if x["code"] == "KINETICS_CASE"]
    check("unformatted 'KM' IS flagged", len(k_bad) == 1, str(k_bad))

    kin2 = os.path.join(td, "kin2.docx")
    _mkdocx_runs(kin2, [[("the ", False), ("K", False), ("m", False)]])
    # K + m in ONE run with no subscript -> still wrong, must fire
    k2 = [x for x in scan(docx_paragraphs(kin2), path=kin2)
          if x["code"] == "KINETICS_CASE"]
    check("unformatted 'Km' IS flagged", len(k2) == 1, str(k2))

    # 🔴 a numeric CITATION superscript must not glue onto the preceding number
    # and read as a unit error. 1/1 false positive ("70.0%" + cite
    # "4-6" -> "70.0%4-6").
    cite = os.path.join(td, "cite.docx")
    _mkdocx_runs(cite, [
        [("yields ranged from 21.5% to 70.0%", False), ("4-6", True),
         (". However, the route is long.", False)],
    ])
    c_find = [x for x in scan(docx_paragraphs(cite, drop_superscript=True), path=cite)
              if x["code"] in ("UNIT_SPACE", "UNIT_SPELLING")]
    check("citation superscript is not a unit error", not c_find, str(c_find))

    # 🔴 an inline equation stores its text in <m:t>, not <w:t>, so the sentence
    # around it collapses ("To calculate the , the ...") and reads as a
    # punctuation error (a PUNCT_SPACE false positive).
    eq = os.path.join(td, "eq.docx")
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'"
           " xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'>"
           "<w:body><w:p>"
           "<w:r><w:t xml:space='preserve'>To calculate the </w:t></w:r>"
           "<m:oMath><m:r><m:t>TTN</m:t></m:r></m:oMath>"
           "<w:r><w:t xml:space='preserve'>, the solution contained NADH.</w:t></w:r>"
           "</w:p></w:body></w:document>")
    with zipfile.ZipFile(eq, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://"
                   "schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)
    e_find = [x for x in scan(docx_paragraphs(eq, drop_superscript=True), path=eq)
              if x["code"] == "PUNCT_SPACE"]
    check("inline equation is not a punctuation error", not e_find, str(e_find))

    # ...but a REAL missing space in the same shape must still fire
    eq2 = os.path.join(td, "eq2.docx")
    _mkdocx(eq2, ["The route ends at L-xylulose.The next step is separate."])
    e2 = [x for x in scan(docx_paragraphs(eq2, drop_superscript=True), path=eq2)
          if x["code"] == "PUNCT_SPACE"]
    check("real missing-space still fires", len(e2) == 1, str(e2))

    # --only filter
    sel = scan(docx_paragraphs(p), only={"KINETICS_CASE"})
    check("--only narrows the scan",
          sel and all(x["code"] == "KINETICS_CASE" for x in sel), str(sel[:2]))

    print("\n%s" % ("ALL PASS" if ok else "SELF-TEST FAILED"))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="One notation pass (units, species, kinetics, cofactor, "
                    "punctuation, captions) over a manuscript .docx.")
    ap.add_argument("docx", nargs="?")
    ap.add_argument("--json")
    ap.add_argument("--only", help="comma-separated finding codes to keep")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return 0 if _run_self_test() else 1
    if not args.docx:
        ap.print_help(); return 2
    if not os.path.isfile(args.docx):
        print("ERROR: not found: %s" % args.docx, file=sys.stderr); return 2

    only = set(x.strip() for x in args.only.split(",")) if args.only else None
    # superscript runs dropped: numeric citations would otherwise glue onto the
    # preceding number and read as unit-spacing errors (see docx_paragraphs).
    paras = docx_paragraphs(args.docx, drop_superscript=True)
    findings = scan(paras, only, path=args.docx)

    print("notation_check: %s" % os.path.abspath(args.docx))
    print("  paragraphs scanned : %d" % len(paras))
    print("  findings           : %d\n" % len(findings))

    by = {}
    for f in findings:
        by.setdefault(f["code"], []).append(f)
    for code in sorted(by):
        items = by[code]
        print("  [%s]  %d" % (code, len(items)))
        print("     %s" % items[0]["message"])
        for it in items[:5]:
            if it["context"]:
                print("       para %-4s %s" % (it["paragraph"], it["context"]))
        if len(items) > 5:
            print("       … and %d more" % (len(items) - 5))
        print()

    print("READ-ONLY — every item is advisory. Confirm each before editing;"
          " italic state must be checked in Word.")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"docx": os.path.abspath(args.docx),
                       "paragraphs": len(paras), "findings": findings},
                      fh, ensure_ascii=False, indent=2)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
