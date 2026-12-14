#!/usr/bin/env python3
"""Filename semantics — the single owner of "what does this filename mean".

WHY THIS MODULE EXISTS
----------------------
The same word-boundary defect was written three separate times during one
build, in three files, and each was found by a different test:

    FIGURE_NAME  r"\\b(?:fig|figure|scheme)\\b"   -> missed "Fig2_yield"
    has_refs     r"\\b(reference)\\b"             -> missed "REFERENCES.md"
    FIG_RE       r"\\bfig(?:ure)?[\\s_-]*(\\d+)\\b" -> missed "Fig1_conversion"

The cause is the same in all three: real filenames join tokens to digits and
underscores ("Fig2_yield", "refs_import"), and `\\b` does not match between two
word characters. Fixing it three times in three files is how it comes back a
fourth time, so filename parsing now lives here and nowhere else.

RULE: no other module in this skill may define a regex over a filename.
"""
import os
import re

# A token boundary in a real filename is the start of the string, or one of
# _ - . or space. It is NOT \b, because \b fails between a letter and a digit.
TOKEN_START = r"(?:^|[_\-. ])"

# ---------------------------------------------------------------------------
# Float labels (Figure / Table / Scheme)
# ---------------------------------------------------------------------------
FIGURE_LABEL = re.compile(TOKEN_START + r"(?:fig(?:ure)?|scheme)[\s_.-]*(S?\d+)", re.I)
TABLE_LABEL = re.compile(TOKEN_START + r"tab(?:le)?[\s_.-]*(S?\d+)", re.I)

# A filename that talks about a figure but carries no number.
FIGURE_WORD = re.compile(TOKEN_START + r"(?:fig|figure|scheme|graph|plot|chart|panel)", re.I)

# ---------------------------------------------------------------------------
# Literature vs. own figure
# ---------------------------------------------------------------------------
# "Smith_1989_Journal_Topic.pdf", "Jones_Brown_2008_...", or a DOI in the name.
LITERATURE_NAME = re.compile(
    r"^[A-Z][a-z]+[_\- ](?:et[_\- ]?al[_\- ])?\d{4}\b"
    r"|(?:10\.\d{4,})"
)

# ---------------------------------------------------------------------------
# Extension -> role
# ---------------------------------------------------------------------------
EXTENSION_ROLES = [
    ("rawdata", r"\.(csv|tsv|xlsx?|xlsm)$"),
    ("figure", r"\.(png|jpe?g|tiff?|svg|eps)$"),
    ("slides", r"\.pptx?$"),
    ("references", r"\.(ris|bib|enl)$"),
    ("document", r"\.(docx?|md|txt|hwpx?)$"),
    ("code", r"\.(py|R|m|ipynb|jl)$"),
]

# Filename hints about what a document already contains. Anchored at a token
# start so "preferences.json" and "results.docx" do not match has_refs.
CONTENT_HINTS = [
    ("has_draft", TOKEN_START + r"(?:draft|manuscript|main|full)"),
    ("has_si", TOKEN_START + r"(?:si|supp|suppl|supporting)"),
    ("has_outline", r"(?:" + TOKEN_START + r"outline|목차|구조)"),
    ("has_intro", r"(?:" + TOKEN_START + r"(?:intro|introduction)|서론)"),
    ("has_methods", r"(?:" + TOKEN_START + r"(?:method|experimental|protocol)|프로토콜)"),
    ("has_results", r"(?:" + TOKEN_START + r"result|결과)"),
    ("has_refs", r"(?:" + TOKEN_START + r"(?:refs?|references?|bib)|참고)"),
    ("is_review", TOKEN_START + r"(?:review|perspective)"),
    ("is_thesis", r"(?:" + TOKEN_START + r"thesis|학위|논문)"),
    ("is_patent", r"(?:" + TOKEN_START + r"patent|특허|발명)"),
    ("is_presentation", r"(?:" + TOKEN_START + r"(?:presentation|seminar|journal.?club)|발표)"),
]


def classify_role(name):
    """Map a filename to the role it plays in a manuscript.

    A PDF is ambiguous and is resolved deliberately: it is *literature* unless
    its name says figure. Calling a downloaded paper a figure invents a result
    unit backed by someone else's work, which is the worst failure this tool
    can have.
    """
    low = name.lower()
    if low.endswith(".pdf"):
        if LITERATURE_NAME.search(name) or not FIGURE_WORD.search(name):
            return "literature"
        return "figure"
    for role, pat in EXTENSION_ROLES:
        if re.search(pat, low):
            return role
    return "other"


def float_label(name):
    """Return the canonical float label for a filename, or None.

    'Fig1_conversion.png' -> 'Figure 1'
    'TableS2_kinetics.csv' -> 'Table S2'
    'conversion_plot.png' -> None
    """
    m = FIGURE_LABEL.search(name)
    if m:
        return f"Figure {m.group(1).upper() if m.group(1)[0].lower() == 's' else m.group(1)}"
    t = TABLE_LABEL.search(name)
    if t:
        return f"Table {t.group(1).upper() if t.group(1)[0].lower() == 's' else t.group(1)}"
    return None


def fallback_label(name):
    """Label for a float we could not number."""
    return f"[unnumbered] {os.path.splitext(os.path.basename(name))[0][:40]}"


def content_hints(name):
    low = name.lower()
    return [h for h, pat in CONTENT_HINTS if re.search(pat, low)]
