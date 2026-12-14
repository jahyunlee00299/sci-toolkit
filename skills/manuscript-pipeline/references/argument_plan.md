# Argument plan: the paper level, above the section

`cohesion_and_flow.md` works inside a section (reverse outline, paragraph boundary, paragraph,
sentence) and `writing_voice.md` works on sentences. Neither holds what the whole paper argues,
which section owns which claim, how long each section should be for its importance, or which
table, figure or scheme carries which claim. This file and `scripts/argument_plan.py` hold that
level. Rules: A64 to A68 in `writing_voice_extended.md`.

## 0. Why this level exists

Each of these passes every paragraph and sentence check, because none of them is visible inside
one section.

| what goes wrong | finding code that reads it |
|---|---|
| Revision branches each report "same as the parent", yet the body keeps growing relative to the canonical version | `LENGTH-DRIFT` (baseline = the canonical version, not the parent) |
| The Abstract and one Results section claim a priority ("the first ... of this route") and the Introduction states the same priority with another scope | `SCOPE` |
| The Introduction promises three quantities; the pay-off section returns to two | `PROMISE-UNPAID` |
| The Introduction claims a gap and the Abstract never states the answer | `NOT-STATED` |
| A new source is cited in the Conclusions | `CONCLUSION-CITES` |
| Several names for two scenarios across Abstract, body, captions and SI | `ONE-NAME` |
| A paragraph printed twice after a section rewrite | `RESTATED` (only for a claim that has a marker) |
| Review prompts such as "the order" and "it overlaps" recur session after session | run `brief` before a section is written |

## 1. The plan file

One YAML file per paper, in the paper folder (paper-profile key `argument_plan`, default
`ARGUMENT_PLAN.yaml`). It is drafted from the manuscript, edited by the model, and confirmed by
the author item by item.

```yaml
confirmed: "2025-01-01"  # plan-level: everything below is confirmed; or put it on single items
central_claim: "one sentence the reader should believe at the end"
limits: {total: 12000, abstract: 250, display_items: 6}
sections:
  - id: "3.6"            # heading number, or the heading text when headings carry no number
    title: Comparison    # lets the plan follow a renumbering (SECTION-MOVED)
    job: "all variants compared on one activity basis"       # one phrase; a section without a job is a cut candidate
    importance: A        # A = the paper fails without it, B = supports an A, C = frame or context
    words: 900           # target on this tool's count axis; `tol: 20` overrides the 15% tolerance
    needs: ["2", "3.1"]  # sections the reader must have read first
    introduces: ["Variant-X"]  # terms this section is the first to use
    display_anchored: true      # optional: read its paragraphs for display citations (section 4b);
                                # default = top-level sections titled Results; false exempts a section
claims:
  - id: C1
    text: "the claim as one sentence, not a copy of the Abstract sentence"
    importance: A
    owner: "3.6"                   # where the evidence is; the claim is ARGUED only here
    stated_in: [Abstract, "1", Conclusions]   # where it may be stated in one sentence
    marker: "first (kinetic|activity) (assay|characterization)"   # regex finding every statement of it
    scope: "glucose-based"         # phrase every one of those sentences must carry
    terms: [titer, yield, "(?<!specific )activity"]   # promised words the owner must return to
    terms_in: ["3.6"]              # optional; default = the owner
    display: ["Table 5", "Fig. 6"] # or `display: none` when the text alone carries it
    words: 400                     # optional allotment inside the owner section
display:
  - id: "Table 5"
    shows: "activity per mg by variant"  # what the reader takes from it, one phrase
    owner: "3.6"                   # the section that must cite it
    claims: [C1]
    role: evidence                 # or overview / method: those need no claim
graphical_abstract:                # optional; `limits: {graphical_abstract: required}` makes it mandatory
  shows: "one enzyme, three substrates, one activity basis"
  claims: [C1]                     # each must be stated in the Abstract (its marker is read there)
style:
  person: no-we                    # or: we
  tense: "past for what a study did, present for what the review concludes"   # shown, not checked
  one_name:
    - {use: "Variant-X", not: ["variant X", "X variant"]}
  notes: []
```

