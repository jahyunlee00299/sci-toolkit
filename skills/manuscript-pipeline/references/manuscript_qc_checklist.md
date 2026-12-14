# Manuscript DOCX QC Checklist

Before calling a manuscript/SI docx "final," run through this entire list **every time**.
Tooling: python (not `python3`) + zipfile to inspect `word/document.xml` directly. Guard UTF-8 stdout.
No substitution of any kind is allowed inside an EndNote field (`<w:instrText>`, `<w:fldChar begin>..<end>`).

## Scope and environment

This list collects checks accumulated on research manuscripts. Decide first which items apply to the
task, the target journal, the institution and any template that governs the document. Do not force one
paper's font, font size, table borders, numbered citations or unit style onto another template. Raw-data,
Main/SI and biochemical-notation checks apply only when such a target exists; record "not applicable"
separately from "could not be checked". Judge structural opening, real rendered output, character and
format preservation, and semantic correctness each on their own evidence.

## A. Structural integrity (4-stage preflight — mandatory)
1. **ZIP CRC**: `zipfile.ZipFile(p).testzip()` is None.
2. **XML well-formed**: every `.xml`/`.rels` passes `ET.fromstring`.
3. **Comment integrity**: zero dangling `commentReference` (id <-> comments.xml definitions match 1:1).
4. **Word COM ground-truth**: open via `New-Object -ComObject Word.Application` and confirm it OPENS without "corrupted," with pages/tables/fields/comments counts intact. **A file can be XML well-formed and still get rejected by Word** (OOXML schema violation — common after an agent edits a docx). Confirm pages/tables/fields are preserved.
4b. **Broken inline equations: astral Unicode plus paragraph fragmentation.** An inline equation (`dc/dt`, `k_d`, `ln(v/v0)`) can arrive not as proper OMML (`<m:oMath>`) but as mathematical-alphanumeric Unicode (U+1D400-1D7FF) split one character per `<w:p>`, which Word shows as a vertical stack of letters. Detect: count characters with `0x1D400 <= ord(c) <= 0x1D7FF` in the whole `document.xml` text (any hit is broken) and confirm the paragraph holds 0 `<m:oMath>`. Restore by merging the fragment paragraphs into one and rewriting each variable as an italic run with subscript/superscript (`<w:vertAlign>`); display equations are normally proper OMML, so only inline ones are affected. If a pandoc accept-mode extraction lists a formula one letter per line, suspect this.

## B. Table layout / footnotes
5. **Caption -> table -> footnote order**: every table's caption is immediately followed by the table, and the table immediately followed by its footnote. Hunt down any caption/footnote that landed in the wrong place (typical break: caption -> footnote -> ... -> table).
6. **Footnote marker <-> definition 1:1**: superscript markers in cells ([a], a, etc.) match footnote definitions with no dangling/orphan entries.
7. **Two-table sync**: the same item appears in both the Main table and the SI table, with matching values/entries (Table N <-> Table SN).
7b. **One table row = one run.** Ask of every cell which single experiment it describes, and verify that the titer/yield cell and the substrate cell describe the SAME run. A row that squeezes two experiments into one line makes the reader pair a condition from run A with a result from run B: a 90% recovery measured on a purified standard printed beside a Sample cell that names a crude extract. Every numeric gate passes on these because the values exist in the source. Fix by splitting the row or naming the run in each cell (ownership protocol: `section_revision_protocol.md`, the owner/number check).

## C. Numeric provenance (single source of truth)
8. **Trace back to raw-data Excel**: the same number appearing in body text/table/figure traces to a single raw-data file (`<rawdata>.xlsx`, one sheet for this work and one for the literature values).
9. **Verify literature comparison values against the original**: a normalised metric (per-gram, per-litre, per-mole) taken from someone else's paper gets recalculated from that paper's original reported conditions. **No assumed values** (an assumed density, an abstract-only yield, etc.) — even without a stated volume, a per-L mass calculation is possible from a concentration (g/L); mark only genuinely non-derivable items as n.c./n.a.
10. **Check unit conversions**: mM <-> g/L (via MW), yield = product / measured-total-input.
10c. **Kinetic and fit parameters: three-way check against model code and raw data.** Every kcat, Km, kd and similar value printed in a table is compared with (1) the parameter dictionary of the model script that is the source of truth, (2) a recalculation from the raw data, and (3) the figure. Compare the value together with its standard deviation (a std identical to the neighboring row suggests a copy-paste error). A value that matches the adjacent enzyme's row but no source is a transcription slip.
10d. **Abstract and Conclusion claims against what was actually done** (overclaim hunt): "robust across pH 6-8" is an overclaim when only pH 6.5 and 7.5 were tested; "all samples" is refuted by a footnote that excludes two; a method called "calibration-free" is refuted if one standard was run per batch. Names must agree between Abstract and body (a generic class against the named instrument or material).

