### 18a-ii. Font script-slot gaps (`NameFarEast`/`NameOther`/`NameBi`) surviving a "fixed" style

Word's `Font` object carries **separate slots per script**: `Name`/`NameAscii` (Latin text),
`NameFarEast` (CJK), `NameOther` (other complex scripts), `NameBi` (bidirectional/Arabic-Hebrew).
Setting only `Font.Name`/`Font.NameAscii` on a style (e.g. "fixing" Normal/Caption/Heading 1/
Heading 2/EndNote Bibliography from a CJK default font to Arial) leaves `NameFarEast` pointing
at the old CJK font. Word silently routes certain Unicode characters — subscript/superscript
digits, smart quotes, the Unicode hyphen (U+2010) — through the FarEast slot even inside
otherwise-Latin text, so a single stray character (e.g. the "₂" in "Ca(OH)₂") renders in the
wrong font while the surrounding characters are correctly Arial. This makes the defect
**look fixed** (style inspector shows `Font.Name = "Arial"`) while individual characters still
leak — a font-fix pass that only checked `Font.Name`/`NameAscii` will falsely report success.

**Detection** — character-level scan is required; a run/paragraph-level `Font.Name` check is not
sufficient:
```python
# win32com.client — walk character-by-character, not run-by-run
for i in range(1, doc.Characters.Count + 1):
    ch = doc.Characters(i)
    f = ch.Font
    for slot_name in ('Name', 'NameFarEast', 'NameOther', 'NameBi'):
        slot_font = getattr(f, slot_name)
        if slot_font and slot_font != 'Arial':
            flag(i, f"{slot_name}={slot_font}")
```
Also audit every style actually in use (`doc.Styles`) for all four slots, not just `Name`:
```python
for style in doc.Styles:
    for slot_name in ('NameAscii', 'NameFarEast', 'NameOther', 'NameBi'):
        val = getattr(style.Font, slot_name)
        if val and val != 'Arial':
            flag(style.NameLocal, f"{slot_name}={val}")
```

**Fix, in order**:
1. Set all four slots (`NameAscii`, `NameFarEast`, `NameOther`, `NameBi`) — not just `Name` — to
   the target font on every style actually applied in the document (check styles beyond Normal:
   Caption, Heading 1/2, EndNote Bibliography, Keywords, etc. each have independent font
   inheritance and any one can retain a stale CJK/Math font, e.g. a Keywords style whose
   `NameFarEast` is still a stale CJK font).
2. For characters already carrying **direct (run-level) formatting** that overrides the style —
   style-level fix alone will not reach these — force all four slots plus `Font.Name` on the
   specific `Range` via direct assignment.
3. Re-run the character-level scan (step above) and require zero remaining non-target-font
   characters before considering the pass complete.

**Note on autocorrect-substituted math font**: a related but distinct cause is Word's
autocorrect silently swapping certain characters (Unicode hyphen U+2010, superscript ⁺) into
`Cambria Math` regardless of style settings — this is not a `NameFarEast` inheritance problem
and needs the same character-level force-fix, but does not need a style-level correction (there
is no "Math" style to fix; it's autocorrect-driven direct formatting).

### 18a-iii. Page-break duplication after paragraph-mark leakage

A direct consequence of 18a-i: when a `PageBreakBefore=True` mark-level attribute leaks onto a
paragraph immediately adjacent to another paragraph that *also* has `PageBreakBefore=True` (or
an inserted `\x0c` form-feed break character), the two breaks stack and produce one blank page.

**Detection**: walk consecutive paragraphs' `PageBreakBefore` alongside the document's printed
page numbers (`Range.Information(wdActiveEndPageNumber)`); a jump of more than 1 page between
adjacent paragraph indices with no intervening large table/figure is the signature. Do not
detect by counting `\x0c` occurrences alone — a leaked `PageBreakBefore` attribute produces the
same symptom without an explicit break character.

**Fix**: identify which of the two (or more) stacked page-break sources is legitimate (usually
the pre-existing one tied to a real section/figure boundary) and clear `PageBreakBefore` on the
other — do not delete the form-feed character if it is the intentional pre-existing break.

### 18a-iii. A documented formatting rule is not a gate — prove it on a defective file

After adding a rule for a formatting defect (caption body text bold, whitespace trailing inside an italic run, East-Asian font hint, etc.), do not report it as covered until it has been run against an older document version that is known to contain the defect and has been seen to exit non-zero.

- Run the full routine post-edit gate set on that defective version and record, per defect, which gate caught it. A defect with no catching gate is a gap, so wire a real check.
- Check scope: caption checkers often inspect only the label paragraph (the one starting with the figure/table number) and never the continuation paragraphs of the same caption. Confirm the check covers every paragraph of the caption.
- Italic-token checks usually detect only tokens that lost italics; they do not see trailing or leading whitespace inside an italic run. Add a separate whitespace-in-italic-run check.
- If an existing check function already targets the defect but did not fire, read why (paragraph selection, style-inherited bold, run-property resolution) before writing a duplicate.
- For format-only edits also compare the body-text hash against the parent version under both accept-all and reject-all; equality shows no characters moved.
