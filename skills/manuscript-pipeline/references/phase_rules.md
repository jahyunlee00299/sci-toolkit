# Phase rules (manuscript-pipeline reference)

Detail moved out of SKILL.md to keep it under the size cap.

## 1. Routing text (whole paper, flow, paragraph)

Whole-paper requests and any request to write or rewrite a whole section ("전체 논리 구성", "분량 배분", "어디에 얼마나 쓸지", "초록·결론과 맞는지", "섹션끼리 모순", "겹친다", "이 표/그림은 어디서 쓰지") start from the **argument plan**, above the paragraph level: `references/argument_plan.md` and `python scripts/argument_plan.py` (`init` drafts it from the text, `budget` recommends lengths, the author confirms, `brief <section>` before writing, `check --section` when a subsection closes). The plan file (`ARGUMENT_PLAN.yaml` in the paper folder) holds claims, owner sections, importance, scope phrases, each section's job and target length, the role of every table/figure/scheme and one style sheet. 🔴 Importance and length always arrive as a recommendation with its reason, and the author confirms; deleting text to hit a length, moving a claim to another section, or adding/removing a display item are author choices. Work order: plan → section (A61) → paragraph boundary (A59) → paragraph (A58) → sentence.

Flow, reference words and vague requests ("연결어", "지시어", "흐름", "모호한 표현") start from `references/cohesion_and_flow.md`; `python scripts/cohesion_lint.py <docx> --paper <id>` ranks risky paragraphs and `--outline --outline-last` reads the first sentence of each paragraph alone (A60). Paragraph-level requests and every newly written or inserted paragraph go big to small: outline → paragraph boundary → paragraph plan and its checks → sentence connection (`references/section_revision_protocol.md` Step 0c). A structural change (move, merge, split, add a paragraph) is always an author choice; a sentence whose basis could not be confirmed is shown as an open slot, not written.


## 2. Phase 2 detail

- 🔴 **Count a term in Main AND SI before introducing it.** If the Main says `assay buffer` throughout, a drafted `running buffer` in the SI is a second name for one thing, which is drift (A19). The count applies to the verb, the modal and the abstract noun too: count `affect` / `depends on` / `determines` before choosing one, count the speculative modals (`might`, `could`, `would`) and take the one with a precedent in the paper, and a word already used in another sense (`solution` = a liquid) is a collision, not a free choice. One pass over the accept-mode text of both documents, per candidate word, BEFORE the sentence is offered; strip the reference list first (candidate words often sit inside cited titles).
- 🔴 **Flatten the text before grepping it.** Extracted text wraps lines, so a single-line `grep -o '.{120}term.{250}'` returns 0 hits on text that contains the term. Collapse whitespace (`re.sub(r'\s+', ' ', text)`) first.
- 🔴 **A new or inserted paragraph starts from its plan, not its first sentence** (A58, A59; `cohesion_and_flow.md` section 7; template in `section_revision_protocol.md` Step 0c): state the job the paragraph has at that place, the members it must treat, what each sentence adds that earlier sections did not print, and the close the next paragraph starts from; then check both boundaries.
- 🔴 **Standing rule, every mode: re-read the source before touching a cited sentence**, including when the citation itself is not being changed. A title or an abstract is not evidence. The check yields a verbatim quote with a page or section and a verdict per claim ELEMENT, not per paper, and says whether the statement is the cited paper's own finding or a secondary citation (and of what). Worked table: `section_revision_protocol.md` Step 1b.
- 🔴 **Before a reference audit or a self-review, sweep the WHOLE reference list once**: `python scripts/ref_source_coverage.py <docx> --paper <id> [--json out.json]` (exit 0/1/2; 2 = BLIND). Per-sentence checks only reach references that a parsed citation points at; an uncited reference, or one whose stored filename carries no DOI, can have no local source and no other gate says so.
- 🔴 **"Has a file" is not "is that paper".** A reference counts as sourced only when a second axis corroborates it (DOI, record identifier, volume + first page, journal, a co-author surname set, or 3+ distinctive words); author+year alone is `UNCORROBORATED` and counts as a finding, and a title-only match is `WEAKLY CORROBORATED`, also a finding: author+year matching returns the WRONG file rather than nothing. For a record-type reference (a trial registry record, a patent, a regulatory opinion) the captured record IS the source, so a non-PDF source is correct, and an identifier in a file's NAME outranks the same identifier in its text. Report the corroboration split beside the count, never "40 sourced" alone.
- EndNote lookups: query the library's `.Data/sdb/sdb.eni` database, never the `.enl` (a stale snapshot). The record number is the `id` column. Report the DB path with every "not found".


