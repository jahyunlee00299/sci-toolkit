# Intake: from the author's spoken turns to ledger items (dictate mode)

Intake is the one step of a dictate run that needs judgement: it reads what the author said
and writes it as ledger items (`references/ledger_schema.md`). Everything after it is done by
scripts and drafting lanes, and they can only write what the ledger holds. So intake
**restructures, it never creates**: no fact, number, unit, source, reference or reason the
author did not say.

Who runs it: the main session after every turn (`references/dictate_design.md` decision 3), or a
fresh model given `dictate_run.py intake-contract`. Gate: `dictate_run.py intake-check` must
print `RESULT: PASS` (exit 0) before `dictate_run.py drive`.

## 1. Inputs and output

| File | Role | You may |
|---|---|---|
| `transcript/T##.txt` | the author's turn, verbatim (written by `dictate_run.py turn`) | read only |
| `units.json` | the turn split into units `T##.S###` (one line = one unit) | read only |
| `ledger.json` | `{"items": [...], "dropped": [...]}` | write; keep existing items |
| `references/dictate_rendering_ko_en.md` | hedge ladder and term source for `en` | read |

A later turn extends the ledger: existing items stay as they are, new units get new items.
A correction is a NEW item that supersedes the old one (section 4); never edit the old item
to say something else.

## 2. Procedure

1. Read every unit of the new turn(s) before writing anything, and the items already there.
2. For each unit decide: it carries one or more facts (each becomes an item, or joins the
   item of the same fact through `src`), or it carries none (it is `dropped` with a reason).
3. Write the items (section 3 and 4), then run `intake-check` and fix the LEDGER until it
   passes. Never edit `units.json` or a transcript to make it pass.

Coverage rule: every unit is cited by at least one item's `src` or listed in `dropped`. One
item may cite several units (the same fact said twice); one unit may feed several items (a
sentence that says two things).

## 3. Kinds and slots

The slot prefix decides which section drafts the item (`dictate_packet.SECTION_SLOTS`):
`methods.` Experimental, `results.` / `discussion.` Results and discussion, `introduction.`
Introduction, `front.` title and journal. A slot outside these prefixes is never drafted
(`intake-check` reports SLOT).

| The author says (cues) | kind | slot |
|---|---|---|
| what was used or done, a setting, a material, an organism, how often it was repeated | `method` | `methods.system` (the system as a whole: which enzymes or cells form it), `methods.enzymes`, `methods.conditions` (temperature, time, pH, mixing, feeding), `methods.buffer`, `methods.replicates`, `methods.analysis` |
| a measured outcome ("나왔어", "됐어", "였어" with a value or a trend) | `observation` | `results.<measure>` (`results.yield`, `results.titer`, `results.time_course`, ...) |
| what a figure or table shows ("그림 하나는 ...") | `observation` | `results.display` (a note, never a sentence of its own) |
| why a result looks as it does, said by the author ("~때문인 것 같아") | `interpretation` | `discussion.<topic>` |
| the author's conclusion about this work, often opened by "정리하면", "결국", "요약하면", "그니까 ~인 거지" (even when it restates how the system runs) | `claim` | `discussion.summary` |
| "처음", "최초", "우리가 처음", "새로운" about this work | `claim` | `discussion.novelty` |
| a statement about the field or other people's work ("보통 ~를 많이 써", "~는 비싸서", "예전에 비슷한 연구가 있었는데", "~한 연구는 별로 없는 것 같아") | `cite_wish` | `introduction.context` (why the topic matters), `introduction.prior_work` (what others did, including a study the author cannot name), `introduction.gap` (what is missing) |
| what this work set out to do ("그래서 이번엔 ~했어") | `method` | `introduction.aim` |
| an answer to a question, including "모름", "기억 안 나" | `answer` | the slot of the fact it answers (`methods.conditions`, `results.display`, ...) |
| "X 아니고 Y", "아 맞다, ~" changing an earlier fact | `correction` | the slot of the item it corrects |
| a choice the author makes or leaves open ("저널은 나중에", "그림 두 개면 충분") | `decision` (journal, title) or `answer` (display count) | `front.journal`, `front.title`, `results.display` |

Rules that decide the hard cases:

- **An interpretation the author did not say is not written.** If one seems needed, leave it
  out; the drafting lanes do not need it and the decision list is not a place for your ideas.
  (`author_stated: false` exists for a proposal routed to the author; do not use it at intake.)
- **Display.** When the author says which figure or table shows a measure (in any turn),
  every observation of that measure carries `"display": "Fig. N"` (or `Table N`). The
  reconcile step finds the rawdata table through it.
