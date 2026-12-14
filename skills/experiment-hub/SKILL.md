---
name: experiment-hub
description: Integrated skill for experiment protocol management, condition optimization, experiment proposal, history recording, experiment comparison, and pipetting/reaction-matrix workbook generation (stock/final/volume calculations, master-mix grouping, sampling & dead-volume checks) and one-off dilution / top-up / C1V1 arithmetic via `reaction_matrix.py calc` (희석배수, 더 넣어야 하는 양). Use when planning, recording, or reviewing lab experiments, or generating a pipetting sheet / reaction matrix / 파이펫팅 시트. For analyzing data from completed experiments use lab-data-analysis; for statistical testing of results use stats-workflow; for primer/cloning design use primer-design.
license: MIT
---

# Experiment Hub

> **HARD RULES - pipetting workbooks (enforced by `reaction_matrix.py validate_config`)**
> Rationale: **accuracy first, step count second** - and a beginner must be able to follow the sheet.
> The tag after each rule names the check that enforces it: `check a`-`f` = the letters in
> `reaction_matrix._check_pipetting_rules`, `check 4` = canon-gate in `validate_config`; `(doc)` = not machine-checked.
>
> - **Pipette limits** (defaults = a lab whose smallest pipette is 2.5 uL). Any single pipetting action below
>   **floor 0.5 uL = FAIL, no xlsx**; 0.5-1.0 uL = WARN (comfort 1.0 uL). Config `"pipettes": {"floor_uL",
>   "comfort_uL", "resolution_uL", "max_settings_per_tube"}`. [check b]
> - **Same volume in every tube, as few distinct volumes as possible.** WARN when a component (incl. the DW
>   top-up) is added at more than one volume across tubes or a tube needs > 4 volume settings; the no-enzyme
>   control gets WATER in place of the enzyme additions (identical volumes, different liquid);
>   `"control_water_in_place": false` -> WARN (that control's single DW top-up is an odd volume). [check d]
> - **Volumes are shown rounded to 0.1 uL** (`pipettes.resolution_uL`); every tube is re-closed to the total
>   (by a DW row, or by its sub-mix volume where the water rides in the mix, next rule); the
>   concentration deviation from rounding is reported (WARN > 2 %, FAIL > 5 %). [check e]
> - **FLOW is the bench sheet; the water rides in the substrate mix.** `reaction_matrix.py` writes a first,
>   active `FLOW` sheet (`flow_sheet.py`, static values from `pipette_count`): TAKE OUT (total uL of every stock
>   for the whole run), PREP, RUN (numbered steps, tubes of identical volume grouped, enzymes LAST), sampling per
>   schedule, closure check. `"water_in_submix"` (default true) carries the smallest DW top-up of each
>   multi-tube sub-mix group inside the mix, so every tube gets the same few volumes (`false` = per-tube DW).
>   `"layout"`: `"flow"` (default; the five reference sheets stay in the file, hidden) or `"full"` (all visible).
>   A condition may carry its own `"timepoints"`. SCHEDULE / Run Log sheets are not added by default.
>   Detail: [references/flow_sheet.md](references/flow_sheet.md). Tests: `tests/test_flow_layout.py`.
> - **One reaction volume per workbook.** Every tube keeps the SAME `total_volume_uL`; never vary the volume
>   per tube (or add a per-condition volume) to make a small weighed solid easier to weigh. State the mass per
>   level and the balance resolution it needs instead. (doc)
> - **No DW top-up between 0 and the floor.** Such a top-up cannot be pipetted and is never dropped silently:
>   the common water in MM-A is lowered (by the floor) so every top-up is 0 or >= 0.5 uL and every tube still
>   closes to the total; a rounding residual of the same kind lowers the per-tube MM-A volume in 0.1 uL steps
>   (its buffer deviation is reported by the rounding check). [check e; generator + `pipette_count.py`]
> - **What is checked = what is actually pipetted.** Premix and sub-mix component draws, working-stock draws,
>   per-tube additions. **Cocktail exception:** enzymes pooled into a common cocktail (same level in every enzyme
>   tube, classified by `pipette_count.route_enzymes`) are checked by the cocktail volume per tube and their batch
>   draws, never by their per-tube share; enzymes added individually per tube keep the floor rule. [check b]
> - **MM-A margin** = n tubes + `"premix": {"extra_rxns": N}` (default 3). A larger N (e.g. 5) can put small
>   premix draws on the 0.1 uL grid and remove their rounding WARN. [check e reports the effect]
> - **R1 Common water in MM-A.** The MM-A premix carries the water every tube needs, sized so the tightest
>   tube closes with 0 uL top-up, or lowered by the rule above (`"common_water_in_mm_a": false` -> WARN; SKIP
>   when there is no MM-A). [check f]
> - **R2 Equal-volume working stocks (only where a level varies).** A diluted working stock exists ONLY for an
>   enzyme whose level differs between tubes (1x/2x/4x...). An enzyme held at the SAME level in every enzyme
>   tube goes into the common cocktail straight from its NEAT lab stock: no working stock, no dilution step, and
>   a per-tube share below the 2.5 uL pipette is fine because the cocktail volume per tube and the pooled batch
>   draws are what get pipetted and checked (do not put `equal_volume_uL` on such an enzyme). For the enzymes that
>   DO vary: **dilute with WATER**, not storage buffer - and every tube gets the SAME volume of its level's stock. One
>   physical enzyme at more than one volume = **FAIL** (0.5 % / 0.005 uL tolerance). "One physical enzyme" =
>   same `enzyme` alias, or same batch + same lab stock (`source_stock_gL`, else `stock_gL` x `dilution_x`), or
>   same batch + same name stem (`EnzX` / `EnzX_dil`); batch labels are compared stripped, case-folded, and
>   with `100001` == `"100001"`. Config `"equal_volume_uL"`; `reaction_matrix.py` expands such a spec itself. [check c]
> - **R2b Levels are made by SERIAL dilution (default).** Highest level once from lab stock + water, each lower level =
>   a transfer from the next higher + water; every transfer and lab-stock draw >= 2.5 uL. Config `"serial_dilution"`:
>   omitted/`"auto"` = every enzyme with >= 2 levels, a list limits it, `[]` = independent draws. The recipe is written
>   into the Pipetting Guide blocks 'TUBES TO PREPARE' and 'ENZYME PREPARATION'; the Guide block is the bench truth.
>   Validation levels and the known gap: [references/pipetting_rules_detail.md](references/pipetting_rules_detail.md).
> - **Surplus margins.** Every enzyme draw is made x1.2 (`SURPLUS`), plus a dead volume that is still in the vessel
>   after the last tube: `"dead_volume_uL"` for working stocks (default 8), `"cocktail_dead_volume_uL"` (default =
>   `dead_volume_uL`). A percentage overage scales with the tube count, a fixed dead volume does not (a large
>   cocktail with only a small fixed spare can run dry near the last tubes). A substrate sub-mix is made for n + 1 tubes (n + 2 from 10 tubes;
>   `"submix_spare_tubes"` overrides; an explicit `"submix_dead_volume_uL"` keeps a fixed-uL spare). MM-A is made for
>   n tubes + `premix.extra_rxns` (default 3).
> - **Waivers** `"allow_small_volume"` / `"allow_variable_volume"` must be exactly `true` plus a non-empty
>   `"..._reason"` string (on every entry of that enzyme); anything else is a FAIL ("malformed waiver"). [check a]
>   `allow_small_volume` waives only the sub-floor volume rule (and turns a 2-5 % rounding deviation of that
>   enzyme into a waived WARN); a rounding deviation > 5 % stays a FAIL. [checks b, e]
> - **Canonical constants** must agree with the registry (contradiction = FAIL). [check 4]
> - **Count the pipetting.** `python pipette_count.py config.json [--compare]`. R2 (equal-volume stocks) does NOT reduce
>   pipetting steps (bundled synthetic 11-tube design, A vs B: **74 vs 88**); what it buys is accuracy (fewer sub-microlitre
>   additions). Break-even, amortised-prep and Bmin figures: [references/pipetting_rules_detail.md](references/pipetting_rules_detail.md).
>   Run `--compare` before claiming "less pipetting". (doc)
> - **Not finished** until the Pipetting Guide has (a) 'TUBES TO PREPARE' (empty tubes to label), (b) 'ENZYME
>   PREPARATION' (A lab stocks with batch and total draw, B common-cocktail recipe, C working-stock / serial-dilution
>   recipe) and (c) the per-tube additions (cocktail uL, which working-stock level and uL), written in the real bench
>   order: MM-A and the varied reagents first, any reagent that must go in late kept separate, enzymes LAST.
>   `reaction_matrix.py` writes all of these; a hand-built sheet must have them too. The rounding-check and
>   pipette-count results are printed by the generator: report them in the reply. (doc)
>
> **Reference format**: `reaction_matrix.py` output IS the lab format (FLOW first, then 5 reference sheets: Reaction Matrix,
> Pipetting Guide, Enzyme Additions, Sampling & Fed, Data). Do not restyle it or build a "simpler" sheet by hand; if a copy made
> elsewhere looks different (e.g. a Pipetting Guide that stops after the per-tube table, without the TUBES TO
> PREPARE / ENZYME PREPARATION blocks), that copy is an older toolkit version: `git pull` and regenerate.

