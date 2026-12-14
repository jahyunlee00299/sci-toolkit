# Measured traps (journal-reformat)

Failure modes that occur when a manuscript moves between two journals of one publisher, stated as rules.

- **A style file named after the journal can be another journal's style.** A copy named after the target
  journal was a copy of another publisher's style and rendered superscript numbers and the wrong author format.
  `endnote_style.py` refuses a `.ens` whose metadata does not name the profile's journal.
- **Truncated field data prints `!!! INVALID CITATION !!!`.** An `ADDIN EN.CITE.DATA` field whose stored
  record data is one byte is unreadable although the library record is fine. The visible result still holds
  the `{Author, Year #N}` marker; `cwyw_update.py` unlinks such a field before the macro and CWYW rebuilds it.
  `compliance_check` C19 counts them; `field_repair.py` is the file-level equivalent for a machine without Word.
- **The bibliography font is in `EN.Layout`.** A non-English-locale EndNote can write a CJK UI font there;
  `endnote_style.py set` writes the document's default Latin font unless `--keep-font`.
- **Count each citation field once.** Long fields carry the same `<Cite>` XML in the instruction and in
  `fldData`; counting both double-counts multi-citations.
- **CWYW can point a well-formed field at the wrong record.** `invariant_diff` compares the record-number
  sequence of every paragraph with the source, so a shift fails even when no `INVALID CITATION` appears.
- **A rendered citation is not author text.** In a numbered style a narrative marker prints `Author et al. [12]`
  inside the field while the source shows only the marker; the invariant reads each `EN.CITE` field result as
  one token. A numbered narrative field needs no year check; the author check stays.
- **Accented first capitals** (`(Élan et al., 2001)`) must be masked like any other author-year citation.
- **Dead citations pass a text invariant.** Typed text that lost its field reads as plain content on both
  sides. Two signs: compliance C14 counts an author-year left after CWYW (also the typed narrative form
  `Author et al. (2025)`), and the cited-record census is smaller than the source's bibliography. Repair in a
  scratch copy with a `{Author, Year #N}` marker.
- **Heading spelling.** American `Acknowledgments` must match the profile's `Acknowledgements` or the block is
  absorbed into the one before it and never moved; `jr_common.canon_heading` maps the variants.
- **Raised citations.** A style may set the superscript bit on `[n]` so every citation prints raised; check
  C14b fails a raised `[n]` when the profile says `in_line`. `cej_ens_edits.json` `bit_clears` (guarded by the
  expected node count, idempotent) and a `text_replacements` rule fix it (en dash in ranges, ` et al.`
  without a comma).
- **SI references page.** Dropping the typed list leaves the heading (`pageBreakBefore` + `keepNext`) as the
  last paragraph and CWYW's paragraphs inherit it: the heading alone on a page and a blank last page.
  `si_apply.list_removals` keeps the first entry as an empty host paragraph without those two settings.
- **The SI heading `S<n>. Supplementary References` can also appear as a table-of-contents line:** the cut is
  the LAST such heading.
- **Save-before-bibliography.** A CWYW save that beats the bibliography leaves citations and no list, which a
  reference-cutting invariant cannot see. The guarded script waits for the EN.REFLIST field and a stable
  field count, re-reads the saved file (exit 5 if absent); the SI invariant counts numbered entries against
  distinct cited records.
- **Word dialogs.** A fresh Word session may ask "open this document anyway?" about an earlier crashed file;
  the hidden dialog makes every COM call fail with "call was rejected". Answer No. A Word started by
  `os.startfile` can race with another Word closing; attach fails, re-run.
- **Data, not style.** A record that stores an e-locator in Pages prints a mangled range; species names in
  reference titles are plain where the library title has no markup; a record whose author and publisher are
  the same organization prints it twice; access dates print as stored.
