---
name: cascade-scheme-renderer
description: "Render enzymatic cascade reaction schemes as publication PNGs: RDKit monochrome molecules plus matplotlib arrows, cofactor arcs and labels, from linear N-step cascades to multi-branch network panels. Use for reaction-pathway figures, especially cascades with cofactor regeneration. Triggers: cascade scheme, reaction scheme, pathway figure, cofactor arc, NAD+/NADH regeneration scheme"
license: MIT
metadata:
    skill-author: Lab Researcher
---

# Cascade Scheme Renderer

Needs Python with `rdkit`, `matplotlib`, `numpy` and `Pillow`. No network, no API key.

## Files

| File | Role |
|------|------|
| `scripts/cascade_renderer.py` | Core engine, import-only library |
| `scripts/example_linear_cascade.py` | Example with `linear_cascade()`; renders glucose -> G6P -> F6P (ATP/ADP) and malate -> oxaloacetate (NAD+/NADH) |
| `tests/test_cascade_renderer.py` | Tests; skip with a reason when RDKit or matplotlib is missing |

`linear_cascade()` is defined in the example script, not in `cascade_renderer`.
`from cascade_renderer import linear_cascade` raises `ImportError`: copy the function
out of the example, or call the primitives directly. Check with
`grep -n '^def ' scripts/cascade_renderer.py` before writing an import against this
document: `draw_mol`, `_draw_species`, `reaction_arrow`, `reaction_arrow_between`,
`cofactor_arc`, `add_label`, `two_step_line`, `panel`, `draw_cascade`.

Run the example: `cd scripts && python example_linear_cascade.py out/`

## cascade_renderer.py API

### Molecules

```python
draw_mol(smi: str, transparent_bg: bool = False) -> PIL.Image
```
- Canvas 1400x950 px, `fixedBondLength=70`, `bondLineWidth=6`, min/max font 34 (locked: keeps OH and =O legible at any display scale).
- Monochrome (`useBWAtomPalette`); no ACS1996Mode (it shrinks OH labels to a few pixels at display scale).
- `transparent_bg=True` for tinted panels (alpha-channel autocrop, no white box).
- Raises `ValueError` on an invalid SMILES.

```python
_draw_species(ax, spec, x, y, target_data_width=2.6, name=None, name_offset=0.8, transparent_bg=False)
```
- `spec` is a SMILES string or `("text", "$LaTeX$")` for shorthand intermediates (G6P, ATP).
- Zoom is computed so the structure fills `target_data_width` data units; it only down-scales.
- A compound name is placed below the structure, offset by the rendered image height.

### Arrows

```python
reaction_arrow(ax, x0, x1, y, reverse=False, equilibrium=False, gap=0.12)
```

| Enzyme class | EC | `equilibrium` | Cofactor direction |
|---|---|---|---|
| Isomerase, epimerase | 5.x | `True` (two harpoons) | none |
| Oxidoreductase | 1.x | `False` | NAD(P)H consumed gives NAD(P)+; NAD(P)+ consumed gives NAD(P)H |
| Kinase | 2.7 | `False` | ATP gives ADP |
| Phosphatase | 3.x | `False` | H2O gives Pi |
| Phosphorylation-dephosphorylation trap | n/a | `False` | effectively irreversible |

### Cofactor arc

```python
cofactor_arc(ax, x_left, x_right, y_base, arc_height=0.5, side="above"|"below", color="black", lw=None) -> y_label
```
- The curve itself is the arrow (`FancyArrowPatch(path=...)`), so the head lands on the curve end: the published convention.
- Drawn `x_left -> x_right`; swap the two x values to reverse the flow. Horizontal only.
- Returns the y at which to place the two cofactor labels.
- Cofactor labels use mathtext: `"NADP$^{+}$"`, never the Unicode superscript plus (it renders as a missing-glyph box in Arial).

Caveat: this function sets `ctrl_y = y_base - dy/3`, so the curve floor crosses the
reaction arrow. The convention in most published schemes is TANGENT: the arc touches the
arrow and turns back. For that shape use a quadratic Bezier whose control point sits
`d` on the far side of the line. `B(0.5) = (p0 + 2 p1 + p2) / 4`, so with
`p0.y = p2.y = y + d` and `p1.y = y - d` the vertex lands exactly on `y`.

### Other helpers

`add_label` (text with the figure font), `reaction_arrow_between` (arrow sized from the
half-widths of two neighbors), `two_step_line` (A -> B -> C on one row), `panel`,
`draw_cascade(steps, out_path, ...)` (list of step dicts with `sub`, `prod`, `enzyme`,
`cof_in`, `cof_out`, `cof_side`, `y`).

## linear_cascade() (in the example script)

