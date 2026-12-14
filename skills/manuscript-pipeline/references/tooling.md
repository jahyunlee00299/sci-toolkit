# Tooling table (manuscript-pipeline reference)


All scripts are read-only unless stated; exit 0 = clean, 1 = findings, 2 = BLIND (could not check; never a pass).

| Tool | Purpose | When |
|---|---|---|
| `scripts/manuscript_text.py` | Text extraction in `--mode accept` / reject views; `--count-only` reports tracked changes | before any extract or QC: resolve tracked changes first |
| `scripts/paper_profile.py` | Per-paper profile resolver: `list show detect field current validate brief` | Step 0, every resumed session |
| `scripts/argument_plan.py` (+ `argument_plan_ledger.py`) | Whole-paper argument plan (A64-A68): `init`, `budget`, `check`, `brief`, `anchoring`; `check` reports `BUDGET`, `LENGTH-DRIFT`, `INVERSION`, `NOT-STATED`, `SCOPE`, `RESTATED`, `PROMISE-UNPAID`, `DISPLAY-*` | outline, before writing a section, Phase 3 |
| `scripts/cohesion_lint.py` | Ranks paragraphs by cohesion risk (vague wording, bare pronouns, demonstratives); `--outline` first-sentence read | flow requests, section-revise |
| `scripts/sentence_opening_check.py` | Sentence-opening shape and repetition (A42/A43): adjacent same first word, share of `The` openings, `These ... those` | section-revise, narrative-pass |
| `scripts/proposal_lint.py` | Lints a candidate sentence before it is shown: notation and AI-tell rules, profile `rejected_terms`, citation-marker source check; `--self-test` | every wording option, working default 4 |
| `scripts/main_si_concordance.py` | Main vs SI term contexts side by side, opposed polarity flagged | start of every editing session with an SI |
| `scripts/ref_source_coverage.py` | Whole reference list: does every entry have a locally stored source, corroborated as that paper | before a reference audit, Phase 3, submission |
| `scripts/ref_pdf_locate.py` | Finds the stored PDF for a DOI or "Author Year" (`--paper <id>` or `--refs-dir`, `--endnote-db` or `$ENDNOTE_DB`) | before drafting a cited sentence |
| `scripts/citation_source_check.py` | Each in-text citation sentence vs the cited paper's full text (numbers, keyword zero-hits, species/range, secondary citation, hedge); risk-ranked worklist, makes no verdict; `--paper`, `--json`, `--section`, `--self-test` (needs `$ENDNOTE_DB` or a profile; without either exit 2) | whole-manuscript reference-to-text check (Step 1b) |
| `scripts/claim_evidence_trace.py` | Traces claims to their evidence in the manuscript | Phase 3 |
| `scripts/methods_completeness_check.py` | Is the Methods section complete enough to repeat the work | Phase 3 |
| `scripts/xref_integrity_check.py` | Figure/Table/SI cross-reference integrity (existence, order, orphan, duplicates) | before Phase 4 |
| `scripts/caption_abbrev_lint.py` | Abbreviation definitions inside captions | caption QC |
| `scripts/bilingual_abstract_check.py` | Compares the two language versions of an abstract | bilingual manuscripts |
| `scripts/notation_check.py` | Run-aware notation lint: superscript/subscript read at run level (no false positives on NAD⁺, kcat/Km) | notation QC |
| `scripts/revision_landing_check.py` | Response letter's `[Revision: ...]` blocks vs the revised docx | right before resubmission |
| `scripts/reference_validator.py` | EndNote fields + DOI hallucination check (404 = fabricated DOI, network unreachable = cannot verify, real DOI but wrong citation); `--crossref` ON by default, `--no-crossref` to disable; optional `--endnote-db`; the EndNote helper CLI (provided separately) | reference QC / final gate |
| `scripts/nomenclature_lint.py` | Notation lint (safe subset of R1-R15: abbreviations, units, en dash, species names, plus `EQ_unit_case` / `EQ_kcat_case` inside `<m:oMath>` equations). Never auto-fixes | notation QC, locating issues before academic-qc |
| `scripts/ai_tells_lint.py` | AI-writing anti-patterns (A1-A10); advisory (exit 0) | self-review / voice check |
| `scripts/body_typo_lint.py` | Typo patterns in markdown/text bodies | self-review |
| `scripts/numeric_consistency_check.py` | Numeric/citation consistency gate (see Phase 3) | before closing Phase 3 |
| `scripts/endnote_biblio_check.py`, `scripts/manuscript_ref_order.py` | Bibliography consistency; citation order | reference QC |
| `scripts/renumber_figures.py` | Renumbers Figure/Table/Eq citation order (2-stage token scheme, ranges and lists, same Main↔SI map; `--dry-run` default, `--apply`, `--tracked`) | when reordering figures |
| `scripts/figure_provenance.py` | Walks the figure folder → PROVENANCE.md + MANIFEST.md | right before submitting figures |
| `scripts/figure_caption_pagination.py` | Measures via Word re-typesetting whether a figure and its caption share a page; `--before <original>` separates a pre-existing split from a new one; never saves; exit 1 = new split. A different axis from `figure_caption_check.py` C7, which reads an explicit page break in the XML | after replacing or resizing a figure |
| `scripts/figure_caption_check.py` | Caption QC (numbering, citation order, bold, spelling, page split, title form, interpretive wording); run on Main AND SI | Phase 3 |
| `scripts/hole_check.py` | Counts holes left in a draft (`[[HOLE:kind:id\|need]]` plus legacy dialects); `--mode draft` fails only on a malformed token, `--mode final` on any hole | while drafting; before "final" |
| `scripts/dictate_run.py` and the `dictate_*` / `draft_ground.py` helpers | Dictate mode lifecycle (`start`, `turn`, `drive`, `decisions`, `finish`...), grounding gate, packet, citation pool, reconcile, judge | `references/dictate_mode.md` |
| `scripts/visual_check.py`, `scripts/word_com_ops.py`, `scripts/word_live_edit.py` | Rendered-page check; Word COM operations (`make-clean`...); live-edit attach | Windows with Word |

> To insert comments or Track Changes into a docx use the docx skill's comment tooling (not in this repo — see docs/12); this skill has no comment-insertion script of its own. Markdown→Word conversion also routes through the docx skill.

Feed output JSON into the changelog (any changelog helper or a hand-written entry).

### Equations are invisible to `<w:t>`-only extraction
`nomenclature_lint.py` and `numeric_consistency_check.py` read `word/document.xml` directly, but plain `<w:t>` scanning skips any kinetic parameter or unit typed as a Word equation object (`<m:oMath>`), where a siemens/seconds unit-case mix-up and a `K_cat`/`kcat` case mix-up were once found only by manual reading. Both scripts read equation content as well: `nomenclature_lint.py` under `EQ_unit_case` / `EQ_kcat_case`, and `numeric_consistency_check.py` under an `equation@char{start}-{end}` source label.


| `tests/test_range_refs.py` | Regression test for `renumber_figures.py` range handling ("Figures S3-S5") | after editing the renumber script |
