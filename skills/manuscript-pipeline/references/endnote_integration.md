# EndNote Citation Integration (manuscript-pipeline reference)

> Workflow for inserting a single DOI or a handful of DOIs into the body text incrementally.
> For **bulk batch conversion (10+, needs hallucination verification)**, use the `endnote-citation-injection` skill instead.
> For the Track Changes XML insertion pattern, see the docx skill (not in this repo — see docs/12).

Proceed in order: collect bibliographic info by DOI → verify existence/consistency → insert the citation.

**Tools that actually exist in this distribution** (relative to the distribution root's `scripts/`; relative to this doc's own location it's `../../../scripts/`):
- `../../../scripts/ref_fetch.py` — DOI (or title) → bibliographic info/OA PDF collection (CrossRef+OpenAlex+Unpaywall, no API key required)
- `../../../scripts/doi_verify.py` — cross-verifies whether a DOI already in a document/BibTeX actually exists and whether its bibliographic info is correct (the hallucinated-DOI gate)

Features that connect **directly to the EndNote DB itself** — DB search, RIS
generation, looking up an unformatted citation (`{Author, Year #N}`), or
auto-generating Word comments — **are not included in this distribution**
(in the original repo, a separate external helper handled these). For bulk
(10+) EndNote-library batch insertion, use the `endnote-citation-injection`
skill; for anything even that skill doesn't cover, the user handles it
directly in the EndNote GUI.

## DOI-first workflow

```
DOI input
  ↓
../../../scripts/ref_fetch.py --doi <DOI>   : collect bibliographic info from CrossRef+OpenAlex+Unpaywall
  ↓
../../../scripts/doi_verify.py --doi <DOI>  : verify existence + author/year/title consistency + retraction status
  ↓
  ├─ OK                         → insert the citation with the bibliographic info as-is
  ├─ MISMATCH / ONE_SOURCE_ONLY → report the issue, then get user confirmation
  └─ HALLUCINATED / RETRACTED   → never cite it, report to the user immediately (exit code 2)
```

## Commands

```bash
# 1) Collect bibliographic info + OA PDF by DOI (paths below are relative to this doc — run from the distribution root)
python ../../../scripts/ref_fetch.py --doi "10.1234/xxx" --download

# Batch multiple DOIs (save results as JSON)
python ../../../scripts/ref_fetch.py --doi "10.1/a,10.2/b,10.3/c" --output result.json

# Process from a DOI list file (newline-separated)
python ../../../scripts/ref_fetch.py --doi-file dois.txt --output result.json

# Search by title to resolve the DOI first (when you don't know the DOI)
python ../../../scripts/ref_fetch.py --title "lactate dehydrogenase kinetics" --download

# 2) Verify a DOI already present in a document/BibTeX (the hallucination gate)
python ../../../scripts/doi_verify.py --file manuscript.md
python ../../../scripts/doi_verify.py --bibtex refs.bib
```

See `python ../../../scripts/ref_fetch.py --help` / `python ../../../scripts/doi_verify.py --help`
for the full option list (the paths above are relative to this doc's own
location — when running from the distribution root directory, drop the
leading `../../../` and keep just the `scripts/` part).

## Interpreting doi_verify grades

```json
{
  "doi": "10.xxxx/xxx",
  "grade": "OK",              // HALLUCINATED | RETRACTED | MISMATCH | ONE_SOURCE_ONLY | UNVERIFIED | OK
  "issues": [],
  "crossref_meta": { ... },
  "openalex_meta": { ... }
}
```

| grade | meaning | action |
|---|---|---|
| `OK` | existence confirmed + metadata matches + not retracted | insert the citation as-is |
| `MISMATCH` | exists, but the stated author/year/title differs from the actual record | report the issue, let the user decide |
| `ONE_SOURCE_ONLY` | found in only one of the two sources | report it, don't let it pass silently |
| `UNVERIFIED` | the lookup itself failed (network, etc.) | "couldn't verify" ≠ "it's fine" — retry or report |
| `HALLUCINATED` | doesn't exist in either CrossRef or OpenAlex | never cite, report immediately (exit 2) |
| `RETRACTED` | OpenAlex reports it as retracted | never cite, report immediately (exit 2) |

## Word comment format

Whenever a citation is inserted, always add a Word comment next to it
manually (there is no auto-generation tool — use the docx skill's (not in
this repo — see docs/12) comment-insertion feature):

```
[REF] Author et al. (2024) Journal Name
https://doi.org/10.1234/xxx
Key finding: <summarize from the ref_fetch result's abstract/metadata>
Why cited: <why this reference supports the cited claim — if not explicitly stated, infer from context then confirm with the user>
```

## Updating the EndNote library

`ref_fetch`/`doi_verify` never touch the EndNote DB directly. To add a new
reference to the EndNote library:

1. Import the `--bibtex` output of `ref_fetch`'s result into EndNote (BibTeX filter)
2. Or search directly by DOI in the EndNote GUI and import
3. After import, use the Record Number EndNote assigned to build and insert the unformatted citation (`{LastName, Year #N}`)

The Record Number differs per library, so never hardcode it or reuse a
value from a previous session — always re-check it in EndNote each time.

## Rules

