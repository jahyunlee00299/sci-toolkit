"""Shared helpers for journal-reformat: profiles, docx members, body-element spans, text.

Edits never re-serialize XML. A body element is located as a byte span of the raw
document.xml string (depth-counted, so a paragraph nested in a text box or table stays
inside its parent), and changes are splices of those spans. Writing goes through
`write_member`, which copies every other member byte-for-byte.
"""
from __future__ import annotations

import html
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = SKILL_DIR / "profiles"


def endnote_script(name: str) -> Path:
    """A script of the sibling endnote-citation-injection skill (the folder next to this skill)."""
    base = SKILL_DIR.parent / "endnote-citation-injection"
    if (base / name).exists():
        return base / name
    raise FileNotFoundError(f"endnote-citation-injection/{name} not found next to journal-reformat")


def endnote_library_default() -> Path:
    """Default EndNote library database (sdb.eni); override with the ENDNOTE_LIBRARY environment variable
    (path to the .enl's sibling `<name>.Data/sdb/sdb.eni`)."""
    env = os.environ.get("ENDNOTE_LIBRARY")
    if env:
        return Path(env)
    return Path.home() / "Documents" / "My EndNote Library.Data" / "sdb" / "sdb.eni"


def endnote_styles_dirs() -> list[Path]:
    """Folders searched for `<style>.ens`: ENDNOTE_STYLES (os.pathsep-separated) first, then the
    user's Documents/EndNote/Styles, then the default program folders."""
    dirs: list[Path] = [Path(p) for p in os.environ.get("ENDNOTE_STYLES", "").split(os.pathsep) if p]
    dirs.append(Path.home() / "Documents" / "EndNote" / "Styles")
    for pf in ("C:/Program Files (x86)/EndNote 2025/Styles", "C:/Program Files/EndNote 2025/Styles"):
        dirs.append(Path(pf))
    return dirs


def write_member(src: Path, dst: Path, member: str, data: bytes) -> None:
    """Copy docx `src` to `dst`, replacing one member; every other member is copied byte for byte
    (same order, same compression). Written to a temp file beside `dst` and moved into place, and the
    temp file is removed on every failure path, so a failed write never leaves a finished-looking file.
    Refuses an output equal to the input and an unchanged member."""
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("output must differ from input")
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zout:
            names = zin.namelist()
            if member not in names:
                raise KeyError(f"{member} not in {src.name}")
            if zin.read(member) == data:
                raise ValueError(f"{member} unchanged: nothing to write")
            for info in zin.infolist():
                zout.writestr(info, data if info.filename == member else zin.read(info.filename),
                              compress_type=info.compress_type)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


# cwyw_update.py exit codes (endnote-citation-injection). Anything but 0 stops a pipeline.
CWYW_EXIT = {
    1: "the add-in or macro was unavailable, or precheck blocked the document",
    2: "bad input",
    4: "CWYW OUTPUT FAILED VERIFICATION (citation shifted, a deleted record came back, a marker "
       "was left unconverted or a field names the wrong author): the file is saved, do NOT ship it",
    5: "the saved file has citations but NO bibliography (EN.REFLIST)",
}


def explain_cwyw_exit(rc: int) -> str:
    return f"cwyw_update.py exit {rc}: {CWYW_EXIT.get(rc, 'unexpected exit code')}"


def setup_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass


def load_profile(name_or_path: str) -> dict:
    p = Path(name_or_path)
    if not p.suffix:
        p = PROFILE_DIR / f"{name_or_path}.yaml"
    with open(p, encoding="utf-8") as fh:
        prof = yaml.safe_load(fh)
    prof["_path"] = str(p)
    return prof


def read_member(docx: Path, member: str = "word/document.xml") -> str:
    with zipfile.ZipFile(docx) as z:
        return z.read(member).decode("utf-8")


def tracked_change_counts(xml: str) -> tuple[int, int]:
    return len(re.findall(r"<w:ins\b", xml)), len(re.findall(r"<w:del\b", xml))


# ---------------------------------------------------------------- body spans
_TAG = re.compile(r"<(/?)(w:p|w:tbl|w:sdt)(?=[\s>/])[^>]*?(/?)>")


@dataclass
class Span:
    kind: str      # "w:p" | "w:tbl" | "w:sdt"
    start: int
    end: int       # exclusive

    def xml(self, doc: str) -> str:
        return doc[self.start:self.end]


