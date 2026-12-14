"""nomenclature_lint.py — read-only nomenclature/style linter for manuscript DOCX.

Mechanically detects a SAFE SUBSET of the academic_qc_rules.md R1~R15 rules and
reports them with location (paragraph index + leading context). This tool NEVER
modifies the document — every finding is a recommendation/flag only.

What it checks (and the source rule):
  R2  (abbrev)   : full-name term that has a standard abbreviation in
                   domain_abbrev_registry.md is used in body text
                   (e.g. "ADP-glucose" -> recommend "ADP-Glc").
  R5  (units)    : superscript minus-one notation (e.g. "g L⁻¹", "min⁻¹").
                   Recommend slash form. Only the ⁻¹ superscript is flagged
                   (spacing checks are intentionally omitted — too many FPs).
  DASH (R-range) : numeric range using ASCII hyphen ("10-14", "20-50°C") that
                   should be an en-dash (–). Heuristics exclude citation/DOI/
                   negative-number/date-like patterns.
  STAB (weak)    : "thermal stability" appearing near an activity-loss percentage
                   in the same paragraph -> stability vs instability sanity flag
                   (WARN, low-confidence signal).
  R6  (species)  : common binomial species names located in the text. italic
                   detection at run level is NOT performed here; locations are
                   reported for MANUAL italic confirmation (see risk_notes).

Usage:
    python nomenclature_lint.py <document.docx>
    python nomenclature_lint.py <document.docx> --json

Standard library + defusedxml only (matches repo deps). word/document.xml is read
directly out of the OOXML zip, so this lint has no dependency on the docx skill,
which is not shipped with this package.
"""

# Windows' default console is cp949, which dies on Korean/symbol output. Force UTF-8.
# Use reconfigure(): wrapping in a TextIOWrapper would take ownership of the
# underlying stream, so once the wrapper is GC'd after this module is imported,
# it closes the caller's stdout too .
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

import argparse
import json
import os
import re
import zipfile
import sys
import tempfile
from pathlib import Path

import defusedxml.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# --------------------------------------------------------------------------- #
# OMML (<m:oMath>) equation reader, embedded so this lint needs no sibling module.
# Namespace-agnostic regex over the raw XML string, depth-aware for nested tags.
# --------------------------------------------------------------------------- #
import html
# --------------------------------------------------------------------------- #
# Namespace-agnostic tag helpers
# --------------------------------------------------------------------------- #
# Every OMML/WML tag we care about, matched regardless of namespace prefix
# (m:oMath / oMath, m:t / w:t, etc). `(?:\w+:)?` optionally consumes a prefix.
_NS = r"(?:\w+:)?"


def _tag_pat(local: str) -> str:
    """Regex fragment matching a namespace-agnostic local tag name, anchored
    with \\b so "t" cannot match as a PREFIX of "tbl"/"tc"/"tab"/"type" etc.

    Without a boundary, `_tag_pat("t")` would match `<w:t>` AND `<w:tbl>`, `<w:tc>`, `<w:tab/>`,
    `<m:type ...>` (all start with "t"), and the text-hunting regexes built from this pattern
    would capture whole tables as one huge "text" run.
    """
    return _NS + re.escape(local) + r"\b"


# DEPTH-AWARE MATCHING: OMML structural tags routinely nest INSIDE another element of the
# SAME tag name (a subscript that is itself another <m:sSub> containing its own <m:sub>).
# A naive non-greedy regex `<tag>...</tag>` stops at the FIRST closing tag, which for
# self-nesting content is the INNER element's close, so the captured text is truncated and a
# stray '<' leaks into the flattened output. Every tag this module renders can appear at
# arbitrary nesting depth, so matching must track open/close depth rather than stop at the first same-named close tag.
_OPEN_TAG_RE_CACHE: dict[str, re.Pattern] = {}
_CLOSE_TAG_RE_CACHE: dict[str, re.Pattern] = {}


def _open_close_res(local: str):
    if local not in _OPEN_TAG_RE_CACHE:
        tag = _tag_pat(local)
        # \b after the local tag name is essential: without it "<m:f>" would
        # also match as a prefix of "<m:fPr>", and "<m:sub>" as a prefix of
        # "<m:sSubSup>" is NOT a risk (different starting letter) but "<m:e>"
        # as a prefix of "<m:eqArr>"/"<m:endChr>" IS — so every tag boundary
        # here must be anchored on a non-identifier character, not just '>'.
        # Open: <tag ...> or <tag .../> (self-closing handled separately by caller).
        _OPEN_TAG_RE_CACHE[local] = re.compile(r"<" + tag + r"\b(?P<attrs>[^>]*?)(?P<selfclose>/)?>")
        _CLOSE_TAG_RE_CACHE[local] = re.compile(r"</" + tag + r"\s*>")
    return _OPEN_TAG_RE_CACHE[local], _CLOSE_TAG_RE_CACHE[local]


