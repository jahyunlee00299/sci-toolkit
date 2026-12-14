# lang-gate: skip-file  (test decks carry no notes on purpose; only the L7 empty-band rule is asserted)
"""qc_layout L7: a body slide whose content stops far above the footer leaves its lower part empty (several slides of a finished deck can look empty or badly laid out)."""
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import qc_layout  # noqa: E402
from deck_builder import Deck  # noqa: E402


def _l7(deck, tmp_path):
    out = tmp_path / "d.pptx"
    deck.save(str(out))
    return [f for f in qc_layout.check_layout(Presentation(str(out))) if f.rule == "L7.empty_band"]


def _png(tmp_path, w, h, name="f.png"):
    p = tmp_path / name
    Image.new("RGB", (w, h), "white").save(p)
    return str(p)


def _title(d):
    d.title_slide(title="A title", citation="Au et al. 2026", journal_line="J. 2026", presenter="P", date="2026-10-11")


def test_a_short_text_slide_is_flagged_with_where_the_content_ends(tmp_path):
    d = Deck()
    _title(d)
    s = d.content_slide("Why this paper")
    d.bullets(s, ["One short point", "Another short point"], role="body")
    fs = _l7(d, tmp_path)
    assert [f.slide for f in fs] == [2] and "content ends at" in fs[0].message and fs[0].severity == "WARNING"


def test_a_wide_figure_that_cannot_fill_the_height_is_flagged_and_a_tall_one_is_not(tmp_path):
    d = Deck()
    _title(d)
    d.figure_slide("Wide", "", [], _png(tmp_path, 2400, 500), "Fig. 1 | wide strip")
    d.figure_slide("Normal", "", ["a", "b"], _png(tmp_path, 1600, 900, "g.png"), "Fig. 2 | normal")
    fs = _l7(d, tmp_path)
    assert [f.slide for f in fs] == [2]


def test_title_closing_references_and_hidden_appendix_are_never_flagged(tmp_path):
    d = Deck()
    _title(d)
    d.references_slide(["Au A. et al. Something. J. 2026, 1, 1."])
    ap = d.appendix_slide("Appendix: Questions", hidden=True)
    d.bullets(ap, ["One question"], role="body")
    d.closing_slide()
    assert _l7(d, tmp_path) == []


def test_a_layout_that_fills_the_slide_is_not_flagged(tmp_path):
    d = Deck()
    _title(d)
    d.layout("highlight_chips", title="Why this paper", claims=[
        {"chip": "Gap", "text": "Two routes are presented as separate"}, {"chip": "Idea", "text": "Combine them"},
        {"chip": "Claim", "text": "New reactivity"}])
    assert _l7(d, tmp_path) == []


def test_the_rule_can_be_switched_off_with_the_rules_argument(tmp_path):
    d = Deck()
    _title(d)
    s = d.content_slide("Short")
    d.bullets(s, ["x"], role="body")
    out = tmp_path / "d.pptx"
    d.save(str(out))
    prs = Presentation(str(out))
    assert not [f for f in qc_layout.check_layout(prs, rules=("L1", "L2", "L3", "L4", "L5", "L6")) if f.rule == "L7.empty_band"]