`marker`, `scope` and `terms` are regular expressions, case-insensitive. A claim without a marker is
**not read in the text**; the report prints `claims read in the text: k of n`, and a plan in which
no claim has a marker is the finding `CLAIM-UNTRACED`, not a pass.

## 2. Procedure

```bash
AP=scripts/argument_plan.py            # relative to this skill folder
python $AP init  <docx> --paper <id>                 # draft; never overwrites a plan without --force
python $AP budget --paper <id>                        # recommended words by section and by claim
python $AP check <head.docx> --paper <id>             # a branch is compared with the canonical
python $AP brief --paper <id> "3.6"                   # before writing or revising section 3.6
python $AP check <head.docx> --paper <id> --section "3.6"   # when a subsection is closed
python $AP anchoring <docx>                           # display-citation runs, no plan needed
```

Exit codes: 0 no finding, 1 findings, 2 BLIND (unreadable file, no sections parsed, no planned
section found). 2 is never a pass. `--paper <id>` is optional everywhere; explicit paths work.

1. **Draft (`init`).** The draft lists every section with its current words, every Abstract and
   Conclusions sentence with the two body sections that share most with it (tf-idf cosine), every
   priority or absence sentence (`first`, `the only`, `no ... has been reported`), and every
   table, figure and scheme with the section that cites it most. Each value carries the reason it
   was recommended. Abstract sentences that pair with a Conclusions sentence are drafted as A
   claims, the others with a number or a priority word as B.
2. **Edit the draft before anyone sees it.** Rewrite each claim as a claim (who, what, on what
   basis), merge duplicates, write `marker` and `scope` for at least the A claims, write each
   section's `job`, link each display item to its claims and write what it `shows`. Take the
   `terms` from the sentence in the Introduction that promises them.
3. **Recommend (`budget`).** Words are split among sibling sections by weight: 3, 2 or 1 per owned
   claim (A, B, C) plus 0.5 per owned display item, with the section's own importance as a floor;
   a confirmed target is kept. A row more than 25% from the current length is marked `<- review`.
   The weights cannot see background a reader needs or method detail a journal requires: adjust
   the numbers, and say why in one clause per adjusted row.
4. **Show the author ONE numbered list.** The recommendation is always given; the author never
   has to ask for it. Per item: current, recommended, the reason, and the alternatives.

   ```markdown
   ## Argument plan for confirmation (<paper>, <date>)
   Central claim: <central_claim>
   1. Claim C1 [A, recommended] <text> / owner 3.6 / evidence Table 5 / scope phrase `<scope>` - alternative: lower to B and merge into 3.5
   2. Section 2 [A] now 2,480 words -> recommended 1,900 (-580): it owns one C claim - alternative: keep the length (give a reason)
   3. Table 3 -> claim C2, owner 2.2 (cited 2.2 x4, 3.1 x1) - alternative: keep as overview, link to no claim
   4. Style: no first person (0 in the body), `Variant-X` everywhere (`variant X` 2 times)
   ```
5. **Record the answer.** `confirmed: <date>` goes on each item the author agreed to, in the same
   turn. An unconfirmed item is the finding `PLAN-UNCONFIRMED`, so a draft never reads as a pass.
   `BUDGET` and `INVERSION` are raised only on confirmed targets and confirmed importance.
6. **Write with the plan in view.** Before a section or subsection is drafted or revised, run
   `brief <section>`: its job, words left, the claims argued there with scope and promised terms,
   the claims only stated there (one sentence each), its display items and whether they are cited
   yet, what earlier sections hand over, the Abstract and Conclusions sentences that state the same
   claims, and the style sheet. The paragraph plan of `section_revision_protocol.md` Step 0c takes
   its "job" line from this output.
7. **Check when a subsection is closed** (`check --section`), at every merge and before every
   handoff (`check` with the canonical as baseline). Put the section word table in the version
   log next to the three numbers of `narrative_pass_workflow.md` section 4.

