---
name: journal-reformat
description: "Convert a finished manuscript docx from one journal's format to another's (worked pair: Bioresource Technology to Chemical Engineering Journal) as a re-runnable pipeline: guide-for-authors compliance report, journal line and back-matter order, EndNote output-style switch plus Cite-While-You-Write update to [n] citations, SI citation conversion, and an invariant check that no word, number or cited record changed. Triggers: journal reformat, convert manuscript to another journal, resubmit to a different journal, change journal format, reformat for CEJ, switch citation style."
license: MIT license
metadata:
    skill-author: Lab Researcher
---

# journal-reformat

A journal conversion changes **form only**: citation style, journal line, block order,
submission files. It must not change a word, a number or which record a citation points to.
The pipeline is deterministic and re-runnable: when the source manuscript gets a new version,
run it again from the top. Nothing in the work folder is edited by hand.

Prose work (shortening an abstract, writing highlights, a cover letter) is NOT this skill: route it to
`manuscript-pipeline` (with `academic-term-rules` and `avoid-ai-writing`).

## What you need

- Python with `pyyaml` and `lxml`; Pillow only for the graphical-abstract size check.
- The sibling skill `endnote-citation-injection` (same `skills/` folder): its `en_fields.py`,
  `ens_style.py`, `en_reftypes.py` and `cwyw_update.py` are used.
- Steps 03 (CWYW) needs Windows Word + EndNote with the Cite-While-You-Write add-in. Without them run
  `--no-cwyw` and do the "Update Citations and Bibliography" step by hand in Word; every other step is
  plain file work and runs anywhere.
- EndNote styles are found in `ENDNOTE_STYLES` (path list), then `~/Documents/EndNote/Styles`, then the
  EndNote program folder. The EndNote library for the SI planner and the page-range check defaults to
  `~/Documents/My EndNote Library.Data/sdb/sdb.eni`; override with `ENDNOTE_LIBRARY`.

Work on a local copy, never inside a cloud-synced folder. Close the source docx in Word first.

## Profiles

`profiles/<journal>.yaml` holds one journal's rules, each tagged with its source: `[guide]` the official
Guide for Authors (with the date it was read in `retrieved`), `[author]` a decision the author made,
`[house]` a lab convention. A new target journal = a new profile; re-read the guide (automated fetches
often get HTTP 403, use a browser) and bump `retrieved`. Rules come from the guide, never from
third-party summaries (one summary gave a 200-word abstract limit where the guide says 250).
The `journal_line` strings in the shipped profiles are examples: set them to your title-page convention.

## Run

```bash
S=skills/journal-reformat/scripts
python $S/compliance_check.py SRC_MAIN.docx --profile cej --si SRC_SI.docx --ga GA.png   # what is missing
python $S/pipeline.py SRC_MAIN.docx --from bite --to cej --workdir work/run1 \
      --si SRC_SI.docx --ga GA.png                                                       # steps 01-03 + checks
```

| step | script | what |
|---|---|---|
| 01 | `structure_edit.py` | journal line; back-matter blocks into the target profile order |
| 02 | `endnote_style.py set` | `EN.Layout` style -> target `.ens`; bibliography font -> document font |
| 03 | `cwyw_update.py` (endnote-citation-injection) | guarded Update Citations and Bibliography: unlinks broken (husk) fields, waits for the bibliography, saves and re-reads the file, verifies citation order |
| - | `invariant_diff.py` | content, order, numbers and per-paragraph cited records vs the source |
| - | `compliance_check.py` | every profile rule on the result |

Exit codes everywhere: 0 pass, 1 refused/failed, 2 BLIND (could not parse; never a pass).
`cwyw_update.py` exit 4 (a citation shifted, a deleted record came back, a marker was left, a field names
the wrong author) and exit 5 (saved file has citations but no bibliography) stop the pipeline; the file is
kept for inspection and must not be shipped. There is one CWYW path: no separate field-repair or
bibliography-wait step. All file writes go through `jr_common.write_member` (temp file, then move; every
other zip member copied byte for byte; a zero-diff output is refused).

Source with pending tracked changes: the pipeline has no revision handling (check C00 fails). Accept all
revisions in a scratch copy first and convert that copy.