- **"I do not know".** "완충액 농도는 모름" is an `answer` item: `en` = "<the fact>: the author
  does not know." It becomes a hole in the text and is never asked again. If the question
  was logged, also run `dictate_run.py answer <QID> --unknown`.
- **Citation wishes.** Every statement about the field is a `cite_wish`, even when the author
  sounds sure ("보통 많이 써"); the citation loop decides later whether a stored source closes
  it. Never name an author, year, journal or DOI.
- **Hedges** (`references/dictate_rendering_ko_en.md` section 1): an item the author hedged
  ("~인 것 같아", "아마", "확실하진 않아", "별로 없는 것 같아") gets `"hedged": true` and its
  `en` keeps the rung ("may", "appears to", "few studies seem to"). A hedge on a number
  ("정도", "쯤", "약", "가량") is `"approx": true` on that number, not `hedged` on the item.

## 4. Fields of an item

```json
{"id": "I07", "kind": "observation", "src": ["T02.S003"], "slot": "results.conversion",
 "display": "Fig. 3", "en": "The conversion was about 45% at 12 h.", "author_stated": true,
 "numbers": [{"nid": "N07a", "said": "12시간", "value": 12, "unit": "h", "source": null, "status": "spoken"},
             {"nid": "N07b", "said": "사십오", "value": 45, "unit": "%", "approx": true, "source": null, "status": "spoken"}]}
```

