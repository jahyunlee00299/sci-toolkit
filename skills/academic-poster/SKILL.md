---
name: academic-poster
description: "Build, QC and review single-page conference posters at true print size (native-shape pptx, PNG/PDF render, one QC gate): your own results poster, a research-proposal poster with clearly labeled simulated data, or a review of an existing or student poster. Triggers: conference poster, poster review, poster size, poster from an abstract, research proposal poster. NOT movie/promo poster images (generate-image); NOT slide decks or poster-talk slides (journal-ppt)."
license: MIT
---

# academic-poster

One skill for a single-page poster: **build** it from a JSON spec into an editable pptx at 1:1 print size (1 pt on the slide = 1 pt
printed), **QC** it with one gate, **render** it so a human or Claude can LOOK at it, and **review** someone else's poster.
Needs `python-pptx` and `Pillow`; render needs PowerPoint (COM, Windows) or LibreOffice (`soffice`), PDF checks need PyMuPDF.
Build in a scratch folder, never straight into a synced cloud folder.

## Modes
| mode | when | input | lint set |
|---|---|---|---|
| (a) own results poster | house style `layout: stack` | spec JSON written from the paper; figures rendered from your figure scripts | results lexicon, numbers re-checked against the source |
| (b) proposal poster | a proposal with clearly labeled simulated data (`layout: proposal3`) | spec JSON + simulation script | proposal lexicon, SIM labels, Limitations, patent disclaimer |
| (c) review / QC | any pptx, including a student's | the file (+ `--review`) | the full rubric (`references/review-rubric.md`) |

## Procedure (build modes)
1. **Board size first.** Read the venue notice once; otherwise use a preset marked `confirmed: false` (QC prints `ASSUMED size`).
   `poster_spec.py presets` lists them. The landscape and square presets are QC-only in v1 (no builder layout).
2. Mode (b) only: agree the topic, board size and whether simulated data is allowed before designing; read `references/proposal-poster.md`.
3. Storyline as text first, checked against the word budget: `poster_spec.py check spec.json`.
4. Figures: render every panel at its placed size (>= 150 dpi at placed size; see the `publication-figures` skill). Reuse manuscript
   figures from their scripts, do not redraw them.
5. `build_poster.py spec.json --out build/poster_v1.pptx` (exit 1 = REFUSED with the words to cut).
6. `poster_qc.py build/poster_v1.pptx --spec spec.json [--gates]` (add `--sim-manifest` for proposals).
7. `render_preview.py build/poster_v1.pptx --dpi 40 --crops 3x4 --pdf`, then **view the PNG and the crop tiles** and judge the LOOK items.
8. Text gates: `--gates` runs `language-gate` (language and spelling; apply the `academic-term-rules` references by hand for nomenclature); before a mail or report deliverable also run
   `avoid-ai-writing` in detect mode only.
9. Numbers (yield, titer, kcat/Km, any figure entering the poster): re-verify each against its source; hand the QC output to the verifier.
10. Export the PDF from PowerPoint, then `poster_qc.py FILE.pptx --pdf FILE.pdf` (page size in cm, fonts embedded, stray fonts, image dpi).

Mode (c): `poster_qc.py FILE.pptx --preset a0_portrait --review --gates --out DIR` (without `--out` the report goes to
`./academic_poster_qc/<stem>_qc/`, never next to the input). The report (`qc_report.md`) lists AUTO items as PASS/FAIL and LOOK items for the
render. Student posters: reviewer edits live as tracked changes in the poster-text docx; accept them first, then compare by eye (an automatic
verbatim diff is not built). Write the review note in the template at the end of the rubric: positive first, reason plus suggested
wording; never auto-post.

## Hard rules
- **Cut words, never font size.** The builder never shrinks type; overflow is refused and it prints `over by N lines ~ M words`. Figures may shrink to 55% of
  their cell, text never. Absolute pt floors stay when the board size changes.
- Every run has an explicit size, latin font (Arial) and east-asian font (Malgun Gothic); sub/superscripts are baseline shifts (never Unicode
  subscripts: Arial has no glyph and PowerPoint falls back to Cambria Math); a literal `*` in text is safe (text is runs, markup only via `{"md": ...}`).
- Private data stays out of the repo: logos and the contact line come from the gitignored `prefs/lab.json` (`@prefs:lab.logo_left`,
  `@prefs:lab.contact`, see `prefs/lab.example.json`). Institutional e-mail and phone only; a personal mobile is a Q09 CRIT.
- Simulated data (mode b): label INSIDE the picture, `SIM-n` ids, inputs table with SOURCE or `ASSUMED`, no p-values/stars/n/error bars, fixed footer,
  `sim_manifest.json`, mandatory Limitations box, patent disclaimer whenever a patent number appears, no efficacy/novelty/freedom-to-operate/dose claims
  (`presets/lexicon.json`, negation-guarded). `draft: true` adds a watermark and `--final-export` refuses.
- A claim or number the skill cannot trace is flagged, not smoothed over.

