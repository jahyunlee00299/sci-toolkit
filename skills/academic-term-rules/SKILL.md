---
name: academic-term-rules
description: "Biotech/biochemistry nomenclature SSOT: species italics, gene/protein naming, coenzymes, units, kinetics symbols, captions, dashes, American spelling, E-factor notation, derived-number rounding, TYPO_PATTERNS, OMML equations, Word COM structural QC. Layer skill read by manuscript-pipeline, journal-ppt and patent-invention-disclosure."
---

# Academic Term Rules — Biotech/Biochemistry Nomenclature Standards

> Layer skill: loaded by QC agents in manuscript-pipeline (Phase 3, P10), journal-ppt, and patent-invention-disclosure (Verify stage: a patent disclosure reuses manuscript terminology, so its workflow runs this typography pass).
> Each rule is classified as [Auto-detectable] or [Manual review required].

## Execution Method

This is a **layer skill**, not invoked directly. It is read by QC agents during document review.
When an agent needs nomenclature rules, it reads this SKILL.md, then follows the pointer in the
section index to the `references/` file with the full rule text. Section numbers (`§N`) are stable:
other skills and scripts cite them.

For a docx with unresolved tracked changes, count them first (`w:ins`, `w:del`, `w:moveFrom`, `w:moveTo`), report the counts, and state which view the text check used: accepted (keep ins/moveTo, drop del/moveFrom) or original. Never accept or reject them.

Every script or regex hit is a **candidate**, not an error: read it in its sentence, drop abbreviations, filenames, decimals, cited titles, journal names and proper nouns, and report confirmed findings separately from "candidate, needs confirmation". Never report the hit count as the error count. Also state what was not checked (Word layout, render, bibliography). Do not invent rules: if a journal may require otherwise, write "follow the journal's instructions" and ask. Reports carry no personal names, emails, grant or account numbers.

---

## Section index

All rule detail lives in `references/`. Read the file named for the section before applying or citing it. Tags: [A] Auto-detectable, [F] FLAG-ONLY, [M] manual review.

| § | Topic | Reference file |
|---|---|---|
| 1 | Biological nomenclature (*Genus species*) | references/biological-nomenclature.md |
| 2, 2a, 2b | Gene/protein/enzyme names, origin prefixes, three naming layers, Demerec gene symbols | references/biological-nomenclature.md |
| 3 | Coenzymes and chemical formulas | references/coenzymes-units-kinetics-stats.md |
| 4 | Unit notation [A] | references/coenzymes-units-kinetics-stats.md |
| 5 | Enzyme kinetics notation | references/coenzymes-units-kinetics-stats.md |
| 6 | Statistical notation [A] | references/coenzymes-units-kinetics-stats.md |
| 6a | Derived numbers reproduce from PRINTED operands, ROUND_HALF_UP [A, F] | references/derived-numbers-rounding.md |
| 7 (items 1-22, 2b, 2c) | Figure caption rules | references/figure-caption-rules.md |
| 7c | Citation-order diagnosis, renumbering | references/citation-order-diagnosis.md and references/citation-order-renumbering.md |
| 8 | Dash distinction [A] | references/punctuation-citations-plasmids-conditions.md |
| 8a | Citation number placement (numeric superscript journals) [A] | references/punctuation-citations-plasmids-conditions.md |
| 9 | Plasmid and molecular biology notation | references/punctuation-citations-plasmids-conditions.md |
| 10 | Reaction condition notation | references/punctuation-citations-plasmids-conditions.md |
| 10a | Internal cross-reference prose (no "Section 3.3") [A, F] | references/cross-reference-prose.md |
| 10b | Methods cross-references: information anchors only [A, F] | references/cross-reference-prose.md |
| 11 | Superscript / subscript rules [A] | references/superscript-subscript.md |
| 12 | TYPO_PATTERNS regex block | references/typo-patterns.md |
| 12a, 12b | PUNCT_SPACE_FLAGS, COFACTOR_SPACE_FLAGS [A, F] | references/typo-patterns.md and references/punct-cofactor-space-flags.md |
| 13 | Table formatting (three-line rule, docx XML) | references/tables-and-si-layout.md |
| 13a | Page-break placement in the SI document | references/tables-and-si-layout.md |
| 14 | Reference quality standards | references/reference-quality.md |
| 15 | American spelling [A] | references/spelling-and-metric-notation.md |
| 16 | Green-chemistry metric notation (*E*-factor) | references/spelling-and-metric-notation.md |
| 17 | Single source of truth (numeric consistency) | references/spelling-and-metric-notation.md |
| 18 | Displayed equations: OMML required [A] | references/omml-equations.md |
| 18a (i, ii, iii) | Word COM structural QC [A] | references/word-com-structural-qc.md; ii and iii also references/word-com-qc-details.md |
| 18b | WORKORDER write-time enforcement | references/workorder-write-time.md |
| 19 | Quantity and state modifiers [M] | references/quantity-state-modifiers.md |
| 20 (heading `§20`) | matplotlib figure text implementation [A] | references/matplotlib-figure-text.md |

