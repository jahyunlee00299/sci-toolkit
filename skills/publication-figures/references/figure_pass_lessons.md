# Lessons from figure passes (what the lint cannot see)

Each item below was found by reading the picture, the body text or the data, not by
`figure_lint.py` or `caption_academic_lint.py`.

## A. Look at it: what a passing lint cannot tell you

Every automated check measures whether ink collides, fits, or is big enough. None asks
whether the drawing MEANS the right thing. All of the following passed every gate:

| shipped defect | why no gate saw it |
|---|---|
| a cofactor arc pointing backwards (claims the reverse of the reaction) | a backwards arrow collides with nothing |
| arc detached from the reaction arrow it belongs to | detachment is a relationship, not a collision |
| arrowheads rendered oversized | nothing reads arrowhead size |
| figure saved at twice its spec width | the width helper is opt-in; that renderer bypassed it |
| two enzymes drawn the same color despite different palette entries | the lint sees "not a literal hex", not "wrong key" |
| labels overflowing because a width budget subtracted a clearance twice | shrink-to-fit hid it by silently hitting the 7 pt floor |

What to check when you look:
- arrows point the way the chemistry goes (a regeneration arc returns INTO the reduced
  cofactor: ethanol to acetaldehyde drives NAD+ to NADH)
- every arc is attached to the thing it annotates
- nothing overlaps, nothing is clipped, labels sit inside their boxes
- spacing looks deliberate. **Spacing you had to nudge is a red flag, not a fix**: a number
  reached by rendering and adjusting is fitted to one string at one size. Derive it, or
  write down why it cannot be derived; `magic_number_lint.py` finds the ones already there
- colors mean the same thing they do in every other figure
- lettering clears the 7 pt floor at PRINTED size

## B. A file name is not evidence of which figure it is

Map a file to a manuscript slot by its caption sidecar (`<stem>.caption.txt`, line 1 names
the figure) or by opening the picture. Names in a figure repo record which script emitted
the file and stop tracking the manuscript once figures are reordered; a legacy naming
convention is never partial, so assume every name in the directory is legacy. Byte-identity
and aspect-ratio checks PASS while the wrong picture sits in the slot: one verification check
must open the image and read the caption it landed under.

## C. Gallery and version-control traps

- **A figure that exists as a file is not necessarily reachable in the gallery.** A gallery
  builder reads an explicit `FIGURES` list, not the directory; a correct PNG plus sidecar can
  never appear, silently. Counters that report entries which FAIL to render say nothing about
  entries never listed. After any reorder, count: does every figure number the manuscript
  cites appear exactly once, in the manuscript's own order?
- **Hand-authored sidecars are not regenerable outputs.** A blanket `out/` gitignore matched
  before a narrower `!**/out/**/*.caption.txt` negation makes the negation a no-op (git does
  not descend into an excluded directory). Use extension patterns (`*.png`, `*.pdf`,
  `*.svg`) and verify with `git check-ignore -v <path>`.
- **An HTML gallery's caption pass can eat currency signs.** A mathtext pass treated `$25.00`
  as a math span when the `$` count was even. Derive titles from the SSOT, never hardcode.
- **The model recomputed, so figure and caption values must follow.** That is not a redraw:
  re-read the SSOT, re-interpolate every caption and on-figure number, re-emit the sidecar.

## D. Caption generators and rawdata

1. **Assert the premise of every sentence the generator writes.** A caption sentence that
   depends on the data gets code that can fail, so the render stops when the data move:
   ```python
   _ref = max(((nm, p, m) for nm, pts in buf_data.items() for p, m, _ in pts), key=lambda r: r[2])
   assert _ref[:2] == ('Buffer A', 7.0) and abs(_ref[2] - 100) < 1e-6, "reference point changed"
   assert all(dvs[g]['sig']['stars'] == 'ns' for g in groups), "(d) is no longer all-ns; rewrite its line"
   ```
2. **Facts the generator cannot derive are checked against the manuscript body**: strain or
   biocatalyst identity, species name (rawdata may keep an old name), and the list of drawn
   series. Name EVERY drawn series in the caption (a control bar, a plotted by-product).
3. **A wrong rawdata row with no recoverable original: provisional stand-in, never silent.**
   One named override block (`m-s, m, m+s` as three replicates gives the exact mean and SD),
   a dagger on that bar only, "PROVISIONAL, not for the manuscript" in the sidecar, and the
   document swap on hold. To read a stand-in off a printed figure, calibrate the axis from its
   tick rows, measure bars whose values you know on the same panel, subtract the bias, and
   state the accuracy.
4. **The render may read a mirror of the rawdata workbook.** Sheet-diff it against the SSOT
   workbook (values, not mtime) before a sweep.
5. **Editing a render script that holds quotes and backslashes: use the editor**, not a
   generated replace script (escape errors recurred).
6. **After the figure goes into a document**, run the document-side checks (print scale
   against the slot, stale image against the current render mapped by caption, caption drift
   against the sidecar) and read the rendered page.
