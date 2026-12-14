# Review rubric (mode c: review / QC of an existing poster, including a student's)

Lines tagged `[AUTO:Qnn]` are decided by `poster_qc.py --review` (PASS/FAIL from the Q findings); `[LOOK]` items need a human
or Claude judgment on the rendered PNG (`render_preview.py`, then view the PNG and the crop tiles). `poster_qc.py` parses
these lines: keep the `- [TAG] text` shape.

## Format
- [AUTO:Q01] Slide is the venue board size and equals the sibling posters (or the size is marked ASSUMED).
- [AUTO:Q02] No run below the type floor; no mixed or inherited sizes that cannot be resolved.
- [AUTO:Q10,Q11] Caption size equals the template caption size (22 pt), one font family, label "Fig. N." with a period.
- [AUTO:Q06] Word budget abstract <= 150, introduction <= 200, conclusion <= 60, caption <= 60 words (flag more than +20%).
- [AUTO:Q09] Header carries the institutional e-mail and phone only, no personal mobile or personal mail.
- [LOOK] Header order: logo left, logo right, title <= 2 lines, authors with `*` on the corresponding author, presenter underlined.
- [LOOK] Section order Abstract / Introduction / Results / Conclusion / References; same banner style throughout.
- [LOOK] References are the source paper(s) only, journal names in italics.
## Text
- [AUTO:Q08] No "due to" (use "because of"), spelled-out "minutes" (use "min"), no "25 C" (use 25 °C), no unhedged "first".
- [AUTO:Q08] Species italic with the genus spelled out at first use, genes italic, proteins roman; no typos in genus or key terms.
- [AUTO:Q12] No placeholder text, no merge residue (truncated words, stray letters) left after tracked changes.
- [LOOK] Sugars carry D-/L-; abbreviations are defined once, then used consistently; name the genetic modification.
- [LOOK] One process step per sentence; at most one em-dash parenthesis per paragraph.
## Structure and claims
- [LOOK] Introduction order: motivation, limitation, explicit gap, prior attempts, our strategy, one hedged novelty sentence.
- [LOOK] Novelty claim at most once per section, hedged ("To our knowledge"), naming route and substrate.
- [LOOK] Do not call an intermediate a product; claims match the experiments that were actually done.
- [LOOK] Conclusion restates the result once with the headline number, no new claims, no "such as" lists.
## Figures
- [AUTO:Q04] Nothing clipped, off the page or covered by another picture or text box (then still LOOK at the render).
- [AUTO:Q05] Effective dpi at placed size: panels >= 150 (CRIT < 100), logos >= 150 (CRIT < 72).
- [AUTO:Q10] Figure numbers monotone along the reading order and unique; no missing number.
- [LOOK] Caption directly under or beside its figure; bold lead sentence, bold panel letters; statistics method and n stated.
- [LOOK] No empty gap larger than about 8 x 8 cm inside Results.
## Process
- [LOOK] Reviewer edits live as tracked changes in the poster-text docx; the author accepts them, re-renders and re-submits; check the
  pptx against the accepted docx by eye (an automatic verbatim diff is not built).

## Review note template
1. Positive first (what already follows the template). 2. Each issue: location, reason, suggested wording. 3. LOOK items the
reviewer checked in the render, with crop file names. 4. What was NOT checked (docx diff, figure content). Write in the author's
language register; never auto-post. Keep a term/error log next to the poster so each slip is carried forward (abstract -> poster ->
next year) and does not repeat.
