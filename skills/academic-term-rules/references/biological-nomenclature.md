## 1. Biological Nomenclature

- Genus·Species (*Genus species*): **Italic**, genus capitalized, species lowercase
  - First mention: *Escherichia coli*, thereafter: *E. coli*
- Strain code: No italics needed — BL21(DE3), K-12
- Species name alone forbidden: "subtilis" → "*Bacillus subtilis*"

| Incorrect | Correct |
|---|---|
| E.coli | *E. coli* |
| Bacillus subtilis (non-italic) | *Bacillus subtilis* |
| B. subtilis (first mention) | *Bacillus subtilis* |

---

## 2. Gene and Protein/Enzyme Nomenclature

**Gene name**: Italic, lowercase — *lacZ*, *adhE*, *ptsG*

**Protein/Enzyme name**: No italics, capitalized or all caps — LacZ, GDH, LDH

Species origin prefix (italic for genus abbreviation):

| Prefix | Organism |
|---|---|
| *Bs* | *Bacillus subtilis* |
| *Ec* | *Escherichia coli* |
| *Ps*/*Pf* | *Pseudomonas* sp. |
| *Sc* | *Saccharomyces cerevisiae* |
| *Lp* | *Lactobacillus plantarum* |

- Full name required at first mention: "*Xx*GDH (glucose dehydrogenase from *Xxxxx yyyyy*)"
- Enzyme common name: lowercase — glucose dehydrogenase / Abbreviation: uppercase — GDH
- EC number: EC 1.1.1.47 format
- Tagged proteins: tag NOT italic (MBP-, His-), prefix italic (*Ec*), name not italic (Mdh)

**Sugar/molecule configurational prefix D-/L- : roman (NOT italic).** The stereodescriptors
D- and L- on sugars and metabolites are set upright — D-glucose, D-Glc, L-lactate,
D-fructose, D-Fru. Do NOT italicize the D/L (common mistake: confusing it with the
italic genus-origin prefix above). A two-letter genus-origin prefix stays italic; the
configuration prefix D/L stays roman. (matplotlib: write `'D-Glc'` plainly; never `$\it{D}$-Glc`.)

🔴 **Write a plain capital `D-`/`L-`; do NOT convert a manuscript to small capitals.** IUPAC
sets these descriptors in small capitals (ᴅ-glucose) and many biochemistry journals print them
that way, so "roman" above means *upright, not italic* — it does not mean the author must
produce the small-cap glyphs. Publishers apply small caps at typesetting from a plain capital,
so a conversion pass costs a few hundred edits and buys nothing (a manuscript with plain, non-italic `D-`/`L-` prefixes does not need the pass).
What still matters is the rule above — never italic, and consistent across Main, SI and figures.

---

### 2a. Three layers of naming an enzyme — name the layer the sentence is about

🔴 An all-caps bare abbreviation and a genus-prefixed name are **not** the same thing with a
prefix missing. They are different layers, and the choice carries meaning. Do not "complete"
a class abbreviation by bolting a genus prefix onto it, and do not strip a genus prefix to
make a name look tidy.

| Layer | What it denotes | Form | Examples |
|---|---|---|---|
| **1. Activity / class** | A catalytic activity, defined by the reaction, not by any organism. This is the EC-number layer. | common name lowercase; abbreviation all caps, roman, no prefix | hexokinase (HK), phosphofructokinase (PFK), lactate dehydrogenase (LDH), alcohol dehydrogenase (ADH) |
| **2. Gene product** | The protein encoded by a named gene, organism left implicit or stated in prose | gene symbol with initial cap, roman | LacZ (from *lacZ*), AdhE (from *adhE*) |
| **3. Organism-specific enzyme** | The actual protein from a named organism — the physical material in a tube | *two-letter genus/species prefix* (italic) + gene product (roman) | *Ec*Mdh, *Bs*Ldh, *Ec*Pgk, *Sc*Adh1 |

**Which layer to use where:**
- Pathway schemes, mechanism prose, generic rate discussion → **layer 1**. "PFK" is correct and
  complete; `EcPFK` would be wrong unless an *E. coli* PFK is specifically meant.
- Genetics, cloning, expression → **layer 2** (and the gene in italics: *adhE* encodes AdhE).
- **Methods, reagent catalogs, reaction matrices, enzyme stocks, anything with a batch
  number or a g/L → layer 3, always.** What goes into a tube is a specific protein from a
  specific organism, and two organisms' AdhE differ in kinetics, optimum pH and stability.
- EC number belongs to layer 1 and is written EC 1.1.1.37 (roman, non-breaking space).

**Layer 3 is a community convention, not an IUBMB standard.** IUBMB defines only the EC number,
the accepted name and the systematic name (layer 1); the *Ec*/*Bs*/*Bp* prefix is normal practice
in the enzyme-engineering literature. So it is house style: keep it consistent, and expand at
first mention — "*Ec*Mdh (malate dehydrogenase from *Escherichia coli*, EC 1.1.1.37)".

**Consequence for internal records (enzyme catalogs, method workbooks).** An entry that holds
a batch date and a stock concentration is layer 3 and must carry the genus prefix. An entry that
only names a step in a scheme is layer 1 and must not. Mixing them makes an enzyme catalog
unable to answer "which protein was actually used", which is the only question it exists for.
A catalog that lists `Mdh` beside `EcMdh` while every workbook
writes `EcMdh` should be renamed to the prefixed form, with the bare name kept as an alias.

**Enzyme-abbreviation italics: origin prefix only, stem roman; take the convention from the manuscript's own primer/strain table before a sweep.** If most names in that table are prefix-italic (`Ec`, `Bs`, `Sc`), fix the outliers to match: a subscripted suffix inside a rate-law symbol, a variant tag written italic, a figure whose panel titles italicise the whole name. A stale figure with whole-name italics is corrected by swapping in the regenerated figure, not by a cosmetic edit; record whether each figure swap fixes an italic-scope violation.

### 2b. Gene symbols — Demerec convention (bacteria)

- Three lowercase italic letters, mnemonic for the function, optionally a capital letter for the
  member of the family, then an arabic numeral for the allele: *dnaA*, *lacY*, *deoB*, *lacZ4*.
- The protein product takes the same letters, roman, initial capital: *dnaA* → DnaA.
- Genotype vs phenotype: genotype italic lowercase (*lacZ*), phenotype roman with initial
  capital and no italics (Lac⁻).
- Strain designations are roman, never italic: BL21(DE3), K-12, MG1655.

Source: Demerec et al. (1966), still the working standard for bacterial genetics.
