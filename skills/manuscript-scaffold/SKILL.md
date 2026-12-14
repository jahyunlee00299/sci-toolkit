---
name: manuscript-scaffold
description: "Turn fragments (slides, raw data, figures, notes) into a first-pass manuscript skeleton in submission-format Word: IMRAD headings wired to results with traced evidence and confidence markers, plus a question bank. Triggers: how do I structure this paper, draft a paper outline, can I write a paper from these results, draft a paper from my data, build a manuscript skeleton. An existing draft is manuscript-pipeline."
license: MIT license
metadata:
    axis: Writing
---

# Manuscript Scaffold: from fragments to a wired skeleton

## What problem this solves

A beginner does not struggle with "what is IMRAD". They struggle with **wiring**: which of my
results goes where, what claim does each one support, and what am I allowed to say given what
I actually measured.

So this skill does not emit a generic template. It reads what the user *has*, proposes a
skeleton, wires each result to the evidence file that backs it, and then **asks** about
everything it could not infer instead of inventing it.

The hard boundary: **no sentence asserting a scientific result is ever generated.** Every
unresolved slot is a visible `[TO WRITE]` marker and a question, never prose. The one
exception is placement, not writing: `render_docx.py --prose` puts paragraphs that
manuscript-pipeline's dictate mode drafted and gated under their headings, each traced to the
author's ledger, and refuses a run the gate does not vouch for. Fabricating a claim the user
then has to detect and delete is worse than a blank.

## When to use

- The user has data, slides or figures but no manuscript yet
- "How do I write this up?", "draft an outline", "what can these results support?"
- A folder is handed over with no structure decided
- A student needs to see what their results can and cannot support

**Not** for: editing an existing manuscript (`manuscript-pipeline`), finding literature
(`research-search`), writing a review document (`literature-review`), or turning a spoken or
scattered plan into a document (`spoken-plan-restructure`, use it first when the input is
dictated notes rather than data and figures).

## The four stages

```
1. collect   what material exists, and what is missing
2. scaffold  IMRAD skeleton, results wired to evidence, confidence-marked
3. questions everything unresolved, ordered by leverage
4. render    submission-format .docx
```

Run the scripts from this skill's folder with `python`.

### Stage 1: collect

```bash
python scripts/collect_materials.py "<project folder>" --json inv.json
```

Classifies every file into `figure / rawdata / slides / document / literature / references /
code` and reports what is **missing**; that absence drives the question bank. The walk is
depth-limited and detects cloud-only placeholder files, so it never forces a download from a
synced folder.

A PDF is treated as **literature** unless its filename says figure. A downloaded paper
misfiled as a figure would invent a result unit backed by someone else's work.

### Stage 2: scaffold

```bash
python scripts/build_scaffold.py --inventory inv.json --out scaffold.md [--type research|review]
```

Emits the skeleton with a result-unit table:

| # | result unit | evidence traced | claim | status |
|---|---|---|---|---|
| 3.1 | Figure 1 | Fig1_conversion.png | **OPEN: what does this figure show?** | `[?]` |

Markers: `[o]` traced to a file or to the author's own words, `[~]` inferred from filenames or
titles, `[?]` **must be answered by the author**. Leftover `[TO WRITE]` and `[?]` markers are
counted by manuscript-pipeline's `scripts/hole_check.py` (`--mode final` fails on any).

### Stage 3: questions

```bash
python scripts/build_questions.py --inventory inv.json --scaffold scaffold.md --out questions.md
```

Four tiers ordered by leverage: scope first (answering late invalidates structure), then one
question per unwired result, then framing, then methods. Every question names the slot it fills
and why it matters. A question whose answer would not change the scaffold is not asked.
`unknown` is an explicitly valid answer: it routes that slot to a literature search or an
experiment instead of into fabricated prose.

### When the author has dictated (a ledger exists)

When the author wants to TALK the paper ("I will talk, write the paper"), the entry is
`manuscript-pipeline` dictate mode (`references/dictate_mode.md`): it keeps transcript, ledger,
drafted sections and rendered docx in one run folder and calls this skill's renderer itself.
This skill stays the entry for files with no talking (slides, raw data, notes).

A dictate run leaves a `ledger.json` (manuscript-pipeline `references/ledger_schema.md`). Pass
it to stages 2 and 3:

```bash
python scripts/build_scaffold.py --inventory inv.json --ledger <run>/ledger.json --out scaffold.md
python scripts/build_questions.py --inventory inv.json --scaffold scaffold.md \
                                  --ledger <run>/ledger.json --out questions.md
```

- A display item the author named ("Fig. 1") is a result unit even with no figure file, and a
  raw-data file carrying that number attaches to it.
- The claim cell holds the author's own statements with their ledger item ids, marked `[o]`:
  ledger text, never a generated sentence. An item whose number conflicts with its source, or
  has no source, is named by id only.
- A fixed question whose slot the dictation covers is listed under "Answered in the dictation"
  and not asked again ("I do not know" and "later" count as answers). The generic methods
  question becomes one question per setting that neither the protocol nor the author stated
  (read from `reconcile.json` next to the ledger).
- An unreadable ledger exits 2 and writes nothing. Without `--ledger` both stages behave as
  before.

`scripts/ledger_adapter.py` is the one reader of the ledger in this skill (slot-to-question map
in `QUESTION_SLOTS`).

### Stage 4: render Word

