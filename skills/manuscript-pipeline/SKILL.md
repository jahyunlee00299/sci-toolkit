---
name: manuscript-pipeline
description: 'Academic manuscript pipeline: structure, whole-paper argument plan, IMRAD drafting, self-review, polish, journal styles, cover letter, EndNote insertion, live sentence-level editing of an open Word file, docx wording and consistency review, dictate mode (the author talks, the skill writes), and the post-acceptance proof audit. Triggers include 원고 서술 다듬어, 문장 이상해, 어투 조정, 문단 구성, 논문 전체 논리 구성, 논증 계획, 원고 전체 서술점검, 한 문장씩 보자, 구술로 논문 쓰자, 교정지 (proof), "polish this manuscript", "paper-level argument plan", "sentence by sentence", "I will talk, write the paper". For searching prior literature use literature-review; for brainstorming or discussing results use research-ideation.'
---

# Manuscript Pipeline — Meta-Skill

Integrates manuscript drafting, scientific writing, peer review, revision response, safe DOCX editing and long-running delegated edits. This SKILL.md is a **router**; protocols live in `references/` and checks in `scripts/` (progressive disclosure).

> 🔴 **Read this first**: before manuscript work (drafting, numbers, figures, citations) check the five declarations in
> **[`references/manuscript_ssot_manifesto.md`](references/manuscript_ssot_manifesto.md)**:
> every number, citation and notation comes from exactly one source of truth and is never hand-copied.

> **Life-science content in a delegated call.** When a sub-question touches molecular biology (enzyme mechanism, mutagenesis, primer or sequence content), keep it **one subject per agent call**. A request can be refused by a provider safety layer before any model reads it, and the dead branch returns empty, which reads as "no findings" rather than "blocked". If a sub-agent returns empty, check its error text before believing the emptiness. See `AGENTS.md` §6b.

## Trigger

Use when: drafting a manuscript or a section, self-reviewing before submission, writing a cover letter or reviewer response, parsing reviewer comments, interpreting results, editing an existing DOCX, delegating a long edit, or **live wording/tone edits on an already-drafted manuscript** the author is reading in Word ("서술 다듬어", "어투 조정", "논문처럼 고쳐줘", "이 문장 이상해", "배치 수정").

🔴 **If the manuscript has a companion SI, run `python scripts/main_si_concordance.py <main.docx> <si.docx>` the moment editing starts**, before the first sentence-level edit. It lists probe terms (reversible/irreversible, Bi-Bi, competitive inhibition...) side by side and flags opposed polarity; a Main/SI contradiction found in the middle of a session costs a whole round of edits.

## Step 0 — Which paper? Resolve its profile before any rule is applied

The rules here are generic. What is true of ONE manuscript (folder, Main/SI naming, journal and limits, audience, reference stores, number gates, domain terms, abbreviations, banned constructions, rejected words, author decisions) lives in `references/papers/<id>.yaml`. Evidence lines inside a rule come from one paper; the scope of the rule is every paper.

```bash
python scripts/paper_profile.py detect "<docx or folder>"   # profile id or NONE
python scripts/paper_profile.py show <id>                   # decisions / notes / banned constructions first
python scripts/paper_profile.py current <id>                # newest Main/SI on disk (a manifest can lag the disk)
python scripts/paper_profile.py brief <id>                  # resume summary; exit 1 = open branches, 2 = BLIND
```

No profile yet: write one (`references/papers/README.md`, example `references/papers/example-paper.yaml`, then `paper_profile.py validate`); every script still runs on explicit paths without it. A whole-paper wording pass over many versions follows `references/narrative_pass_workflow.md`.

## Working defaults for an author-driven editing session

Each default removes an instruction the author would otherwise repeat.

