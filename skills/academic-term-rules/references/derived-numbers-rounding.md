## 6a. Derived numbers must reproduce from the PRINTED operands [Auto-detectable, FLAG-ONLY]

Any ratio, fold-change, percentage, or difference stated in the text must be reproducible by a
reader using only the values **printed in the same document** (Table, Figure, or text). The reader
cannot see the full-precision source, so a derived number that only reproduces from the SSOT is,
to them, simply wrong.

This does NOT replace the SSOT rule (§17) — the two are different layers:

| Layer | Source of truth | Purpose |
|---|---|---|
| Verification / internal reporting | SSOT full precision (lmfit, script output) | is the number correct at all |
| Number printed in the manuscript | operands as displayed in the same document | can the reader reproduce it |

**When the two paths disagree after rounding, one of the two MUST be changed — never leave them
disagreeing.** Pick by which precision is free to move:

- **(a) raise the table's displayed precision** by one significant figure so both paths round to the
  same value. Use when the extra digit is physically meaningful and the journal/table style allows
  it.
- **(b) restate the derived value as computed from the displayed operands.** Use when the display
  precision is fixed by measurement precision or journal style.
  (`2.00 / 0.30 = 6.667 → 6.7`; the full-precision `2.0049 / 0.3049 = 6.576 → 6.6` must NOT be
  printed while Table 2 still shows 0.30.)

**Forbidden**: printing the full-precision derived value while leaving the operands at fewer digits.

**Scope**: manuscript body, abstract, captions, **and response-to-reviewer / cover letters** — a
reviewer checks a rebuttal number against the printed table, not against the raw fit.

**Self-check after writing any derived number** (do it at write time, not in QC):

```python
# FLAG-ONLY patterns — every hit needs a manual recompute from the printed operands
DERIVED_NUMBER_FLAGS = [
    r'\d+(?:,\d{3})*(?:\.\d+)?[-\s]fold',        # 5.4-fold, 1,000-fold
    r'(?:increased|decreased|improved|reduced)\s+(?:by\s+)?\d+(?:\.\d+)?\s*(?:%|-fold|times)',
    r'\bratio\s+of\s+\d+(?:\.\d+)?',
    r'\d+(?:\.\d+)?\s*(?:%|times)\s+(?:higher|lower|greater|faster|more|less)',
]
# For each hit: recompute from the operands AS PRINTED, round to the derived value's
# displayed precision, and require equality. Log operand source (table/cell) with the result.
```

### 🔴 Round with ROUND_HALF_UP — never Python's bare `round()`

Python's `round()` is **banker's rounding**: it breaks an exact tie toward the even digit, so
`round(3.25, 1)` is `3.2`, not `3.3`. Manuscripts round half **up**.

**Two separate traps, and the second is the one that actually bit.**

```python
from decimal import Decimal, ROUND_HALF_UP

def round_half_up(x, places):
    q = Decimal(1).scaleb(-places)                 # places=1 -> Decimal("0.1")
    return Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP)
```

**Trap 1 — banker's rounding on a true tie.** `round(2.5) == 2`, `round(0.125, 2) == 0.12`,
`round(1.005, 2) == 1.0`. All three disagree with what a manuscript prints. Always use
`round_half_up`.

**Trap 2 — 🔴 retyping the quotient instead of computing it.** A `3.3-fold` value can be
called a §6a violation because the check evaluated `round(3.25, 1)` → `3.2`. But the operands give
`0.78 / 0.24 == 3.2500000000000004`, which is **not** a tie, and even bare `round()` returns
`3.3`. The false positive comes from **typing the rounded intermediate `3.25` into the check**
rather than dividing the printed operands. The manuscript was correct.

```python
round_half_up(0.78 / 0.24, 1)  # -> Decimal('3.3')   ✅ compute from the operands
round(3.25, 1)                 # -> 3.2              ❌ retyped intermediate + banker's
```

So the rule is **both**: divide the operands *as printed* in the same expression, and round
with `ROUND_HALF_UP`. Never let a hand-copied intermediate enter the check: it is the "number came from the wrong place" failure the SSOT rule guards against, just three digits wide.

Use `Decimal(repr(x))`, not `Decimal(x)`: the latter takes the exact binary expansion and can
tip a genuine tie the wrong way.

**Before reporting any derived-number mismatch, recompute it this way.** If the two paths
disagree, there is no finding.

### Basis and source traps for quoted numbers

- **Quote a quantity on the basis the SSOT states, one basis per sentence.** `g/kg as purchased` and `g/kg dry weight` differ by the moisture gross-up, and a sentence mixing the two reads inverted until one basis is used throughout; check that table headers carry the same basis as the text.
- **eQuilibrator returns a transformed standard reaction Gibbs energy (dG'0), not K'eq**: it needs pH, ionic strength, temperature AND pMg, and carries a covariance-matrix uncertainty. Do not write `K'eq fixed at the eQuilibrator estimate` without the pMg and the error; keep subscripted K'eq out of replacement strings so run formatting is not reset.

### 🔴 Check a unit pair BOTH ways, and audit every pair once one is wrong

A printed `mM (g/L)` pair can reproduce in one direction and fail in the other, so a one-direction
check passes a wrong number. Example: a printed `9.00 g/L` for 50.0 mM of a hexose is wrong
forward (`50.0 × 180.156 / 1000 = 9.0078 → 9.01`) while the reverse direction reproduces fine
(`9.00 → 49.96 → 50.0`), which is why it survives a reverse-only pass.

So: **recompute forward AND reverse from the operands as printed, with ROUND_HALF_UP.** And when one
pair turns out wrong, **audit every mM↔g/L pair in the main text and SI in the same pass**: a
single-site fix leaves the others in place.

Report the operand source alongside every derived number (file/table + cell + formula +
intermediate value) so a wrong-layer input is visible on sight.
