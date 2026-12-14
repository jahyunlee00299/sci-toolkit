"""Offset-preserving extraction of checkable prose.

Every function here returns a string of the SAME length as its input, with non-prose
characters replaced by spaces and newlines kept, so a finding's (line, col) in the masked
text is its (line, col) in the original file. Detectors never see code, URLs, paths,
identifiers or markup, and the fixer can never write into them.
"""
from __future__ import annotations

import io
import re
import tokenize
from dataclasses import dataclass, field

# -- masking primitives -------------------------------------------------------------------


def blank(text: str, spans) -> str:
    """Replace every char inside ``spans`` with a space, keeping newlines."""
    if not spans:
        return text
    buf = list(text)
    for a, b in spans:
        for i in range(max(a, 0), min(b, len(buf))):
            if buf[i] != "\n":
                buf[i] = " "
    return "".join(buf)


def keep_only(text: str, spans) -> str:
    """Inverse of :func:`blank`: keep chars inside ``spans`` and blank everything else."""
    keep = [False] * len(text)
    for a, b in spans:
        for i in range(max(a, 0), min(b, len(text))):
            keep[i] = True
    return "".join(c if (k or c == "\n") else " " for c, k in zip(text, keep))


# -- patterns that are never prose --------------------------------------------------------

FENCE_RE = re.compile(r"^[ \t]*(```|~~~)[^\n]*\n.*?^[ \t]*\1[^\n]*$", re.M | re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
URL_RE = re.compile(r"(?:https?|ftp|file)://[^\s<>\"')\]]+|\bwww\.[^\s<>\"')\]]+")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>)\]]+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MD_LINK_TARGET_RE = re.compile(r"\]\([^)\n]*\)")
HTML_TAG_RE = re.compile(r"<[^>\n]{1,400}>")
HTML_ENTITY_RE = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z]+);")
WIN_PATH_RE = re.compile(r"\b[A-Za-z]:[\\/][^\s\"'<>|`]*")
POSIX_PATH_RE = re.compile(r"(?:~|\.{1,2}|\$\{?\w+\}?)?(?:/[\w.\-@{}*+~]+){2,}/?")
REL_PATH_RE = re.compile(r"\b[\w.\-]+/[\w.\-/]*\w")
FILENAME_RE = re.compile(
    r"\b[\w\-*]+\.(?:py|md|json|toml|ya?ml|sh|ps1|txt|csv|tsv|xlsx?|docx?|pptx?|pdf|png|jpe?g|"
    r"svg|html?|js|ts|css|log|ini|cfg|bat|ipynb|zip|gz|whl|exe|dll|aff|dic)\b", re.I)
HEX_COLOUR_RE = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b")
CLI_FLAG_RE = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
SNAKE_RE = re.compile(r"\b[\w-]*_[\w-]*\b")      # snake_case, and slugs that contain an underscore
DOTTED_RE = re.compile(r"\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?:\(\))?")
PLACEHOLDER_RE = re.compile(r"\$\{[^}\n]*\}|\{\{[^}\n]*\}\}|\{[A-Za-z_][\w.]*\}|%\(\w+\)s")
TEMPLATE_ANGLE_RE = re.compile(r"<[A-Za-z_][\w\- ]{0,40}>")

NONPROSE_PATTERNS = (
    INLINE_CODE_RE, URL_RE, DOI_RE, EMAIL_RE, MD_LINK_TARGET_RE, HTML_TAG_RE, HTML_ENTITY_RE,
    WIN_PATH_RE, POSIX_PATH_RE, FILENAME_RE, HEX_COLOUR_RE, CLI_FLAG_RE, SNAKE_RE,
    DOTTED_RE, PLACEHOLDER_RE, TEMPLATE_ANGLE_RE, REL_PATH_RE,
)

# -- protected spans: checked, reported, never rewritten ----------------------------------

QUOTE_RES = (
    re.compile(r'"[^"\n]{1,300}"'),
    re.compile(r"“[^”\n]{1,300}”"),
    re.compile(r"\u2018[^\u2019\n]{2,300}\u2019(?!\w)"),
    re.compile(r"\u300c[^\u300d\n]{1,300}\u300d"),
)
CITATION_LINE_RE = re.compile(
    r"\bet al\.|\(\s*(?:19|20)\d{2}[a-z]?\s*\)|\bdoi\b|\bvol\.|\bpp\.|\bJ\.\s+[A-Z][a-z]+\.|"
    r"\b(?:19|20)\d{2};\s*\d+", re.I)


