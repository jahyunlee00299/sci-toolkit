# Deck conventions, hand-off and render checks

Detail that `SKILL.md` points to. Each rule is stated as a plain rule with the reason.

## 1. A deck about the presenter's own paper: source files

- **Pick the manuscript by newest modification time across every submission subfolder** (revision,
  accepted, final), never from a remembered path table: a stale copy is easy to "correct" against, and
  every such correction is then a regression. Record the file and its mtime in `content_analysis.json`
  (`source_files`).
- **A submission-version docx has no volume, pages or DOI.** Take them from
  `https://api.crossref.org/works/<DOI>` (container-title, volume, issue, page) and add them to
  `extra_numbers`; never type a citation from memory.
- **Match images by caption, not by file name.** `scripts/docx_images.py paper.docx --out DIR` extracts
  every embedded image with the caption paragraph that follows it. A project figure folder can hold a
  wrong render under a generic name; read the folder's manifest first and prefer the docx image for
  schemes. Exit 2 = BLIND (docx missing or no images), never a pass.
- **Run an independent verifier pass on the numbers before sending the deck.** A verifier reading the
  source typically still finds wrong section pointers, wrong sample descriptions and citations the source
  file cannot support, in decks that passed `qc_numbers` clean.

## 2. What a number PASS means

`qc_numbers.py` compares value and unit, never meaning. A MATCH says the number exists somewhere in the
source, not that the slide uses it for the right thing. An independent verifier can find wrong claims the gate cannot catch:
most are attribution errors (right number, wrong campaign, wrong range, wrong count) and some sit in
the speaker notes. Consequences, both implemented:

- **Speaker notes are scanned** (`scope: "notes"` on each ledger row; `--no-notes` opts out and the report
  then says the spoken numbers are unverified). A notes DRIFT is CRITICAL: the presenter says it aloud.
  Hangul after a digit is read as a unit or particle, not as an identifier suffix: 퍼센트 / 중량퍼센트 /
  시간 / 배 / 그램퍼리터 map to real units; counters (개, 회, 번, 분의) and dates are dropped; `마이너스`
  becomes a minus sign; magnitude words (만, 억, 조) drop the number rather than emit a wrong value,
  because the source file is written in English scale words. 분 and 초 are deliberately unmapped
  (`3분의 1` is a fraction, not 3 minutes).
- **Every MATCH carries `attribution`**: `ok` (the wording shares a content word with the source entry),
  `ambiguous` (the value sits in several different entries), `unchecked` (no shared word: the "grid
  dimension matched an unrelated parameter count" class), `None` for notes (Korean notes and an English
  source share no vocabulary by construction). It is advisory and never changes the verdict.

So `CRITICAL: 0` does not mean "the numbers are right": hand the `--ledger` JSON to an independent
verifier for attribution.

## 3. Done means (hand-off)

- CRITICAL 0 (with `--source`) AND the rendered PNGs (`sheetN.png` plus any suspect `pNN.png`) were
  actually looked at. If either is missing, open the hand-off with "draft (not visually checked)" and the
  reason; never claim a look you did not take.
- State whether the render came from PowerPoint or LibreOffice and, for LibreOffice, whether Arial was
  substituted (text then looks wider). Hidden Appendix slides are not rendered: check only that they exist
  and their titles.
- On overflow, shorten the sentence or move it to the notes; never shrink the font. Never post-process a
  saved deck with raw `python-pptx` (size, spacing, colour): change the build and rebuild.
- The gate checks format and numbers, not whether interpretations, comparison denominators or "first"
  claims match the paper: tell the user to recheck key numbers against the source. If only the abstract
  was read, say so on the Conclusions slide and in the hand-off, and add no number or mechanism it does
  not state. Redrawn figures say "redrawn from ..." in the caption; quotes from the paper stay under 25
  words.
- The hand-off lists the file path, slide count, one QC line, what the render showed, remaining WARNINGs
  with the reason (an L7 empty band that is structural, e.g. a 3-column conclusions slide, is judged on the
  render and reported), and what was not read.

## 4. Render checks

`qc_deck.py` proves geometry, not looks. Two renderers; read the PNGs with an image viewer.

