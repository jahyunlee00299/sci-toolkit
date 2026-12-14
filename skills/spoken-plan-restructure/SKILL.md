---
name: spoken-plan-restructure
description: "Restructure a spoken, dictated (speech-to-text) or fragmented plan or memo into a clean structured document without losing or inventing anything: every source sentence is traced to an output item or dropped with a reason, numbers/dates/times are preserved, transcription noise and unclear parts become visible questions. Triggers: restructure my notes, clean up a dictated plan, organize a voice memo, structure scattered plan fragments. Fragments to a paper skeleton is manuscript-scaffold; an existing manuscript is manuscript-pipeline."
license: MIT license
metadata:
    axis: Writing
---

# Spoken Plan Restructure

Input: a plan said aloud, typed in bursts, or pasted from several places (repetition, filler, jumping order, speech-to-text slips).
Output: one structured document (Markdown by default, in the language of the source; Word via a docx tool if asked).

Hard boundary: **restructure, never create.** No new fact, number, date, owner, reason or decision. Anything not in the source is a visible question, not prose.

## Procedure

1. **Number the source.** `python -I scripts/restructure_ledger.py split SRC.txt > units.json` gives `S001...`. Save pasted text to a scratch file first.
2. **Classify each unit** (read all of it before writing): `goal`, `decision`, `todo` (who/what/when), `fact`, `idea`, `question`, `risk`, `filler`, `duplicate`.
3. **Choose the skeleton from the content, not a template**: goal, decisions, steps in time order (merge scattered mentions of the same step), open questions. A plan with deadlines gets a dated table; a thinking-aloud memo gets themes.
4. **Write the document**, keeping the speaker's wording for decisions and numbers. Repeated mentions merge into one item that cites all its source ids.
5. **Transcription noise**: a word that looks like a mis-hearing (homophone, cut-off name) stays as spoken with `[?]` and goes to the question list with the candidate reading. Never silently correct names, units or numbers.
6. **Write the ledger** `ledger.json`:
   ```json
   {"items": [{"id": "I1", "kind": "todo", "src": ["S001", "S004"]}],
    "dropped": [{"src": "S002", "why": "filler"}]}
   ```
7. **Gate (executable)**: `python -I scripts/restructure_ledger.py check SRC.txt ledger.json OUT.md`. Exit 0 required: every unit used or dropped with a reason, no unknown id, every number/date/time of a used unit present in OUT.md. Fix the output, never the ledger, when it fails. A drop reason other than `filler` / `duplicate` / `noise` goes to the user.
8. **Report**: counts (units, items, dropped), the `[?]` list, and the questions. Offer the ledger on request; do not paste it.

## Multi-turn dictation with spoken numbers

When the same plan arrives over several turns, or the speaker says numbers as words (Korean "칠십팔 퍼센트" = 78 %), use the turn-aware path:

- `split SRC.txt --prefix T01` per turn gives ids `T01.S001...`; merge the lists into one `units.json`.
- `check --units units.json ledger.json OUT.md` is the coverage gate over the merged list.
- `check-facts units.json ledger.json` is the number gate: every number in a unit (ASCII or spoken Korean, read by `scripts/knum.py`) must sit in `numbers[]` of a ledger item that cites THAT unit, or the unit is dropped with a reason. A number placed on an item citing a different unit does not count. Two equal values in one unit need two records.
  ```json
  {"items": [{"id": "I1", "src": ["T01.S003"],
              "numbers": [{"nid": "N1", "said": "칠십팔 퍼센트", "value": 78, "unit": "%"}]}]}
  ```
- `python -I scripts/knum.py "수율 칠십팔 퍼센트"` prints what the normalizer reads as JSON; `--self-test` runs its assertions.

`knum.py` reads a Korean numeral only when a unit or counter word is attached (so "이 결과", "한 것", "일을" are never numbers), reads hedged numerals ("약", "정도", "쯤") as approximate, and deliberately skips ordinals and "반" (half). Check its doc string for the exact coverage before trusting an unusual phrase.

## Exit codes

`0` pass, `1` problems found (each printed as a `FAIL` line), `2` BLIND: an input is missing, unreadable, empty or not valid JSON. Exit 2 is never a pass; the gate could not judge.

## Limits

Unit splitting is sentence-level, so a long run-on sentence is one unit. `check` compares ASCII numbers with the output text; matching is by value, not by unit. Ordinals and "반" are not read as numbers. The gate proves coverage and number preservation, not that the restructured wording is faithful: read the output against the source once before sending it on.

## Style

Short items, one idea each; tables only for dated steps; no summary sentence that the source did not say. Run `avoid-ai-writing` in detect mode only if the document is going to another person.

## Related

- `manuscript-scaffold`: fragments to a paper skeleton.
- `manuscript-pipeline`: an existing manuscript; its dictate mode (`references/dictate_mode.md`, `scripts/dictate_run.py`) drives the multi-turn path above for paper dictation, and `scripts/dictate_reconcile.py` compares each spoken number with raw data afterward.
