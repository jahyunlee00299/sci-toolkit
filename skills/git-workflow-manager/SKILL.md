---
name: git-workflow-manager
description: "Repo-hygiene procedures for git: pre-flight fetch and live-session check, worktrees for parallel sessions, branch naming, one-change commits, branch triage and cleanup, fork and public-push gates. Use for git cleanup, before merging or pushing, or when several sessions or machines touch one repository."
---

# Git Workflow Manager

Procedures for keeping repositories clean. Everything here is plain git; no helper scripts are
required. If a project has its own written git rules, follow those first and use this skill for
the measured procedures below.

## Pre-flight (before modifying anything in a repo)

```bash
git -C <root> status --short
git -C <root> fetch --prune                       # never a blind `git pull` into a working tree
git -C <root> log -3 --format='%h %cr %s' --all  # a commit in the last ~2 h = a live session
```

- Find the repo root from the file path and use `git -C <root>`; never a bare `git` aimed at
  another repo.
- Never work on `main`/`master` directly. Branch from the default **by name**:
  `git switch -c <branch> origin/<default>` (a bare `switch -c` forks whatever HEAD is).
- A live session (recent commit, or another session on this tree) means work in a dedicated
  worktree outside any cloud-synced folder (see below).
- Stage files by name. Never `git add -A` / `git add .`: it picks up build output, data and
  secrets.

## Temporary and duplicate files

- List candidates (`test_*`, `temp_*`, `*_backup.*`, `*_old.*`, `scratch_*`, `debug_*`) and
  duplicates **read-only**, then propose. Deleting files is irreversible and needs the user's
  confirmation; never clean up automatically.
- Keep one-off scripts in a scratch directory or a `scripts/oneshot/` folder, not the repo root.

---

## Parallel sessions and loss of the canonical copy

Parallel work is the main path to losing the canonical copy. Worktrees prevent edit collisions
but create more copies, so the order matters: guard first, worktree second. A typical failure:
several sessions on one working tree, one session's uncommitted edits carried onto another
session's branch by `checkout`, and forgotten worktrees (some in a
temp directory that vanishes on reboot) and local-only branches left behind.

### Rules

1. **Never attach 2+ sessions to the same working tree.** One worktree per session:
   `git worktree add ../<repo>-<topic>-wt -b <branch> origin/<default>`.
2. **Diagnose before starting.** Run the checks below; if any is red, resolve it first.
3. **Never create worktrees in a temp directory** (lost on reboot) or inside a cloud-synced
   folder (the sync client duplicates and corrupts `.git` internals).
4. **Close the branch before the session ends**: merge to the default branch (own repo, tests
   green), then delete the branch. A local-only branch is scheduled data loss. Pushing still
   needs the user's go-ahead unless they already asked for it.
5. **Snapshot before switching branches** if any other session is alive.
6. Assign **disjoint file sets** per parallel session and state them in the work order.

### Diagnosis (what to look at, by hand)

| axis | command |
|---|---|
| detached HEAD | `git symbolic-ref -q HEAD \|\| echo DETACHED` |
| uncommitted changes | `git status --short` |
| trunk contamination | `git log origin/<default>..<default>` (commits on a local default that were never reviewed) |
| concurrent sessions | the recent-commit check above, plus `git worktree list` |
| worktree accumulation | `git worktree list` (remove finished ones: `git worktree remove <path>`) |
| unpushed branches | `git branch -vv` (no upstream, or ahead) |
| trunk sync | `git rev-list --left-right --count origin/<default>...<default>` |

### Snapshot before risky operations

```bash
mkdir -p ../snapshots/<repo>-$(date +%y%m%d-%H%M)
git diff > ../snapshots/<...>/tracked.patch
git ls-files --others --exclude-standard -z | xargs -0 -I{} cp --parents {} ../snapshots/<...>/
git bundle create ../snapshots/<...>/branch.bundle --all   # full history; recover with git clone <bundle>
```

### Merging accumulated branches

Back up trunk as a bundle first, then merge **independent files first, shared files last**.
Verify **after merging, before pushing**: per-branch passes do not guarantee the integrated
state. Check `git merge-base --is-ancestor` for stacked branches to avoid double merges.

---

## Branch cleanup and multi-machine hygiene

### Local cleanup: reversible-first classification

Classify every local branch before touching anything, and record all SHAs to a backup file first:

| class | test | action |
|---|---|---|
| MERGED | tip is an ancestor of `origin/<default>` | delete: zero loss |
| PUSHED | tip reachable from **any** origin ref (`git branch -r --contains <sha>`) | delete the local copy: origin retains the objects |
| LOCAL-ONLY | tip nowhere on origin | irreversible: judge per branch, never bulk-delete |

- **`git branch -d` is not a safety judge.** It compares against the default or upstream only
  and misses "preserved in a different branch". Use the explicit tests above.
- After deleting, re-verify every deleted tip is still reachable from origin refs.
- Never delete a branch checked out in a worktree. A branch with today's commits belongs to a
  live session: hands off.

### Containment chains: process the tips only

- Run pairwise `git merge-base --is-ancestor A B` among unmerged branches. In a chain
  `A ⊂ B ⊂ TIP`, only the TIP needs processing; the members follow. Delete a member ref only
  after re-verifying `member ⊂ tip` immediately before the deletion.
- `git cherry origin/<default> <branch>`: if **all** commits are `-`, the branch is
  patch-equivalent to work already in default (squash or rebase residue): effectively merged.