def _match_block_at(xml: str, local: str, start: int):
    """Given `start` pointing at the '<' of an opening <local> tag, find its
    balanced closing tag by depth-tracking (handles the tag nesting inside
    itself). Returns (end, attrs, inner) or None if the tag isn't well-formed
    at this position. `end` is the index just past the closing tag (or past
    the self-closing '/>').
    """
    open_re, close_re = _open_close_res(local)
    m = open_re.match(xml, start)
    if not m:
        return None
    attrs = m.group("attrs") or ""
    if m.group("selfclose"):
        return m.end(), attrs, ""

    depth = 1
    pos = m.end()
    inner_start = pos
    tag = _tag_pat(local)
    any_tag_re = re.compile(r"<" + tag + r"\b(?:[^>]*?)(/)?>|</" + tag + r"\s*>")
    for tm in any_tag_re.finditer(xml, pos):
        text = tm.group(0)
        if text.startswith("</"):
            depth -= 1
            if depth == 0:
                return tm.end(), attrs, xml[inner_start:tm.start()]
        elif tm.group(1):  # self-closing nested occurrence — depth unchanged
            continue
        else:
            depth += 1
    return None  # unbalanced / malformed — caller falls back gracefully


def _find_all_top_level(xml: str, local: str):
    """Yield (start, end, attrs, inner) for every TOP-LEVEL (non-nested-inside-
    another-occurrence-of-the-same-tag) occurrence of a tag, depth-aware so a
    tag that nests inside itself (sub/sup/e/sSub/... — see module note above)
    is matched to its OWN correct closing tag rather than the first same-named
    close reached anywhere inside it.
    """
    open_re, _ = _open_close_res(local)
    pos = 0
    n = len(xml)
    while pos < n:
        m = open_re.search(xml, pos)
        if not m:
            return
        block = _match_block_at(xml, local, m.start())
        if block is None:
            # Malformed at this position — advance past this open tag and keep
            # scanning rather than looping forever or dropping the rest of xml.
            pos = m.end()
            continue
        end, attrs, inner = block
        yield m.start(), end, attrs, inner
        pos = end


def _first_child(xml: str, local: str):
    """Return (attrs, inner) of the FIRST TOP-LEVEL occurrence of <local> in
    xml, or None. Depth-aware (see _find_all_top_level)."""
    for start, end, attrs, inner in _find_all_top_level(xml, local):
        return attrs, inner
    return None


def _val_attr(attrs: str) -> str | None:
    """Extract m:val="..." / val="..." from an attribute string."""
    m = re.search(r'(?:\w+:)?val="([^"]*)"', attrs)
    return m.group(1) if m else None


def _unescape(s: str) -> str:
    """Unescape XML entities. html.unescape handles the named + numeric entities;
    Word only ever emits the 5 predefined XML entities here, but html.unescape is a
    strict superset so it's safe to use uniformly.
    """
    return html.unescape(s)


# --------------------------------------------------------------------------- #
# m:t (plain math text run) extraction — used both standalone and as fallback
# --------------------------------------------------------------------------- #
_MT_RE = re.compile(r"<" + _tag_pat("t") + r"(?:[^>]*)>(.*?)</" + _tag_pat("t") + r">", re.DOTALL)


def _raw_mt_list(xml: str) -> list[str]:
    """All <m:t>...</m:t> text pieces in xml, in document order, unescaped."""
    return [_unescape(m.group(1)) for m in _MT_RE.finditer(xml)]


def _plain_concat(xml: str) -> str:
    """Fallback: concatenate every <m:t> found anywhere inside xml (used when we
    recurse into a structural element whose shape we don't specifically model —
    this guarantees we NEVER silently drop text, even for elements we don't
    special-case, e.g. m:limLow, m:limUpp, m:acc, m:bar, m:groupChr, m:eqArr, m:m).
    """
    return "".join(_raw_mt_list(xml))


# --------------------------------------------------------------------------- #
# Structural element renderers
# --------------------------------------------------------------------------- #
# Order matters: we scan for the FIRST recognizable structural child (sSubSup,
# sSub, sSup, f, d, rad, nary) at the top of a math run; anything else (bare
# m:r runs containing m:t, or unrecognized wrappers) falls through to a
# recursive "flatten everything textual, in order" pass so nothing is dropped.

# A "run" in OMML is <m:r>...<m:t>...</m:t>...</m:r>; base/sub/sup/num/den/e all
# contain zero or more <m:r> (or nested structural elements). We flatten a
# base/argument sub-tree by recursively calling _flatten on its inner XML.


