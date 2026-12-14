# Visual AI-tell catalog

Every entry: what it looks like, how to detect it (tool and rule, or "manual"), and the fix. "Tool"
entries are checked by the `publication-figures` scripts (reused here, never duplicated); "manual"
entries have no script and must be caught by looking at the picture. The sources are the rule set of
`figure_ai_tell_audit.py` plus published guidance: Rougier et al. 2014 (Ten Simple Rules for Better
Figures, PLOS Comput Biol 10(9):e1003833), Wilke's *Fundamentals of Data Visualization* and Tufte's
data-ink and chartjunk arguments. Claims about "AI slop" fingerprints in UI design (large
border-radius, purple-cyan gradients, glassmorphism) come from design blogs: real and widely
repeated observations, but not peer reviewed, and mostly about dashboard and card UI rather than
scientific figures. Apply judgment; do not cite them as if they were.

## 1. Tool-covered tells (run the script, do not eyeball these)

| Tell | Detect | Fix |
|---|---|---|
| Untouched default categorical palette (tab10, seaborn deep/muted/pastel) | `figure_ai_tell_audit.py` rule `default_palette` (CIEDE2000 below 6 against 2+ entries of one known default set) | Switch to Okabe-Ito (8 colorblind-safe hues) or the project's own series-color table |
| Pastel-tinted canvas or card background (`#f5f8fc` style) | rule `tinted_background` | Pure white canvas; if a tint is load-bearing (a brand color), state why |
| Smooth gradient fill | rule `gradient` | Flat fill; a gradient carries no data and is decoration |
| Excess whitespace, tiny hero in a big frame | rule `whitespace` (content fills under 70% of the canvas) | Crop margins; `bbox_inches="tight"` |
| Pastel overload (most chromatic colors high lightness, low chroma) | rule `pastel_overload` | Fewer, more saturated categorical colors; reserve pastel for a genuine background layer |
| Colorblind collision (two hues collapse under simulated deuteranopia) | rule `cvd_collision` | Re-pick from Okabe-Ito, or add a second channel (marker shape, line style) |
| Duplicated panel (panel A drawn twice) | rule `duplicate_panels` (`--grid RxC`, perceptual hash on content-cropped cells) | Re-render the correct source panel; verify by opening the actual image, not just checking that the script ran |
| Text overlapping other text (tick label and panel letter, legend and axis label) | `figure_ai_tell_audit.py --render`, `check_text_overlaps` | Reposition, shrink or re-flow; never shrink the font below the 7 pt floor |
| A label sitting on top of the data it annotates (legend over a busy line region, an annotation leader crossing contour lines, donut-center text touching the ring) | `check_text_graphics_overlaps`: text box against plotted lines, patches, scatter and contours, with `--render` | Move the label to genuinely empty space (measured, not eyeballed); shrink in-hole text before widening the hole |
| An inline contour or data label clipped at the axes edge | `check_text_clipping`: the text has a real clip region and its box is not fully inside its axes | Re-place the label at a candidate position inside an interior margin; never let it hug the boundary |
| Hand-tuned spacing (a position "reached by rendering and looking") | `magic_number_lint.py`: flags a literal whose own comment admits it, a revision trail, or a bare offset on a measured quantity | Derive the number, or write down why it cannot be derived |
| Legend drawn outside the theme helper, hard-coded hex or font size, descriptive `set_title`, missing layout manager | `figure_lint.py` | Route through the theme helpers (see `publication-figures`) |

If a tool named here is missing from your copy of `publication-figures`, run the checks that exist
and do the rest by eye using sections 2 and 3.

## 2. Composition tells (no script sees these: read the picture)

These are set-level or gestalt judgments a per-pixel or per-line audit cannot make. Look at the
rendered image, or the whole set side by side, not the code.

- **Every result rendered in the same chart type.** Five results, five bar charts, even when a
  donut, a small-multiples grid or a slope chart would carry the message better. This is the most
  common tell in a deliverable set (`figure_advisor.py` and Job B exist to break this habit).
- **Identical card grids.** Every result's thumbnail or detail page uses the same box grid with the
  same corner radius and shadow, so five different results are indistinguishable at a glance except
  for the swapped-in numbers.
- **Titles baked inside panels.** A chart with its own `ax.set_title("Product titer over time")`
  inside the plot area, instead of the caption or figure title carrying that information. This
  generalizes the manuscript rule to any visual output.
- **Decorative icons or emoji stapled onto a data result.** A flask emoji or a generic "AI" badge
  next to a real chart signals "template", because the icon carries no information the data does
  not already carry.
- **Over-annotation.** Every data point gets its own callout or value label. Wilke and Rougier et
  al. (rule 9, minimize visual noise) both name this: label the point that matters, not every point.
- **Uniform 16:9 hero crop with tiny content.** A marketing-thumbnail convention (wide empty canvas,
  small centered content) applied to a scientific result where the chart should fill the frame.
  Overlaps with the `whitespace` rule but is worth naming because it is often a deliberate template
  choice, not a rendering accident.
- **One accent color for everything** (every heading, highlight, button and data series in the same
  hue), a hallmark of one default theme color swapped in. Blog-level sourcing, but a consistent
  enough observation to flag.
- **Dashboard look on a scientific result.** KPI tiles, sparkline strips and card-metric layouts
  borrowed from SaaS dashboards, applied to a wet-lab or computational result where the audience
  expects a data figure.
- **Pastel illustrated mechanism style.** Rounded boxes, soft fills and stock icons around a
  schematic. In a survey of published figures this style was the most template-like and its share
  rose year by year (`figure_style_survey.md`); color statistics alone catch under a fifth of it, so
  judge it by looking.

## 3. Known false positives: do not flag these

See `SKILL.md`, "Known false-positive shapes", for the full list and reasoning: single-hue
sequential or diverging colormaps, PyMOL/ChimeraX/VMD molecular renders, an intentionally unpolished
raw-instrument crop used as evidence, and empty or non-image inputs. A finding against one of these
is a tool regression to report, not a real tell to fix.
