# Section Revision Protocol (`section-revise` mode)

Rewrite one section (most often the Abstract) **sentence by sentence, deciding before writing**.
Nothing reaches the docx until the whole section is agreed. This is the mode that stops the model
from "fixing" sentences the author did not want touched.

Triggers: "let's go through it sentence by sentence", "consider the sentences around it", "just talk
it through and fix it later", "recommend a wording for this sentence".

## Why this is a separate mode

| mode | who holds the pen | when a write happens |
|---|---|---|
| live-edit | author watches Word, approves each keystroke-level edit | immediately, one edit at a time |
| queue | author streams fixes, model normalizes them | once, when the queue is applied |
| **section-revise** | **author decides each sentence from options; model never guesses** | **once, after the whole section is settled** |
| docx-edit | model applies a specified change | immediately |

The difference from queue mode is the direction: in queue mode the author already knows what to
change. Here the author does not yet, and the model's job each turn is a **diagnosis plus options**,
not an edit.

## Step 0: Budget before wording (do this FIRST)

Find the target journal's limit for this section before rewriting a single sentence, and record it.
Six sentences rewritten and lengthened before anyone checks is how an Abstract ends up over its
word limit. The paper folder's own change log or manifest often records the limit and earlier
overages: look there before searching the web.

**Count in Word, never in extracted text.** Text extracted as markdown turns an en dash into `--`,
`$` into `\$` and adds `*` for italics, so the count is wrong.

```python
n = paragraph.Range.ComputeStatistics(0)   # 0 = wdStatisticWords; Word is the SSOT for a count
```

**A section count taken from heading to heading is not the section's prose, because a caption is
not one paragraph.** A figure caption is often a title paragraph followed by panel paragraphs
opening `(a)`, `(b)`, `(c)`. A `^(Fig\.|Table|Scheme)\s*\d` test classifies the title and lets the
panels through as body text, so the section reads far larger than it is and a split candidate is
manufactured out of a caption.

- Treat the paragraphs after a caption title as part of that caption until the next paragraph that
  starts a sentence (a panel marker, a continuation, a `Values are means` tail). Count prose and
  captions separately and report both numbers.
- Cross-check against the folder's manifest: a section shortened in an earlier pass has its
  before/after words recorded there, and agreement within a few words tells you the two
  measurements share an axis.
- `Range.Paragraphs.Count` is useless as a proxy for "how many paragraphs of prose" for the same
  reason.

**The journal limit is the ceiling; the section's own target comes from the paper's argument
plan** (`argument_plan.md`, A65). Before rewording, read `argument_plan.py brief <section>`: it
gives the confirmed target, the words left and the same section's length in the canonical version.
A section can sit far under the journal cap and still have taken a third more of the paper than its
importance warrants. No plan yet: draft one (`argument_plan.py init`) before a whole-section
rewrite; a single-sentence fix does not need it.

Carry a running ledger of per-sentence word deltas and re-measure in Word at the end. A running
total is an estimate until Word confirms it; hand-kept tallies drift.

## Step 0c: Section outline and paragraph plan, before the first sentence

The per-sentence loop cannot see a paragraph that is in the wrong place, does half its job or
starts from nothing. A two-sentence paragraph inserted at the head of a subsection can pass every
sentence check and still be rejected on sight (A58). So, once per section and before Step 1:

```bash
python scripts/argument_plan.py brief <docx> --paper <id> "<section>"
python scripts/cohesion_lint.py <docx> --paper <id> --outline --outline-last
```

0. **Paper plan** (`argument_plan.md`, A64 to A67): the brief states the section's job, the claims
   argued here with their scope phrase and promised terms, the claims only stated here, the tables,
   figures and schemes this section must cite, the words left and the style sheet. A structural
   proposal below is judged against it: a paragraph that argues a claim another section owns is a
   move-or-demote option, not a wording problem.
1. **Section outline** (`cohesion_and_flow.md` section 9, A60): read the first sentences alone and
   answer its five questions. Show the author the outline with each paragraph's job in one phrase
   and every structural proposal (move, merge, split, add a paragraph) as an option. Wait for the
   answer; structure is never changed autonomously.
2. **Paragraph plan** (`cohesion_and_flow.md` section 7, A58) for each paragraph that will be
   drafted, inserted or rewritten as a unit: job, claim, members, what each sentence adds, close,
   sources. Show it in this form, once per paragraph, then go to Step 1 for its sentences:

