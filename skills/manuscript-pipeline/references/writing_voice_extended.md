# Writing Voice, extended rules A15-A70 (manuscript-pipeline reference)

Continuation of `writing_voice.md` (A1-A14, B, C). Same conventions: **detection and options only,
never silent auto-correction**; the author decides. Rules are generic; where a rule quotes a number
(a rate, a threshold) it is a starting point to re-measure on the paper in hand, never a verdict.
Notation lives in the `academic-term-rules` skill, micro-punctuation in `writing_style.md`.

Evidence grades used below: **STATED** = the author gave the decision, **ADOPTED** = a diagnosis the
author accepted, **FOUND** = found by search, not yet ruled on.

## Scope: every paper, calibration from one

Thresholds in this file were calibrated on a small sample of papers. On another paper treat
them as starting points: measure the paper's own accepted text first (A41), and read audience,
banned constructions and author rulings from the paper profile (`references/papers/README.md`,
`scripts/paper_profile.py show <id>`). A paper written in Korean uses the Korean-specific rules, not
this file. A21 applies to review manuscripts.

## Precedence between the A-rules

Most defects an audit of a rule catalog finds are two rules that both fire on one sentence. When
two A-rules collide use this order; if the collision is not listed, say so in the revision ledger
instead of picking silently.

| axis | winner | loser | why |
|---|---|---|---|
| a measured value against a word that stands for it | **A40** | A1, A15 register preferences | a number is information; a register choice is not |
| a relative value written as a number (`36%`, `20-fold`) | **A28**, **A16** | A40 | A40 covers multipliers spelled as words only |
| repeating a noun as the tie between sentences | **A27**, **A26**, **A39** | A24-3 | the tie replaces a connective |
| a technical term, species, enzyme, variable or unit repeated | **A19**, C7 | A24-3 | one name for one thing outranks local variety |
| `significantly` with the test in a cited figure | **A16** | A14 | the figure carries the warrant |
| `only` before a value | neither: **check the placement** | a blanket reading of either | a struck instance is not a ban (see "scope of a ruling") |
| a frame that states the variable and range tested | **A39** | A2 | it carries content |
| a frame that only announces that work happened | **A2** | A39 | nothing survives deletion |
| how many causal markers a paragraph may carry | **A27** | A22's floor clause | measured on this paper |
| sentence-initial contrast answering the previous sentence | **A41** | any "never sentence-initial" clause | measured on published papers |
| marker count per paragraph read as a ceiling | **A41** | "roughly one per paragraph" | one per paragraph is a median, not a maximum |
| repeated first word against a repeated noun used as a tie | **A27**, **A26**, **A39**, **A19** | A42-1 | the tie is content, the opening form is not; change the other sentence |
| choice of connective against repetition of the opening form | both, **A41** first (picks the marker), then **A42** (checks the opening) | | different axes of one sentence |
| a connective that A41 rule 7 would move forward against a sentence that already has a reason clause | **A44** | A41 rule 7 | with a reason clause the connective is the redundant part |

**An author ruling covers the word the author named, and nothing else.** A ruling on `similarly`
licenses `similarly`, not adverbs in general, and not any word with a zero count. Record the word, the
date and the author's phrasing; derive nothing further without asking. **A deletion has a scope too:**
a struck example is evidence about that sentence. Before quoting it as a prohibition, count the word in
the accepted text: a word that survives in double figures was never banned, one of its uses was edited.

---

## 1. Register (A15, A22, A23, A24)

### A15 - Colloquial register in drafted prose
De-AI editing pulls prose toward plain English, and plain English overshoots into speech. A draft can
pass A1-A14 and still read as a blog post; general de-AI catalogs do not flag it because informality
is what they steer towards. Recurring shapes, by frequency:
1. **Phrasal verb where a Latinate verb is standard**: `get` -> `obtain`, `look at` -> `examine`,
   `find out` -> `determine`, `set up` -> `configure` or `establish`.
2. **Motion, money or sport verbs**: `cleared the threshold` -> `exceeded`; `the precision it buys` ->
   `the precision gain it provides`.
3. **Vague adverbials and quantifiers**: `a lot of` -> `many` / `substantial`; `on its own` -> `alone`.
4. **Modal paraphrase**: `needs to` -> `must`.
5. **Machine or kitchen metaphor**: `to spit out a number` -> `to report`; `a decent fit` -> `an adequate fit`.
6. Stacked causal connectors in one sentence (`because ... since ... so`): one causal link per
   sentence. Two consecutive sentences that open with the same pronoun: merge them or nominalize the
   second.
