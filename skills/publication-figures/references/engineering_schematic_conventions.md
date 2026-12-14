# Hand-drawn engineering schematic conventions (P&ID / PFD / ISA-5.1)

**Scope**: matplotlib-patch-based process flow diagrams and piping &
instrumentation diagrams using real ISA-5.1 / ASME Y14.13 equipment symbols
(vessel silhouettes, pumps, valves, instrument bubbles) — NOT the AI-generated
schematic route (Route 1, Nano Banana 2), NOT `scheme_render.py`'s RDKit
cofactor-cycle reaction schemes (which draw curves by direct ellipse-arc
coordinate math, not matplotlib `connectionstyle`, so the arc3/hop conventions
below don't apply there), and NOT `figure_aesthetics_rules.md`'s matplotlib
data-plot rules (bars/scatter/legends). The two general principles this doc
draws on (source-grounded placement, text-in-shape auto-sizing) are stated
once in `SKILL.md` (General principles) since they apply beyond P&ID work; this file covers
what's specific to hand-drawn equipment-symbol diagrams (this skill ships no
equipment-symbol library; the snippets below are the pattern to copy).

## 1. matplotlib `arc3` control point is NOT at the naive perpendicular
   offset from the chord midpoint

If you need to place something (a valve, a label) AT a point along a curve
drawn with `FancyArrowPatch(..., connectionstyle=f'arc3,rad={rad}')`, do not
derive the quadratic-Bezier control point analytically from `rad` and the
chord — matplotlib's internal Path3 construction does not match the
"perpendicular offset from the midpoint, magnitude = rad * chord_length"
formula most people assume, and it undershoots badly at rad ~0.35-0.45.

Instead, ask matplotlib directly with a scratch patch:

```python
def point_on_arc3(ax, src, dst, rad, t=0.5, shrinkA=2, shrinkB=2):
    """Point at parameter t (0=src, 1=dst) along the ACTUAL rendered curve
    of connectionstyle='arc3,rad=...' — read from matplotlib's own
    quadratic-Bezier path, not re-derived analytically."""
    scratch = FancyArrowPatch(src, dst, arrowstyle='-', mutation_scale=1,
                              connectionstyle=f'arc3,rad={rad}',
                              shrinkA=shrinkA, shrinkB=shrinkB)
    ax.add_patch(scratch)
    ax.figure.canvas.draw()
    (x0, y0), (cx, cy), (x1, y1) = scratch.get_path().vertices
    scratch.remove()
    bx = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x1
    by = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y1
    return (bx, by)
```

Key facts: for `arrowstyle='-'`, `get_path().vertices` returns exactly 3
points (start, control point, end) — that's the real control point to
evaluate the quadratic Bezier against. Use the SAME `shrinkA`/`shrinkB` as
the actual arrow you're matching, since shrink changes where src/dst
effectively sit. Requires `ax.figure.canvas.draw()` before reading the path
(layout isn't finalized until draw). Keep this logic in one helper
and call it for every curved connector.

## 2. Crossing, non-connected lines: draw a hop, never let them just overlap

Standard P&ID convention (ASME Y14.13 / ISA-5.1) for a line that crosses
another line it does NOT connect to: put a small semicircular "hop" bump in
one line at the crossing point (no junction dot at a true crossing —
junction dots are reserved for actual tees/connections). Two lines that
simply cross without a hop or a dot are visually ambiguous.

```python
def line_with_hop(ax, x, y0, y1, hop_y, color, lw, hop_r=0.14):
    """Vertical line from y0 to y1 with a small semicircular hop at hop_y."""
    lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
    ax.add_line(Line2D([x, x], [lo, hop_y - hop_r], color=color, lw=lw))
    thetas = np.linspace(np.pi / 2, -np.pi / 2, 24)
    xs = x - hop_r * np.cos(thetas)
    ys = hop_y + hop_r * np.sin(thetas)
    ax.add_line(Line2D(xs, ys, color=color, lw=lw))
    ax.add_line(Line2D([x, x], [hop_y + hop_r, hi], color=color, lw=lw))
```

Only vertical-line-crossing-horizontal is implemented above; generalize the
hop axis if you need horizontal-crossing-vertical.

## 3. Text-in-circle auto-sizing (P&ID application)

The general chord-width auto-sizing formula lives in SKILL.md's "Text must
fit inside a bounded shape" section — apply it here for pump tags and
instrument-bubble tags specifically:

```python
avail_w = 2 * r * 0.80   # ~10% inset margin each side
auto_fs = max(6.0, min(11.0, (avail_w / max(len(label), 1)) * 13.0))
fs = auto_fs if fontsize is None else min(fontsize, auto_fs)
```

The `13.0` multiplier and `0.80` inset are empirical (assumes ~0.62 pt
width/char in a bold sans-serif, 1 data unit ≈ 1 inch) — recalibrate if your
figure uses a very different data-unit-to-inch scale. Put the formula in one helper
and have every symbol (pump tag, instrument bubble) call it, so the copies
cannot drift apart.

## 4. Source-grounded equipment-placement (P&ID application)

The general principle lives in SKILL.md's "Equipment-placement principle"
section. Applied to P&ID/PFD work specifically: a pump implies capital cost,
a valve implies a maintenance isolation point, an instrument bubble implies
a control loop — none of these are cosmetic. Before drawing the first
instance of any of these, state the rule in one sentence
("pumps only where the source text explicitly names them", "valves at every
block-to-block boundary, no exceptions") and cite the source line (spec, SI
text, an existing process model) it's grounded in. Apply uniformly across
every instance in the same class — inconsistent application is the most
common source of rework in this figure category.

## When NOT to use this doc

- Abstract block-flow diagrams (rectangles + arrows, no real equipment
  symbols) → `scripts/pfd_render.py` in this skill is adequate; you don't
  need ISA vessel primitives.
- Reaction/cascade schemes with cofactor cycling → `scripts/scheme_render.py`
  + `references/arrow_patterns.md`. Note: `scheme_render.py`'s cofactor-cycle
  arcs are drawn via direct ellipse-coordinate math (`draw_cofactor_cycle`'s
  `half_ellipse()`), not `connectionstyle='arc3,...'` — §1 above does not
  apply there, but §3's text-in-shape auto-sizing principle (SKILL.md) does
  if a scheme's compound/enzyme labels risk overflowing their box.
- Any figure whose content is data (bars, scatter, lines, error bars) →
  `references/figure_aesthetics_rules.md`.
