## 7. Figure Caption Rules

**Required components**:
1. **Number**: "Figure 1." — "Figure." without number forbidden
2. **Title**: Bold, sentence case, AND a declarative noun phrase that names what is shown
   [Auto-detectable, `caption_style.check_title_form`]. Forbidden in the title sentence: a
   question word at the start (Why / How / What / Where / When / Whether / Which), a trailing
   "?", a colon subtitle ("X: Y"), and rhetorical framing or a clause that makes a claim
   ("... interact rather than acting independently"). The title says WHAT the figure is; why
   the data look that way belongs in the body. A caption that passes a full QC pass can still
   read as AI-written when its title is a non-title:
   - Before: `Fig. S4. Why the signal saturates at high load: one-at-a-time
     sensitivity of the three instrument settings.`
   - After: `Fig. S4. One-at-a-time sensitivity of detector signal to the three instrument settings
     used in Fig. 2b.`
   A colon inside a ratio ("1:1") or a math span is not a subtitle. Colon-subtitle and
   question titles are HIGH in `skills/publication-figures/scripts/figure_lint.py`; run
   `skills/manuscript-pipeline/scripts/figure_caption_check.py` on the main text AND the SI
   (S-prefixed labels are recognized).
2b. **"Title: Bold" above means the LABEL, and the document's own convention outranks this
   page.** Three conventions are in use — bold label only (`Fig. 5.`), bold label plus bold
   panel letters, and nothing bold at all — and a journal may mandate any of them. **Count the
   document before changing one caption.** In one manuscript every caption bolded the label
   and nothing else, panel letters `(a) (b) (c)` included, so a bold title sentence would have
   been the deviation, not the rule.
   🔴 When the caption style's own run properties are `<w:b/>`, bold is the style DEFAULT, the
   label inherits it, and every caption body run carries an explicit `<w:b w:val="0"/>` to
   cancel it. Two consequences: (i) a newly created caption paragraph comes out fully bold
   unless you copy a sibling's run formatting, not just the paragraph style; (ii) when the
   style looks backwards but a dozen paragraphs cancel it consistently, the convention is
   correct and editing the style is the wrong fix. Cheap census: `Range.Bold` returns `-1`
   all / `0` none / `9999999` mixed, one call per paragraph, and only mixed paragraphs need a
   run-level look.
2c. **An italic span must not end on a space.** Italicizing the trailing space of a species
   name (`*E. coli* ` with the space inside the italic run) shifts the following word. Set
   the span's last space back to roman. Reference-manager-generated bibliography fields are
   exempt: they are regenerated on the next update, so do not hand-edit them.
3. **Panel description**: (a), (b) or (A), (B) — case consistency
4. **Experimental conditions**: Substrate concentration, temperature, pH, time, rpm
5. **Normalization basis**: When using "Relative amount", specify reference
6. **n and error**: "mean ± SD (*n* = 3 independent experiments)" — *n* italic, repeat type required
7. **Abbreviations**: Full name on first mention in caption
8. **No mathtext in captions**: `\mathrm{...}`, `\it{...}`, `^+` etc. are matplotlib/LaTeX codes —
   forbidden in Word/journal captions. Use plain text with italic formatting (*Ec*Adh) and
   Unicode superscripts (NAD⁺, NADP⁺).
9. **Enzyme name integration**: "Maximum X mM." as a standalone sentence should be integrated as a
   clause instead: "…, reaching a maximum of X mM at Y h."