```bash
python scripts/render_docx.py --inventory inv.json --out draft.docx [--title "..."] [--type research|review]
```

With drafted paragraphs of a dictate run (`<run>/sections/<slug>/pNN.md`):

```bash
python ../manuscript-pipeline/scripts/dictate_state.py gate <run>   # gate every slice, write gate.json
python scripts/render_docx.py --prose <run> [--inventory inv.json] [--title "..."] [--out x.docx]
```

- Default output is `<run>/draft_vNNN.docx`, the next free number; an existing file is never
  overwritten (exit 2).
- Refused, with nothing written: no `gate.json` (exit 2), a slice or the ledger changed after
  the gate, an ungated or failed slice, a section that fails its packet check (exit 1), a
  section slug the layout has no place for (exit 2; `--type review` places any other slug as a
  thematic section).
- A drafted section replaces that section's slots; an undrafted one keeps them. `{{N:nid}}` is
  printed as value and unit, `{{N:nid|word}}` as the word, and a hole stays the red literal
  `[[HOLE:kind:id|need]]` token. Page 1 carries a DRAFT banner while any hole or slot is open.
- The file is written to a temp path, read back (holes on the page equal the holes of the
  slices, no token left, every paragraph and subsection heading present) and structurally
  checked; only then is it moved into place. `scripts/prose_source.py` is the one reader of a
  run.
- A drafted Experimental section may open each slice with `## <title>`: it is written as
  Heading 2 "2.1 <title>", "2.2 ...", replacing the skeleton's fixed 2.x slots.
- Drafted `highlights` and `cover_letter` are not part of the manuscript: they are written
  beside the docx as `highlights_vNNN.md` and `cover_letter_vNNN.md` (never named `draft_v*`).
- In a `--prose` render every paragraph the renderer adds around the drafted prose (banner,
  title and author block, keyword line, skeleton slots, caption templates) carries the
  paragraph style `DictateScaffold` (based on Normal, so the page looks the same). The dictate
  judge skips exactly those, and the read-back refuses a drafted paragraph that carries it.

Format defaults (A4, margins 3.0 / 2.54 cm, Arial 12 pt, double spacing, Heading 1 = 14 pt,
`Fig. N.` captions with a bold label, `w:eastAsia` set on every run) are in
`references/submission_format.md`. Change the constants at the top of `render_docx.py` for a
different journal.

**Title page.** The author block ships with placeholder names (`A. Author`, `D. Author`) and
the standard markers as real superscript runs: `a` affiliation, `†` equal contribution,
`*` corresponding author, plus an example affiliation. It is scaffolding to delete, not a claim
about authorship. Edit `PLACEHOLDER_AUTHORS` / `AFFILIATION` in `render_docx.py` to change it.

**Caption templates.** A `Figure, table, and scheme captions` section after the references
carries one `Fig. X.` / `Table X.` / `Scheme X.` template each, with the convention written
into the guidance (define symbols, state n and error bars, units in column headers, no
citations in a caption). `X` is a non-number on purpose so a template is never mistaken for a
real caption wired to a result unit.

## The default structure (why the output looks like this)

Details in `references/structure_patterns.md`.

1. **Four sections**: `1. Introduction -> 2. Experimental section -> 3. Results and discussion
   -> 4. Conclusions`. Results and Discussion are merged: a separate Discussion invites a
   second, vaguer pass over the same results.
2. **The Introduction gap is the densest move and it recurs**: state prior work, cut it with a
   limitation, state the next body, cut again, narrowing to what this paper does.
3. **Objective follows problem**, never precedes it.
4. **One figure = one claim.** Do not ask "what does my data mean" over the whole data set; ask
   once per figure, and that answer is the sub-heading.
5. **Results sub-headings assert, they do not label**: capability -> reality -> scale ->
   economics. `3.1 HPLC data` labels; `3.1 Establishment of a two-enzyme assay for malate
   oxidation` asserts.

To check these against your own field, measure your documents with `scripts/measure_format.py
<file>.docx` (page, fonts, spacing, headings, captions) and compare heading sequences.
Collapse versions of one manuscript first.

## Handoff

Once the questions are answered, this skill is done. Drafting prose, QC and citations belong to:

- `manuscript-pipeline`: IMRAD writing, self-review, academic QC, dictate mode
- `academic-term-rules`: nomenclature (species italics, cofactor notation, units)
- `endnote-citation-injection`: the reference library
- `spoken-plan-restructure`: spoken or scattered notes before any skeleton exists

## Constraints

- Never fabricate a claim, number or citation. Unresolved means `[TO WRITE]` plus a question.
- Filename parsing lives **only** in `scripts/labels.py` (`test_labels.py` enforces this). The
  same word-boundary bug was written three times across three files before that module
  existed: `\b` does not match between a letter and a digit, and real filenames join tokens to
  digits and underscores.
- In a cloud-synced folder use the depth-limited walk only: no recursive glob, no bulk read.
- Numbers entering the manuscript still need a source of record and an independent check. This
  skill wires structure; it does not certify values.

## Tests

```bash
python -m pytest -q -p no:cacheprovider -o python_files='test_*.py' scripts/tests
```

`test_render_prose.py` needs the sibling `manuscript-pipeline` skill and skips without it; the
Word tests need python-docx and skip without it.

## Requirements

Python 3.9+, `python-docx` (Word rendering and `measure_format.py`). No network, no API key.