## 3. Phase 3 detail

#### Structural audits (Abstract and any section that makes a claim)
Run `python scripts/argument_plan.py check <docx> --paper <id>` first when the paper has a plan: it reads gap-answer, promise-pay-off, one-scope and claim-placement audits across sections (`NOT-STATED`, `PROMISE-UNPAID`, `SCOPE`, `RESTATED`), section length against the canonical and display-item links. The audits below stay for papers without a plan and for what a marker cannot find (a claim restated in fresh words, a contradiction of meaning).
- **Gap → answer**: for every gap the Introduction claims, the Abstract states the answer (e.g. the Introduction argues that the assay is pH-sensitive, and the Abstract reports activities but never names the buffer: add the sentence).
- **Claim → evidence in the same section**: a section may not claim to have established something it never states ("proving the method is unbiased" from one replicate).
- **Section word budget**: find the journal's limit BEFORE rewriting and count with Word `Range.ComputeStatistics(0)`; extracted pandoc text miscounts (en dash becomes `--`, `$` becomes `\$`, italics add `*`).

#### Scientific Validity
Central claim supported by all key figures · controls described · statistics right for the data type (→ `stats-workflow`) · effect sizes + CIs · N consistent · **Consistency Gate** (below).

#### Reporting & Format
ARRIVE/CONSORT/STROBE as applicable · abbreviations defined on first use · figure/table numbers sequential and all cited · supplementary items referenced · caption title form and interpretive wording checked on Main AND SI captions (`figure_caption_check.py`) · no bullets in the body · word limit · journal-style references · author contributions and conflicts declared.

🔴 **"Supplementary items referenced" is a COUNT, and the count can be zero.** Grep the body for `Fig. S`, `Figure S`, `Table S`, `Supplementary` and `SI` and write the number down; do not accept the SI's own claim about itself. At zero the choice is cite-or-cut (cite it from the sentence it supports, or delete the item), never ship.

#### Consistency Gate (automated — run before Phase 4)
Flags (a) the same labelled quantity (EF, titer, yield, cost, ee...) carrying conflicting values across body / tables / figure CSVs, and (b) floats cited without a caption or captioned but never cited. Exit 0 = PASS; non-zero blocks Phase 4.

```bash
python scripts/numeric_consistency_check.py MANUSCRIPT.docx --csv FIGURES_DIR --json review.json [--paper <id>] [--baseline <earlier.json>]
# Windows python: pass C:/... paths, not /c/... ; rerun until RESULT: PASS
```
Designate one canonical rawdata file and reconcile every flagged conflict to it; never silently "fix" by editing one site. Tune `--tol` (default 0.02). `--baseline` separates new, persisting and vanished findings (the exit code is unchanged: a persisting defect is still a defect).

- 🔴 **It compares VALUES, not OWNERS.** A number credited to the wrong strain, variant, scale or feedstock still reports `abstract-body conflicts: 0`. Audit owners by hand: grep the body for each number and read 200 characters either side (`section_revision_protocol.md` Step 3).
- 🔴 **When the gate already FAILs, establish the pre-edit baseline before blaming your edit**: run it on the backup and compare finding COUNTS. Record pre-existing failures in the folder's manifest.
- 🔴 **A gate can read ZERO claims from the sentence under test and still pass.** A species abbreviation's period (`E. coli`), an initialism or a decimal point can break a sentence pattern. After adding or editing a numeric sentence, read how many claims the gate says it parsed; 0 is BLIND.
- 🔴 **Value gates do not read the rawdata a figure's render script uses.** A number printed once whose only evidence is a rawdata column (a demonstrative such as `at that period` standing next to it is the usual signal) is read by nothing: find the rawdata directory in the render script, re-derive the value over the full axis the sentence claims, and treat zero hits in the current data as REFUTED (A54).
- 🔴 **A gate that resolves "the current manuscript" through a manifest may resolve to the canonical, not your working copy.** Read the document line of every run and compare the version with the file you edited; to gate a working copy, extract the accept-mode text yourself and pass it.

