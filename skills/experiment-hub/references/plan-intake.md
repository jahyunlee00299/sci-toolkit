# Experiment-plan intake: required contents, decision rule, definition of done

Applies when a plan for an experiment arrives to be reviewed (handed in by a student or collaborator, or
written by you before a run). Reading the prose is not the check. A plan is complete when (a) somebody
else can run it without asking the designer a question, and (b) its outcome can only land on one side of
a line that was drawn **before** the run.

Every trap below is a common failure mode; the examples are illustrative, not data.

## 0. Two different completion criteria

| | Question it answers | Signed off |
| --- | --- | --- |
| **Plan DoD** | Can this be run unattended, and can its result be judged? | before the bench |
| **Run DoD** | Did it produce the deciding number, with its uncertainty? | after the bench |

A plan with no Run DoD is a list of steps. It comes back as "we ran it" with no verdict, and the next
plan is the same plan.

## 1. Required contents

### A. One deciding quantity and its pass line

- Write, before the run: the one number this run produces, and which side of which line it must fall on.
  Both in figures.
- **State why that unit.** When one phenomenon has more than one reported unit, use the unit the process
  binds on, not the unit the literature happens to report (e.g. specific activity per mg protein vs
  absolute rate per well when the assay runs in a fixed-volume well): the wrong unit can move the
  pass line by orders of magnitude.
- A pass line taken from a paper: confirm in the source what the denominator and conditions were. A value
  read from a summary is a second-hand copy; mark it as one.

### B. Compared axes and fixed variables, both enumerated

- List every axis compared inside one plate and every variable held fixed. If either list is missing, a
  confound survives. One line per axis: what gets discarded if that axis shows no effect.
- **Do not pin samples 1:1 to plate columns.** Column position and pipetting order then cannot be separated
  from the sample (typical symptom: activity drifts with assay order while the pre-assay OD is
  uncorrelated). Randomize sample position and check the readout against position before ranking variants.
- **Compare two methods inside one run, on one prep.** Run-to-run and prep-to-prep spread is routinely
  larger than the method difference being claimed; an unpaired comparison reads that spread as a method
  effect.
- **Check that the hypothesis's independent variable actually varied before calling it refuted.** If it
  barely moved, the result is *untestable*, not negative.
- **A step that applies equally to every arm is orthogonal to the decision**, so it does not belong on the
  comparison axis. Measure it once, separately, on the cheapest instrument that reads it.

### C. Does the measurement span the expected range

- **Name the instrument first and check it against the PASS LINE**, not the middle of the expected range.
  Every readout has a window where it resolves.
- Write the expected range of the deciding quantity first, then show the measurement carries information
  across all of it. A dilution ladder's lowest and highest steps must **bracket** the expected range.
- A detect/no-detect dilution ladder resolves only **near its transition point**, roughly the quantity per step
  volume (V / v_step). Compute that per step and check that one of them brackets the pass line. "Add a
  lower step" is not the check.
- A binary readout spends one bit per well; a count reads the quantity directly with relative error
  1/sqrt(C). Near a pass line, count.
- A saturating endpoint cannot rank anything (substrate exhausted in every well). To use an initial rate,
  dilute the sample so the reaction is still in its linear phase at the first read.
- Colony counts: plan the dilution so plates land at 30-300 colonies, and compute the control's DNA amount
  separately: a control at the experiment's DNA load is an uncountable lawn.

### D. Controls that make a zero interpretable

- Negative: is a condition where the deciding quantity **must** be zero on the plate? A well that separates
  "reagent not added" from "reagent inactive" is not optional.
- Positive: name which plate is the positive control. When the diagnostic plate is itself the positive
  control, say so in those words.
- **A positive control's selection medium follows the CONTROL's own marker, not the experiment's.** A zero
  on the wrong medium cannot be told from dead cells. Commercial control plasmids often carry a different
  antibiotic marker than your construct: confirm it before the plan is approved.
- One negative control **per compared axis and per selection medium** (two cell preparations on two
  antibiotics need four no-DNA plates).

### E. Record structure, fixed before the first readout

- The plan states the workbook's sheet layout. Every sheet the plan cites must exist in the delivered file.
- **Readouts are coded in three values: positive / negative / NOT-READ. Never a blank cell.** `COUNTIF`
  counts a blank (and an empty-string result such as `=IF(x="","",...)`) as 0, so an unread well is
  silently scored as a negative, the derived constant shifts, and a reported CI can end up excluding the
  corrected estimate. Mechanical check: `judgment_sheet_check.py`.
- Keep raw and converted values both, with the conversion written in the sheet.
- Fix the readout times. A plate read late is recorded as read late, not as read on time.

### F. The fail branch: the plan already carries the next move

- One paragraph: if the pass line is missed, what is suspected and where does the work go next.
- Name the causes already excluded upstream, so they are not re-tested.
- Without this, a failed run ends in "let's try again" and the same plate is designed twice.

## 2. Plan DoD: all seven, or it does not go to the bench

1. One deciding quantity and a pass line, in figures (A)
2. Compared axes **and** fixed variables, both enumerated (B)
3. The instrument is named and resolves **at the pass line**, not just across the expected range; dilution
   steps computed (C)
4. The must-be-zero well and the positive-control plate are named, each on its own selection medium (D)
5. Sheet layout, three-value coding and readout times are fixed (E)
6. A fail-branch paragraph (F)
7. A well-layout table: positions, not prose

## 3. Run DoD: all six, or the run is not finished

1. The deciding quantity came out **with its uncertainty** (CI, n, replicates), and the CI contains the
   point estimate. A CI whose upper bound falls below a later corrected estimate means the aggregation is
   broken, not that the biology moved.
2. The comparison closed inside one plate; it was not replaced by a between-run comparison
3. Pass/fail follows from the pre-registered line; the line was not moved after the readout
4. Zero NOT-READ cells remain, or the remaining ones are shown not to change the verdict
5. The negative control actually read zero
6. Raw data is in the shared record and every sheet the plan cited exists

## 4. Setting the deadline

Work backwards from the date the next step starts, not forwards from today:

```
plan submitted -> 1 day review -> 1 day revision -> fixed, before the next step begins
```

- **"Before it arrives" is not a deadline.** When the arrival date slips, the plan slips with it. Give a date.
- When the design frame was already handed over (plate composition, compared axes, positive-control plate),
  the plan is a fill-in, so 2-3 days is enough. When the designer has to choose the axes, allow a week.
- Check what else that person has open before setting it.

## Related

- `references/follow-up-design.md`: consistency rules when the new run is modelled on an earlier one
- `judgment_sheet_check.py`: mechanical check for the COUNTIF-over-blanks trap in E
- `lab-record`: the PROT/EXP/DISC/DEC records a finished run writes
- `verification-gates`: the mechanical gates a number passes before it is trusted