````markdown
## <section> paragraph <k> plan

**Job**: <one phrase>
**Place in the plan**: <section job> | claim <id [A/B/C] | none (frame or link)> | evidence <Table/Fig./Scheme | none> | words left <n>
**Claim sentence**: <the sentence a reader keeps>
**Members to cover**: <member> -> S<n> | <member> -> none (to be written)
**Sentence roles**: S1 <claim/evidence/account/limit/consequence/set-up> | S2 ... (sentences with no role: <none | S<n>>)
**Overlap with an earlier section**: <none | S<n> restates section x: "<quoted earlier text with its values>">
**Close -> next paragraph's first sentence**: <what the close hands over> -> <how the next paragraph takes it up, boundary type>
**Source check**: S<n> verified (<source, page>) | S<m> needed
````

3. A sentence whose source is `needed` stays a slot in the plan. It is not drafted until the source
   has been read (Step 1b), and the plan says what claim the slot would carry so the author can
   decide whether to look for the source or drop the member.
4. When the subsection is settled, `argument_plan.py check <docx> --paper <id> --section "<section>"`
   reads it against the plan (length, scope phrase, promised terms, display items cited, and in a
   Results section `DISPLAY-UNANCHORED`: three paragraphs in a row with no display item need the
   reason written in the plan, or an item; A68).
5. A newly inserted paragraph also gets the boundary check on BOTH sides (A59): its first sentence
   against the previous paragraph's close, and the next paragraph's first sentence against its own
   close.

This template is separate from the fixed per-sentence template of Step 1 and does not change it.

## Step 1: The per-sentence loop

**The layout is FIXED. Emit the template below verbatim, in this order, every turn, and then
stop.** A turn that re-sorts these blocks, merges them into prose, or leads with measurements
instead of the sentence is a protocol violation even when every fact in it is right: the author is
reading for the sentence, and a moved block costs a re-read. Keep the headings and their order;
vary only what goes inside them.

````markdown
## <idx N> S<k> (<current word count> words)

**Previous sentence (agreed form)**
> <the previous sentence in its already-agreed form>

**Target sentence**
> <the sentence under discussion, verbatim>

**Next sentence** (interacts: <repeated claim | term | number | connective>)
> <the following sentence, verbatim>

**Defects**
1. **<rule id>**: <what is wrong, in one or two lines>
2. ...

**Options**

**Option A (<n> words, <+/- delta>), recommended**
> <candidate>

<one line: what it fixes, and the opening device it uses>

**Option B (<n> words, <+/- delta>)**
> <candidate>

<one line>

**Why <recommended> is recommended**: <one sentence>

**Decisions only the author can make**
- <the choices the model cannot make>

Running ledger: <running per-sentence deltas, labelled an estimate until Word confirms>
````

Block rules:
- **Previous sentence (agreed form)** is mandatory and is the sentence in its *agreed* form, not the
  form still in the docx; connectivity can only be checked against it. Its word count stays out of
  the running tally. At a section boundary it is the last sentence of the previous section; at the
  very first sentence of the manuscript, write `(none: first sentence of the section)`.
- **Next sentence** is included only when it interacts with the target (a repeated claim, a term, a
  number, a connective), and the parenthesis names which. Omit the block entirely when it does not;
  do not print an empty heading.
- **Defects** each carry a rule id (an `academic-term-rules` section, a `writing_voice` A-id) or a
  quoted contradiction from the body/SI. No unattributed style opinions.
- **Options** are two or three candidates, never one and never four, each with its word count and
  delta. Mark the recommendation in the heading, not only in the reasoning line.
- **Decisions only the author can make** is omitted when there is nothing to decide. Do not pad it.

Measurements, censuses, gate output and tool runs do **not** go in this template. Put them in the
ledger (Step 5b) and quote only the one number a defect rests on. A turn that opens with a table of
counts has buried the sentence.

Then wait. Do not write to the docx, and do not carry an unanswered question forward silently: if
the author skips one, say which default you took.