Records (protocol versions, run logs, discussion, decisions) are kept by `lab-record` — this skill designs and analyses; `lab-record` stores and links. Citation style: APA 7th with DOI (see lab-record §Citations).

## Mode Detection -> Execution

Determine the mode from the user request and execute the corresponding procedure.

| Mode | Trigger Example | Core Procedure |
|------|----------|----------|
| **1. Protocol** | "Create a protocol" | Confirm purpose -> Search method references (auto-call research-search) -> Write template -> Enter conditions |
| **2. Optimization** | "How to increase conversion rate?" | Current data -> Select objective/variables -> Choose strategy (OFAT/DoE/RSM) -> Generate experiment matrix |
| **3. Proposal** | "What should I do next?" | Gap analysis -> Literature reference -> Prioritized experiment proposals -> Link to Mode 1 upon acceptance |
| **4. Record** | "Record the results" | Structure conditions/results -> Detect outliers -> If same protocol exists, propose comparison |
| **5. Visualization** | "Draw a graph" | Data -> generate graph / Image -> extract data + auto-fit trendline |
| **6. Pattern Analysis** | "Why these results?" | Variable-result mapping -> Pattern classification -> Quantitative trendline analysis -> Per-variable interpretation -> Causality assessment |
| **7. Comparison** | "Compare with previous experiment" | Identify changed variables -> Result comparison table -> Calculate delta values -> Trend graph -> Analyze cause of difference |
| **8. Plan intake** | "review this experiment plan", a plan handed in by a student or collaborator, "what is the completion criterion" | [references/plan-intake.md](references/plan-intake.md) -> required contents A-F -> Plan DoD (7) before the bench, Run DoD (6) after -> `judgment_sheet_check.py` on any workbook that judges with COUNTIF/SUMIF. |
| **10. Reaction Matrix** | "Generate a pipetting sheet/workbook", "reaction matrix 만들어줘", multi-condition stock/final/volume table needed | Config JSON (stocks+enzymes+conditions+sampling+timepoints) -> `reaction_matrix.py` -> `validate_config()` (volume closure + concentration + sampling/dead-volume + R1/R2 pipetting rules + canon-gate registry check, blocks on FAIL) -> xlsx: FLOW bench sheet + 5 reference sheets (Reaction Matrix, Pipetting Guide, Enzyme Additions, Sampling & Fed, Data) + pipette count. See Mode 1a below — this is the default path for ANY pipetting-calculation workbook; do not hand-write openpyxl formulas for this. |

