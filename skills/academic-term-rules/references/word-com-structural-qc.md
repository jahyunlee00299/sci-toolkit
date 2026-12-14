## 18a. Word COM Structural QC — Paragraph-Move Formatting Leakage, Font Script-Slot Gaps, Page-Break Duplication [Auto-detectable]

Seen when moving a figure caption between sections with Word COM
(`win32com.client`). Three distinct defect classes can surface from ONE root cause — cutting a
`Range` block whose insertion point turned out to be mid-sentence — and none of them are caught
by any text-level QC pass (§1–17 above), because the text content itself is untouched; only
paragraph-level and character-level formatting attributes are corrupted.

### 18a-i. Paragraph-mark formatting leakage after cut/paste

When a `Range` block (figure + caption + spacer paragraph) is cut from one location and pasted
into another, the **paragraph mark** at the cut boundary carries its own formatting
(`Alignment`, `PageBreakBefore`, spacing) independent of the run-level text formatting. If the
paste point is mid-sentence rather than a clean paragraph boundary, Word can split the sentence
into two paragraphs and misattribute the *donor* paragraph's mark-level formatting (e.g. a
Center-aligned, `PageBreakBefore=True` figure-placeholder paragraph) to the *wrong* half of the
split.

**Symptom**: a body-prose paragraph is unexpectedly Center-aligned (or otherwise carries
figure/scheme-placeholder formatting) with no reason for it in the visible text.

**Detection** — scan every text-bearing (non-empty, non-InlineShape-only) paragraph in the
document body:
```python
# win32com.client — flag any real prose paragraph that isn't Justify/Left
for i, para in enumerate(doc.Paragraphs):
    text = para.Range.Text.strip()
    if not text or text in ('\r', '\x0c') or para.Range.InlineShapes.Count > 0:
        continue  # figure/scheme placeholder paragraphs are legitimately Center
    align = para.Range.ParagraphFormat.Alignment
    if align not in (wdAlignParagraphJustify, wdAlignParagraphLeft):
        flag(i, f"prose paragraph with Alignment={align}")
```
Cross-check: a body-prose paragraph carrying `PageBreakBefore=True` with no section-heading or
Table/Figure-caption justification nearby is the same signature.

**Fix**: reset `ParagraphFormat.Alignment` and `PageBreakBefore` to match the surrounding
document's standard body-paragraph formatting (read a known-clean neighbor paragraph as the
template, don't hardcode a value) — then verify the sentence reads as ONE unbroken paragraph
across the (former) split point; a cut/paste that split a sentence usually still needs the two
halves rejoined into one paragraph, not just the alignment fixed.

**Prevention**: before any `Range` cut/paste that moves a figure/caption/scheme block, confirm
the exact cut boundaries land on paragraph marks, not mid-sentence — print the 30 characters
immediately before the start and after the end of the cut range and confirm each is a clean
sentence/paragraph boundary, not inside running prose.

### 18a-ii. Font script-slot gaps (`NameFarEast`/`NameOther`/`NameBi`) surviving a "fixed" style

18a-ii font script-slot gaps (`NameFarEast`/`NameOther`/`NameBi`) surviving a fixed style, and 18a-iii page-break duplication after paragraph-mark leakage: check character-by-character, and clear only the duplicate page-break source. Details: references/word-com-qc-details.md

---
