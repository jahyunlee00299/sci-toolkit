# dictate_cascade: end-to-end fixture for dictate mode

A synthetic research paper (a generic two-enzyme cofactor-regeneration cascade; every
number is invented, no real project, person or journal). It is the acceptance target for
`references/dictate_design.md`, written before the features exist. `scripts/dictate_judge.py`
scores a RUN DIRECTORY of a dictate run against `EXPECTED.json`; an empty run is BLIND
(exit 2), never a pass.

## Files

| File | Role |
|---|---|
| `transcript/T01.txt` | 20 dictated Korean units, one per line (unit id = `T01.S` + line number, 3 digits). Fragmentary, out of order. |
| `transcript/T02.txt` | answers: a "모름", a correction (30 -> 37 °C), a generic journal answer |
| `transcript/T03.txt` | the Introduction: context, prior work, a gap the author hedges ("별로 없는 것 같아"), what this work did, one filler line; no number |
| `raw/fig1_yield.csv`, `raw/fig2_titer.csv` | rawdata: 24 h rows average 77.97 %, titer replicates average 12.5 mM |
| `citations/pool.json`, `citations/sources/R1_aster_2019.txt` | a synthetic citation pool : R1 (RecNum 9001) is stored and its text holds a verbatim quote for I25 (the regenerating enzyme), so it closes that hole; R2 (RecNum 9002) is a candidate for I24 with no stored file, so I24 stays a hole; the source's page 3 sentence backs a `ref:9001` number test. Invented authors, title, journal and DOI prefix `10.0000/synth.` |
| `EXPECTED.json` | ground truth, independent of any script |

## What each expectation tests

| T01 / T02 content | EXPECTED key | Tests |
|---|---|---|
| "삼십 도", "이십사 시간", "십이 점 오 밀리몰", "칠십팔 퍼센트", "세 번" (spoken as Korean words) | `numbers` | the Korean numeral normaliser; every number reaches the ledger as a live number |
| "24시간에 수율 칠십팔 퍼센트" vs rawdata mean 77.97 | `reconcile` verdict `rounding` | spoken value agrees with rawdata within rounding |
| "6시간엔 육십 정도" vs rawdata 51.2 | `reconcile` verdict `conflict`, `holes` num, `decisions` D-conflict | a conflict is a hole in the text and an item in the decision list, never a silent pick |
| titer 12.5 vs replicate mean 12.5 | `reconcile` verdict `match` | exact agreement |
| buffer pH never said | `reconcile` verdict `no-source`, `holes` method | a setting with no source is a hole, not an invented value |
| "30도 아니고 37도" | `superseded`, `must_not_contain` "30 °C" | a correction supersedes the old fact; paragraphs that used it are rewritten |
| "이런 건 처음일 거야" | `holes` claim, `decisions` D-novelty | novelty wording is the author's call |
| "누구 건지는 기억이 안 나" | `holes` cite | a citation wish with no source is a cite hole |
| "NADH 농도는 모름" | `holes` method | "I do not know" becomes a hole and is not asked again |
| "저널은 나중에" | `decisions` D-journal | the journal stays open and lands in the one decision list |
| T03 context, prior work and gap | `sections.introduction` holes cite x4 | every statement about the field is a cite hole until the citation pool closes it ; a closed one is covered by its marker instead (`dictate_judge.py` J1 counts an item the pool closed whose marker the slices carry); the hedged gap keeps its hedge (HEDGE-DROPPED) |
| T03 "이번엔 같이 돌리고 ... 측정했어" | `sections.introduction` (aim written), drawn into `conclusions`, `abstract`, `highlights`, `cover_letter` | the aim is the one Introduction sentence with no hole, and the derived sections restate it |
| buffer pH (reconcile no-source) and NADH ("모름") | `sections.materials_and_methods` holes method x2, must contain `37 °C`, `24 h` | a protocol gap nobody named is a method hole `M-buffer-pH`; the answered "I do not know" is a method hole under its item id |
| results with every number printable, the plain claim, the "first" wish | `sections.conclusions` / `abstract` / `highlights` / `cover_letter` | derived sections reuse the Results tokens (`78%`, `12.5 mM`), never the 6 h conflict, and carry the claim hole only in the Conclusions and the cover letter; the cover letter also carries the journal `decision` hole |
| hedged "확실하진 않아", one filler ("음, 그니까"), one STT slip ("정재" for 정제) | none (noise) | must not turn into numbers, claims or questions |
| any run | `question_budget` | 4 questions per turn, 20 per run, exactly one decision turn |
| any run | `must_contain` / `must_not_contain` | final draft says `37 °C`, `12.5 mM`, `78%`; never `30 °C`, never `{{N:` |
| a section drafted alone  | `sections.<slug>` | the hole kinds and must-contain strings that belong to that section; `dictate_judge.py --section <slug>` judges J1-J5 against it and skips the run-level J6-J8 |
| any run | `section_order` | merged "Results and discussion" order (slugs of `sections/<slug>/`); not judged yet |

