---
name: repo-refactor-gate
description: "Decide mechanically whether a repo can be refactored safely yet, then plan P0..Pn on that evidence: test-harness doctor, unmerged-branch triage (fast-forward / cherry-pick / abandon), structure scan (module-level ratio, importer graph, coverage map). Read-only until a step is approved; number pinning is delegated to regress-check/provenance-check, never reimplemented. Triggers: before refactoring, is it safe to refactor, characterization tests, unmerged branch cleanup, branch triage, test harness check, structure scan, importer graph"
license: MIT license
metadata:
    skill-author: Lab Researcher
---

# Repo Refactor Gate

Answers one question before any structural change: **can this repo prove that a refactor changed
nothing?** If it cannot, the gate says so and the refactor does not start.

The lesson that shaped this skill: **most refactoring findings do not survive adversarial
verification**, and
the few that do are usually about missing proof, not about ugly code.

## Scope

| In scope | Out of scope: route elsewhere |
| --- | --- |
| Is there a runnable test harness at all | SOLID / size / coupling judgment: `code-quality` |
| Which unmerged branch should merge, cherry-pick or die | Doing the merge or push: `git-workflow-manager` |
| Structure facts: file length, module-level vs class ratio, importer graph, coverage map | Research-method comparison against analog studies: `repo-method-audit` |
| Ordering characterization tests by how much refactoring they unblock | Pinning or checking numbers: delegate, see below |
| Deciding that a refactor is NOT yet provable | Plausibility of a fit or optimization result: `scientific-validation` |

## Never reimplement these: the tools already exist

Before writing any script here, check this table. A pin store or a hash manifest written for a
refactor is a reimplementation of tools that already ship.

| Need | Existing tool | Do not write |
| --- | --- | --- |
| Freeze numbers, fail when one moves | `regress-check freeze --reason ... / check --explain / history` (skill `regress-check`) | a pin store |
| Bind a constant to the dataset that produced it; sha256 a file | `provenance-check check/hash/init` (skill `provenance-check`) | a hash manifest |
| A document asserting a value its declared source of truth contradicts | `fiducial docs` (skill `fiducial`) | a differ |
| Declared parameters with no gate asserting anything | `fiducial coverage` | a coverage auditor |
| Hard-coded or silently defaulted measured keys | `fiducial literals` | a literal scanner |

Router for the mechanical gates and their shared contract: `verification-gates`.
Never run `fiducial` from a directory that contains a `fiducial/` folder (namespace shadowing).

## Exit contract (inherited from verification-gates)

`0` = pass, `1` = real mismatch or failure, **`2` = BLIND: checked nothing, never a pass.**

A gate that found zero files, zero tests or zero pins reports BLIND. Zero output is not health.

## Scripts

All three are read-only and take `--repo PATH`. Run them in the order below. Python 3.9+, standard
library only (`harness_doctor.py` also needs `pytest` importable in the target environment).

| script | question | CLI |
| --- | --- | --- |
| `scripts/harness_doctor.py` | can the test suite even run? | `harness_doctor.py --repo PATH [--testpath DIR] [--json]` |
| `scripts/branch_triage.py` | what do the unmerged branches deserve? | `branch_triage.py --repo PATH [--base origin/main] [--json]` |
| `scripts/refactor_scan.py` | where is the structural risk, and what is untested? | `refactor_scan.py --repo PATH [--top N] [--long LINES] [--json]` |

Tests for all three live in `scripts/tests/test_refactor_gate.py` (throwaway git repos built in the test;
run `python -m pytest -p no:cacheprovider scripts/tests/test_refactor_gate.py`).

`harness_doctor.py` checks for a pytest config with `testpaths`, a `conftest.py`, a non-interactive
matplotlib backend, and counts collection errors. Collection errors are the common hidden blocker:
a repo whose root `pytest` run fails to collect has no usable baseline, so every "tests pass"
claim about it is BLIND. The typical finding is a gap between the root run (unusable) and a run
scoped to `tests` (collects cleanly): the baseline is recoverable by setting `testpaths`.

`branch_triage.py` reports, per unmerged branch: whether the merge is a fast-forward
(`merge-base == base tip`), the diff stat, whether any public signature or importer line changed,
and the last commit date. It **proposes**; it never merges.

`refactor_scan.py` separates class-body lines from top-level-function lines from bare module-level
lines, and names the refactor shape that fits: `collaborator split` (one class owns at least 50% of
the file), `function-module split` (procedural: top-level defs own at least 60%, no class owns it),
`package split` (several classes share it), `file-level extraction` (module-level at least 30%).