## D. References/citations
11. **Zero unformatted tags**: no leftover `{Author, Year #N}` after a Word "Update Citations." If any remain, tell the user to run Word's "Update Citations."
11b. **Search for `INVALID CITATION` (hard blocker).** A broken EndNote field leaves a literal `!!! INVALID CITATION !!!` entry in the reference list of the submitted file, and in-text markers can still point at it. Grep the whole text for it and for orphan DOIs (a bare `<https://doi.org/...>` with no number). Repair is a field re-insertion in the EndNote GUI, done by the user.
12. **Author-year -> [N]**: no in-text "(Author 2002)"-style citations — must be EndNote [N]. (Author-year labels inside table cells are the exception and are allowed.)
13. **No empty RecNum**: `{Author, Year #}` (blank RecNum) breaks on Update — look it up in the EndNote DB (`<library>.Data\sdb\sdb.eni`, refs table, trash_state=0) and fill it in.
14. **Citation numbering continuity**: check for gaps across [1..max] (a legitimate gap is fine — just report it).
15. **Citation clusters <=3**; no clusters in paragraphs that reference a Table N.

## E. refs_pdfs file integrity
16. **Filename <-> content match**: page-1 title/authors/year of each PDF matches its filename and citation (typical cases: filename mismatched the actual content, or an HTML page got saved as a PDF by mistake). For a suspect PDF, check whether `head -c 5` reads `%PDF-`.

## F. Italics (exhaustive pass)
17. **Species names**: genus/binomial (Bacillus subtilis, E. coli, etc.) italic, `sp.` roman. Scan long runs in windows to rule out false positives from partial italics.
18. ***ee*** (enantiomeric excess): italicize the physical-quantity symbol.
19. **Quantity symbols vs abbreviations**: italicize the symbol of a physical quantity (*T*, *p*, *R*²); multi-letter abbreviations such as LOD or RSD stay roman.
20. **Enzyme prefixes**: only the species prefix is italic, e.g. *Xx*GDH.

## G. Spelling/notation consistency
21. **Unify spelling**: apply American or British spelling consistently per the target journal's convention (e.g. American = titer/optimize/modeling/isomerization...). Substitute field-aware (protect field codes, titles, DOIs).
22. **Abbreviation consistency**: use the standard abbreviation consistently after its first definition. Exceptions: full enzyme names, sentence-initial words, titles, captions.
23. **Numeric-range dashes**: en-dash (-, U+2013), never hyphen (-). (Citation ranges [N-M], DOIs, and page numbers are EndNote's domain — leave those alone.)
24. **Unit slash format**: g/L, U/mL (no superscript -1 form).
25. **Arrows**: no `X -> Y` in body text — use "-to-" or natural language instead.

## Mixed-script typography supplement

When Korean/Latin fonts, character spacing or line height are in scope, follow [mixed-script layout](mixed-script-layout.md). Effective inherited fonts and the actual Word/PDF fallback and line geometry are checked separately from "the original format is preserved". The font, size and table examples in section H are placeholders for the target template's values, not a license to impose them on another template; the governing task or template controls.

## H. Basic formatting
26. **Font**: every body/table-cell/caption run's rFonts = the template font (flag any run that differs).
27. **Font size**: body size and table-cell size as the template specifies / caption consistent (flag any table-to-table drift).
28. **Line spacing**: table cells line=240 lineRule=auto; body text follows the journal's specified value.
29. **Table borders**: the template's border style (for example three-line) — flag leftover border weights that differ, or vertical lines the template does not have.
30. **Alignment (w:jc)**: consistent caption/cell alignment.

## Working principles
- No changing numbers/data without user approval; once the user gives an answer, accept it immediately.
- Delegating docx structural edits to an agent carries real corruption risk -> **always verify via Word COM** before adopting the result (agent-edited files getting rejected by Word as "corrupted" is a recurring failure mode).
- Record decisions in the single source-of-truth location (any one folder for the project decision log).
- **Word COM find-replace traps.** (1) Astral Unicode (U+1D400 and above) cannot be matched by Word Find: edit the XML directly. (2) The space in `144 h` may be a narrow no-break space (U+202F): match the exact code point. (3) An OMML equation sitting inside the text flow splits the match: target only the text after the equation. (4) `Find.Text` is limited to 255 characters: use a paragraph scan plus `Range.Text` for longer strings. (5) Keep italic or superscript tokens (`ee`, NAD+) outside the replacement boundary so their formatting survives.

## I. Sentence-level adversarial check (last pass before a PI or co-author sees it)

A "final check before it goes to the supervisor" request means an adversarial, sentence-by-sentence read of the Abstract, Introduction and Conclusions (and, where relevant, SI modeling and captions). Split into axes only when the axes are truly independent (different file spans, different checks), for example: (1) Abstract sentence by sentence, (2) Introduction, (3) Conclusions, (4) SI modeling and equations, (5) SI figure and table captions, (6) reference format against the journal's own published articles.
- Give each reviewer the job of REFUTING the text, and list what is already known so it is not re-reported.
- Re-check every number directly against raw data yourself (item 10c); never trust a reviewer's self-report.
- For reference format, use a real published article of the target journal as the source of truth (for example, the journal's own conventions for author lists, journal-title abbreviation, issue numbers, DOI form and in-text numbering). A long author list printed in full can be the correct form.