- **Never remember or store a Record Number** — it differs per library, always re-check it in the EndNote GUI
- Always run `doi_verify` **before** putting a citation into the manuscript — verifying the DOI before INSERT is mandatory
- Report `MISMATCH`/`ONE_SOURCE_ONLY`/`UNVERIFIED` issues to the user in specific detail and get their judgment
- `HALLUCINATED`/`RETRACTED` are always blocked — never inserted into the manuscript for any reason
- When processing a whole section at once, use a DOI list file → `ref_fetch --doi-file`
- **Always** add a Word comment when inserting a citation (manually if there's no automation — it's still mandatory)
- If "Why cited" is unclear, infer it from context and note it in the comment; if still uncertain, ask the user to confirm
- **Preserve the EndNote field result text**: never convert the `[N]` between the separate~end markers of an `ADDIN EN.CITE` field to plain text (doing so breaks the EndNote field and makes it unable to reformat).

## New citations go in as unformatted markers; format once, near submission

New citations are inserted as unformatted `{Author, Year #RecNum}` markers. Run the "Update Citations and
Bibliography" formatting step ONCE, near submission, on a document with all tracked changes accepted.
Never run it after an editing pass on a document that still carries tracked changes: it has a failure
mode there (every citation shifted by one position) that no consistency gate sees. A section rewrite
converts all of its citations to markers. Sequence and marker rules: `endnote-citation-injection` skill,
section "Default: insert unformatted, format once before submission". Where the collected reference PDFs
live and the lookup order: `section_revision_protocol.md`. An EndNote record with no attachment never
means there is no PDF in the store.

When querying the library directly, read the live database (`<library>.Data/sdb/sdb.eni`), never the
`.enl` file (a stale snapshot that can lack a record the live database has). The record number is the
`id` column. Report the database path with every "not found".

## A reference rendering as `Author, <year>.` is an output-STYLE defect, not a broken record

Check the output style's template for that reference type BEFORE touching the library. A reference that
renders as a bare `Author, 2020.` (no title, no number) often has a complete record (for example a
patent-type record with inventors, title and number all populated); the empty rendering comes from the
style's template for that type, which the style does not fill. It also shows up in a reference-source
sweep as an entry with no text to match on. The fix is the FORMAT path (`ens_style.py` of the
`endnote-citation-injection` skill, on the style's template for that type), not the REPAIR path
(`safe_refs_update.py` in the `endnote-citation-injection` skill). When one reference type renders empty or truncated while others are fine, the
type is the variable: suspect the per-type template first and inspect the record only once the template
is shown to be correct.

## Post-edit package check and mis-citation fixes

**Add-in injection.** After any edit round that opens the docx in Word (COM or UI), compare the zip
member NAMES of the output against the pre-edit baseline, not only paragraph, table and field counts.
Word may inject a web add-in (another reference manager's task pane) into an EndNote-managed manuscript:
extra `word/webextensions/*` members, several hundred KB of citation blob, plus references from
`[Content_Types].xml` AND the package-root `_rels/.rels`.
- If the member list grew, remove exactly the injected members and every reference to them (both places),
  byte-for-byte for everything else; do not touch the registry or the add-in settings.
- When rewriting a zip, copy each ZipInfo (do not pass the source's object to `writestr`) and write to a
  fresh filename; a lingering Word process can lock the previous output, so close Word first.
- Re-run the gates on the cleaned file, including that Word actually opens it, then record the new md5.

**Mis-citation fix.** When one reference number appears more than once in a paragraph, resolve each field
by its EndNote record number, not by the superscript digit: the same number can be right in one place and
wrong in another. Before declaring a claim absent from a candidate source, confirm the PDF is full text (a
one-page stub is not evidence). Re-check wording taken from a source against the source text.

**Duplicate/contradiction sweep.** After downgrading a claim in one section, grep the other sections for
the same claim stated unqualified (for example a Discussion repeating a Results claim) and align it or
replace it with the section's real job. Check the manuscript's cross-reference convention first
("described above" against "Section N"). A guard that counts net revisions can false-fail when a new edit
absorbs earlier revisions; verify by the presence of the inserted revision instead.

## Removing a live citation field as a tracked deletion

A plain text replace on a citation that is a live EndNote field leaves the field shell behind. Procedure:

1. Work from the last build that does not contain your own insertions in that span. Deleting inside your
   own `w:ins` leaves an inserted-then-deleted trace; rebuild from the earlier version and re-apply the
   other patches.
2. Word COM `Selection.Delete()` on a field can silently fail: the revision count rises but the field runs
   have no `w:del` ancestor. Verify in the XML (and in an accepted-changes copy) that the citation text is
   gone. If not, wrap the whole field (begin fldChar, instrText converted to delInstrText, result runs,
   end fldChar) in a single `w:del` at the OOXML level.
3. Match the field by record number or full author-year text, restricted to the target paragraph range.
   The same first author is often cited elsewhere, and an author-only match deletes both.
4. Any filter or anchor string used to select paragraphs must assert a nonzero match count before the
   build is finalized; a zero-match filter lets finalize run and silently drops the deletion.
5. Afterwards the reference validator reports a HIGH finding for the tracked-deleted record. That is the
   expected guard (do not run a citation refresh until the deletion is accepted or rejected); check that
   broken and empty-result field counts stay at 0.
6. Added sentence openers can push a sentence-opening-frequency check over its threshold, so rerun that
   gate after the final wording and before finalizing.
