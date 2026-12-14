---
name: publication-figures
description: Entry point for scientific figures - AI-generated schematics, lab routine plots (HPLC/kinetic/BO), publication multi-panel figures with significance annotations, matplotlib styling, chart-type advice, and the figure_lint / caption lint gates. Use for any figure destined for a paper or presentation. For general-purpose photos/artwork use generate-image; for structural/flow diagrams in documents use markdown-mermaid-writing.
---

# Publication Figures — Meta-Skill

One skill covering what used to be four: AI-generated schematics, publication
multi-panel layout, low-level matplotlib control, and lab routine plots
(see **Replaces** at the bottom).

## Trigger

Use when:
- Creating any figure for a manuscript, poster, or presentation
- Generating scientific diagrams or pathway schematics
- Plotting lab data (HPLC, kinetic, BO results)
- Customizing plot aesthetics for journal submission

## Routing

```
Figure request
 ├── "Which chart should I use?" / data in hand, no chart in mind
 │    └── scripts/figure_advisor.py chart (ranking SSOT; flag values are exact)
 ├── Enzymatic cascade / reaction scheme
 │    └── scripts/scheme_render.py — arrows, cofactor arcs, labels
 ├── Process flow diagram / P&ID with real equipment symbols (pumps, valves, ISA-5.1)
 │    └── references/engineering_schematic_conventions.md + matplotlib patches
 │        (NOT the AI route below: it cannot produce ISA-accurate symbols)
 ├── Pathway / mechanism diagram → [Route 1] AI schematic generation
 ├── HPLC / kinetic / BO data → [Route 2] plot with the style tokens below
 ├── Multi-panel stats figure → [Route 3] publication layout
 ├── Fine-grained control → [Route 4] low-level matplotlib customization
 ├── Rebuild existing figure from rawdata → [Route 5] reconstruction + verification
 ├── The model recomputed, so figure/caption values must follow (SSOT rebind)
 │    └── NOT a redraw: re-read the SSOT, re-interpolate every caption and on-figure
 │        number, re-emit the caption sidecar (see "No hand-typed number" in
 │        references/figure_aesthetics_rules.md)
 └── Architecture / flowchart / timeline / swimlane / ER / quadrant
     (editorial HTML+SVG, presentation/report quality) → [markdown-mermaid-writing or journal-ppt]
```

---

## Before the first render: restate the spec