def body_spans(doc: str) -> list[Span]:
    """Top-level children of <w:body> that are paragraphs, tables or content controls."""
    b0 = doc.index("<w:body>") + len("<w:body>")
    b1 = doc.rindex("</w:body>")
    spans: list[Span] = []
    depth = 0
    cur_kind, cur_start = None, None
    for m in _TAG.finditer(doc, b0, b1):
        closing, kind, selfclose = m.group(1) == "/", m.group(2), m.group(3) == "/"
        if not closing and selfclose:
            if depth == 0:
                spans.append(Span(kind, m.start(), m.end()))
            continue
        if not closing:
            if depth == 0:
                cur_kind, cur_start = kind, m.start()
            depth += 1
        else:
            depth -= 1
            if depth == 0 and kind == cur_kind:
                spans.append(Span(kind, cur_start, m.end()))
            if depth < 0:
                raise ValueError(f"unbalanced {kind} at offset {m.start()}")
    if depth != 0:
        raise ValueError("unbalanced body elements")
    return spans


_T = re.compile(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>|<w:tab/>|<w:br/>")


def xml_text(fragment: str) -> str:
    """Visible text: w:t runs (deleted text and field instructions are other tags)."""
    out = []
    for m in _T.finditer(fragment):
        tok = m.group(0)
        if tok == "<w:tab/>":
            out.append("\t")
        elif tok == "<w:br/>":
            out.append("\n")
        else:
            out.append(m.group(1))
    return html.unescape("".join(out))


def html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def para_style(fragment: str) -> str:
    m = re.search(r'<w:pStyle w:val="([^"]+)"', fragment[:2000])
    return m.group(1) if m else ""


# Spelling variants of a back-matter heading, mapped to the spelling the profiles use. An American
# "Acknowledgments" heading did not match a British-spelled profile entry: the block was absorbed into the
# one before it, and the reorder reported "already in target order" while compliance C12 failed. Only the
# matching key is normalized; the heading text is kept.
_HEADING_VARIANTS = ((re.compile(r"^acknowledge?ments?\b"), "acknowledgements"),)


def canon_heading(low: str) -> str:
    """Lower-cased heading text -> the profile spelling used for matching back-matter blocks."""
    for rx, canon in _HEADING_VARIANTS:
        low = rx.sub(canon, low)
    return low


def body_texts(doc: str) -> list[tuple[Span, str]]:
    return [(s, xml_text(s.xml(doc))) for s in body_spans(doc)]


_FT = re.compile(r'<w:fldChar\b[^>]*?w:fldCharType="(begin|separate|end)"[^>]*>'
                 r'|<w:instrText\b[^>]*>([^<]*)</w:instrText>'
                 r'|<w:t(?:\s[^>]*)?>([^<]*)</w:t>|<w:tab/>|<w:br/>')
_EN_CITE = re.compile(r"^\s*ADDIN EN\.CITE(?!\.DATA)")


def xml_text_cite_fields(fragment: str) -> str:
    """Visible text with every EndNote citation field's RESULT replaced by one citation token.

    The result is generated by CWYW, not written by the author: a narrative (@@author-year) field
    prints 'Author et al. [12]' in a numbered style while the source marker shows no author at all
    (paragraphs then differ only by such names).
    Which records a field cites is checked by citation_census, and that it names its record's
    author by cwyw_guard; content comparison must not read the rendered words. The bibliography
    field (EN.REFLIST) and every other field keep their text."""
    out, stack = [], []          # stack entries: [instruction text, in_result, is_cite]
    for m in _FT.finditer(fragment):
        kind, instr, text = m.group(1), m.group(2), m.group(3)
        if kind == "begin":
            stack.append(["", False, False])
        elif kind == "separate" and stack:
            stack[-1][1] = True
            stack[-1][2] = bool(_EN_CITE.match(html.unescape(stack[-1][0])))
        elif kind == "end" and stack:
            _, in_result, is_cite = stack.pop()
            if is_cite and in_result and not any(f[2] and f[1] for f in stack):
                out.append(" " + CIT_TOKEN)
        elif instr is not None:
            if stack:
                stack[-1][0] += instr
        elif any(f[2] and f[1] for f in stack):
            continue                                      # inside a citation field's result
        elif text is not None:
            out.append(text)
        elif m.group(0) == "<w:tab/>":
            out.append("\t")
        else:
            out.append("\n")
    return html.unescape("".join(out))


def body_texts_cite_fields(doc: str) -> list[tuple[Span, str]]:
    return [(s, xml_text_cite_fields(s.xml(doc))) for s in body_spans(doc)]


def splice(doc: str, edits: list[tuple[int, int, str]]) -> str:
    """Apply non-overlapping (start, end, replacement) edits."""
    edits = sorted(edits, key=lambda e: e[0])
    for a, b in zip(edits, edits[1:]):
        if a[1] > b[0]:
            raise ValueError("overlapping edits")
    out, pos = [], 0
    for s, e, rep in edits:
        out.append(doc[pos:s])
        out.append(rep)
        pos = e
    out.append(doc[pos:])
    return "".join(out)


# ---------------------------------------------------------------- citation census
_XMLNS_PREFIX = re.compile(r"</?([A-Za-z][\w.-]*):|\s([A-Za-z][\w.-]*):[\w.-]+=")
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def en_fields_module():
    sys.path.insert(0, str(endnote_script("en_fields.py").parent))
    import en_fields
    return en_fields


def as_document(fragment: str) -> bytes:
    """A body fragment (span.xml) as a parseable document: every prefix it uses is declared
    (w with its real URI, the rest with placeholders: only w:* is read)."""
    prefixes = {p for m in _XMLNS_PREFIX.finditer(fragment) for p in m.groups() if p} - {"xml", "xmlns"}
    decl = " ".join(f'xmlns:{p}="{_W_NS if p == "w" else "urn:jr:" + p}"' for p in sorted(prefixes | {"w"}))
    return f"<w:document {decl}><w:body>{fragment}</w:body></w:document>".encode("utf-8")


def citation_census(fragment: str) -> list[int]:
    """Record numbers cited in a fragment, in reading order (EndNote only).

    Delegates to endnote-citation-injection's en_fields walk, the one EN.CITE parser: each
    field counted once from its payload (inline, fldData or nested EN.CITE.DATA), a husk
    field by the marker left in its result, each {Author, Year #N} marker outside a field.
    Citations inside a tracked deletion are not counted, matching xml_text (w:t only).
    """
    return [c["recnum"] for cit in en_fields_module().citations(as_document(fragment))
            if cit["manager"] == "endnote" and not cit["deleted"]
            for c in cit["cites"] if c["recnum"] is not None]


# ---------------------------------------------------------------- citations
# Masked to one token so a style switch (author-year <-> [n]) is invisible to diffs.
CIT_TOKEN = "⟨C⟩"
# A surname can start with an accented capital: (Élan et al., 2001; Writer et al., 2003)
# stays unmasked with [A-Z], and the invariant then reports a correct converted paragraph as a
# content + citation FAIL.
_ACCENTED = "À-ÖØ-öø-ž"
_UPPER = "[A-ZÀ-ÖØ-ÞĀ-ž]"
_CIT_PATTERNS = [
    re.compile(r"\{[^{}]*#\d+[^{}]*\}"),                                   # EndNote unformatted
    re.compile(r"\{[^{}]+,\s*\d{4}[a-z]?\}"),                              # unformatted, no recnum
    re.compile(r"\[\d+(?:\s*[–\-,]\s*\d+)*\]"),                       # [3], [3,6], [3-5]
    re.compile(rf"\((?:{_UPPER}[^()]*?,\s*(?:19|20)\d{{2}}[a-z]?(?:;\s*)?)+\)"),  # (A. Author et al., 2002; ...)
    re.compile(r"(?<=et al\.)\s*\((?:19|20)\d{2}[a-z]?\)"),                # Author et al. (2011)
    re.compile(rf"(?<=[A-Za-z{_ACCENTED}])\s*\((?:19|20)\d{{2}}[a-z]?\)"),  # Author (2005), Muñoz (2005)
    re.compile(r"(?<=et al\.)\s*,?\s*(?:19|20)\d{2}[a-z]?(?![\w])"),           # Author et al., 2018 / Author et al. 2018
]


def mask_citations(text: str) -> str:
    for pat in _CIT_PATTERNS:
        text = pat.sub(" " + CIT_TOKEN, text)
    text = re.sub(rf"(?:\s*{CIT_TOKEN})+", " " + CIT_TOKEN, text)
    return re.sub(r"\s+", " ", text).strip()