- For a LOCAL-ONLY branch, `cherry` separates REAL-UNMERGED (all `+`) from ABSORBED; for the
  rest, diff the branch's key files against default. An empty diff means the content survived
  even if the SHAs did not.

### Multi-machine topology

- **"No origin remote" can be normal.** With two machines, one repo may BE the origin (hub)
  that the other pushes to over SSH. Check `git remote get-url` on both machines before
  declaring a repo orphaned or unbacked up.
- Same-name branches diverged across machines: never force-push either side. Rescue the
  minority side as `rescue/<name>` or `<branch>-<machine>-<date>` and reconcile later.
- A commit that exists only on the other machine is provisional until fetched and verified here.

### Oversized or contaminated branches

- A branch polluted with large binaries must not be pushed to the code host:
  archive it as `git bundle create <file> <default>..<branch>`, run `git bundle verify`,
  checksum it across the transfer (md5 at both ends), store it on bulk storage, then delete the ref.
- Huge untracked artifacts in a working tree: move them to bulk storage (a background job with
  a DONE-marker file for multi-GB moves) and commit only the small documents.

### Public or distribution repo: push gate

Before pushing ANY branch to a public or distribution repo, scan the **full diff** (not just
file names) for private markers: real names, home paths, tokens, unpublished project
identifiers, unpublished model or reaction structure, private caches. One hit means hold the
push and sanitize on a separate branch first. Worked examples and pipeline docs are the
classic leak: the numbers are absent but the **structure** of unpublished work is not.

### Burndown of accumulated unmerged branches

- Merge only with the repo's own test suite reproduced green **on the merged tree**; otherwise
  record a verdict (`MERGED / HOLD / SUPERSEDED / ARCHIVE / HANDS-OFF`) with the exact command
  as evidence.
- A SUPERSEDED claim needs a file-level diff as proof, not "looks replaced".
- Delegated or parallel verdicts are provisional until independently re-verified; a fan-out of
  sub-agents that wait on each other deadlocks, so collect their outputs directly.

---

## Branch naming

`<type>/<short-slug>[-<YYMMDD>]` with type `feat` / `fix` / `refactor` / `docs` / `chore` /
`test` / `exp`, for example `fix/ph-model-refit` or `exp/glucose-oxidase-screen`. For a
repo with several projects, put the project first: `<project>/fix/<subtopic>`.

Merge into the default branch once the repo's tests pass (own repo, no upstream). In a fork (an
`upstream` remote exists) merging to main is blocked: open a PR against your own fork with
`gh pr create --repo <own-fork>` instead. Delete the branch after the merge.

---

## Commit messages

Format: `{type}({scope}): {description}` with type `feat` / `fix` / `refactor` / `docs` /
`chore` / `test` / `perf` / `style`. A repo may adopt an optional bracketed prefix for its own workflow stage, for example
`[impl] feat(parser): implement the input parser`.

### Commit granularity: one logical change, never the debugging trail

A commit is a logical change, not "the edit that finally ran". If a fix breaks and you fix it
again, that is still ONE change: fold it. Three mechanical rules before every `git commit`:

1. **Revert test.** Would reverting this one commit alone make sense? If not, fold it into the
   previous commit with `git commit --amend --no-edit`.
2. **Unpushed continuation means `--amend`.** A commit that the next edit merely continues is
   not a new commit. Only what is already pushed is immutable.
3. **Same file, 3rd commit this session: stop and squash** (`git reset --soft HEAD~N`, one
   commit). Three is the signal that you are committing iterations, not changes.

An edit, render, look, edit loop (a figure, a plot, a fit being tuned) is ONE commit, made at
the point the artifact is correct. A numbered series such as "fix 1/3, 2/3" is the debugging trail.

---

## Fork upstream management

```bash
git remote add upstream https://github.com/{original}/{repo}.git
git remote set-url --push upstream DISABLE     # seal it immediately, before anything else
git fetch upstream
git log HEAD..upstream/main --oneline           # review what is new
git merge upstream/main                          # into your feature branch, never into main
```

Never push or open a PR toward `upstream`; PRs go to your own fork with `--repo <own-fork>`.
Record the sealing in the repo's README or contributor notes.

---

## Cycle workflow (research pipeline)

```bash
# 1. Start: pre-flight above, then branch from the default by name
git fetch --prune && git switch -c exp/glucose-model origin/main

# 2. Implement: one commit per logical change
git commit -m "feat(parser): implement the input parser"

# 3. Fix before pushing: fold into the commit it fixes
git commit --amend --no-edit

# 4. Validation passed: merge to default (own repo; fork means PR), then delete the branch
git switch main && git merge --no-ff exp/glucose-model
git branch -d exp/glucose-model

# 5. Push only with the user's go-ahead
git push origin main
```

---

## Safety features

- Never force destructive operations.
- Warn before stashing.
- Cleanup is dry-run by default; the duplicate detector is read-only.

## Confirmation policy

**Confirm (irreversible or shared state):**
- `--force` / `--force-with-lease` push (state the danger first), history rewrite, remote branch
  deletion whose tip is not preserved elsewhere
- First push of a repo to a NEW public location
- Merging or pushing the default branch of a repo you do not own (a fork with `upstream`)
- Deleting files or LOCAL-ONLY branches

**Proceed without asking (note the action in one line):**
- Commit and push on a work branch when the user asked for the work
- Merge to default in an own repo once its tests pass; pushing the merged default follows the
  user's standing instruction
- Reversible cleanup whose SHAs are backed up and re-verified

An explicit user instruction ("commit this", "push it") is executed directly: re-asking "shall
I?" after an instruction is the failure mode, not the safety.
