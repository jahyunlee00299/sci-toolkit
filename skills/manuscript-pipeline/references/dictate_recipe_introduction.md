# Dictate recipe: Introduction

For the drafting lane of dictate mode (`references/dictate_design.md`). The packet
from `scripts/dictate_packet.py` decides WHAT may be said; this file decides HOW. Read it
whole, and read `references/dictate_rendering_ko_en.md` (hedge ladder, term source)
before writing. The slice format and the token rules are those of
`references/dictate_recipe_results.md` sections 1 and 3; only what differs is written here.

## 1. A statement about the field ends in its marker or in its cite hole

Every sentence that states background, prior work or a gap needs a source (design rule
2.3). The citation loop (`scripts/dictate_cite.py`) runs once per document BEFORE
this section is drafted: candidates are collected into the run's citation pool, and an
item's cite hole is closed only when a record is STORED (its full text or a stored quote
file is on disk) and carries a verbatim quote, found in that stored text, for that item.
The packet tells you which case each item is in; you never decide it.

- `cite hole`: no stored source supports it yet (no candidate, a candidate whose file is
  not stored, a paywalled paper, a quote that is not in the text). Write the sentence and
  end it with its hole, copied exactly from "Required holes". The hole is the source.
- `write, with its citation marker`: the pool closed it. Write ONE sentence for the item
  and end it with the marker copied exactly from "Citation markers", before the period:
  `... so that the cofactor is reused {Aster, 2019 #9001}.` The sentence states the item,
  but only as far as the quote shown under the marker carries it: check each element of
  the sentence (who, what, and a scope word such as "commonly", "most", "few", "all")
  against the quote, and leave out an element the quote does not carry rather than
  rewording it (A70, the second shape). Do not quote the source in the text.
- A marker goes on the sentence of its own item only: never on a neighbouring sentence,
  never added to a second sentence for weight, never combined with a hole for the same
  item, never moved into another slice.
- Write no other marker, author name, year or "et al.". Do not search for a source and
  do not name one from memory: an invented marker fails the gate (`CITE-UNPOOLED`), a
  candidate's marker fails it (`CITE-UNSTORED`), and a marker whose quote supports no item
  of the paragraph fails it (`CITE-UNSUPPORTED`).

## 2. Plan the paragraphs (the four moves)

Items carry their move in the slot: `introduction.context`, `introduction.prior_work`,
`introduction.gap`, `introduction.aim`. Another `introduction.*` slot goes with the move
its kind fits (a `cite hole` before the aim, a `write` item with the aim).

1. Context: why the topic matters, from the context items only.
2. Prior work: what has been done, from the prior-work items.
3. Gap: what is missing, from the gap items. It follows the prior work it cuts (A25a:
   problem before solution).
4. This work: the aim item, written last.

One move per paragraph; two short moves may share a paragraph (context with prior work,
gap with aim) when each has a single item. A move with no item gets no sentence and no
paragraph of your own: an Introduction of two paragraphs is correct when the author said
two things.

## 3. Inside a paragraph

| The packet says | You write |
|---|---|
| `cite hole` | One complete sentence stating what the author said, at the author's rung, with the hole at its end before the period: `A regenerating enzyme is commonly coupled so that the cofactor is reused [[HOLE:cite:...]].` Delete the hole and a full sentence must remain. |
| `cite hole (hedged)` | The same, keeping the hedge: "few studies appear to have ...", never "no study has". |
| `write, with its citation marker` | One complete sentence for the item within what the quote carries, ending in the marker before the period (section 1). The marker replaces the hole; nothing else about the sentence changes because a source was found. |
| `write` (the aim) | `In this work, ...` or `This work ...` in the past tense, from the aim item only. No result value, no claim of priority, no promise of what the results show. |
| `claim hole` | Rare here: the descriptive sentence, then the hole (as in the Results recipe). |
| `note only` | Nothing. |

The gap sentence may open with one `However,` when it turns against the prior work; that is the paragraph's one connective. No number appears in the
Introduction: the packet offers none.

## 4. Write card

Full text in `references/writing_voice.md`; it wins where this card is too short.

1. **Plain background register** (A22): no "so far", "in mind", "only" arguing a point.
2. **No meaning fillers or boosters** (A2, A8): no "It is well known that", "Notably",
   "Importantly", "Moreover"; state the fact.
3. **Absolute wording is a literature claim** (A21a, A21b): never "cannot", "no study",
   "the only"; the gap keeps the author's hedge and its cite hole.
4. **One hedge per claim** (A7), at the rung the author used (rendering rules section 1).
5. **Problem before solution, each sentence tied to the last** (A25): open with what the
   previous sentence established; a sentence that names nothing from it needs a connective.
6. **Openings and pronouns** (A35, A42): no bare "This"/"It" opening; no two consecutive
   sentences starting with the same word; never drop an article to vary an opening.
7. **No first-person interpretation** (A12): "In this work" for the aim, never "we believe",
   "we found that".
8. **No outlook or evaluation** the items do not state: no "promising", "attractive",
   "of great importance".

## 5. Gates

The two commands of the packet, `draft_ground.py --pool ...` and `dictate_packet.py
--check`. Here `PRIOR-WORK` (comparison or "previously reported" wording) is cleared only
by a cite hole or a pool marker in the same sentence; `MARKER-MISSING` fires when a closed
item's marker is in no slice that names the item, `CITE-HOLE-CLOSED` when its old cite hole
is still written; `HEDGE-DROPPED` fires when a slice resting on a hedged item states it
flat; `STRENGTHENED` when a booster appears that no item states. Fix the sentence, never
the hole. Exit 2 is BLIND: report it and stop.

## 6. A worked slice (synthetic, another system)

Packet rows: `I41` cite hole, `introduction.context`, "Solvent recovery dominates the cost
of the batch process"; `I42` cite hole (hedged), `introduction.gap`, "Few studies seem to
have recycled the solvent within the same run"; `I43` write, `introduction.aim`, "In this
work, the solvent was recycled within one run and the recovery was measured".

```
<!-- src: I41,I42 -->
Solvent recovery dominates the cost of the batch process [[HOLE:cite:I41|Solvent recovery dominates the cost of the batch process]]. However, few studies appear to have recycled the solvent within the same run [[HOLE:cite:I42|Few studies seem to have recycled the solvent within the same run]].
```
```
<!-- src: I43 -->
In this work, the solvent was recycled within one run, and its recovery was measured.
```

What it does not contain: "It is well known", "extensive research", "no study has", a
name or a year, a result value, "promising".

The same slice once the pool closes `I41` with record `{Ostra, 2017 #7003}`, whose stored
quote reads "recovering the solvent accounted for most of the operating cost of the batch
process":

```
<!-- src: I41,I42 -->
Solvent recovery dominates the cost of the batch process {Ostra, 2017 #7003}. However, few studies appear to have recycled the solvent within the same run [[HOLE:cite:I42|Few studies seem to have recycled the solvent within the same run]].
```

Only the marker replaced the hole; `I42` has no stored source and keeps its hole. Had the
quote said only "solvent recovery was costly", the sentence would drop "dominates" and say
that solvent recovery is costly.