Propagating or rounding the numbers that §4–§6 format (`±` from fit covariance, SD vs SEM vs 95% CI wording, unit conversion) is `uncertainty-and-units`; this skill only fixes how they are written.

---

## Hard rules by section (one-line statements; follow the reference for the full test)

### §1-2 Naming
- *Genus species* italic, genus capitalized; strain codes (BL21(DE3), K-12) roman; never an epithet alone; abbreviate to *E. coli* only after the first full mention.
- Gene = italic lowercase (*lacZ*); protein/enzyme = roman capitalized (LacZ, GDH); origin prefix (*Ec*, *Bs*) italic, the rest roman; expand the prefix at first mention. Never italicize a protein/enzyme name.
- D-/L- configuration prefixes are roman, never italic. 🔴 Write a plain capital `D-`/`L-`; do NOT convert a manuscript to small capitals (publishers apply them at typesetting).
- 🔴 §2a: an all-caps class abbreviation (PFK) and a genus-prefixed name (*Ec*PFK) are different layers; never bolt a prefix onto a class abbreviation or strip one from a Methods/stock/catalog name (layer 3 is always prefixed there).
- Enzyme-abbreviation italics: origin prefix only; take the convention from the manuscript's own primer/strain table before a sweep. Demerec gene rules in §2b.

### §3-6 Chemistry, units, kinetics, statistics
- NAD⁺/NADP⁺ need the superscript (never a plain ASCII `+` in final text; the ASCII `+` is only a *detection* target, see `references/typo-patterns.md`); formulas use subscripts (CO₂, H₂O); define abbreviations at first mention.
- Units: µL, mL, µM, °C, h, rpm, with a space between number and unit ("50 mM", "30 °C").
- Kinetic symbols: only the base letter italic (*K*m, *k*cat, *V*max), subscript roman. 🔴 An italic letter can lose its subscript and every gate still passes: check per run in the XML. 🔴 Before repairing, count how the same paragraph sets the subscript run; a document's own convention outranks this page, and a main/SI split is an author decision. Inline symbols stay runs; only displayed equations become OMML.
- Statistics: mean ± SD, *n* = 3 independent experiments, *p* < 0.05, name the test and the error bar.

### §6a Derived numbers
- Any ratio, fold-change, percent or difference must reproduce from the operands PRINTED in the same document (incl. response letters). Never print the full-precision value while the operands show fewer digits; raise the displayed precision or restate from the displayed operands.
- 🔴 Round with ROUND_HALF_UP via `Decimal(repr(x))`, never bare `round()`; compute the quotient from the printed operands in one expression, never retype an intermediate.
- 🔴 Check a unit pair (mM and g/L) both ways, and audit every pair once one is wrong. Report the operand source with every derived number. Quote prices on the SSOT basis, one basis per sentence.

### §7 Figure captions
- Components: "Figure N." number; bold sentence-case declarative noun-phrase title (no question word, no "?", no colon subtitle, no claim); panels (a)(b); conditions; normalization basis; mean ± SD (*n* = 3 independent experiments); abbreviations at first mention; no mathtext in captions.
- 🔴 2b: "Title: Bold" means the LABEL; the document's own convention outranks this page; count the document before changing a caption. The style default may be bold with explicit cancels, so copy a sibling's run formatting.
- 2c: an italic span must not end on a space (reference-manager bibliography fields are exempt).
- Item 10 [A]: no internal-facing content (tracker IDs, status emoji, open-task language, history of earlier versions, shouted emphasis); the test is "does the reader need it to read this figure". Regexes live in `skills/publication-figures/scripts/caption_style.py`.
- Item 11 [F]: no restating visible values, no causal interpretation; `INTERPRETIVE_FLAGS` hits are candidates only.
- 🔴 A caption sidecar is GENERATOR OUTPUT: fix the render script's caption generator, re-run, and require a clean `git diff` of the sidecar; never fix the docx or sidecar alone. Keep a registry mapping each manuscript figure number to its script, caption file and image.
- 🔴 Caption text rules do not catch a wrong picture, a caption pushed to the next page, or print scale below the lettering floor; judge the floor from the real smallest lettering times the slot scale, not an assumed nominal size.
- Items 18-21 [F/A]: a caption delegating conventions to another figure goes stale when THAT figure changes (grep the other captions after every figure edit); a bare `(Scheme N)` is a GROUP pointer and over-claims once the scheme gains a panel; a single-panel figure prints no letter, in the drawing, the caption and every body pointer; a generator `*.caption.txt` sidecar is not the docx caption and is never pasted in.
- Item 22 [A; author convention]: a figure or scheme caption carries no citation marker (reference-manager field or `{Author, Year #N}`); the source is cited in the body sentence that points at the figure. Count each reference's citations outside captions first: one cited only in a caption is parked, not deleted (it would leave the reference list). Table reference columns and publisher permission lines are exempt.
- Items 12-17: count definitions before cutting one (an abbreviation is defined once, in the body); fix panel order in the generator; a superlative comes from the significance test, not argmax; name every plotted series from the render; gel captions give apparent mass next to calculated mass; a caption number follows the assumption the picture was drawn under.
- §7c: diagnose a citation-order flag against the heading outline first (`skills/manuscript-pipeline/scripts/manuscript_ref_order.py`); 🔴 `figure_caption_check` C2 on an SI cannot be cleared by renumbering; verify a renumber with three checks, and expect the figure generators/registry to go stale.

