#!/usr/bin/env python3
"""Stage 4: render the scaffold as a Word file that looks like a real submission.

Formatting follows a common submission convention (references/submission_format.md):

  A4 21.0 x 29.7 cm · margins top 3.0, others 2.54 cm
  Arial 12 pt body · line spacing 2.0 (double)
  Heading 1 = 14 pt ("1. Introduction") · Heading 2 = 12 pt ("2.1 Materials")
  Captions "Fig. N." / "Table N." / "Scheme N." with the label bold, rest plain
  EndNote Bibliography paragraph style reserved for the reference list

Open slots are written as Word COMMENT-style bracket markers in the body so the
author sees exactly what to fill, and every one of them is also listed in the
question bank. No slot is silently filled with invented text.

With --prose the paragraphs a dictate run drafted (manuscript-pipeline dictate mode,
`sections/<slug>/pNN.md`) are placed under their headings in the same format. The
scaffold still writes no sentence of its own: it places gated text or refuses.
A run whose gate record is missing, stale or failed is not rendered (prose_source.py),
a hole stays a red literal token, and the file is read back before it is moved into
place: the holes on the page must be the holes of the state. A drafted Experimental
section may carry subsection headings (`## <title>` as a slice's first line, dictate U10);
they are numbered "2.1", "2.2", ... as Heading 2. Highlights and a cover letter are not
part of the manuscript: they are written beside the docx as `highlights_vNNN.md` and
`cover_letter_vNNN.md` (same NNN), each read back against its own slices' holes.

Usage:
    python render_docx.py --inventory inv.json --out draft.docx
                          [--type research|review] [--title "..."]
    python render_docx.py --prose <run_dir> [--inventory inv.json] [--out draft.docx]
                          (default --out: <run_dir>/draft_vNNN.docx, next free number)
Exit (--prose): 0 rendered and read back | 1 refused: gate finding or read-back
                mismatch | 2 BLIND or would overwrite. Nothing is left at --out, and no
                side file, on 1 or 2.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_scaffold import (RESULTS_GRAMMAR, infer_result_units)  # noqa: E402
import prose_source  # noqa: E402

# ---- format constants (see references/submission_format.md) ----------------
BODY_FONT = "Arial"
BODY_PT = 12
H1_PT = 14
H2_PT = 12
LINE_SPACING = 2.0
PAGE_W_CM, PAGE_H_CM = 21.0, 29.7
MARGIN_TOP_CM = 3.0
MARGIN_OTHER_CM = 2.54

TODO_COLOR = RGBColor(0xC0, 0x00, 0x00)


def set_run(run, size=BODY_PT, bold=False, italic=False, color=None, superscript=False):
    run.font.name = BODY_FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    # East-Asian font must be set explicitly or Word substitutes an East-Asian default font
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rFonts.set(qn(attr), BODY_FONT)
    if superscript:
        va = OxmlElement("w:vertAlign")
        va.set(qn("w:val"), "superscript")
        rPr.append(va)
    return run


def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(PAGE_W_CM)
    sec.page_height = Cm(PAGE_H_CM)
    sec.top_margin = Cm(MARGIN_TOP_CM)
    sec.bottom_margin = Cm(MARGIN_OTHER_CM)
    sec.left_margin = Cm(MARGIN_OTHER_CM)
    sec.right_margin = Cm(MARGIN_OTHER_CM)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(BODY_PT)
    rpr = normal.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(attr), BODY_FONT)
    pf = normal.paragraph_format
    pf.line_spacing = LINE_SPACING
    pf.line_spacing_rule = WD_LINE_SPACING.DOUBLE
    pf.space_after = Pt(0)

    for name, size in (("Heading 1", H1_PT), ("Heading 2", H2_PT), ("Heading 3", BODY_PT)):
        st = doc.styles[name]
        st.font.name = BODY_FONT
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = RGBColor(0, 0, 0)
        st.paragraph_format.line_spacing = LINE_SPACING
        st.paragraph_format.space_before = Pt(12)
        st.paragraph_format.space_after = Pt(6)
    return doc


def add_body(doc, text, italic=False, size=BODY_PT, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = LINE_SPACING
    if align is not None:
        p.alignment = align
    set_run(p.add_run(text), size=size, italic=italic)
    return p


def add_todo(doc, text):
    """An unfilled slot. Visibly marked so it can never be mistaken for prose."""
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = LINE_SPACING
    set_run(p.add_run(f"[TO WRITE] {text}"), bold=True, color=TODO_COLOR)
    return p


def add_prose(doc, text):
    """A drafted paragraph. A hole is its own red run carrying the literal token."""
    p = doc.add_paragraph()
    if not hasattr(doc, "_dictate_prose"):
        doc._dictate_prose = []
    doc._dictate_prose.append(p._p)  # kept out of the scaffold style (mark_scaffold)
    p.paragraph_format.line_spacing = LINE_SPACING
    for chunk, is_hole in prose_source.split_holes(text):
        if is_hole:
            set_run(p.add_run(chunk), bold=True, color=TODO_COLOR)
        else:
            set_run(p.add_run(chunk))
    return p


def add_section_prose(doc, paragraphs, number=None):
    """Paragraphs in order; a drafted subsection heading becomes Heading 2 `<number>.k`."""
    headings = getattr(paragraphs, "headings", None) or [None] * len(paragraphs)
    k = 0
    for text, head in zip(paragraphs, headings):
        if head:
            k += 1
            doc.add_heading(f"{number}.{k} {head}" if number else head, level=2)
        add_prose(doc, text)


def heading_lines(prose):
    """(slug, docx heading text) of every drafted subsection, as add_section_prose numbers them."""
    out = []
    for slug, paragraphs in prose.sections.items():
        number = "2" if slug in RESEARCH_SLUGS["experimental"] else None
        k = 0
        for head in getattr(paragraphs, "headings", None) or []:
            if head:
                k += 1
                out.append((slug, f"{number}.{k} {head}" if number else head))
    return out


def slug_title(slug):
    words = slug.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def add_caption(doc, label, rest):
    """Measured convention: 'Fig. 1.' label bold, remainder plain, same 12 pt."""
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = LINE_SPACING
    set_run(p.add_run(f"{label} "), bold=True)
    set_run(p.add_run(rest))
    return p


# ---- title-page author block -------------------------------------------------
# Every name below is a PLACEHOLDER ("A. Author"), deliberately unmistakable for a real person, so deleting or
# replacing them later is a mechanical find-and-replace. The marker scheme is
# the journal default: superscript letters for affiliations, † for equal
# contribution (co-first), * for the corresponding author.
PLACEHOLDER_AUTHORS = [
    ("A. Author", "a,†"),
    ("B. Author", "a,†"),
    ("C. Author", "a"),
    ("D. Author", "a,*"),
]
AFFILIATION = "Department of Biochemistry, Example University, Example City, Country"


def add_author_block(doc):
    """Author line, affiliation, and the two standard title-page footnotes."""
    ap = doc.add_paragraph()
    ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ap.paragraph_format.line_spacing = LINE_SPACING
    for i, (name, marks) in enumerate(PLACEHOLDER_AUTHORS):
        if i:
            sep = ", and " if i == len(PLACEHOLDER_AUTHORS) - 1 else ", "
            set_run(ap.add_run(sep))
        set_run(ap.add_run(name))
        set_run(ap.add_run(marks), superscript=True)

    fp = doc.add_paragraph()
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.paragraph_format.line_spacing = LINE_SPACING
    set_run(fp.add_run("a"), superscript=True)
    set_run(fp.add_run(f" {AFFILIATION}"))

    p1 = doc.add_paragraph()
    p1.paragraph_format.line_spacing = LINE_SPACING
    set_run(p1.add_run("†"), superscript=True)
    set_run(p1.add_run(" These authors contributed equally to this work."))

    p2 = doc.add_paragraph()
    p2.paragraph_format.line_spacing = LINE_SPACING
    set_run(p2.add_run("*"), superscript=True)
    set_run(p2.add_run(" Corresponding author. E-mail: "))
    set_run(p2.add_run("[TO WRITE] address"), bold=True, color=TODO_COLOR)

    note = doc.add_paragraph()
    note.paragraph_format.line_spacing = LINE_SPACING
    set_run(note.add_run("[PLACEHOLDER] Replace the names and keep the markers "
                         "(a affiliation, † co-first, * corresponding). Delete "
                         "the markers that do not apply."),
            italic=True, color=TODO_COLOR)


def add_caption_templates(doc):
    """Default caption templates for every display-item type.

    Listed after the references, which is where the target journals want the
    figure captions. 'X' is a deliberate non-number so these can never collide
    with (or be mistaken for) the real numbered captions wired to the result
    units in section 3.
    """
    doc.add_heading("Figure, table, and scheme captions", level=1)
    add_body(doc,
             "Caption convention: the "
             "label is bold, the remainder plain, in the same 12 pt Arial. "
             "Captions carry no citations. Replace X with the number and "
             "delete any template that does not apply.",
             italic=True)
    add_caption(doc, "Fig. X.",
                "[TO WRITE] One sentence stating what the figure shows. Define "
                "every symbol and abbreviation. State n and what the error "
                "bars represent.")
    add_caption(doc, "Table X.",
                "[TO WRITE] Table title in sentence case. Units belong in the "
                "column headers, not in the cells. Conditions go in a footnote "
                "under the table.")
    add_caption(doc, "Scheme X.",
                "[TO WRITE] Reaction scheme caption. Name each enzyme and "
                "cofactor at its arrow. Species names and origin prefixes are "
                "italic.")


def build_docx(inventory, ptype, title, evidence=None, prose=None):
    doc = setup_document()
    banner = doc.add_paragraph() if prose is not None else None
    units, unattached = ([], [])
    if ptype != "review":
        units, unattached = infer_result_units(inventory, evidence)

    # ---- title block -------------------------------------------------------
    tp = doc.add_paragraph()
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tp.paragraph_format.line_spacing = LINE_SPACING
    set_run(tp.add_run(title or "[TO WRITE] Title"), size=H1_PT, bold=True,
            color=None if title else TODO_COLOR)

    add_author_block(doc)
    doc.add_page_break()

    # ---- Abstract ----------------------------------------------------------
    doc.add_heading("Abstract", level=1)
    abstract = prose.take("abstract") if prose else None
    if abstract:
        add_section_prose(doc, abstract)
    else:
        add_todo(doc, "One paragraph. Context, gap, what was done, the headline result "
                      "with a number, and why it matters. No citations in the abstract.")
    kp = doc.add_paragraph()
    kp.paragraph_format.line_spacing = LINE_SPACING
    set_run(kp.add_run("Keywords: "), bold=True)
    set_run(kp.add_run("[TO WRITE] 4–6 keywords"), color=TODO_COLOR)

    if ptype == "review":
        _review_body(doc, prose)
    else:
        _research_body(doc, units, unattached, prose)

    doc.add_heading("References", level=1)
    add_todo(doc, "Insert via EndNote. Paragraph style 'EndNote Bibliography'.")

    add_caption_templates(doc)
    if prose is not None:
        left = prose.unplaced()
        if left:
            raise prose_source.Refused(2, [
                f"BLIND: no place in the {ptype} layout for drafted section(s): "
                + ", ".join(left) + " (known: " + ", ".join(
                    s for group in RESEARCH_SLUGS.values() for s in group) + ")"])
        _fill_banner(doc, banner, prose)
        mark_scaffold(doc)
    return doc, units, unattached


def mark_scaffold(doc):
    """Give every non-empty paragraph that is neither drafted prose nor a heading the scaffold
    style (prose_source.scaffold_style(), based on Normal, so nothing on the page changes):
    the banner, title, author block, keyword line, skeleton slots and caption templates. The
    run judge (dictate_judge J2) judges the drafted text and skips exactly these."""
    name = prose_source.scaffold_style()
    styles = doc.styles
    if name not in [s.name for s in styles]:
        st = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        st.base_style = styles["Normal"]
    prose = getattr(doc, "_dictate_prose", [])
    for el in doc.element.body.iter(qn("w:p")):
        if any(el is x for x in prose):
            continue
        para = Paragraph(el, doc._body)
        if not para.text.strip() or para.style.name.startswith("Heading"):
            continue
        para.style = styles[name]


# Section slugs of a dictate run that fill each part of the research layout
# (manuscript-pipeline `dictate_packet.SECTION_SLOTS` names the Results ones).
RESEARCH_SLUGS = {
    "abstract": ("abstract",),
    "introduction": ("introduction",),
    "experimental": ("experimental_section", "materials_and_methods", "methods"),
    "results": ("results_and_discussion", "results"),
    "discussion": ("discussion",),
    "conclusions": ("conclusions", "conclusion"),
}


def _fill_banner(doc, banner, prose):
    """DRAFT banner while anything is open. It names counts and carries no hole token."""
    texts = [p.text for p in doc.paragraphs]
    n_open = sum(prose.holes.values())
    n_slots = prose_source.legacy_hole_count(texts)
    if not n_open and not n_slots:
        banner._element.getparent().remove(banner._element)
        return
    banner.alignment = WD_ALIGN_PARAGRAPH.CENTER
    banner.paragraph_format.line_spacing = LINE_SPACING
    kinds = {}
    for (kind, _), n in sorted(prose.holes.items()):
        kinds[kind] = kinds.get(kind, 0) + n
    detail = " (" + ", ".join(f"{k} {n}" for k, n in kinds.items()) + ")" if kinds else ""
    set_run(banner.add_run(
        f"DRAFT. Not for submission. {n_open} open hole(s) in the drafted text{detail}; "
        f"{n_slots} slot(s) of the skeleton not written yet. Red text is not final."),
        bold=True, color=TODO_COLOR)


def _research_body(doc, units, unattached, prose=None):
    take = prose.take if prose else (lambda *slugs: None)
    # ---- 1. Introduction ---------------------------------------------------
    doc.add_heading("1. Introduction", level=1)
    drafted = take(*RESEARCH_SLUGS["introduction"])
    if drafted:
        add_section_prose(doc, drafted)
    else:
        _introduction_moves(doc)

    # ---- 2. Experimental section ------------------------------------------
    doc.add_heading("2. Experimental section", level=1)
    drafted = take(*RESEARCH_SLUGS["experimental"])
    if drafted:
        add_section_prose(doc, drafted, number="2")
    else:
        _experimental_slots(doc)

    # ---- 3. Results and discussion ----------------------------------------
    doc.add_heading("3. Results and discussion", level=1)
    drafted = take(*RESEARCH_SLUGS["results"])
    discussion = take(*RESEARCH_SLUGS["discussion"])
    if drafted or discussion:
        add_section_prose(doc, (drafted or []) + (discussion or []))
    else:
        _results_slots(doc, units, unattached)

    # ---- 4. Conclusions ----------------------------------------------------
    doc.add_heading("4. Conclusions", level=1)
    drafted = take(*RESEARCH_SLUGS["conclusions"])
    if drafted:
        add_section_prose(doc, drafted)
    else:
        add_todo(doc, "No new data. Restate the central claim, its quantitative support, "
                      "the limits, and one concrete next step. Must agree with Introduction Move 4.")


def _introduction_moves(doc):
    moves = [
        ("Move 1 — context",
         "Why this product/field matters. Keep it short; the gap deserves more space."),
        ("Move 2 — prior work",
         "What has been done, grouped by approach. Each group is set up to be cut "
         "by the next move."),
        ("Move 3 — gap  ← the densest move; budget it",
         "What is missing. State prior work, cut it with a limitation, state the "
         "next body, cut again — the gap RECURS, it is not one closing sentence. "
         "Cue phrases: 'However,' · 'has been well established, …however' · "
         "'bottleneck' · 'constrained by' · 'unresolved'."),
        ("Move 4 — this work",
         "What this paper does, and the significance. This sentence must match the "
         "Conclusions."),
    ]
    for name, guide in moves:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = LINE_SPACING
        set_run(p.add_run(f"{name}. "), bold=True, color=TODO_COLOR)
        set_run(p.add_run(guide), italic=True, color=TODO_COLOR)



def _experimental_slots(doc):
    for sub, guide in [
        ("2.1 Materials", "Reagents, strains, feedstock, suppliers."),
        ("2.2 Strains, plasmids and cloning",
         "Cloning, primers, vectors. Cite the primer table."),
        ("2.3 Enzyme preparation",
         "Culture, induction, harvest, purification or whole-cell preparation, storage."),
        ("2.4 Reaction conditions and optimization",
         "Buffer, pH, temperature, loading, time. Model/optimizer if used."),
        ("2.5 Sample or substrate preparation", "Pretreatment. Delete if not applicable."),
        ("2.6 Cost analysis", "Only if the paper makes a cost claim; else delete."),
        ("2.7 Analytical methods",
         "HPLC/GC conditions, column, detector, standards. Keep this subsection "
         "LAST in Methods; statistics go after it."),
    ]:
        doc.add_heading(sub, level=2)
        add_todo(doc, guide)



def _results_slots(doc, units, unattached):
    add_body(doc,
             "Results and Discussion are merged in this layout "
             "(no standalone Discussion heading). "
             "Interpret each result where it is presented: state the finding, compare "
             "with literature (agreements first, then discrepancies), give the "
             "mechanism, then the limitation.",
             italic=True)

    if units:
        for i, u in enumerate(units, 1):
            claim = u.get("claim")
            head = f"3.{i} {claim}" if claim else f"3.{i} [TO WRITE] claim for {u['label']}"
            doc.add_heading(head, level=2)
            ev = ", ".join(os.path.basename(f) for f in u["files"]) or "none traced"
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = LINE_SPACING
            set_run(p.add_run("Evidence wired: "), bold=True, color=TODO_COLOR)
            set_run(p.add_run(ev), italic=True, color=TODO_COLOR)
            if not claim:
                add_todo(doc, f"What does {u['label']} show? Write it as a VERB PHRASE "
                              f"asserting a claim, not a label. "
                              f"Good: 'The coupled system retains conversion while "
                              f"lowering cost'. Bad: 'HPLC results'.")
            add_todo(doc, "Then: interpretation → literature comparison → mechanism → limitation.")
            # Caption number comes from the UNIT's own label, never the loop index.
            # Using `i` renumbered "Figure 2" as "Fig. 1." whenever the figures did
            # not happen to start at 1 — caught by eye, not by the tests.
            lab = u["label"]
            if lab.startswith("Figure "):
                cap_label = f"Fig. {lab.split(' ', 1)[1]}."
            elif lab.startswith("Table "):
                cap_label = f"Table {lab.split(' ', 1)[1]}."
            else:
                cap_label = f"Fig. {i}."
            add_caption(doc, cap_label, "[TO WRITE] caption. Label bold, rest plain; "
                                        "define every symbol and state n and error bars.")
    else:
        add_todo(doc, "No result units detected from the supplied material. "
                      "Provide figures (Fig1_*.png) or slides before drafting this section.")

    if unattached:
        add_todo(doc, "Unattached evidence not tied to any figure: "
                      + ", ".join(x["name"] for x in unattached[:8])
                      + (f" (+{len(unattached)-8})" if len(unattached) > 8 else "")
                      + ". Decide whether each backs an existing figure or needs its own.")

    add_body(doc, "Ordering rule for Results sections: "
                  "capability → reality → scale → economics. "
                  "Establish the parts work, then run on the real substrate, then scale, "
                  "then cost it.", italic=True)


REVIEW_FIXED = ("abstract", "introduction", "outlook", "conclusions", "conclusion")


def _review_body(doc, prose=None):
    take = prose.take if prose else (lambda *slugs: None)
    doc.add_heading("1. Introduction", level=1)
    drafted = take("introduction")
    if drafted:
        add_section_prose(doc, drafted)
    else:
        add_todo(doc, "Context → existing reviews → what they do not cover → the scope "
                      "of THIS review and its selection criteria.")
    # A review drafts by thematic section: every other drafted slug is one, in slug order.
    themes = [s for s in (prose.unplaced() if prose else []) if s not in REVIEW_FIXED]
    n = 2
    if themes:
        for slug in themes:
            doc.add_heading(f"{n}. {slug_title(slug)}", level=1)
            add_section_prose(doc, take(slug))
            n += 1
    else:
        for h, g in [
            ("[TO WRITE] Methods / strategy landscape",
             "Thematic organization of the approaches, not an experimental section."),
            ("[TO WRITE] Target-by-target assessment",
             "Critical assessment against explicit, stated criteria."),
        ]:
            doc.add_heading(f"{n}. {h}", level=1)
            add_todo(doc, g)
            n += 1
    doc.add_heading(f"{n}. Outlook", level=1)
    drafted = take("outlook")
    if drafted:
        add_section_prose(doc, drafted)
    else:
        for i, (sub, g) in enumerate([
            ("Cost structure and economic considerations", "What drives cost."),
            ("Implementation strategies for scale-up", "What would have to be true."),
            ("Research gaps and milestones", "Specific, checkable milestones."),
        ], 1):
            doc.add_heading(f"{n}.{i} {sub}", level=2)
            add_todo(doc, g)
    doc.add_heading(f"{n + 1}. Conclusion", level=1)
    drafted = take("conclusions", "conclusion")
    if drafted:
        add_section_prose(doc, drafted)
    else:
        add_todo(doc, "The review's own position, not a summary of the sections.")


# ---- --prose: render to a temp file, read it back, then move it into place ---
def next_draft_path(run_dir):
    side = "|".join(prose_source.SEPARATE)
    nums = [int(m.group(1)) for f in os.listdir(run_dir)
            for m in [re.fullmatch(rf"(?:draft|{side})_v(\d+)\.(?:docx|md)", f)] if m]
    return os.path.join(run_dir, f"draft_v{max(nums, default=0) + 1:03d}.docx")


def side_path(out, slug):
    """Where a separate section goes: beside the docx, never named draft_v* (the judge reads
    the newest draft_v* as the manuscript)."""
    base = os.path.splitext(out)[0]
    m = re.fullmatch(r"(.*?)draft_v(\d+)", base, re.S)
    return f"{m.group(1)}{slug}_v{m.group(2)}.md" if m else f"{base}_{slug}.md"


def side_text(slug, paragraphs):
    """Markdown of a separate section: title, a DRAFT line while holes are open, the text."""
    n_open = sum(prose_source.canonical_holes(paragraphs).values())
    out = [f"# {prose_source.SEPARATE[slug]}", ""]
    if n_open:
        out += [f"DRAFT. Not for submission. {n_open} open hole(s) in this text.", ""]
    for text in paragraphs:
        out += [f"- {text}" if slug == "highlights" else text, ""]
    return "\n".join(out)


def read_back_side(path, slug, prose, name=None):
    """Problems found by re-reading one separate file against its slices."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    name = name or os.path.basename(path)
    problems = []
    want = prose.separate_holes[slug]
    on_page = prose_source.canonical_holes(lines)
    if on_page != want:
        problems.append(f"HOLE-COUNT    {name} {sum(on_page.values())} vs "
                        f"state {sum(want.values())}")
    if any("{{N:" in ln for ln in lines):
        problems.append(f"TOKEN-LEFT    a `{{{{N:` token reached {name}")
    page = {_norm(re.sub(r"^- ", "", ln)) for ln in lines}
    for i, text in enumerate(prose.separate[slug], 1):
        if _norm(text) not in page:
            problems.append(f"PARAGRAPH     sections/{slug} paragraph {i} is not in {name}")
    return problems


