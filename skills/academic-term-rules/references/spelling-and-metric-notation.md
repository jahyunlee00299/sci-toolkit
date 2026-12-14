## 15. American Spelling [Auto-detectable]

Use American spelling throughout (house style; follow the target journal if it differs). Apply to body, tables, captions.

| British | American |
|---|---|
| titre | titer |
| optimise / optimisation | optimize / optimization |
| characterise / characterisation | characterize / characterization |
| analyse | analyze |
| catalyse / catalysed | catalyze / catalyzed |
| colour | color |
| fibre | fiber |
| litre | liter (but unit symbol stays **L**, mL) |
| labelled / labelling | labeled / labeling |
| modelling | modeling |
| neighbour | neighbor |
| centre | center |
| sulphur / sulphate | sulfur / sulfate |

```python
SPELLING_PATTERNS = [
    (r'\btitre\b', 'titer'), (r'\boptimis', 'optimiz'), (r'\bcharacteris', 'characteriz'),
    (r'\banalyse\b', 'analyze'), (r'\bcatalys', 'catalyz'), (r'\bcolour\b', 'color'),
    (r'\bfibre\b', 'fiber'), (r'\blabell', 'labell→label'), (r'\bmodelling\b', 'modeling'),
    (r'\bsulph', 'sulf'), (r'\bcentre\b', 'center'),
]
# CAUTION: do not rewrite proper nouns / journal names / cited titles (preserve as published).
```

Stem regexes above are illustrative only: `\bcatalys` also matches *catalyst*, and `\banalyse`-style
stems miss *analyses* (a valid plural). A real checker should list explicit word forms and protect
quotes and citation lines.


---

## 16. Green-Chemistry Metric Notation

**E-factor**: italicize **only the *E*** — the symbol *E* is a variable; the rest is roman.

| Incorrect | Correct |
|---|---|
| E-factor (all roman) | *E*-factor |
| *E-factor* (all italic) | *E*-factor |
| sEF / cEF (italic) | sEF, cEF (roman — these are labels, not single-variable symbols) |
| PMI, AE, RME | roman (process mass intensity, atom economy, reaction mass efficiency) |

- Simple / complete E-factor: **sEF** (water-excluded) and **cEF** (water-included). Define both at first use.
- Catalyst-inclusive vs reagent-only basis must be stated explicitly in the table footnote.
- docx XML: italic only the `E` run — `<w:r><w:rPr><w:i/><w:iCs/></w:rPr><w:t>E</w:t></w:r><w:r><w:rPr><w:i w:val="0"/></w:rPr><w:t>-factor</w:t></w:r>`


---

## 17. Single Source of Truth (numeric consistency)

Body / table / figure values for the same labeled quantity (sEF, cEF, titer, yield, the cost metric, *ee*, …) must trace back to **one canonical rawdata file**. Never reconcile a conflict by editing one site silently. (See manuscript-pipeline Consistency Gate.)

- Body citation cluster ≤ 3; a paragraph that references "Table N" may not use a cluster.
- No reaction-arrow symbol `X → Y` in body text → use `-to-` / natural language instead (Scheme/equation/table figures are exempt).