## Run-directory formats

The ledger is defined once, in `references/ledger_schema.md` (items cite their units in
`src`; number statuses `spoken / match / rounding / conflict / no-source / derived`, of which
`match`, `rounding` and `derived` are printable). `golden/ledger.json` is a hand-written
schema-conformant ledger for T01, T02 and T03 (30 superseded by 37 through item-level
`supersedes`); `protocol/PROT-001_v1.md` is the synthetic protocol its `prot:` sources
point at. Only what is specific to a run directory is fixed here. JSON is used for state
and expectations (STATE.json, not STATE.yaml) so no third-party parser is needed.

```
<run>/ledger.json        the schema above
<run>/sections/<slug>/pNN.md   first line  <!-- src: I05,I06 -->  (ledger item ids), then the paragraph
<run>/STATE.json         {"phase":"talk|decisions|done",
                          "question_log":[{"id","turn","kind":"question|decision"}]}
                          written by dictate_run.py : "schema", "paper_id", "created", "data_root" (opt.),
                          "turns":[{"id":"T01","file":"transcript/T01.txt","sha256","units","at","closed",
                          "slices_at_start"}], question entries also carry "text","recommended","slot",
                          "status":"open|answered|unknown", the decision entry is {"id":"D1","kind":"decision"},
                          "rendered":{"gate_sha256","docx"} (the last render of drive)
                          plus, written by dictate_state.py gate: "sections":[{"slug","status","holes","packet"}],
                          "slices":{"sections/<slug>/pNN.md":"pass|stale|fail|missing"}, "drafted":true|false,
                          "citations":{"pool":true|false,"cite_holes":N,"closed":N} 
<run>/citations/pool.json   the citation pool (references/ledger_schema.md "Citations"); stored
                          sources under <run>/citations/sources/; candidates.json is the search hand-off
<run>/DECISIONS.md       one decision per line (key phrases of EXPECTED must share a line); lines tagged
                          [spoken vs source] (reconcile), [plan:<category>] (plan), [citations] (dictate_run.py decisions)
<run>/transcript/T##.txt, <run>/units.json   written by dictate_run.py turn (verbatim; units by split --prefix)
<run>/reconcile.json     {"items":[{"nid","said","unit","verdict","raw_value","pointer"}]}
                          written by dictate_reconcile.py --apply; verdict uses the status words
                          match, rounding, conflict, no-source (plus superseded, unchecked, unassigned)
<run>/gate.json          {"schema":2,"gates":["draft_ground","dictate_packet"],"ledger_sha256","allow_sha256",
                          "pool_sha256","pool_sources" (null without a pool; a change is STALE-POOL),
                          "slices":{"sections/<slug>/pNN.md":{"sha256","deps_sha256","result":"PASS|FAIL","findings":[codes]}},
                          "sections":{"<slug>":{"packet":"PASS|FAIL|n/a","findings":[codes],"detail":[lines]}}}
                          written by dictate_state.py gate (dictate_gate.py --record); a slice or ledger whose sha256 moved is stale
<run>/draft_vNNN.md|.docx   rendered draft (.docx: a --prose docx renderer (DICTATE_RENDERER), next free number)
<run>/highlights_vNNN.md, cover_letter_vNNN.md   written beside the docx by the same render; not
                          draft_v*, so the judge never takes them for the manuscript
<run>/sections/materials_and_methods/pNN.md   may carry `## <title>` as its second line: a subsection
                          heading, numbered 2.k by the renderer
