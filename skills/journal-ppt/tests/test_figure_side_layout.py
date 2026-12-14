import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from deck_builder import Deck  # noqa: E402


def _png(tmp_path, w, h, name):
    p = tmp_path / name
    Image.new("RGB", (w, h), "white").save(p)
    return str(p)


def _pic_and_text_boxes(slide):
    pics = [s for s in slide.shapes if s.shape_type == 13]
    texts = [s for s in slide.shapes if s.has_text_frame and "•" in s.text_frame.text]
    return pics, texts


def test_square_figure_uses_side_column(tmp_path):
    deck = Deck()
    fig = _png(tmp_path, 900, 1000, "sq.png")
    s = deck.figure_slide("Result with a near-square figure", "", ["First point.", "Second point."],
                          fig, "Fig. 2 | Caption.\nAuthor et al. 2024")
    pics, texts = _pic_and_text_boxes(s)
    assert len(pics) == 1 and len(texts) == 1
    share = pics[0].height / deck.prs.slide_height
    assert share >= 0.55, share
    assert texts[0].left >= pics[0].left + pics[0].width      # column sits right of the figure
    assert texts[0].left + texts[0].width <= deck.prs.slide_width


def test_wide_figure_stays_stacked(tmp_path):
    deck = Deck()
    fig = _png(tmp_path, 2000, 700, "wide.png")
    s = deck.figure_slide("Result with a wide figure", "", ["First point.", "Second point."],
                          fig, "Fig. 1 | Caption.\nAuthor et al. 2024")
    pics, texts = _pic_and_text_boxes(s)
    assert texts[0].top + texts[0].height <= pics[0].top + 1   # bullets above the figure


def test_no_key_points_unchanged(tmp_path):
    deck = Deck()
    fig = _png(tmp_path, 900, 1000, "sq2.png")
    s = deck.figure_slide("Figure only", "", [], fig, "Fig. 2 | Caption.\nAuthor et al. 2024")
    pics, _ = _pic_and_text_boxes(s)
    assert pics[0].height / deck.prs.slide_height > 0.65


def test_superscripts_reach_slide_text(tmp_path):
    deck = Deck()
    s = deck.content_slide("CO2 to formate")
    deck.bullets(s, ["Yield 1.50 mmol h-1 at 200 mA cm-2"], role="body")
    text = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
    assert "mmol h⁻¹" in text and "cm⁻²" in text
