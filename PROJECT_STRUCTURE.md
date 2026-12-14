# PROJECT_STRUCTURE — sci-toolkit

> Auto-generated structure map (written by TRACK A repo audit, 2026-08-21).

## Purpose

Portable, distributable toolkit of Claude Code skills, hooks, and scripts for
scientific research workflows (citation/DOI verification, HPLC parsing, primer
design, statistics, literature search connectors, environment doctoring). Ships
as a `.claude-plugin` and is the packaging layer that feeds skills into
`~/.claude/skills` and other machines.

## Top-Level Layout

| Path | Description |
|---|---|
| `.claude-plugin/plugin.json` | Plugin manifest |
| `CLAUDE.md` / `AGENTS.md` / `CODEX.md` | Per-harness instruction files |
| `README.md` / `QUICKSTART.md` / `CHANGELOG.md` / `NOTICE.md` / `LICENSE` | Project docs |
| `licenses/` | Full text of third-party licenses whose copyright notice must accompany redistributed files (`K-Dense-MIT.txt`: the K-Dense scripts vendored in `skills/uncertainty-and-units/scripts/` and `skills/doe-and-replication/scripts/`; see `NOTICE.md`) |
| `docs/` | Korean numbered onboarding guides (00–14: setup, API/MCP, tokens, rules, external services, Notion/Asana integration, remote server use) + `feature-connectivity-ledger.md` |
| `docs/agents/` | Full text of `AGENTS.md` §6/§6b/§7-hygiene/§8/§9/§10 (English). Moved out on 2026-09-02 so `AGENTS.md` stays under the 32 KiB Codex reads; `AGENTS.md` keeps a stub per section with the rules in force |
| `doctor.py` / `doctor.ps1` | Environment/health-check entry points (bash+PowerShell) |
| `doctor_lib/` | Modules backing `doctor.py` (result model, SENTINEL/research-marker scan, env checks, repo-integrity checks, dead-automation detector, self-test runner); `doctor.py` stays the thin entry point and re-exports every symbol tests use |
| `config/` | `catalog.json`, `institutions.json`, `credentials.example.json` (template only, no live secrets) |
| `hooks/` | Guard scripts (git safety, secret scan, destructive-delete, multiline, cloud-path) + `hooks.json` wiring |
| `skills/` | Bundled skill directories (one backticked name each; `tests/test_doc_counts.py` fails when this list and the folders disagree): `academic-poster`, `academic-term-rules`, `analysis-code-testing`, `avoid-ai-visuals`, `avoid-ai-writing`, `bio-constants`, `biorxiv-database`, `cascade-scheme-renderer`, `code-quality`, `compat-check`, `conda-env-manager`, `data-quality-checks`, `debugging-loop`, `doe-and-replication`, `endnote-citation-injection`, `experiment-hub`, `fiducial`, `generate-image`, `get-available-resources`, `git-workflow-manager`, `journal-ppt`, `journal-reformat`, `lab-data-analysis`, `lab-record`, `language-gate`, `literature-review`, `manuscript-pipeline`, `manuscript-scaffold`, `markdown-mermaid-writing`, `markitdown`, `novelty-check`, `openalex-database`, `paper-extract`, `patent-invention-disclosure`, `primer-design`, `provenance-check`, `publication-figures`, `pubmed-database`, `regress-check`, `repo-method-audit`, `repo-refactor-gate`, `research-ideation`, `research-lookup`, `research-search`, `researcher-finder`, `scholar-evaluation`, `scientific-validation`, `sequence-verification`, `skill-developer`, `spec-driven-research-dev`, `spec-first-development`, `spoken-plan-restructure`, `statusline-usage`, `stats-workflow`, `statsmodels`, `test-first-development`, `test-quality`, `token-efficient-routing`, `uncertainty-and-units`, `verification-gates`, `web-scraping` |
| `mailcheck/` | Standalone Korean academic mail style checker package (`python -m mailcheck`): `style.py` rules, `voice.py` recipient voice profile, `config.py` + `mailcheck.toml` editable defaults, `cli.py`, `tests/`. Guide: `docs/mailcheck.md` |
| `scripts/` | Utility scripts backing the skills (DOI verify, Excel formula check, HPLC parser, JCR batch verify, primer/variant checks, reference cache/fetch, SI fetch, checksum manifest, `skill_drift.py`, `connectivity_check.py`; `_stdio.py` is the shared UTF-8 stdout helper for root-level code, `sci_http.py` the shared HTTP GET-with-retry, `llm_call.py` an optional plain-completion helper: Anthropic API when `ANTHROPIC_API_KEY` is set, `claude -p` otherwise; see `docs/03_토큰과_비용.md` 4-4) |
| `evals/` | Routing probe + Codex compliance probe/schema |
| `install/install.py` | Installer |
| `tests/` | Self-checks in two styles, both run by `doctor.py` and by `pytest tests/`: script-style files (module-level checks + `sys.exit`, run as a subprocess) and pytest-style files (`def test_...`, collected natively — `test_sci_http.py` is the exemplar for converting the rest). `conftest.py` and `doctor_lib/selftests.py` apply the same sniff. Covers hooks/guards, doctor sentinel, DOI verify, feedback log/sanitize, checksums, skill references, install non-destructiveness, tool connectivity ratchet, standalone-tool smoke, SKILL.md size ratchet. Skill-local pytest suites (`skills/*/tests/`) are registered in `SELF_TEST_SCRIPTS` as directory entries. `doctor.py --offline` / `SCI_TOOLKIT_OFFLINE=1` keeps every network probe off |
| `out/` | Run output artifacts (gitignored except `.gitkeep`) |
| `SHA256SUMS` | Checksum manifest for distributed files |
| `.distignore` | Files excluded from distribution packaging |

## Shared skills — which copy is the source of truth

Most of `skills/` is an English distribution copy of skills authored in the
maintainer's runtime tree (`~/.claude/skills`). **The runtime copy is the
authoring SSOT; the toolkit copy is downstream.** Content changes go to the
runtime first and are then ported (translated, sanitized) here; editing a shared
skill here first is only for translation/sanitization. `python
scripts/skill_drift.py` compares the two trees and exits 1 when a runtime copy
changed after the toolkit copy was last touched (LAGGING); on a machine with no
runtime tree it reports "nothing to compare" and exits 0. A difference that is
on purpose (license, toolkit ahead, environment-bound) is recorded in
`config/skill-drift-intended.json` with `skill_drift.py --declare <skill>
--reason "..."`; the entry is pinned to both copies' fingerprints, reports as
INTENDED while they hold, and goes stale the moment either side changes. Skills that exist only
here (`analysis-code-testing`, `biorxiv-database`, `data-quality-checks`,
`debugging-loop`, `spec-*`, `test-*`) are authored here.

## Connectivity — every tool must be reachable and tested

`python scripts/connectivity_check.py` classifies every non-underscore `.py`
under `scripts/`, `scripts/connectors/` and `skills/*/scripts/`: ORPHAN when no
doc, importer, hook or doctor names it (exit 1), UNTESTED when nothing under
`tests/`, `skills/*/tests/` or `doctor.py` names it (WARN, ratcheted by
`tests/test_connectivity.py`). `docs/feature-connectivity-ledger.md` entries
carry `wired-by: <path>` lines that must exist. Doctor check 13 runs it.