Figures get rendered from a misread request more often than from a bad script (a rule
question answered by editing the figure, a scheme drawn differently from the user's sketch);
each costs a full render-look-fix loop. Before any render, write ONE line and compare it
with the request and with any reference image:

```bash
python scripts/figure_spec.py intent=do orientation=landscape panels="a:yield bar, b:titer bar" \
    align="letters top-left, flush with the axes frame" place="legend inside b, bottom-right" \
    ref=<user image or sketch> ref_seen="<what the image shows>"
```

- `intent=ask` means the user asked a question or a rule: answer in words, do not render or
  edit. When unsure which, it is `ask`. `intent=do` is an instruction.
- `orientation`, `panels`, `align`, `place` are required (exit 1 if missing, 2 on unusable input).
- A reference image must be opened first; `ref_seen` records what it shows and the script
  checks the file exists. Where the spec and the image disagree, the image wins.
- Paste the printed `SPEC:` line into the reply first.

## General principles (all routes)

`references/figure_design_principles.md` holds the rules that recur in every route that
draws non-data figures. The short form:
- Any element with real-world implication (pump, enzyme step, cofactor arc) needs a
  stated, sourced, uniformly applied placement rule BEFORE the first instance is drawn.
- Text inside a bounded shape derives its font size from the shape width, with a floor and
  a ceiling.
- Never derive the data-unit-to-inch scale from panel width; fit to the column at save time.
- Set visual weight as a ratio (line/bond), not absolute pixels; a dimension defined as a
  remainder gets eaten silently; color meaning is a property of the whole set.
- Verify at the PRINTED size for balance (full resolution is only for collisions), and treat
  page height as a constraint as well as width.

---

## Identifying a figure file (applies to every route)

**A render's filename is not evidence of which figure it is.** Map a file to a manuscript
slot by its caption sidecar (`<stem>.caption.txt`, line 1 names the figure) or by opening the
picture, never by the name: filenames record which script emitted the file and stop tracking
the manuscript once figures are reordered. Failure mode: a file whose name suggests one figure carries a sidecar caption for another; mapping by filename overwrites the correct slot. Byte-identity and aspect-ratio checks PASS while the wrong picture
sits in the slot, so one verification check must open the image and read the caption it
landed under (more in `references/figure_pass_lessons.md` §B-C).

---

## Route 1 — Scientific Schematics (AI-Generated)

For: experimental setups, metabolic pathways, protein mechanisms, workflow diagrams

1. Generate with **Nano Banana 2** image model
2. Auto-review with **Gemini** for scientific accuracy
3. Iterate if quality score < threshold (max 3 rounds)
4. Output: PNG at 600 DPI (see Resolution under Route 3)

**Prompt template:**
```
Scientific schematic of [topic]. Publication quality, white background,
labeled components, clear arrows indicating [process flow].
Style: clean vector-like illustration.
```

---

## Route 2 — Lab Routine Plots

### HPLC Chromatogram
```python
fig, ax = plt.subplots(figsize=(8, 4))
ax.plot(time, absorbance, 'k-', linewidth=1)
ax.fill_between(time, absorbance, alpha=0.1)
# Peak annotation with retention times
```

### Kinetic Progress Curves
```python
# Multi-condition overlay with SEM shading
for condition, df in data.items():
    ax.plot(df['time'], df['mean'], label=condition)
    ax.fill_between(df['time'], df['mean']-df['sem'], df['mean']+df['sem'], alpha=0.2)
```

### Bayesian Optimization Results
- Objective function surface (contour/3D)
- Acquisition function overlay
- Observed points with best highlighted

---

## Route 3 — Publication Multi-Panel Figures

Standards:
- Colorblind-safe palette (default: Okabe-Ito; `tab10` only if a journal demands it)
- Font: Arial or Helvetica, min 8pt axis labels; **uniform sizes across the whole figure set** (don't hardcode a smaller size for one panel's labels)
- Resolution: **vector (PDF/SVG) is the submission answer**; raster PNG is for gallery and review. When raster is unavoidable use **600 dpi**: Elsevier asks 1000 dpi line art / 500 combination / 300 halftone, and lines + text is line-art/combination. Set it once in the theme (`rcParams["savefig.dpi"]`) instead of a `dpi=` literal at every `savefig`.
- Panel labels: `(a) (b) (c)` via `panel_label`, or bare `a b c` flush with the left edge of each panel's y-axis label via `panel_labels_at_ylabel(fig, [(ax_a, "a"), ...])` (call once, after all drawing). **Normal weight by default, not bold**; bold only when a specific journal requires it. No graph title / suptitle.
- **No legend title** (e.g. "Temperature"); legend in a corner (never center), `frameon=False`; if corners are crowded, raise the y-limit and place upper-right (don't move outside the axes).
  - Legend frame fully off (no `facecolor='white'` patch either); donut/pie charts may put the legend outside to the right; remove an entity from the legend when an annotation or sibling panel already labels it. Details in `figure_aesthetics_rules.md`.
- **Error bars in the series color, not black**; for bar charts, upward error only.
- **Bars: no outline** (`edgecolor='none'`).
- Significance bars: `*P<0.05`, `**P<0.01`, `***P<0.001`, spaced so they don't collide with data, error bars, or each other.
- **Significance text is italic**: `ns` / `P` / `n` etc. are *italic* (operators, digits, `*` roman). Never a plain `ax.text(x,y,'ns')` (renders upright) — use `stat_annot(ax, x, y, 'ns')`.
- **Measurement conditions** ("8 g DCW/L") belong in the caption or an `xlabel`/cleared corner — not floating in the data area where a tight bbox can clip them.
- **Caption: no experimental result**: setup and measured quantities only ("[Entity] [measurement] as a function of [variable]. [Conditions]. Error bars, SEM/SD, n=N."); result clauses belong in the Results text.
- **Species italic in tick labels** via mathtext (`r"$\it{Genus}$ epithet"`); chemical species and D-/L- descriptors stay roman; run `check_abbrev_consistency(labels)`. **Pareto figures** with wet-lab validation points connect each predicted-experimental pair with a thin dashed `C_ANNOT` line (`zorder=1`).
- Full composition rules: `references/figure_aesthetics_rules.md` (see **R0 — Enforcement**). Helpers: `scripts/aesthetic_helpers.py`.

**🔴 R0 enforcement — the rules are a GATE, not advice (an audit found they were being ignored):**
0. **🔴 Render it and LOOK at it, every time, before anything else in this list.** Open the PNG at printed size and read the picture, not the code that made it. Every automated check here measures whether ink collides, fits or is big enough; none asks whether the drawing MEANS the right thing (a backwards cofactor arc, a detached arc, two enzymes in one color, a 300 mm figure against a 190 mm spec all passed). Spacing you had to nudge is a red flag, not a fix: derive it, or write down why it cannot be derived (`magic_number_lint.py` finds the nudged ones). Checklist and the full table of shipped defects: `references/figure_pass_lessons.md` §A.
1. **Start from the template, never a blank file.** Copy `scripts/make_fig_template.py` to begin a new figure — it pre-wires the helper imports, `constrained_layout=True`, per-panel `panel_label`+`smart_legend`, the SSOT color/font accessors, and the correct `savefig`. Authoring a render script from scratch is how the rules get re-derived and forgotten.
2. **A figure is not done until it passes the lint.** After rendering, run `python scripts/figure_lint.py render_figN.py` for EVERY script and confirm **0 high-severity findings** (raw `ax.legend`, hardcoded hex/fontsize, descriptive `set_title`, missing layout manager, savefig flags, external/center legend). Nonzero exit = not done. The lint also reads the `*.caption.txt` sidecar the script writes (`caption_style.py`: HIGH = question/colon title, MED = interpretive wording); the sidecar is generator output, so fix the caption text inside the render script and re-run it. Surface the lint result in the figure-done report.
3. **Legends only via `smart_legend(ax)`** (it measures the rendered bbox and auto-picks a data-free corner) — never `ax.legend(loc=...)`. Colors only via `series_color(name)`/`OKABE_ITO`/`NEUTRAL_PAIR`/`C_ANNOT` — never a literal `#hex`. Fonts only via `FS_*`.
4. When a **workflow** creates/modifies figures, it must run the lint per script as an automatic post-step (the gap behind "rules ignored on workflow modification").
5. **Spacing must be derived, not nudged: `python scripts/magic_number_lint.py --repo <figure repo>`.** Flags a literal whose own comment admits it was reached by looking (M1), a revision trail showing a constant rewritten repeatedly (M2), and a bare offset bolted onto a measured quantity (M3). ADVISORY: a 7 pt floor or a 190 mm width is a design decision, not tuning; the point is to make the author say which each number is.
6. **Check what the reader SEES: `python scripts/figure_ai_tell_audit.py out/*.png [--grid 2x2]`.** `figure_lint.py` reads the script; this reads the output and flags "looks AI/template-made" tells (untouched tab10/seaborn palette, pastel-tinted canvas, gradient fill, wide empty margins, deuteranopia collisions, duplicated panels). `--render render_figN.py` runs the script with `savefig` suppressed and reports every TEXT OVERLAP in the drawn figure (tick labels, contour labels, panel letters, legend), the defect class no static lint sees; the script's other writes (captions, JSON) are not suppressed, so check `git status`. Heatmaps: diverging `cmcrameri.cm.vik` + `TwoSlopeNorm(vcenter=0)`, sequential `batlow`.
7. **A caption sidecar is not done until its TEXT passes the term rules.** `figure_lint.py` also lints the `*.caption.txt` sidecar the script writes (`caption_style.py`: HIGH = question/colon title, MED = interpretive wording); it reads the COMMITTED sidecar, so re-run the script first, and fix the caption text INSIDE the render script (the sidecar is generator output; a sidecar-only fix is regenerated away). Then run `python scripts/caption_academic_lint.py <dir_or_file>` on every touched sidecar: hyphenated numeric ranges (need en dash), bare `n = ` (need italic), bare `NAD+`/`CO2`/`O2`, British spelling, and a LENGTH gate (`CAPTION_MAX_WORDS` 250 plus 60 per extra panel, per-entry and per-block caps on the notes). FLAG-ONLY: confirm each hit before editing.

```python
# copy make_fig_template.py first; it already imports these:
from aesthetic_helpers import smart_legend, styled_errorbar, panel_label, bar_no_edge, stat_annot, series_color
fig, axes = plt.subplots(2, 2, figsize=(7.2, 6), constrained_layout=True)  # Nature 7.2"; ONE layout mgr
# ... plot series with color=series_color('ProductA') etc. (no literal hex) ...
panel_label(axes[0,0], "a")          # normal weight
smart_legend(axes[0,0])              # AFTER data+ylim; measures bbox, corner auto, no loc=/center
stat_annot(axes[0,0], 1.0, 55, "ns") # italic ns above a significance bracket
fig.savefig('figure1.pdf', bbox_inches='tight', facecolor='white')  # dpi from theme rcParams
# then: python figure_lint.py make_figN.py  → must report 0 high-severity
# (a savefig that leaves dpi to the theme's rcParams is accepted; inline exemption needs a
#  stated reason: "# figure-lint: allow shared legend for the 8-panel grid")
```

---

## Route 4 — Matplotlib Fine Control

Use when exact positioning, custom tick formatters, inset axes, or twin axes are needed.

```python
ax2 = ax.twinx()
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
axins = inset_axes(ax, width="40%", height="40%", loc='upper right')
ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f'{x:.1f} min'))
```

---

## Route 5 — Figure Reconstruction & Verification

Use when an existing manuscript figure must be **rebuilt from rawdata** (e.g. tidying a
figures folder, recovering a lost source script, re-rendering at journal resolution).
The deliverable is a reproducible `data.csv` + `script.py` + `figure.svg/png` per figure
that **matches the published version in both data and design**.

Requires: `numpy`, `Pillow`, `scikit-image` for the design-similarity tool. Install
with `pip install scikit-image` if missing.

### Workflow

1. **Inventory & map** — extract embedded images from the manuscript (`.docx` →
   `word/media/`), identify each figure by caption order, map figure ↔ rawdata sheet ↔
   any existing script. Save as `INVENTORY.md`.
2. **Analyze the rawdata sheet, do not guess columns.** Lab xlsx sheets are usually
   multi-stage: raw instrument output → standard-curve conversion → intermediate calc →
   **final plot block**. Open the sheet, read headers row-by-row, locate the block that
   holds the *final plotted values*. Column offsets in a draft extractor are the #1
   source of silent error — verify every one against the sheet.
3. **Extract** `data.csv` with explicit, self-documenting cell coordinates.
4. **Render** `script.py` reading `data.csv`, importing the shared style preset.
   Save with the **reference's figsize** (read it off the embedded image's width:height
   ratio) — otherwise `figure_compare.py` will flag AR mismatch and the SSIM penalty
   will be from stretch, not design.
5. **Verify — two independent checks (see below). Never report "match" from eyeballing alone.**
6. Write `figure_meta.json` (provenance) and a `REBUILD_REPORT.md` with the
   verification table.

> Full protocol: `references/figure_verification.md`. Tool: `scripts/figure_compare.py`.

### Verification — data ✕ design, measured

A figure can look right but plot wrong numbers, or plot right numbers but look wrong.
Check both, separately, with numbers — not "looks like it".

**(a) Data integrity** — the reconstructed series must equal the rawdata.
- Re-read the source sheet independently and assert `data.csv` values match
  (tolerance e.g. rel 1e-6 for direct copies, 1e-3 for recomputed quantities).
- Spot-check 2-3 anchor points against the embedded image's readable axis values.
- This is the check that actually matters for correctness. A figure that fails here
  is wrong even at SSIM 0.99.

**(b) Design similarity** — quantify, don't eyeball. Use `scripts/figure_compare.py`:
- SSIM (grayscale structural similarity) + normalized pixel MAE vs the embedded reference.
- Output also prints the **source size + aspect ratio** of both inputs, and flags
  AR mismatch when the ratio differs by >10 % — fix `figsize` and re-render before
  blaming design drift.
- Interpretation (empirical, 2D plots): **≥ 0.85** near-indistinguishable; **0.70–0.85** good (marker size, label spacing); **0.55–0.70** inspect, usually a real design gap; **< 0.55** a genuine mismatch for 2D plots. For **3D surface plots** low SSIM is expected (viewing angle, render engine) and is not by itself a defect: confirm via data integrity.
- EMF/WMF/SVG/EPS/PDF references cannot be rasterized by the tool (it refuses explicitly). Fall back to data integrity plus a structural panel-count check, or export the chart as PNG from Word/PowerPoint first.

> **Lesson (a multi-figure rebuild):** an autonomous agent reported every figure as "match" by eye. SSIM later showed the 2D plots in the good band but one supplementary figure in the moderate band: the reference used a **broken y-axis** and **4-side box spines**, the rebuild a continuous axis and L-frame. Record the score per figure.

### Common design-drift items to check explicitly

In the moderate SSIM band the usual culprits are a broken axis, box versus L-frame spines, panel-label size or weight, axis label colliding with the first tick, legend over data, twin-axis assignment, marker/dash differences and figsize/aspect ratio. Check each against the reference (full list: `references/figure_verification.md` §4).

### Figure-type quick guide

`references/figure_verification.md` §5 has a per-type table (2D line/scatter, bar, 3D surface, gel, HPLC, scheme, EMF chart, graphical abstract) showing when SSIM is informative and when to lean on data integrity only.

---

## Journal Size Reference

| Journal | Max width | Format |
|---|---|---|
| Nature / Science | 89 mm (1-col), 183 mm (2-col) | PDF/EPS |
| ACS | 3.25" (1-col), 7" (2-col) | TIFF 300 dpi halftone / 600+ line art |
| Elsevier | 90 mm, 190 mm | EPS/PDF |
| Angewandte | 8.3 cm, 17.5 cm | PDF |

**The table is not enough on its own: draw AT the width.** matplotlib `fontsize` is an absolute point size, so a figure drawn wider than the column is scaled down at typesetting and takes its text with it: a 15 in figure reduced to 190 mm is scaled 0.5x, printing a 10 pt tick label at 5 pt. What protects your font size is `figsize`, not the font tokens. Conversely, when text is "too small" in a figure already drawn at its slot width, the lever is the SLOT, not the tokens (`references/figure_pass_lessons.md` §F).

```python
from aesthetic_helpers import FIG_W_SINGLE, FIG_W_DOUBLE, effective_pt, savefig_print

fig, ax = plt.subplots(figsize=(FIG_W_DOUBLE, 3.2))   # draw at spec, don't rescale later
effective_pt(10, fig_w_in=16)        # 4.68: check a token survives BEFORE drawing
savefig_print(fig, out_path)         # holds the SAVED width to spec, not just figsize
```

`savefig_print` iterates because `bbox_inches="tight"` makes the written file 1.01-1.08x wider than `figsize`, and one correction is not enough (the ratio changes as you scale; fonts stay absolute). It also warns when the saved figure is taller than the A4 text block.

---

## Bundled references & scripts

- `references/figure_aesthetics_rules.md` — **graphic composition SSOT** (R1 no-overlap / R2 no graph title / R3 no redundant text / R4 controlled layout); separate axis from color/font tokens and caption-text rules; no hand-typed numbers in captions; series identity = color AND stroke
- `references/figure_design_principles.md` — principles shared by all routes (sourced element placement, text-in-shape sizing, scale and ratio traps, printed-size and page-height checks)
- `references/figure_pass_lessons.md` — what the lint cannot see: look-at-it checklist, gallery and gitignore traps, caption-generator guards, layout traps, slot-versus-font-token
- `references/engineering_schematic_conventions.md` — hand-drawn P&ID/PFD/ISA-5.1 conventions (matplotlib `arc3` control-point trick, crossing hops, equipment tags)
- `references/plot_style_sigmaplot_prism.md` — SigmaPlot / Prism style presets, palettes
- `references/patterns_multipanel.md` — 7 recurring multi-panel figure patterns (errorbar zorder, 3D colorbar pad, label collision, fit-line extrapolation, EF g/g, subplot title)
- `references/figure_verification.md` — **Route 5** rebuild & verification protocol
- `references/style_tokens.json`, `plot_style_tokens.json` — style token presets
- `scripts/figure_advisor.py` — **recommends the chart type AND the panel layout before you plot**. `chart` mode ranks bar / grouped-bar / line / scatter / donut / stacked-bar / contour-3D / box from a small `DataProfile` (x_kind, n_series, n_groups, repeats, is_tradeoff, is_part_of_whole, …) with a score, a rationale and gotchas; `layout` mode ranks grid layouts for N panels and renders placeholder previews. Run this FIRST. 🔴 Flag values are exact (`--x {category|time|continuous|ordinal}`, `--repeats N`): a wrong value returns `(no match — refine the data profile)` with no error.
- `scripts/aesthetic_helpers.py` — drop-in helpers enforcing figure_aesthetics_rules.md: `smart_legend` (corner-preference, no title, y-headroom not outside-axes), `styled_errorbar` (series-colored, top-only for bars), `panel_label` (normal weight), `panel_labels_at_ylabel` (bare letter on the y label), `savefig_print` / `effective_pt` / `FIG_W_*` (print-width enforcement), `bar_xlim_pad`, `bar_no_edge`, `darken`, **`stat_annot` / `significance_italic`** (italic ns/P/n on-figure significance text — never a plain upright 'ns'), and **`check_abbrev_consistency`** (catches mixing an abbreviation with a full name for sibling sugars, e.g. "D-Fru" next to "Glucose" → use "D-Glc")
- `scripts/paper_theme.py` — a Prism-style paper look as a light module: `apply()` sets inward ticks, 1.8 pt axes, Arial 11/10/10 pt, 600 dpi; `register_series` / `plot_series` give every entity one fixed color and line style; `legend`, `panel`, `style_axis`, `save` wrap the helpers. Import it next to `aesthetic_helpers.py`
- `scripts/lab_plot.py` — HPLC / kinetic / dose-response / BO-surface / Pareto
  routine plots, all preset-aware (`recommended` / `sigmaplot` / `prism`).
  `python scripts/lab_plot.py --demo --out <dir>` renders one of every plot type
  so you can eyeball the presets before committing to one.
- `scripts/figure_compare.py` — **Route 5** SSIM/MAE design-similarity check
- `scripts/figure_spec.py` — one-line spec restatement gate before the first render (see above)
- `scripts/caption_academic_lint.py` — read-only sweep of `.caption.txt` sidecars (en dash ranges, italic *n*, NAD⁺/CO₂, American spelling, length gate); `figure_lint.py` reads only title form via `caption_style.py`
- `scripts/magic_number_lint.py`, `scripts/figure_ai_tell_audit.py` — advisory lints for nudged coordinates and for output-level "AI/template" tells and text overlaps (R0 steps 5-6)
- Error bars: what the bar is (SD vs SEM vs 95% CI, and what n counts) is decided in `uncertainty-and-units` ("What the ± means") before it is drawn; replicate level in `doe-and-replication`.
- `scripts/scheme_render.py`, `pfd_render.py`, `ga_compose.py` — schematic rendering

## Replaces

This skill replaces four earlier skills: AI schematic generation with iterative review, scientific-visualization (multi-panel, significance annotations), matplotlib (low-level customization) and lab-viz (HPLC, kinetic, BO plots).