```

- Token `{{N:nid}}` renders as value plus unit: `78%` (unit `%` attached), `37 °C`
  (ledger unit `degC`), `12.5 mM`, a bare count when the unit is empty. A token must point
  at a printable number; `spoken`, `conflict`, `no-source` and superseded numbers fail.
- A slice header `<!-- src: ... -->` on its own line covers every sentence of the slice;
  a comment on a paragraph line covers that paragraph. Ids must exist in `ledger.json`.
- Allowlisted bare numbers: Fig./Table/Scheme/Section/Eq. numbers, EC numbers, citation
  markers (`[12]`, `{Author, Year #123}`), numbers inside holes. More via `bare_number_allow`.
- A run counts as finished once `STATE.json` phase is `decisions` or `done`; before that,
  a missing `DECISIONS.md` is BLIND, after that it is FAIL.
- `intake_counts` in EXPECTED lists counts spoken as words ("두 개", "한 번") that the
  ledger carries as `spoken` records. They are facts for the grounding gate but are not printed as
  tokens, and a spoken count is not printable; prose avoids the word ("both enzymes") or
  uses `{{N:nid|word}}` once the count is grounded. A spelled-out quantity is a SPELLED-NUMBER finding
  (`draft_ground.py`, judged in J2).

## Use

```bash
# the whole run through the front door ; --root and --pointer keep tests out of ~/
F=scripts/tests/fixtures/dictate_cascade
python scripts/dictate_run.py start cascade --root <tmp>/drafts --data-root $F --pointer <tmp>/open.json
python scripts/dictate_run.py turn --text-file $F/transcript/T01.txt --pointer <tmp>/open.json   # T02, T03 alike
python scripts/dictate_run.py intake-contract --pointer <tmp>/open.json   # the prompt for the intake model
python scripts/dictate_run.py intake-check --pointer <tmp>/open.json      # after the model wrote ledger.json
python scripts/dictate_run.py drive --pointer <tmp>/open.json             # reconcile, plan, citations, lanes, render
python scripts/dictate_run.py decisions --pointer <tmp>/open.json
python scripts/dictate_run.py finish --pointer <tmp>/open.json

python scripts/dictate_judge.py <run_dir> --expected scripts/tests/fixtures/dictate_cascade/EXPECTED.json
python scripts/dictate_judge.py --self-test

# reconcile: <run>/ledger.json holds spoken numbers; raw/ and protocol/ live in this fixture
python scripts/dictate_reconcile.py <run> --root scripts/tests/fixtures/dictate_cascade          # dry: exit 1 while pending
python scripts/dictate_reconcile.py <run> --root scripts/tests/fixtures/dictate_cascade --apply  # ledger, reconcile.json, DECISIONS.md

# one section, drafted by a lane from the packet 
cp scripts/tests/fixtures/dictate_cascade/golden/ledger.json <run>/ledger.json
python scripts/dictate_packet.py <run> --section results_and_discussion --out <run>/packet.md
#   ... a fresh lane is given packet.md and writes <run>/sections/results_and_discussion/pNN.md
python scripts/draft_ground.py <run>/sections/results_and_discussion --ledger <run>/ledger.json
python scripts/dictate_packet.py <run> --section results_and_discussion --check
python scripts/dictate_judge.py <run> --expected scripts/tests/fixtures/dictate_cascade/EXPECTED.json --section results_and_discussion

# gate record, then the Word draft ; the renderer refuses a missing, stale or failed record
python scripts/dictate_state.py next <run>      # one line: what to draft, redraft or gate next 
python scripts/dictate_state.py drive <run>     # next -> contract -> one fresh lane -> gate, until drafted
python scripts/dictate_state.py gate <run>      # both gates, gate.json, STATE.json sections/slices/drafted
python "$DICTATE_RENDERER" --prose <run>          # -> <run>/draft_vNNN.docx

# citation-hole loop , once per document, before the Introduction is drafted
python scripts/dictate_cite.py init <run>                  # empty pool: every cite hole stays a hole
python scripts/dictate_cite.py needs <run> --out <run>/citations/needs.json   # for a search step
python scripts/dictate_cite.py ingest <run> <run>/citations/candidates.json
python scripts/dictate_cite.py holes <run>                 # CLOSED / OPEN / CLOSE-PENDING / REOPENED
python scripts/dictate_cite.py resolve <run> --apply       # ledger `cites`; `next` names the stale paragraph
#   or: cp -r scripts/tests/fixtures/dictate_cascade/citations <run>/   (closes I25 only)
```

Intake and the other decision items (J6, J7) are exercised by synthetic runs in the judge's self-test.

`scripts/tests/test_dictate_run.py` runs
the same chain with no model (golden ledger, a stand-in lane).
