# Follow-up experiment design: consistency checks

Applies when a new method is modelled on an earlier experiment (same chemistry, new conditions).

- **Anchor XOR borrow.** Either the new run carries a within-run anchor arm (the earlier run's conditions
  repeated) and then every time point is measured in the new run, or earlier-run data is borrowed for
  comparison and no anchor is needed. Never justify an anchor by saying the runs are not comparable (volume,
  batch, date) and then splice in the earlier run's time points. Decide once, state the reason, and check
  the rest of the proposal against it.
- **Match the reference time grid.** When the earlier experiment has a full time grid, default to
  reproducing that grid (including the early points) so curves are directly overlayable; drop points only if
  the user asks.
- **Cost the extra points before arguing.** Recompute sampling volume fraction, dead-volume headroom,
  weighing precision of the smallest weigh-in, enzyme stock and instrument hours for each variant, and
  present them side by side.
- **Check the real clock first.** Read the current date/time from the system before proposing a start (T0);
  verify that every sampling time, especially overnight ones, and overlaps with other running experiments
  are feasible. Re-derive the whole schedule whenever T0 changes.
- **Scope expansion near T0.** If arms are added shortly before the start, build and validate the expanded
  design, then report the cost delta (tubes, pipetting steps, weigh-ins, stock volumes, instrument hours)
  and whether the preparation window still fits.

These rules assume the plan already states what it is deciding. For what a submitted plan must contain, its
pass line, and the separate completion criteria for the plan and the run, see `plan-intake.md`.
