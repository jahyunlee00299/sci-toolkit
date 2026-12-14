# Whole-manuscript narrative pass: the version workflow

`section_revision_protocol.md` is the per-sentence loop for ONE section. This file is the frame
around it when the job is "check the wording of the whole paper" and runs over many versions: how a
pass is chosen, what each version must prove, what is fixed autonomously and what is parked for the
author, and how the next session picks it up. It was distilled from many versions of
research papers; every rule is written for any paper, and every paper-specific value comes from its
profile (`references/papers/<id>.yaml`, `scripts/paper_profile.py`, format in `papers/README.md`).

## 0. Resolve the paper first

```bash
P=scripts/paper_profile.py
python $P detect "<docx or folder>"     # -> profile id, or NONE (write a profile: references/papers/README.md)
python $P show <id>                     # journal, audience, refs_dirs, gates, domain_terms, decisions, notes
python $P current <id>                  # newest Main/SI on DISK by version group, not the manifest's claim
```

Read `decisions`, `banned_constructions` and `notes` before the first proposal: they are author
rulings that bind only this paper (for example an audience ruling behind A36). A review paper turns
on A21. If `current` and the manifest disagree, the disk wins and the disagreement is reported (a
manifest lags the disk more often than expected).

## 1. Version discipline (one change set = one new file)

- Every pass writes a NEW version next to its parent, tracked changes under the author name the
  paper already uses, and records parent + child md5. Never edit the parent in place, and **never
  edit a version that has an open branch**: two sessions branching from one parent reuse version
  numbers and modify the parent under the branch, and an index check can still pass. Before
  numbering, read the manifest's working entries AND list the folder; take the next free number from
  both.
- Take the number, the copy and the parent record from a tool when the paper's profile defines a
  branch naming scheme (`branch_name`), not by hand: next free revision from disk, superseded and
  withdrawn folders AND the manifest; exclusive create, so a second session with the same number
  fails instead of overwriting; refuse a parent that is open in Word. Lineage-aware tooling of this
  kind belongs to the docx skill (not in this repo); without it, do the same three checks by hand.
- Superseded files move to the profile's `superseded_dir`, never deleted; a withdrawn draft moves
  aside and its number is not reused.
- A file whose md5 moved while nobody edited it is not evidence of an edit (Word rsids, sync-service
  stamps): compare accept-text md5, not whole-file md5.

## 2. Choose passes by tier, one tier per version

The passes, in order:

| order | pass | who decides |
|---|---|---|
| 1 | Author-directed construction sweeps (`banned_constructions`: `, so` joins, demonstratives, back-referencing pronouns): the Step 3d census of `section_revision_protocol.md` | author rules once, sweep is mechanical |
| 2 | Lint passes (notation and AI-tell lint, in-paragraph duplicate numbers A34, gate triage) | **autonomous** |
| 3a | Section and paragraph structure pass: reverse outline per section (`cohesion_lint.py --outline --outline-last`), then paragraph boundaries and paragraph plans (`cohesion_and_flow.md` sections 9, 8, 7; A60, A59, A58). Runs BEFORE the sentence-connection pass because a moved, merged or completed paragraph gets a new first and last sentence | author options, never autonomous |
| 3 | Sentence-connection pass, ranked 1-3 (Step 2 neighbour coherence). Candidates: `scripts/cohesion_lint.py <docx> --paper <id>` (unlinked runs, bare demonstratives, vague hits); procedure: `cohesion_and_flow.md` | author options |
| 4 | Awkward-sentence pass, ranked 1-2 | author options |
| 5 | Compression by grade (cut only grade-C sentences first) | author options |
| 6 | Full re-check, then self-correction of the previous pass's own artefacts | autonomous for mechanical, options for wording |

Triage every finding into a tier before touching anything, apply ONE tier per version, and keep the
deferred tiers on a named list in the ledger. Mixing tiers in one version makes the delta
unreviewable. The notation lint is `scripts/nomenclature_lint.py`.

**Autonomous vs options.** Gate triage and mechanical cuts are swept across Main AND SI as tracked
changes in a new version and reported once as a list. Anything that needs the author's voice (a new
sentence, rewording a cited claim, choosing between readings) goes through numbered options
(section-revise), with held items labelled "awaiting author decision".