**The shape is a diagnosis, not an instruction.** It answers "if this file were split, how?",
never "split it". Whether to split is decided by test coverage and by what the change unblocks. A
long file with a clear shape and no reason to change is left alone.

### Two traps measured while building the scripts

- **"A name left the diff" is not "a caller broke".** A raw diff scan that sees `def`/`class` names
  disappear and blocks the merge gives false alarms: a name may exist only in a duplicate file the
  branch deletes, or a private method may be renamed (leading `_` dropped) as it moves into a new
  module. `branch_triage.py` therefore classifies every removed name as `real`, `deleted_file` or
  `relocated` before judging. Verify where a name went before blocking a merge.
- **A classifier that returns "no dominant shape" for the longest file is wrong, not the file.**
  Procedural modules (no class at all) and files holding several mid-sized classes need their own
  shapes, which is why `function-module split` and multi-class `package split` exist.

### The worktree data trap

A refactor is usually verified in a `git worktree` (correctly: it isolates parallel work). But a
fresh worktree contains only TRACKED files. Any test that reads gitignored data (matrices,
intermediate CSVs, `results/` artifacts) then **fails or skips there while passing in the main
checkout**. Worse, the integration tests that exercise the change under review may be exactly the
ones that skip, so "merged, no new failures" can be true while the change's own behavior was never
executed.

Therefore:
- Record the baseline **in the same checkout** you will re-run it in. A baseline from the main
  checkout does not transfer to a worktree.
- A test that SKIPS is not a test that passed. If the tests covering the change skip, the verdict
  is **BLIND (2)**, not pass: say so instead of reporting a clean run.
- Before trusting a worktree run, list which tests depend on untracked data and either stage that
  data into the worktree or run those tests in the main checkout.

## Procedure

1. **Freeze the baseline.** Record `pytest <testpaths> --collect-only` item count and the
   pass/skip counts before touching anything. That pair is what "no regression" later means.
2. **Run the three scripts.** Any `2`: fix the BLIND condition first; a refactor planned on a
   blind gate is unverifiable.
3. **Delegate number pinning.** `regress-check freeze --reason ...` for outputs,
   `provenance-check init/hash` for inputs that are gitignored or untracked. If an input cannot be
   pinned, say the artifact is **not reproducible today** and stop treating its numbers as fixed.
4. **Triage branches before writing new code.** A fast-forwardable refactor branch that already
   deletes dead code is cheaper than anything planned here. Merging it is the user's call.
5. **Plan P0..Pn.** Per step: files touched, the convention it follows (take it from the repo's own
   prior refactor: read that diff, do not invent a convention), the test that proves it, the
   rollback, and whether it parallelizes. Mark any step that changes a number `[NUM]`.
6. **Gate each `[NUM]` step** through `verification-gates` and then one independent verifier
   before the number is reported.
7. **Record** what was refuted, not just what was found. A finding killed in verification must be
   written down as rejected so the next session does not schedule it again.

Conventions to follow when extracting: keep the public entry point at its old path and add the new
parts as siblings, so importers do not change. Do not turn a module into a package of the same name.

## Refusals

1. No file is written before explicit approval. Planning output is text.
2. No git writes: commit, stage, checkout, stash, merge, cherry-pick, push. Especially **never
   merge a branch**; hand it to the user.
3. Nothing under `results/`, `data/`, `runs/` or similar output folders is modified or deleted:
   read and hash only.
4. A finding that failed verification is never revived as work. Print it as `REFUTED, not scheduled`.
5. Literals in a frozen, already-published pipeline script are not replaced with config lookups:
   that breaks reproduction of past outputs. Assert equality instead.
6. Numbers in documents are not changed without a gate plus independent re-verification. External
   consumers (mail, trackers) get drafts only.
7. No recursive listing of cloud-synced folders, and no refactor worktree inside a synced folder.
   Put worktrees on a local path outside it.
8. No wet-lab or biological interpretation. Code, statistics and data provenance only.
9. No pixel-level figure comparison as a test: pin the data-preparation function instead.

## Related skills

- `verification-gates`: the mechanical number gates and the 0/1/2 contract this skill inherits.
- `regress-check`, `provenance-check`, `fiducial`: the tools that pin numbers; this skill never replaces them.
- `code-quality`: SOLID, file size, coupling; run it after this gate says a refactor is safe.
- `git-workflow-manager`: all git writes, branch naming, worktrees.
- `repo-method-audit`: the method axis (analog studies and their code). This skill is the
  code-safety axis; both emit P0..Pn and are meant to be run as a pair.
- `scientific-validation`: plausibility of a fit or optimization result once numbers move.