Order of work, fixed: **plan (this file), then section (`cohesion_and_flow.md` section 9), then
paragraph boundary (8), paragraph (7), sentence (1 to 5).** A finding at a higher level is settled
before the level below is touched, because a moved claim or a resized section changes which
paragraphs exist.

### 2b. No manuscript yet (dictate mode)

When the author dictates, the plan has to exist before the first section is drafted, so it is
drafted from the ledger (`ledger_schema.md`), not from a text:

```bash
python scripts/argument_plan.py init --from-ledger <run>/ledger.json --out <run>/ARGUMENT_PLAN.yaml \
      --decisions <run>/DECISIONS.md
python scripts/argument_plan.py check --plan <run>/ARGUMENT_PLAN.yaml --ledger <run>/ledger.json \
      --decisions <run>/DECISIONS.md
python scripts/argument_plan.py brief --plan <run>/ARGUMENT_PLAN.yaml --plan-only results_and_discussion
```

- The plan carries `status: provisional`, a `ledger: [ids]` list on every claim and a `pending:`
  list. A claim is one display item the author named (importance A, recommended) or one ledger
  claim item (B, recommended). A number still in conflict with its source is named by id, never
  printed, so reconcile first.
- `provisional` changes one thing: PLAN-UNCONFIRMED is printed as "decisions pending" and does
  not fail the check. Every other finding still fails. The author confirms once, at the decision
  turn: set `confirmed: <date>` and `status: confirmed`. A provisional plan must not be
  promoted into the paper's version lineage.
- `check --ledger` fails when the ledger moved on: a claim rests on a superseded item
  (CLAIM-LEDGER), a new claim item or display observation has no plan claim (LEDGER-UNPLANNED,
  DISPLAY-UNPLANNED), or a pending item is not in the decision list (DECISION-MISSING). While the
  plan is provisional, `init --from-ledger --force` redrafts it.
- No word targets are set: `budget` needs section lengths from a manuscript.
- `init <docx>` refuses a placeholder skeleton (half or more of the Abstract and Conclusions
  paragraphs are holes): a plan read from one would turn a `[TO WRITE]` line into an importance-A
  claim. Exit 2, nothing written.

## 3. What a finding licenses

Nothing by itself. Every finding prints the options; the model turns them into author options with
one marked `recommended`.

- **Never autonomous:** cutting text to meet `BUDGET`, moving a claim's owner, changing a scope
  phrase, dropping or adding a display item, reordering sections. A paper profile can also forbid
  a class of cut outright (for example a journal layout rule the author has declared advisory):
  read its `decisions` first.
- **Autonomous when reversible and tracked:** citing a display item from the sentence it supports
  in its owner section, replacing a `ONE-NAME` variant outside quotations and definitions,
  repairing a statement that lost its planned scope phrase when the phrase is the one the author
  confirmed.
- **A contradiction between sections is not machine-found.** `brief` with no section prints the
  claim ledger: every sentence that states each claim, side by side. Read it for owner, basis,
  number and strength of the verb (`shows` against `suggests`) before a Conclusions or Abstract
  pass. `numeric_consistency_check.py` reads the numbers; this ledger is for everything else.

## 4. Tables, figures and schemes

A display item is planned like a section: it has one job (`shows`), one owner section, and the
claims it carries.

- An A claim names its display item or says `display: none` (`CLAIM-NO-DISPLAY`). A reader who
  only looks at the floats should meet every A claim.
- An `evidence` item that no claim uses is a cut-or-relabel candidate (`DISPLAY-NO-CLAIM`);
  `overview` (a route map, a comparison table of the field) and `method` items are exempt.
- The owner section cites the item (`DISPLAY-OWNER-UNCITED`), and the claim's owner section cites
  the item that carries the claim (`DISPLAY-ELSEWHERE`): a table argued in 3.6 and cited only from
  2.1 is in the wrong place, or the claim is.
- A caption in the manuscript that the plan does not list is `DISPLAY-UNPLANNED`; a planned item
  with no caption yet is `DISPLAY-MISSING`; `limits.display_items` gives `DISPLAY-COUNT`.