**How.** A read-aloud pass over the sentences written in the current session only (the defect is
introduced by drafting; do not "fix" the author's existing prose toward this table). The correction is a
register shift, never A1 inflation: `must be judged against` is right, `must be rigorously benchmarked
against` is the defect.

### A22 - Light register in a background section
A15 applied to prose the model edits rather than drafts. Reject on sight: `so far` with a present
perfect that already carries it; `also` as the only carrier of a distinct second advantage (use `In
addition,`); `kind of` and `quite`; `so the signal is noisy` (name the limit: `the detector
noise is 5% of full scale`); `requires additional work` (name what); field shorthand in a
mechanism sentence (`the bucket` for a sample fraction).
Wanting connectives is not wanting A8's banned openers. When a sentence opens a genuinely new axis,
`In addition,` (once per section), `By contrast,`, `Unlike <named comparator>,`, `Accordingly,` or a
subordinating `Although ...` are acceptable. B6's connective rate is a published range, not a floor: a
section of bare facts is a cohesion question (A25b), not a count to hit. Check the manuscript's own use
first: if it never uses `In addition`, the first one is a change in voice and needs the author's word.

### A23 - Register items rejected in an Introduction pass
A verb or noun from lab talk reads as informal even in a correct sentence. `the figures plugged into
the calculation` -> make the quantity the subject (`these inputs should be measured ...`); `whether the
kit holds up in the field or how long it takes` -> `whether the kit is robust and rapid`;
`we foresee that it will deliver` -> `we expect it to deliver`, or a modal on the main
verb (`it should deliver`). **Ban the frame `<verb of expectation> that <subject> will <verb>`** (`we
believe that the approach will allow`, `it is expected that X will improve`). Making the measured
quantity the grammatical subject removes most of these at once.

### A24 - Local texture: commas, pronouns, repeated words
1. **Comma density.** Four or more commas in one sentence is a restructure signal. `Sensitivity, selectivity and
   throughput set the detection limit, the false-positive rate and the instrument time` ->
   `Sensitivity sets the detection limit, selectivity the false-positive rate, and throughput the
   instrument time`.
2. **Pronoun crowding.** `its ... it` in one clause: replace the trailing pronoun with a noun or an
   `itself` attached to the subject.
3. **Repeated content word within two sentences**: replace one occurrence with a different word that
   carries the sense. Three exemptions, or this item contradicts A26, A27 and A39: (a) technical terms,
   species, enzymes, variables and units repeat verbatim (A19, C7); (b) a noun repeated as the deliberate
   lexical tie joining two sentences; (c) the second mention of a standard concept (A26).

## 2. Numbers, magnitude and measured quantities (A16, A17, A18, A28-A33, A40, A48, A53, A54, A55, A63)

### A16 - Unquantified magnitude words
`well above`, `far above`, `three quarters of`, `most of`, `a modest penalty` are claims about size with
the size left out. A comparison to an external value carries the value and its citation in the same
sentence (`2 to 4 times the detection limit of the reference method {source}`). A fold range is built from the extremes (lowest
value / highest reference to highest value / lowest reference), computed from values printed in the same document,
not from full-precision source data. A fraction word that summarizes printed percentages must equal their
sum (30% + 35% = 65% is not "three quarters").
- **`significantly` splits in two.** Statistical sense: the test lives in the cited figure or table and
  a citation to it satisfies the rule; demanding `p <` in the running sentence flags correct writing. Plain
  intensifier (`significantly more affordable`): no test implied, so it is an A1 inflated adjective; cut it
  or give the number.
- **Evaluative words about fit quality are magnitudes**: `an adequate description` -> give the statistic
  (`it reproduced X and Y (R^2 = 0.95 and 0.85)`); an unfavorable value is stated, not softened by an
  adverb (`reproduced the profile poorly (R^2 = 0.30)`).
- Genre floors measured on other people's papers argue that a published paper is not defective; they
  never justify writing a manuscript looser than the author's own earlier ones. Apply the rule to claims
  a reader would want to check; let a harmless intensifier stand where no checkable quantity is implied.
- Citation style (author-year or numbered) is the journal's decision; never "fix" toward the other form.

### A17 - Itemizing a table in prose
`The uncertainty falls into four sources, namely pipetting, detector drift, dilution and sample handling` restates a
table the reader already has. Describe by the axes a reader decides on and send the reader to the table
(`(Table S3)`). Itemizing is the defect; an announcement sentence (`... is shown in Fig. 2`) is only a
preference and is normal published prose. Flag one only where it carries no content, and never rewrite a
run of them into a uniform style for its own sake. Hold the paper's own announcement-versus-parenthetical
rate rather than a genre figure.

### A18 - "X is not the problem" without saying what is
A paragraph ending `the scatter sits in the detector and the sample preparation rather than in the standards` has done
half the job: name the second-largest contributor and what drives it in the same paragraph. An error discussion
reads best as structure -> cause -> comparison -> remedies, and a sentence that answers step 3 or 4 but
sits in step 1 is misplaced. This order is a recommendation, not a published norm (by-source-then-by-size
and results-first-analysis-last are equally legitimate); keep the comparison with the reference method and the explicit
second contributor, treat the ordering as "where the argument allows".

### A19 - Names and cross-references that drift across sections
1. **One name per scenario, everywhere.** List every variant of a scenario name (Abstract, Introduction,
   Methods, Results, captions, schemes, SI tables) and fix them in one pass with one grep list. Keep the
   experimental names apart from the modeling names where the bench material differs.
2. **A table citation must point at a table that contains the claim.** Open the cited table and find the
   claimed content before keeping any `(Table Sx)`.
3. **Restated derived numbers go stale.** Before rewriting a paragraph that carries a derived number,
   search the model outputs for a newer value of the same quantity.
4. **A sentence that points at wording removed elsewhere.** After a restructure, grep for the removed
   phrase.
5. **One unit form, one number agreement per paragraph, one word per object type** (`mg/L` beside `mg L-1`;
   `factor` naming both a source of error and a controlled variable: use `error source` and the variable's own name).
A term borrowed from another field is checked in its home field first (A26).

### A28 - Name the base of a relative figure, and say which way the absolute value moved
A percentage or fold attached to a cost word names what it is a percentage of and the two endpoints.
`the lag phase costs 30%` -> `the lag phase lengthens the doubling time by 30% (40 to 52 min)`.
A ratio between two gaps never reads as if the absolute gap shrank: when the gap in minutes grows while the
ratio falls, say `the relative gap narrows`, not `the difference narrows`, and name the denominator
(`40% of the baseline doubling time, against 50% when ...`).

### A29 - Test every cause, purpose and outcome clause against the numbers in the same paragraph
(a) A cause offered for a difference between two arms must itself differ between the arms. (b) A
`because` clause names the quantity that actually moved (a peak-height gain is not a purity gain when the purity
is unchanged). (c) A verb of achievement is not used for a target (`achieved` for a value only predicted).
Reproduce the arithmetic from printed operands before keeping the clause.

### A30 - Explain a result in the paragraph that reports it
When a result looks like a shortfall (more intermediate, same product, a gap that persists), the same
paragraph states the balance or decomposition that explains it and names the step now limiting: result ->
the quantity that accounts for it -> what is left limiting. A purpose clause that the result contradicts
(`to further improve conversion`, followed by more intermediate) is rewritten, not left standing. Check the
balance from printed operands (substrate + product sums to the substrate converted).

### A31 - Equivalence words need an equivalence basis
A non-significant test licenses `did not differ significantly` plus the two values. `matched`,
`equivalent`, `identical`, `indistinguishable` need an equivalence test or a stated margin; otherwise use
`comparable`. Absence of significance is not equivalence.

### A32 - A claim of absence or minimality about the paper's own process lists what was applied
`without X`, `directly`, `minimally processed`, `no purification stage` is followed by the steps that were
applied (filtered, diluted, buffer-exchanged; desalted downstream), so a Results sentence cannot
contradict Methods. Applies to Results, Conclusions and Abstract. (A21b covers the same discipline for
claims about the literature.)

### A33 - Do not name a screen, an optimization or an optimum the data do not contain
If no figure, table, raw-data sheet or record holds a screen, state the fixed value instead of saying it
was screened or optimized. A presence test (`with` against `without` glucose) is not a ratio screen.
`optimal` covers only the variables actually varied; for a fitted trade-off curve `optimal` is loose (`used to select
conditions along the activity-stability trade-off`). A reviewer's first question about `screened` is where the
data are.

### A40 - Print the number; do not replace it with a word that stands for it
When both operands are measured and belong in the sentence anyway, write them. A multiplier word
(`halved`, `fourfold`, `an order of magnitude`), a direction adjective standing in for a second
measurement (`steeper`, `sharper`) and a range word standing in for an endpoint hand the reader a
quantity the writer has read and withheld. Use the manuscript's own `from X to Y` shape: `The annealing
temperature was lowered from 800 to 600 C`; `Below that level the crystallite size fell to 20 nm at 500 C and to 15 nm at 450
C`. Once the values are printed the verb often has nothing left to do and is cut. **Count the verb
before choosing it**: the paper's own count of `halve`, `cut`, `reduce*` (and how many of those are
chemical reduction) decides which is safe.
**What a zero count means, one test.** A zero for a word with a near-synonym already in the text records
a choice the manuscript made, so introducing the word is a change of voice and needs the author. A zero
for a word with no synonym in the text (a parallel marker such as `similarly`) is only information: report
it and let the author decide.

### A48 - A decomposition must add up over the same rows
Before a sentence presents components of a difference or total, sum them from the table rows and compare
with the total. A component that is a share spread across rows is not listed as a peer of those rows
(double counting). Two different quantities with the same value are a label check: open the source. One
word per quantity inside a section (`difference` for the difference between groups, `gap` only for the distance to
the reference range).

### A53 - A verb of attainment names a measurement or a model output, never both
`reached` used for measured peak positions and for computed spectra lets a simulated number read as a
result. Name the producer, not a softer verb: `the computed spectrum spanned`, `the calculation placed the peak
at`, `predicted`. Choose the attribution word by counting the document first (its own habit is the
precedent). Fixing one occurrence creates an A19 problem: sweep every occurrence of the verb in one pass.

### A54 - A demonstrative pointing at a number is a provenance audit
When `that period`, `that value`, `this basis` stands for a quantity, replacing it with the noun forces
you to establish which number it is. Treat the edit as a check, not a wording fix: open the raw data the
figure's render script actually reads, re-derive the value over the full axis the sentence claims, and
only then write the noun; no hit in the current data is REFUTED. Why this pass is the only one that
looks: a consistency gate compares copies of a value, a registry gate compares the manuscript with a
registry; a number printed once whose only evidence is a raw-data column is read by neither, and a value
from a superseded grid can survive for weeks. A demonstrative next to a number is the usual signal,
because a single-print number is the kind prose points back at instead of repeating.

### A55 - A vague quantifier or comparator is replaced by a number, a named set or a named comparator
`various`, `several`, `a number of`, `relatively`, `fairly`, `somewhat`, `in some cases`, `effectively`,
`efficiently`, `etc.`, an unanchored `high`/`low`/`higher`/`lower`, a `significant` with no test, `it is
possible that`, a sentence with two or more of `may/might/could/possibly/likely`, and a `respectively`
chain of four or more values each hide the quantity the reader needs. Replacement table:
`cohesion_and_flow.md` section 3. A16 owns magnitude words, A40 words standing for a value, A7 hedge
stacking; this adds the rest. `scripts/cohesion_lint.py` reports candidates; read each before editing
(`relatively` in `rather than` and `significantly` citing a test-bearing figure are not findings). Do not
delete `several` when the count is unknown and unimportant.

### A63 - A range summarizing N items covers every run its own paragraph highlights, and names its basis
When one range stands in for N cited results: (1) every run the same paragraph highlights falls inside
the range, not only the runs it was built from (a `melting temperatures of 60-80 C` range excluded a highlighted run at
52 C); (2) the sentence names the quantity the range is in whenever nearby text prints a different quantity
for the same studies (mass fraction against mole fraction; define both terms somewhere); (3) the denominator behind a
derived value is printed or computable from the manuscript. Name the run behind each endpoint, list every
run the paragraph mentions and test each against the range. Ranges over species of different molar mass
need the conversion first.

## 3. Citations (A20, A20e, A21, A69, A70)

### A20 - Citations in an EndNote manuscript
`(Author et al., Year)` typed as plain text never reaches the bibliography, and an entry hand-typed into
the reference-list field is wiped by the next update. Convert to unformatted `{Author, Year #RecNum}`
markers (narrative form `{Author, Year #N@@author-year}`) after confirming the record exists
(`endnote-citation-injection`). Do not create a record for a source whose claimed number cannot be found
in it; leave the citation plain and flag it. **An access date belongs in the reference record, never in
the running text**; a vendor page is cited in the same form as a journal article.

### A20e - A citation covers only what its own text states
Before a citation is attached, open the PDF and find the sentence supporting **each separate claim** in the
sentence it will follow. Topic overlap is not support.
1. **Get the paper itself.** An abstract or title is not the check; no PDF means NO-PDF, never MATCH.
2. **Verify claim by claim.** A sentence that makes three claims needs three quotes; record the quote and
   its page, not just a verdict.
3. **Check the bibliographic record while the PDF is open.** The printed year, volume and pages beat the
   database.
4. **A source that fits only partly:** attach it after the part it supports and give the rest to another
   source or state it as the manuscript's own fact; when no source fits, find a better one rather than
   attaching the near miss. A citation that contradicts the manuscript's own method (a source that
   re-estimates parameters at each scale, cited for a transfer-without-re-estimation claim) is worse than
   none.

### A21 - Absolute wording: "cannot", "only", "no X exists" (review manuscripts)
A review states what the literature shows; it can rarely state what no one has done.
- **A21a, claims about other routes.** Do not write that an established method "cannot", "fails to" or is
  "impractical" for a target. Present the new route as complementary or underexplored (`Y has been reached
  mainly by Z; route X has received less attention for it`).
- **A21b, absence and priority claims.** "No published TEA exists", "the only derivative", "the first
  comprehensive map" are claims about the whole literature: state the search scope or name the closest
  counter-examples and say why they do not count; run one search for a counter-example before writing it.
  A priority claim written in more than one section carries ONE scope phrase in all of them (the narrowest
  the search supports); run a novelty check before submission.
- **A21c, modals.** `cannot` and `is impossible` are for what a stated constraint rules out
  (thermodynamics, a measured limit). Elsewhere use `has not been shown` or `was not observed under these
  conditions`. `can`/`could` state capability, with one hedge (A7).
- **A21d, frequency words are literature claims too.** `mainly`, `less often`, `increasingly`, `well
  established`, `only two studies` assert a distribution over the record. Count both sides first and
  record the search scope.
Limit: do not soften a supported result; if the data support the strong statement, keep it and cite the
number.

### A69 - A reported design is told as who did what, not as what a step "is"
A sentence reporting a design choice of a cited study names the study as the subject and states the choice
as an action with its effect: `Smith et al. (2022) added a blocking step before the antibody incubation, and the background signal
fell`, not `the first step is a protein blocking step, and the background signal falls`. Check per sentence: is the study named
in that sentence or the one before; is the verb what the authors did (placed, added, coupled, replaced);
is the purpose theirs or the review's inference, and worded accordingly; is the object counted from the
source. `cohesion_lint.py` flags the copula form as `step-is-label` (candidate only). A definition
(`ICP-MS is a mass-spectrometric method`) is not a design report.

### A70 - A citation is not written before its source is in the store
A sentence that cites a reference is not drafted, offered as an option or written until the reference's
full text is in the paper's refs store and has been read. When the source is missing, report the gap and
leave the sentence as an empty slot; never write from an abstract, a title, a secondary citation or
recall. Rewording an existing citation is covered by the standing re-read rule (A20e); writing a NEW
citation is otherwise ungated at both ends, because a reference-list sweep only sees references already in
the list and a new `{Author, Year #RecNum}` marker is not in it yet. `proposal_lint.py --paper <id>`
resolves every marker with `ref_pdf_locate.py`: exit 1 = a cited reference has no source; exit 2 = not
checked, never a pass. An ungated citation that happens to be correct teaches that the gate is
unnecessary.

## 4. Connectives, flow and sentence shape (A25-A27, A39, A41-A47, A51, A52, A56)

### A25 - Order sentences problem-before-solution and tie each to the one before
- **A25a.** A solution stated before its problem reads as a digression and makes the solution appear
  twice. List each sentence's role in one word (scope / problem / problem / solution / precedent) and check
  no solution precedes the problem it solves.
- **A25b.** Every sentence attaches to the previous one, by a connective or by its subject (the known-new
  contract: open with information already established, put the new information at the end). A prescription
  with no stated consequence floats: name the consequence inside the sentence. Pick the connective that
  matches the relation (`Specifically,` for a complete enumeration, not `For example,`). Do not open a
  paragraph with a statement true of the whole field; open on what is specific to the system and demote
  the general statement to a subordinate clause.
- **A25c.** The known-new contract runs across subsections: a Results subsection opens on the previous
  subsection's output, on the limit it leaves, or on a purpose clause pointing back, never on a
  restatement of the Introduction. Check each opening against the Introduction text too.

### A26 - Name the standard concept; do not paraphrase it with a pronoun
`what holds at one stage need not hold at the next` -> `the optimum may differ from one stage to the
next`; `doing that experimentally` -> `an experimental search`; `optimization of this kind` -> repeat the
term. Test: could the concept be looked up in a textbook index? If yes, write that term. Keep
demonstratives for genuine back-reference to one noun phrase in the preceding sentence. Second step: check
the candidate term's home field (a borrowed word like `crosstalk` returns signaling papers; the
biocatalysis word is `orthogonal`). A26 replaces a vague word with the right one; A24 removes a word that
merely repeats; apply both after the sentence is logically correct.

### A27 - Budget a connective against the manuscript's own rate
Before adding a causal connective, count it in the accepted text, pooling `therefore`, `thus`, `hence`,
`consequently`, `however`, `whereas`, `because`, `In addition` and `, so <clause>` tails (not `, so that`,
a purpose clause). Count per paragraph: in accepted text more than half of long paragraphs often carry no
pooled marker and a second marker is ordinary, so ask whether the inference needs a marker at all.
- **`, so <clause>` and its replacements.** `so` is a coordinating conjunction; `thus/hence/consequently`
  are adverbs, so a one-for-one swap is a comma splice. Only three forms are grammatical: split into two
  sentences and open the second with the adverb; `, and thus` / `, and therefore`; invert with `because`.
  Not every `, so` is causal: a contrast or a basis needs a non-connective fix, shown to the author.
- **Splitting to remove a marker raises other counts** (sentence-initial `Therefore`, shared first words,
  A42): re-measure A42 after the pass, not before. When two adjacent sites both invert, only one may take
  `because`.
- **Substitutes for a marker:** a lexical tie (repeat the key noun), a fronted prepositional phrase (`At
  each new stage, ...`), a sentence adverb with a precedent in the manuscript (`In practice,`). Prefer a
  fronted phrase to a participial phrase, which dangles (`Reaching that scale, the variables must be
  chosen again`).
- A parallel marker (`similarly`, `likewise`) is not a causal one: count it as information (A40).
```bash
python -c "import re,sys;t=open(sys.argv[1],encoding='utf-8').read();s=len(re.findall(r'[.!?]\s+[A-Z]',t));print({w:len(re.findall(r'\b'+w+r'\b',t,re.I)) for w in ['therefore','thus','hence','consequently','accordingly']},'sentences',s)" accepted.md
python -c "import re,sys;t=open(sys.argv[1],encoding='utf-8').read();print({'so_tail':len(re.findall(r',\s+so\s(?!that)',t)),'whereas':len(re.findall(r'\bwhereas\b',t,re.I)),'because':len(re.findall(r'\bbecause\b',t,re.I))})" accepted.md
```

### A39 - A connective budget is a ceiling on causal markers, not a license for unframed assertions
A27 caps causal markers and A2 deletes frames with no content. Neither touches the devices that actually
join sentences: a fronted prepositional phrase, a purpose clause, a lexical tie, a stated inference.
Those are unlimited. Read as a prohibition on all connective material, A2 and A27 produce a paragraph of
bare result sentences. A frame that names the axis and the range compared (`For pH and buffer, ...`), a
parallel frame for the next axis, and a hedged inference joining two adjacent facts are content, not
filler. Each option written in a section-revise pass names its opening device.

### A41 - Calibrate the connective rules on the author's published papers, not on the draft being edited
A draft used as its own yardstick underuses connectives. Measure on three or more accepted papers of the
same author (Results and Discussion only): sentences, sentence-initial contrast and consequence markers
per 100, how many answer the previous sentence. Rules that held:
1. A sentence-initial contrast marker is allowed when it answers the immediately preceding sentence:
   `However,` for a limit or exception to the claim just made; `In contrast` / `By contrast` for a pair of
   conditions or entities compared. Mid-sentence `whereas`, contrastive `while` and `, however,` stay the
   form when both halves fit one sentence.
2. A marker that reaches back more than one sentence names the referent or moves the sentence.
3. A sentence-initial consequence marker (`Therefore`, `Thus`) is rare in published text; common forms are
   `We therefore + verb` after a stated need, a decision sentence, and an interpretive tail `, indicating
   that`.
4. About one marker per paragraph is the **median**, not a ceiling; a third marker is a defect only if the
   sentence still reads without it or the marker names a relation the numbers do not show.
5. `Additionally` is the one marker to avoid padding with.
6. Every option still names its opening device (A39).
7. **A marker in the wrong place is moved, not deleted.** A lone mid-sentence `therefore`/`thus` with no
   reason clause in its sentence moves to the front (A44 governs when a reason clause exists).
When the author asks for a connective, keep a connective.

### A42 - Two consecutive sentences do not start with the same word, and `The` is not the default opening
`scripts/sentence_opening_check.py` measures it. Published single-author papers sit near 8-17% `The`
openings and about 4% adjacent shared first words; a draft at 25% / 12% reads as a list of definite noun
phrases. Rules:
1. Never two sentences in a row with the same first word; compare with the previous sentence before
   writing an option. Fixes: make the other system the grammatical subject, open with the connective A41
   licenses, or front a phrase.
2. Do not let `The` become the default (target about 8-17%; above 20% flag the paragraph).
3. Vary the FORM: sentence-initial connective, demonstrative, fronted phrase or clause closed by a comma,
   definite noun phrase, anything else. Two fronted phrases in a row read as badly as two `The`s.
4. A long run of one form is a paragraph-level defect; fix it where the form repeats.
5. Mid-sentence `therefore/thus/hence`: at most one per paragraph (published range roughly 0-2.4% of
   sentences). Move the marker to the front of the sentence rather than delete it (A41-7).

### A43 - One demonstrative per sentence; never `These ...` and `those ...` in the same sentence
A sentence carries at most one demonstrative (`this`, `that`, `these`, `those`, `such`); two means two
back-references at once. Preferred fix: change the grammatical subject so none is needed (`These areas
were comparable to those of the reference method, which differed by 2%` -> `The reference method gave 20.0
mAU, within 2% of that area`). When a back-reference remains, prefer the proper noun or strain name over a
class label whose last mention is far away. Demonstrative openings are not the problem; this is a density
rule about one sentence.

### A44 - A connective is not stitched onto a clause that already states its reason
Never combine a causal connective (`therefore`, `thus`, `hence`, `consequently`) with a reason clause in
the same sentence, nor `<clause>, therefore <clause>` / `X was therefore Y` when the cause is already
stated in that sentence or the one before and the link is obvious. Repairs, in order: (1) cause in one
sentence, consequence in the next, no connective; (2) ONE `so`/`because`/`as` clause; (3) a subordinate
opening clause (`Because X defines Y, Z was examined before calibration`). Carve-out: a sentence-initial
`Therefore,` opening a conclusion paragraph in the Discussion. Detection: grep `, therefore`, ` was
therefore `, `, thus`, `, hence`, then look for `therefore ... as|because|since` inside one sentence; a hit
is a candidate only.

### A45 - Do not introduce a factor by negating another one
`The difference does not arise from age, which contributes 0.5 mmHg of it` contradicts nothing the
reader believed and sounds combative. State what the quantity does arise from and list the minor factor
beside the major ones with its number. Keep a negation only to refute a belief the reader is likely to
hold; then say whose and give the number that refutes it (also `is not what lowers ...`, `rather than ...`).

### A46 - Do not write a sentence that only reads a figure out loud
In Results, a value the reader can read off the cited figure or table is written only when it is the
evidence for a claim in the same sentence. A ranking, share or sum the figure already shows is dropped;
the paragraph is for what the figure cannot show (the driver, the mechanism, the comparison with another
study). Test: does the sentence survive if the figure is deleted from the reader's mind?

### A47 - A section ends with a wrap-up paragraph that carries a marker
A Results section built on a model runs set-up, headline values, largest contributor, total, why
the options differ, then ONE closing paragraph that opens with exactly one wrap-up marker (`Overall,`) and
holds the comparison with the benchmark. A marker is permitted there although A39 limits connectives
elsewhere. The implication (what to optimize next) lives once in the first Discussion paragraph (A34).

### A51 - One connective, one decision
`A second column raised the resolution, but the longer run time led to the first design being used for routine screening` welds two
decisions (which design to carry forward, and why screen routinely at all) with one `led to`. Test every `led to`,
`so`, `therefore`, `which is why`, `drove` by asking what the clause on each side decides; if they are
different decisions, the connective is wrong even when both clauses are true. Give each its own sentence in
the paragraph that holds its evidence (A34). State an expectation as an expectation when a later section
revisits the choice.

### A52 - A validation sits with the data it judges
Order inside a Results section: method or setup -> the search or prediction -> the condition chosen ->
what was measured -> how well the model matched. A verdict placed ahead of its data forces the reader to
hold an unexplained number and drags unrelated material forward. Moving it usually also repairs a
later sentence that discussed the quantity without its number, and an A34 duplicate; check both.

### A56 - State the relation between two findings by subordination, not by two flat sentences
Put the relation in a subordinator inside one sentence (`because`, `although`, `whereas`, `with X fixed`,
`so that`) instead of two declaratives the reader must relate. Three consecutive sentences with no shared
content word and no connective are a plain run; fix the weakest join first. Respect A44, A51, A13 and A27.
When the author asks for a connective, keep a connective (A41-7).

## 5. Pronouns and word choice (A35, A36, A57)

### A35 - Test each pronoun by its nearest noun; no bare pronoun opens a paragraph
Read every `it`, `their`, `this`, `that` as its nearest preceding noun; if that reading is false or
ambiguous, write the noun. A pronoun never points forward (`two of them` before the objectives it counts),
and a paragraph never opens with a bare `It` or `This`. A generic noun behind `the` (`the earlier model`)
is a pronoun too when only the author knows the antecedent: name it with its citation.

### A36 - Keep model-formalism and code vocabulary out of prose
Replace formalism terms (identifiability, softmax, parameter keys) with the
plain statement they encode, and use one plain name for one quantity within a paragraph (two names
for one set, the second inherited from code keys, is an A19 defect). Which vocabulary counts as foreign
is set by the paper profile's `audience`.

### A57 - Name the noun; `they`/`them` is not a body pronoun, and never the subject of a cleft
In the body do not carry a plural noun forward as `they`/`them`: repeat the noun or a shorter name (`the
buffers` -> `the wash step`, `both columns`). Allowed: a `they` in a subordinate clause hanging off the
noun inside the same sentence. Rewrite a `they` that opens a sentence or is the subject of a cleft (`they
are what brings X`). Competing-interest boilerplate is journal text; `their` is not covered. Count before
offering a sentence (`[Tt]hey\b` over accept-mode text, boilerplate excluded); a replacement is often
shorter than the pronoun plus the clause that disambiguates it. An author instruction to keep a pronoun
wins.

## 6. Section-specific rules (A37, A38, A45-A50, A62)

### A37 - Conclusions restate only what Results established
Each contribution sentence carries the owner and basis its Results subsection gave, states a model output
as an estimate, and introduces no source and no topic that Results never reached. Remove new literature,
claims with no data in the paper (`sustainability`), `proved the method is accurate` where `tested the
accuracy` is what was shown, and `fully automated` when a person still loads the samples.

### A38 - Methods says what was done
A Methods sentence names the action and its settings (reagent, amount, time, temperature, instrument, the
measured starting value). It does not report what the experiment showed. A reason or mechanism goes in
only when the reader could not repeat the step without it, in one short clause. Measured effects, purposes
(`to reduce the salt load`) and explanations of how a model works belong in Results, a caption or the
Supplementary Methods. A pointer to where a finding is reported (`is shown in Fig. S2`) is a result
statement: replace it with the condition tested (`was tested at 0, 2, 4 and 8 g/L (Fig. S2)`). Test per
sentence: could a reader repeat the step from it; if a clause says why, would removing it make the step
unrepeatable? Detail already in the Supplementary Methods becomes a pointer (A34).

### A34 - State a claim once, where its evidence lives
A claim stated in Methods, in the cost-structure paragraph or in the Introduction is not restated in a
later section or a later paragraph of the same section; later mentions become a pointer or are cut. Also
catches a Results subsection opening that re-argues the Introduction. Different from A24-3 (a repeated
word), A25a (a solution twice in one paragraph) and A17 (itemizing a table). Section scale: A61.

### A49 - A limitations paragraph says which way each omission pushes the result
1. Each omitted item gets its direction (raises or lowers the headline number) or is not listed.
2. An item Methods already states is deleted; an assumption belonging to one analysis step moves to that
   step's paragraph; a sensitivity figure cited only in the limitations paragraph moves with its sentence.
3. Before claiming "we optimized and the result is still poor", read what the objectives were and say
   what was and was not an objective.
4. The remedy is a named method with a reference and a one-clause definition, in at most two sentences.
   "Expensive" is a general claim; the required performance is the specific one.

### A50 - An untaken improvement is offered as a possibility, not as a solution and not as an omission
Check in order: (1) do not name it as a mechanism the data do not contain (A33 at sentence level);
(2) do not frame it as an omission (`were not pursued` presupposes it was available and would have worked;
the boundary of the study is usually stated concretely elsewhere); (3) offer it as a possibility with one
hedge and the class of approach, not as something that would solve the problem.

### A62 - Count the restrictive markers; do NOT threshold their density on one manuscript
`only`/`alone`/`the only` are counted by a generated list of every occurrence with its context, each
decided on its own. Do not set a per-section density threshold against the same document's average and
trim sections that exceed it: on one manuscript the number cannot carry the decision, and the inclusion
rule (table cells in or out, references in or out, citation fields in or out) moves it as much as the
effect does. If a number is wanted use absolute counts at paragraph scale. If a ratio is reported, print
the inclusion rule and a Poisson interval beside it. Both an author's impression of which section is
heavy and a model's counter-claim can fail the same test. Narrow scope: what is forbidden is cutting on
density; per-section measurement and a comparison of one section against its siblings are allowed as
reading guidance with counts, a test and multiple-comparison correction (A67).

## 7. Paragraph, section and paper structure (A58-A61, A64-A68)

### A58 - A paragraph does the one job its place assigns, and does all of it
Before a paragraph is drafted, inserted or judged, write its plan (job, claim, members, what each sentence
adds, close, sources) and run the five tests T1-T5 of `cohesion_and_flow.md` section 7: one job; every
enumerated member treated; every sentence has a role; every sentence prints something an earlier section
did not; the last sentence gives the next paragraph its start. A slot with no verified source is shown as
a slot, never filled with an unchecked sentence. Two inserted sentences can each be correct and joined and
still restate the previous subsection, treat one of two named products, and close nothing.
`cohesion_lint.py` reports THIN (one or two sentences) and DRIFT (the first sentence names a topic the
rest does not return to) as prompts, not verdicts. Methods paragraphs are exempt from the length prompt.

### A59 - A paragraph opens on what the previous paragraph closed on, left unsolved, or announced
A25c at paragraph scale. The first sentence continues from the previous paragraph's closing result
(repeated noun), turns on what it left unsolved (`Although`, `However,` plus the noun), or shifts to a new
member of a set the section already announced, with a fronted frame naming member and set. A shift the
section never announced is repaired in the section's opening paragraph. A repeated noun is a sufficient
link; a bridge sentence in every paragraph is the opposite failure (B6). `cohesion_lint.py` BOUNDARY, read
through `--outline`, fires on about one tested boundary in five of accepted text because it cannot tell an
announced shift from a missing link.

### A60 - Read the first sentences alone before touching any sentence
A wording pass over a section starts from its reverse outline (`cohesion_lint.py --outline
--outline-last`): the first sentences, in order, state the argument; no paragraph depends on something a
later one introduces; the heading promises nothing no paragraph delivers; sibling paragraphs with parallel
jobs have comparable depth; the section closes (A47). Settle structural findings as author options before
the sentence loop, because a moved or merged paragraph gets a new first and last sentence. Order of work:
paper plan (A64), section, paragraph boundary, paragraph, sentence.

### A61 - A section rewritten to host an argument has the earlier copies removed in the same version
A34 at section scale: the duplicate is created by a later edit in a different section, so neither text is
wrong alone. After a section rewrite, grep the whole document for that section's distinctive nouns and
numbers and resolve every hit in the version that did the rewrite. A grep finds repeated wording, not an
argument restated in fresh words.

### A64 - The paper has a plan above its sections: claims, owners, importance
Before a section is drafted or revised as a unit, write the paper's claims once, taken from the Abstract
and Conclusions: each claim with the section that owns its evidence, where it may be stated in one
sentence, its importance (A, B, C), one scope phrase, and the words the Introduction promises for it; each
section has a job in one phrase. The plan is a file (`ARGUMENT_PLAN.yaml`), drafted by `argument_plan.py
init`, recommended by the model and confirmed by the author item by item (`argument_plan.md`).
`argument_plan.py brief <section>` before writing; `check` when a subsection closes. `NOT-STATED`,
`SCOPE`, `RESTATED`, `PROMISE-UNPAID` are A34, A21b, A37 and the audits read across sections; a claim
needs a `marker` (a regular expression) to be read at all, so a claim restated in fresh words is read by a
person from the claim ledger.

### A65 - Length follows importance, and it is measured against the canonical
Each planned section carries a target length the author confirmed, recommended from the importance of the
claims and display items it owns. A section is compared with its target (`BUDGET`), with its more
important siblings (`INVERSION`) and with the same section of the canonical file (`LENGTH-DRIFT`), never
only with the parent branch: branches each "same as the parent" can together grow a body well past the canonical. The
recommendation always carries its reason; a target is never applied by cutting text without the author.
Weights and tolerances are starting values; an Introduction or Conclusions is not sized by its claims; a
journal limit is recounted in Word.

### A66 - Every table, figure and scheme has a job, an owner section and a claim
A display item is planned like a section: what the reader takes from it, the section that must cite it,
the claims it carries. An A claim names its display item or says the text alone carries it. An evidence
item no claim uses is a cut-or-relabel option for the author; overview and method items are exempt.
`argument_plan.py check` reports `CLAIM-NO-DISPLAY`, `DISPLAY-NO-CLAIM`, `DISPLAY-OWNER-UNCITED`,
`DISPLAY-ELSEWHERE`, `DISPLAY-UNPLANNED`, `DISPLAY-MISSING`, `DISPLAY-COUNT`. Whether a figure really shows
what its `shows` line says is checked by hand (A19-2).

### A67 - One style sheet for the paper; a section unlike its siblings is read, not trimmed
Person, tense convention and the one name of each recurring thing are written once in the plan's `style`
block and shown before every section is written. Exceptions to a categorical convention are listed with
their context and decided one by one. For sentence form (`The` openings, connective openings, first person,
hedges) each top-level section is compared with the rest of the document by an exact test corrected for
the number of tests; a section that differs is named as a reading prompt with both counts. Methods is
excluded (genre). The prompt never justifies a cut (A62).

### A68 - A Results paragraph describes a display item, or says why it has none
The tables, figures and schemes exist before the Results are written, and each Results paragraph is planned
from the item it describes. A paragraph with no item is allowed when the plan says so (a set-up, a mass
balance carried in the text, a limit); three in a row are not. The graphical abstract carries only claims
the Abstract states. `argument_plan.py anchoring <docx>` without a plan, `check` with one:
`DISPLAY-UNANCHORED`, `GA-NO-CLAIM`, `GA-NOT-IN-ABSTRACT`. The rule does not say where the citation goes:
`Fig. X shows ...` is not preferred over `(Fig. X)`. Introduction, Methods and Conclusions are not read.

---

## Quick checklist for a freshly drafted paragraph

1. Plan first (A58): job, members, close. 2. Opening ties to the previous paragraph (A59, A25c). 3. Each
sentence ties to the one before by subject or a measured connective (A25b, A27, A39, A41). 4. No repeated
first word, one demonstrative per sentence (A42, A43). 5. Every number printed with its base and source
(A16, A28, A40, A54). 6. Every cited sentence re-read against the source (A20e, A70). 7. One name per
thing (A19). 8. Register read aloud (A15, A22, A23).
