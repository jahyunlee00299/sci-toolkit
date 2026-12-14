# Per-paper profiles

One `<id>.yaml` per manuscript. The rules in `writing_voice.md`, `writing_voice_extended.md`, `section_revision_protocol.md`
and the gates are generic; what belongs to ONE paper lives here: folder, file patterns, journal,
audience, reference stores, number gates, domain terms, abbreviations, banned constructions and
paper-level author decisions. Read it with `scripts/paper_profile.py`
(`list`, `show <id>`, `detect <path>`, `current <id>`, `brief <id> [--json]` = resume brief: canonical file, promotion state, open branches, exit 0/1/2; `field <id> <key>`, `validate`).

| key | meaning |
|---|---|
| `id`, `folder_glob` (required) | profile name = file stem; folder glob under `Path.home()` |
| `kind` (required) | `research` / `review` / `thesis` / `thesis-chapter` (the absolute-wording rule applies to `review`) |
| `lang` (required) | language of the manuscript text (`en` / `ko`) |
| `journal`, `limits` | target journal; word / abstract / highlight caps (else read the MANIFEST) |
| `argument_plan` | the paper's argument plan, relative to the folder (default `ARGUMENT_PLAN.yaml`): claims, section jobs and target lengths, display items, style sheet; read by `scripts/argument_plan.py --paper` (`references/argument_plan.md`) |
| `audience` | who reads it: decides vocabulary rulings (jargon, model-formalism words) |
| `version_dir`, `roles`, `version_scheme` | where the live docx sit; regex per role with a `(?P<ver>...)` group |
| `manifest`, `manifest_index`, `superseded_dir`, `archive_dir` | version bookkeeping, relative to the folder |
| `branch_name` | branch-model papers (`roles.main` + `roles.branch`): file-name template for a new branch, fields `{date}` (yymmdd) `{topic}` and `{rev}` (running counter) or `{ver}` (X.Y.Z, see below); `roles.branch` must read the result. Used by the branch-opening helper of your docx workflow, if you have one |
| `version_major`, `legacy_baseline` | only with `{ver}` in `branch_name`: `roles.branch` gets a `(?P<semver>X.Y.Z)` group (a legacy `(?P<rev>N)` alternative may stay: r-names sort before v-names). Branches are vMAJOR.MINOR.PATCH: MAJOR = `version_major` (submission round, by hand), MINOR = canonical promotions since the baseline, PATCH = branches opened since the last promotion. `legacy_baseline: {rev: 12, ver: "1.0.0"}` = the canonical that equals the legacy `r12` file is v1.0.0. A branch-opening helper should take the next free PATCH from disk, superseded, archive, `_withdrawn` and the MANIFEST text (a withdrawn number is never reused); a promotion step should make the canonical v<MAJOR>.<MINOR+1>.0 and writes it to `_lineage/canonical.version.json` (the canonical file name stays unversioned); `brief` prints it |
| `refs_dirs` | reference PDF stores, canonical first (`ref_pdf_locate.py --paper`) |
| `gates` | paper-specific number gates (commands), run in the order listed |
| `domain_terms` | substrate / product names added by `numeric_consistency_check.py --paper` |
| `abbrevs` | defined abbreviations (first-use check, `[ABBREV]` comments) |
| `banned_constructions` | author-voice constructions to census in a sweep (see section_revision_protocol.md) |
| `rejected_terms` | words the author turned down for this paper: list of `{term, why, date, use_instead?, regex?}`; matched mechanically by `scripts/proposal_lint.py --paper` before a wording option is shown |
| `decisions` | author decisions that bind only this paper (date + wording) |
| `repo` | where the code and figure scripts live |
| `status`, `notes` | readiness and known traps |

A profile records what is TRUE OF THE FOLDER, not the current version number: `current <id>`
reads the newest file from disk by the `ver` group, because a MANIFEST can lag (a version can sit on disk without
being in its MANIFEST). A paper without a profile still works —
every script takes explicit paths; the profile only removes the guessing. Add a profile the first
time a narrative pass runs on a new paper, then `paper_profile.py validate`.

See `example-paper.yaml` for a complete synthetic profile. `PAPER_PROFILE_DIR` and `PAPER_PROFILE_HOME` environment variables override the profile directory and the folder_glob base (used by the tests).