**Compare the first word and the opening form against the previous sentence before offering an
option** (A42). Two sentences in a row starting with the same word, or two fronted phrases in a row,
read as a stall; the fix is to change the other sentence, or to use a different opening device
(`Next,` after a fronted `Given ...,` phrase). Also check the paragraph's connective density before
saying a paragraph is fine: a six-sentence paragraph with no sentence-initial connective reads as a
list. Measure, do not estimate:

```bash
python scripts/sentence_opening_check.py <docx> --paragraphs
```

**Too many connectives of one kind is a placement problem, not a deletion problem.** When a
mid-sentence `therefore`/`thus` is the second in a paragraph, the option to offer is the same marker
at the FRONT of the sentence. Options that remove the marker and link by a participial phrase or a
noun phrase get rejected ("it has to connect to the previous sentence with a connective"). Keep the
connective when the request is ambiguous; offer marker-free linking third, never as the
recommendation (A41).

Thresholds and corpus: A42/A43 in `writing_voice_extended.md`. A43 is the one-sentence rule: at most
one demonstrative per sentence, and never `These ... those ...`. A repeated first word never
outranks A19's single name for a term or A27/A26/A39's deliberate noun tie: change the other
sentence instead.

**Each option names its opening device** (A39): a fronted prepositional frame, a purpose clause, a
lexical tie to the previous sentence, or a pooled causal marker; or, if it opens on none of these,
that the previous sentence's subject already carries the known information forward. The causal
marker budget (A27) and frame deletion (A2) are ceilings on causal markers and contentless
announcements; they are not a reason to offer a bare assertion.

## Step 1b: Verify the citation before rewording the claim

**In a background section, most sentence defects are citation defects, not style defects.** Reword a
cited sentence only after checking that the cited source carries every element the sentence
asserts. In a background section audited this way, most cited sentences were wrong at the source. The patterns:

| sentence | what the citation actually said |
|---|---|
| "products include A, B and C (Smith 2021)" | the source never mentions B or C; both were deleted |
| "the culture doubles every 40 min (Smith 2012; Jones 2020)" | one source has no growth rate anywhere; the figure is the other's, itself a secondary citation |
| "heat treatment alone inactivates part of the enzyme" | supported, but the drafted replacement ("little enzyme") was not: the source reports a split between heat and protease |
| "X is done less often" | a counted search found six studies; "less often" had to be inverted |
| "kinases acting on substrate X and on substrate Y (A; B)" | one cited paper is about Y only and cannot support the claim for X |
| "the buffer pKa is 7.8 (Doe 2018)" | the source reports 7.8 at a different temperature than the one the sentence assumes |
| "the equilibrium favors the substrate" (no citation) | a source in the library gives the equilibrium conversion; it was simply not attached |

Practical loop: batch one verification agent per citation cluster (not per reference) while the
per-sentence discussion continues; hand it the exact sentence, the candidate references with their
reference-manager record numbers and the PDF directory; require a quote with a page and a verdict
per element. Give it the lookup order of "Where the reference PDFs live" below and forbid judging
from a title.

**Ask three more questions of a source before keeping the sentence:** (1) what does the source CALL
the number (measured, reported, assumed, an example)? "Reported coefficients range from 10 to 100"
cited a paper whose only numbers are "one can assume" and "assumed 100". (2) What is the NEXT
sentence in the source? "Independent of the stirring rate" dropped the sentence saying
it still enters through a second route. (3) What TYPE and SCOPE is the record? A conference abstract
cited for a quantitative claim; a one-genus study cited for "all lactic acid bacteria". Count the
paper's hits for each word the sentence relies on before widening the scope.

**Whole-manuscript pass.** Run `python scripts/citation_source_check.py <docx> --paper <id> --json <out>`
first, when the script is available (read-only; it copies the docx and caches PDF text). It pairs
every cited sentence with every cited reference PDF and ranks flags: `NUMBER_NOT_IN_SOURCE`,
`KEYWORD_ZERO_HITS`, `SCOPE`, `SECONDARY_HINT`, `HEDGE_IN_SOURCE`, `PDF_MISSING`. Hand its top flags
(sentence, reference, quoted best passage with page) to the verifier. It does not decide truth: no
flag is not support, and a flag can be a sibling reference carrying the element. Exit 2 = BLIND,
never a pass.

### Where the reference PDFs live

**Checking a cited reference starts from the collected PDF store, never from a web search.** This
applies equally to a reference already cited in the manuscript or SI: it is checked by the same
procedure when the sentence it supports is touched, not assumed correct.

