# Structure patterns behind the skeleton

The scaffold emits a four-section research layout and a thematic review layout. These are
conventions common in biochemistry and biotechnology journals, not measurements of one
corpus. If a target journal differs, change the skeleton and say so in the question bank.

## 1. Research skeleton

```
Abstract
1. Introduction
2. Experimental section
3. Results and discussion      (merged: no standalone Discussion)
4. Conclusions
References
```

Results and Discussion are one section. Each result is interpreted where it is shown:
finding, comparison with literature (agreements first, then discrepancies), mechanism,
limitation. A separate Discussion invites a second, vaguer pass over the same results.

Numbering is two levels deep and dot-suffixed: `2.1 Materials`, `3.4 Cost analysis`. A
supplement mirrors it with an `S` prefix: `S1.1`, `S3.2`.

### Experimental sub-headings (in order)

```
2.1 Materials
2.2 Strains, plasmids and cloning
2.3 Enzyme preparation
2.4 Reaction conditions and optimization
2.5 Sample or substrate preparation
2.6 Cost analysis                    (only if a cost claim is made)
2.7 Analytical methods               (always last; statistics follow it)
```

Delete a slot that does not apply; never leave an empty heading.

## 2. Introduction moves

1. **context**: why the field or product matters. Short.
2. **prior work**: what has been done, grouped by approach, each group set up to be cut
   by the next move.
3. **gap**: what is missing. This is the densest move and it recurs: state prior work, cut
   it with a limitation, state the next body, cut again, narrowing toward this paper.
   Beginners write a long background and one thin "however". Cue phrases that signal the
   cut: `however`, `has been well established ... however`, `bottleneck`, `constrained by`,
   `unresolved`.
4. **this work**: what this paper does and why it matters. It must agree with the
   Conclusions. The objective follows the problem; it never precedes it.

## 3. Results sub-headings assert, they do not label

A sub-heading is a claim as a verb phrase. `3.1 HPLC data` labels; `3.1 Establishment of
a two-enzyme assay for malate oxidation` asserts. Order claims along
**capability -> reality -> scale -> economics**:

| phase | question | heading pattern |
| --- | --- | --- |
| capability | does the part work at all | `Establishment of {module}` |
| capability | do the parts work together | `Establishment of the integrated {system}` |
| reality | does it work on the real substrate | `Conversion of {real_substrate}` |
| scale | does it hold when scaled | `{Scale}-scale implementation and optimization` |
| economics | is it worth doing | `Cost analysis` |

## 4. One figure = one claim

Do not ask "what does my data mean" over a whole data set. Ask once per figure; the answer
is the sub-heading. Rawdata and slides are evidence for a figure, not claims of their own,
so they attach to a unit by the number in their name and otherwise stay in an unattached
pool that becomes a question.

## 5. Review skeleton

```
Abstract
1. Introduction                 (context -> prior reviews -> gap -> scope of THIS review)
2. <strategy landscape>         (thematic, not experimental)
3. <target-by-target assessment>
4. Outlook                      (4.1 cost, 4.2 scale-up, 4.3 gaps and milestones)
5. Conclusion
References
```

## 6. Re-measuring your own corpus

Conventions drift by field. To test them on a set of your own manuscripts, measure the page
format with `scripts/measure_format.py` and read the heading sequences of your own documents.
Collapse versions of the same manuscript first: twelve drafts of one Introduction otherwise
make a single paper's phrasing look like a rule.