- **PowerPoint** (Windows only): `python scripts/render_com.py deck.pptx [--out DIR] [--sheet]` exports
  every slide through PowerPoint COM into a fresh directory (it never deletes anything) and, with
  `--sheet`, builds 4-slide contact sheets. Exit 2 = BLIND (not Windows, or PowerPoint unreachable).
- **LibreOffice** (any OS, no admin rights): `sh scripts/install_libreoffice_userland.sh [DEST]` once
  (downloads the official deb bundle and unpacks it with `dpkg -x`; Linux only), then
  `python scripts/render_preview.py deck.pptx --out DIR` (soffice to PDF to `pNN.png` and `sheetN.png`).
  LibreOffice wraps text a little differently from PowerPoint: read it as an overflow / overlap /
  clipped-text / source-note-position check and say in the hand-off that PowerPoint was not used. Exit 2 =
  BLIND (no soffice found).

## 5. Conventions for a paper deck

- **Slide text is fragments, at most 6 bullets, no sentences.** Figures are redrawn from the paper's
  numbers (matplotlib, RDKit for structures), never pasted. Every number is a stated value; a computed
  value carries "derived" or "approx."; a value read off a bar carries "approx., read from Fig. N" and a
  hatched bar. Tokens such as `^{-1}` become real superscripts at save time (`M^{-1} s^{-1}`); `90 °C` gets
  a no-break space; `Deck.italic_prefix("EcMdh", "Ec")` italicizes only the origin prefix. Page numbers of
  the presented paper go in `Deck.source_note()`, not in the body.
- **Every institute, consortium or facility acronym is expanded somewhere the audience can see**: in the
  Korean speaker notes, or on the slide in `Deck.footnote()` (a 9 pt left-aligned line in the footer band).
  Never spend a block title or a bullet on it.
- **A redrawn figure keeps every condition of the original panel.** Dropping a condition where the
  result looks unfavorable, or printing "inactive" for values that were small but non-zero on the
  axis, misleads. Quote the authors' words as theirs and plot what the axis shows.
- **Check the critical-assessment slides against the denominators.** Name each success-rate denominator (how
  many items, which round, which assay and cutoff), who produced a comparator and under what assay, and
  what the SI methods do and do not describe (search the whole SI text before writing an absence claim and
  state the scope).
- **One reference numbering per deck.** The paper's own reference numbers and the deck's list must not
  both appear; use the deck list everywhere, notes included.
- **Order of work for a paper deck:** full text and SI first, a `notes.md` with page citations and
  STATED / DERIVED / FIG-READ labels, `content_analysis.json` for `qc_numbers`, the deck, `qc_deck.py`,
  one independent verifier pass on the numbers, then the render check.
- **Tables:** pass `row_h_in=` to `table_slide` so the frame height matches what PowerPoint draws (QC L1.box).

## 6. Design pass: theme and layouts

The default `navy_lab` bar plus bullet lists reads as a template. For a journal club start from
`Deck(theme="embl_green", prefs="journal_club")` (white page, green rule; alternatives `nyt_hairline`,
`miri_beige_navy`, `economist_rule`) and use the structural layouts instead of a bare bullet list:

| Slide | Use | Notes |
|---|---|---|
| Title | `layout("corner_wedge_title", title, subtitle, presenter, date, venue)` | title <= 2 lines; move the rest to `subtitle`, the citation to `venue` |
| Background, design, workflow, conclusions | `layout("block_boxes", title, grid="2x", blocks=[{kind, title, items}])` | kinds definition / result / alert / example / question; 2-4 blocks, items of <= ~14 words. Pass `tag=False` when the blocks are parallel items, not a taxonomy, so the kind badge does not read DEFINITION DEFINITION DEFINITION ALERT (see `layouts_frame.md`) |
| Discussion, new contributions | `layout("highlight_chips", title, claims=[{chip, text}])` | 3-5 claims, text <= 2 lines |
| Headline numbers + a figure | `layout("metric_strip", title, metrics=[{value, label}], figure, caption)` | figure >= 3 in |
| Table | `table_slide(..., subtitle=, key_points=, col_widths_in=, center_from_col=, bold_cols=, bold_rows=)` | a table alone reads as a data dump; one-line takeaway + <= 3 bullets above it |

Wrap `deck.layout` once so a `StyleError` prints the slide title. Check the result with a render and read
the contact sheets; QC-18 can report a false contrast warning on text that sits on a layout's own filled
band (the chips slide), so judge it on the render.