**Auto-chain**: Record(4) -> Comparison(7) -> Pattern Analysis(6) -> Visualization(5) -> Optimization(2)

Mode 10 is listed so a pipetting workbook is built with `reaction_matrix.py`, never hand-built with raw openpyxl. The numbering gap (9 unused) is kept so references to "Mode 10" stay valid.

> **Branching criteria**: Data/statistics = here (M6/M7), Mechanism/context/literature = lab-record (DISC M1/M2). Mode 1 output is saved as a `lab-record` PROT; Mode 4 output as a `lab-record` EXP.

---

## Mode 8: Plan intake

A plan is done when somebody else can run it and its result can only land on one side of a line drawn BEFORE the
run. Checklist, Plan DoD (7 checks, before the bench) and Run DoD (6, after): [references/plan-intake.md](references/plan-intake.md).
Follow-up designs modelled on an earlier run: [references/follow-up-design.md](references/follow-up-design.md).

- **A readout carries three values (positive / negative / NOT-READ) and never resolves to blank.** `COUNTIF` scores a
  blank, and a blank guard like `=IF(x="","",...)`, as 0, so an unread well silently becomes a negative.
  `python judgment_sheet_check.py <workbook.xlsx> [--sheet NAME] [--json]`: 0 = every counted cell resolves to a
  value, 1 = a counted cell resolves to blank, 2 = BLIND (no formulas / no cached values / no aggregations; ask for
  the Excel-recalculated original, never read 2 as clean). Tests: `tests/test_judgment_sheet_check.py`.
