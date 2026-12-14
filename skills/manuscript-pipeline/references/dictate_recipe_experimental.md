# Dictate recipe: Experimental section (materials and methods)

For the drafting lane of dictate mode (`references/dictate_design.md`). The packet
from `scripts/dictate_packet.py` decides WHAT may be said; this file decides HOW. Read it
whole, and read `references/dictate_rendering_ko_en.md` (hedge ladder, term source)
before writing. Token rules are those of `references/dictate_recipe_results.md` section 3.

## 1. What a slice is

```
<!-- src: I21,I03,I07 -->
## Reaction conditions
Reactions were run at {{N:N21a}} for {{N:N03a}}. ...
```

- One paragraph per file, `p01.md`, `p02.md`, ... in reading order.
- Line 1: the ids of every item the paragraph rests on.
- Line 2 (optional): ONE subsection heading `## <title>`. The renderer numbers it
  (`2.1`, `2.2`, ... under "2. Experimental section"), so the title carries no number.
  Use headings when the section has three or more paragraphs; then every slice opens with
  one, p01 included. With fewer paragraphs, write none.
- Last line: the paragraph, on one line.

A heading is a noun phrase of at most ten words that names what the paragraph covers
("Enzymes and materials", "Reaction conditions", "Analytical methods"): no period, no
number, no result, no priority word. It adds no fact.

## 2. Plan the paragraphs

Group the items by their slot suffix and write the groups in this order:

1. Materials and enzymes: `methods.system`, `methods.enzymes`, `methods.materials`.
2. Reaction: `methods.conditions`, `methods.buffer`, `methods.reaction`.
3. Analysis: `methods.analysis` and analytical items. Typical manuscripts put the
   analytical methods last among the procedures; replicates and statistics
   (`methods.replicates`, `methods.statistics`) close the section, after it.

An item belongs to the first group its slot fits; a setting with no group joins the
reaction paragraph. Every `write` item appears once; nothing is repeated across paragraphs
(A34).

## 3. Inside a paragraph

| The packet says | You write |
|---|---|
| `write` (method) | What was done and at which setting, in the past tense and the passive voice: `Reactions were run at {{N:N21a}} for {{N:N03a}}.` Action plus settings; no purpose clause unless the step cannot be repeated without it (A38). |
| `write` (a correction) | The corrected fact only, with its token. Never the old value, never "not X", never that it was corrected. |
| `method hole` | The sentence that would carry the setting, with the hole standing where the value stands: `The sample was diluted to [[HOLE:method:I20\|...]].` or `The buffer pH was [[HOLE:method:M-buffer-pH\|...]].` |
| number with a token | The token, exactly; a replicate count may be `{{N:nid}} times` or `in {{N:nid\|three}}` replicates only when that word equals the ledger value. |
| number that is not printable | Write around it with no number and no number word: "both enzymes", "in a single portion". |
| `note only` | Nothing. |

No result appears in this section: no yield, titer, rate or "was obtained" (A38, test 3).
The packet offers no result token, and a result token is `TOKEN-OUTSIDE`. Settings come
only from the items: a temperature, a speed, a volume or a supplier that no item states
is not written, and a setting the protocol leaves open is already a method hole.

Species names and gene names are written as the term rules spell them; italics are
applied at the docx stage, not in the slice (no markdown emphasis in a slice).

## 4. Write card

Full text in `references/writing_voice.md`; it wins where this card is too short.

1. **What was done, not what it showed** (A38): a verb of finding (showed, reached, gave,
   differed) does not belong here.
2. **Print the setting, not a word for it** (A40): no "mild conditions", "standard
   conditions", "an excess of".
3. **No optimum the items do not name** (A33): not "optimal", "optimized", "best".
4. **No magnitude or praise words** (A16): no "high purity", "efficiently", "carefully".
5. **Sentences of at most three settings** (A13); split a longer one.
6. **Openings** (A35, A42): no sentence opens with a bare pronoun ("They were purified",
   "It was"; name the noun or join the sentence to the one before: "Both enzymes were
   expressed in E. coli, purified and used ..."); no two consecutive sentences start with
   the same word; vary by opening with the material or the step, never by dropping an
   article.
7. **Plain declarative sentences**: no colon-led lists, no em dash, no first person.

## 5. Gates

The two commands of the packet. Typical findings here: `UNGROUNDED` (a setting typed as a
bare number), `TOKEN-OUTSIDE` (a result value), `HOLE-MISSING` (a method hole dropped),
`HEADING` (a numbered heading, a heading in the middle of a slice, later subsections with
no heading on p01). Fix the sentence or the heading, never the hole.

## 6. A worked slice (synthetic, another system)

Packet rows: `I51` write, `methods.conditions`, "Reactions ran at 30 degC for 6 h"
(`N51a` 30 degC match, `N51b` 6 h match); `I52` method hole, `methods.conditions`,
"Stirring speed: the author does not know"; hole `M-solvent-volume` from the protocol.

```
<!-- src: I51,I52 -->
## Reaction conditions
Reactions were run at {{N:N51a}} for {{N:N51b}} with stirring at [[HOLE:method:I52|Stirring speed: the author does not know]]. The solvent volume was [[HOLE:method:M-solvent-volume|solvent volume: not in the protocol and not stated by the author]].
```

What it does not contain: a stirring speed, "standard conditions", "to ensure complete
conversion", a yield, "2.1".