def _flatten(xml: str) -> str:
    """Recursively flatten an OMML fragment (the inner content of some element,
    e.g. the base of an sSub, or the whole body of an oMath) into readable text,
    honoring structural elements (sSub/sSup/sSubSup/f/d/rad/nary) wherever they
    occur, and walking segments of plain <m:t> runs in between.

    This walks `xml` left-to-right, at each position trying to match one of the
    known structural tags; if none matches at the current text segment, it
    collects <m:t> runs up to the next structural tag start (or end of string).
    """
    out_parts: list[str] = []
    pos = 0
    n = len(xml)

    # Precompute start regex for each structural tag we specially handle.
    struct_tags = ("sSubSup", "sSub", "sSup", "f", "d", "rad", "nary")
    start_re = re.compile(
        r"<(?:" + "|".join(_tag_pat(t) for t in struct_tags) + r")\b"
    )

    while pos < n:
        m = start_re.search(xml, pos)
        if not m:
            # No more structural elements ahead — flatten the remainder as plain m:t.
            out_parts.append(_plain_concat(xml[pos:]))
            break

        # Plain text before this structural element.
        if m.start() > pos:
            out_parts.append(_plain_concat(xml[pos:m.start()]))

        # Identify which structural tag matched and dispatch, then advance pos
        # past its full block. Depth-aware matching (_match_block_at) is
        # required here: e.g. an <m:sSub> can itself sit inside the <m:sub>
        # of an outer <m:sSub> — a non-greedy single-tag regex would close on
        # the INNER </m:sub> and truncate the outer one.
        handled = False
        for tag, fn in (
            ("sSubSup", _render_sSubSup),
            ("sSub", _render_sSub),
            ("sSup", _render_sSup),
            ("f", _render_f),
            ("d", _render_d),
            ("rad", _render_rad),
            ("nary", _render_nary),
        ):
            block = _match_block_at(xml, tag, m.start())
            if block:
                end, _attrs, inner = block
                out_parts.append(fn(inner))
                pos = end
                handled = True
                break
        if not handled:
            # Regex tag detection found a "<sSub"-like start but
            # _match_block_at() failed to find a balanced close at this exact
            # position (e.g. malformed/unbalanced edge case) — advance one
            # char to avoid an infinite loop, content still captured by the
            # plain-text fallback on the next iteration since nothing was
            # consumed here.
            out_parts.append(xml[m.start():m.start() + 1])
            pos = m.start() + 1

    return "".join(out_parts)


def _render_sSub(inner: str) -> str:
    """m:sSub: base (<m:e>) + subscript (<m:sub>) -> base + '_' + sub."""
    e = _first_child(inner, "e")
    sub = _first_child(inner, "sub")
    base = _flatten(e[1]) if e else ""
    sub_txt = _flatten(sub[1]) if sub else ""
    return f"{base}_{sub_txt}"


def _render_sSup(inner: str) -> str:
    """m:sSup: base (<m:e>) + superscript (<m:sup>) -> base + '^' + sup."""
    e = _first_child(inner, "e")
    sup = _first_child(inner, "sup")
    base = _flatten(e[1]) if e else ""
    sup_txt = _flatten(sup[1]) if sup else ""
    return f"{base}^{sup_txt}"


def _render_sSubSup(inner: str) -> str:
    """m:sSubSup: base + sub + sup -> base + '_' + sub + '^' + sup."""
    e = _first_child(inner, "e")
    sub = _first_child(inner, "sub")
    sup = _first_child(inner, "sup")
    base = _flatten(e[1]) if e else ""
    sub_txt = _flatten(sub[1]) if sub else ""
    sup_txt = _flatten(sup[1]) if sup else ""
    return f"{base}_{sub_txt}^{sup_txt}"


def _render_f(inner: str) -> str:
    """m:f (fraction): num/den -> '(' + num + ')/(' + den + ')'."""
    num = _first_child(inner, "num")
    den = _first_child(inner, "den")
    num_txt = _flatten(num[1]) if num else ""
    den_txt = _flatten(den[1]) if den else ""
    return f"({num_txt})/({den_txt})"


def _render_d(inner: str) -> str:
    """m:d (delimiter run): wrap the inner <m:e> content(s) in begChr/endChr from
    m:dPr/m:begChr / m:dPr/m:endChr (each an m:val="..." char); default to
    parentheses if absent. A m:d can contain multiple <m:e> (e.g. for a list
    separated by commas) — join them with ', ' inside the single delimiter pair,
    matching how Word visually renders a multi-e delimiter run.
    """
    dpr = _first_child(inner, "dPr")
    beg_chr = "("
    end_chr = ")"
    if dpr:
        dpr_inner = dpr[1]
        beg = _first_child(dpr_inner, "begChr")
        end = _first_child(dpr_inner, "endChr")
        if beg is not None:
            v = _val_attr(beg[0])
            # An explicit empty val (val="") means "no delimiter" in OMML.
            beg_chr = v if v is not None else beg_chr
        if end is not None:
            v = _val_attr(end[0])
            end_chr = v if v is not None else end_chr

    # Remove the dPr block before scanning for <m:e> children so its own
    # (irrelevant) content never leaks into the rendered inner text.
    body = inner
    if dpr:
        open_re, _ = _open_close_res("dPr")
        dpr_m = open_re.search(inner)
        if dpr_m:
            dpr_block = _match_block_at(inner, "dPr", dpr_m.start())
            if dpr_block:
                dpr_end, _a, _i = dpr_block
                body = inner[: dpr_m.start()] + inner[dpr_end:]

    e_texts = [_flatten(e_inner) for _, _, _, e_inner in _find_all_top_level(body, "e")]
    if not e_texts:
        # No <m:e> children found (unexpected shape) — fall back to flattening
        # everything so content is never silently dropped.
        e_texts = [_flatten(body)]
    return f"{beg_chr}{', '.join(e_texts)}{end_chr}"


def _render_rad(inner: str) -> str:
    """m:rad (radical): sqrt(...) by default; root_<deg>(...) if <m:deg> is
    present and not the "hidden degree" default (m:radPr/m:degHide val=1 means
    the degree box exists in XML but is visually hidden -> plain sqrt).
    """
    deg = _first_child(inner, "deg")
    e = _first_child(inner, "e")
    e_txt = _flatten(e[1]) if e else ""

    deg_hidden = False
    radpr = _first_child(inner, "radPr")
    if radpr:
        deghide = _first_child(radpr[1], "degHide")
        if deghide is not None:
            v = _val_attr(deghide[0])
            deg_hidden = v in (None, "1", "true", "on")

    deg_txt = _flatten(deg[1]).strip() if deg else ""
    if deg is not None and deg_txt and not deg_hidden:
        return f"root_{deg_txt}({e_txt})"
    return f"sqrt({e_txt})"