7. **Sidecar length is gated.** `caption_academic_lint.py` caps a caption at
   `CAPTION_MAX_WORDS` (250 for one panel, plus 60 per further panel introduced as `(a)`,
   `(b)`...), a notes entry at `NOTES_ENTRY_MAX_WORDS`, the notes block at
   `NOTES_BLOCK_MAX_WORDS`. An over-long caption and notes block
   can pass every other gate. A sidecar is read, not archived: merge a session's
   blow-by-blow into the decisions and traps that still bind, cite constants once, and never
   restate a value the figure itself shows.

## E. Layout traps that passed the lint

1. **`sharey="col"` silently discards a per-panel `set_ylim`.** The partner panel's call
   wins, so headroom made for a legend in one panel disappears. A shared limit belongs to the
   column: compute it once from every series in that column and set it on one member after
   all panels are drawn.
2. **Full-width bars leave no corner for a legend, and `smart_legend` then grows the axis**
   (its step 2 expands the y limit up to 40%). The helper is behaving correctly; the figure is
   the wrong shape for a boxed legend. Direct-label the top series instead (series color on
   the label, no legend call) and widen `xlim` by about 1.35.
3. **Default log minor labels (`6 x 10^1`) crowd a 1-100 panel.** Tick the 1-2-5 points and
   format them as plain numbers:
   ```python
   from matplotlib.ticker import LogLocator, NullLocator, ScalarFormatter
   ax.yaxis.set_major_locator(LogLocator(base=10.0, subs=(1.0, 2.0, 5.0)))
   ax.yaxis.set_minor_locator(NullLocator())
   fmt = ScalarFormatter(); fmt.set_scientific(False); ax.yaxis.set_major_formatter(fmt)
   ```
4. **A figure whose point is a null result: draw no regression line.** A fitted line through
   a cloud with rho near zero invites the eye to see the trend the statistic denies; print rho
   and P per panel. When inputs differ in provenance or quality, separate them by marker
   shape, otherwise "no correlation" cannot be told from "bad inputs".
5. **Bar charts: switch category x ticks off** (`ax.tick_params(axis="x", which="major",
   length=0)`); inward ticks drew between bars.
6. **Panel letters have ONE path.** Register them in one helper and place all of them before
   and after the print-size rescale. Traps: `get_tightbbox` ignores a y label's vertical
   overhang (use `get_window_extent`); `plt.subplots` leaves GridSpec `top/bottom/hspace` as
   `None` (use `get_subplot_params`); `ax.add_artist` text is clipped to the axes
   (`set_clip_on(False)`); a letter parented to an axis changes later `get_tightbbox` values.
7. **Time courses:** start both axes at 0 (`set_xlim(left=0)`; do not invent a t=0 point),
   label the time axis on every panel when using `sharex` (`tick_params(labelbottom=True)`),
   and say in the caption when a 0 h point is an assumed zero. `figure_lint.py` reports the
   first two as MED.

## F. "The text is too small": the lever is the slot, not the font token

A figure already drawn at its slot width has its printed point sizes pinned; raising a token
there crowds the panel. Several compromises on one panel (annotations on the floor size, only
some columns able to carry a number, rotated tick labels) can
all be symptoms of one narrow slot; redrawn in a wider slot they resolve together.

Order of work: measure the slot the document actually gives the figure, decide whether it
can grow, and only then touch a font token.
- Justify the new width from the SAME document (a companion figure of the same grid already
  used a wider slot) rather than a round number.
- Widening the render without widening the document slot is worse than doing nothing: the
  second, uncontrolled shrink returns. Change both in one pass.
- A token can still be capped by column pitch rather than slot (long tick labels at a large size
  run together; a smaller size clears). Record that ceiling in a comment.
- `assert_no_overlap`-style checks walk `ax.texts`, not tick labels, and a printed OVERLAP
  line is not a raised error, so a clean exit code does not mean a clean figure. Read the lines.
- In a heatmap the thing separating two cell annotations is the COLOUR BOUNDARY, so a plateau
  of equal values removes it (`100 100 100 100`). That is the overlap check doing its job; do not
  lower the threshold. Draw the separator instead:
  ```python
  ax.set_xticks(np.arange(-0.5, Z.shape[1], 1.0), minor=True)
  ax.set_yticks(np.arange(-0.5, Z.shape[0], 1.0), minor=True)
  ax.grid(which="minor", color="white", linewidth=0.9)
  ax.tick_params(which="minor", length=0)
  ax.set_xlim(-0.5, Z.shape[1] - 0.5)   # imshow limits move when minor ticks are added
  ax.set_ylim(Z.shape[0] - 0.5, -0.5)
  ```
- When a constant moves (a slot width 4.0 to 6.0 in), fix the prose around it in the same
  commit; a stale docstring is how the next pass re-derives a settled decision.

## G. Tool-usage traps

- `figure_advisor.py` flag values are exact (`--x {category|time|continuous|ordinal}`,
  `--repeats N`). A wrong value returns `(no match - refine the data profile)` with no error,
  which reads as "your data is unusual" instead of "you mistyped".
- `figure_ai_tell_audit.py --render` runs the script with `savefig` suppressed but does NOT
  suppress its other writes (captions, JSON): run it in a worktree or check `git status`.
- `scripts/figure_spec.py` (restate the spec before the first render) catches misreads that
  cost a full render-look-fix loop: a rule question answered by editing the figure, panel
  letters placed "anywhere" when flush top-left was wanted, a scheme drawn in a different
  arrangement than the user's sketch.