def _norm(text):
    return re.sub(r"\s+", " ", text).strip()


def _preflight(path):
    """Structural check of the written docx: it reopens as a zip and python-docx and
    carries the members Word needs. Returns (verdict, detail)."""
    import zipfile
    need = ("[Content_Types].xml", "word/document.xml", "word/styles.xml", "_rels/.rels")
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            names = set(z.namelist())
        missing = [n for n in need if n not in names]
        if bad or missing:
            return "FAIL", f"bad member {bad}; missing {missing}"
        Document(path)
    except Exception as exc:  # noqa: BLE001 - any failure to reopen is a FAIL
        return "FAIL", f"{type(exc).__name__}: {exc}"
    return "PASS", ""


def read_back(path, prose):
    """Problems found by re-reading the rendered file (empty = it is what the state says)."""
    lines = prose_source.docx_lines(path)
    problems = []
    on_page = prose_source.canonical_holes(lines)
    if on_page != prose.holes:
        diff = sorted((on_page - prose.holes) + (prose.holes - on_page))
        problems.append(f"HOLE-COUNT    docx {sum(on_page.values())} vs state "
                        f"{sum(prose.holes.values())}: "
                        + ", ".join(f"{k}:{i}" for k, i in diff))
    if any("{{N:" in ln for ln in lines):
        problems.append("TOKEN-LEFT    a `{{N:` token reached the page")
    page = {_norm(ln) for ln in lines}
    as_prose = {_norm(ln) for ln in prose_source.docx_prose_lines(path)}
    for slug, paragraphs in prose.sections.items():
        for i, text in enumerate(paragraphs, 1):
            if _norm(text) not in page:
                problems.append(f"PARAGRAPH     sections/{slug} paragraph {i} is not in the docx")
            elif _norm(text) not in as_prose:
                problems.append(f"SCAFFOLDED    sections/{slug} paragraph {i} carries the scaffold "
                                "style, so the run judge would not read it")
    for slug, head in heading_lines(prose):
        if _norm(head) not in page:
            problems.append(f"HEADING       sections/{slug} heading {head!r} is not in the docx")
    return problems, lines