```python
linear_cascade(species_list, names, enzymes, cof_pairs, title, out_path,
               reversible=None, figsize_per_step=(4.4, 4.5), arrow_len=2.4, spacing=7.2)
```
`enzymes`, `cof_pairs` and `reversible` need N-1 entries, `names` needs N; a mismatch
raises `ValueError`. `cof_pairs` entries are `(cof_in, cof_out, "above"|"below")` or `None`.
Cofactor sides by convention: NADPH/NADP+ and ATP/ADP above, NAD+/NADH below.

## Cofactor regeneration loop: the geometry

`cofactor_arc()` draws one one-way arc. A regeneration cycle is a different shape:

```
                 enzyme A              <- enzyme name OUTSIDE the loop
    --------------------------------->  (main reaction)
           .---------------.
    NADH   |               | v NAD+     <- labels in the OPEN band
           ^               |
           '---------------'
    <---------------------------------  (co-substrate, runs the other way)
                enzyme B
```

- One CLOSED loop, not two independent arcs: a regeneration cycle is two enzymes sharing one cofactor pool.
- The upper arc runs with the main reaction: it leaves the cofactor form the main enzyme consumes and its head lands in the form it produces.
- The lower arc runs against it: it leaves the form the main reaction produced and its head lands in the form the regenerating enzyme restores. Reversing this states that the cell consumes what it regenerates, and no geometric check can see that.
- Both labels sit BETWEEN the arcs, in the open band.
- Each arc is tangent to its reaction arrow, never crossing it.
- The regenerating enzyme's own co-substrate (for example formate to CO2, or O2 to H2O) is a separate parallel straight arrow, never merged into the loop.
- Enzyme names go outside the loop: above the main arrow, below the co-substrate arrow.
- Size the open band as one label row plus clearance, with the arcs taking half of what remains each. Do not size it as a fraction of the arrow-to-arrow span (the two only coincide at one scale). Keep the loop slightly wider than deep so the arcs read as joined.
- Check the arrowhead direction against a published figure of the same cascade before drawing, and crop and upscale the reference at least 3x to read the geometry off the pixels.

## Grand panel (multi-branch network) guidance

No grand-panel script ships with this skill; build one from the primitives:
- Group branches into territories with soft tinted background blocks, and snap molecules to a column x row grid with uniform size (one row band per chemical class reads well).
- A semi-transparent white `FancyBboxPatch` behind each structure lifts heteroatom label contrast off a tinted zone without a hard box.
- Run a sanity check before `savefig`: duplicate node registration, an arrow to an undefined node (raise `KeyError` naming the enzyme), orphan nodes never connected by an arrow.
- Column grids are module-level dictionaries so they stay editable.

## Chemistry checks before finalizing

- Verify each route against the literature: which cofactor the reductase uses, which isomerase sits between which pair of compounds.
- Isomerases and epimerases are drawn reversible, kinases and oxidoreductases forward unless the source shows otherwise.
- Open-chain Fischer-style structures only; no furanose or pyranose ring rendering.

## Label and notation rules for rows of reported cascades

- A cofactor arc on an equilibrium pair touches the FORWARD shaft, not the centerline of the pair. Shift the anchor by half the shaft separation toward the side the arc opens to; on the centerline it cuts the forward shaft and attaches the cofactor to the wrong direction.
- Enzyme names and compound names must not look alike: enzyme names bold, compound names regular, one convention for the whole set of figures.
- An arrow is never shorter than its enzyme name. Derive the minimum arrow length from the measured label width; when a row is at full width, let the other arrows share what is left.
- No citation beside a panel letter: a panel carries its letter only and the caption names the study.
- A step the cited study did not run is drawn in gray (gray arrow, gray enzyme name, no cofactor arc) and the caption says the study starts after it. Never draw it in the ink of the reported steps.
- Short cascades that run the same step share a column grid: stack them so shared compounds line up.
- A caption states only what the generator derives from the raw data and what the manuscript body says: check species, strain and series names.

## Known limitations

- `cofactor_arc()` is horizontal-only; an angled or vertical cascade needs a new routine.
- No regeneration-loop helper in the module; the geometry is above.
- `reaction_arrow(equilibrium=True)` draws two full-headed arrows (one per direction), not half-headed harpoons; Unicode double arrows are not supported in the Arial legend.
- `_draw_species` names can collide with the structure's own OH labels when `target_data_width` is large (the offset is derived from the rendered height, but wide structures still crowd): shrink `target_data_width` to about 2.5 and look at the render.
- Pipeline traps: a build command piped into `tail` and chained with `&& git commit` commits after a FAILED build because the pipe returns the exit code of `tail`; redirect to a log and test `$?`. A docx open in Word cannot be opened by python-docx (a permission error shows up as `PackageNotFoundError`): read a same-day copy and say which file was read.

## Environment

```bash
python -m pip install rdkit matplotlib pillow numpy   # or a conda env with rdkit
cd scripts && python example_linear_cascade.py out/
```