- Deadlines count backwards from the date the next step starts (submit -> 1 day review -> 1 day revision).

---

## Mode 1: Protocol -- Auto-search Method References

When writing a protocol, automatically search 3 categories to establish condition rationale:

| Category | Search Target | Applied Items |
|---------|----------|----------|
| Paper methods | Experimental methods from similar reaction papers | Reaction conditions, time, concentration |
| Analytical protocols | HPLC/GC/UV analysis conditions, kit manuals | Mobile phase, column, detection wavelength |
| Manufacturer datasheets | Enzyme/reagent optimal conditions | Optimal temperature/pH, activity units |

- Search results are **suggested defaults**, not forced
- If user selects different conditions, note as "changed from reference"
- Record source in protocol (for future citation)

Protocol format: ID ({protocol-id}), version, reference methods, materials, methods (step-by-step), analysis, safety/disposal, change history.

### Mode 1a: Generating a pipetting-calculation workbook -- mandatory verification

🔴 **Do not hand-write openpyxl formulas for a multi-component reaction matrix from scratch.** Use
`reaction_matrix.py` (Mode-10-style config JSON -> xlsx) as the default generator for any
protocol whose deliverable includes a stock/final/volume pipetting table. It computes every
component's volume from ONE consistent basis (the declared total reaction volume) and defines DW
as the residual, which makes the "wrong reference volume" bug class structurally impossible.

**Why this exists**: a hand-built pipetting xlsx can silently carry a wrong reference volume in a
buffer formula, putting reagents off target across every planned sample. `reaction_matrix.py` now calls `validate_config()` before writing any file and
refuses to generate (exit 1, no xlsx) if a hard check fails:

1. **Volume closure** — per condition, recompute every component's volume independently from
   stock/final/total (never trust a cached formula result) and confirm DW (the residual) is not
   negative. A negative DW means the recipe physically cannot fit in the declared reaction volume.
2. **Concentration re-derivation** — independently recompute each achieved concentration from
   stock x volume / total, not read back from the formula that produced it.
3. **Sampling / dead-volume headroom** — given `timepoints` and `sampling.volume_uL` (+ optional
   `sampling.dead_volume_uL`, default = max(10% of total volume, 5 uL)), confirm
   `n_timepoints x aliquot_volume + dead_volume <= total_volume`, and check `fed_diagnosis` feeds against the
   source condition's *remaining* volume after its own timepoints. Without this a design could ask for more
   sample than the tube physically holds and nothing would flag it.
