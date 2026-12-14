# Proof / Galley Stage Number Audit

The publisher has typeset the accepted manuscript and asks the corresponding author
to approve it, usually within 48 hours. **Approval is final — no further change is
possible.** This file is the audit that runs in that window.

## Why this is a separate stage

`manuscript_qc_checklist.md` is the pre-submission docx QC: it compares the
manuscript against its SSOT (rawdata, fit scripts, figure repo). At proof stage you
have **no SSOT access** — you have a PDF the publisher generated, and the only
evidence available is the printed values themselves. So the question changes from
"does the manuscript match its source?" to **"do the printed values reproduce each
other?"**

That inversion is the whole point. The errors that survive to proof are precisely
the ones humans cannot see by reading: a table footnote is read as a footnote, never
multiplied against an abstract three pages away.

A publisher's own production queries can miss a table header whose sample count
contradicts the Methods. Steps 1–7 below catch it; reading does not.

## Trigger

Any of: "proof", "galley", "page proof", "proof corrections", "Proof Central",
"교정지", "proof 확인", a publisher mail saying a proof is ready, or a 24–48 h
correction deadline on an accepted paper.

---

## Step 0 — Get the typeset PDF, not the DOM

Publisher proof portals are token-authenticated JS apps.
Scraping the editor DOM is unreliable and may be blocked outright.

1. Locate the download link's `href` (a `find`-style element query returns it
   directly — do not hand-walk the DOM).
2. `curl` it to a local file.
3. Parse with `pypdf`.

⚠️ **Never use the PDF text extraction to judge typography.** Extraction destroys
italics, small caps and ligatures, and glues units to numbers (`5m MH2SO4` for
`5 mM H2SO4`). Reporting those as manuscript errors wastes the author's deadline.
Use the extraction for **numbers, spelling and reference strings only**; anything
about rendering needs a visual check of the PDF itself.

🔴 **Do not click Submit, Approve, or Complete.** The corresponding author owns that
action. Read, download, and report.

---

## Step 1 — Re-derive every printed number from printed operands

Collect every derived quantity — N-fold, ratio, percentage, difference, titer,
TTN, yield × concentration — and recompute each **with a script, never mentally**.

The pass criterion is `academic-term-rules` §6a: the value must reproduce from the
operands **printed in this document**. Reproducing only from full-precision SSOT is
a failure at this stage, because a referee checks against the printed table.

```python
# one row per claim: label, computed, printed, does it round to the printed value
def chk(label, computed, printed, ok):
    print(f'[{"OK  " if ok else "MISMATCH"}] {label}: computed {computed} / printed "{printed}"')
```

Cross-multiply across sections deliberately: a table footnote against the abstract,
a caption against the results text. That pairing is where the surviving errors live.

Worked example: the Methods say "8 plots of 20 trees were measured", while the
header of Table 2 reads `n = 150` and its footnote correctly computes the mean
height change as (14.0 − 12.5)/12.5 = 12.0%. 8 × 20 = 160, not 150, so either the
header or the Methods sentence is wrong. Each statement reads fine in isolation;
they are wrong **together**.

## Step 2 — Back-solve the stoichiometric convention

For a moisture content, a recovery, an atom economy, or any ratio with a choice of
basis, recompute from the operands as printed and see which convention reproduces
the printed value.

Worked example: a sample weighs 40.0 g wet and 35.0 g after drying, and the table
prints a moisture content of 12.5%. That reproduces as (40.0 − 35.0)/40.0 on the
**wet basis**; the dry basis would give 5.0/35.0 = 14.3%. The Methods name the wet
basis, so the value is self-consistent — PASS.

Note what is *not* a finding: the proximate-composition column of the same table sums
to 98.0% because a minor fraction was not reported. Omitting a small unreported
fraction is a common table convention, so it belongs in the notes as an observation. It is not a
correction to request at proof stage.

