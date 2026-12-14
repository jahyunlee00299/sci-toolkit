# Extended axes: solver tolerance, readout, model constants, coupling, claim vs source

Loaded from SKILL.md. Axes 1-4 judge the **fitted** result. The axes here judge what surrounds
it: how robust a verdict is to the solver, how the numbers were *read*, the hardcoded constants
no fit ever inspects, and the comparison of a claim with its source paper. Model errors and
readout errors need separate checks because neither catches the other.

## Axis 4 addendum: solver-tolerance robustness

For any model with a **recycle or iteration loop**, the convergence tolerance is itself a
variable, and a verdict that holds only at the shipped tolerance is not robust. Non-monotonic
behaviour in a swept variable (a conversion rising, falling, then rising) is the tell: the loop is
landing on different fixed points.

First prove that the tolerance you set actually reaches the loop. Assigning a tolerance on the
top-level object can be a no-op when the tolerance of the inner loop was fixed where the
subsystem was built; the top object then reports the new value while the loop keeps the old
one. If 1e-6, 1e-7 and 1e-8 give byte-identical results, that is evidence the setter is inert,
not evidence of stability. A relative tolerance often dominates the absolute one and is never set.

Procedure: (1) set the tolerance; (2) read it back from the subsystem that iterates, not from
the parent; (3) loosen it deliberately and confirm the result moves; only then sweep. Report any
verdict that flips between tolerances as UNQUOTABLE; do not pick the favourable run.

## Axis 4b: readout discipline

Many errors happen *between* the data and the conclusion: reading a table, converting a unit,
formatting an output, generalizing a sweep. No fit-side check can see them. Run
`scripts/readout_gate.py` on any number you READ from a table, CONVERTED between units, COMPARED
against a threshold or GENERALIZED from a sweep (`--self-test` shows every class).

- **Table axes.** Confirm each column by quoting its header string, not by position or by which
  number "looks like a temperature". A table given as (flow rate, pressure)
  read as (pressure, flow rate) produces a false alarm of disagreement that is
  really agreement. A plausible-range check only helps when the two columns'
  ranges are disjoint; when both are 0-100 only the header text settles it.
- **Comparison direction.** Write the inequality out with both numbers before concluding.
  "20.5 % < 12.5 %, therefore no violation" has the sign backwards.
- **Conversions round-trip.** Convert back and land on the original. A reversed w/w to g per
  100 g water conversion gives a believable number that the eye does not catch.
- **Displayed is not actual.** Never conclude "equal" from formatted output: `%.1f` printed
  7.42 and 7.48 both as "7.4". Re-read the raw values before claiming equality.
- **Do not generalize from a fixed axis.** "All n=3 results are unquotable" needs the axes you
  generalize over to have been varied. State the scope you sampled, and if a sample point (a
  timepoint, a condition) was chosen arbitrarily, say so in the same sentence as the conclusion.

## Axis 5: model-constant legality (not just fitted parameters)

Axis 1 checks *fitted* parameters. A model also carries **hardcoded constants**: recoveries,
split fractions, distribution coefficients, efficiencies. They are never fitted, so no fit report
examines them.

- A constant that is a ratio must be checked against its own theoretical ceiling, which is
  usually a function of other state. In a toy A -> B model, a step that applies a fixed efficiency of 0.9 while the
  equilibrium of that step caps it at 0.7 hands every downstream unit more material than can exist.
- Ask for each such value what its ceiling is: recovery at most the thermodynamic maximum, yield
  at most the stoichiometric maximum, an effectiveness factor at most 1, a separation factor
  bounded by the relevant equilibrium. If you cannot name the ceiling you cannot validate it.
- A literature or patent constant must be checked in its OWN conditions before it is ported. A
  value can exceed the ceiling of the very experiment that reported it, and porting a number
  across a condition gap is how an unreachable constant enters a model wearing a citation.
- Guards written for one direction miss the other. A guard that returns early when a ratio exceeds 1 catches
  one direction only; read a guard's early-return conditions and ask which half of the failure
  space it never inspects.

## Axis 6: parameter coupling and shared-constant drift

When one physical quantity is written in **two places**, changing one silently desynchronizes
the model. Example: a temperature changed in the forward-rate function while the reverse-rate function keeps the old
temperature hardcoded, so the commanded value arrives as a different effective value and the predicted curve ends at
a plateau. The symptom looks like a physical limit; the cause is a duplicated constant.

- After changing any design variable, re-measure the DOWNSTREAM derived quantities, not just the
  variable you set. If you set a target and the achieved value differs, that gap is the finding.
- Prefer one class-level constant that both units read over two literals that happen to agree.

## Axis 7: claim-vs-source adjudication

Axes 0-6 judge a model number. This axis judges a **repo claim against a paper's text**, the step
that precedes them when an assumption is sourced to literature. A reference audit that declared
many claims CONTRADICTED produced false verdicts, all with one root cause: never checking whether
the two numbers measure the same thing. Run `scripts/claim_gate.py` on each verdict before
reporting it (`--self-test` shows the cases; exit 2 = BLOCK, 1 = CAUTION, 0 = PASS).

| Rule | Blocks | Example |
| --- | --- | --- |
| R1 measurand | CONTRADICTED across different measurands | a titer vs a yield |
| R1b scope-world | same label, different world | activity in a lysate vs in purified enzyme |
| R2 basis | w/w vs w/v, dry vs wet, per-feed vs per-product | 25 % w/w read against a w/v figure |
| R3 scope | one instance refuting a class | one organism's lactate dehydrogenase used to refute "LDH" in general |
| R4 search scope | "absent" claimed from fewer than two places | "no reference value" declared after reading one file |
| R5 quote | a verdict with no verbatim quote or locator | |
| R6 proximity | support by a nearby value | a value inside a range is not the claimed value |

- **`NO_SOURCE` means unverifiable, not false.** Never let it harden into "the claim is wrong"
  before the original is read; such verdicts can go either way once the paper is in hand.
- **A refuted justification is not a refuted number.** A value can survive while both narratives
  used to justify it fall. Report them separately: deleting a wrong rationale need not disturb
  the value, and conflating them forces a needless recomputation.
- **Check the source's own consistency before citing it.** A published rate constant
  above the diffusion limit fails its own physical bound; a peer-reviewed number is not
  automatically usable, least of all as grounds for discarding other benchmarks.
- **File names are not identity.** Confirm a source from its first page or DOI before it carries a
  verdict.

### Axis 7b: PDF identity (the citation can be right while the file is wrong)

A correct DOI does not mean you downloaded that paper: the DOI resolved to the right article,
the file name matched it, the manifest said success, and the stored PDF was an unrelated article.
Run `scripts/pdf_identity_check.py` before a corpus is trusted:

```
--pdf F --doi D            # one file against Crossref metadata
--manifest M --dir D       # every manifest entry that has a DOI
--sweep DIR                # everything, including files with no DOI recorded
--self-test
```

Identity is scored from combined evidence (DOI string in the text +3, title overlap +3/+2/+1,
first-author surname +2, journal +1, year +1; 5 or more MATCH, 3-4 SUSPECT, else MISMATCH). Year
or journal alone can never pass. Two failure modes a manifest cannot show: files with no DOI on
record fall outside every manifest-driven check (`--sweep` identifies them from the text), and a
wrong document type (book review, editorial, erratum, front matter), judged from the first ~600
characters only, because searching the whole text for "editorial" hits publisher boilerplate.
`NAME_WEAK` means the file name misleads about the content: not corruption, but rename it.
