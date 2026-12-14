# Korean-to-English rendering rules (dictate mode)

The author dictates in Korean; the paper is written in English. Two steps cross that
line, and both follow this file: intake, when an item's `en` text is written into the
ledger (`references/ledger_schema.md`), and every drafting lane, when the item becomes a
sentence (`references/dictate_recipe_*.md`). The English must say what the Korean said,
at the strength the author said it, in terms that have a source.

## 1. Hedge ladder

Read the author's own hedge and keep its rung. A rung is never raised in English, and a
plain statement is never lowered either: adding "may" to a stated measurement changes it
as much as dropping "may" from a guess.

| The author said (examples) | Rung | English that keeps the rung | Never |
|---|---|---|---|
| plain past or present: "~했어", "~나왔어", "~야", "~이다" | stated | a plain statement in the past tense (A7: add no hedge) | may, might, appears to, suggests |
| "보통 ~해", "~라고 알고 있어", "많이 써" (about the field) | reported, needs a source | a plain sentence ending in its `cite` hole; "commonly" only when the author said 보통 / 많이 | well known, well established, extensively studied, numerous studies |
| "아마 ~일 거야", "~겠지", "~인 듯" | probable | is probably, is likely, may | is, shows, confirms, clearly |
| "~인 것 같아", "~였던 것 같아", "~인 것 같은데" | uncertain | appears to, seems to, may | the plain verb; a number said this way is `approx: true` and is printed only as the sourced token |
| "~일 수도 있어", "~일지도" | possible | may, might, could | likely, probably (one rung up) |
| "확실하진 않아", "잘 모르겠는데" after a statement | uncertain, flagged | may (one hedge, A7), and the item carries `hedged: true` | any booster; a second hedge stacked on the first ("may possibly") |
| "모름", "기억 안 나", "나중에 찾아줘" | unknown | no sentence of its own: a hole (`method`, `num`, `cite`) where the fact would stand | a guessed value, "about", "approximately", "typically" |
| "약", "정도", "쯤", "가량" on a number | approximate number | `approx: true` at intake; the prose prints the reconciled token, or the `num` hole when reconcile found a conflict | "about X" written by hand; picking either side of a conflict |
| "처음일 거야", "우리가 처음", "새로운" about this work | priority wish | a `claim` hole after the descriptive sentence; the hedge "아마" does not turn it into "may be the first" | first, novel, unprecedented, for the first time in prose |
| "~ 별로 없는 것 같아" about the literature (a gap) | uncertain absence | "few studies appear to ...", ending in its `cite` hole (A21b: an absence claim needs its search scope) | no study has, has never been, for the first time |

Rules that hold on every rung:

1. One hedge per claim (A7). The hedge goes on the verb that carries the uncertainty.
2. A hedged item is never written with a verb of proof: shows, confirms, demonstrates,
   proves, establishes, clearly, undoubtedly (A14).
3. The rung belongs to the item, not to the paragraph: a hedged interpretation does not
   soften the measured value printed before it.
4. At intake, an item the author hedged gets `"hedged": true` (interpretations stated by
   the author are hedged by kind, `write, keep the hedge`).

What a gate checks (`scripts/dictate_packet.py --check`, mechanical and low-risk):
`HEDGE-DROPPED` when a slice rests on a hedged item and carries no hedge word outside its
holes; `STRENGTHENED` when a slice uses a booster (clearly, confirms, demonstrates,
proves, establishes, ...) that no item of its header states. What no gate checks: which
rung was chosen (may against probably), and whether the hedge sits on the right verb.
That part is read by the lane and by the reviewer of the draft.

## 2. Term source

An English term comes from one of these, in this order; it is never invented.

1. The item's `en` text in the ledger. Intake wrote it from the author's words; the lane
   reuses its nouns (an enzyme is called what the item calls it, in every section).
2. The `academic-term-rules` skill (its section index names the reference file): nomenclature, species italics, cofactor and unit forms,
   American spelling, kinetics symbols.
3. The paper profile (`references/papers/<id>.yaml`): domain terms, the abbreviations the
   paper defines, banned constructions.
4. The standard English term of a Korean technical word, only when there is exactly one
   (탈수소효소 = dehydrogenase, 완충액 = buffer, 교반 = mixing or shaking as the item says)
   and the same term is used every time.

Never invent a name, an abbreviation, a strain, a supplier, a catalogue number, an
instrument or a setting. A speech-to-text slip is rendered as the intended term only when
the ledger `en` already says which term was meant (a mis-heard "정재" is written
purified because the item says so); otherwise the slip is a decision for the author.
Units are never retyped: the number token prints the unit from the ledger.

No gate checks the term source mechanically (a term list per paper does not exist until
the profile carries one). It is recipe text, read by the lane.

## 3. Register

- Spoken connectives and fillers ("음", "그니까", "일단", "아 맞다") are not translated.
- "우리" becomes the passive voice in the Experimental section, "this work" in the
  Introduction's aim, and "we" only in the cover letter.
- A Korean sentence that strings several facts with "~하고 ~해서" becomes as many English
  sentences as it has facts; no English sentence carries more than three values (A13).
- Korean topic-first word order is not kept: the English sentence opens with the known
  noun and ends with the new information (A25b).
