# Method audit: <our method, one line>

Status: draft / reviewed. Freeze provenance: repo, branch, commit of every file cited below.

## 1. Our method as it stands
| part | repo | path (entry point / module) | commit | doc read (RUNBOOK, docstring) |
| --- | --- | --- | --- | --- |
How it was located: the user's phrase, the `git ls-files | grep` terms that found it.

## 2. Literature sweep
| round | queries file | queries (by axis) | failed | unique candidates | scored |
| --- | --- | --- | --- | --- | --- |
Round 2 must be method-named (the method's own vocabulary and tool names), not generic topic words.

## 3. Shortlist (picked by reading abstracts; keyword score is only the pre-filter)
| paper (DOI) | year | keyword score | what it shares with us | code public? (repo URL) | keep |
| --- | --- | --- | --- | --- | --- |

## 4. Prior-art code teardown
Clone: `prior_code_clone.sh <url> <work-dir>/<name> patterns.txt <sparse paths>` -> commit `<sha>`.
| mechanism we lack | where it lives (file:line) | how it works (read from source) | borrow / adapt / skip | reason |
| --- | --- | --- | --- | --- |

## 5. Limitations of OUR code, read from its own outputs
Each row cites an output file and the number that shows the limit (not an opinion about the code).
| limit | evidence (output file, row, value) | consequence for the result |
| --- | --- | --- |

## 6. Improvement plan
| id | change | files | test / check that pins it | acceptance criterion | depends on |
| --- | --- | --- | --- | --- | --- |
| P0 | | | | | |

## 7. Implementation split
| unit | branch | worktree (outside any synced folder) | shared files (conflict) | heavy compute? (serialize) | agent tier |
| --- | --- | --- | --- | --- | --- |
Environment probe done before any "the code is wrong" claim: <pinned versions vs this env, result>.