Store: the paper profile's `refs_dirs` (`python scripts/paper_profile.py field <id> refs_dirs`;
first entry = canonical store, the rest secondary). Naming convention:
`Author_Year_<DOI with each / replaced by _>.pdf`. The reference manager's own attachment table is
usually nearly empty, so "no attachment in the library" never means "no PDF".

One-shot locator (read-only): `python scripts/ref_pdf_locate.py --paper <id> <DOI | "Author Year"> ... [--downloads]`
prints STORE | secondary store | DOWNLOADS | MISSING plus the reference-manager id (exit 1 =
something missing, 2 = store unresolvable).

**Whole-list sweep, before auditing references at all**:
`python scripts/ref_source_coverage.py <docx> --paper <id> [--json out.json]` (exit 0/1/2, 2 =
BLIND). The locator answers one query and `citation_source_check.py` works per CITATION, so neither
sweeps the formatted reference LIST: a reference that no parsed citation reaches can have no local
source and nothing reports it. Report the corroboration split beside the count, never "40 sourced"
alone, and quote the store size. A PDF is preferred EXCEPT for a record-type reference (trial
registry, patent, regulatory opinion), where the captured record IS the source and a non-PDF is
correct, not a gap. Collect the missing sources before judging any sentence they support.

**"Has a file" is not "is that paper": demand a second axis.** Author+year matching does not fail by
coming back empty, it comes back WRONG and counts as present. Such a sweep can find
claimed matches that are the wrong paper (a reference given another reference's file, one given a file because
the surname occurs in its text, a registry record given a conference abstract). A reference counts
as sourced only when the DOI, the record identifier, the volume + first page, the journal or 3+
distinctive words corroborate it; an author+year-only match is UNCORROBORATED and counts as a
finding. Corollaries: a file claimed by two references is itself a finding; a filename's year may be
the ONLINE-FIRST year, so allow +/-1 on the filename year and read the file's own text.

**A stored filename's numeric prefix is not a reference number.** A `NN_Author_Year.pdf` prefix was
the reference number at collection time and the list has been renumbered since. Never read a
reference number off a prefix and never rename by it: key on author + year + DOI.

a. **Identify the record.** Resolve the DOI or author+year+title against the live reference-manager
   database (not an exported snapshot, which can be stale). If absent, say "not in the library" with
   the database path.
b. **Locate the PDF in this order, stop at the first hit:** the profile's canonical store, then its
   secondary stores, then the downloads folder (scan page 1 for DOI/title; never trust the filename),
   then the reference manager's attachments, then your institution's link resolver, and only then web
   full text. A download needs the user's explicit yes, stating filename, source and size; never
   solve a CAPTCHA. Never start with a web search for a paper that may already be in the store.
c. **File any new PDF** into the store with the naming convention and add the new reference to the
   library (an RIS file the user imports).
d. **Confirm identity on page 1** (title, authors, journal, year, DOI). A fresh download is not
   byte-identical to a stored copy (publisher stamps), so compare by DOI, not by hash.
e. **Read the passage**, quote it verbatim with page or section, give one verdict per claim element
   (own finding / secondary citation / not stated), and record it in the Step 5b ledger.
f. **Abstract-only evidence** is labelled "abstract only" and cannot clear a claim the abstract does
   not make.

A cited entry is not exempt: a drafted sentence can overstate what a secondary citation
supports, or rest on an abstract that says nothing about the quantity it is cited for. A reference-list entry can
also have no in-text citation: report it.

**A frequency or rarity word is a claim about the literature.** "mainly", "less often", "only two
studies", "the first" each need a counted search with its scope recorded (databases, queries, date),
the same bound A21 demands for absence claims.

## Step 2: Neighbor coherence (the failure this mode exists to catch)

**Changing sentence N can break N-1 or N+1. Re-read both before proposing N.** Typical self-inflicted
breaks:

- Unfolding a compound term out of sentence 3 removed the only hint that there were two plasmids,
  which left sentence 4's `two-plasmid` referring to something the reader had never been told about.
- Removing the mutant mention from sentence 6 left a jump from 2 to 5 U/mg with no stated cause,
  so the Abstract reported an improvement and never said what produced it.

Check, for the sentence you are about to change and for its two neighbors:

