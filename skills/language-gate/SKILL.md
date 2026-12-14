---
name: language-gate
description: "Korean/English-only gate for any output: foreign script (Han, Kana, Cyrillic...) = CRITICAL, plus English spelling (American) and Korean 맞춤법·띄어쓰기 checks with safe auto-fix. Triggers: 맞춤법 검사, 띄어쓰기 확인, 오탈자, 외국어 섞였나, 일본어 섞임, 한자 섞임, 언어 검사, 영국식 철자, spell check, language gate."
license: MIT license
metadata:
    skill-author: Lab Researcher
---

# language-gate

One rule, checked every time rather than occasionally: **text is Korean or English, and both are
spelled correctly.** The CLI and the importable API run the same detectors, so a deck QC, a
pre-push hook and a Stop hook all give the same verdict.

```
python scripts/lang_gate.py check <files or dirs>          # read-only report
python scripts/lang_gate.py fix   <files or dirs>          # dry-run diff of CERTAIN fixes
python scripts/lang_gate.py fix   <files or dirs> --apply  # write them
python scripts/lang_gate.py text  "문장 하나"               # one string (or - for stdin)
  [--format json] [--checks script,latin,en,ko] [--fail-on critical|warning|info] [--show-info]
```

Exit contract (same as `verification-gates`): **0** clean · **1** findings at or above
`--fail-on` (default warning) · **2 BLIND**: nothing was checked (missing paths, only
`skip-file` files, no text files). Exit 2 is never a pass.

API: `from langgate import check_text, scan_paths, fix_paths, Options` (put `scripts/` on
`sys.path`; the `journal-ppt` deck QC does it relative to the skills tree).

## What it checks

| category | severity | what | fix |
|---|---|---|---|
| foreign-script | CRITICAL | any letter that is not Latin, Hangul or Greek (Han, Kana, Cyrillic, Arabic, Hebrew, Thai, Devanagari ...). µ, Å, ℃, math italics, sub/superscripts pass. Checked even inside code fences. | none (rewrite) |
| cjk-punct | WARNING | ideographic full stop/comma, fullwidth brackets/colon/digits, lenticular brackets, katakana middle dot | none |
| accent | WARNING | accented Latin (naive or cafe written with a diacritic); names on `references/allow_accented_names.txt` pass; a capitalized token before "et al." is INFO | none |
| latin-foreign | WARNING | a German/French/Spanish/Portuguese/Italian/Dutch sentence (function-word ratio) | none |
| en-british | WARNING | about 1,300 British word forms -> American (`references/en_british_american.tsv`) | certain (lowercase, outside quotes) |
| en-typo | WARNING | curated science typos (`references/en_typos.tsv`) + codespell's dictionary when installed | certain if one candidate |
| en-unknown | INFO | not in pyspellchecker's list, 1 edit from a frequent word | none (review) |
| ko-* | WARNING | NIKL rule table (`references/ko_rules.tsv`) + 률/율, particles, ㄹ+수/것/때, -어야 하다, -ㄹ게, 이에요/예요 | certain only for non-words |

Never checked or rewritten: fenced/inline code, URLs, DOIs, e-mails, Windows/POSIX paths, file
names, `--flags`, snake_case / dotted identifiers, hex colors, placeholders, Python code (only
comments and non-raw strings are prose), HTML outside visible text. Quotes and citation lines
(et al., (2020), doi, vol., pp.) are checked but reported as INFO and never rewritten: citations,
author names and quoted source text are data.

Pragmas: `lang-gate: skip-file` (first 10 lines), `lang-gate: off` / `lang-gate: on` (blocks),
`lang-gate: ignore` (line). Foreign script ignores `off`/`ignore`; only
`lang-gate: allow-foreign` on that line or `skip-file` silences it. Test data that needs a
foreign letter builds it from code points (`chr(0x3053)`), so a repository never has to hold one.

## Reference lists you may extend

- `references/allow_accented_names.txt`: accented proper names (eponyms, surnames, places) that
  the accent check skips. Add the author names from your own citations; one token per line.
- `references/en_domain_words.txt`: domain and software words the English dictionary layer must
  not flag (enzyme names, instruments, tools). Add your own jargon.
- `references/en_typos.tsv`: a row only for a NON-WORD; never a valid word.
- `references/en_british_american.tsv`: word forms only, never a bare stem (catalyst, analyses).
- `references/ko_rules.tsv`: `certain=Y` only when the wrong form is not a standard word and has one
  correction. Sources and the cases the rules cannot see: `references/orthography_notes.md`.
- `references/latin_stopwords.tsv`: function words per language for the Latin-script foreign-prose
  detector.

## Measured accuracy (details: `references/tool_evaluation.md`)

`tests/test_corpus_regression.py` pins the gate to the shipped hand-written corpora in
`tests/fixtures/`: Korean rule table P >= 0.99 / R >= 0.95 on 64 seeded errors and R >= 0.85 on 26
held-out ones; English P >= 0.99 / R >= 0.95 on 47 seeded errors with `codespell` installed
(R >= 0.40 without it) and R >= 0.85 on 14 held-out ones; no flag on the valid look-alikes.
hunspell-ko, kiwipiepy and LanguageTool were evaluated and rejected as blocking engines
(precision or stability); that evaluation used a larger corpus that is not shipped.


**Korean limits, stated plainly:** the checker knows the error forms in its table and the
jongseong rules; it does not parse sentences. Context errors (로서/로써, 결재/결제, 낫다/낳다,
되/돼 where both readings exist), most 띄어쓰기 outside 수/것/때/단위, and particle errors after
Latin acronyms are not detected. A clean report means "no known error form", not "correct
Korean". For a final manuscript, a human pass through a web speller is still worth it.

## Wiring

| where | how |
|---|---|
| `journal-ppt` deck QC (QC-19) | loads `langgate` from this folder's `scripts/`, checks every text frame, table cell, group and the notes; reports "language-gate NOT RUN" (a warning, never a pass) if the import fails. Test: `journal-ppt/tests/test_qc_language.py` |
| git pre-push step | `references/prepush_lang_gate.sh` runs `lang_gate.py check --fail-on critical` on the text files a push touches and blocks on foreign script only; install steps are in the script header |
| manuscript check | run `check` on text extracted from a manuscript before submission (`manuscript-pipeline`) |
| a Stop or save hook | call `lang_gate.py check --format json <files written this turn>` from your own hook and surface the findings; the CLI never needs a hook to run |

## Optional engines

`codespell` (most of the English typo recall comes from it) and `pyspellchecker` (INFO layer)
are imported when present; `pip install --user codespell pyspellchecker`. `kiwipiepy` is only used
with `--ko-kiwi` (review-only spacing; it flags most clean lines, so never blocking). Without them
the gate still runs on the rule tables alone.

## Tests

```
python -m pytest -q -p no:cacheprovider -o python_files='test_*.py' skills/language-gate
```

## Related skills

`academic-term-rules` (American spelling policy this table expands) · `journal-ppt` (QC-19) ·
`avoid-ai-writing` (style, not spelling) · `verification-gates` (same 0/1/2 exit contract) ·
`manuscript-pipeline` (run `check` on extracted manuscript text before submission).