| # | Situation | Default: do it without being asked |
|---|---|---|
| 1 | "which version is current?" | First call of a resumed session: `paper_profile.py brief <id>` and show it. Exit 1 = name the open branches before any edit; exit 2 = BLIND, never a pass. |
| 2 | The author has the file open in Word | Edit it THERE (tracked, a fixed author name, docx skill live-edit); never ask the author to close it or paste text themselves. |
| 3 | "1. ok 2. change it" | Decisions go out as ONE numbered list; each item names its options, marks one `recommended` and gives the word delta. Apply the recommended option first as a tracked change when it is reversible and touches none of: a claim's scope, a number or its attribution, a citation, a paragraph move or deletion, the display-item count. Report `applied 1, 3; waiting on 2 (claim scope)`. Promotion of a version to canonical waits for the author. |
| 4 | Wording options shown in chat | Every option passes `python scripts/proposal_lint.py --paper <id>` (stdin or a file) BEFORE it is shown. Exit 1 = fix and rerun; exit 2 = unchecked, never a pass. |
| 5 | The author rejects a word | Record it in the profile's `rejected_terms` (`term`, `why`, `date`, optional `use_instead`) in the same turn, so item 4 stops it next time. |
| 6 | A sentence is discussed | Show the option with the sentence before and after it and the paragraph's job (`references/section_revision_protocol.md` Step 2). |
| 7 | A sentence carries a number or an attribution | Step 1b of the same protocol before rewording; delegate the source lookup to a read-only extractor agent without asking. |
| 8 | A new citation is wanted | Do not draft the sentence until its source is in the store (rule A70). `proposal_lint.py` resolves every `{Author, Year #RecNum}` marker with `ref_pdf_locate.py`. |
| 9 | After a section rewrite | Run the A61 sweep (`references/writing_voice_extended.md`): earlier copies of the argument removed in the same version. |

## Execution Method

**Default = subagent** for bulk, multi-file or multi-step work (drafting a section, an academic-qc sweep, proof-audit, revision-response).

**Exception: live and queue editing run in the main session, serially.** When the author has the Word file open and reads through giving corrections, or feeds a stream of fixes, Word COM is a single instance: a subagent fragments the session and can double-open or corrupt the document.

For a **single docx** touched by several agents outside live mode, follow **map-reduce** (analysis parallel, edit serial): `references/docx_multiagent_workflow.md`.

## Modes (router)

Whole-paper requests and any request to write or rewrite a whole section start from the **argument plan** (`references/argument_plan.md`, `python scripts/argument_plan.py init|budget|brief|check`; importance and length arrive as a recommendation and the author confirms). Flow, reference-word and vague-wording requests start from `references/cohesion_and_flow.md` and `scripts/cohesion_lint.py`. Paragraph-level requests and every new paragraph go big to small (outline, boundary, paragraph plan, sentence). Full routing text: `references/phase_rules.md` section 1.