# Common OMML n-ary glyphs -> readable name. Unmapped glyphs fall back to the
# raw character itself (never dropped).
_NARY_GLYPH_NAMES = {
    "∑": "sum",       # ∑
    "∏": "prod",      # ∏
    "∫": "int",       # ∫
    "∬": "iint",      # ∬
    "∭": "iiint",     # ∭
    "∮": "oint",      # ∮
    "⋃": "union",     # ⋃
    "⋂": "intersect", # ⋂
}


def _render_nary(inner: str) -> str:
    """m:nary (n-ary operator: sum/integral/product/...): read the operator
    glyph from m:naryPr/m:chr val, render '<name>_{sub}^{sup}(<inner-e>)'.
    Falls back to the raw glyph char if unmapped — content is never dropped.
    """
    glyph = None
    narypr = _first_child(inner, "naryPr")
    if narypr:
        chr_el = _first_child(narypr[1], "chr")
        if chr_el is not None:
            glyph = _val_attr(chr_el[0])
    name = _NARY_GLYPH_NAMES.get(glyph, glyph) if glyph else "nary"

    sub = _first_child(inner, "sub")
    sup = _first_child(inner, "sup")
    e = _first_child(inner, "e")
    sub_txt = _flatten(sub[1]) if sub else ""
    sup_txt = _flatten(sup[1]) if sup else ""
    e_txt = _flatten(e[1]) if e else ""
    return f"{name}_{{{sub_txt}}}^{{{sup_txt}}}({e_txt})"


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def omml_text(block_xml: str) -> str:
    """Flatten ONE <m:oMath>...</m:oMath> XML fragment into readable text.

    Reconstructs structure (subscript/superscript/fraction/delimiter/radical/
    n-ary) rather than just concatenating every <m:t> in document order — see
    module docstring for why (base vs subscript vs numerator would otherwise
    be indistinguishable, which is exactly the bug class this fixes).

    `block_xml` may be the raw <m:oMath>...</m:oMath> slice (as returned by
    iter_equations()'s 'raw' field) OR the bare inner content — both work,
    because we search for the outermost oMath/oMathPara wrapper and use its
    inner content if found, else treat the whole string as already-inner.
    """
    xml = block_xml
    # If wrapped in oMathPara, unwrap to the oMath(s) inside first.
    para = _first_child(xml, "oMathPara")
    if para:
        xml = para[1]
    m = _first_child(xml, "oMath")
    inner = m[1] if m else xml
    return _flatten(inner)


def iter_equations(document_xml: str) -> list[dict]:
    """Scan a full word/document.xml string for every top-level <m:oMath> block.

    Returns a list of dicts, one per INNERMOST <m:oMath> (not <m:oMathPara>,
    which is a paragraph wrapper that can contain one or more <m:oMath> —
    we deliberately iterate the oMath blocks themselves so each equation is
    a separate finding):
        start, end : char offsets into document_xml (raw slice bounds)
        raw        : the raw '<m:oMath ...>...</m:oMath>' XML slice
        mt         : list[str] of raw <m:t> text pieces in document order
                     (for direct substring/grep checks, e.g. spotting a
                     literal capital 'S' in a unit exponent)
        text       : the omml_text()-flattened readable string
        has_subsup : bool, True if this equation contains sSub/sSup/sSubSup
        has_frac   : bool, True if this equation contains m:f (fraction)
    """
    results = []
    for start, end, _attrs, inner in _find_all_top_level(document_xml, "oMath"):
        raw = document_xml[start:end]
        results.append({
            "start": start,
            "end": end,
            "raw": raw,
            "mt": _raw_mt_list(inner),
            "text": _flatten(inner),
            "has_subsup": bool(re.search(r"<" + _tag_pat("sSub") + r"|<" + _tag_pat("sSup"), inner)),
            "has_frac": bool(re.search(r"<" + _tag_pat("f") + r"\b", inner)),
        })
    return results






# --------------------------------------------------------------------------- #
# DOCX extraction
# --------------------------------------------------------------------------- #
def extract_document_xml(docx_path: Path, work_dir: Path) -> Path:
    """Extract word/document.xml from the docx, return the path to it.

    Read straight out of the OOXML zip rather than shelling out to the docx
    skill's unpack.py. That docx skill is optional and not bundled with
    this package (see docs/12), so a subprocess route would fail with
    FileNotFoundError when it is absent.
    reference_validator.py in this same folder already reads the part this way.

    Read-only: the archive is never re-serialized, so the docx cannot be
    corrupted by linting it.
    """
    out_dir = work_dir / "unpacked" / "word"
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_xml = out_dir / "document.xml"
    try:
        with zipfile.ZipFile(docx_path) as z:
            doc_xml.write_bytes(z.read("word/document.xml"))
    except KeyError as exc:
        raise RuntimeError(
            f"{docx_path} has no word/document.xml — not a Word document?"
        ) from exc
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"{docx_path} is not a readable .docx (bad zip)") from exc
    return doc_xml