#### SSOT number sync
When a number in the manuscript, a derived document or a manifest disagrees: (1) collect every place that states the value and open the NEWEST source, ranked by last commit date (never file mtime on a synced folder); quote the source artifact, never a copy, and write its PATH in anything handed on; (2) run the paper's own number gates (`paper_profile.py field <id> gates`, then this skill's generic gate); a paper whose profile lists no gates has only the generic one: say so; (3) fix at the right end once: a wrong number in the docx is edited in the docx, a wrong canonical value is re-derived from its script first, then the expected-value registry and the manifest change in the SAME edit; never move the registry to the code value while the manuscript still prints the old one; a claim computed but not yet written gets `pending:` in the manifest, not a deleted row; (4) re-run every gate, not only the failing one. 🔴 A folder's manifest is a claim, not an observation: date it against the folder before trusting its canonical pointer. Measure the file; do not quote a handover note's description of it (count `w:ins`/`w:del` across all `word/*.xml` instead of repeating "12 tracked changes").


## 4. DOCX editing detail


The docx skill (not in this repo) is the single source of truth for DOCX editing (ZIP integrity, incremental sessions, preflight + Word COM ground truth, tracked changes, comment anchors). Never use python-docx's `Document().save()`.

🔴 **Four traps when a script inserts tracked changes**; all four passed preflight, validation and italic checks. Only a word-level diff of the parent against the accept-mode text caught them, so read that diff after any scripted edit.
1. **Smart Cut.** Word's `SmartCutPaste` (default ON) also deletes the adjacent space on a tracked delete ("anddried"). Turn it off for the run.
2. **Offsets count hidden deletions.** In Final view Range offsets still count characters already deleted under tracking, so a match that crosses an earlier deletion lands in the wrong place. Assert `doc.Range(a, b).Text == old` and split the patch around the deletion.
3. **Deleting your own insertion removes it.** When user and script share one author name, deleting a range holding such an insertion shrinks the document, and a precomputed offset then lands in another paragraph. Re-read the deleting Range's `.End` after the delete to place the insertion.
4. **Runs shredded by many accepted changes** (an Abstract of 40 runs) leave no contiguous anchor. Rebuild the paragraph (keep `<w:p>` and `<w:pPr>`, harvest formatting `<w:rPr>` from existing runs, split runs only where formatting changes: 40 → 6) per `section_revision_protocol.md` Step 6.
5. **The author may be editing the same file.** Keep the md5 of the XML you read, re-check it right before writing, abort on mismatch; assert every anchor count is exactly 1; take the backup from the CURRENT file.
6. **Replacing media and `document.xml` in one pass** produced a file Word judged damaged although the same two members passed two checks: validate with `word_validate`-style tooling after a figure replacement and, on failure, rebuild by member-level replacement.

Model-based Results paragraphs: `writing_voice_extended.md` A16-A20 (magnitude as a number, source and multiple; no itemized cost lists; say WHAT the problem is; scenario names matched to the table; plain-text citations in the reference-manager format). Review-manuscript absolutes ("cannot", "no X exists", "the only", "complete absence") are A21: an absence claim carries its search scope.

#### Interactive live editing (the author watches Word)
When the author keeps the manuscript open and reads it live ("Word 열어놓고 볼 테니 고쳐줘"), use the docx skill's LIVE EDIT workflow (attach to the open document with `scripts/word_live_edit.py`, `GetActiveObject`). Edits show on screen at once and the author approves each (or Ctrl+Z), so this is the only mode in which editing the open original directly is allowed. Safety rules (no concurrent edit, 255-character split, U+202F special spaces, italic reapplication, field preservation) are in the docx skill. End the session by re-extracting with `manuscript_text.py --mode accept` and independently re-checking numbers, italics and citations. Large unattended QC sweeps and multi-file batches do not belong here: use the working-copy flow.

#### Queue mode (a stream of corrections)
When the author reads down the text throwing corrections ("this looks wrong", "drop the last sentence of 3.2", "Fig 4 unit is wrong"), collect them in the docx skill's patch queue instead of writing each into Word: intake (resolve each vague instruction to an old/new string with a unique anchor) → wording (write-time notation rules) → verification against the queue file, which does not need Word → ONE serial apply with one save → ledger. Only intake, wording and verification can run in parallel; Word COM injection is serial. Parallel agents each write their own queue file and the operator merges the directory once, conflicts reported before any write. Held items are always reported to the author: a silently dropped patch looks like a lost request. On resume read the ledger first.


## 5. Queueable vs serial patches

 A patch may go through the patch queue only if it is an exact `old` → `new` string pair with a **unique anchor under 255 characters**: sentence replacement, terminology unification, numeric correction, citation-marker insertion. It is **serial** (main session, one writer; paragraph rebuild = `section_revision_protocol.md` Step 6 with its md5 guard) when ANY of these holds: whole-paragraph rewrite; a live reference-manager field has to move; runs are shredded so no contiguous anchor exists; a comment anchor is involved; the edit crosses a paragraph boundary. When unsure, serial.
