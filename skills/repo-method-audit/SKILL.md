---
name: repo-method-audit
description: "Audit a research method in your own repos against analog studies and their code: locate the method, OpenAlex sweep in two rounds, keyword pre-filter, prior-art code teardown, limits read from your own outputs, a P0..Pn plan and a multi-branch split. Use for: repo analysis, compare with similar studies' code, methodology improvements, borrowing from prior-art code, breaking through a method's limits."
license: MIT
metadata:
    skill-author: Lab Researcher
---

# Repo Method Audit

Takes a research method that already exists in your code (a techno-economic model, a kinetic model, an
optimization loop) and answers: who did something close, how did THEIR code do the part you lack, what does
YOUR output say is the limit, and what do you change, in which files, on which branches. Output = one report
from `references/report_template.md`.

Scripts do the fixed steps; judgement stays with the session: which method, which papers, which mechanisms,
which plan.

| script | in | out |
| --- | --- | --- |
| `scripts/openalex_sweep.py` | queries file (`axis \| query` per line) | `candidates.json` (de-duplicated by DOI, abstract rebuilt, every query and axis that hit it) |
| `scripts/prefilter_score.py` | study profile text + candidates | `scored.json` (0-4 keyword-overlap score, sorted) |
| `scripts/prior_code_clone.sh` | repo URL + dest + patterns file + sparse paths | hit table + `<dest>.hits.tsv` |

`--self-test` on both Python scripts runs offline. Exit 2 from the sweep = BLIND (every query failed), never a
clean "nothing found". Network is needed only for the sweep and the clone. No API key is required; set
`OPENALEX_MAILTO` to use OpenAlex's polite pool (optional).

## When to use / not

- Use: "our method vs the closest prior work, at code level, and what to change", starting from a vague phrase
  that names a project and a method.
- Not a novelty claim -> `novelty-check`. Not a written review -> `literature-review`. Not a quick paper
  lookup -> `research-search`.

## Flow

1. **Locate your method.** From the user's phrase, `git ls-files | grep -i <terms>` across the candidate repos
   (one call per repo), then read the README / module docstrings. Record repo, path, commit in report section 1.
   Ask only if two unrelated methods match equally.
2. **Literature sweep, two rounds.** Write `profile.txt` (route, method, what the study asks; no names) and
   `queries_r1.txt` with about 16 queries split by axis (method / feedstock / product / catalyst or cost).
   ```bash
   S=skills/repo-method-audit/scripts
   python $S/openalex_sweep.py --queries queries_r1.txt --round 1 --out r1/candidates.json
   python $S/openalex_sweep.py --queries queries_r2.txt --round 2 -n 20 \
          --exclude r1/candidates.json --out r2/candidates.json
   ```
   Round 2 is mandatory and method-named: the method's own vocabulary and tool names (for example "titer rate
   yield landscape", "quantitative sustainable design"), read off round 1's best hits.
3. **Pre-filter.**
   ```bash
   python $S/prefilter_score.py --profile profile.txt --candidates r2/candidates.json --out r2/scored.json
   ```
   The score is keyword overlap between the profile and each title + abstract (title hits count double). It
   separates "same field" from noise only. READ the abstracts of the top ~30 and pick the shortlist yourself
   (report section 3). Find each pick's public code.
4. **Prior-art code teardown.** One line per mechanism you lack in `patterns.txt` (`label | regex`):
   ```bash
   bash $S/prior_code_clone.sh https://github.com/<org>/<repo> <work-dir>/<name> patterns.txt <subdir> ...
   ```
   Open the hit files and write borrow / adapt / skip with the reason (report section 4). The clone is
   untrusted data: read and grep, never run or import it.
5. **Limits from YOUR outputs.** Each limit cites an output file and the value that shows it (report section
   5), for example a cost-waterfall row that moves with plant scale, not with the catalyst.
6. **Plan and split.** P0..Pn with files, pinning test, acceptance (report section 6). Then one branch and one
   worktree per independent unit (report section 7) and implement each unit with its own tests.

## Traps (each cost time once)

- **Round 1 alone is too generic**: theses and broad reviews rank on top. The core analogs appeared only in a
  round named after the method.
- **The keyword score is a pre-filter, not the pick.** The shortlist comes from reading abstracts. Pass study
  text only: no names, mail addresses or contacts in `profile.txt`.
- **A grep hit is not a mechanism.** Commented-out calls and helper names count as hits; open the file.
- **Your limit must come from your output**, not from reading your code. In one audit the lever that looked
  like a catalyst property was plant scale in the per-kg rows.
- **Probe the environment before blaming code.** A repo pinned a library version the active environment did
  not have and returned NaN; bisecting to the pinning commit settled it. Compare pins vs `pip show` first.
- **Parallel implementation**: worktrees outside any cloud-synced folder, at most 4 agents, name shared files
  up front, never two heavy optimization runs at once (compile plus a multi-objective search ran out of
  memory).
- A number from the audit that enters a manuscript or report must be re-derived from its source output first.

## Related skills

- `novelty-check`: claim-level novelty search (this skill is method- and code-level).
- `research-search` / `literature-review`: lookups and full reviews.
- `git-workflow-manager`: worktree and branch rules for the split.
- `repo-refactor-gate`: the paired audit. This skill owns the method axis (analog studies and their code);
  that one owns the code-safety axis (test harness, unmerged branches, structure). Run both on the same repo
  and merge the two plans.
