# Journal/Research PPT Style Spec (implementable, closed-list)

A single mechanical spec a python-pptx builder can follow without eyeballing.
Canvas: 13.333in x 7.5in (widescreen 16:9), Arial throughout.

---

## 1. Scope and conflict rulings

Where two reasonable conventions disagree, this spec picks one and states why:

- **Colors**: the navy/orange palette in section 5 (#1A355E / #E86A1A / #333333 / #2E5E9B) is the only default palette; generic blue "template" palettes are not used.
- **Body font size**: two distinct roles, not one number. Text-only slides (Background, Discussion, Strengths/Limitations, Questions) use **16 pt** bullets; figure-adjacent sidebar/key-point bullets use **14 pt**, because every extra point of height beside a figure is taken from the figure.
- **Line spacing**: body, `sidebar_bullet` and `presenter` text use **2.0**; titles, footer, caption and table cells stay 1.0; references 1.15. Autofit is always disabled (section 3).
- **Nomenclature**: slide text follows `academic-term-rules`; that skill governs content, this spec governs layout and type scale.
- **Figure style vs slide style**: a matplotlib figure style (for example 11/10/9 pt lettering at 6.5 in print width) governs the images pasted into slides, not slide text; do not reuse those point sizes for slide body text.
- **Generic presentation guidance** (unusual font pairings, "no accent lines under titles") does not apply: journal-club decks are a specialized deliverable (Arial only; the header bar is an intentional accent element).
- **Required slide types**: the reactions slide, the prior-work-as-figure slide and block-crop figure extraction are provided as `Deck.reactions_slide()`, `Deck.prior_work_slide()` and `scripts/extract_figures.py` (section 11).

---

## 2. Type scale — CLOSED LIST (7 sizes total)

No font size outside this list may appear on a slide (footer/slide-number excepted only insofar as they use the Footer role already in this list).

| pt | Role | Bold | Color role |
|----|------|------|------------|
| **26** | Slide title (header bar text, all content/figure slides) | Yes | White on header bg |
| **30** | Title-slide main title only (no header bar on title slide) | Yes | Header-bg color, on white |
| **18** | Section subtitle / TOC section text / stat number | Yes (subtitle), No (stat number 20 — see note) | Accent or body |
| **16** | Body bullets — text-only slides (Background, Discussion, Strengths/Limitations, Questions) | No | Body text |
| **14** | Figure-slide sidebar/key-point bullets, figure-slide subtitle (bold+italic), journal citation line on title slide | No (bullets), Yes+italic (subtitle) | Body text / Subtitle color |
| **12** | Table cell text, table header text (bold), slide-condition/annotation text | Table header = bold | Body text (cell), white (header) |
| **11** | References-slide entries, presenter/date on title slide | No | Body text |
| **9.5** | Figure captions (italic) | No (bold only on the "et al." source line) | Caption color |
| **9** | Footer text (page number, "Author et al., Journal Year") | No | Caption color |

**[CHOSEN] Collapsing to a strict 6-8 total**: the list above has 9 distinct values (30, 26, 18, 16, 14, 12, 11, 9.5, 9); each has a named, non-overlapping role, so no further merge is forced. If a stricter budget is required, merge 11 pt (references) into 12 pt (table cell). Do not merge 9 and 9.5 (caption vs footer must stay visually distinct) or 14 and 16 (different roles, not the same role measured twice).

**11th, theme-conditional size: 54 pt** (`stat_big`, bold, one large number per slide via `Deck.stat_slide()`) — allowed ONLY in the `mono_one` theme (§10); every other theme and `qc_deck.py` reject it. This is the single addition made for the theme work.

Stat-number tiles (used in figure-first layouts for "85% yield" style call-outs): **20pt bold**, not in the base 9 — flagged as a **10th, conditional** size used only when a research-mode slide has a KPI tile (journal mode has no such element). Add to the QC allow-list as `{20}` only for research-mode decks.

---

## 3. Line spacing — CLOSED LIST

python-pptx `paragraph.line_spacing` accepts a float multiplier directly — no unit conversion needed, unlike font size.

| Role | `paragraph.line_spacing` | Rationale |
|------|---------------------------|-----------|
| Body bullets (any bullet list, 16pt or 14pt) | **2.0** | readable at presentation distance; 1.5 is retired |
| General textbox, non-italic (`body`, `sidebar_bullet`, `presenter`) | **2.0** | same as body |
| Caption / italic / source-attribution text (9.5pt) | **1.0** | small italic text stays tight |
| References slide entries | **1.15** `[CHOSEN]` | Midpoint of the 1.0-1.2 range: denser than body, still readable for long reference entries. |
| Slide title (26/30pt, 1-2 lines in header bar) | **1.0** `[CHOSEN]` | Titles are single short strings; when one wraps to 2 lines, single spacing keeps the fixed-height header bar (Inches(1.1)) from being visually broken. |
| Table cells | **1.0** `[CHOSEN]` | Tables are dense grids; 2.0 spacing on 12 pt cell text would blow out row height across an 8-row table. |

**Line spacing is never a caller-chosen float — it is looked up from `LINE_SPACING[role]`
in `deck_builder.py` and never passed in by hand.** `Deck.add_textbox()`/`bullets()` accept an
explicit `line_spacing=` override only as an escape hatch (validated against
`ALLOWED_LINE_SPACING` before use); ordinary slide construction never sets it. This keeps the closed 3-value list from drifting on every deck the `Deck` class builds; a hand-written python-pptx deck that never went through `Deck` is caught by the QC gate instead. `qc_deck.py` QC-3 (line 210+) still asserts the closed set
independently, so a hand-written deck fed through QC gets caught even if it never touched
`Deck`.

**MANDATORY wiring** (do not skip): `disable_autofit(text_frame)` must run on every text frame *before* `set_line_spacing()` is applied, or PowerPoint silently ignores the spacing:

```python
def disable_autofit(text_frame):
    from pptx.oxml.ns import qn as _qn
    bodyPr = text_frame._txBody.find(_qn('a:bodyPr'))
    if bodyPr is not None:
        for child in bodyPr.findall(_qn('a:spAutoFit')):
            bodyPr.remove(child)
        for child in bodyPr.findall(_qn('a:normAutofit')):
            bodyPr.remove(child)
        from lxml import etree
        etree.SubElement(bodyPr, _qn('a:noAutofit'))

def set_line_spacing(paragraph, spacing):
    paragraph.line_spacing = spacing  # float multiplier; do NOT hand-write spcPct XML
```

---

## 4. Paragraph spacing (`space_after`) — CLOSED LIST

All values are `[CHOSEN]`, derived from a 8/12/20/32 px spacing scale mapped 1 px = 1 pt on a 960x540 px (72 px/in) canvas:

| Role | `space_after` | Basis |
|------|---------------|-------|
| Heading → first body line (title to first bullet) | **12pt** | The 20 px step scaled down for pptx's tighter vertical budget (header bar already reserves 1.1in) |
| Between bullets (same list) | **6pt** | The 12 px step halved — 2.0x line_spacing already provides most of the visual gap; adding the full 12pt double-counts |
| Between blocks (bullet list → next textbox/figure) | **16pt** | The 32 px step halved |
| Last paragraph in any text frame | **0pt** | Standard practice — trailing space_after on the final paragraph pushes box-bottom padding for no visual reason and is the single most common cause of "ends too low" in QC |
| Table row → row (cell-internal) | **0pt** | Row height is controlled by the table geometry, not paragraph spacing |
| Caption line → source-attribution line (multi-line caption) | **2pt** | Tight — these are visually one unit (caption block) |

---

## 5. Colors — resolved palette (RGB hex)

Palette: the default navy/orange scheme (see section 1).

| Role | Hex | RGBColor |
|------|-----|----------|
| Header bar background | `#1A355E` dark navy | `RGBColor(0x1A, 0x35, 0x5E)` |
| Accent (dividers, highlights, "Thank You" line) | `#E86A1A` orange | `RGBColor(0xE8, 0x6A, 0x1A)` |
| Body text | `#333333` dark gray | `RGBColor(0x33, 0x33, 0x33)` |
| Subtitle / figure-slide subtitle | `#2E5E9B` medium blue | `RGBColor(0x2E, 0x5E, 0x9B)` |
| Caption / footer text | `#666666` gray (**was `#888888`**: 3.54:1 on white, below WCAG AA 4.5:1; #666666 = 5.74:1) | `RGBColor(0x66, 0x66, 0x66)` |
| Highlight box fill (key findings) | `#DBE8F7` light blue | `RGBColor(0xDB, 0xE8, 0xF7)` |
| Warning box fill (limitations/caveats) | `#FDE8E8` light red | `RGBColor(0xFD, 0xE8, 0xE8)` |
| White (header text, title-slide bg accents) | `#FFFFFF` | `RGBColor(0xFF, 0xFF, 0xFF)` |
| Table header background | same as Header bar `#1A355E` | `RGBColor(0x1A, 0x35, 0x5E)` |
| Table header text | White | `RGBColor(0xFF, 0xFF, 0xFF)` |
| Table zebra-stripe alt row | light blue tint, `[CHOSEN]` reuse Highlight box `#DBE8F7` at reduced visual role | `RGBColor(0xDB, 0xE8, 0xF7)` |

Deprecated / do not use: `#1F4E79` (COLOR_PRIMARY), `#2E75B6` (COLOR_ACCENT), `#F2F7FC` (COLOR_LIGHT_BG), `#262626` (COLOR_TEXT_DARK), `#808080` (COLOR_GRAY) — a legacy blue scheme, superseded.

### Sanctioned derived colors `[ADDED]`

These are legitimate, deliberate design colors that the base 8-color list above does not name. Rather than leave the palette check either silently non-enforcing (never checking font colors) or permanently noisy (flagging real, intentional colors on every run), these three are named explicitly and the check stays CRITICAL-eligible for anything still outside the now-11-color set:

| Role | Hex | RGBColor | Why it exists |
|------|-----|----------|----------------|
| Header-bar subtitle text | `#C5D5EA` light blue-gray | `RGBColor(0xC5, 0xD5, 0xEA)` | Body text `#333333` would be near-invisible against the `#1A355E` navy header bar; needs a light tint for contrast. |
| Strengths heading (Strengths & Limitations slide) | `#2C6E3F` dark green | `RGBColor(0x2C, 0x6E, 0x3F)` | Paired with the existing `#DBE8F7` "key findings" box fill's positive-framing counterpart — Strengths heading uses a green that reads as affirmative, matching the two-column Strengths/Limitations layout already specified in the pipeline. |
| Limitations heading (Strengths & Limitations slide) | `#A53636` dark red | `RGBColor(0xA5, 0x36, 0x36)` | Paired with the existing `#FDE8E8` "warning" box fill — Limitations heading uses a red that reads as cautionary, consistent with the warning-box color already in the base palette. |

`ALLOWED_HEX` in `qc_deck.py` includes these 3 alongside the base 8. Naming them is a deliberate choice over weakening the check to WARNING-only for font colors: **naming the colors keeps the palette check strict** rather than permanently downgrading a real check to avoid documenting three legitimate colors.

---

## 6. Geometry

**Conversion factor:** a 960x540 px authoring canvas maps to 13.333x7.5 in at **72 px/in**, so 1 px = 1 pt of spacing; the web-standard 1 px = 0.75 pt (96 DPI) is not used. This factor applies to spacing and margins only; font sizes are given directly in pt (section 2).

| Parameter | Value |
|-----------|-------|
| Slide size | 13.333in x 7.5in (16:9 widescreen) |
| Header bar height (content/figure slides) | Inches(1.1) |
| Header bar margin-left / margin-top (title text inside bar) | Inches(0.4) / Inches(0.12) for the figure-slide template; plain content slides use 0.5" / 0.15" (distinguished by slide type, not merged into one number) |
| Body/content top edge (no figure) | Inches(1.4) from top |
| Figure-slide subtitle position | top Inches(1.15), height Inches(0.4) (was 0.5) |
| Figure-slide key-point start | top Inches(1.55), height Inches(1.7) for 3 one-line bullets (was 1.7 / 1.3; see §6.1) |
| Left/right margin | Inches(0.3) minimum from edge (both left and right) |
| Footer band | y = Inches(7.1) to Inches(7.4) (footer text at 7.1, nothing may cross into it) |
| **Y-coordinate nothing may cross** | **Inches(7.0)** — hard floor for any content shape (figure, textbox, table); footer zone begins at 7.2 (a figure must not extend below Y = 7.0; QC states it as no shape below slide height - 0.5 = 7.0) |
| Figure-area fraction — single figure | 55-65% of slide area |
| Figure-area fraction — full-width/multi-panel | 60-70% of slide (bottom band) |
| Figure-area fraction — two figures side-by-side | 50% each |
| Minimum figure width | >= 5.5in (right-side placement) or >= 9in (full-width) |
| Minimum figure height | >= 3.0in |
| Figure-to-text gap | >= 0.3in on all sides (overlap-prevention rule) |
| Caption box height | Inches(0.5) (was 0.75; `journal_print` 0.9), starting Inches(0.06) below figure bottom |

**Authors-slide geometry** (`Deck.authors_slide()` / `_logo_row()`): logo row
top = Inches(4.75), band height = Inches(1.2), each logo centered within a `slot_w * 0.82`
wide by `band_h` tall bounding box (constrain by whichever of width/height binds first,
preserving aspect ratio) so wordmarks with very different native aspect ratios (a 7:1 wide
company wordmark next to a near-square university crest) still align on one visual row
instead of the widest one shrinking to a sliver. Caption label per logo sits
Inches(0.16) below the band, `footer` role, center-aligned within that logo's slot.

---

## 7. Text-fit policy

1. **`disable_autofit()` is mandatory on every text frame** (see §3) — `MSO_AUTO_SIZE` is explicitly NOT the mechanism used for line-spacing correctness; PowerPoint's native autofit and this skill's manual line_spacing are mutually exclusive, and this spec always chooses manual.
2. `word_wrap = True` on every textbox .
3. **When to shrink vs. cut** — priority order (Figure-First layout):
   - First: reduce bullet count (max 3 for figure-sidebar slides, single line each)
   - Second: move detail to speaker notes (never delete content — relocate it)
   - Third (only if figure is self-explanatory): drop to caption-only, zero bullets
   - Font-size shrinking is **not** in the approved toolkit for body/bullet text — the type scale in §2 is closed; an agent must not invent a 13pt or 15pt to "make it fit." Only the caption/footer sizes (9-9.5pt) are treated as a fixed floor, never shrunk further (QC rule: zero fonts below 10 pt excluding footer; footer and caption are the sanctioned exceptions already inside the type scale).
4. **Overflow estimation before rendering** (English text, no CJK metrics needed): use PIL `ImageFont.getbbox` or a simple char-count heuristic — the operative per-slide word budget replaces a pixel estimator: **max 40-50 words per slide** (excluding title/caption), **max 6-8 bullets**, **each figure-sidebar bullet <= 1 line**. Treat "1 line" as ~45-55 characters at 14pt in a ~5.5in-wide sidebar (Inches(5.5) at 14pt Arial ~ 9-10 chars/inch) — if a bullet string exceeds ~50 characters, shorten it at write time rather than letting PowerPoint wrap it to 2 lines.
5. Picture minimum-size enforcement: every inserted picture >= 3in in at least one dimension; if smaller, scale up via `Inches(5) / max(shape.width, shape.height)` maintaining aspect ratio — never stretch non-uniformly. **Exception: attribution logos** (`Deck.authors_slide()`'s institution/company logo row) are a different content class from a results/scheme figure and are exempt from this floor — a 4-6-logo row at legible badge size (style_spec.md §Authors-slide geometry below) would blow past the slide width if each logo were forced to 3in. `Deck._logo_row()` marks every logo picture's `shape.name` as `"logo:<stem>"` and `qc_deck.py`'s QC-11 reads that marker to apply the exemption — never rename a logo picture shape away from that prefix, or QC-11 will (correctly) flag it as an undersized figure.

---

## 8. Nomenclature carried into slides (from `academic-term-rules` SKILL.md, filtered to slide-relevant rules)

- **Species names**: always italic — *Escherichia coli*, first mention full then *E. coli* thereafter. Never roman.
- **Gene names**: italic lowercase — *xylA*, *gldA*. **Protein/enzyme names**: roman, capitalized/all-caps — XylA, GDH (no italics).
- **Origin-prefix italics on engineered-enzyme labels**: only the 2-letter genus prefix is italic, the rest roman — *Ec*Adh, *Bs*Ldh, *Sc*Pgk (single mathtext/run block, not two separate runs — matches the matplotlib enzyme-label helper convention in `academic-term-rules` §20, kept consistent between figure and slide text). Do **not** italicize the whole token (`$Sc$Pgk` wrong) and do **not** bold the suffix.
- **D-/L- sugar stereodescriptors are roman, never italic** — D-glucose, L-arabinose (common confusion with the genus-prefix italic rule above; these are a different category).
- **Sub/superscripts**: NAD⁺, NADP⁺, H₂O₂, CO₂, Mg²⁺, Km (K subscript m, K itself italic), kcat (k subscript cat, k italic), Vmax (V subscript max, V italic). Never plain-text `NAD+`, `H2O2`, `Km`, `kcat`.
- **Units**: always a space between number and unit — 5 μM not 5uM, 30 °C not 30°C (space before ° too), 50 mM not 50mM. μ not u/µ-lookalike ASCII.
- **Statistics**: italic *p*, *n* — "*p* < 0.05", "*n* = 3". Error format "mean ± SD".
- **En dash for ranges**: pH 3–5, 25–45 °C — never a hyphen.
- **No em-dash enumeration in body text** — matches manuscript rule (`academic-term-rules` §18b: "Em-dash list — replace with complete sentence"); slides should use short bullet fragments instead of em-dash-joined clauses.
- **No bare reaction arrows in prose** (`academic-term-rules` §17: "본문 반응 화살처 X → Y 기호 금지 → -to- 자연어") — Scheme/equation graphics may use →, but slide bullet *text* should read "X-to-Y" or a verb phrase, not a bare arrow glyph, except where the arrow is inside an inserted scheme image.
- **American spelling** throughout (optimize not optimise, characterize not characterise, etc. — §15 full table). <!-- lang-gate: ignore -->
- **E-factor notation**: italicize only the *E* — "*E*-factor", not "E-factor" or fully-italic "*E-factor*". sEF/cEF stay roman (labels, not variables).
- **Citation-number placement** (RSC/Green Chemistry numeric-superscript style, if slide citations use superscript numerals): number goes AFTER terminal punctuation — "cascade.¹" not "cascade¹."

---

## 9. Machine-checkable QC list

Each rule below is a python-pptx assertion runnable by a QC agent against the finished `.pptx`. All font sizes/spacings are compared via `run.font.size.pt` / `paragraph.line_spacing` / `paragraph.space_after.pt`.

```python
from pptx import Presentation
from pptx.util import Pt

ALLOWED_FONT_SIZES = {9, 9.5, 11, 12, 14, 16, 18, 26, 30}       # + {20} if research-mode stat tiles present
ALLOWED_LINE_SPACING = {1.0, 1.15, 2.0}                          # body/sidebar/presenter=2.0, caption/title/table=1.0, refs=1.15
ALLOWED_SPACE_AFTER_PT = {0, 2, 6, 12, 16}
REQUIRED_FONT = "Arial"
HANGUL_RE = r'[\uAC00-\uD7A3\u3130-\u318F]'   # 가-힣 + 자모 (㄰-㆏ range)

prs = Presentation(pptx_path)

for i, slide in enumerate(prs.slides, start=1):
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        tf = shape.text_frame
        # QC-1: word_wrap must be True
        assert tf.word_wrap is True, f"Slide {i}: word_wrap not set on {shape.shape_id}"
        # QC-2: autofit must be noAutofit (disable_autofit was applied)
        from pptx.oxml.ns import qn
        bodyPr = tf._txBody.find(qn('a:bodyPr'))
        has_noautofit = bodyPr is not None and bodyPr.find(qn('a:noAutofit')) is not None
        assert has_noautofit, f"Slide {i}: disable_autofit() not applied on shape {shape.shape_id}"

        for para in tf.paragraphs:
            # QC-3: line_spacing must be one of the allowed multipliers (skip empty paragraphs)
            if para.runs and para.line_spacing is not None:
                assert para.line_spacing in ALLOWED_LINE_SPACING, \
                    f"Slide {i}: line_spacing={para.line_spacing} not in {ALLOWED_LINE_SPACING}"
            # QC-4: space_after must be a closed-list value (None == inherits, treat as 0-equivalent, skip)
            if para.space_after is not None:
                assert round(para.space_after.pt, 1) in ALLOWED_SPACE_AFTER_PT, \
                    f"Slide {i}: space_after={para.space_after.pt}pt not allowed"
            for run in para.runs:
                # QC-5: font must be Arial (notes_slide exempt — Korean text may need a different fallback)
                if shape != slide.notes_slide if slide.has_notes_slide else True:
                    assert run.font.name in (None, REQUIRED_FONT), \
                        f"Slide {i}: font {run.font.name} != Arial"
                # QC-6: font size must be in the closed type scale
                if run.font.size is not None:
                    assert round(run.font.size.pt, 1) in ALLOWED_FONT_SIZES, \
                        f"Slide {i}: font size {run.font.size.pt}pt not in {ALLOWED_FONT_SIZES}"
                # QC-7: no font below 9pt (footer/caption floor)
                if run.font.size is not None:
                    assert run.font.size.pt >= 9, f"Slide {i}: font {run.font.size.pt}pt below 9pt floor"
                # QC-8: no Hangul outside speaker notes
                import re
                is_notes = False  # set True when iterating slide.notes_slide separately
                if not is_notes and re.search(HANGUL_RE, run.text):
                    raise AssertionError(f"Slide {i}: Hangul found in slide body: {run.text!r}")

    # QC-9: geometry — nothing may cross Y = Inches(7.0)
    from pptx.util import Inches
    for shape in slide.shapes:
        assert shape.top + shape.height <= Inches(7.0) + Emu(1000), \
            f"Slide {i}: shape {shape.shape_id} extends below Y=7.0in floor"
        assert shape.left >= Inches(0.3) - Emu(1000), f"Slide {i}: shape breaches left margin"
        assert shape.left + shape.width <= Inches(13.033), f"Slide {i}: shape breaches right margin"

    # QC-10: every content slide must have speaker notes, Korean, >= 4 sentences (proxy: >=100 chars)
    if slide.has_notes_slide:
        notes = slide.notes_slide.notes_text_frame.text
        assert len(notes) >= 100, f"Slide {i}: speaker notes too short ({len(notes)} chars)"
        assert re.search(HANGUL_RE, notes), f"Slide {i}: speaker notes contain no Korean"
    else:
        raise AssertionError(f"Slide {i}: missing speaker notes entirely")

    # QC-11: pictures >= 3in in at least one dimension
    for shape in slide.shapes:
        if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
            assert max(shape.width, shape.height) >= Inches(3), \
                f"Slide {i}: picture below 3in minimum dimension"

    # QC-12: colors — every solid fill / font color must be from the resolved palette (§5)
    ALLOWED_HEX = {"1A355E", "E86A1A", "333333", "2E5E9B", "666666",   # per THEME see §10
                   "DBE8F7", "FDE8E8", "FFFFFF"}
    # walk run.font.color.rgb and shape.fill.fore_color.rgb where color_type == MSO_THEME_COLOR.NONE
    # (implementation: wrap in try/except — not all shapes have an explicit solid fill)
```

Additional non-pptx-native checks (run separately, not python-pptx assertions):
- **QC-13** (word budget): count words per slide body (excluding title/caption) — flag > 50.
- **QC-14** (bullet count): count bullet paragraphs per slide — flag > 8 (text-only) or > 3 (figure-sidebar).
- **QC-15** (nomenclature, implemented `qc_deck.py`): two independent passes.
  (a) regex-scan all run text against `academic-term-rules` §12 `TYPO_PATTERNS` (uM→μM,
  NAD+→NAD⁺, etc.) and §11 sub/superscript table; every hit is CRITICAL per that skill's own
  severity classification. **Not yet wired into `qc_deck.py`** — TYPO_PATTERNS are 1:1 text
  substitutions authored for manuscript body text; wiring them here still needs the same
  boundary-aware anchoring pipeline.md Phase 2 Step 5b already requires (a blind
  `str.replace` corrupts ordinary words), so this sub-check is tracked as a deferred unit,
  not silently dropped.
  (b) origin-prefix italic candidate scan (`ORIGIN_PREFIX_CANDIDATE_RE`):
  academic-term-rules §2's named 8-prefix table (Bs/Ec/Ps/Pf/Gc/Ao/Sc/Lp/Ag) is not
  exhaustive — a label can carry a 3-letter prefix that is not on that list. A
  shape-based heuristic (`<CapLetter><1-3 lowercase><CapLetter><rest>`) catches the general
  pattern instead of a fixed list, with a small allowlist (NADPH, NADH, FADH) for
  measured false positives. **WARNING-only, never CRITICAL** — the heuristic cannot
  distinguish a genuine genus-prefix label from a coincidental CamelCase token, so it flags
  for human/Academic-QC-agent confirmation rather than asserting a verdict.
- **QC-21** (caption placement, WARNING, implemented `qc_deck.py`): a figure slide whose textbox above the picture opens with a figure label (`Fig. N |`, `Fig. N:`, `Figure N`) while the caption box under the picture holds only a source line (`Author et al. 2024, Fig. 2`) = the paper caption was passed as `subtitle`; move it into `caption_text` (§6 caption box). `subtitle` is an optional one-line takeaway.
- **QC-16** (markitdown content pass, from `pptx` skill QA): `python -m markitdown output.pptx | grep -iE "xxxx|lorem|ipsum|this.*(page|slide).*layout"` — any hit is a leftover-placeholder defect.
- **QC-17** (visual, subagent-based, from `pptx` skill QA): render each slide to PNG (`scripts/thumbnail.py` or PowerPoint COM `Slide.Export`) and have a fresh-eyes subagent check overlap, overflow, low-contrast, uneven-gap issues per the `pptx` skill's visual-QA prompt template.

---

## Summary of rulings

1. **Colors**: the navy/orange palette of section 5 (the gray #888888 became #666666 for contrast).
2. **Body bullet size 14 vs 16 pt**: kept as two roles (figure-sidebar = 14 pt, text-only body = 16 pt).
3. **Line spacing**: body 2.0 / caption 1.0 / references 1.15.
4. **Font sizes**: only the section 2 list; web px sizes are never converted mechanically. Only spacing ratios (1 px = 1 pt) are reused.
5. **Generic presentation design guidance** is inapplicable (Arial only; the header bar is an intentional accent element).

---

## 6.1 Vertical budget at 2.0 line spacing 

Line height in PowerPoint = pt x 1.2 (conservative Arial factor; measured 1.15) x `line_spacing`.
`Deck.fit_check()` and `Deck.key_points_height()` use the same formula, so the numbers below are
what the builder enforces, not a separate estimate.

| Item | Formula | Result |
|------|---------|--------|
| `sidebar_bullet` one line (14 pt @2.0) | 14 x 1.2 x 2.0 = 33.6 pt | 0.467 in |
| 3 one-line sidebar bullets | 3 x 0.467 + 2 x 6 pt after + 0.1 in box padding | **1.67 in** -> `KEY_POINT_H` = 1.7 in (was 1.3) |
| Key-point block | `KEY_POINT_TOP` 1.55 in (was 1.7; subtitle box shrank 0.5 -> 0.4) + 1.67 | ends 3.22 in |
| Figure top, 3 bullets | block end + 0.05 in | **3.27-3.3 in** (was 3.1) -> `FIG_TOP_WITH_POINTS` = 3.3 in |
| Figure height, 3 bullets | `Y_FLOOR` 7.0 - caption box 0.5 (was 0.75) - gap 0.06 - 3.27 | **3.17 in** >= `MIN_FIG_H` 3.0 |
| With a dark-theme plate (pad 0.07 in each side) | 3.17 - 0.14 | 3.03 in (still >= 3.0) |
| `body` one line (16 pt @2.0) | 16 x 1.2 x 2.0 = 38.4 pt | 0.533 in |
| 5 one-line body bullets from `BODY_TOP` 1.4 in | 5 x 0.533 + 4 x 6 pt + 0.1 | 3.1 in -> ends 4.5 in, 2.5 in to spare |
| Body capacity above `Y_FLOOR` | 9 rendered lines + 8 gaps + padding = 5.4 in | **max 9 body lines (about 5-6 bullets if some wrap)** |

Rules that follow: figure slides take <= 3 one-line sidebar bullets (`journal_print`, with its 0.9 in
caption box: <= 2). A wrapped bullet costs one extra 0.467 in line out of the figure; `figure_slide()` measures
the real wrapped height and `add_figure()` raises `StyleError` when the figure would drop below 3.0 in
instead of silently overflowing (the old code upscaled past `Y_FLOOR`). Verified by PowerPoint COM render
(1600x900 PNG), not only by arithmetic.

---

## 10. Themes 

`Deck(theme="navy_lab")`. A theme = palette + header style + a few layout flags (`Theme` dataclass,
`THEMES` registry in `deck_builder.py`). The type scale (§2), line spacing (§3) and `space_after` (§4)
closed lists are **shared by all themes**; the only addition is the 54 pt `stat_big` size, allowed only
where a theme lists it in `extra_sizes` (`mono_one`, `swiss_grid`, `metric_first`). One deck = one theme (no mixing); `Deck.save()` writes
`core_properties.keywords = "journal-ppt-theme:<name>"` and `qc_deck.py` reads it (override:
`--theme NAME`; no keyword -> `navy_lab`) so the palette check uses that theme's allowed-hex set.

| Theme | Look | Header style | Special rules |
|-------|------|--------------|---------------|
| `navy_lab` (default) | #1A355E bar, #E86A1A accent, white | `bar` | Same as before except spacing 2.0 and caption/footer #666666 |
| `assertion_evidence` | white, navy sentence headline, no bar | `headline` | One figure per slide, **no bullets** (`bullets()` and `key_points` raise `StyleError`); headline >= 4 words |
| `journal_print` | white, black title, thin red #C8102E rule | `rule` | Caption box 0.9 in (long captions); <= 2 key points on a figure slide |
| `dark_seminar` | bg #11161C, text #E6EAEE, single amber #F2B134 emphasis | `dark` (bar #1B232C) | Figures and logos sit on a light #F2F4F6 plate (no glare from white-background plots); table borders in the bg color |
| `mono_one` | grayscale + Okabe-Ito blue #0072B2, bar #2B2B2B | `bar` | Adds `stat_big` (54 pt bold) and `Deck.stat_slide()` |

### 10.1 Contrast discipline (all themes)

Every text role must reach **>= 4.5:1** against every fill it can sit on, or **>= 3:1 only when the role is
>= 18 pt bold** (`required_contrast()`). Measured: accent #E86A1A on white = 3.23:1 and caption/footer
#888888 on white = 3.54:1 (both below AA). Consequences: caption/footer are now #666666 (5.74:1); the orange
accent is used only by `stat_number` (20 pt bold) and non-text graphics (title divider) — never for small text.
`tests/test_themes.py` computes the ratio for every (role color, background) pair of every theme, and
`qc_deck.py` warns on any explicitly colored run below its threshold (QC-18).

---

## 11. Required slide types and tools

| Std | Rule | Implementation |
|-----|------|----------------|
| S3 | Reactions slide, journal mode, **directly after Background**, before Approach/Methods; reaction structures taken from the paper's figures, **zero bullets** | `Deck.reactions_slide(title, fig_paths, caption_text)` (1-3 figures side by side, pictures named `reaction:*`); `qc_deck.py` WARNs "S3" when a >=6-slide deck has no such picture (ignored with `--research-mode`) |
| S4 | Comparison with prior work = the source figure embedded, never a text list of numbers | `Deck.prior_work_slide(title, fig_path, caption_text, note=None)` (pictures named `prior:*`) |
| S7 | Figure extraction by PDF image block (`type == 1`), caption-free, 300 DPI | `scripts/extract_figures.py` (PyMuPDF); whitespace-based cropping and `paper_download.md` (`extract_image`) stay as fallbacks for vector-only schemes |

### 10.2 Adding a theme (data-only recipe)

`THEMES` is a pure data registry; a new theme is one `_theme(...)` entry in `deck_builder.py` and no new code path:

```python
_theme("my_theme", "one-line description",
       "bar",                      # header_style: bar | headline | rule | sidebar | none
       "FFFFFF", "1A355E",         # slide bg, header fill (bar fill / sidebar band; None for headline/rule/none)
       rule_color=None,            # required for 'rule'
       plate=None,                 # light plate hex to put behind figures on dark backgrounds
       allow_bullets=True, caption_h=CAPTION_H,
       font="Arial",               # optional override; qc_deck accepts exactly this font for the theme
       extra_hex=(),               # sanctioned derived colours beyond the palette
       title_bar_text="FFFFFF", title_main="1A355E", subtitle="2E5E9B", body="333333",
       caption="666666", footer="666666", accent="E86A1A", stat="E86A1A",
       highlight_bg="DBE8F7", warning_bg="FDE8E8",
       table_hdr_bg="1A355E", table_hdr_text="FFFFFF", zebra="DBE8F7")
```

`allowed_hex` is derived from the palette automatically. `tests/test_themes.py` iterates `THEMES`, so the new
theme is immediately checked for: build + `qc_deck` 0 CRITICAL, contrast >= 4.5:1 (3:1 for >= 18 pt bold) for
every role/background pair, closed lists unchanged. Header styles: `bar` (title on the filled bar, only style where
the title sits on `header_bg`), `headline` (plain title), `rule` (title + thin rule), `sidebar` (left band
`deco:sidebar`, exempt from the margin/floor check), `none` (no title drawn). Do not add sizes: `extra_sizes`
must be a subset of `EXTRA_SIZES_DOC` (= {54}); `Theme.__post_init__` raises otherwise.

### 10.3 Theme catalog (22 added from a marketing/brand survey)

Every theme has `family` (core | editorial | movement | brand | marketing | korean | research), `provenance` (see below), a one-line `description`
(mood + best use) and `flat_note` (which decoration of the source style is NOT implemented: offset shadows,
confetti, gradients, serif headline, corner ticks). `deck_builder.list_themes()` / `python scripts/deck_builder.py
--list-themes` print them. All themes are Arial; the three `korean` themes are style vocabularies only (English
slide body). Brand-named themes are palette echoes: no logos, no endorsement. Where a source color fails 4.5:1
as text (Sanger orange/#597FBA, NASA red, ink_violet pink, Bauhaus/Neo-Brutalist yellow) it is used only as
rule/fill/shape, never by a text role; Highlight-Grey uses the darkened #B84F00. Dark grounds (swiss_night,
blueprint, carbon_dark) and tinted grounds (ft_salmon_paper, bauhaus, memphis, neo_minimal, ink_violet,
miri_beige_navy, sanger_blue, nasa, carbon_light, metric_first) put figures on `Theme.plate` (generic, no name check).

#### Provenance of the palettes (`Theme.provenance`)

The 22 themes of 10.3 are color and header-style variants of ONE layout: they are not distinct designs. Each carries
`provenance`, the honest answer to "where do these hex values come from?". `--list-themes` prints it.

| provenance | meaning | themes |
|---|---|---|
| `own` | our own choice | navy_lab, assertion_evidence, journal_print, dark_seminar, mono_one |
| `measured` | read from the XML of a real downloaded template | ucsd_navy_yellow, k105_navy, mono_bw_hard |
| `official` | hex read from the owner's guideline page or PDF | carbon_light, carbon_dark, sanger_blue, embl_green |
| `third_party` | hex from a third-party page that reverse-engineers a brand | economist_rule, ft_salmon_paper, nyt_hairline, ink_violet, consulting_mono |
| `described` | hex chosen by us from a verbal description; no source gives colors | highlight_grey, swiss_grid, swiss_night, bauhaus_primary, memphis_lite, neo_brutalist, neo_minimal_paper, metric_first, korean_gov_report, miri_beige_navy |
| `unverified` | hex from memory or a search snippet, source not read | blueprint, nasa_heritage, korea_univ_crimson |

Do not present a `described` or `unverified` theme as a faithful copy of its namesake. Structural variety comes from
the layouts (`layouts_*.md`), not from themes. Evidence notes: a local style-research note (not shipped).

### 10.4 Family `research` (palettes taken from public conference templates)

`ucsd_navy_yellow` (UCSD thesis-defense template, MIT: navy #182B49, yellow #FFCD00 only as rule or fill),
`k105_navy` (lab group-meeting template, MIT, origin unverified: slate navy #32497B, sky blue #5B9BD5 only as fill),
`mono_bw_hard` (SlidesMania black-and-white, personal use: palette idea only, off-white #F2F1EC ground).
The grey text colours and warning tints in these three are derived to reach 4.5:1, not measured from the templates
(stated in each `flat_note`). Layouts that reuse the same templates' structure are documented in `layouts_research.md`.