# --------------------------------------------------------------------------- #
# Paragraph iteration (body + table cells)
# --------------------------------------------------------------------------- #
def _para_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(f"{{{W}}}t"))


def _is_in_table(p) -> bool:
    anc = p.getparent() if hasattr(p, "getparent") else None
    # defusedxml/ElementTree has no getparent(); we precompute via parent map.
    return anc is not None


def iter_paragraphs(root):
    """Yield (para_index, in_table, text) for every w:p in document order.

    ElementTree has no parent pointers, so build a child->parent map to detect
    whether a paragraph sits inside a table cell (<w:tc>).
    """
    body = root.find(f"{{{W}}}body")
    if body is None:
        return
    parent_map = {c: par for par in body.iter() for c in par}
    idx = 0
    for p in body.iter(f"{{{W}}}p"):
        in_table = False
        node = parent_map.get(p)
        while node is not None:
            if node.tag == f"{{{W}}}tc":
                in_table = True
                break
            node = parent_map.get(node)
        yield idx, in_table, _para_text(p)
        idx += 1


# --------------------------------------------------------------------------- #
# Registry parsing (R2)
# --------------------------------------------------------------------------- #
def _find_registry() -> Path:
    here = Path(__file__).resolve()
    reg = here.parent.parent / "references" / "domain_abbrev_registry.md"
    return reg


# Full-names that are too generic / risky to flag mechanically (high FP).
_REGISTRY_SKIP_FULLNAMES = {
    "phosphate", "phosphate (free)",
}


def parse_registry(reg_path: Path):
    """Parse the markdown table into [(full_name, abbrev)] pairs.

    Only keeps rows where the full name is a concrete, low-ambiguity token
    (contains a hyphen or digit, or is multiword) to reduce false positives.
    Hard-coding is avoided — pairs are read dynamically from the registry file.
    """
    pairs = []
    if not reg_path.exists():
        return pairs
    for line in reg_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 2:
            continue
        full, abbrev = cols[0], cols[1]
        # skip header / separator rows
        if full.lower() in ("term", "") or set(abbrev) <= {"-", ":", " "}:
            continue
        if "standard abbrev" in abbrev.lower():
            continue
        if full.lower() in _REGISTRY_SKIP_FULLNAMES:
            continue
        # abbrev must look like a real abbreviation token (no spaces, has letters)
        if " " in abbrev or not re.search(r"[A-Za-z]", abbrev):
            continue
        # require the full name to be specific: hyphen, digit, or 2+ words
        if not (re.search(r"[-\d]", full) or len(full.split()) >= 2):
            continue
        pairs.append((full, abbrev))
    return pairs


# --------------------------------------------------------------------------- #
# Rule checks
# --------------------------------------------------------------------------- #
SPECIES_NAMES = [
    "Escherichia coli",
    "E. coli",
    "Saccharomyces cerevisiae",
    "Lactobacillus acidophilus",
]

# Superscript minus-one: U+207B (⁻) followed by U+00B9 (¹), optionally spaced.
_SUPERSCRIPT_INV = re.compile(r"⁻\s*¹")

# Numeric range with ASCII hyphen, e.g. "10-14", "20-50", "5.5-15.5".
_RANGE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)(?![\w])")

_STABILITY = re.compile(r"thermal\s+stability", re.IGNORECASE)
_ACTIVITY_LOSS = re.compile(r"\d+(?:\.\d+)?\s*%")