## SI citations

The SI is typically a typed author-year document with a typed reference list and no EndNote fields. Its own
`[n]` list is produced by CWYW; the typed list is removed (`si_references: independent` in the profile).

```bash
python $S/pipeline_si.py SRC_SI.docx --from bite --to cej --workdir work/si_run \
      --ref-docx CONVERTED_MAIN.docx [--extra EXTRA.json] [--main CONVERTED_MAIN.docx]
```

| step | script | what |
|---|---|---|
| 00 | `si_citations.py plan` | typed citations -> typed list entries -> library records (read-only, on a COPY of the library) |
| 01 | `si_citations.py apply` (`si_apply.py`) | typed citations -> `{Author, Year #N}` markers; typed list removed |
| 02 | `endnote_style.py set --init-from` | an SI that CWYW never saw has no `EN.*` variables: copy them from the converted main |
| 03 | `cwyw_update.py` | guarded CWYW |
| - | `invariant_diff.py --plan` | typed SI vs rendered SI: content, order, numbers, record per paragraph, bibliography entry count |

`plan` recognizes `(A et al., 2002)`, `(A and B, 2020; C, 2019)`, narrative `A et al. (2011)`, bare
`A et al., 2026` (only the "et al." form), year suffixes, corporate authors and short forms (fuzzy link,
flagged). `--extra EXTRA.json` (`{"entries":[{alias,year,authors,title,...}], "aliases":[{text,entry,year,replace?,note?}]}`)
adds a source with no typed list line and year-less short forms. A DOI that disagrees with the title match is
AMBIGUOUS; a year it cannot classify is listed under `unclassified` and left typed. An SI that already holds
`{Author, Year #N}` markers is planned in `premarked` mode: the body is not rewritten, each marker's record
must exist in the library, and `apply` only drops the typed list.

`apply` splices bytes inside the runs holding the citation; a citation that spans runs is edited only when
everything between them is plain run markup, otherwise it is REFUSED and named. Unresolved occurrences block
the write unless `--allow-unresolved`. The produced text is proven against the prediction before writing.

Adding missing records to the EndNote library is a one-time, approval-gated step outside a re-run (see
`endnote-citation-injection`: `en_insert.py`, then its library audit); `pipeline_si.py` stops at step 00
and lists the NEEDS_INSERT entries.

## Reference-format edits for the style file (`ens_build.py`)

An installed `.ens` may print no DOI, only the first page, or no title for some reference types.
`profiles/cej_ens_edits.json` holds the templates and page-number format; `ens_build.py` applies them to a
COPY of the style and reads the result back (templates, page-number setting, text replacements, cleared
superscript bits):

```bash
python $S/ens_build.py --src backup/CEJ.ens.orig --out "$HOME/Documents/EndNote/Styles/CEJ.ens" [--dry-run]
```

Keep a backup of the original style (record its md5), close EndNote while replacing it, and re-run CWYW on
every document after a style change. A spec edit refuses to run on a style whose nodes do not read what the
spec expects. After the edit, re-selecting the style in a document is `endnote_style.py set`.

## What the checks catch

Details and the measured failure modes behind each are in `references/measured-traps.md`. In short: a
journal-named `.ens` that is another journal's style; truncated field data printing `INVALID CITATION`;
the bibliography font stored in `EN.Layout`; a CWYW that points a well-formed field at the wrong record
(per-paragraph record sequence is compared with the source); dead typed citations that pass a text-only
invariant; American versus British back-matter headings; raised `[n]` citations; the SI references heading
and page break.

## Left to the author after a green run

`compliance_check` marks these AUTHOR: abstract length, keyword count, body word and figure limits,
highlights wording (3-5 bullets, at most 85 characters, every number must appear in the Main), graphical
abstract size, strike/underline and table borders, reference DOI/page-range coverage. Not built here: the
Highlights/figure-file/declaration package, cover letter, SI figure files and the journal's own declaration
tool output; make those by hand from the converted Main.

## Related skills

- `endnote-citation-injection`: guarded CWYW, record insert/repair, `.ens` reader/editor
- `manuscript-pipeline`: any prose change the conversion surfaces
- `manuscript-scaffold`: a skeleton for a manuscript that does not exist yet
