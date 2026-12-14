# Figure design principles (apply across every route)

These recur in every route that draws non-data figures (schematics, cascades, P&ID).
Route-specific documents refer back here instead of restating them.

## Source-grounded element placement

Any diagram element that carries real-world implication beyond layout (a pump implies
capital cost, an enzyme step implies a literature or experimental claim, a cofactor arc
implies a specific regeneration mechanism) needs a stated placement rule BEFORE the first
instance is drawn, not per-figure improvisation.

1. State the rule in one sentence ("pumps only where the source text names them"; "this
   cofactor pair only where the cited mechanism uses it").
2. Ground it in a citable source (a spec, the manuscript or SI text, an existing process or
   kinetic model), not "this seems like it needs one". If asked why an element is present,
   point at the source line.
3. Apply it uniformly across every instance of the class in the same figure set.
   Inconsistent application reads as arbitrary even when each choice was reasonable, and is
   the most common source of rework in this category of figure.
4. Check the reverse direction too: does the source describe an element that is NOT in the
   diagram (or in the model it is drawn from)? Drawing a diagram forces a source re-read,
   which is a natural point to surface source-versus-model gaps.

## Text must fit inside a bounded shape

When a short label must render INSIDE a fixed-size shape without overflowing, derive the
font size from the available width instead of hardcoding it:

```python
avail_w = shape_width * 0.80   # ~10% inset margin each side
auto_fs = max(6.0, min(11.0, (avail_w / max(len(label), 1)) * 13.0))
fs = auto_fs if fontsize is None else min(fontsize, auto_fs)
```

The `13.0` multiplier and `0.80` inset are empirical (about 0.62 pt width per character in a
bold sans-serif, 1 data unit about 1 inch); recalibrate for another data-unit-to-inch scale.
Clamp both ends: a floor so text does not vanish, a ceiling so a short tag in a large shape
does not look oversized.

## Never derive the data-unit-to-inch scale from panel width

If a script sets `IN_PER_UNIT = <const> / PANEL_W`, widening the panel to fix a layout
problem silently shrinks every data unit while labels, set in absolute points, stay the same
size, so the type collides instead of the figure getting smaller. Re-flowing a layout
from stacked to side-by-side can double `PANEL_W`, halve inches per unit, and make every label overlap
although no font size was touched. Hold the scale as a constant and fit to the column
at SAVE time (choose the dpi against the tight bbox, or use `savefig_print()`). Include the
padding `bbox_inches="tight"` adds back: `get_tightbbox()` excludes it, so sizing against it
alone overshoots (about 195 mm against a 190 mm target).

## Parameterize visual weight as a ratio, not absolute pixels

A structure renderer lays the molecule out on its own canvas and the crop is then scaled to
the placed width, so an absolute stroke width does not survive the trip: bond 400 px / line
17 px and bond 800 px / line 34 px print the identical stroke. What governs the result is
line/bond; match the ratio the style specifies (ACS 1996: 0.6/14.4 = 0.042) and let the
absolute pixels fall where they may. The same trap catches unit conversion: a factor built
from `canvas_px / spec_pt` compares a drawing-canvas length with a printed-page length.
Derive from the printed result, the only place the two meet.

## A dimension defined as a remainder gets eaten silently

If an arrow length is `pitch - molecule_width - 2*gap`, every enlargement of the molecule
shortens the arrow and nothing fails. Arrows in one scheme can end up several times shorter than
the same notation in its sibling, a difference visible only when the two
are compared. Solve the pair together against the width limit, aim at a ratio
(arrow/molecule about 0.3), and check the same ratio across the set.

## Color meaning is a set property

Check it by putting every figure side by side. Blue meant one species in one figure and a
cofactor pool in another, and dozens of hexes sat outside the palette, none visible while reviewing
figures one at a time. Keep one assignment module for the set and derive tints from the
entity they belong to, so a wash cannot go stale when its entity changes.

## Verify at the printed size, not at full resolution

A 600 dpi render opened natively is about 4500 px wide and shows every label comfortably; the
same figure at its 190 mm printed width is about 1150 px. Element BALANCE only reads
correctly at the printed size: arrow weight against bond weight, label length against its
space, molecule size against type size.

```python
from PIL import Image
im = Image.open(out_png); W, H = im.size
im.resize((1150, round(H * 1150 / W)), Image.LANCZOS).save("preview_print.png")
```

A reaction scheme passed several full-resolution reviews; at printed size the molecules were
the smallest element on a page whose subject is the molecules, 1.0 pt arrows outweighed the
bond strokes they joined, and 3-4 line annotation blocks took more area than the chemistry.
Use full resolution to check collisions and printed size to check balance. Do both.

## Height is a constraint, not just width

Journal tables cap width, which is easy to read as "height is free". A figure taller than the
page text block (A4: 247 mm) cannot be placed, and scaling it to fit takes the type with it:
a three-panel composite rendered 120 x 420 mm (taller than A4 itself) needs 0.59x to fit the
text block, putting 10 pt labels at 5.9 pt, under the 7 pt floor. `savefig_print()` warns on this
(`FIG_H_MAX`, `PAGE_H_A4_TEXT_MM` in `aesthetic_helpers.py`). The fix is always a LAYOUT
change (re-flow stacked panels side by side, or split the figure), never a scale-down.