- **Orphaned referent**: does a neighbor point at a thing this sentence used to introduce (`these
  samples`, `the pooled estimate`, `one such site`)?
- **Orphaned word**: a neighbor may depend on a single word the edit removes, not a whole referent.
  Rewriting a sentence to drop its demonstratives (A43) also took out the word `similar`, and the
  next paragraph opened `Given this similarity, ...`. Grep the following sentence for
  the content words the option deletes, and raise it instead of repairing it silently.
- **A label the edit removed but a later sentence still needs**: if the label cannot be restored
  naturally, refer to the item by name.
- **Broken causal chain**: if two result sets differ, does some sentence still say what changed
  between them?
- **New redundancy**: does the rewrite now state something a neighbor already states? Two sentences
  in a row claiming the same selectivity is a cut, not a flourish; keep the one that does work (for
  example, the one that sets up the gap).
- **Moved-sentence referent scope**: when a sentence is MOVED, re-read the sentence that now follows
  it, not only the one before. A sentence about one product moved next to a host list can make "Such
  pathways have been implemented in E. coli ..." read as if those hosts had produced that
  product too. The fix is relocation (the sentence belongs at the head of the this-study
  paragraph), not a connective.
- **Paragraph-opening repetition**: a demonstrative at a paragraph boundary ("Such pathways" ...
  "These pathways") reads as a stall. Name the set instead, or make the comparator explicit ("Unlike
  batch processes, ..."); an explicit comparator beats a bare "in contrast".

## Step 3: Attribution audit: who owns each number

**`numeric_consistency_check.py` compares values, not owners. It cannot catch a number credited to
the wrong strain, variant, scale or feedstock, and it reports `abstract-body conflicts: 0` while the
attribution is wrong.** Example (hypothetical): an Abstract credits a growth rate of 0.4 h-1 to the wild-type culture while
the body text attributes it to the plasmid-bearing culture. Every numeric gate passes on such a
sentence, because the number is the same in both places.

For each number in the section, grep the body for the number itself and read 200 characters either
side. Confirm, by name, the strain/variant/scale/feedstock it belongs to, and that the section says
the same. Where two result sets come from different entities, each needs its owner stated once,
before or with it.

Also check the ordering convention when two values share a sentence: `benchmarking A against B ...
prices of X and Y` leaves the reader to infer the pairing. Verify the pairing arithmetically against
a printed share if one exists, then make it explicit (`X from A and Y from B`).

Two further failures:

- **Two scenarios of ONE method with no word telling the reader they are two** (a base case and a
  higher-load run both printed for the same method). Name the basis at the second one and correct
  rounded values to the table's.
- **A range that silently spans two owners** (`2-4 mg/kg`, where the upper end
  belongs to the other site). Split per owner, and say when they are model estimates. A hyphenated
  range is the easiest place for an attribution error to hide, because it reads as one measurement.

### Step 3b: An experimental condition is confirmed with the author, not read off the Methods

The manuscript describing an experiment is not evidence of how the experiment was run. A Methods
section can say "mid-log cells" for every culture while the author confirms that some runs used
stationary-phase cells; a pass that reads the prose as ground truth copies the error forward. Authority
over what was DONE is the author and the lab record, never the document's own sentences.

For each sentence of the section that states a condition (culture phase, loading, buffer, T, pH,
scale, replicate count), keep one row in the ledger:

| sentence | figure / sheet | document wording | source that confirms it | verdict |
|---|---|---|---|---|
| p12 | Fig. 1 | `50 mM phosphate buffer` | notebook entry says 20 mM | UNCONFIRMED: ask |
| 2.3 para 1 | Fig. 1-4 | `mid-log cells` | author | WRONG: stationary phase |

- `UNCONFIRMED` when the only source is manuscript prose (Main, SI, an older version, a caption).
  Collect every `UNCONFIRMED` row and ask the author **once**, as one list.
- A figure sheet or a lab-notebook entry confirms a value; it does not confirm a value it does not
  show.
- A ledger note such as "do not fix this" or "settled" with no named source is void.
- When the author's recollection, the thesis, the SI or a sibling source disagree with the dataset,
  write what the dataset shows and park the rest. A value on which sources disagree is deleted from
  the sentence and parked for the author, not guessed. Matching numbers under a different substrate
  are the signal that a document describes another experiment.
- An experimental condition that no record states is never invented: write the recorded facts and
  leave a `[[TO CONFIRM: ...]]` slot as a pre-submission blocker. A value inferred rather than
  recorded may stay only if the handoff and changelog label it `inferred (not a record)`.

### Step 3c: Check a handoff item, pointer or deletion against the manuscript before applying it

- **Re-derive before acting on an adversarial finding about a basis, and give each lane the exact
  claim.** A yield-basis finding led to a rebase that would have put a measurement under the
  acceptance criterion; the value was already like-for-like. Re-derive each replacement from the
  manuscript's own numbers.
- **Read the SI before moving Main text into it**: the content may already be there, and the job
  becomes a duplicate deletion. Grep the SI by each number first.
- **Before adding a forward reference open the target section** and find the discussion; a pointer
  can face the opposite way. A handoff item (`S10b -> S11 relabel`) is checked against the index and
  the caption text first.
- **Before deleting a sentence search Main and SI for every number it alone carries.**
- **Grep every phrasing of a novelty claim and delete the widest one that sits away from its
  evidence**: the Abstract, a results section and the Introduction may each say `first ...` with a
  different scope.
- **Measured points in one comparison must share the analysis window** (for example the same
  chromatogram integration window); re-integrate from the SSOT when they do not.

### Step 3d: Sweeping one construction across the whole manuscript

For "find every X in the paper" requests (demonstratives that do not fit, every `, so`, a notation)
the per-sentence template does not apply: the author wants a decision list, not 60 turns.

1. **Extract in two passes, because pass 1's filter eats real hits.** `that` is mostly a
   complementizer or relative pronoun, so the extractor must exclude those, and a filter tuned for
   that silently drops `that model` and `that limit`. A second pass matching `\b[Tt]hat <noun from
   an explicit list>` finds the rest. Report both passes' counts.
2. **Strip the reference list first, then collapse whitespace** (`re.sub(r'\s+', ' ', t)`; wrapped
   lines otherwise make a multi-line phrase invisible). Bibliography hits otherwise dominate.
3. **Write the classification to a FILE and give the author the path; summarise in chat.** Pasting
   ~100 contexts into the reply risks the reply being cut; re-deliver from the artifact in narrower
   slices, never re-emit it reworded.
4. **Sort into four buckets and say how many are in each**: conventional / excluded (table source
   cells, `in this study`, footnotes), keep (demonstrative + adjacent noun, already A35-compliant),
   fix, keep but noted. A sweep that reports only the fix list looks like it found 12 problems in a
   paper with 60 sites; the author needs the denominator. Typical split: 60% conventional, 20%
   fine, 20% edited.
5. **Cluster beats site.** The highest-value finding is often a 120-word paragraph holding six
   demonstratives that point at three different things. Rank by cluster density first, then by
   whether the nearest-noun reading is false (A35), then by style.

A sentence-length measurement that selects the sites can itself be wrong: a splitter guard
`\b([A-Z])\.` reads `LDH-B.` as an author initial, merges two sentences and reports 30 words as 52.
Use `(?<![A-Za-z-])([A-Z])\.` and hand-count the one or two longest sentences before trusting a
length-ranked list. For a demonstrative standing for a NUMBER see A54.

## Step 4: Terminology census before inventing a word

Count a candidate term in the Main and the SI before using it. If the Main calls the solution
`assay buffer` throughout, a drafted `running buffer` or `reaction medium` is another name
for one thing: the A19 drift this check prevents. The same census answers whether an abbreviation
may be retired from the section: if the body defines and uses it independently, dropping it from the
Abstract costs nothing.

**Abbreviations are decided by a body count, not by habit.** Before defining an abbreviation in the
section under revision, count the full name and the abbreviation in the Main AND SI accept-mode
text. A species name that occurs once in the whole manuscript (the other hits were reference titles)
takes no abbreviation; one that occurs 8 times does, and its first mention may sit in the Abstract,
which then needs the definition. Fix the first mention where it actually is, not where the body
section is. Do not define an abbreviation the manuscript never reuses.

## Step 4b: A cited shortfall is a yardstick that will be turned on us

**Before citing another method's shortfall as motivation, apply the same comparison to this
manuscript's own number.** Worked example (analytical chemistry, invented): an Introduction calls
earlier colorimetric assays inadequate because their detection limit is "an order of magnitude above
the working range of interest". A reviewer applies the same ratio to the manuscript's own detection
limit, which may be no better. The fix is not to hide the citation but to change what it is cited
FOR: the same reference may list the performance targets a usable assay has to meet at once, which
makes it a precedent for what the new method is evaluated against, not a verdict the manuscript must
beat. Where the gap genuinely matters, state it in the Discussion next to the dominant limiting
factor, where the paper can answer it. A sentence added only to pre-empt a reviewer belongs in the
Discussion too.

Compare like with like: a limit of detection against a limit of detection, never a limit against a
typical concentration in the same sentence, and keep two ranges apart when a merged range would
leave a stretch unexplained. A gap belongs only where an interpretation follows.

## Step 5: Two structural audits (Abstract, Conclusions, last Introduction paragraph)

Run both on the Conclusions and on the last Introduction paragraph too, not only on the Abstract.
A promise of three terms is paid off in three terms or rewritten to two: an Introduction that says
"sensitivity sets the detection limit, selectivity the false-positive rate, and throughput the
instrument time" must meet throughput as a lever in the pay-off section, not only sensitivity and selectivity.

**Gap -> answer.** For every gap the Introduction claims, check that the Abstract states the
corresponding answer. If the Introduction argues that the assay is pH-sensitive and therefore needs a
buffered medium, an Abstract that reports the activities but never names the buffer needs a whole
sentence added.

**Claim -> evidence in the same section.** A section may not claim to have established something it
never states. A closing sentence claiming to be "defining the cost structure" while the Abstract
gives two prices and no structure either gets the dominant cost item moved into the sentence, or
loses the claim.

When a tail like this was itself a recent deliberate edit (check the folder's change log), say so
before removing it. The author may be protecting intent the model cannot see.

## Step 5b: Carry a decisions ledger, because this mode outlives its context

A sentence-by-sentence pass over a full section runs for dozens of turns and crosses context
limits. From the first settled sentence, keep one scratch file next to the draft text holding the
source snapshot path and its md5, every settled sentence with its reason, every reference that must
be ADDED to the reference library at apply time, and each parked decision. Then the pass can be
resumed (or handed to a fresh session) from two files, the draft and the ledger, instead of the
transcript.

Entries that are easy to lose and expensive to rediscover:
- **Terms the author deliberately split** (prior studies are "pathway", this work's system is
  "cascade"). A later QC sweep that "unifies terminology" would undo the distinction, so record the
  mapping as intent, not drift (A19).
- **References not yet in the library.**
- **Citations that will be markers until the pre-submission field-update run.** Every citation the
  rewrite moves, adds or removes, with its record number resolved from the live database.
- **Citation evidence.** For every cited sentence the pass touches (reworded, added or moved, even
  if its citation is unchanged), record one row:

  | record number | source file actually read | verbatim quote + page/section | verdict per claim element | own finding or secondary (of what) |
  |---|---|---|---|---|

  A drafted sentence stating a stronger claim than the source makes can be backed by a paper that
  says only a weaker one, itself a secondary citation. The claim has then
  reached a proposed sentence with no row like this behind it.

### Delegating a lookup: two sentences every sub-agent prompt must carry

A sub-agent does not load this file, so a rule that lives only here does not reach it:

- **Reference library.** Say in the prompt: *query the live database, never an exported snapshot
  (it can be stale), and report the database path with every "record not found".* An agent that read
  a stale copy reported a reference absent, and the wrong verdict was relayed to the author.
- **Citation checking.** Say in the prompt: *never judge from a title; quote the supporting sentence
  with its page, and give a verdict per claim, not per paper.* An agent that reads only abstracts
  returns MATCH for sources that support a different claim.

## Step 6: Apply, once, with the whole section agreed

### Run-shredded paragraphs: rebuild, do not string-replace

A paragraph that has absorbed many accepted tracked changes is fragmented into runs at arbitrary
points, so a target string crosses run boundaries and no `<w:t>`-level replacement can match it (an
Abstract held 40 runs, with `'12'` + `'.5 mg/L and 9'` + `'.8 mg/L'`). Rebuild the paragraph
instead, preserving only the **formatting carriers**:

1. Keep the paragraph's `<w:p>` attributes and its `<w:pPr>` verbatim.
2. Harvest the `<w:rPr>` of each formatting class actually present (plain, italic, superscript) from
   the existing runs. Never hand-write an `rPr`; fonts, colors and sizes must come from the
   document.
3. Emit the new text as a short run list that breaks only where formatting changes (40 runs became
   6).
4. Write through the docx skill's safe-edit path (not in this repo), replacing only
   `word/document.xml`. Never `Document().save()`.

### A table cell can hold a live reference-manager field: edit run-locally, never swap the whole cell

**Assert the absence of `<w:fldChar>` and `<w:instrText>` in a table cell before replacing it
whole.** A `Key Ref.` column looks like plain text and is not: a whole-cell replacement deletes the
fields, leaving the bibliography short with nothing in the accept-mode text to show it. Edit inside
the run that carries the visible text and leave the field nodes untouched. Never hand-write a
citation field to add a reference: write the unformatted marker or hand the cell to the author, and
say which.

### Citations in a rebuilt section: convert ALL of them to unformatted markers

When the rewrite moves, adds or removes citations, convert **every** citation of that section to an
unformatted marker `{Author, Year #RecNum}` (groups `{A, 2017 #12; B, 2023 #34}`) in the rebuilt
runs. Do not carry live field codes across a paragraph rebuild: a section with 20 live fields across
8 paragraphs of 10-30 runs each makes that the fragile path, and a marker is plain text that the
rebuild handles like any other words. Formatting happens once, before submission, not here. The
marker format (first-author surname as stored, record number from the live database, same-surname
traps, corporate authors) and the pre-submission update sequence are in the
`endnote-citation-injection` skill.

### Guard against the author editing the same file

The author may be in Word while the model works, and the on-disk file moves. Applying an older
snapshot silently reverts the author's edit. Hash at read, verify at write, abort on mismatch:

```python
guard = hashlib.md5(src.read_bytes()).hexdigest()   # when the XML was read
...
if hashlib.md5(src.read_bytes()).hexdigest() != guard:
    raise SystemExit('ABORT: source changed under the snapshot; rebuild from current')
```

Also assert every anchor count is exactly 1 before replacing, and take a fresh backup of the
**current** file (not the stale snapshot) in the same step.

### Verification recipe for a rebuilt paragraph

Run all five; a structural pass alone does not prove the content landed:

| check | what it catches |
|---|---|
| structural preflight and a Word-open validation | ZIP/XML corruption, Word repair prompt |
| accept-mode text of the section vs the intended text | the edit landed as written (expect the extractor to render an en dash as `--`; confirm the real character in the XML) |
| formatting carriers present in the rebuilt paragraph | italics, superscripts, en dashes survived the rebuild |
| accept-mode text **outside** the section, compared byte-for-byte with the pre-edit backup | the rebuild touched nothing else |
| Word `ComputeStatistics(0)` on the section | the budget from Step 0 |

### A gate that already FAILs needs a baseline, not a blame

Before attributing a gate failure to your edit, run the same gate on the pre-edit backup and compare
the finding **counts**. If `numeric_consistency_check.py` returns `FAIL (3 findings)` after the edit
and the identical 3 before it (label collisions such as a conversion factor grouped with a reaction
time), reporting them as new defects would be wrong and silently ignoring the gate worse. Record such
pre-existing failures in the folder's manifest so the next pass does not re-litigate them, and keep
them separate from anything the current edit introduced.

## Step 7: Record it in the same edit

Append to the folder's manifest or change log a per-sentence table of what changed and why, the
before/after word counts with the limit, the verification results, and every defect found but **not**
fixed. A section-revision pass is not finished until findings such as a pre-existing mismatch
between a number gate's expected values and the values the manuscript prints are written down and
handed to the author.

## Results sentences that are not results (restatement check)

Before proposing or accepting a Results paragraph opener or transition, test every sentence: is it a
finding, or does it only describe the process, workflow or system layout (where routes diverge, what
a flow diagram shows)? Descriptive sentences usually already live in a scheme or figure caption, the
Methods subsection or an SI figure. Grep those places first; if the content is there, cut the
sentence from Results and keep only what motivates the choice or states the outcome. When cutting,
name in the reply which caption/Methods/SI location already carries the content, so the author can
verify. Do this proactively during the first draft of a revision, not only after the author flags it.
