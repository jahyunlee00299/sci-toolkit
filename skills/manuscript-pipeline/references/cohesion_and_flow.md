# Cohesion and flow: the ordered check for prose that is linked, not merely correct

Use when the request is about sentence connection, flow, pronouns and demonstratives, or vague
wording, or when a paragraph reads as a string of plain declaratives. This file orders rules that
already exist in `writing_voice.md` / `writing_voice_extended.md` and adds only what is missing
(section 3 = A55, section 2b = A56). It does not restate them: follow the A-number. Thresholds were
calibrated on a few papers; re-measure on another paper and record the result in its profile
(`papers/README.md`).

**Three layers, checked from the largest down** (section 9 gives the reason for the order):

| layer | question | where |
|---|---|---|
| paragraph to paragraph | does the section's argument run in order, and does each paragraph start from the one before? | sections 8 and 9 (A59, A60) |
| inside the paragraph | does the paragraph do the one job its place assigns, completely? | section 7 (A58) |
| sentence to sentence | is each sentence joined to the one before, by the device that fits the relation? | sections 1 to 5 |

Sentence joins are repaired last: a paragraph that is moved, merged or given a new job gets a new
first and last sentence, and joins polished before that are polished twice.

## 0. What authors keep correcting (why this check exists)

- "There are no connectives / this does not connect to the previous sentence."
- "The connective should join it to the previous sentence": a connective is moved to the front, not
  deleted.
- Demonstratives (`these` / `those`) read as vague, and then `that` / `this` pile up in their place.
- "`that`, `those`, `they` are not used in papers": back-referencing pronouns replaced by nouns.
- A pronoun read as the wrong noun, even by the author of the paper (two similar variant names).
- A "fixed" pronoun leaves the noun echoing within 8 words.

Two opposite failures, both real: too few links and too many (A8, A27, A44). The check below fixes
the first without the second. A bridge forced into every paragraph is also wrong: in published
introductions roughly 3 paragraphs in 10 carry no relational connective at all. The lint therefore
never flags a low connective count; it flags UNLINKED runs.

## 1. The ordered flow check (run per paragraph, worst first: `scripts/cohesion_lint.py`)

1. **Claim, then chain.** Name the paragraph's claim sentence (one word: scope / problem / result /
   inference). Every later sentence is evidence for it, a limit on it, or the consequence of it.
   A solution before its problem is a digression (A25a); a claim true of the whole field does not
   open a paragraph (A25b).
2. **Join each sentence to the one before.** Pick the join by what the pair is, in this order:
   a. same subject carried forward, or old information at the start and new at the end (2a below);
   b. a repeated key noun (A26, A27, A39: unbudgeted, and the prescribed substitute for a causal marker);
   c. one subordinator inside the sentence (2b);
   d. a sentence-initial connective whose relation is real (A41, A27 budget, A44 no double statement);
   e. only last, a bare adjacency. Three such joins in a row is the UNLINKED run the lint reports.
3. **Resolve every pronoun and demonstrative** (section 2c).
4. **Delete vagueness** (section 3).
5. **Check the opening shape** of each sentence against the previous one (A42,
   `scripts/sentence_opening_check.py`); the repeated noun tie outranks the opening-form rule.
6. **Re-read the neighbours** of every sentence you changed (Step 2 of
   `section_revision_protocol.md`), including the word you deleted.

## 2. Linking techniques that beat plain sequencing

### 2a. Given-new and topic-string continuity (A25b, B5)
Start the sentence with what the previous sentence already established; put the new fact in the
stress position at the end (B5). Across a paragraph the starts form a topic string: the same few
nouns recur, and each new fact becomes a later topic. A paragraph whose sentence starts name
unrelated things is unlinked even when every sentence is true.

### 2b. Subordination to state the relation (A56)
Two findings that stand in a relation are written as one sentence in which the relation is a
subordinator, not as two flat sentences: because (cause), although (concession), whereas / while
(contrast of two entities), so that (purpose), with X fixed / given X (condition), which (comment on
the whole clause). Limits: A44 (never a connective plus a reason clause), A51 (one connective decides
one thing), A13 (keep the sentence under about 45 words; if the subordinated sentence is longer, keep
two sentences and join them by a repeated noun).