def _spans(patterns, text):
    out = []
    for p in patterns:
        out += [m.span() for m in p.finditer(text)]
    return out


def protected_spans(text: str) -> list[tuple[int, int]]:
    """Quoted text and whole citation-looking lines: data, never rewritten."""
    spans = _spans(QUOTE_RES, text)
    pos = 0
    for line in text.split("\n"):
        if CITATION_LINE_RE.search(line):
            spans.append((pos, pos + len(line)))
        pos += len(line) + 1
    return spans


# -- per-format extraction ---------------------------------------------------------------

SCRIPT_STYLE_RE = re.compile(r"<(script|style|svg|template)\b[^>]*>.*?</\1\s*>", re.I | re.S)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
HTML_ANY_TAG_RE = re.compile(r"<[^>]*>", re.S)


def html_visible(text: str) -> str:
    """Visible text of an HTML page; scripts, styles, comments and tags are blanked."""
    spans = _spans((SCRIPT_STYLE_RE, HTML_COMMENT_RE), text)
    t = blank(text, spans)
    t = blank(t, _spans((HTML_ANY_TAG_RE, HTML_ENTITY_RE), t))
    return t


def python_prose(text: str) -> str:
    """Comments and string-literal bodies of a Python file; code is blanked."""
    keep = []
    lines = text.split("\n")
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln) + 1)

    def absolute(row, col):
        return offs[row - 1] + col

    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            a, b = absolute(*tok.start), absolute(*tok.end)
            if tok.type == tokenize.COMMENT:
                keep.append((a + 1, b))
            elif tok.type == tokenize.STRING:
                s = tok.string
                if re.match(r"^[bBfFuU]*[rR]", s):
                    continue        # raw strings are regexes / paths, not prose
                m = re.match(r"^[rRbBuUfF]*('''|\"\"\"|'|\")", s)
                q = len(m.group(0)) if m else 1
                ql = len(m.group(1)) if m else 1
                keep.append((a + q, b - ql))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text            # not valid Python: treat as plain text
    return keep_only(text, keep)


JSON_STRING_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def json_prose(text: str) -> str:
    """String values and keys of a JSON file, without the delimiting quotes."""
    return keep_only(text, [m.span(1) for m in JSON_STRING_RE.finditer(text)])


def markdown_prose(text: str) -> str:
    return blank(text, [m.span() for m in FENCE_RE.finditer(text)])


@dataclass
class Doc:
    """A text prepared for checking.

    ``visible``  -- what a reader sees (HTML tags blanked); the foreign-script check runs here,
                    so a Japanese comment inside a code fence is still caught.
    ``prose``    -- ``visible`` minus code, URLs, paths and identifiers; spelling runs here.
    ``protected``-- spans of quotes and citation lines inside which nothing is rewritten.
    """
    raw: str
    kind: str
    visible: str = ""
    prose: str = ""
    protected: list = field(default_factory=list)

    def is_protected(self, a: int, b: int) -> bool:
        return any(a < pb and b > pa for pa, pb in self.protected)


def kind_of(path: str) -> str:
    p = path.lower()
    for ext, kind in ((".py", "py"), (".json", "json"), (".html", "html"), (".htm", "html"),
                      (".md", "md"), (".markdown", "md")):
        if p.endswith(ext):
            return kind
    return "txt"


def prepare(text: str, kind: str = "txt") -> Doc:
    if kind == "html":
        visible = html_visible(text)
    else:
        visible = text
    if kind == "py":
        prose = python_prose(text)
    elif kind == "json":
        prose = json_prose(text)
    elif kind in ("md", "txt", "html"):
        prose = markdown_prose(visible)
    else:
        prose = visible
    prose = blank(prose, _spans(NONPROSE_PATTERNS, prose))
    return Doc(raw=text, kind=kind, visible=visible, prose=prose,
               protected=protected_spans(prose))


def line_col(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    col = offset - (text.rfind("\n", 0, offset) + 1)
    return line, col