## Exit-code contract (every script)
**0** pass (WARN allowed) | **1** at least one CRIT, or a refused build/export | **2** BLIND: unreadable or zero-byte file, a dependency import failed
(`qc_layout`, `caption_academic_lint`, PyMuPDF), sections unresolvable where a per-section budget exists, no render route, unreadable manifest.
**BLIND is never a pass.** A sibling-skill import that fails makes the dependent check report BLIND; it is never silently skipped. CRIT wins over BLIND in the exit code.

## Commands
```
poster_spec.py presets | check SPEC.json
build_poster.py SPEC.json --out OUT.pptx [--allow-grow] [--final-export]
poster_qc.py FILE.pptx [--preset P | --spec S] [--kind results|proposal] [--pdf F.pdf] [--review] [--sim-manifest M] [--redact NAME ...]
             [--final-export] [--gates] [--json] [--out DIR]       # writes qc_report.md, qc.json, poster_text.md
render_preview.py FILE.pptx|FILE.pdf [--dpi 40] [--crops 3x4 --crop-dpi 110] [--pdf] [--out DIR]
```
Checks: Q01 page/preset | Q02 font floors (role floors only for AP-named shapes) | Q03 overflow and word wider than its box | Q04 overlap, off-page, margin,
frame gap | Q05 effective dpi by kind (data WARN < 150 CRIT < 100; logo WARN < 150 CRIT < 72) | Q06 word budgets (sections by AP name, heading text or frame geometry,
else BLIND) | Q07 SIM labels, footer, manifest | Q08 claim lexicon and term/typo detector | Q09 privacy | Q10 caption label, numbers, reading order, caption lint | Q11 fonts |
Q12 placeholders | Q13 PDF | Q15 watermark/export | Q16 number trace | Q17 evidence chips, sim inputs, SIM statistics | Q18 patent disclaimer, Limitations.
Q03/Q04 wrap `journal-ppt/scripts/qc_layout.py` (imported by path from the sibling skill) with three corrections: a blank-ink picture overlap is INFO, a hyphen-aware
re-measure clears false overflow ("D-Glucose 6-phosphate"), and overflow into a colored band is WARN. `render_preview.py` uses PowerPoint COM on a COPY at the
poster aspect, then `soffice`, else BLIND.

## Spec in one screen
`{"schema":"academic-poster/spec/1","kind":"results|proposal","preset":"a0_portrait","title":..., "authors":[{"name","affil":[1],"presenter":true,"corresponding":true}],
"affiliations":[...],"contact":"@prefs:lab.contact","logos":{"left":"@prefs:lab.logo_left","right":"@prefs:lab.logo_right"},"sections":[{"id","heading","paragraphs":[...]},
{"id":"results","heading":"Results","grid":{"cols":2},"figures":[{"id","path","kind":"data|scheme|sim|logo|photo","caption":{"n":1,"lead":"...","body":"..."},"span":[1,1]}]}],
"takeaway":null,"qr":null,"limitations":"...","screen_date":"...","facts":[{"id","claim","value","source","tier"}],"draft":true}`. Text = run lists
`[{"t","b","i","u","sup","sub"}]`; a string is one literal run. Proposal extras: `figures[].sim_id/source`, `sections[].sim_inputs`, `paragraphs[]` as `{"runs","tier"}`
with tier `direct|indirect|hypothesis`. `overrides` sets `type.roles.<role>.pt` (checked against `allowed_pt` and `min_pt`). Complete working examples are in
`tests/fixtures.py` (`results_spec`, `proposal_spec`).

## Related skills
`journal-ppt` (decks, 16:9, owns `qc_layout.py`) | `publication-figures` (each panel at placed size, `caption_academic_lint.py`) | `academic-term-rules`
(term and nomenclature rules) | `language-gate` (language and spelling gate) | `avoid-ai-writing` (detect mode before a deliverable leaves) |
`avoid-ai-visuals` (template-look audit of the poster figures) | `generate-image` (promo or artwork images, not posters) | for generic pptx edits use python-pptx directly.

## Status and scope
Scripts about 2,700 lines, 41 pytest cases built on synthetic fixtures (pptx and PNG are generated in the tests; the tests skip with a reason when python-pptx
or Pillow is missing). **Not built:** abstract -> poster scaffold, automatic docx verbatim diff, landscape/square build layout, white-space grid check, contrast check.
Existing posters often carry low-dpi logos, small table text and off-slide boxes; QC reports them and never edits a user's file.

## Files
`scripts/{poster_spec,build_poster,poster_qc,render_preview}.py` (+ `qc_model.py`, `qc_text.py`, `_reuse.py`) | `presets/*.json` (`a0_portrait`, `us_36x48_portrait`,
`a0_landscape` and `square_48in` QC-only, `a0_portrait_proposal`, `a1_portrait`; all `confirmed:false`) + `lexicon.json` |
`references/{house-style,venue-specs,review-rubric,proposal-poster}.md` | `prefs/lab.example.json` | `tests/` (`python -m pytest tests`).