def render_prose(args, inventory, evidence):
    out = args.out or next_draft_path(args.prose)
    if os.path.exists(out):
        print(f"refusing to overwrite existing file: {out}", file=sys.stderr)
        return 2
    try:
        prose = prose_source.load(args.prose)
        doc, _, _ = build_docx(inventory, args.type, args.title, evidence, prose)
    except prose_source.Refused as exc:
        print("render_docx --prose: REFUSED, nothing written")
        for line in exc.lines:
            print(f"  {line}")
        return exc.rc
    sides = {slug: side_path(out, slug) for slug in prose.separate}
    taken = [p for p in sides.values() if os.path.exists(p)]
    if taken:
        print(f"refusing to overwrite existing file: {taken[0]}", file=sys.stderr)
        return 2
    folder = os.path.dirname(os.path.abspath(out))
    fd, tmp = tempfile.mkstemp(prefix=".render_", suffix=".docx", dir=folder)
    os.close(fd)
    tmps = {}
    try:
        doc.save(tmp)
        try:
            problems, lines = read_back(tmp, prose)
        except prose_source.Refused as exc:
            print("render_docx --prose: " + exc.lines[0])
            return exc.rc
        for slug in sides:
            fd, tmps[slug] = tempfile.mkstemp(prefix=".render_", suffix=".md", dir=folder)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(side_text(slug, prose.separate[slug]))
            problems += read_back_side(tmps[slug], slug, prose, os.path.basename(sides[slug]))
        verdict, detail = _preflight(tmp)
        if verdict == "FAIL":
            problems.append("PREFLIGHT     " + detail.strip().replace("\n", " | "))
        if problems:
            print("render_docx --prose: the rendered file is not what the state says, "
                  "nothing written")
            for line in problems:
                print(f"  {line}")
            return 1
        md5 = hashlib.md5(open(tmp, "rb").read()).hexdigest()
        for slug, t in tmps.items():
            os.replace(t, sides[slug])
        os.replace(tmp, out)
    finally:
        for t in [tmp, *tmps.values()]:
            if os.path.exists(t):
                os.unlink(t)
    for slug, path in sides.items():
        n_side = sum(prose.separate_holes[slug].values())
        print(f"{slug} -> {path}  ({len(prose.separate[slug])} paragraph(s), "
              f"{n_side} hole(s) read back)")
    n_open = sum(prose.holes.values())
    n_slots = prose_source.legacy_hole_count(lines)
    print(f"docx -> {out}")
    print(f"  prose: {prose.n_slices} slice(s) in {len(prose.sections)} section(s): "
          + ", ".join(sorted(prose.sections)))
    n_page = sum(prose_source.canonical_holes(lines).values())
    print(f"  holes: {n_open} in the drafted slices, {n_page} read back from the docx; "
          f"{n_slots} skeleton slot(s) not written yet")
    print(f"  preflight: {verdict}" + (f" ({detail})" if verdict == "UNCHECKED" else ""))
    print(f"  md5: {md5}")
    print("  status: " + ("DRAFT (banner on page 1)" if n_open or n_slots else "no open hole"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory")
    ap.add_argument("--prose", metavar="RUN_DIR",
                    help="place the gated paragraphs of a dictate run")
    ap.add_argument("--evidence")
    ap.add_argument("--type", default="research", choices=["research", "review"])
    ap.add_argument("--title")
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    if not args.prose and not (args.inventory and args.out):
        ap.error("--inventory and --out are required (or give --prose <run_dir>)")
    inventory = json.load(open(args.inventory, encoding="utf-8")) if args.inventory else {}
    evidence = json.load(open(args.evidence, encoding="utf-8")) if args.evidence else None

    if args.prose:
        return render_prose(args, inventory, evidence)

    if os.path.exists(args.out):
        print(f"refusing to overwrite existing file: {args.out}", file=sys.stderr)
        sys.exit(2)

    doc, units, unattached = build_docx(inventory, args.type, args.title, evidence)
    doc.save(args.out)

    n_open = sum(1 for u in units if not u.get("claim"))
    print(f"docx -> {args.out}")
    print(f"  format: {BODY_FONT} {BODY_PT}pt, line spacing {LINE_SPACING}, "
          f"A4 {PAGE_W_CM}x{PAGE_H_CM}cm (see references/submission_format.md)")
    print(f"  result units: {len(units)} (open claims: {n_open}); "
          f"unattached evidence: {len(unattached)}")
    print("  every [TO WRITE] marker is an unanswered question, not a draft sentence")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
