### 7c. Citation-order diagnosis — heading-guided, "missing ref" ≠ "wrong order" [`manuscript_ref_order.py`]

A "figure/table cited out of numeric order" flag is NOT automatically a caption-move job. Before
touching anything, diagnose the CAUSE against the heading outline (headings encode the paper's
intended logical order). Run it as
`python skills/manuscript-pipeline/scripts/manuscript_ref_order.py <docx>`. Read its verdict:
- **AUDIT UNRELIABLE (draft lines)** — the manuscript still has `[INSERTED]`/`[DRAFT]`/data-pending
  caption text in the body. Fix the draft state FIRST; the order check is meaningless until then.
- **PHANTOM CITATION** (cited number with no caption) — leftover draft text or a numbering typo, not
  an ordering problem. Delete/renumber, don't move captions.
- **NEVER REFERENCED** — the item has zero body citation. The fix is to ADD a reference in the section
  that discusses its topic (author judgment on the exact sentence), NOT to move the caption.
- **MISMATCH with `[cross-section ...]` note** — the out-of-order first-cites live in different major
  sections (e.g. a Table forward-referenced in Methods §2.x vs first Results use in §3.x). This is a
  Methods forward-reference, usually legitimate — NOT a Results ordering defect. Verify before acting.
- **MISMATCH, same section, no note** — a genuine within-section ordering anomaly; reordering the
  narrative or the caption is plausible (still an author call — read the section).
- **SUPPLEMENTARY REFS EXCLUDED: N** — SI cross-refs (`Fig. S7`) are out of scope; an "OK" verdict does
  NOT certify SI citation integrity. Check those separately.
🔴 **"Never cited in body text" is a PER-DOCUMENT verdict, and for an SI item it is usually a
cross-document false positive.** `figure_caption_check.py` C2 and `manuscript_ref_order.py` each
scan ONE file, and `manuscript_ref_order.py` prints `SUPPLEMENTARY REFS EXCLUDED: N` to say so.
An SI figure or table cited from the MAIN text is correctly cited; adding a second, SI-internal
citation restates a claim away from its evidence. C2 can report several items as never cited
while most of them are cited in the Main text: often only one (a parameter table) is cited in neither
document and is the only real gap. So before adding any citation, grep the OTHER document for
the label, with the number followed by a non-digit (`Fig\. S1` is a prefix of `Fig. S10`), and
exclude the SI's own table of contents and the item's caption paragraph from the hit list.
🔴 Then **classify each surviving hit as body prose or caption**: C2's wording is "never cited in
*body text*", and a reference that lives only inside a figure caption or a table cell does not
satisfy it. Typically most flagged items turn out to be cited in Main-text prose (verify sentence by sentence,
not by a paragraph-level regex hit); a few are cited nowhere; and an item that is referenced only from
a figure caption or a table cell is reachable but not a prose citation, so it is an author call
rather than a defect.
Two traps while checking this: a paragraph-level hit does not tell you which sentence carries
the label, and splitting sentences on `(?<=[.!?])\s+` breaks `Fig. S14` at `Fig. ` so the
picked "sentence" can be a fragment that does not contain the label at all. Running the Main-document tool on an SI also reports
the Main's own floats as PHANTOM CITATIONS (`Figure 1`, `Table 1`), for the same reason.

Rule of thumb (from audits of several manuscripts): most "order" flags are missing references or draft
artifacts, not captions in the wrong place. Insert the reference; move a caption only when the tool
shows a same-section, non-phantom, non-draft mismatch AND the section text confirms it.
