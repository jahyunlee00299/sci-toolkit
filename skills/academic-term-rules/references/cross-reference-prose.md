## 10a. Internal Cross-Reference Prose [Auto-detectable, FLAG-ONLY]

**Do NOT refer to the manuscript's own numbered sections in running prose** — no
"Section 3.3", "in Section 2.4", "described in Section 2.2", "(Section 3.5)", "see Section 3.4".
Self-referential section numbering is fragile (breaks on renumber), reads as internal
lab-note bookkeeping rather than published prose, and most journals discourage or forbid it.

Fix by rewriting to name the *content*, not the section number:
- "the four substrates evaluated (Section 3.3)" → "the four substrates
  evaluated above" / "...evaluated (Fig. 4)" (point to the figure/table, or use above/earlier)
- "the engineered dehydrogenase described in Section 2.2" → "the engineered dehydrogenase described above"
  / name it directly ("the NADP⁺-active *Ec*Mdh variant")
- "rate equations described in Section 2.4" → "rate equations described in the Methods"
  / "(SI Eq. S2–S8)" when a concrete anchor exists
- "presented in Section 3.5" → "presented below" / "in the cost analysis"

Allowed anchors (keep): **Figure / Table / Scheme / Equation numbers**, **SI / Supplementary**
callouts (Fig. S7, Table S3, SI Note S1, Eq. S6), and generic named parts (**Methods**,
**Introduction**, **Supplementary Information**) *without* a number.

Detection regex (FLAG-ONLY — every hit is a rewrite candidate, author confirms):
```
\(?\bSections?\s+\d+(\.\d+)*\b
```
Exclude matches inside cited-reference titles or journal names (preserve as published).

---

## 10b. Methods Cross-References: information anchors only [Auto-detectable, FLAG-ONLY]

A Methods sentence says what was done and with what. It does not send the reader to a result.
Author rule (stated while revising two Methods subsections): Methods cite tables and
equations, and only the kind that carry information, never the kind that show what the step
produced.

**Keep in Methods** (information a reader needs to repeat or understand the step):
- parameter, reagent, primer, strain/plasmid and condition tables (Table 1, Table S1-type
  primer tables, a kinetic-parameter table);
- equation numbers (Eqs. S19–S22);
- schemes or diagrams of the setup or process routing;
- SI / Supplementary Methods sections (with their number when the manuscript numbers them).

**Remove from Methods** (they show a result):
- data plots: time courses, fit quality, calibration or composition figures, optimization surfaces,
  reactor profiles, gel images;
- tables of measured or modeled outcomes (yield, titer, unit cost, goodness of fit).

Test for every `Fig.` or `Table` call-out in a Methods sentence: does the cited item hold
information used to carry out the step, or does it show what the step gave? The second kind
goes. If a sentence needs the evidence behind a method choice (a media comparison, an
inhibitor test), state the condition in Methods and cite the evidence from Results or the SI
discussion of that result.

Worked examples:
- "its composition (Fig. 3a) was quantified by HPLC" -> drop "(Fig. 3a)"; Fig. 3a is the
  composition result and is cited in Results.
- "(Tables S1 and S2, Fig. S7)" -> keep the two parameter tables, drop Fig. S7 (progress-curve
  fits).
- "the effect of an additive was tested at 0, 10, 20, and 40 mM (Fig. S6)" and "washing ...
  (Fig. S8)" -> the plotted outcome is a result; keep the condition, move the figure pointer to
  Results.

Detection regex (FLAG-ONLY, run on the Methods section only; every hit is a candidate and the
author decides):
```
\bFig(?:ure)?s?\.?\s*S?\d+[A-Za-z]?\b      # any figure call-out in Methods
\bTables?\s*S?\d+[A-Za-z]?\b                # table call-outs need the information-vs-result judgement
```
Not flagged: Scheme, Eq., Supplementary Methods S#, Table 1.
