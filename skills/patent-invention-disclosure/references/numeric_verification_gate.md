# Numeric verification gate (mandatory, non-negotiable)

## Why this exists

Placeholder-fill passes on invention disclosures can leave arithmetic that contradicts itself
and still survive a first "looks OK, has a footnote" review. Three classes recur:
- A stated average that is not the mean of the replicate values listed next to it (for example
  replicates 41.2, 43.8 and 39.6 average 41.5, not 45.0).
- A rate or productivity that does not equal the amount divided by the time stated beside it
  (36 kg over 8 h is 4.5 kg/h, not 6 kg/h).
- A free-energy or equilibrium figure that does not follow from the stated constant and
  temperature.
Any of these inside a **dependent claim's numeric limitation** makes the claim's factual support
false, which is patent-fatal (or at minimum grounds for rejection/invalidation once challenged).
Unsupported novelty assertions ("not previously reported") made before a prior-art search is
complete are a fourth, non-arithmetic class.

The recurring failure mode: a footnote/citation on a filled number can itself be fabricated or
copied from a different condition/version. **Checking "does this claim have a citation" is not
verification. Re-deriving the arithmetic is.**

## What the gate checks (and what it does NOT check)

`scripts/verify_numeric_claims.py` re-derives a claimed value from the *other* numbers stated
alongside it (yield from initial+final, productivity from titer+time, an averaged value from
its components, ΔG from Keq) and flags disagreement beyond tolerance (default 2%).

This is **internal arithmetic self-consistency only**. It cannot tell you whether a stated input
was itself the right value to cite — that needs cross-checking against the source
manuscript/rawdata cell, which is an independent reviewer's job, not this script's. Passing this
gate is necessary, not sufficient.

## When to run it

- After the Draft stage produces any numeric claim (§4 tables, §5 effects bullets, §7 실시예
  results) — build `claims.json` by hand listing every claim-critical number (anything that
  could plausibly become a claim limitation, i.e. yield/titer/ee/productivity/TTN thresholds).
- `--scan <docx>` is a recall aid for catching yield-triplet patterns in free prose — it will
  miss anything not matching its regex (different phrasing, tables, non-yield claim types). Do
  not treat a clean `--scan` result as proof the document has no arithmetic errors; it only
  proves the regex found nothing to check.
- Any UNRESOLVED result (division by zero, missing field, unknown claim type) is **not** a pass
  — it means the script could not check that claim at all. Investigate by hand.

## Escalation path when a MISMATCH is found

1. Do not silently "fix" the number to make the arithmetic self-consistent (e.g. changing a claimed
   percentage to the re-derived one without checking which of the stated numbers was
   actually wrong in the source).
2. Trace back to the source manuscript/rawdata cell for each of the three numbers independently.
3. If more than a one-line re-check is needed (e.g. the discrepancy implicates which experiment
   version/condition the number came from), escalate to an independent reviewer rather
   than resolving it inline — because a number entering a
   patent/manuscript/report is exactly the class of critical work that always gets independent
   re-verification, not a quick self-check.
4. Record the resolution (which value was wrong, why, source cell) — this is the kind of
   provenance note that should survive into the disclosure's changelog, not just fix-and-move-on.
