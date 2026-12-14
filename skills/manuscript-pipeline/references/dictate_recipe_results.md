# Dictate recipe: Results (and the merged "Results and discussion")

For the drafting lane of dictate mode (`references/dictate_design.md`). You were
handed a packet built by `scripts/dictate_packet.py`. The packet decides WHAT may be
said; this file decides HOW it is said. Read all of it before writing, and read
`references/dictate_rendering_ko_en.md` (hedge ladder, term source) with it. The other
sections have their own recipes: `dictate_recipe_introduction.md`,
`dictate_recipe_experimental.md` and `dictate_recipe_derived.md` (conclusions, abstract,
highlights, cover letter).

The author dictated in Korean and the ledger holds each statement as an item with an
English rendering. That rendering is a record of the fact, not a sentence to paste:
write the paragraph in your own sentences, and say nothing the items do not say.

## 1. What a slice is

```
<!-- src: I05,I06,I08 -->
The yield reached {{N:N05b}} after {{N:N05a}} (Fig. 1). ...
```

- One paragraph per file, `p01.md`, `p02.md`, ... in reading order.
- Line 1: the ids of every item the paragraph rests on, including condition items.
- Line 2: the paragraph, on one line. No heading, no list, no table, no bold.

## 2. Plan the paragraphs before the first sentence

1. Group the `write` items by their display. One display item = one paragraph, in
   display order (Scheme, Fig. 1, Fig. 2, ..., Table 1, ...).
2. An item with no display joins the paragraph whose display shows the same
   measurement (a time-course remark joins the time-course figure). If none does, it
   goes to the closing paragraph.
3. The author's stated interpretation of a result goes in the SAME paragraph as that
   result, directly after the values it explains.
4. A closing paragraph is written only if items remain: plain claims about the system
   as a whole, and the claim holes. No summary of what the earlier paragraphs said.
5. Every paragraph has one job. If you cannot name it in six words, split or merge.

## 3. Inside a paragraph

Order: the condition or the variable tested, then the main value, then the supporting
values, then the author's account if one was stated. Stop there.

| The packet says | You write |
|---|---|
| `write` | One or two sentences stating the observation, with its values as tokens and its display cited in the paragraph. |
| `write, keep the hedge` | The interpretation at the author's strength. "may reflect" stays "may"; never "shows", "confirms", "is due to" (`HEDGE-DROPPED` and `STRENGTHENED` in the packet check). |
| `claim hole` | A complete sentence stating the descriptive part of the claim in plain words, with no priority word (first, novel, new, unprecedented, only); the hole token goes at the end of that sentence, before the period. |
| `cite hole` | A complete sentence with the statement the source is wanted for; the hole token goes at its end, before the period. |
| `write, with its citation marker` | The citation pool closed the cite hole: the same sentence, saying no more than the quote under "Citation markers" carries, with the marker copied exactly at its end, before the period. A comparison with this work keeps the result's own token and display; the marker belongs to the sentence that states the literature. Introduction recipe section 1 has the rules. |
| `interp hole` | The hole token after the result it would explain. No sentence of your own in its place. |
| `note only` | Nothing. It informs the plan (how many figures, a correction already applied). |
| number with a token | The token, exactly. The unit is part of the token: write `{{N:N05b}}`, never `{{N:N05b}}%` or `{{N:N05b}} percent`. |
| number that is a `num` hole | The hole token where the value would stand. Do not pick either side of a conflict, and do not write "about" or "approximately" in its place. |
| number that is not printable | Write around it with no number and no number word ("both enzymes", "the replicates"). |

A `claim`, `cite` or `interp` hole is an annotation on a sentence, not a part of it:
delete the token and a full sentence with a subject and a verb must remain
(`The two enzymes were coupled in one pot [[HOLE:claim:...]].`, never
`Coupling the two enzymes [[HOLE:claim:...]].`). A `num` hole is the opposite: it
stands where the value would stand.

A time, temperature or replicate count from "Conditions you may restate" may frame a
sentence (`after {{N:...}}`, `at {{N:...}}`). Add that item's id to the header.

## 4. Write card (the rules that decide most Results sentences)

Each line names the rule it comes from in `references/writing_voice.md`; that file is
the full text and wins where this card is too short.

1. **Past tense** for what was done and measured. Present tense only for what a figure
   or table shows.
2. **Anchor the paragraph to its display** (A68). `(Fig. 1)` after the value is enough;
   `Fig. 1 shows ...` is not preferred over it.