- Numbering, citation order and caption form stay with `renumber_figures.py` and
  `figure_caption_check.py`. This level only asks what each item is for.

## 4b. Results are written around the display items (A68)

The tables, figures and schemes are made first and the Results describe them. Two checks follow
from that, and neither prescribes where in the paragraph the citation sits.

- **`DISPLAY-UNANCHORED`**: in a section that is read, three or more consecutive paragraphs (25
  words or more each) cite no table, figure or scheme. A section is read when its top-level title
  says Results, or when the plan sets `display_anchored: true` on it or on an ancestor; `false`
  exempts a section that is text by design. One or two uncited paragraphs are printed as `READ`
  lines and do not change the exit code. Options for a run: cite the item each paragraph describes;
  the paragraphs describe something no item shows yet, so an item is added (author decision); the
  section is exempted in the plan with the reason in its `job`.
- **Without a plan**: `argument_plan.py anchoring <docx>` prints the same table and runs. A
  document with no top-level Results title is exit 2, not a pass: a review is read through its
  plan, section by section.
- **Graphical abstract** (`GA-NO-CLAIM`, `GA-NOT-IN-ABSTRACT`): the picture is planned last, after
  the Abstract is settled. It lists the claims it carries, and each of them must be stated in the
  Abstract. The picture itself is not read; whether it shows what `shows` says is a look at the
  rendered file.
- **Not built:** two items that carry the same claim are not reported, because a table and the
  figure drawn from it legitimately share one. Whether a table, a graph or a scheme is the right
  form is not checked either. Both stay author questions in the numbered list of section 2 step 4.

## 5. Style across sections

Two different questions, kept apart:

1. **Is a convention kept?** One person, one name per thing. These are categorical: the style
   sheet states them, the tool lists every exception with its section and context (`PERSON`,
   `ONE-NAME`), and each exception is decided on its own.
2. **Is one section written unlike its siblings?** This is a comparison inside one manuscript by
   definition. The tool prints, per top-level section, the sentence count, median sentence length
   and the counts of `The` openings, connective openings, first-person sentences and hedged
   sentences. A section is named (`READ ...`) only when an exact two-sided test against the rest
   of the document, corrected for the number of tests, gives p < 0.05; sections under 20 sentences
   and Methods sections are not tested; a named section leaves the pool so one outlier is named
   once. The line prints both counts.

A `READ` line is a reading prompt. It never changes the exit code and never justifies a cut: a
density on one manuscript is not grounds for deleting restrictive markers (A62).

## 6. Counting

Words here are accept-view prose in whitespace tokens, with superscript citations and unformatted
reference-manager markers dropped, and captions (with their panel lines), table cells, headings and
the reference list excluded. The same rule is applied to the baseline, so a difference is a
difference; the absolute number is not Word's. A journal limit is recounted in Word
(`section_revision_protocol.md` Step 0) before any text is cut for it.

## 7. What is and is not validated

- The finding codes of section 0 are tested on a neutral manuscript-and-plan pair
  (`scripts/tests/test_argument_plan.py`): each incident raises its code and only its code; the
  agreeing pair raises none. Five growth steps of under 10% each are silent against their parents
  and are caught against the first version.
- The 15% tolerance, the 10% / 100-word drift thresholds, the claim weights 3 / 2 / 1 / 0.5 and
  the run length 3 are starting values. Re-measure on the first paper that carries a confirmed
  plan and adjust.
- Display anchoring is a signal, not a rule about where a citation sits: in revised papers the
  first citation is usually in the first sentence and parenthetical, so position and form are
  left alone. A review is not read by title for this check (it has no Results section).
- **Limits of the reader:** a heading needs a number, a known name or a Word heading style; a
  manuscript with bold-text headings parses as one section (exit 2 when no planned section is
  found). Superscript citations are dropped before the text is read, so `CONCLUSION-CITES` sees
  unformatted markers, bracketed numbers and author-year citations only. A marker is a regular
  expression: a claim restated in fresh words is not found (same limit as A61). English only.
