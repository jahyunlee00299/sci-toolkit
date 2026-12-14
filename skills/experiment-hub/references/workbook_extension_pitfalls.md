# Workbook extension pitfalls (Mode 10 regeneration)

## 1. Read the prior design before proposing a new one
Before designing a follow-up workbook, list the existing workbooks, generator scripts and config JSONs for
the same experiment id (pre-runs, variants). Read their condition rows, titles and Notes first. A fresh
proposal that ignores them tends to re-derive the existing backbone and to raise confounds the prior design
already removed (e.g. starting pH matched by titration on an enzyme-free mock). If a generator plus config
exist, edit the config and rerun; do not reverse-engineer from the xlsx. Also check the protocol record for
why an obvious shortcut was rejected (e.g. a solid reagent that cannot be made into a stock).

## 2. Silent fallbacks in the generator
A name lookup that falls back to a default without raising (yield denominator defaulting to 100 when the
named substrate is not found among the config substrates) yields a wrong number with no error. Hazards:
- A weighed solid reagent is not in the stock/substrate table, so naming it as the yield substrate silently
  resolves to the default.
- Older configs can have unresolved names that happened to equal the default; verify each existing config
  was right by value, not by luck, when changing the resolver.
Fix the generator: resolve through every component actually loaded (including mix components), raise on
failure, and give an explicit numeric basis for reagents outside the volume closure. Add a test for each new
path. When the limiting reactant is not the highest-concentration substrate, check the Data-sheet yield
denominator against the limiting reactant (yields can be capped structurally, e.g. at 50 %).

## 3. Self-review false findings
- openpyxl `data_only=True` on a freshly generated file returns None for every formula (no cached values
  until Excel recalculates). Recalculate via COM first; never read None as "value missing".
- When checking a cell, view the whole row/diagonal layout, not three neighbouring columns.
- When summing a column, exclude the Total column.
After a self-review has produced one false finding, re-derive the numbers a bench user will act on
independently (plain Python from the config) instead of trusting a second self-check.

## 4. Publish side effects
Publishing can leave a backup of an earlier build with the same experiment id in the Methods folder. Move
the backup out and re-list the folder afterwards, and separate breaks you created from pre-existing debt.

## 5. Runs the generator does not model
The generator models ONE start time, ONE total volume and ONE cocktail. A spike at a later time, tubes
started later, or a tube from an earlier phase is outside it. Build: the generator workbook for the tubes that start
together, plus hand-added bench sheets whose numbers are formulas pointing at generator cells (find rows by
label, never by number). Do not dodge a gate by renaming entries or inventing a dummy condition.

- **Cocktail trap.** An enzyme at the same level in every enzyme tube is pooled into the cocktail, so a
  second start time needs a SECOND cocktail made fresh; one cocktail for tubes started a day apart makes the
  comparison unfair. A spike of "the same enzyme" later is a FRESH dilution made that day, never the working
  stock from the day before.
- **Top level = neat lab stock, lower levels by 2-fold serial dilution.** Round the top level's g/L DOWN
  (`int(x * 1e4) / 1e4`): the generator refuses a working stock above the lab stock.
- **Text the generator writes goes stale** once the design leaves it ("N enzyme tubes", per-tube
  additions, lab-stock totals). Grey the generator sheets, put a REFERENCE ONLY banner in the title cell A1
  (a banner in a far-right cell is invisible), prefix `SUPERSEDED` on every stale block, and say at the top
  of the bench sheets that they win.
- **The bench sheets must hold by themselves** the lab-stock TOTAL per enzyme over all parts, the recipe (or
  at least the volume) of every freshly made reagent, a Run Log (actual start clock per tube, weighed
  masses) and a final-concentration line per start sheet. Keep premix draws at >= 2.5 uL by raising
  `premix.extra_rxns`. A weighed solid adds volume (about 0.7 uL for 1 mg of a typical salt): say so.
- **Changing the reaction volume of a built design**: rebuild from the config, never patch numbers. Use ONE
  total-volume variable (a constant derived from the volume can be hard-coded and silently turn a neat top level
  into a 1:1 working stock); check that serial-dilution transfers stay >= 2.5 uL (raise
  `dead_volume_uL`); a spike's dose is `c x v / (V_pre + v)` with `V_pre` = volume minus the samples
  already drawn; re-check `n x aliquot + dead <= total`.
- **openpyxl traps on a generated workbook**: `insert_rows` does NOT rewrite formulas (every sheet turned
  into `#VALUE!`), so never insert; put banners in a free cell. A merged cell is read-only. Write new
  sheets last, then recalculate and confirm 0 errors. A note text starting with `=` is stored as a formula.
- **Verification that worked**: own recompute from the config, an independent verifier on the arithmetic,
  and a second one on the experimental design. Design findings worth asking every time: a late
  addition to a stalled tube cannot show "the original component is exhausted" when the dose is far above the residual
  (use the post-addition slope, add a matched-dose arm); give every open-tube arm an evaporation control;
  count instrument injections x run time before committing; check one person can run the busiest hour.
- **Time-course runs** need a clock-time sheet built from ONE start cell (formulas `start + (tube-1) x gap
  + hours/24`), so a start that slips is a one-cell edit; header texts naming an hour are not formulas and
  must be edited with it. Ask for the start time before fixing clock times, and say that calendar reminders
  do not follow later schedule edits.