## Step 3 — Cross-check rate constants against the prose

Where the text makes a quantitative claim about a constant printed in a table,
evaluate it.

Worked example: "after 48 h, 25% of the tracer remained" against the table's
half-life of 24 h → 0.5² = 25%. Exact agreement. This is strong evidence the numbers
came from a real calculation rather than being transcribed, and it is worth doing
precisely because it can only pass or fail cleanly.

A near-miss is not automatically an error: a stated recovery of 98% where the listed
loss steps compound to 96% may be explained by a recycled stream. Check whether the text
names such a second path before flagging.

## Step 4 — Decompose the sampling design

If a study reports a run count, factor it against the design described in the Methods.

Worked example: "144 runs" = 3 temperatures × 4 pH levels × 3 replicates × 4 days,
a complete factorial. A count that does not decompose, for example 140 with the same
factors, is worth a question.

## Step 5 — Spelling consistency by regex, not by eye

Collect the whole `-ize/-ise`, `-ization/-isation`, `-yse/-yze`, `-our/-or`
families across the document and compare counts. Journals accept either convention
but require internal consistency.

```python
ize = set(re.findall(r'\b[A-Za-z]{3,}iz(?:e|es|ed|ing|ation|ations)\b', flat))
ise = set(re.findall(r'\b[A-Za-z]{3,}is(?:e|es|ed|ing|ation|ations)\b', flat))
# strip natively-'-ise' words (promise, precise, comprise, otherwise, ...) before judging
```

🔴 **Exclude the publisher's own boilerplate.** A proof PDF carries the production
queries and instructions in its front matter, and those are written in the
publisher's house style. Counting them produces false findings — for example `organisation` and `summarises` from the
publisher's instructions on pages 2–3, while the manuscript's own text carries no British form.

Two occurrences of the same word in different spellings is the strongest signal:
`stabilisation` and `stabilization` in one manuscript.

## Step 6 — Verify flagged references against the source APIs

For every reference the publisher queries, check the **whole entry**, not only the
field asked about. The query tells you where someone already noticed something; it
does not bound the error.

- CrossRef: `https://api.crossref.org/works?query.bibliographic=<authors journal year>`
- OpenAlex: `https://api.openalex.org/works?filter=...` — use this for author-position
  questions ("is the surname of the 40th author right?"), since `authorships` is an
  ordered array you can index directly.

Worked example: suppose the publisher asks only for a missing page number on one
reference. The lookup returns an article number **and** shows the printed year is
wrong. Answering only the question asked would ship the wrong year.

Watch for compound surnames and diacritics, the two things typesetting most often
drops: `Van Example`, `Del Sample`, `Öztest` (printed as `Oztest`).

## Step 7 — Physical plausibility and units

Totals that should close, trends that should be monotonic, quantities that must not
be conflated (a mass fraction vs a mole fraction), and unit formatting.

Report what a referee could reasonably ask even when it is not actionable now. For
instance, a stated detection limit of 0.5 µg/L below the lowest calibration standard
(2 µg/L), with no statement of how it was extrapolated, will draw a question. That
needs new data, so it cannot be fixed at proof; the author should still know it exists.

---

## Reporting

Split findings into three groups, because they need different decisions:

1. **Must fix** — internal contradictions and factually wrong metadata. Give the
   exact replacement string to type into the proof system.
2. **Should fix** — consistency issues (spelling, diacritics) that do not touch a
   claim.
3. **Observation** — things a referee might ask that cannot be resolved without new
   data or a rewrite. State them, recommend leaving them.

For anything where two corrections are self-consistent, present both and say which
evidence favours which — do not silently pick one. In the plot-count case, keeping
n = 150 means changing the Methods sentence, keeping 8 × 20 means changing the header
and the standard errors; the field notebook settles it, but the author confirms.

Keep every re-derivation script. When the author asks "are you sure?", rerunning
beats re-arguing.