### §8-10 Punctuation, citations, plasmids, cross-references
- Hyphen for compounds, en dash for ranges (pH 3–5, 25–45 °C), em dash sparingly. Numeric-superscript journals put the citation number AFTER the terminal punctuation (do not hand-move the period; format the reference-manager field).
- Plasmids are roman with a lowercase `p` (pET-28a(+)); genes are italic; resistance markers superscript roman (Amp^r); restriction enzymes roman (EcoRI); tagged constructs His6-*Ec*Mdh. Reaction conditions order: Substrate, Buffer, Temperature, Time, Shaking speed.
- 10a [F]: never refer to the manuscript's own numbered sections in prose ("Section 3.3"); name the content or use Figure/Table/Scheme/Eq./SI anchors.
- 10b [F]: Methods cite parameter/reagent/primer tables, equation numbers, schemes and SI Methods only; result figures and outcome tables go to Results.

### §11-12 Super/subscript and typo patterns
- Charges superscript; formula digits and kinetic subscripts subscript (docx `w:vertAlign`). A `w:rPr` check sees only direct formatting; resolve styles before reporting.
- §12 `TYPO_PATTERNS` in references/typo-patterns.md is a python literal (keep its shape so tools can parse it; `skills/manuscript-pipeline/scripts/body_typo_lint.py` implements it, so edit both together). 12a/12b are FLAG-ONLY: never add them to TYPO_PATTERNS and never blind-replace.

### §13-17 Tables, SI layout, references, spelling, metrics, SSOT
- Three-line tables (thick top, thin under header, thick bottom), no vertical lines, title above the table, footnote marks as letters/symbols (never numbers that would collide with data), unit/subheader row over the value columns, en dash for not determined. In docx XML use `w:start`/`w:end` (NOT left/right) in this order: top, start, bottom, end.
- SI order: Methods, Notes, Figures, Tables (economic analysis last), References; `pageBreakBefore` rules for tables, figures and Heading 1/2 in 13a.
- §14 journal tier, age-adjusted citation counts, recency, red flags. §15 American spelling; never rewrite a proper noun, journal name or cited title (preserve as published).
- §16 only the *E* of *E*-factor is italic; sEF/cEF, PMI, AE, RME are roman; state the catalyst/reagent basis in the footnote.
- §17 one canonical rawdata file per labeled quantity; never reconcile a conflict by editing one site silently (fix the source, not each site); body citation cluster <= 3; no reaction arrow in body prose (`-to-` or natural language; Scheme, equations and tables are allowed).

### §18-20 Equations, Word COM QC, write-time, modifiers, matplotlib
- §18: displayed equations MUST be OMML (`<m:oMath>`), never plain text; plain text with kinetics symbols outside `<m:oMath>` is a violation.
- §18a [A]: after any Word COM cut/paste check paragraph-mark leakage (Center/PageBreakBefore on prose), font script-slot gaps (set NameFarEast/NameOther/NameBi, not only Font.Name/NameAscii, or single characters render in the old font) and page-break duplication; confirm cut boundaries land on paragraph marks. A documented formatting rule is not a gate until it has been seen to fail on a known-defective file.
- §18b: apply these rules at WORKORDER write time (em-dash lists, semicolon/colon splices, origin-prefix italics, NAD⁺ superscripts, no result figures in Methods); do not defer to QC.
- §19 [M]: hedging-as-evasion (a favorable result framed as a shortfall) is restated directly; the other modifier categories are unwritten placeholders, not enforced rules.
- §20 (matplotlib): use a single-mathtext enzyme-label helper (an `enz_label()` helper: italic prefix, plain roman suffix) and `aesthetic_helpers.smart_legend(ax)` after `tight_layout` (never hard-code `loc`); strain names bold. Plasmids are roman per §9. The display-name map in a render script can reintroduce a nomenclature error the rawdata does not have: judge the rendered image.

## Related skills

`manuscript-pipeline` (QC phases, WORKORDER), `journal-ppt`, `patent-invention-disclosure`, `avoid-ai-writing`, `publication-figures`, `endnote-citation-injection`, `uncertainty-and-units`.