### 2c. Pronoun and demonstrative decision procedure (A35, A43, A26, A54)
For each `it / its / they / their / this / that / these / those / such`:
1. Read it as the nearest preceding noun. Wrong or ambiguous: write the noun (A35).
2. Does it stand for a clause or a named concept? Write the concept (A26). Does it stand for a number?
   Re-derive the number first (A54).
3. Is the antecedent one noun phrase in the sentence immediately before, and is it the only
   demonstrative in the sentence? Then `this / these + noun` is acceptable unless the paper profile
   bans it (`banned_constructions`). Default for new sentences: zero (A43).
4. Never open a paragraph with a bare `It / This` (A35); never split a sentence into a pronoun opener (A44).
5. After replacing a pronoun by its noun, look 8 words either side for the noun echoing (technical
   terms and deliberate ties are exempt); rewrite the second mention's clause, not the noun.
6. Prefer changing the grammatical subject over a synonym (A43).
`cohesion_lint.py` finds candidates for steps 1 to 4; steps 1 and 2 need a reader.

### 2d. Name the relation first, then pick the device
Before choosing a join, say in one word what the second sentence is to the first. The relation picks
the device; a marker is the fallback when the in-sentence device would pass about 45 words (A13).

| the second sentence is | in-sentence device (first choice) | sentence-initial marker (fallback) |
|---|---|---|
| the cause or the result of the first | `because` clause; result as the main clause | `Therefore,` (A41; never on top of a reason clause, A44) |
| the same measure on a second entity | `whereas` / `while` | `By contrast,` |
| a limit on the first | `although` clause | `However,` |
| one more fact of the same kind | shared subject and `and` | `In addition,` |
| the first made specific | repeated noun plus the specifics | `Specifically,` for the complete set, `For example,` only when members are left out (A25b) |
| the next step of a procedure | fronted time or condition phrase, `then` | `Next,` |
| the reason an action was taken | fronted purpose clause `To ...,` (A39, unbudgeted) | none |
| the close of a section | none | `Overall,` once, in the wrap-up paragraph only (A47) |

No relation to name means the sentence belongs in another paragraph or is not needed (section 7,
test T3); a connective cannot repair that, and `Therefore` on two independent facts is A51.

## 3. Vague expressions (A55)

A vague word is replaced by a number, a named set, or a named comparator; if none exists, delete the
word. A16 already covers magnitude words (`substantial`, `marked`) and A40 covers a word that stands
for a measured value; this table covers the rest.

| expression | replacement strategy |
|---|---|
| various, several, a number of, numerous, a variety of | the count, or list the members; "four strains" beats "several strains" |
| relatively, comparatively, fairly, somewhat, quite (not "rather than") | name the comparator and print both values (x vs y), or delete |
| significant(ly) with no test in the sentence | the test and p or CI in the same sentence; otherwise "larger / smaller" plus the number. A figure or table citation that carries the test counts as anchored |
| it is possible / likely / plausible that | state the mechanism as a claim with its evidence, or ONE hedge verb (A7) |
| may / might / could / possibly / likely stacked in one sentence | one hedge per claim (A7); name the competing cause so the hedge is a real reservation (A39) |
| respectively chains (4 or more values) | split into two sentences, or move to a table; at most two paired items |
| in some / certain cases, under some conditions | which cases (named set) or the fraction ("in 3 of 8 runs") |
| effectively, efficiently, effective, efficient | the measured quantity (yield, rate, conversion, % of theoretical) |
| high / low / higher / lower with no than, vs, or number in the sentence | the comparator and the value ("below 90% yield"); the lint skips compounds such as `low-margin` |
| etc., and so on, and others | finish the list or name its type |
| some of the, some studies | count them or cite them |

Do not turn these into reflexive deletions: "several" stays when the count is genuinely unknown and
unimportant, but then say so once. The lint reports candidates only.

## 4. Controlled connective budget (A27, A39, A41, A44, A51)

- Count the pool per paragraph: however, therefore, thus, hence, whereas, because, although, in
  addition, by contrast, and `, so <clause>` (not `, so that`). Default ceiling in the lint:
  `max(2, ceil(0.30 x sentences))`; override with `--connective-rate / --connective-min`. One marker
  per paragraph is a typical median, not a ceiling, so exceeding the budget is a prompt to apply the
  A27 test (does the sentence read without it, does it name a relation the numbers show), not a
  defect by count.