4. **Canonical constants** -- `canon_gate.py` checks the config against a canonical-constants registry
   (decided stock/final concentrations, batch labels, enzyme stocks); a contradiction is a FAIL that blocks
   like the checks above, a differing per-experiment working stock is only a WARN, and a config that names
   no registry field is BLIND (shown, never a pass). Standalone on any xlsx Params sheet or config:
   `python canon_gate.py FILE...` (exit 0 / 1 / 2, 2 = BLIND). Registry lookup (first hit wins, `--registry`
   overrides): `$LAB_CANON_REGISTRY` -> `canonical_constants.toml` next to the checked file -> one next to
   `canon_gate.py` -> `canonical_constants.example.toml` (synthetic, ships with the skill: copy it and put your
   own decisions in); none found = BLIND, exit 2. A new decision about a constant goes into the registry first.

Run it directly: `python reaction_matrix.py config.json output.xlsx` — validation output
prints before generation; a FAIL blocks the file from being written at all.

**Design outside the config shape** (e.g. a saturated-stock blend): hand-built formulas are allowed only if the
three checks above are re-run by hand in a throwaway script and the bench workbook is checked independently.
**Publishing** to a Methods folder (`LAB_METHODS_DIR`) is optional; exit 3 = NOT published, say so.
Full procedure for both: [references/workbook_generation.md](references/workbook_generation.md).

### Mode 1b: one-off pipetting / dilution arithmetic -- `reaction_matrix.py calc` is the only path

Every volume, top-up, C1V1 or dilution-factor number that goes to the bench comes from
`reaction_matrix.py` (workbook for a design, `calc` for a one-off), never from prose arithmetic; quote the
printed formula line in the reply. Exit 2 = impossible as posed: report it, do not pick a number.
Commands, the restate-first rule and the DF rules: [references/calc_arithmetic.md](references/calc_arithmetic.md).

**Enzyme level names are g/L, never "1x"/"4x"**: a config level key is `"2 g/L"` and the condition references that
same string, so one number cannot acquire two names (a level called `1x` while the title said "fixed x4" left a
verifier unable to say which was the baseline; no registry gate catches it). `"0x"` is the one exception: it is the
hardcoded "no enzyme" sentinel in `pipette_count.py` and `equal_volume.py`; do not rename it.

**Suggested workbook convention**: put every fixed-concentration component (buffer, salts, fixed cofactors) into ONE premix (MM-A): mark them `"type":"buffer"` in the config, never `cofactor`. Only the varied reagents change per tube; the water is split into the common water in MM-A and a per-tube DW top-up (R1). Enzymes held at one level in every tube = one common cocktail (surplus convention everywhere: see the Surplus margins rule in the box above), added LAST in a fixed staggered order; solids weighed per tube go in first.

**R1/R2 workflow**: the rules, waivers and the pipette-count command are in the HARD RULES box at the top of this file. Config with `"equal_volume_uL"` per enzyme -> `python equal_volume.py spec.json expanded.json` (one pseudo-enzyme per level; `canon_gate` still checks the undiluted `source_stock_gL`; `"diluent": "water"`) -> `python reaction_matrix.py expanded.json out.xlsx` (or pass the spec directly: `reaction_matrix.py` expands it). A level's working stock = `rxn_gL x total_volume / equal_volume_uL` and must not exceed the lab stock; when the top levels of several enzymes need large volumes, the equal volumes can overfill the tube (`pipette_count.py` reports INFEASIBLE) - then use one cocktail per condition from the lab stocks (`--cocktail per_condition_direct`). Worked example: `ev_spec()` in `tests/synthetic_fixtures.py`. Every downstream formula must reference the total-volume cell, never a literal volume. After editing, recalculate with the timeout-guarded `excel_com_guard.py` (see "Pipetting Workbook Verification" below; never a bare win32com call that can hang on a dialog) and compare with an independent Python calculation.

---

## Mode 2: Optimization Strategy Selection Criteria

| Condition | Strategy |
|------|------|
| 1-2 variables, clear bottleneck | OFAT |
| 3-4 variables, interaction suspected | Full/Fractional Factorial DoE |
| 3+ variables, optimum search | RSM / Central Composite Design |

