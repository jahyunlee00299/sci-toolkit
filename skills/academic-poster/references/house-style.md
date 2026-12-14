# House style: results poster (`layout: stack`)

A generic, editable results-poster template. The presets `a0_portrait` (A0, 84.1 x 118.9 cm) and `us_36x48_portrait`
(36 x 48 in) encode it; the values are round design choices from general poster guidance, not measurements of any real poster. Change the palette and type ladder in a copy of the preset, not in the builder.

## Template
1. Portrait, ONE slide at true print size, Arial only, exported from PowerPoint to PDF.
2. Header: logo left, logo right (files in the gitignored `prefs/lab.json`, never in the repo), centered bold title (max 2 lines),
   bold author line (presenter first and underlined, corresponding author marked `*`, affiliation numbers as superscripts), affiliation,
   bold contact line. Use an institutional e-mail and phone only: a personal mobile number is a QC CRIT (Q09).
3. Fixed order Abstract / Introduction / Results / Conclusion / References. Each section is a white frame with a thin outline and a
   native banner (white bold text, centered) that straddles the frame's top edge.
4. Full-width single-column justified text. Type ladder (`a0_portrait`): title 72, authors 40, affiliation 32, contact 28, heading 44, body 28,
   caption 22, reference 24 pt. Title is about 2.5x body, caption about 0.8x body.
5. White background, a single accent color, no QR, no acknowledgments, one reference to the source paper.
6. Content is a digest of the manuscript: reuse the published figure artwork with its own panel letters.

## Budgets (preset `budget_words`)
Abstract 150, introduction 200, conclusion 60, caption 60 words each, references 40, total 800 (`us_36x48_portrait`: 900). QC flags more than +20%.
Line spacing 1.2 for body, 1.0 for captions. Frame gap 2 cm, margins 2.5 cm.

## Direction to keep
- Fewer words (about 600-800 in total), body 28 pt or larger, claim-style titles that carry the result, captions with a bold lead
  sentence and bold panel letters.
- **Cut words, never font size.** The builder refuses overflow and prints how many words to cut.

## Opt-in additions
`takeaway` strip under the header (one claim sentence, 40 pt) and `qr` (12.7 cm, needs the `qrcode` package). Add them only when asked.

## Reading order of figures
Numbers must be monotone along ONE reading order: row bands by vertical overlap, left to right inside a band (row-major or
column-major both pass if self-consistent). Q10 says "not judged" when the caption-to-picture association is ambiguous: then it
is a LOOK item.

## Typical real-world findings (report them, never auto-fix a user's file)
Low-resolution logos and data panels (WARN/CRIT by the Q05 rules); "Figure 1." in a poster whose other captions read
"Fig. N."; table body text that is too small; boxes placed partly off the slide; a personal mobile number on the contact line; a typo in a
genus name.

## Layout API (spec -> pptx)
`layout: stack` for the results presets. Sections are text blocks (`paragraphs`) or a figure grid (`figures`, `grid.cols`). Roles:
title, authors, affil, contact, heading, body, caption, reference, takeaway, footer. Shape names `AP|role|section|n`.
The landscape and square presets are QC-only in v1 (`a0_landscape`, `square_48in`): no builder layout exists for them yet.
