---
name: avoid-ai-visuals
description: "Audit visual outputs (figures, charts, thumbnails, result pages, slides) for looks-AI/template tells (default palette, tinted canvas, gradients, pastel overload, colorblind collisions, decorative icons, dashboard look) and propose genuinely different chart or layout forms for the data and message. Detect, edit or iterate. Use when asked whether a figure looks AI-made or templated, to make a figure look less like a template, or to vary chart types across a set of results."
license: MIT
---

# Avoid AI Visuals: Audit and Diversify

The visual counterpart of `avoid-ai-writing`. That skill removes AI-isms from prose; this one
removes them from what a reader sees (a figure, a chart, a thumbnail, a result page, a slide) and
stops every result from being rendered in the same template.

## What this is and is not

A visual-quality tool, not a verdict. "Looks AI-made" is a statistically real cluster of choices
(untouched library defaults, glassmorphism cards, one accent color everywhere) that both AI image
generators and rushed humans reproduce, because both reach for the path of least resistance (a
default theme, a stock layout). Flagging a tell is a prompt to make a deliberate choice, not proof
that a human did not make it. Never use these findings as the sole basis for a consequential claim
("this was AI-generated"); pair the signal with context, the same discipline as the writing skill.

For slide decks, render the slides to PNG (the `journal-ppt` skill ships render scripts), then run
Job A on the PNGs and `scripts/deck_audit.py` on the file.

## Relationship to `publication-figures`

`publication-figures` is the rendering and lint source of truth: chart-type ranking
(`figure_advisor.py`), static script lint (`figure_lint.py`, `magic_number_lint.py`) and the
PNG-level AI-tell audit (`figure_ai_tell_audit.py`) live there and are reused here, not duplicated.
This skill adds the judgment layer those tools lack: a tell catalog that explains what each finding
means and how to fix it (`references/tells.md`), the composition tells no script can see (the same
chart type for every result, decorative icons, panel-internal titles), and a form repertoire beyond
bar and line (`references/form_repertoire.md`). Route here first for "does this look AI-made" and
"is every result the same template" questions; route to `publication-figures` for the mechanical
render, lint and journal-spec work once a form is chosen. A figure destined for a manuscript still
owes `publication-figures` its font-floor, legend and panel-label rules; this skill does not replace
that gate.

## Modes

**`detect`** (default for anything not explicitly yours to edit): run the tools and the catalog,
report findings with severity, propose fixes. No file changes. Use it for someone else's listing, a
published figure under review, or a quick "does this look AI-made" scan.

**`edit`**: apply the fix. For a PNG-only asset (thumbnail, composed detail page) there is no source
to edit in place: regenerate it from its own build script with the fix applied and re-audit. For a
matplotlib render script, make the smallest change that clears the flagged finding (swap the palette
call, crop the canvas, split a duplicated panel), never a rewrite. State which findings were fixed
and which were left. A single-hue colormap flagged as `default_palette` is a false positive to
report, not something to fix.

**`iterate`**: re-run the audit after a fix, up to 2 passes (a second pass clears what the first
missed; a third rarely finds anything new). Report "converged in N passes" or name what is left and
why.

Plain language is enough: "does this thumbnail look AI-made" is detect; "fix this render script so
it stops looking AI-made" is edit; "keep going until it is clean" is iterate. Use `edit` when a file
is named and the user wants it changed in place; otherwise default to `detect`.

---

## Job A: AI-tell audit and fix

1. **Run the tool chain** against the actual PNGs, not just the source code (paths are relative to
   the skills folder):
   ```bash
   python publication-figures/scripts/figure_ai_tell_audit.py out/*.png [--grid RxC]
   python publication-figures/scripts/figure_ai_tell_audit.py --render <render_script>   # text-overlap on a script
   python publication-figures/scripts/figure_lint.py <render_script>                     # static script lint
   python publication-figures/scripts/magic_number_lint.py --repo <figure repo>         # tuned-not-derived spacing
   ```
   Use `--grid RxC` only when the PNG is a composed multi-panel sheet (a contact sheet, a grand
   panel): it hashes each cell to catch a duplicated panel. Guess the grid from the layout; a wrong
   grid silently compares the wrong cells. Check each script's `--help` first, because flags can
   differ between versions.
2. **Cross-check against `references/tells.md`** for the tells no script can see. Read the picture
   (composition, not color) and go through section 2: same chart type repeated, identical card
   grids, panel-internal titles, decorative icons or emoji, over-annotation, uniform 16:9 hero, one
   accent color, dashboard look on a scientific result.
