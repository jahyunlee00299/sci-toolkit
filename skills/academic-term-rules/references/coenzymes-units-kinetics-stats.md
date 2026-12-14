## 3. Coenzyme and Chemical Nomenclature

**Coenzymes**: NAD⁺, NADH, NADP⁺, NADPH (superscript+ required) / ATP, ADP, AMP / FAD, FADH₂ / CoA

| Incorrect | Correct |
|---|---|
| NAD+, NADP+ | NAD⁺, NADP⁺ (superscript) |
| nadph | NADPH |
| AcP (informal) | acetyl phosphate (AcP) — full name at first mention |

**Chemical formula subscripts**: CO₂, H₂O, H₂O₂, O₂, Mg²⁺, Ca²⁺, Fe³⁺, NH₄⁺

**Substrate/Reagent abbreviations**: Full name + abbreviation in parentheses at first mention

---

## 4. Unit Notation [Auto-detectable]

| Incorrect | Correct |
|---|---|
| ul, uL | µL |
| ml | mL |
| uM, UM | µM |
| ℃ (Unicode symbol) | °C |
| 30°C (no space) | 30 °C |
| hr, hrs | h |
| min. | min |
| RPM | rpm |
| 50mM (no space) | 50 mM |

**Number-unit spacing rule**: Always include space — "50 mM", "30 °C", "6 h"

---

## 5. Enzyme Kinetics Notation

| Term | Correct notation | Note |
|---|---|---|
| Michaelis constant | *K*m or Km | KM, km, kM non-standard |
| turnover number | *k*cat or kcat | Kcat error |
| maximum velocity | *V*max or Vmax | vmax, VMAX error |
| catalytic efficiency | *k*cat/*K*m | kcat/Km |
| Hill coefficient | *n*H | nH |

🔴 **A kinetic symbol can keep its italic letter and lose its subscript, and every gate can still
pass.** The shape is an italic `K`/`k` run followed by a PLAIN run that begins with the subscript
text: `K` + `m (0.50 mM; Table S2)`, `k` + `cat, turnover number`, `k` + `La, volumetric oxygen`.
An italic-token checker has an italic axis and no subscript axis, so it reports CLEAN. The slip
usually happens while typing a footnote list (an `Abbreviations:` footnote whose later entries
are fine), not as a systemic failure. Check it per RUN in the XML: for each match of
`K\s?m|k\s?cat|V\s?max|k\s?La`, require an italic run for the leading letter AND a
`w:vertAlign w:val="subscript"` run for the rest. The repair is formatting-only, so the proof is
that the accept AND reject plain text both hash equal to the parent's.

🔴 **Before repairing one, count how the document sets the SUBSCRIPT run: the main text and the SI
can disagree, and the rule on this page is not the tie-breaker.** IUPAC puts only the symbol
letter in italic (*K*m, roman `m`), but a document's own convention outranks this page (section 7
item 2b). A main text and its SI can use roman subscripts in one place and italic in another. Take the convention
from the **same paragraph** as the symbol being repaired, not from a global census, and report the
split instead of unifying many sites on your own: that is an author decision.

Two further details: a species prefix inside a subscript keeps its italic (*k*d,*Xx*Pgk: the `Xx`
run stays italic, `d,` and `Pgk` are roman), and a **trailing space is never pulled into the
subscript span** (same reason as section 7 item 2c for italics: the span must not end on a space).

Inline symbols stay as formatted RUNS; only DISPLAYED equations become OMML (section 18). Do not
"upgrade" an inline *K*m to an equation object.

---

## 6. Statistical Notation [Auto-detectable]

| Incorrect | Correct |
|---|---|
| mean ± standard deviation | mean ± SD |
| n=3 | *n* = 3 |
| n=3 (repeat type not specified) | *n* = 3 independent experiments |

- *n* is italic (statistical variable) — same rule as *p*, *t*, *F*
- p-value: *p* < 0.05 (italic p recommended, space before/after operator)
- Test method explicit: "Student's t-test", "one-way ANOVA + Tukey's HSD"
- Error bar definition explicit: SD, SEM, 95% CI
