<!-- lang-gate: off -->
# Spell-tool evaluation (why the gate is built the way it is)

The numbers below come from an evaluation run on a large private corpus of real prose lines with
one injected error each (about 67 English and 79 Korean seeds), plus a held-out set written after
the rule tables were frozen and a set of valid look-alikes ("hard negatives"). That corpus is not
shipped. The shipped `tests/fixtures/` hold a much smaller, hand-written corpus of the same
error classes so the regression test can run anywhere; its thresholds are pinned to the shipped
files, not to this table. Scoring: a seed counts when a flag overlaps its span; every other flag
is a false positive. P = TP/(TP+FP), R = TP/seeds. "clean FP%" = share of untouched real lines
that got any flag.

## English

| tool | P | R | clean FP% |
|---|---|---|---|
| pyspellchecker, raw tokens | 0.26 | 0.90 | 33.5 |
| pyspellchecker, masked + lowercase>=4 | 0.53 | 0.88 | 15.0 |
| symspellpy 82k, masked | 0.45 | 0.61 | 13.0 |
| hunspell en_US (spylls), masked | 0.60 | 0.99 | 9.5 |
| codespell dictionary | 1.00 | 0.60 | 0.0 |
| codespell + en-GB->US list | 0.91 | 0.90 | 1.0 |
| LanguageTool public API, TYPOS only | 0.51 | 0.93 | 15.0 |
| **lang_gate en, WARNING level** (British table + curated list + codespell) | **0.90** | **0.93** | **1.0** |
| lang_gate en without codespell | 0.77 | 0.36 | 1.0 |

Reading it: general-purpose spell checkers have recall but flag a third of clean technical lines
(compounds, enzyme names, code words). codespell is precise but misses non-words; the British table
adds the American-spelling policy; the curated list adds science misspellings. The pyspellchecker
"unknown word" layer is kept only as a non-blocking INFO layer behind a jargon allowlist. Recall
misses at WARNING level are seeds inside quotes or citation lines (INFO by design) and non-words
absent from codespell, which the INFO layer then catches.

## Korean

| tool | P | R | clean FP% |
|---|---|---|---|
| hunspell-ko via spylls | 0.05-0.21 | 0.87-0.94 | 65-100 |
| kiwipiepy `space()` | 0.09 | 0.38 | 77.3 |
| kiwipiepy `tokenize(typos="basic")` | 0.83 | 0.24 | 1.3 |
| **lang_gate ko (rule table)** | **1.00** | **0.90** | **0.0** |
| lang_gate ko + kiwi spacing | 0.28 | 0.92 | 61.3 |

On a held-out set written after the table was frozen, the rule table kept precision 1.00 with
recall 0.745; the misses were loanwords not yet in the table (added afterwards) and context errors
no rule can cover (로써/로서, 결재/결제, 낳다/낫다). The in-sample recall is therefore an upper
bound; the held-out figure is the honest estimate.

hunspell-ko through a pure-Python hunspell port was also unstable (identical runs gave very
different false-positive counts) and flagged most clean lines, so it is not a blocking engine.

## Latin-script foreign prose and scripts

- Stopword detector: about 22 of 24 German/French/Spanish/Portuguese/Italian/Dutch test sentences
  of the unshipped corpus were caught (the shipped `tests/fixtures/latin_foreign.tsv` has 16
  sentences and the regression test pins the count caught on those), with 0 false positives on several hundred English and Korean control lines. Misses
  were Portuguese sentences with few function-word cues.
- Foreign-script detector: exact by construction (Unicode letter category and script name).

## Not measured, and why

- Web spellers (university and portal Korean spell checkers): no documented API, and using one
  means submitting text to a third-party site. They cannot be part of an offline gate (rate
  limits, terms of use, endpoint churn). Recommended use: a person pastes a final Korean
  manuscript paragraph there.
- LanguageTool local server: needs Java and about 1 GB of RAM, has no Korean module, and on
  spelling was no better than codespell plus the British table. Sending unpublished manuscript
  text to a public API is a confidentiality problem.

## Design chosen

Offline-first and high-precision: Unicode script check (CRITICAL) + British->American word-form
table + curated/codespell misspellings (WARNING, certain fix when the correction is unique) +
Korean NIKL-article rule table with jongseong-aware rules (WARNING, certain fix only for non-words)
+ pyspellchecker unknown-word layer as non-blocking INFO. Code, URLs, paths, identifiers, hex
colors and Python raw strings are masked; quotes and citation lines are reported, never fixed.
Optional engines (codespell, pyspellchecker, kiwipiepy) degrade gracefully when absent.
