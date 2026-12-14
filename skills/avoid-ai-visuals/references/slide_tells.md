# Slide-deck AI tells

Compiled from a survey of public GitHub rule sets for avoiding AI-looking design and for academic
slide decks (READMEs and rule files read, nothing executed) and from measurements of public
CC-BY research decks. The sources state their own claims and were not tested here. Take the ideas;
copy no text. `scripts/deck_audit.py` measures the structural tells below from the pptx XML.

## Second-order defaults (what AI converges on after it avoids the purple gradient)

| Tell | deck_audit rule | Fix |
|---|---|---|
| Near-black ground with one accent color, when nobody asked for a dark room | `dark_ground` (HIGH) | White ground; use a dark theme only for a dark hall, and say why |
| A small label above every title (eyebrow), often ALL-CAPS Latin | `eyebrow_repeat`, `caps_eyebrow` | Delete it; if a section marker is needed, put it on divider slides only |
| Decorative 01 / 02 / 03 markers in titles and a page number on every slide | `number_markers` | Number only where the audience will refer back ("slide 7"); a footer page number is enough |
| A thin accent rule under every title | `title_rule` (LOW) | Whitespace instead, unless the theme is rule-based by design |
| Pill badge, icon in a colored chip, emoji bullets | manual | Delete; the icon carries nothing the text lacks |

## Argument structure (academic decks)

| Tell | deck_audit rule | Fix |
|---|---|---|
| Titles are topic labels ("Reaction design"), not takeaways | `label_titles` | Write each title as the sentence the slide proves. Ghost-deck test: read only the titles in order; they must tell the whole story |
| Results as bullet lists of numbers | `numbers_as_bullets`, `no_exhibit` | One exhibit per results slide (table, chart, figure); the bullets interpret it. Figure left, interpretation right |
| More than about 40 words of body text | `word_budget` | Cut to the claim and its evidence; the rest goes to the speaker notes |
| A disclaimer repeated on every slide | manual | State a limit once where it applies, or once for the deck |
| More than one font family, more than 3 chromatic colors | `font_count`, `palette_size` | One sans font; one primary, one accent, one alert color; color directs attention to the finding |

## Mimicking a human design without cloning it

1. Take structure, not pixels: macrostructure, type pairing, color anchor, how many lines per slide.
2. The best human model is the author's own earlier decks.
3. Named style menus ("glassmorphism", "cyberpunk", 30 styles) are themselves a template tell.
4. A deck built from one theme registry stays consistent; pick the theme for the room (white for a
   journal club, dark for a dark hall), not for novelty.

## Not a tell

A theme-intended rule line or palette (LOW at most), a single-hue sequential colormap, an
intentionally raw instrument crop (see the false positives in `SKILL.md`). A dark ground chosen for a
dark hall is a decision, not a tell; the audit still reports it, so record the reason.

## Human baseline (measured 2026-10-17, public CC-BY research decks)

Six public decks (four pptx, two PDF exports; talks on biocatalysis and an environmental topic)
were downloaded from open repositories through their public APIs into an empty folder and parsed as
data only (python-pptx, PyMuPDF), never opened or executed. Licenses were read from the record
metadata. One AI-built deck under review was measured alongside.

| deck group | slides | words/slide | slides with an exhibit | dark ground |
|---|---|---|---|---|
| Public human decks (pptx), range over 4 decks | 11-98 | 38-49 | 73-82% | 0% |
| Public human decks (PDF), 2 decks | 53-64 | 51-60 | 77-100% | 0% and 70% |
| AI-built deck under review | 12 | about 30 | 0% | 100% |

Reading: human research decks put an exhibit on roughly three of four slides, mostly use white
grounds, and carry 40-60 words per slide, with sentence titles on result slides. Dark grounds do
occur (one deck), so `dark_ground` stays a flag to justify, not an error. The thresholds in
`deck_audit.py` are set from this table: `no_exhibit` above 40% of content slides,
`numbers_as_bullets` above 30%, `word_budget` above 70 words. Six decks is a small sample;
recalibrate when more are measured.

## Journal-club decks

A journal-club deck usually shows the paper's own figure or table at full size with its original
caption underneath and at most a sentence of text, a plain numbered section heading ("1.
Introduction", "2. Results and discussion"), a white ground, one font, no eyebrow labels, no
decorative numbering, no accent color and no cards. A deck that replaces the paper's figures with
bullet text is the outlier. Numbered section headings of this kind are not counted as topic-label
titles by `deck_audit.py`.
