# Dictate mode: design rationale

The operating procedure is `dictate_mode.md`; this file records why the mode is shaped the
way it is, so a change to one script can be judged against the design.

## Goal

The author dictates in any order (what was done, what came out, what it means). The skill
writes the paper section by section into a submission-format docx, stops only for decisions
that belong to the author, and leaves every unverified number or citation as a visible hole.
Nothing is asked during the talk: a missing fact is a hole, never a blocking question.

## Author flow

1. Start: a run folder is created; nothing is asked.
2. Talk turns, any order. After each turn the reply has one fixed shape: progress board,
   what was written this turn, at most 4 batched questions with a recommended answer each
   (never blocking), the docx path. "I do not know" becomes a hole and is not asked again.
   A correction supersedes the old fact and the paragraphs that used it are rewritten.
3. End: ONE decision list with closed categories only (journal, claim scope and strength,
   first/novel wording, include or exclude a result, display count, spoken-vs-rawdata
   conflicts, interpretations the author did not state).
4. After the author answers once, affected paragraphs are rewritten; from there on the work
   is ordinary sentence-level revision.

## State (one folder per paper, on disk, resumable)

| File | Content | Written by |
|---|---|---|
| `transcript/T##.txt` | the author's turn, verbatim | the capture step, never the model (the model only reads it) |
| `units.json` | `T01.S004`-style units | `restructure_ledger.py split --prefix` |
| `ledger.json` | items with `kind` (method / observation / interpretation / claim / cite_wish / answer / correction / decision), `slot`, `en`, `supersedes`, `numbers[{nid, said, value, unit, source, status}]` (`ledger_schema.md`) | the model classifies, scripts verify |
| `ARGUMENT_PLAN.yaml` | plan with `status: provisional` and ledger ids per claim | `argument_plan.py init --from-ledger` |
| `sections/<sec>/pNN.md` | one paragraph per file; numbers as `{{N:nid}}` tokens; every sentence carries a ledger id, a citation marker or a hole | the drafting lane |
| `STATE.json`, `gate.json`, `DECISIONS.md` | slice status, gate results, question log, the closed decision list | scripts |
| `draft_vNNN.docx` | numbered snapshot, holes in red, DRAFT banner while any hole is open | the optional renderer |

A number's `source` is a rawdata pointer, a protocol pointer, or a reference pointer
(`ref:<RecNum>#<page or section>`, for a paper without rawdata). Settings such as temperature
and pH have no rawdata and are grounded in the protocol.

## Rules that make "straight through" safe

- **Numbers only as tokens.** Prose may not contain a bare number outside an allowlist
  (figure and table numbers, EC numbers, citation markers). A token must point at a live
  ledger number; superseded or conflicting numbers fail. Counts in words are tokens too.
- **Every sentence is sourced.** Result and method sentences carry a ledger id. A sentence
  that compares with the literature, states prior work or names a mechanism needs a citation
  marker or a `cite` / `interp` hole. Citation candidates are collected before the
  Introduction is drafted, and a citation closes a hole only when a stored source contains a
  verbatim quote for it (`dictate_cite.py`).
- **One hole grammar**, counted (`hole_grammar.md`).
- **Gates are enforced, not remembered.** The renderer refuses a slice whose gate record is
  stale or failed; a stop check runs while a run is open.
- **Section driver.** Each section is drafted by a fresh headless lane started from
  `STATE.json` with a fixed contract (ledger rows for the slot, plan brief, section recipe),
  so a cut session loses one paragraph. The main session keeps intake and decisions.
- **Exit contract.** 0 pass, 1 findings or work pending, 2 BLIND (nothing could be checked).
  A BLIND result is never a pass.
- **Rule precedence.** Dictate mode overrides the editing defaults that would stall it (open
  Word first, a tracked change per option, a structure change as an author option, a
  paragraph plan shown before writing); each is mapped to the end decision list.

## Decisions

1. The run folder is a git repository outside any cloud-synced folder; only the docx
   snapshot is copied next to the manuscript.
2. The scaffold never places a sentence without a ledger source; with the prose renderer it
   places pipeline-drafted, traced prose.
3. One fresh standard-tier lane per section.
4. New research papers default to a merged "Results and discussion".
5. A paywalled source becomes a `cite` hole instead of a question.

## Limits

Validated on synthetic fixtures only; review papers and unusual section sets have no packet.
The candidate rules of `dictate_reconcile.py` were written against one synthetic fixture and
read csv/tsv tables only.
