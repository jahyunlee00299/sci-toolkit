# Form repertoire: message to chart or layout form

`figure_advisor.py`'s `chart` mode ranks 8 forms (bar, grouped bar, line, scatter, donut, stacked
bar, contour/3D, box/violin) from a data profile. That ranking is the source of truth for what it
covers; this table is additive: forms the advisor does not rank, organized by the message a figure
needs to carry rather than by data shape alone. Use both: run the advisor first, then check whether
this table has a better fit for the same message before defaulting to the advisor's top pick.

One figure can carry two messages at once (a time course that is also a cross-condition
comparison): consult both rows and pick the form that serves the primary one without fighting the
second.

| Message | Advisor's covered forms | Additional forms (this table) | Notes |
|---|---|---|---|
| **Compare** (a few discrete values or groups) | bar, grouped bar | dot or lollipop plot, dumbbell (paired before/after per group) | Dot plots beat bars when the baseline is not meaningfully zero: a bar's implicit "area from zero" claim misleads for a ratio or an index. Use a dumbbell for exactly two conditions per category (a grouped bar spends redundant ink from the baseline to each value). |
| **Trend** (ordered x, one or few series) | line | small multiples (many series, one trend each) | Lines crowd past about 6 series (the advisor flags this); small multiples trade one crowded panel for several legible ones, same message, no legend decoding. |
| **Distribution** (spread within or across groups) | box/violin | ridgeline (several ordered distributions, for example across a swept parameter), beeswarm or strip with a summary overlay (small n, every point visible) | A violin needs enough n to justify a density estimate; a beeswarm is the honest choice at n below about 15, where a violin would smooth noise into a shape. |
| **Relationship** (two continuous variables) | scatter | none | The advisor covers this well; add a fit line only if a model is justified. |
| **Composition** (parts of a whole) | donut, stacked bar | waterfall or bridge (a total built by sequential additive and subtractive steps, such as a cost breakdown from one base case to another) | Donut and stacked bar show a static composition; a waterfall shows how you get from one total to another through named increments, a different message even with the same numbers. |
| **Ranking** (ordered list, often many items) | bar (the advisor suggests horizontal bars or a dot plot above 8 groups) | sorted dot or lollipop plot, annotated table (when exact numbers matter more than shape) | A sorted dot plot reads a ranking faster than bars past 8-10 items: position along one axis, no bar areas to compare. |
| **Uncertainty** (how sure are we) | line or scatter with error bars | diverging heatmap with a symmetric norm centered on zero for a signed grid, a shaded percentile band (for example P10-P90) | Never let a diverging colormap's zero drift from the data's actual center. |
| **Spatial or 2D-response structure** | contour/3D (response surface) | none | Prefer a 2D filled contour to 3D for print readability. |
| **Workflow or evidence that it ran** | none (not a data-shape question) | annotated flowchart or diagram (see `markdown-mermaid-writing`), before/after paired image, **raw-output crop** (a gel scan, a chromatogram screenshot, an instrument log, used as evidence, not redrawn) | The raw-output crop is the one form here that should look unpolished; see the false-positive carve-out in `SKILL.md`. Do not clean it up into a redrawn chart; the point is that it is the real output. |

## Picking, not just listing

For each figure, name 2-4 candidates from the table and the advisor, then state:

- **Fastest to read at a glance**: which form needs the least caption text to land the point.
- **What it preserves versus summarizes**: a beeswarm keeps every point; a box plot summarizes them
  away.
- **Audience fit**: a reader scanning thumbnails wants the fastest possible read; a journal reviewer
  wants to see the raw distribution, because that is what they are asked to trust.

Then pick one and say why the others lost. That sentence turns "I considered options" into an
auditable decision.