- `id`: `I` + two digits, continuing after the last id in the ledger. Never reuse one.
- `en`: one English sentence that says exactly what the unit said, in the past tense for
  what was done or measured, with the author's hedge rung. No added fact, no evaluation, no
  number the unit did not contain. A count may be written as a word in `en` ("three
  times"); the drafting lanes never copy `en` verbatim.
- `author_stated`: `true` for everything taken from the transcript.
- **Numbers: every number in the unit, in a record of an item that cites that unit**, ASCII
  digits and Korean numerals alike ("삼십 도" = 30, "십이 점 오" = 12.5, "칠십팔 퍼센트" =
  78, "두 개" = 2, "세 번" = 3, "한 번" = 1). `nid` = `N` + the item number + a letter
  (`N07a`, `N07b`), unique in the ledger. `said` = the exact surface form from the unit.
  `value` = the plain number. `unit` = the canonical unit: `%`, `mM`, `uM`, `M`, `h`, `min`,
  `s`, `degC`, `pH`, `g/L`, `mg/mL`, `uL`, `mL`, `rpm`, `fold`, `U/mL`; a counter word for a
  count of things (`enzyme`, `figure`, `addition`); `""` for a bare count (replicates).
  `status` = `spoken`, `source` = `null`. Only the reconcile step sets a source or another
  status.
- A unit that holds a measured value and the time it was read at ("6시간엔 육십 정도") gives
  ONE observation with both numbers (the time is the key of the value). A unit that names
  several independent settings ("사십오 도에서 여섯 시간") gives one item PER setting, each
  citing the unit, so that a later correction replaces only the setting it corrects.
- **Corrections**: the new item carries `"supersedes": "<old item id>"` and BOTH numbers of
  the correcting unit (the new value and the old value repeated, each `spoken`), because
  every number of a unit must sit in an item citing it. The old item stays in the ledger
  unchanged; everything that rested on it is redrafted.
- `importance`, `n`, `sd`: only when the author said them.
- Never write `cites` (the citation loop owns it), `source`, or a status other than `spoken`.

## 5. Dropped units

`{"src": "T01.S020", "why": "filler: closing the turn"}`. Reasons: `filler` (hesitation,
"일단 여기까지"), `meta` (a request to the assistant: "상태 보여줘", "계속해"), `duplicate of
<unit>` (said again with nothing new; better: add the unit to the first item's `src`),
`noise` (a speech-to-text fragment with no recoverable meaning). A dropped unit that carries
a number is a finding (DROPPED-NUMBER) unless it is a duplicate.

Speech-to-text slips: when one reading is obvious from the context (a common word mis-heard
as a near-homophone), write the intended meaning in `en` and add "(speech-to-text slip:
heard as a different word)". A name, a unit or a number is never corrected by you: write it
as heard, and log a question if the paper needs it.

## 6. Questions

A fact a section needs and the author never said (a buffer pH, a concentration) is a hole in
the text whether or not you ask. You may log a question for the reply, at most 4 per turn and
20 per run, each with a recommended answer:

```bash
python scripts/dictate_run.py ask --text "What was the buffer pH?" --recommend "pH 7.0 as in PROT-001" --slot methods.buffer
```

Over budget the command exits 1 and records nothing: leave the hole. Never ask about
vocabulary, connectives, sentence order or tone; never ask again what the author answered
with "I do not know".

## 7. The check (`dictate_run.py intake-check`)

| Code | Means | Fix |
|---|---|---|
| `COVERAGE uncovered T##.S###` | a unit no item cites and nobody dropped | add it to an item's `src` or drop it with a reason |
| `COVERAGE unknown source id` | an item cites a unit that does not exist | use the ids of `units.json` |
| `FACTS number N (said "...") of unit ...` | a number of the unit is in no `numbers[]` of an item citing that unit | add the number record (a spoken Korean numeral counts) |
| `KIND`, `SLOT`, `EN`, `SCHEMA` | the item is outside the schema | sections 3 and 4 |
| `NUMBER` | nid repeated or missing, `said` empty, value not a number, unit not a string, unknown status | section 4 |
| `SUPERSEDES` | a correction without the item it replaces, or a dangling id | section 4 |
| `DISPLAY` | `display` is not `Fig. N` / `Table N` / `Scheme N` | write the label |
| `DROPPED-NUMBER` | a dropped unit carries a number | it is a fact: make it an item |
| `TRANSCRIPT-ALTERED` | a transcript file changed after it was recorded | nobody edits transcripts; restore it from git (`<run>` is a git repo) |
| `INTAKE-PENDING` | no `ledger.json` yet | write it |

## 8. Worked example (a different synthetic study)

Units:

```
T01.S001  리파아제 하나로 에스터 합성했어.
T01.S002  사십오 도에서 여섯 시간 돌렸고.
T01.S003  전환율은 십이 시간에 사십오 퍼센트 정도였어.
T01.S004  음 그니까.
T01.S005  그림 셋이 전환율이야.
T02.S001  아 온도 사십오 아니고 오십 도야.
```

Ledger:

```json
{"items": [
 {"id": "I01", "kind": "method", "src": ["T01.S001"], "slot": "methods.system",
  "en": "An ester was synthesized with a single lipase.", "author_stated": true,
  "numbers": [{"nid": "N01a", "said": "하나", "value": 1, "unit": "enzyme", "source": null, "status": "spoken"}]},
 {"id": "I02", "kind": "method", "src": ["T01.S002"], "slot": "methods.conditions",
  "en": "Reactions ran at 45 degC.", "author_stated": true,
  "numbers": [{"nid": "N02a", "said": "사십오 도", "value": 45, "unit": "degC", "source": null, "status": "spoken"}]},
 {"id": "I06", "kind": "method", "src": ["T01.S002"], "slot": "methods.conditions",
  "en": "Reactions ran for 6 h.", "author_stated": true,
  "numbers": [{"nid": "N06a", "said": "여섯 시간", "value": 6, "unit": "h", "source": null, "status": "spoken"}]},
 {"id": "I03", "kind": "observation", "src": ["T01.S003"], "slot": "results.conversion", "display": "Fig. 3",
  "en": "The conversion was about 45% at 12 h.", "author_stated": true,
  "numbers": [{"nid": "N03a", "said": "십이 시간", "value": 12, "unit": "h", "source": null, "status": "spoken"},
              {"nid": "N03b", "said": "사십오 퍼센트", "value": 45, "unit": "%", "approx": true, "source": null, "status": "spoken"}]},
 {"id": "I04", "kind": "observation", "src": ["T01.S005"], "slot": "results.display",
  "en": "Figure 3 shows the conversion.", "author_stated": true, "numbers": []},
 {"id": "I05", "kind": "correction", "src": ["T02.S001"], "slot": "methods.conditions", "supersedes": "I02",
  "en": "Reactions ran at 50 degC, not 45 degC.", "author_stated": true,
  "numbers": [{"nid": "N05a", "said": "오십 도", "value": 50, "unit": "degC", "source": null, "status": "spoken"},
              {"nid": "N05b", "said": "사십오", "value": 45, "unit": "degC", "source": null, "status": "spoken"}]}],
 "dropped": [{"src": "T01.S004", "why": "filler"}]}
```

Notes: S002 names two settings, so it feeds two items (I02 and I06, both citing it): a
correction then replaces exactly one setting. Had both numbers sat in one item, superseding
it for the temperature would have dropped the 6 h from the live ledger as well. "그림 셋"
names the figure, so I03 carries `Fig. 3`. The correction repeats the old value 45 as a
spoken number because S001 of T02 says it.