## 3. Never change a number inside a wording pass

When a pronoun or `that point` is replaced by its noun, the number behind it becomes visible, and
it can be wrong: a value that reproduces only on a discarded rawdata grid, or a "purity" that is
really a yield (A54). Re-derive the number from the rawdata the render script reads, but do NOT edit
it in the wording version: park it for the author with the recommended value and its source path,
and route it through the number gates in its own version (`manuscript_ssot_manifesto.md`).

## 4. What every version must prove (delta vs parent)

Run the SAME gate set on parent and child and judge only the delta; a new finding that is not the
intended change is a failure, a pre-existing one is recorded, not re-litigated:

1. Reject view byte-identical to the parent's accept text; accept view md5 == the expected text
   built by plain string replacement.
2. Word-level diff of accept text: "only the intended N regions changed". This is the only check
   that catches the scripted-edit traps (smart-cut spacing, offsets shifted by hidden deletions,
   inserts by the same author vanishing on delete) that structural validators pass.
3. Every edit operation file passes an anchor guard (each anchor matches exactly once) when the docx
   skill's guard is available.
4. Structural: docx preflight, Word-open validation, blank-page check and redline completeness (docx
   skill scripts, not in this repo).
5. Content: `numeric_consistency_check.py`, `main_si_concordance.py`, the cross-reference,
   caption-abbreviation and notation checks if present in `scripts/`, plus the profile's `gates` in
   order; `figure_caption_pagination.py` when a float moved.
5b. Paper plan: `argument_plan.py check <head.docx> --paper <id>`; with a profile the canonical is
   the baseline, so `LENGTH-DRIFT` reads each section against the canonical and not against the
   parent branch. Findings on scope, promised terms, claim placement and display items are author
   options (`argument_plan.md` section 3). No plan for the paper yet: say so in the report instead
   of omitting the line, and still run `argument_plan.py anchoring <head.docx>` (no plan needed):
   runs of Results paragraphs that cite no table, figure or scheme, parent against child (A68).
6. Wording delta: `sentence_opening_check.py` and `cohesion_lint.py` on parent and child. A
   cohesion pass that names nouns for pronouns can raise the `The`-opening rate across its threshold
   while every content gate stays the same (`cohesion_and_flow.md` section 9b).
7. Before promotion, re-read the canonical file's md5: another session may have promoted a new
   canonical between this pass's snapshot and its build, and only an md5 assert catches it. Compare
   the canonical's TEXT hash with the one the head was branched from; if it moved, stop.

Report one line per gate (`tool | exit | findings | delta vs parent`); exit 2 is BLIND, never a pass.

**"Delta vs parent" resets every branch; also report the delta vs the CANONICAL.** Many
branches can each compare themselves with the one before and each report "same as the parent", while
numeric findings creep up, the accept view grows by a few percent per step, a new body sentence
(`Table 2 ranks ...`) starts reading as a caption, and changed paragraphs leave the pending redline
through range-accepts and flattened rebuilds. None of that is visible one branch at a time. At every merge and before every handoff run the gate set with the canonical as the
baseline (`numeric_consistency_check.py --baseline <canonical report>`), and put three numbers in the
manifest entry: words canonical -> head, paragraphs changed, paragraphs not restored by reject-all.
The body total hides where the words went: add the section table of `argument_plan.py check` (words
per section, canonical -> head) for every section it flags.

**Adversarial verification of the edit list comes before promotion, on the built accept text**, and
the operation file is frozen while it runs: the verifier judges the file that produced the text it
reads (an edit list changed mid-verification forces the verdict to be mapped back by hand).

## 5. Record it so the next session can resume

Each manifest entry carries: a header `<head> (<date>, <topic>), Main vX (md5, parent vY) / SI vZ`,
the ledger path (Step 5b of the protocol), the change bullets with reasons, trap notes, the
verification block (section 4), **"not done yet (author decision)"**, the parked list from sections
2-3, and a revert command. The parked list is the handoff: the next session starts from it and the
ledger, not from the transcript. After a promotion, rebuild any derived index the profile names.