| Mode | Trigger keywords | Output | Detail |
|---|---|---|---|
| `outline` | "구조 잡아줘", "outline", "전체 논리 구성", "분량 배분", target journal | Argument plan with claims, section jobs, target lengths, display items, style sheet, each with a recommendation | Phase 1 + `references/argument_plan.md` |
| `write` | "Introduction 써줘", "Methods 작성" | IMRAD prose, full paragraphs | Phase 2 |
| `review` | "검토해줘", "self-review" | Numbered findings + severity | Phase 3 |
| `peer-review` | "피어리뷰", "외부 리뷰어 시뮬레이션", "EIC 관점" | Findings by rotating perspectives (editor-in-chief, reviewer, devil's advocate), independently verified | Phase 3 |
| `discuss` | "결과 해석", "Discussion 보강" | 7-step Discussion + alternative interpretations | `references/templates.md` |
| `revise-response` | "리비전 대응", "reviewer comment 답변" | Point-by-point JSON + Word table + letter | `references/templates.md` |
| `docx-edit` | existing file path, "이 docx 수정", "본문 교정", "tracked change 삽입" | Edited DOCX + changelog | docx skill (not in this repo) + Phase 4 |
| `academic-qc` | "학술 표기 규칙 전수 교정", "표기 통일 전수", "명명법 일괄 적용" | Per-step corrected drafts + final merged DOCX | `references/academic_qc_rules.md` |
| `section-revise` | "한 문장씩 보자", "이 문장 이야기 좀", "앞뒤 문장 고려해서", "추천 좀", "이야기만 하고 나중에 고치지" | A FIXED per-turn template: previous sentence (settled), target sentence, next sentence, defect, options (2-3, with word deltas), author decision. Every option's first word and opening form is compared with the previous sentence (A42); at most one demonstrative per sentence (A43). Nothing is written until the whole section is settled; then ONE write | `references/section_revision_protocol.md` |
| `dictate` | "내가 말할 테니 논문 써줘", "구술로 논문 쓰자", "I will talk, write the paper" (no manuscript yet) | A run folder: verbatim transcript, ledger, drafted sections, a docx after every turn, ONE decision list at the end; nothing is asked during the talk (a missing fact is a hole) | `references/dictate_mode.md`, `references/dictate_intake.md`; tool `scripts/dictate_run.py` |
| `narrative-pass` | "서술점검", "논문 전체 서술 점검", a multi-version wording pass over a Main/SI | One new version per tier + manifest entry with the parked list | `references/narrative_pass_workflow.md` + `section_revision_protocol.md` |
| `proof-audit` | "proof", "galley", "교정지", "page proof", a publisher correction request with a 24-48h deadline | 3-way classification (must-fix / recommended / observation) + replacement string per item | `references/proof_stage_audit.md` |

For a source-versus-edited vocabulary review ("원문 단어가 더 논문에 적합", "용어 적절성"): `references/academic-lexical-appropriateness.md`. For mixed Korean/Latin fonts, character spacing or uneven leading: `references/mixed-script-layout.md` (preserve the source settings; verify rendered quality as a separate check).

**Router disambiguation**
- `academic-qc` = **full/bulk** notation correction (species, enzymes, abbreviations, units; step0-6 output). `docx-edit` = text/structure edit at a **specific location**; touching only part of the notation rules is also docx-edit. The notation rules themselves are defined by the `academic-term-rules` skill.
- `section-revise` vs queue/live-edit = **who already knows what to change.** In queue and live-edit the author hands over a decided fix; in `section-revise` the author does not yet know, so each turn delivers a diagnosis and options and nothing is written until the section is settled. Rewriting an Abstract or any section as a unit belongs in `section-revise`.
- **Queueable vs serial** is decided at the router before any write: a patch goes through the queue only as an exact `old` → `new` pair with a unique anchor under 255 characters; whole-paragraph rewrites, live reference fields, shredded runs, comment anchors and cross-paragraph edits are serial. When unsure, serial (`references/phase_rules.md` section 5).
- `dictate` vs `section-revise` vs a scaffold step: NEW text written from what the author SAYS is `dictate`; EXISTING text being changed is `section-revise`; FILES (slides, rawdata, notes) with no talking need a skeleton first. A dictate run that reached `done` is edited in `section-revise`. In a dictate run working defaults 2-4 are overridden (`dictate_mode.md` section 5).
- `proof-audit` = the stage **after acceptance, right before printing**. The axis against `academic-qc`/`review` is "can the manuscript still be changed?": a proof has no source-of-truth access and cannot be undone, so it checks whether **the printed values reproduce each other**, not manuscript against raw data. Before submission use `academic-qc`; while awaiting print approval use `proof-audit`.

## Pipeline Phases

```
1. Structure & Outline (argument plan) → 2. Section Writing (IMRAD) → 3. Self-Review (+ Consistency Gate)
   → 4. Polish & Submit Prep → 5. Revision Response (post-review)
   → 6. Proof / Galley Audit (post-acceptance, irreversible: references/proof_stage_audit.md)
```

---

## Phase 1 — Structure & Outline

1. Ask: target journal, word limit, figure count.
2. Read the journal's author guidelines (Journal Style Reference below).
3. Write the **argument plan as a file, not chat bullets** (`references/argument_plan.md`, A64-A68): the central claim; each claim with owner section, importance (A/B/C), scope phrase and the table/figure/scheme that carries it; each section's job and target length; one style sheet. For an existing manuscript: `python scripts/argument_plan.py init <docx> --paper <id>`, then `budget`.
4. Show it as ONE numbered list with a recommendation and its reason on every item; record `confirmed: <date>` on what is agreed. Nothing is written or cut against the plan before that.

**Key questions:** central claim in one sentence? the 3 key figures? what gap does this fill?

An outline that ends as chat text leaves every later check starting inside a section; the plan file is what a section is checked against while it is written (`argument_plan.py brief <section>`, then `check --section`). 

## Phase 2 — Section Writing

**Rules (all sections):** full paragraphs only (never bullets in the body); active voice preferred; define abbreviations on first use; every figure/table cited in order; no orphan references. Style detail → `references/writing_style.md`; tone and anti-patterns → `references/writing_voice.md` and `references/writing_voice_extended.md`.

Detail rules (term census, flattening text before grep, paragraph plans, re-reading the source of every cited sentence, whole-reference-list sweep, corroboration, EndNote lookups): `references/phase_rules.md` section 2. Short form: count a term in Main and SI before introducing it; re-read the source before touching a cited sentence; a file with a matching name is not proof it is that paper.

### IMRAD Guide
- **Introduction**: broad context → gap → prior work + limitations → this study's approach → findings → significance
- **Methods**: subheadings per procedure; enough detail to reproduce; statistics last; what was done, not why or what came out (A38)
- **Results**: figures first then interpretation; one message per paragraph; a paragraph describes a display item or says why it has none (A68); no implications here
- **Discussion**: restate finding (no new data) → literature (agreements then discrepancies) → mechanism → limitations (which way each omission pushes the result) → future → conclusion

## Phase 3 — Self-Review

### Scientific Validity
Central claim supported by all key figures; controls; statistics (→ `stats-workflow`); N consistent; Consistency Gate.

### Reporting & Format
Reporting guidelines, abbreviations, figure/table order, supplementary items (a COUNT, can be zero), caption QC (`figure_caption_check.py`), word limit, references.

### Consistency Gate (automated — run before Phase 4)
```bash
python scripts/numeric_consistency_check.py \
    MANUSCRIPT.docx --csv FIGURES_DIR --json review.json
```
Rerun until PASS. It compares values, not owners; baseline before blaming an edit; 0 parsed claims is BLIND. Structural audits, the gate's blind spots and SSOT number sync: `references/phase_rules.md` section 3. With a plan, run `python scripts/argument_plan.py check <docx> --paper <id>` first.

## Phase 4 — Polish & Submit Prep
Cover letter and reviewer-response templates → `references/templates.md`. Before declaring "final": `python scripts/hole_check.py <docx> --mode final` (any hole left = exit 1; `references/hole_grammar.md`), the 30-item QC (`references/manuscript_qc_checklist.md`), figure provenance (below), and an AI-writing detection pass on the full text (`scripts/ai_tells_lint.py` plus the domain patterns of `writing_voice.md` A1-A14 and `writing_voice_extended.md`). 🔴 De-AI editing pushes prose toward plain English and overshoots into speech (A15): every sentence drafted in the session gets a read-aloud register pass before it is called final. Citations: EndNote section below.

## Phase 5 — Revision Response (`revise-response`)
Parse → classify → point-by-point draft → tone policy → JSON/table/letter; full protocol and Elsevier-style letter format → `references/templates.md`. Line numbers cited in the letter ("[Revision: lines A-B]") must come from a line-numbered PDF, not Word's object model, regenerated after the manuscript is final (`templates.md` "Line numbers cited in a response letter"). Journals requiring a separate clean copy → `word_com_ops.py make-clean` before submission (`templates.md` "Submission checklist"). Before submitting, `python scripts/revision_landing_check.py <response.docx> <main.docx> [si.docx]` verifies that every `[Revision: ...]` sentence actually landed in the revised file (accept-mode text; status FULL / FULL_RELAXED / PARTIAL / MISSING).

---

## EndNote Citation Integration

DOI-based DB search → consistency check → RIS entry if absent → insert the citation. For a **single DOI or a handful**, use the EndNote helper CLI's `doi-resolve` (provided separately); workflow, output interpretation, comment format and rules → `references/endnote_integration.md`. For **bulk batch conversion (10+, needs hallucination verification)** use the `endnote-citation-injection` skill. Track Changes XML insertion pattern → the docx skill (not in this repo — see docs/12). Verifying the DOI against CrossRef before INSERT is mandatory.

🔴 **New citations go in as unformatted `{Author, Year #RecNum}` markers; the reference manager's "update citations" (CWYW) runs ONCE, near submission, on a document with all tracked changes accepted.** Running it after an editing pass has a measured failure mode on documents carrying tracked changes (every citation shifted one position, invisible to every gate). Section rewrites convert ALL their citations to markers (`section_revision_protocol.md` Step 6).

## DOCX Safe Editing
The docx skill (not in this repo) is the single source of truth for DOCX editing. Never use python-docx's `Document().save()`. Scripted tracked-change traps (Smart Cut, offsets counting hidden deletions, deleting your own insertion, shredded runs, concurrent author edits, media replacement), live editing while the author watches Word, and queue mode: `references/phase_rules.md` section 4.

## Academic Notation
The source of truth for every notation rule (species names, enzymes, coenzymes, units, kinetics, captions, dashes, superscripts) is the **`academic-term-rules` skill**. `academic-qc` mode maps those rules onto a full docx sweep → `references/academic_qc_rules.md`. Domain abbreviations → `references/domain_abbrev_registry.md` (an example table; a paper's own list lives in its profile `abbrevs`).

## Comment Mode
Insert comments with the docx skill's `inject_comments_from_csv.py` / `comment.py` (not in this repo; this skill has no insertion script). Word-comment prefix tags ([STRUCTURE]/[FLOW]/[NOVELTY]/[ABBREV]/[NUMBERING]... + [Critical]) → `references/comment_tags.md`. State the author name explicitly. Comment anchor id = existing max + 1; insert `commentRangeStart` at a run boundary directly under `w:p`.

## Track Changes & Comments (use actively)
Edits that need the author's review default to **tracked changes (`<w:ins>`/`<w:del>`, a fixed author name) + a note with the rationale**. Edit directly only for mechanical, settled corrections. No concurrent editing (corrupts OOXML). Details → `references/docx_multiagent_workflow.md`.

---

## Working-Copy Editing (large / long edits)

For a long DOCX edit, a full review, or several sections at once, never touch the original: work in a **working copy** and replace the original only after approval.


### Rules
1. Edit only `working.docx`. 2. After every meaningful change append to a changelog (section / before / after / rationale). 3. Use the docx skill's safe-edit protocol for all writes. 4. Single docx + several agents → map-reduce (edit serial), no 3-way merge. 5. The author reviews the working copy in Word and accepts or rejects manually before the merge.


---

## Logging & Provenance (recommended)

- Figure folder → PROVENANCE.md + MANIFEST.md; record each change in a changelog file next to the draft.
- **Decision log**: record research/edit decisions in one chosen folder (the project decision log) for structural edits (academic-qc / docx-edit / revise-response).
- **Changelog**: every edit records a backup filename (`references/backup_naming.md`) and a change summary.
- **Figure provenance** before submission: `python scripts/figure_provenance.py <figures_root>` → each figure's raw data and producing script. Confirm output by file existence, not mtime (cloud-synced folders report stale mtimes).
- 🔴 **Figure files map to manuscript slots by CAPTION, never by filename**: read the sidecar (`<stem>.caption.txt`) or open the picture. A gallery `Fig_old.png` whose own sidecar says "Fig. 3" can overwrite the correct Fig. 2 while byte-identity and aspect-ratio checks both pass (they answer "is this image well-formed", not "is this the right image"). Detail: `publication-figures` §Identifying a figure file.
- 🔴 **After any figure replacement or resize, re-measure figure/caption pagination** (`scripts/figure_caption_pagination.py --before <original>`). Equal page counts are not evidence: a caption can split from its figure while the document stays the same length. Fix a split by shrinking the figure's WIDTH, never by dropping lettering below the journal's minimum (typically 7 pt).

## External tooling integration

All scripts are read-only unless stated; exit 0 = clean, 1 = findings, 2 = BLIND (could not check; never a pass). Every script and when to run it: `references/tooling.md` (`scripts/reference_validator.py`, `scripts/nomenclature_lint.py`, `scripts/renumber_figures.py`, `scripts/figure_provenance.py` → PROVENANCE.md). The ones used most: `paper_profile.py`, `argument_plan.py`, `proposal_lint.py`, `main_si_concordance.py`, `ref_source_coverage.py`, `numeric_consistency_check.py`, `hole_check.py`, `dictate_run.py`.

## Journal Style Reference

| Journal | Style | Word limit | Figures |
|---|---|---|---|
| Nature | Author-date | 3000 (Letter) | 4 |
| Angewandte | Numbered | 5000 | 5 |
| ACS journals | Numbered | Varies | Varies |
| Elsevier | Numbered | Varies | Unlimited |

## references/ index
- `manuscript_ssot_manifesto.md`
- `papers/README.md`, `papers/example-paper.yaml`
- `argument_plan.md`
- `section_revision_protocol.md`
- `cohesion_and_flow.md`
- `narrative_pass_workflow.md`
- `writing_voice.md`
- `writing_voice_extended.md`
- `writing_style.md`
- `academic-lexical-appropriateness.md`, `mixed-script-layout.md`
- `endnote_integration.md`
- `academic_qc_rules.md`
- `comment_tags.md`
- `domain_abbrev_registry.md`
- `backup_naming.md`
- `templates.md`
- `docx_multiagent_workflow.md`
- `manuscript_qc_checklist.md`
- `proof_stage_audit.md`
- `phase_rules.md`
- `tooling.md`
- `dictate_mode.md`, `dictate_intake.md`, `dictate_design.md`, `dictate_recipe_{introduction,results,experimental,derived}.md`, `dictate_rendering_ko_en.md`, `hole_grammar.md`, `ledger_schema.md`

## Related Skills
`academic-term-rules` (notation) · `docx` (safe editing) · `endnote-citation-injection` (bulk citations) · `literature-review` (prior literature) · `publication-figures` (figures) · `research-ideation` (interpretation/discussion) · `stats-workflow` (tests).

## Replaces
- `deprecated/manuscript-writer` — full manuscript writing with research integration
- `deprecated/scientific-writing` — scientific prose style, paragraph structure