3. **Report** every finding with severity, the rule that caught it (tool name and rule, or "manual,
   tells.md section 2.x") and the fix. In `edit` mode apply it; in `detect` stop here.
4. **Refute before flagging.** A few shapes look like a tell and are not (below). Confirm the case
   does not match one before reporting `default_palette`, `pastel_overload` or "decorative icon"
   against a legitimate scientific rendering.

### Known false-positive shapes (do not flag)

- **A single-hue sequential or diverging colormap** (viridis, an electrostatic red/blue ramp, a
  heatmap) is shades of one hue. The `default_palette` rule is built to require 2 or more distinct
  hues matching one default palette's entries for exactly this reason. If a run flags a
  single-colormap figure anyway, that is a tool regression to report, not a real tell.
- **A PyMOL, ChimeraX or VMD molecular structure render**: cartoon secondary-structure coloring
  (spectrum, chainbow) is domain convention, not a "seaborn default" tell, even when it shares hues
  with a categorical palette. Judge the composition tells normally (a render can still sit in a
  drop-shadow card), but do not flag the molecule's own color scheme.
- **A raw instrument-output crop used as evidence** (a gel scan, a chromatogram screenshot, a
  fermentor log) is intentionally unpolished because the point is that it is the real output. The
  "raw-output crop" entry in `references/form_repertoire.md` exists because this is sometimes the
  correct choice.
- **An empty folder or a non-image file** passed to the audit script: report "nothing to audit";
  do not invent findings.
- **A very large image**: the audit downsamples to a small thumbnail for palette and whitespace
  checks regardless of source size, so it should not slow down or crash; if it does, that is a tool
  bug.

---

## Job B: Form variety

The goal: given the data shape and the message the figure or page must carry, propose 2-4 genuinely
different forms with the reason and the trade-off, then pick one, instead of defaulting to whatever
chart type was used last time.

1. **Classify the message**: compare, trend, distribution, relationship, composition, ranking,
   uncertainty, spatial structure, or workflow evidence. One figure can carry two (a time course
   that is also a comparison across conditions): name both.
2. **Rank candidate chart types** from the data's shape with the `publication-figures` advisor:
   ```bash
   python publication-figures/scripts/figure_advisor.py chart --x time --y continuous --series 3 --repeats 3
   ```
   Flag values are exact (`--x {category|time|continuous|ordinal}`, not `categorical`). A typo
   returns `(no match)` silently, which reads as "unusual data" rather than "you mistyped the flag".
3. **Widen past what the advisor ranks** using `references/form_repertoire.md`. It maps each message
   class to forms the advisor does not cover (dot or lollipop, slopegraph, small multiples,
   ridgeline, beeswarm with summary, dumbbell, diverging heatmap, waterfall, annotated table,
   before/after pair, raw-output crop). The advisor stays the ranking source for what it covers; the
   repertoire is additive, not a competing ranking.
4. **Check the set, not just the one figure.** If a folder of results is available, run
   `scripts/form_variety_check.py` against a manifest of chart kinds to see whether the whole set
   has collapsed onto one or two forms. This is the set-level version of steps 1-3; it does not
   replace picking each figure's form individually.
5. **State the trade-off before picking**: which form reads fastest at a glance, which preserves the
   raw distribution instead of summarizing it, which needs more caption text, and which one the
   target audience (a reader scanning thumbnails, a journal reviewer) already knows how to read.

### `scripts/form_variety_check.py`

Given a manifest (JSON or CSV with `file` and `chart_kind` per result, hand-classified by looking at
each figure and never guessed from the filename: a filename is not evidence of what a figure
shows), it reports the share of each `chart_kind` and flags when one form dominates:

```bash
python scripts/form_variety_check.py manifest.json [--threshold 0.6] [--min-n 3]
```

- `--threshold` (default 0.6): flag HIGH if one chart kind's share exceeds this.
- `--min-n` (default 3): below this many results variety is not meaningful; it reports "too few to
  judge" instead of a false HIGH.
- It handles an empty manifest, a one-entry manifest and a malformed row (missing `chart_kind`) by
  reporting the problem; it does not crash or invent a verdict.
- Exit 0 = not flagged or too few to judge, 1 = one form dominates.

The script does not infer chart type from pixels (an unreliable vision problem); it only adds up a
manifest someone already built. Building that manifest honestly is the real work.

### `scripts/deck_audit.py`

Structural audit of a `.pptx` read from its XML (needs `python-pptx`; no render, no network):
near-black ground, exhibits per slide, eyebrow labels and decorative numbering, title style
(topic label versus takeaway sentence), words per slide, font count, palette size. Thresholds are
calibrated in `references/slide_tells.md`. Exit 0 = no finding, 1 = at least one finding (HIGH,
MED or LOW), 2 = BLIND (unreadable file or no slides; never a pass).

```bash
python scripts/deck_audit.py talk.pptx [--json]
```

It measures what the XML states, so the rendered look still has to be checked by eye. A dark ground
or a rule line that is intended by the chosen theme is a decision to record, not necessarily a
defect.

---

## Bundled references

- `references/tells.md`: the tell catalog (how to detect each tell, tool rule or manual, and the
  fix), including the composition tells no script sees.
- `references/form_repertoire.md`: message to chart/layout form mapping, additive to the advisor.
- `references/slide_tells.md`: slide-deck tells (second-order defaults, argument structure), the
  human-deck baseline, and how to imitate a human design without cloning it.
- `references/figure_style_survey.md`: what published figures actually look like across fields and
  years (a measured corpus survey), used to set targets for hand-drawn figures.
- `scripts/form_variety_check.py`, `scripts/deck_audit.py`: described above.

## Reused from `publication-figures` (not duplicated)

- `publication-figures/scripts/figure_ai_tell_audit.py`: PNG-level audit (palette, tint, gradient, whitespace, pastel,
  colorblind collision, duplicate panel) and a render-mode text-overlap check.
- `publication-figures/scripts/figure_lint.py`: static render-script lint (raw legend calls, hard-coded hex or font
  size, descriptive titles, missing layout manager, savefig flags).
- `publication-figures/scripts/magic_number_lint.py`: flags spacing constants reached by nudging instead of deriving.
- `publication-figures/scripts/figure_advisor.py` (`chart` mode): ranked chart-type recommendation from a data profile.

## On-image text

For captions, labels or annotations baked into a figure or thumbnail, route the text through
`avoid-ai-writing` (including its Korean supplement for Korean text). This skill's catalog covers
what the reader sees as a picture, not prose tells in on-image text.

## Not this skill

- Journal figure-spec compliance (font floor, DPI, panel-label weight, legend placement) belongs to
  `publication-figures`.
- Rebuilding a figure from raw data or verifying it against a reference belongs to
  `publication-figures`.
- Creating an AI-generated schematic belongs to `publication-figures`; this skill judges the output
  of that route the same way it judges any other image.
- Prose and caption AI-isms belong to `avoid-ai-writing`.