def _ctx(text: str, span_start: int, width: int = 40) -> str:
    start = max(0, span_start - width // 2)
    snippet = text[start:start + width].replace("\n", " ").strip()
    return snippet


def check_abbrev(text: str, pairs):
    """R2: registry full-name used in text -> recommend abbreviation."""
    found = []
    for full, abbrev in pairs:
        # word-ish boundaries; '-' in token means we anchor on non-word chars.
        pat = re.compile(r"(?<![\w-])" + re.escape(full) + r"(?![\w-])",
                         re.IGNORECASE)
        for m in pat.finditer(text):
            found.append((full, abbrev, m.start(), _ctx(text, m.start())))
    return found


def check_units(text: str):
    """R5: superscript ⁻¹ usage."""
    return [(m.start(), _ctx(text, m.start())) for m in _SUPERSCRIPT_INV.finditer(text)]


def check_dash(text: str):
    """Numeric-range hyphen that should be en-dash, with FP-reducing heuristics."""
    out = []
    for m in _RANGE.finditer(text):
        a, b = m.group(1), m.group(2)
        s, e = m.start(), m.end()
        # exclude likely citation/DOI/identifier contexts
        before = text[max(0, s - 6):s]
        after = text[e:e + 4]
        # DOI / URL-ish
        if "doi" in before.lower() or "/" in before[-2:] or "/" in after[:2]:
            continue
        # citation-number range inside square brackets, e.g. "[3-5]" or "[3–5]"
        if "[" in before and "]" in after:
            continue
        # date-like full year range (1900-2099 both sides) is acceptable but
        # often legitimate ranges too; keep flagging — en-dash applies to years.
        # negative number context: a minus sign immediately before first number
        if before[-1:] in "-–−" and not before[-2:-1].isdigit():
            continue
        # ascending range sanity: only flag when b >= a (true ranges)
        try:
            if float(b) < float(a):
                continue
        except ValueError:
            pass
        out.append((s, f"{a}-{b}", _ctx(text, s)))
    return out


def check_stability(text: str):
    """Weak signal: thermal stability mentioned alongside an activity-loss %."""
    if _STABILITY.search(text) and _ACTIVITY_LOSS.search(text):
        m = _STABILITY.search(text)
        return [(m.start(), _ctx(text, m.start()))]
    return []


def check_species(text: str):
    """R6: locate common species names (italic NOT verified here)."""
    out = []
    for name in SPECIES_NAMES:
        # "E. coli" is a substring of nothing problematic; match literally.
        pat = re.compile(r"(?<![\w])" + re.escape(name) + r"(?![\w])")
        for m in pat.finditer(text):
            # avoid double-counting "E. coli" inside "Escherichia coli" runs
            out.append((name, m.start(), _ctx(text, m.start())))
    return out


# --------------------------------------------------------------------------- #
# EQ_* rule checks: nomenclature defects that live ONLY inside <m:oMath>
# equation content -- invisible to iter_paragraphs()'s <w:t>-only body text
# by construction (that is exactly the bug class this adds detection for).
# --------------------------------------------------------------------------- #

# EQ_unit_case: capital 'S' (siemens) where lowercase 's' (seconds) is meant,
# in a unit-exponent context. Mirrors the real defect shape: a raw <m:t>
# sequence like ['(', 'S', '-1', '∙', 'mM', '-1'] meaning "(s⁻¹·mM⁻¹)" but
# spelled with capital S. We check BOTH the raw `mt` list (a standalone 'S'
# token immediately followed by an exponent-looking token such as '-1') and
# the flattened text (a capital S directly adjacent to a per-unit-style
# exponent/multiplication context) so the check is robust to how Word split
# the runs.
_EQ_UNIT_S_MT = re.compile(r"^-?1$")  # a run that is just an exponent like "-1" or "1"


def check_eq_unit_case(eq: dict):
    """EQ_unit_case: standalone capital 'S' run followed by an exponent-looking
    run (e.g. '-1') inside the same equation -- almost certainly the "seconds"
    unit exponent mis-cased as siemens. Returns a list of finding dicts (0 or 1
    per equation; multiple hits within one equation are still one finding per
    hit to keep the shape uniform with other check_* functions).
    """
    out = []
    mt = eq["mt"]
    for i, tok in enumerate(mt):
        if tok == "S" and i + 1 < len(mt) and _EQ_UNIT_S_MT.match(mt[i + 1].strip()):
            out.append({
                "equation_text": eq["text"],
                "mt_index": i,
                "detail": "capital 'S' immediately followed by an exponent "
                          "token -- likely 's' (seconds) mis-cased as 'S' (siemens)",
            })
    # Fallback: flattened-text pattern for cases where the 'S' and its exponent
    # were NOT split into separate <m:t> runs the same way (e.g. "S^-1" or
    # "S-1" already concatenated in the flattened string).
    # False-positive guard: every supplementary equation can carry a numbering
    # label "#(S1)".."#(S23)" (an equation number, not a unit); without this strip
    # every numbered equation would fire. The label is not always the last token
    # (some carry a trailing stray '#' or ',' after the closing paren, e.g.
    # "#(S4)#" / "#(S19),"), so strip it by pattern ANYWHERE in the text
    # rather than anchoring on end-of-string — "#(S<digits>)" never occurs
    # as a genuine unit-exponent expression
    # (a real unit never immediately follows the '#(' equation-tag marker
    # Word emits for a cross-referenceable equation).
    _label_re = re.compile(r"#\(S\d+\)")
    text_no_label = _label_re.sub("", eq["text"])
    if not out and re.search(r"(?<![A-Za-z])S(?=-?\d)", text_no_label):
        out.append({
            "equation_text": eq["text"],
            "mt_index": None,
            "detail": "capital 'S' adjacent to a numeric exponent in flattened "
                      "equation text -- likely 's' (seconds) mis-cased as 'S' (siemens)",
        })
    return out


# EQ_kcat_case: K_cat (capital K) where kcat requires lowercase k, detected in
# the flattened subscript form omml_text() produces (literal "K_cat", allowing
# an optional trailing superscript like "K_cat^app").
_EQ_KCAT_CASE = re.compile(r"(?<![A-Za-z_])K_cat\b")


def check_eq_kcat_case(eq: dict):
    """EQ_kcat_case: flattened equation text contains 'K_cat' (capital K) where
    'kcat' / 'k_cat' (lowercase k) is the correct nomenclature."""
    out = []
    for m in _EQ_KCAT_CASE.finditer(eq["text"]):
        out.append({
            "equation_text": eq["text"],
            "match_span": (m.start(), m.end()),
            "detail": "'K_cat' uses capital K -- kcat requires lowercase k "
                      "(m:sSub base='K' should be base='k')",
        })
    return out


def _map_equations_to_paragraphs(document_xml: str, equations: list):
    """Attribute each equation (by its char offset in document_xml) to the
    paragraph index that contains it, using the SAME raw-string convention as
    the rest of this checker (namespace-agnostic <w:p>...</w:p> span match on
    the raw XML string -- not a second, ElementTree-derived offset space,
    which could subtly drift from the string offsets iter_equations() returns).

    Returns a dict {equation_index: para_idx}. An equation whose offset does
    not fall inside any detected <w:p> span (should not happen in a
    well-formed document.xml, but tables/text-boxes can nest oddly) is simply
    absent from the returned dict -- callers must fall back to the raw
    document.xml char offset as the location in that case (see lint()).
    """
    p_spans = []
    for m in re.finditer(r"<(?:\w+:)?p\b[^>]*>.*?</(?:\w+:)?p>", document_xml, re.DOTALL):
        p_spans.append((m.start(), m.end()))

    mapping = {}
    for eq_idx, eq in enumerate(equations):
        for p_idx, (p_start, p_end) in enumerate(p_spans):
            if p_start <= eq["start"] < p_end:
                mapping[eq_idx] = p_idx
                break
    return mapping


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #
def lint(docx_path: Path):
    registry_pairs = parse_registry(_find_registry())

    findings = {
        "R2_abbrev": [],
        "R5_units": [],
        "DASH_range": [],
        "STAB_flag": [],
        "R6_species": [],
        "EQ_unit_case": [],
        "EQ_kcat_case": [],
    }

    with tempfile.TemporaryDirectory() as td:
        doc_xml = extract_document_xml(docx_path, Path(td))
        tree = ET.parse(str(doc_xml))
        root = tree.getroot()

        for idx, in_table, text in iter_paragraphs(root):
            if not text.strip():
                continue
            scope = "table" if in_table else "body"

            for full, abbrev, pos, ctx in check_abbrev(text, registry_pairs):
                findings["R2_abbrev"].append({
                    "para": idx, "scope": scope, "term": full,
                    "recommend": abbrev, "context": ctx,
                })
            for pos, ctx in check_units(text):
                findings["R5_units"].append({
                    "para": idx, "scope": scope, "context": ctx,
                })
            for pos, rng, ctx in check_dash(text):
                findings["DASH_range"].append({
                    "para": idx, "scope": scope, "range": rng, "context": ctx,
                })
            for pos, ctx in check_stability(text):
                findings["STAB_flag"].append({
                    "para": idx, "scope": scope, "context": ctx,
                })
            for name, pos, ctx in check_species(text):
                findings["R6_species"].append({
                    "para": idx, "scope": scope, "species": name, "context": ctx,
                })

        # --- EQ_* rules: scan <m:oMath> equation content directly. This is
        # invisible to iter_paragraphs()'s <w:t>-only text by construction, so
        # it needs document_xml (the raw string) rather than the parsed tree,
        # plus a separate paragraph-attribution pass (see
        # _map_equations_to_paragraphs). We read document_xml alongside the
        # existing ET.parse(doc_xml) above rather than replacing it, so nothing
        # about the R2/R5/DASH/STAB/R6 paragraph walk changes.
        document_xml = doc_xml.read_text(encoding="utf-8", errors="replace")
        equations = iter_equations(document_xml)
        eq_to_para = _map_equations_to_paragraphs(document_xml, equations)

        for eq_idx, eq in enumerate(equations):
            para_idx = eq_to_para.get(eq_idx)
            if para_idx is not None:
                loc = {"para": para_idx, "scope": "equation"}
            else:
                # Paragraph attribution wasn't practical for this equation
                # (offset fell outside every detected <w:p> span, e.g. an
                # unusual nesting) -- fall back to the raw document.xml char
                # offset from iter_equations rather than fabricate a paragraph
                # number.
                loc = {"para": None, "char_offset": eq["start"], "scope": "equation"}

            for hit in check_eq_unit_case(eq):
                findings["EQ_unit_case"].append({**loc, **hit})
            for hit in check_eq_kcat_case(eq):
                findings["EQ_kcat_case"].append({**loc, **hit})

    return findings, registry_pairs


_RULE_HEADERS = {
    "R2_abbrev": ("R2 (abbreviation, academic_qc_rules.md)",
                  "Full name used where a standard abbrev exists -> recommend abbreviation."),
    "R5_units": ("R5 (units, academic_qc_rules.md)",
                 "Superscript ⁻¹ found -> use slash form (e.g. g/L, /min)."),
    "DASH_range": ("R-range / en-dash (writing_style.md, academic-term-rules §8)",
                   "Numeric range with ASCII hyphen -> recommend en-dash (–)."),
    "STAB_flag": ("STABILITY sanity (WARN, weak signal)",
                  "'thermal stability' near an activity-loss % -> check stability vs instability."),
    "R6_species": ("R6 (species italic, academic_qc_rules.md)",
                   "Species name located -> confirm italic MANUALLY (run-level italic not checked)."),
    "EQ_unit_case": ("EQ_unit_case (equation unit-exponent case)",
                      "Capital 'S' (siemens) found where lowercase 's' (seconds) is meant, "
                      "inside a Word equation object -- invisible to plain-text scan."),
    "EQ_kcat_case": ("EQ_kcat_case (equation kcat case)",
                      "'K_cat' (capital K) found inside a Word equation object -- "
                      "kcat requires lowercase k."),
}


def render_text(findings, registry_pairs) -> str:
    lines = []
    lines.append("=" * 72)
    lines.append("NOMENCLATURE LINT (read-only — recommendations/flags only)")
    lines.append("=" * 72)
    total = sum(len(v) for v in findings.values())
    lines.append(f"Total findings: {total}")
    lines.append(f"Registry pairs loaded for R2: {len(registry_pairs)}")
    lines.append("")
    for key in ("R2_abbrev", "R5_units", "DASH_range", "STAB_flag", "R6_species",
                "EQ_unit_case", "EQ_kcat_case"):
        items = findings[key]
        title, desc = _RULE_HEADERS[key]
        lines.append("-" * 72)
        lines.append(f"[{title}]  count={len(items)}")
        lines.append(f"  {desc}")
        if not items:
            lines.append("  (none)")
            lines.append("")
            continue
        for it in items:
            # EQ_* findings may have para=None (paragraph attribution wasn't
            # practical for that equation) -- fall back to the raw
            # document.xml char offset rather than fabricate a paragraph number.
            if it.get("para") is not None:
                loc = f"para {it['para']:>4} [{it['scope']}]"
            else:
                loc = f"char {it.get('char_offset', '?'):>6} [{it['scope']}]"
            if key == "R2_abbrev":
                detail = f"'{it['term']}' -> '{it['recommend']}'"
            elif key == "DASH_range":
                detail = f"'{it['range']}'"
            elif key == "R6_species":
                detail = f"'{it['species']}'"
            elif key in ("EQ_unit_case", "EQ_kcat_case"):
                detail = it.get("detail", "")
            else:
                detail = ""
            # EQ_* findings carry 'equation_text' instead of 'context' (there is
            # no surrounding paragraph text to quote -- the equation itself IS
            # the evidence).
            ctx = it["equation_text"] if key in ("EQ_unit_case", "EQ_kcat_case") else it["context"]
            lines.append(f"  {loc}  {detail}")
            lines.append(f"        ...{ctx}...")
        lines.append("")
    lines.append("=" * 72)
    lines.append("NOTE: No automatic fixes applied. All items are advisory.")
    lines.append("R6 species: italic state NOT verified — confirm in Word manually.")
    lines.append("=" * 72)
    return "\n".join(lines)


def _run_self_test():
    """Every rule: fires on its violation, silent on correct text.

    The EQ_* rules are the reason this script survived the notation
    consolidation — they inspect <m:oMath> internals, an axis notation_check.py
    does not cover. Pin them so a future merge cannot drop them silently.
    """
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print("  %s  %s%s" % ("PASS" if cond else "FAIL", name,
                              "" if cond else "   <- " + detail))
        if not cond:
            ok = False

    # R5 — superscript ⁻¹ should be the slash form
    check("R5 fires on superscript per-unit",
          len(check_units("activity of 12 U mg⁻¹ was measured")) >= 1)
    check("R5 silent on the slash form",
          not check_units("activity of 12 U/mg was measured"))

    # R2 — registry full name where an abbreviation exists
    pairs = [("glucose dehydrogenase", "GDH")]
    hits = check_abbrev("The glucose dehydrogenase was purified.", pairs)
    check("R2 fires on a registry full name", len(hits) == 1, str(hits))
    check("R2 silent when the abbreviation is used",
          not check_abbrev("The GDH was purified.", pairs))
    check("R2 is not fooled by a hyphenated compound",
          not check_abbrev("glucose-dehydrogenase-like protein", pairs),
          str(check_abbrev("glucose-dehydrogenase-like protein", pairs)))

    # en-dash range
    d = check_dash("the range 20-60 mM was tested")
    check("range hyphen is flagged", len(d) >= 1, str(d))
    check("en-dash range is accepted", not check_dash("the range 20–60 mM was tested"))

    # EQ_kcat_case — equation-internal, the axis unique to this script
    check("EQ_kcat_case fires on K_cat",
          len(check_eq_kcat_case({"text": "K_cat/K_m"})) == 1)
    check("EQ_kcat_case silent on k_cat",
          not check_eq_kcat_case({"text": "k_cat/K_m"}))
    check("EQ_kcat_case not fooled by a longer token",
          not check_eq_kcat_case({"text": "XK_catY"}),
          str(check_eq_kcat_case({"text": "XK_catY"})))

    print("\n%s" % ("ALL PASS" if ok else "SELF-TEST FAILED"))
    return ok


def main():
    # Ensure UTF-8 stdout (Windows consoles default to cp949/cp1252 and choke
    # on en-dash / superscript characters in the report).
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(
        description="Read-only nomenclature/style linter for manuscript DOCX "
                    "(detects a safe subset of academic_qc_rules.md R1~R15)."
    )
    ap.add_argument("docx", nargs="?", help="Path to the .docx file to lint")
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in self-tests and exit (no .docx needed)")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of text report")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(0 if _run_self_test() else 1)
    if not args.docx:
        ap.print_help()
        sys.exit(2)

    docx_path = Path(args.docx)
    if not docx_path.exists():
        print(f"Error: {docx_path} does not exist", file=sys.stderr)
        sys.exit(1)

    findings, registry_pairs = lint(docx_path)

    if args.json:
        out = {
            "document": str(docx_path),
            "total": sum(len(v) for v in findings.values()),
            "registry_pairs": len(registry_pairs),
            "findings": findings,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(render_text(findings, registry_pairs))


if __name__ == "__main__":
    main()
