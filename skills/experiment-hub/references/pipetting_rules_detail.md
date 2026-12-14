# Pipetting rules: detail

Moved out of SKILL.md to keep it under the size cap; the rules are unchanged.

- **R2b Levels are made by SERIAL dilution (default).** Make the HIGHEST level once from lab stock + water, then each
  lower level = a transfer from the next higher one + water, so no transfer is a tiny lab-stock draw. Make volumes
  are computed bottom-up (what the tubes of that level draw + the transfer for the next lower level + dead volume);
  every transfer and lab-stock draw should be >= 2.5 uL. Config `"serial_dilution"`: omitted or `"auto"` = every
  enzyme with >= 2 working-stock levels; a list of enzyme names limits it to those; `[]` = independent draws.
  Typo = WARN, wrong type = FAIL, a draw < 2.5 uL = WARN, < 0.5 uL = FAIL, a non-2-fold step = INFO. The recipe is
  written into the Pipetting Guide blocks 'TUBES TO PREPARE' and 'ENZYME PREPARATION' (A lab stocks with batch and
  total draw, B common cocktail, C working-stock / serial levels); `Enzyme Additions` marks the superseded
  independent-draw rows. Known gap: `pipette_count` still prices independent draws, so its enzyme lab-stock total
  differs slightly from the serial recipe; the Guide block is the bench truth.

- **Count the pipetting.** `python pipette_count.py config.json [--compare]`. Verdict for the bundled
  synthetic 11-tube design (`tests/synthetic_fixtures.py`, `ev_spec()`; every comparison below reads
  **A vs B**, A first): R2 does NOT reduce pipetting steps: **74 vs 88** (A neat stocks vs B equal volume;
  with the no-enzyme water-in-place default both get +2: 76 vs 90). The break-even is **about 28-36 tubes
  depending on how replicates are added (31 with one-tube increments)**; never when enzyme levels do not
  change. The sign flips when working stocks are reused across experiments (prep amortised, run phase only,
  A vs B: **61 vs 53**; 63 vs 55 with water-in-place) and for Bmin with each dilution counted as 1 step
  (A vs Bmin: **74 vs 72**). What B buys is accuracy, not fewer steps: additions below 1 uL 6 -> 0 and
  run-phase volume settings 13 -> 5 in that design. Run `--compare` before claiming "less pipetting". (doc)