Output: optimization variables (range/current value), experiment matrix (conditions per run + objective), estimated experiment count/duration.

**DoE mode defers to `doe-and-replication`.** For a factorial / fractional / Plackett-Burman / CCD design, a seeded run table, run-order and 96-well plate randomization, or "how many replicates" (technical vs biological, pseudoreplication), generate the matrix there first; then bring the run table back here for the pipetting workbook (Mode 10). This mode keeps only the OFAT-vs-DoE-vs-RSM choice above.

---

## Mode 5: Trendline Auto-selection Rules

| Data Pattern | Trendline Type |
|------------|-----------|
| Monotone increase/decrease | Linear regression (y = ax + b) |
| Saturation/plateau curve | Nonlinear (Michaelis-Menten etc.) |
| Optimum point exists | Quadratic polynomial |
| Exponential change | Exponential fit |
| Points < 3 or R-squared < 0.5 | No trendline |

Required output: equation, R-squared, key points (maximum/saturation/inflection point).

---

## Mode 6: Pattern Classification Criteria

- **Increase** (positive correlation): linear / diminishing returns
- **Decrease** (negative correlation): linear / threshold collapse
- **Optimum**: left-right symmetric/asymmetric
- **Plateau/Saturation**: saturation reached vs reaction-limited
- **Outlier**: experimental error vs new phenomenon

Causality strength: 5 stars (dose-response + mechanism + reproducibility) to 1 star (insufficient data)

---

## Pipetting Workbook Verification (win32com-hang-safe)

Never re-open Excel via win32com for every check (a modal dialog hangs COM forever). Stage 1 =
`pipetting_checks.py` (openpyxl only); stage 2 = one `excel_com_guard.py` pass under a subprocess timeout.
Driver: `verify_pipetting_workbook.py CONFIG.json [--recalc] [--timeout SEC]`. Structural guards run first:
`cache_freshness_guard → formula_validity_guard → constant_formula_guard → dead_input_cell_guard`, then the
numeric checks. 🔴 Four editing rules: prove a downstream cell moved after an input change; an openpyxl save
voids every earlier COM-recalc claim; never write a note as text starting with `=`; back up the
Excel-recalculated record, not the working copy. Full text, measurements and the guard table:
[references/workbook_verification.md](references/workbook_verification.md).

## Extension pitfalls

Extending or regenerating a workbook (read the prior design first, silent yield-basis fallbacks, self-review false
findings, runs the generator does not model: second start time, late addition, tube from an earlier phase): [references/workbook_extension_pitfalls.md](references/workbook_extension_pitfalls.md).

## Skill Integration

- Mode 1 protocol -> `lab-record` PROT (`new prot`; method change = new version)
- Mode 4 record -> `lab-record` EXP (`new exp --protocol <protocol-id>@vN`)
- exp:log -> `lab-record` DISC M1 interpretation
- exp:pattern -> `lab-record` DISC M2 comparison
- `lab-record` DEC.next kind protocol -> protocol generation (Mode 1)
- experiment proposal (M3) -> research-search for literature (M1)
- exp:result/viz -> manuscript-pipeline Results/Figure
- ms:revision -> additional experiment protocol (M1) trigger
- cloning/mutagenesis needed -> primer-design (design the primers)
- sequencing result came back, or "is this variant saved anywhere" -> sequence-verification
  (read residues out of the maps, build the expected-sequence reference, check that the
  sequencing primer reaches the mutated position before ordering)

## Biotechnology Experiment Specialization

- **Enzyme reactions**: Substrate preparation -> enzyme addition -> reaction -> sampling -> analysis
- **Multi-enzyme cascade**: Optimal condition matrix per enzyme
- **Whole-cell catalysis**: Includes OD, permeabilization, aeration conditions

## Notes

- Optimization proposals are statistical suggestions; experimental validation is mandatory
- Always note that trendline extrapolation has low reliability
- Graph-to-number extraction is approximate; consulting original data is recommended

User request: $ARGUMENTS
