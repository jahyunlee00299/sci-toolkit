# Proposal poster with clearly labeled simulated data (mode b)

For a research-PROPOSAL poster (course, grant pitch, early-stage idea) where no experiment has been run yet and any plot is a model
output built on stated assumptions. The poster must never let a simulated panel pass for a measurement.

## 1. Before you design
Ask once and record the answers in the job notes: board size and orientation (default A0 portrait 84.1 x 118.9, alt 90 x 120),
whether simulated data is allowed and must be disclosed (default: allowed ONLY if labeled), the evaluation rubric, language, and the
file format the printer needs. Do not build before the topic is fixed. Every unanswered item is an ASSUMPTION; list them in the hand-over.

## 2. Proposal vs results poster
| aspect | results | proposal |
|---|---|---|
| central claim | measured result with n and stats | justified gap + testable hypothesis + plan |
| evidence | own raw data, script-made figures | cited literature, prior-art screen, LABELED simulation |
| largest area | Results figures 40-50% | gap + approach + novelty about 55% |
| numbers | each traced to raw data | each traced to a cited source or flagged ASSUMED |
| verbs | showed, increased | propose, will test, is expected to |
| words | 300-950 | 400-700 (preset budget total 600, 90 per section, 40 per caption) |

Layout `proposal3`: header (72 pt title, max 3 lines, left aligned, full-width amber top strip "PROPOSAL - simulated panels labeled
SIM; no experiments performed"), optional takeaway strip, sections flowed into balanced columns, mandatory Limitations box,
fixed SIM footer. Section ids that need evidence chips: background, evidence, gap, hypothesis.

## 3. Simulated-data labeling (hard, lint-able; Q07, Q17)
1. Every simulated panel carries INSIDE the picture "SIMULATED (literature-based assumptions) - not experimental data", >= 20 pt on A0,
   amber strip. The builder pads the PNG with a blank top band so the strip never covers data (`reserved_strip: true` = the generator
   already reserved it, then the builder refuses when the top band has > 2% ink).
2. Panel ids `SIM-1`, `SIM-2`; a "Simulation inputs" table (`sim_inputs[]`: parameter, value, SOURCE as DOI/PMID or the literal ASSUMED).
3. No p-values, stars, n, or replicate-style error bars on simulated output (Q17 CRIT on `p <`, `n =`, `*`, `±`).
   Uncertainty = a labeled parameter-sensitivity band.
4. Never fabricate individual-subject data, images, gels or photos.
5. Fixed footer: "Panels SIM-x are model outputs under stated assumptions; no experiments were performed."
6. `sim_manifest.json` (`--sim-manifest`): `{"panels":[{"id":"SIM-1","labeled":true,"script_sha256":"...","seed":42}]}`; missing or
   incomplete = Q07 CRIT. The simulation is a reproducible .py anyone can rerun; numbers from a remote run stay provisional until reproduced.
7. If the venue disallows or is silent about simulation: a qualitative expected-outcome schematic without numeric axes.

## 4. Claim guards (presets/lexicon.json; CRIT on affirmative text, INFO when negated within 12 characters)
- Efficacy/safety: no "effective", "cures", "is safe", "improves outcomes", "extends survival"; use may / hypothesized / to be tested.
- Novelty: no "first", "novel route secured", "not studied"; write what was NOT identified in the searched sources (date, query).
- Patent: no "FTO", "no patent", "non-infringing"; only "initial public prior-art screen on <date>; not a legal opinion; claims,
  country and legal status not reviewed". Any patent number matching `(US|EP|WO|KR) \d{6,}` triggers the disclaimer
  (the builder appends it when `screen_date` is set; Q18 CRIT if missing). No hit is not no patent.
- Evidence tiers: tag each statement `direct | indirect | hypothesis` (`paragraphs[].tier` renders a chip prefix; Q17 WARN for an
  evidence-section paragraph without one). Direct = evidence in the system the proposal is about; indirect = a related system or
  species; hypothesis = no evidence yet. Never present indirect evidence as direct. No dose or interval recommendations.
- Mandatory Limitations text in the spec (`limitations`, <= 3 lines): the build fails without it, Q18 CRIT if absent on the poster.
- Every number: `facts[]` with source or `ASSUMED`; `claim_audit.md` is generated beside the pptx; Q16 WARN for an untraced number
  (re-verify each number against its source before printing).

## 5. Deliverables and revision
Files: editable .pptx at true size, print PDF (vector, fonts embedded, size checked in cm), screen PNG/PDF preview,
`sim_manifest.json` + simulation script + references, `claim_audit.md`. Revision: `_v1` -> numbered feedback list -> `_final`.
Order: brief -> text-only storyline -> figures -> build -> QC -> render and LOOK -> text gates (avoid-ai-writing detect only,
language-gate) -> v1. Internal drafts keep `draft: true` (diagonal watermark; `--final-export` refuses).
Privacy: no personal contact data in poster files or git; names passed with `poster_qc.py --redact` are checked by Q09.