10. **No internal-facing content** [Auto-detectable]: a caption describes the figure to a reader
    who has never seen the project. It is not a place to defend a choice, log an open task, or
    point at an earlier draft. Delete, do not soften:
    - **Justifying a methodological choice the figure no longer shows.** A caption that carries
      "the curve is reported as fitted rather than re-fitted on a denser time grid" plus a
      clause on why a denser grid would be worse explains a decision the reader cannot see
      once the figure has moved to a uniform grid, and it was explaining an internal worry
      even before that.
    - **Open issues and tracker links.** "🔴 The curve here does not yet correct two open issues
      (tracker card #NNN) ... both still open" belongs in the tracker, not under a published
      figure. A caption never cites an internal ID (Notion, Asana, Jira) and never carries
      status emoji (🔴/⚠️/✅).
    - **Comparisons against earlier versions of our own work.** "not comparable point-for-point
      with an earlier, narrower-range fit" compares against something the reader has never
      seen. State the basis the figure actually uses; drop the history.
    - **Shouted emphasis.** "a DIFFERENT comparison" in capitals is a note to a collaborator,
      not reader-facing text. If the distinction matters, say it in words the sentence already
      allows.

    What stays: anything a reader needs to read the plot correctly — a basis definition, a bound
    the optimizer hit, a condition that was clipped, an uncertainty that is plotted versus one
    that is not. The test is not "is it a caveat" but **"does the reader need it to read this
    figure"**: a limitation that changes how the data should be read stays; a record of what is
    not yet finished goes.

    The FLAG-ONLY regex list for this item (`CAPTION_INTERNAL_FLAGS`: tracker IDs, status
    emoji, open-task language, "reported as shipped", "not comparable point-for-point", shouted
    DIFFERENT/SAME/NOT/ONLY, internal date-coded run codes) lives in
    `skills/publication-figures/scripts/caption_style.py`, so every checker shares ONE copy.
    Each hit is a candidate for deletion, not an automatic edit: read the sentence and apply
    the test above first.

> 🔴 **These rules govern the caption's TEXT. Three adjacent failures they do not catch:**
> whether the picture above the caption is the right picture, whether it still sits on the
> same page as the caption, and the picture's **print scale**. A caption describing time
> courses can sit over a donut chart, and a figure can push its own caption to the next page
> while the page count stays identical. When a caption-editing job touches figures, hand the
> first two axes to `manuscript-pipeline` (`scripts/figure_caption_pagination.py`) and map
> image files to slots by caption, never by filename. For print scale: nominal lettering
> shrinks by slot width over native width, so figures can print
> lettering below the 7 pt floor while every caption and text gate passes. Compute
> the floor from the figure's smallest real lettering times the slot scale, not from an
> assumed nominal size: a figure drawn at 190 mm into a 150 mm slot turns a real 8 pt
> minimum into 6.3 pt, while a checker that assumes 7 pt can flag a figure that actually
> prints at 7.1 pt. A "stale image" flag can also be a wrong index entry rather than an old
> picture: compare panel bytes or pixels before swapping.

11. **No restatement of visible data, no causal interpretation** [Flag-only, manual judgment on
    the cut]: a caption tells the reader what the figure/table shows and how to read it — not
    what it means. Two failure modes, distinct from #10 above:
    - **Restating a value the plot/table already displays** as a standalone caption sentence
      (e.g., "X yielded the highest titer (30.0 ± 2.0 mM)." when the bar/point is plotted). If
      the value is needed to disambiguate an otherwise-ambiguous panel (e.g., which of several
      close lines is which), keep it; if it is simply readable off the axis, delete it.
    - **Causal or comparative interpretation that belongs in the body** ("X rises because Y",
      "the difference is due to Z"). Test: does the reader need this sentence to read the panel
      correctly, or is it explaining why the data looks the way it does? The former stays; the
      latter moves to Results/Discussion, or is deleted if already stated there.
    - Filler disclaimers ("X was not performed and is not shown here") belong nowhere in a
      caption — either the item is absent from the figure (say nothing) or its absence matters
      to interpretation (state the scope directly, without the "was not performed" framing).

    **Detector (FLAG-ONLY, `caption_style.INTERPRETIVE_FLAGS`, MED)** — interpretive or
    rhetorical connectives that explain the data instead of describing it. Each hit is a
    candidate for a human decision (keep only if the reader needs it to read the panel), never
    an auto-edit:

    ```python
    INTERPRETIVE_FLAGS = [
        r'\bso that\b', r'\btherefore\b', r'\bhence\b', r'\bthus\b',
        r'\brather than being\b',                       # bare "rather than" is too broad
        r'\bnot (?:a )?preferences?\b', r'\bequally good\b', r'\bnow also\b',
        r'\b(?:was|were) not (?:performed|computed|run|done|measured)\b',
        r'\bdominates?\b', r'\bis the axis that\b', r'\bcost-free\b', r'\bacts? the same way\b',
    ]
    ```
    Tuned to avoid HIGH false positives; the MED hits are candidates to read, not verdicts (bare "rather than" and "because" were rejected as too noisy). A caption that
    trips several at once: "... so that the two curves overlap, which means the enzyme acts the same way
    at both pH values ... rather than being pH-sensitive ... the controls are equally good ...
    was not measured." Reported by `figure_caption_check.py` (C8, docx) and `figure_lint.py`
    (sidecar next to a render script).

    🔴 **A caption sidecar is GENERATOR OUTPUT, not a source** (`<name>.caption.txt` in the
    figure-generation repo is written by the render script's `caption()` function or
    f-string). A caption fix therefore goes into the render script's caption generator; then
    re-run the script and require `git diff -- <sidecar>` to show the intended text and nothing
    else (a stale or regenerated sidecar is the diff you are looking for). A docx-only or
    sidecar-only edit regresses on the next re-sync or re-render: fixes applied to sidecars
    only were undone when the scripts were re-run, because the generators still emitted the
    old sentences. Before promoting any integer version, diff the docx caption text against its
    sidecar for every figure the promotion touched, and lint the sidecar (`figure_lint.py
    <render script>` reads the committed sidecar).

    🔴 **Find the owning script in one read.** Keep a registry in the figure repo that maps each
    MANUSCRIPT figure number to its `script_file` / `caption_file` / `image_file`, mapped by
    caption because repo filenames are often legacy (a file called `SI_Fig_old.png` can be
    Fig. S3). Route rule: the render script is the ONLY place a figure or its caption is
    edited; the sidecar, the PNG and the docx caption are generated output, in that order.
    Never fix a defect in the docx alone. An entry whose status is not "routed" (for example an
    externally produced figure) is a known open route, not a silent omission. Add the entry when
    a figure is added or renumbered.

12. **Count definitions before cutting one; an abbreviation is defined once, in the body.** A
    census over all main-text and SI captions can show that only one caption re-defines an
    abbreviation while the figures after it use the abbreviation with no definition; cut the
    redundant definition, not the usage. Two statistics sentences with different comparison
    units (`within each product` vs `in the control`; Tukey vs Welch) are not duplicates: delete
    one only after naming the unit each carries. A sentence that equates a condition with an
    observable needs both observables measured.
13. **Fix a panel order in the figure generator, not by swapping letters.** If the body calls
    panels (a)(b)(d)(a)(c) while the story order puts the third panel in the middle, a letter
    swap alone would print one call as (b)(d)(c). Reorder the axes handed to the draw function,
    re-render, then update the docx caption.
14. **A generated superlative comes from the significance test, never from argmax.** A render
    script that takes argmax can make a caption call two non-significant maxima "the highest
    titer"; fix it to the plotted value and "no difference".
15. **A caption names only what the rendered figure shows, for every series.** Typical misses:
    `all reactions at 30 °C` while one panel was run at 37 °C; `its flask tests
    (b)` over a diagram with no flask box; `mean ± SD` over a scatter with no error bars (the
    generator read only the mean column). Read the render, name each series, never copy the
    sidecar blindly. A full caption pass checks terms, attribution and omissions, and an
    adversarial claim about a figure is refuted or confirmed by opening the figure (a claim that
    panel c did not test 37 °C was wrong: the figure plotted 20-50 °C).
16. **Gel captions give the apparent mass next to the calculated one, to the precision the
    marker lane supports**: `approximately 50 kDa`, not 50.2/50.5, beside calculated
    47.1/46.9 kDa, else a band above them becomes a reviewer question.
17. **A caption number follows the assumption the picture was drawn under.** If a panel was
    drawn at a 48 h titer and a 24 h yield, fix the wording now and the numbers on
    regeneration, never one side only.

## Item 18 — a caption that points at another figure breaks when THAT figure changes [F]

A caption may delegate its conventions ("Arrow, color, and projection conventions are as in
Scheme 3"). When the referenced figure is edited, the pointer can go stale without either
caption being touched: Scheme A loses its colored arrows in a layout change, and Scheme B goes
on telling the reader that its own colored arrows follow Scheme A's convention, which Scheme A no
longer prints. Neither figure alone shows the defect, and neither caption alone shows it.

After editing any figure, grep the other captions for its name and re-read every hit against the
NEW picture. A convention the referenced figure no longer carries must be restated in full where
it is used.

## Item 19 — a bare `(Scheme N)` is a GROUP pointer and breaks when the scheme gains a panel [F]

`(Scheme B)` with no panel letter claims the whole display item. If the scheme later gains a
panel the sentence does not cover, the pointer silently over-claims: a sentence about one
branch carried `(Scheme B)`, and adding a third panel made the bare pointer wrong; the
fix is `(Scheme B1, B2)`. Adding or removing a panel means re-reading EVERY body pointer at that
scheme, not only the ones near the edit.

## Item 20 — a single-panel figure prints no panel letter [A]

A lone panel has nothing to be told apart from, and a caption printing "(a)" sends the reader
looking for a (b). When a panel is removed and one remains, drop the letter from the drawing AND
from the caption, and drop the letter from every body pointer at it. The renderer should decide
this from the data, not from a constant: `lettered = len(panels) > 1`.

## Item 21 — a generator caption sidecar is NOT the docx caption [F]

`out/*.caption.txt` is what the render script writes; the docx caption is what the manuscript
prints, and once a caption has been edited in the document the two have diverged. Typical
divergence: the sidecars name the studies (`(a) Author et al. (2024): ...`) and carry raw reference
manager markers (`{Author, 2011 #123}`), while the docx captions have the names stripped and the
citations formatted as fields. Pasting the sidecar in would destroy live fields and reintroduce
removed text. Edit the docx caption in place and treat the sidecar as the generator's own record;
the rule above that a caption fix belongs in the generator applies to the caption's FACTS, not to
its docx formatting.

## Item 22 — a figure or scheme caption carries no citation marker [A; author convention]

Convention: a caption of a figure or a scheme prints no citation in any form, neither a formatted
reference-manager field (superscript number), nor an unformatted `{Author, Year #RecNum}` marker.
The source of a drawn route or a plotted value is cited in the body sentence that points at the
figure, or in the table that lists the same entry. A table's reference column and a table
footnote are not captions and keep their citations. A journal's own requirement outranks this
item: a reproduced or adapted figure keeps the source and permission line the publisher asks for.

Before deleting, count every caption citation and, per reference, how often it is cited OUTSIDE
captions (formatted fields by record number or by the number the field shows, markers by
`#RecNum`). 🔴 A reference cited only in a caption is not deleted with the rest: once its last
citation goes, it drops out of the reference list at the next citation update and the value it
sourced has no source left. Park that one citation, say which value it supports, and move it into
the body with the author. Most caption citations can go, but one may be the only citation of a
reference behind a value quoted in the figure, and that one is kept.

How: a tracked deletion in Word (`Field.Delete()` on the outer `ADDIN EN.CITE` field; a nested
`ADDIN EN.CITE.DATA` field goes with it, do not delete it separately; a marker by an exact,
single-match find). Verify three things: the accept view of each caption equals the old text
without the citations, the reject view equals the parent, and no paragraph outside the captions
changed. A narrative author name in the caption (`according to Smith et al.`) is wording, not
a citation marker; it stays unless the author says otherwise. The picture's alt text already
follows the caption without markers, so it needs no change.
