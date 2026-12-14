"""Filename semantics: labels.py is the single owner of what a filename means."""
import os
import re
import sys
from pathlib import Path

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

import labels  # noqa: E402


def test_float_label_joins_digits():
    cases = [
        ("Fig1_conversion.png", "Figure 1"),
        ("Fig2_yield_vs_time.png", "Figure 2"),
        ("fig10_summary.svg", "Figure 10"),
        ("Figure_3_panel.pdf", "Figure 3"),
        ("Figure 4. final.png", "Figure 4"),
        ("scheme1_pathway.png", "Figure 1"),
        ("Fig.5_kinetics.png", "Figure 5"),
        ("FigS1_supplementary.png", "Figure S1"),
        ("Table2_strains.csv", "Table 2"),
        ("TableS3_params.xlsx", "Table S3"),
        ("tab1.csv", "Table 1"),
    ]
    for name, want in cases:
        assert labels.float_label(name) == want, name


def test_no_false_labels():
    for name in ["conversion_plot.png", "rawdata_hplc.csv", "REFERENCES.md",
                 "configure2.png", "prefigured_x.png", "draft_main.docx"]:
        assert labels.float_label(name) is None, name


def test_pdf_literature_vs_figure():
    for name in ["Smith_1989_Journal_Topic.pdf", "Jones_Brown_2008_Journal_Method.pdf",
                 "Park_2011_Journal.pdf", "downloaded_paper.pdf",
                 "10.1038_s41586-020-1234-5.pdf"]:
        assert labels.classify_role(name) == "literature", name
    for name in ["Fig2_yield.pdf", "Figure_3_panel.pdf", "scheme1_pathway.pdf"]:
        assert labels.classify_role(name) == "figure", name


def test_extension_roles():
    for name, want in [
        ("rawdata_hplc.csv", "rawdata"), ("kinetics.xlsx", "rawdata"),
        ("Fig1.png", "figure"), ("panel.svg", "figure"),
        ("talk.pptx", "slides"), ("lib_export.ris", "references"),
        ("refs.bib", "references"), ("draft.docx", "document"),
        ("NOTES.md", "document"), ("fit.py", "code"), ("weird.xyz", "other"),
    ]:
        assert labels.classify_role(name) == want, name


def test_has_refs_stems():
    pat = dict(labels.CONTENT_HINTS)["has_refs"]
    for name in ["REFERENCES.md", "references.docx", "lib_refs_import.ris",
                 "refs.bib", "ref_list.md", "my_refs.txt"]:
        assert re.search(pat, name.lower()), name
    for name in ["preferences.json", "results.docx", "MANIFEST.md", "brief.docx"]:
        assert not re.search(pat, name.lower()), name


def test_hints_do_not_crosstalk():
    got = set(labels.content_hints("Review_Full_Draft_v2.docx"))
    assert "is_review" in got and "has_draft" in got and "has_refs" not in got
    got2 = set(labels.content_hints("Main_v2_SI.docx"))
    assert "has_si" in got2 and "has_draft" in got2


def test_single_owner_invariant():
    """No other script defines a filename regex (a test that cannot fail is worse than
    none: the whole re.compile call is scanned with balanced parentheses)."""
    banned = re.compile(r"fig(?:ure)?|scheme|tab(?:le)?|refs?|references?", re.I)
    offenders = []
    for script in sorted(Path(SCRIPTS).glob("*.py")):
        if script.name == "labels.py":
            continue
        src = script.read_text(encoding="utf-8")
        for m in re.finditer(r"re\.compile\(", src):
            depth, i = 0, m.end() - 1
            while i < len(src):
                if src[i] == "(":
                    depth += 1
                elif src[i] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            if banned.search(src[m.start():i + 1]):
                offenders.append(f"{script.name}:{src[:m.start()].count(chr(10)) + 1}")
    assert not offenders, offenders
