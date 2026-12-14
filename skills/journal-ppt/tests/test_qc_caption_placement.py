# lang-gate: skip-file  (test decks carry no notes on purpose; only QC-21 is asserted)
"""QC-21: paper caption placed in Deck.figure_slide(subtitle=...) with a source-only caption box."""
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import qc_deck  # noqa: E402
from deck_builder import Deck  # noqa: E402

SOURCE = "Author et al. 2024, Fig. 2"
CAPTION = "Fig. 2 | Yield versus applied potential."


def _build(tmp_path, subtitle, caption_text, theme="navy_lab"):
    png = tmp_path / "fig.png"
    Image.new("RGB", (1600, 900), "white").save(png)
    d = Deck(theme=theme)
    d.figure_slide("Selectivity peaks at moderate potential", subtitle, [], str(png), caption_text)
    out = tmp_path / f"{theme}.pptx"
    d.save(str(out))
    return str(out)


def _qc21(path):
    rep = qc_deck.qc_deck(path, language=False, prose=False, layout=False)
    return [w for w in rep.warning if "paper caption placed in the subtitle" in w]


def test_bad_pattern_warns(tmp_path):
    hits = _qc21(_build(tmp_path, CAPTION, SOURCE))
    assert len(hits) == 1 and hits[0].startswith("Slide 1:")


@pytest.mark.parametrize("label", ["Fig. 2: Yield versus temperature.", "Figure 2. Yield versus temperature."])
def test_other_label_forms_warn(tmp_path, label):
    assert len(_qc21(_build(tmp_path, label, SOURCE))) == 1


def test_good_pattern_does_not_warn(tmp_path):
    good = _build(tmp_path, "Selectivity peaks at moderate potential",
                  "Fig. 2 | Yield versus applied potential.\n" + SOURCE)
    assert _qc21(good) == []


def test_label_in_subtitle_with_full_caption_below_does_not_warn(tmp_path):
    assert _qc21(_build(tmp_path, CAPTION, CAPTION + "\n" + SOURCE)) == []


def test_empty_subtitle_and_source_only_does_not_warn(tmp_path):
    assert _qc21(_build(tmp_path, "", SOURCE)) == []