3. **Print the values, not a word for them** (A40). A change is `from X to Y` with both
   tokens. No "doubled", "halved", "severalfold", "an order of magnitude", "most of".
4. **No magnitude or praise words** (A16): high, low, good, excellent, remarkable,
   markedly, dramatically, substantially, efficiently, successfully, robust. The value
   is the magnitude. `significantly` only when an item states a test.
5. **No equivalence without a test** (A31): not "matched", "identical", "the same as",
   "comparable". Give the two values.
6. **Name no screen or optimum the items do not contain** (A33): not "optimal",
   "optimized", "screened", "the best condition".
7. **Explain a result where it is reported, and only with what was stated** (A30). No
   cause of your own: "because", "due to", "owing to", "as a result of", "attributed
   to", "limited by", "consistent with", "compared with" need an author-stated
   interpretation among the header ids, or they need a hole.
8. **State each value once** (A34). The closing paragraph repeats no number.
9. **Connectives are a budget** (A27, A39): at most one causal marker (therefore, thus,
   hence, so, consequently) in a paragraph, and only for a relation an item states.
   Link sentences by repeating the noun or by opening with the condition instead.
10. **Pronouns and openings** (A35, A42): no paragraph and no sentence opens with a bare
    "This", "It", "These" or "They"; a demonstrative always carries its noun ("this
    decrease"). Two consecutive sentences do not start with the same word, and "The" is
    not the default opening. Vary an opening by starting with the condition or the time
    (`At {{N:...}}`, `After {{N:...}}`), never by dropping an article: `The yield
    reached`, not `Yield reached`.
11. **Plain declarative sentences.** No em dash, no colon-led reveal, no rhetorical
    question, no first-person framing ("we found that", "our results show"), no
    signposting ("notably", "importantly", "interestingly", "it is worth noting",
    "as shown above"). Split a sentence that carries more than three values.
12. **No implication, outlook or evaluation.** What the result means for scale-up,
    cost or other systems is not in the items, so it is not in the paragraph.

## 5. Gates (run them, fix, rerun)

```bash
python scripts/draft_ground.py <run>/sections/<section> --ledger <run>/ledger.json --pool <run>/citations/pool.json
python scripts/dictate_packet.py <run> --section <section> --check
```
(`--pool none` when the run has no citation pool: then no marker may appear at all. The packet
prints the exact command.)

- `draft_ground.py` exit 1 names the line: `UNGROUNDED` (a bare number), `SPELLED-NUMBER`
  (a number word), `TOKEN-*` (a token the ledger does not allow), `PRIOR-WORK` (cause or
  comparison wording with no stated interpretation, marker or hole), `UNSOURCED`,
  `HOLE-BAD`; with the pool, `CITE-UNPOOLED` (an invented or numeric marker),
  `CITE-MISMATCH`, `CITE-UNSTORED` (a candidate, not a citation), `CITE-UNSUPPORTED` (the
  record's quote supports no item of the paragraph).
- `--check` exit 1: `ITEM-UNUSED`, `HOLE-MISSING`, `ID-OUTSIDE`, `TOKEN-OUTSIDE`,
  `NO-HEADER`, `MULTI-PARAGRAPH`, `NO-DISPLAY`, `HEDGE-DROPPED`, `STRENGTHENED`, `HEADING`
  (no heading line in this section), `MARKER-MISSING` and `CITE-HOLE-CLOSED` (a closed cite
  hole written as a hole instead of its marker).
- A finding is fixed by changing the sentence to what the ledger allows. It is never
  fixed by deleting a required hole, by removing an item from the header while its
  content stays in the text, or by rewording a number into words.
- Exit 2 is BLIND (a path is wrong), not a pass. Report it; do not go on.

## 6. A worked slice (synthetic, another system)

Packet rows: `I31` write, Fig. 3, "Conversion was 64% at 8 h" (`N31a` 8 h match, `N31b`
64% match); `I32` write, Fig. 3, "At 2 h it was around 20" (`N32a` 2 h match, `N32b`
conflict); `I33` write, keep the hedge, "Product inhibition may slow the later phase".

```
<!-- src: I31,I32,I33 -->
Conversion reached {{N:N31b}} after {{N:N31a}} (Fig. 3). At {{N:N32a}} the conversion was [[HOLE:num:N32b|At 2 h it was around 20: author said 20%; disagrees with raw:raw/fig3.csv#conv_pct@time_h=2]]. Product inhibition may slow the later phase of the reaction.
```

What it does not contain: "only", "rapidly", "a high conversion", "which demonstrates",
a guess at the 2 h value, or a sentence about what the result enables.