- A connective must name a relation the data show (A51: one connective, one decision). `Therefore`
  on two independent facts is worse than no marker.
- Unbudgeted joins (A39): fronted prepositional phrase, purpose clause, repeated noun, stated inference.
- Move, do not delete, a misplaced marker (A41). Offer marker-free linking only as the third option.
- Profile bans win: a paper profile may ban `, so` joins and back-referencing pronouns.

## 5. BEFORE / AFTER

1. Plain sequence to subordination (2b).
   Before: The enzyme was stable at pH 7. The enzyme lost activity at pH 9. The buffer was therefore set to pH 7.
   After: Because the enzyme lost activity at pH 9 but remained stable at pH 7, the buffer was set to pH 7.

2. Given-new chain with a repeated noun instead of a pronoun (2a, 2c).
   Before: The reactor reached 40 g/L biomass. It was then fed with glucose. This increased the oxygen demand.
   After: The reactor reached 40 g/L biomass and was then fed with glucose. Glucose feeding raised the oxygen demand, so agitation was increased from 300 to 500 rpm.
   (The noun `glucose feeding` ties the sentences; the one `, so` is the paragraph's only marker.)

3. Vague to anchored (section 3).
   Before: Various supports gave relatively high activity, and the difference was significant.
   After: Activity on the four supports ranged from 12 to 31 U/g; the chitosan bead gave 31 U/g, 2.6 times the 12 U/g of silica (p < 0.01, n = 3).

4. Claim sentence, then evidence chain, with a contrast subordinator (1, 2b).
   Before: Yield rose with temperature. Titer fell at 45 C. Enzyme half-life was 2 h at 45 C. Operation at 40 C was chosen.
   After: Yield rose with temperature up to 45 C, whereas titer fell at 45 C because the enzyme half-life there was only 2 h. Operation at 40 C therefore balanced the two.

## 6. Tooling and where this plugs in

- `scripts/cohesion_lint.py <docx> [--paper ID] [--json]`: per-paragraph risk ranking (bare
  demonstrative openers, more than one demonstrative, pronouns banned by the profile, vague hits,
  connective budget, unlinked runs). Exit 0 / 1 / 2 (BLIND). A candidate generator for the
  sentence-connection pass (`narrative_pass_workflow.md` tier 3); it does not edit anything.
- The same run adds the paragraph-level candidates BOUNDARY / DRIFT / THIN (sections 7 and 8) and
  lists all of them after the ranking; `--outline [--outline-last]` prints the reverse outline of
  section 9; `--no-structure` restores the sentence-only score. Calibration and limits: section 10.
- Companions: `scripts/sentence_opening_check.py` (A42/A43 rates), `scripts/body_typo_lint.py`,
  `scripts/nomenclature_lint.py` and `scripts/ai_tells_lint.py` (terms and AI-tells, no cohesion check).
- Calibration: on an already heavily edited paper (body paragraphs of 30 words or more), about 1
  paragraph in 8 was flagged at score >= 3; on a raw draft expect far more. Raise `--min-score`
  until about 10-15% of paragraphs are flagged. Heuristics: lemma overlap is a crude stemmer, "It"
  openers in Methods are flagged although often fine; every hit is read.

## 7. Inside the paragraph: one job, done completely (A58)

A paragraph can be linked sentence by sentence and still fail: it does not do what its place in the
section needs. Typical case: a paragraph that opens a subsection headed "Limitations of the
assay" is inserted as two sentences. The first restates the previous subsection; the second gives the
limit of one of the two sample types it named, in words, for values the previous subsection had already
printed as numbers. The other sample type's limit and a closing sentence leading to the next topic are
absent. Every sentence is correct and connected, and the author rejects it on sight.

**Write the paragraph plan before drafting or judging a paragraph.** It goes in the ledger; the
author sees it once per paragraph (`section_revision_protocol.md` Step 0c).

```
job      one phrase, taken from the heading or the outline (section 9)
claim    the sentence a reader keeps (scope / problem / result / inference, section 1 step 1)
members  every item the heading, the claim or an enumeration names -> the sentence that treats it
adds     per sentence: what it prints that no earlier section printed
close    what the next paragraph is allowed to start from
sources  per sentence: verified (quote, page) / needed
```

Five tests on the plan, in this order:

- **T1 job.** One job. Two jobs is a split at the topic shift (A13b); a job already done by another
  paragraph is a merge or a cut (A34).
- **T2 members.** Every member has its sentence. An opener that says `two products, X and Y` owes a
  sentence on X and one on Y; a heading that promises limits of several route classes owes each
  class. A member with no sentence is either written or removed from the enumeration, never left
  dangling.
- **T3 role.** Label every sentence claim / evidence / account / limit / consequence / set-up. A
  sentence with no label, or whose deletion changes nothing the claim rests on, goes. A solution does
  not precede its problem (A25a); a shortfall is accounted for in the same paragraph and followed by
  what is now limiting (A30).
- **T4 adds.** Every sentence prints something new. A sentence that only restates an earlier section
  is cut or becomes a subordinate clause carrying the earlier value itself (A34, A40): refer back with
  the number, never with a qualitative paraphrase of it.
- **T5 close.** The last sentence states what the paragraph established, in terms the next
  paragraph's opener can take up (section 8). A paragraph that stops on its last piece of evidence
  leaves the next one nothing to start from.

Usual order by section (existing rules, gathered; none is new):

| section | order inside one paragraph | rule |
|---|---|---|
| Introduction | what is established -> what it leaves open -> why that matters here | A25a, A25b |
| Results | set-up (variable and range) -> result -> the quantity that accounts for it -> what is now limiting or what was chosen | A30, A39, A46 |
| Discussion | finding restated without new data -> agreement or discrepancy with the literature -> mechanism -> limit and its direction | A49, A37 |
| Review body | scope claim -> each member with its evidence -> comparison across members -> the limit that leads on | A21, T2 |
| section wrap-up | `Overall,` -> the comparison with the benchmark -> nothing new | A47 |

**Completeness is never bought with an unverified sentence.** A member or a close with no checked
source is listed in the plan as `needed` and shown to the author as a slot with the claim it would
carry; the sentence is written after the source is read. And length is not the test: a two-sentence
paragraph that passes T1 to T5 stays, while a five-sentence one that restates the previous subsection
fails T4. THIN in the lint is only the prompt to run the plan.

## 8. Paragraph to paragraph: every opening takes up what came before (A59)

A Results subsection opens on the previous subsection's output or its limit (A25c). The same
contract holds at every paragraph boundary inside a section. Three boundary types are legitimate,
and the first sentence shows which one it is:

| type | the first sentence opens on | form |
|---|---|---|
| continue | the result or term the previous paragraph closed on | repeated noun as subject (A26, A27) |
| turn | what the previous paragraph left unsolved | `Although ...,` or `However,` plus the repeated noun |
| shift | a new member of the set the section announced | a fronted frame naming the member and the set (`Among the processes in Table 1, ...`) |

- A shift is legitimate only if the section's first paragraph, or its heading, announced the set. When
  it did not, the fix is in the opening paragraph (name the members and their order), not at the
  boundary.
- Not openings: a bare pronoun or demonstrative (A35), a restatement of the Introduction (A25c), a
  statement true of the whole field (A25b), an `also` whose antecedent is two paragraphs back.
- A link is not a bridge sentence. A repeated noun is enough, and a transition sentence added to
  every paragraph is the opposite failure (section 0).
- Check both ends: when an opening is changed, re-read the previous paragraph's last sentence (T5),
  and the reverse.
- Typical failure: after a paragraph on method A, the next opens `A recurring obstacle across
  the remaining methods ...` and the one after `Cost also limits adoption.` Neither
  takes up the paragraph before it, and nothing earlier announced that method A, then the
  remaining methods, then cost would be treated in turn. The lint marks both `x`.

## 9. Section order: the reverse outline (A60)

```bash
python scripts/cohesion_lint.py <docx> --outline --outline-last
```

Read only the first sentences of a section, in order (`^` opens the section, `=` takes up the
previous paragraph, `x` takes up nothing). Then answer, before any sentence is touched:

1. Do the first sentences alone state the section's argument? A first sentence that is a set-up
   detail means the claim sits lower in the paragraph (DRIFT is the lint's hint): move the claim up,
   or accept a set-up opening and say so (Results paragraphs often open on the set-up, A39).
2. Does any paragraph use a term, a result or a decision that a LATER paragraph introduces? Reorder.
3. Does the heading promise something no paragraph delivers, or do two paragraphs do one job (A34)?
4. Are sibling paragraphs comparable in depth? Parallel jobs (the limit of route class A, of class
   B) get parallel treatment; one at 36 words beside one at 120 is a defect.
5. Does the section end on a paragraph that closes it (A47), and does the first paragraph announce
   the members a later shift relies on (section 8)?

Order of work, fixed: **the paper plan first (`argument_plan.md`: which claims this section owns, its
target length, its display items; `argument_plan.py brief <section>`), then section 9, then 8, then
7, then sections 1 to 5.** Findings from 9 and 8 are structural (move, merge, split, add a
paragraph): they are options for the author, never autonomous (`narrative_pass_workflow.md` tier 3a),
and they are settled before the sentence pass starts.

## 9b. What a whole-manuscript pass must not do

Lessons for passes over a long review manuscript (some proposed edits get refuted by an
independent verifier, others withdrawn on a gate delta).

1. **A number word the editor adds is a claim, and it is counted over the whole manuscript, not the
   paragraph.** A55 says to replace `several` by the count. `Several methods` can become `Two
   methods` because the paragraph treats two, and a verifier can refute it: another section names
   further methods. A new framing sentence that announces a count is refuted the same way.
   Before writing a count, grep the set name across the manuscript; when the set is open elsewhere,
   keep the vague word or restrict the count in words (`two chromatographic methods`), and check any
   superlative in the same paragraph against the new count.
2. **Replacing pronoun openers by `The + noun` moves the opening-form rate.** A handful of such fixes can lift the
   `The` openings across the A42 threshold. Run `sentence_opening_check.py` on
   parent AND child with the other delta gates; where the antecedent is the subject of the sentence
   before, `this + noun` is the join (2c step 3), and `Their + noun` / `Its + noun` is not a bare
   pronoun (the lint does not flag it).
3. **Removing a demonstrative can duplicate a word the sentence already has.** `That earlier method
   ... was a general two-step ... method` rewritten as `The two-step method ...` printed
   `two-step` twice in one sentence. Read the whole sentence after naming the noun (2c step 5).
4. **Typical structural findings that stay author options** (section 9 questions 2 to 5): an
   enumeration whose members are not all treated (`three principal formats` followed by two
   descriptions, T2); a later study described before the earlier one it extends; two classes
   announced and the paragraphs running class A, class B, class A; a section wrap-up sitting inside
   the last subsection with no marker (A47, fixable in place with `Overall,`); a sentence in a
   two-sentence paragraph with no nameable relation to the first (2d).
5. **What an autonomous pass may write**: joins, frames built from nouns the manuscript already
   prints, antecedents made explicit, reordering inside a paragraph when no citation field moves,
   typos. Not: new sourced claims, counts, paragraph moves, deletions of an author-approved sentence.
6. **A wording pass reads every citation number as text.** A typed number (not a reference
   manager field) can cite the wrong reference and survive renumbering silently. Scan the
   superscript-dropped text for a bare number before a sentence-final period and compare each hit
   with the reference list (a real citation disappears from that view, a typed one stays).

## 10. Calibration of the paragraph-level candidates

Measured on a few English manuscripts (body paragraphs of 30 words or more, Methods
excluded from all three checks). Findings per paper: BOUNDARY on roughly a fifth to a third of tested
boundaries, DRIFT on a few paragraphs, THIN on a few to some twenty.

- BOUNDARY fires on about one tested boundary in five even in accepted text, because it cannot tell a
  legitimate shift (section 8) from a missing link: both lack a shared noun. It is a reading list for
  the outline, not a defect count. A lemma found in more than 25% of the paragraphs
  (`--common-share`) is ignored, since the paper's own subject words tie every paragraph to every
  other.
- Each paragraph-level candidate adds 1 to the score, so none reaches the default `--min-score 3`
  alone; the ranking stays driven by the sentence-level checks. All candidates are listed after the
  ranking regardless of score.
- DRIFT (at most a quarter of the later sentences share a content lemma with the first sentence,
  three or more later sentences) is rare by design. THIN counts paragraphs of one or two sentences.
- Headings are found by Word heading style, by a numbered form (`3.2 Title`) or by a known section
  name. A manuscript whose headings are plain bold text with no number is read as one section: every
  boundary is then tested and no `^` appears in the outline, which is the sign to check.
- English only: a Korean-language paper is not covered by the lexicon.
