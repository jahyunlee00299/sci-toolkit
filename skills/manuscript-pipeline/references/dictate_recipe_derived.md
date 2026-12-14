# Dictate recipe: Conclusions, Abstract, Highlights, Cover letter

For the drafting lane of dictate mode (`references/dictate_design.md`). These four
sections have no rawdata and no dictation of their own: they restate what the other
sections ground. The packet from `scripts/dictate_packet.py` has already DRAWN their items
by rule (the aim, the system, the results whose numbers are all printable, the claims, and
for the cover letter the pending journal); this file says how each is written. Read it
whole, and read `references/dictate_rendering_ko_en.md` before writing. Slice format and
token rules are those of `references/dictate_recipe_results.md` sections 1 and 3.

## 1. Rules for all four

1. **Restate, never add** (A37). Every sentence rests on a drawn item in its slice header.
   No new claim, no new number, no new topic, no source, no comparison, no outlook that
   no item states.
2. **The same tokens.** A value is the token the item carries (`{{N:N05b}}`); the packet
   offers no other. A result whose number is disputed was not drawn, so it is not
   mentioned at all, not even without its number.
3. **The same claim strength.** A claim keeps the rung it has in the Results (rendering
   rules section 1); a priority claim, where drawn, keeps its `claim` hole, copied exactly
   (the same hole id carries the same text in every section).
4. **The display may be named or not.** "(Fig. 1)" is allowed in the Conclusions and the
   cover letter, never in the Abstract or the Highlights.
5. **No hole of your own.** The holes listed are the only ones; nothing is left open by
   writing "[TO WRITE]" or a question.

## 2. Conclusions

One or two paragraphs. Order: what this work did (aim item), the results with their
tokens, then the claims (a plain claim as a plain sentence; a priority claim as its
descriptive sentence with the hole at the end). Open with `This work ...` or the system,
not with "In conclusion,". A value the Results printed may be restated once here (A37 is
the scope rule; A34 does not forbid the one restatement a Conclusions section exists for).
No limitation, future work or application unless an item states it.

## 3. Abstract

ONE slice, one paragraph, at most 250 words (`SHAPE` otherwise). The five-slot order of a
research abstract, reduced to what the items hold, in this order and no other: the aim
(what was done and why only as far as the aim item says), the approach (the system item),
the results with their tokens, and the claim LAST (a claim before the results it rests on
reads as an assertion). No background sentence, because a background sentence needs a source and the
Abstract carries no citation (`CITATION` fires on a marker or a cite hole). No abbreviation
that is not defined in the Abstract itself.

## 4. Highlights

Three to five slices, ONE sentence each, at most 85 characters once the tokens are
rendered (a token prints as value plus unit: `{{N:N05b}}` is "78%"). One item per
highlight, the most specific first. Start with the noun the item is about, WITH its
article ("The yield reached ...", never "Yield reached ...": A42 holds in a highlight
too); no "We", no "This study", no "novel". The items are a menu: use at least three. No citation, no
display, no hole.

## 5. Cover letter

Two to four body paragraphs; the salutation ("Dear Editor") and the signature are not
written, because no item holds them: the author adds them at submission, together with
the standard declarations (originality, conflicts, approval by all authors).

1. What the manuscript reports, from the aim and system items. "We" is allowed here and
   only here.
2. The main results with their tokens (at least two drawn items in all).
3. The claim: a plain claim as a sentence; a priority claim as its descriptive sentence
   with its `claim` hole.
4. The journal: one sentence carrying the `decision` hole where the journal name would
   stand: `We submit the manuscript for consideration in [[HOLE:decision:...]].`

No praise of the work or the journal ("exciting", "of broad interest", "perfect fit"),
no reviewer suggestions, no title (the title is not in the ledger).

## 6. Write card

Full text in `references/writing_voice.md`.

1. **Restate with the same owner and basis** (A37); a model output stays an estimate.
2. **Print the value, not a word for it** (A40): no "high yield", "a twofold increase".
3. **No magnitude, praise or priority words** (A14, A16): no "efficient", "successful",
   "remarkable", "first", "novel" outside a claim hole.
4. **No meaning fillers** (A2): no "This work paves the way", "sheds light on".
5. **Openings** (A35, A42): no bare "This"/"It"/"They" opening, no two sentences in a row
   with the same first word, never drop an article ("The yield was", never "Yield was").
6. **One hedge per claim** (A7) at the item's rung; never a booster (STRENGTHENED).

## 7. Gates

The two commands of the packet. Findings specific to these sections: `SHAPE` (abstract
length or slice count, highlight count, length or sentence count), `CITATION` (abstract,
highlights), `TOO-FEW-ITEMS` (a highlights or cover-letter menu used too little),
`TOKEN-OUTSIDE` (a number no drawn item carries), `ITEM-UNUSED` (conclusions and abstract
use every drawn write item). Exit 2 is BLIND: report it and stop.

## 8. Worked slices (synthetic, another system)

Drawn rows: `I61` write, aim, "In this work, the solvent was recycled within one run";
`I62` write, Fig. 2, "Recovery was 91% after 5 cycles" (`N62a` 91% match, `N62b` 5 match);
`I63` claim hole, "This is the first closed-loop batch process".

A highlight:
```
<!-- src: I62 -->
Solvent recovery reached {{N:N62a}} after {{N:N62b|five}} cycles.
```
A Conclusions paragraph:
```
<!-- src: I61,I62,I63 -->
This work recycled the solvent within a single batch run. Recovery reached {{N:N62a}} after {{N:N62b|five}} cycles (Fig. 2). The process closed the solvent loop within one run [[HOLE:claim:I63|This is the first closed-loop batch process: scope and strength are the author's decision; novelty check not run]].
```

What they do not contain: "In conclusion", "promising", "for the first time", a value not
in the drawn rows, a citation, a sentence about scale-up.
