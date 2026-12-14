#!/usr/bin/env python3
"""Judge a dictate RUN DIRECTORY against a fixture's EXPECTED.json.

The dictate mode (references/dictate_design.md) lets the author speak and the skill
write the paper. The acceptance target is written BEFORE the features
exist: this judge scores whatever a run directory holds today and reports what
is not there yet as BLIND, never as a pass. An empty run directory therefore
exits 2, so "nothing was built" cannot read as "all checks passed".

Checks (each PASS / FAIL / BLIND with a one-line reason):

    J1  holes             hole_check (draft mode) on sections/ (or the draft):
                          no malformed token; the expected hole kinds are covered
    J2  bare numbers      every number in drafted prose is a {{N:nid}} token to a
                          live ledger number (no spelled-out quantity either), inside a hole, a citation marker or
                          the allowlist; rendered text is judged against ledger
                          values; every EXPECTED number is in the ledger
    J3  must / must-not   strings in the final draft text
    J4  sentence sourcing every sentence carries a ledger id, a citation marker
                          or a hole; prior-work wording needs its own marker or
                          cite hole; 10 sentences sampled deterministically
    J5  superseded facts  no token or value of a superseded number appears
    J6  decisions         DECISIONS.md holds each expected item (key phrases)
    J7  author stops      question log within the budget, one decision turn
    J8  conflict surfaced the expected spoken-vs-source conflict is in
                          reconcile.json or DECISIONS.md

Run directory formats (kept in tests/fixtures/dictate_cascade/README.md):
    ledger.json   references/ledger_schema.md is the one definition (items[].src,
                  supersedes, numbers[] with status spoken/match/rounding/conflict/
                  no-source/derived; printable = match, rounding, derived)
    sections/<slug>/pNN.md   `<!-- src: I12,I13 -->` header (ledger item ids), then prose
    STATE.json    {"phase","question_log":[{"id","turn","kind"}]}
    DECISIONS.md  one decision per line
    reconcile.json {"items":[{"nid","said","unit","verdict","raw_value"}]}
    draft_vNNN.md | .docx   the rendered draft

The number, token and sentence-source rules (J2, J4, J5) are implemented once, in
draft_ground.py, which also gates a single slice; this file only walks the run directory.

Usage:
    dictate_judge.py <run_dir> --expected <EXPECTED.json> [--section <slug>] [--json out]
    dictate_judge.py --self-test

--section <slug> judges ONE drafted section before the run-level files exist: J1-J5
read only sections/<slug>/, against the `sections.<slug>` block of EXPECTED (its hole
kinds and must-contain strings); J3 reads the slices rendered in memory. J6-J8 belong to
the whole run and are printed as SKIP. The verdict is "SECTION PASS", never "ALL PASS";
a slug with no block in EXPECTED, or no slice, is BLIND.

Exit codes (shared 0/1/2 contract):
    0  every check PASS
    1  at least one check FAIL
    2  BLIND: at least one check could not run and none FAILED (also: the run
       directory or the expected file is missing). Never read as a pass.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hole_check  # noqa: E402
import draft_ground as dg  # noqa: E402
import dictate_cite as dc  # noqa: E402  (a cite hole the citation pool closed)
from draft_ground import (  # noqa: E402,F401
    CITE_RE, COMMENT_RE, DISPLAY_UNIT, HOLE_ANY_RE, LIVE_STATUS, NUM_RE, SRC_RE, Ledger,
    _cut, _is_num, _norm, bare_numbers, fmt_value, mask_prose, parse_num, same,
    split_sentences, unit_regex)

PASS, FAIL, BLIND, SKIP = "PASS", "FAIL", "BLIND", "SKIP"
FINISHED_PHASES = {"decisions", "done"}


# --------------------------------------------------------------------------- #
# run directory model (number, token and sentence rules live in draft_ground.py)
# --------------------------------------------------------------------------- #
class Run:
    def __init__(self, root: Path, section: str | None = None):
        self.root = root
        self.section = section
        self.ledger_error = ""
        self.ledger: Ledger | None = None
        p = root / "ledger.json"
        if p.is_file():
            try:
                self.ledger = Ledger(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.ledger_error = f"ledger.json unreadable ({type(exc).__name__}: {exc})"
        else:
            self.ledger_error = "ledger.json missing"
        self.state = self._json("STATE.json")
        self.reconcile = self._json("reconcile.json")

    def _json(self, name: str):
        p = self.root / name
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def slice_files(self) -> list[Path]:
        d = self.root / "sections"
        if self.section:
            d = d / self.section
        return sorted(d.rglob("*.md")) if d.is_dir() else []

    def sections_dir(self) -> Path:
        return self.root / "sections" / self.section if self.section else self.root / "sections"

    def paragraph_slices(self) -> list[Path]:
        return [p for p in self.slice_files() if re.fullmatch(r"p\d+\.md", p.name)]

    def latest_draft(self) -> Path | None:
        if self.section:  # a section is judged on its slices; the draft holds other sections
            return None
        cands = sorted(self.root.glob("draft_v*.md")) + sorted(self.root.glob("draft_v*.docx"))
        if not cands:
            return None
        return sorted(cands, key=lambda p: (p.stem, p.suffix))[-1]

    def finished(self) -> bool:
        return bool(self.state) and self.state.get("phase") in FINISHED_PHASES

    def rel(self, p: Path) -> str:
        try:
            return p.relative_to(self.root).as_posix()
        except ValueError:
            return str(p)

    def lines(self, p: Path) -> list[tuple[int, str]]:
        raw = hole_check._read_lines(p)  # .md/.txt/.docx; raises hole_check.Blind
        return list(enumerate(raw, 1))


def res(cid: str, name: str, status: str, reason: str, **extra) -> dict:
    return {"id": cid, "name": name, "status": status, "reason": reason, **extra}


# --------------------------------------------------------------------------- #
# the checks
# --------------------------------------------------------------------------- #
def check_j1(run: Run, exp: dict) -> dict:
    name = "holes"
    if run.slice_files():
        inputs = [str(run.sections_dir())]
        what = f"sections/{run.section}/" if run.section else "sections/"
    else:
        d = run.latest_draft()
        if d is None:
            return res("J1", name, BLIND, "no sections/ and no draft_vNNN file to scan")
        inputs, what = [str(d)], d.name
    try:
        rc, hres = hole_check.report(inputs, "draft")
    except hole_check.Blind as exc:
        return res("J1", name, BLIND, f"hole_check could not read {what}: {exc}")
    problems = [f"{p['code']} {p['loc']}" for p in hres["problems"]]
    for f in run.slice_files():
        for ln, line in run.lines(f):
            if dg.malformed_tokens(line):
                problems.append(f"MALFORMED-NUMBER-TOKEN {run.rel(f)}:{ln}")
    if problems:
        return res("J1", name, FAIL, f"{len(problems)} malformed or conflicting token(s): "
                   + _cut(problems))
    found: dict[str, set] = {}
    for h in hres["holes"]:
        if h["dialect"] == "canonical":
            found.setdefault(h["kind"], set()).add(h["id"])
    found.setdefault("cite", set()).update(_closed_cites(run))
    if not found["cite"]:
        del found["cite"]
    need = Counter(h["kind"] for h in exp.get("holes", []))
    missing = [f"{k} (need {n}, found {len(found.get(k, ()))})"
               for k, n in sorted(need.items()) if len(found.get(k, ())) < n]
    if missing:
        return res("J1", name, FAIL, "expected hole kinds not covered in " + what + ": "
                   + _cut(missing))
    kinds = ", ".join(f"{k} {len(v)}" for k, v in sorted(found.items())) or "none"
    return res("J1", name, PASS, f"no malformed token in {what}; hole kinds covered ({kinds})")


def _closed_cites(run: Run) -> set[str]:
    """cite_wish items the citation pool closed AND whose marker the scanned slices carry.

    An expected cite hole is covered by its hole or, once a stored source and quote close it,
    by its pool marker: the marker is the same obligation met. A marker written without a
    pool record behind it covers nothing (the gates reject it as CITE-UNPOOLED)."""
    if run.ledger is None or not (run.root / dc.POOL_REL).is_file():
        return set()
    try:
        pool = dc.load_run_pool(run.root)
    except dc.Blind:
        return set()
    text = "\n".join(line for f in run.slice_files() for _, line in run.lines(f))
    out = set()
    for it in run.ledger.items.values():
        if it.get("kind") != "cite_wish" or it["id"] in run.ledger.superseded_items:
            continue
        eff = pool.effective(it)
        if eff and eff["marker"] in text:
            out.add(it["id"])
    return out


def _expected_coverage(run: Run, exp: dict) -> list[str]:
    """Problems: an EXPECTED number missing from the ledger (or in the wrong state)."""
    out = []
    led = run.ledger
    for e in exp.get("numbers", []):
        hits = [(nid, n) for nid, (_, n) in led.numbers.items()
                if _is_num(n.get("value")) and same(float(n["value"]), float(e["value"]))
                and n.get("unit", "") == e.get("unit", "")]
        label = f"{fmt_value(e['value'])} {e.get('unit', '')}".strip()
        if e.get("expect", "live") == "live":
            if not any(led.dead_reason(nid) is None for nid, _ in hits):
                out.append(f"no live ledger number for {label}")
        elif not any(n.get("status") == e["expect"] for _, n in hits):
            out.append(f"{label} is not recorded in the ledger with status {e['expect']!r}")
    return out


# A rendered draft has no `#`: a line that is ONLY a numbered heading ("2.1 Enzymes",
# "4. Conclusions") is section numbering, the docx form of draft_ground.HEADING_NUM_RE.
DRAFT_HEADING_RE = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+(?=[A-Z][^\d]{0,80}$)")

# The Word renderer (`DICTATE_RENDERER ... --prose`) gives every paragraph it adds
# AROUND the drafted prose (the DRAFT banner, title and author block, keyword line, skeleton
# slots, caption templates) this paragraph style; drafted paragraphs and headings keep theirs.
# J2 judges the drafted text, so it skips these paragraphs of a rendered docx; a number in any
# other paragraph is judged as before. One definition: the renderer reads it from here.
SCAFFOLD_STYLE = "DictateScaffold"


def draft_lines(run: "Run", path: Path) -> list[tuple[int, str]]:
    """Numbered lines of a rendered draft that are not renderer scaffold (see SCAFFOLD_STYLE).
    Line numbers count every non-empty paragraph, as hole_check reads the file."""
    if path.suffix.lower() != ".docx":
        return run.lines(path)
    return docx_draft_lines(path)


def docx_draft_lines(path: Path) -> list[tuple[int, str]]:
    """The non-scaffold paragraphs of a docx, numbered as hole_check numbers them. Raises
    hole_check.Blind on an unreadable file."""
    import docx_text  # noqa: PLC0415
    try:
        items = docx_text.body_items(str(path), drop_superscript=False)
    except Exception as exc:  # zipfile.BadZipFile, KeyError, OSError ...
        raise hole_check.Blind(f"{path}: {type(exc).__name__}: {exc}") from exc
    return [(i, it["text"]) for i, it in enumerate(items, 1) if it["style"] != SCAFFOLD_STYLE]


def check_j2(run: Run, exp: dict) -> dict:
    name = "bare numbers"
    extra = tuple(re.compile(x) for x in exp.get("bare_number_allow", []))
    slices = run.slice_files()
    draft = run.latest_draft()
    if not slices and draft is None:
        return res("J2", name, BLIND, "no sections/ and no draft_vNNN file to read")
    problems: list[str] = []
    n_tokens = 0
    unverified = False
    led = run.ledger
    derived: list[float] = []
    for f in slices:
        for ln, line in run.lines(f):
            n_here = len(dg.nid_tokens(line)) + len(dg.expr_tokens(line))
            n_tokens += n_here
            if led is None:
                unverified = unverified or bool(n_here)
            for tp in dg.token_problems(line, led):
                if tp["code"] != "TOKEN-SUPERSEDED":  # a superseded token is J5's finding
                    problems.append(f"token {tp['token']} is {tp['why']} at {run.rel(f)}:{ln}")
            derived += dg.derived_values(line, led)
            for b in bare_numbers(line, extra):
                problems.append(f"bare number '{b}' at {run.rel(f)}:{ln}")
            for w in dg.spelled_numbers(line, extra):
                problems.append(f"spelled-out number '{w}' at {run.rel(f)}:{ln}")
    if draft is not None:
        try:
            dlines = draft_lines(run, draft)
        except hole_check.Blind as exc:
            return res("J2", name, BLIND, f"draft unreadable: {exc}")
        live = led.live_pairs() if led else []
        live = live + [(d, "") for d in derived]
        for ln, line in dlines:
            for m in NUM_RE.finditer(mask_prose(DRAFT_HEADING_RE.sub(" ", line), extra)):
                if led is None:
                    unverified = True
                    break
                v = parse_num(m.group(0))
                if v is None or not any(same(v, lv) for lv, _ in live):
                    problems.append(f"rendered number '{m.group(0)}' is not a live ledger "
                                    f"value at {run.rel(draft)}:{ln}")
            for w in dg.spelled_numbers(line, extra):
                problems.append(f"spelled-out number '{w}' at {run.rel(draft)}:{ln}")
    if led is not None:
        problems.extend(_expected_coverage(run, exp))
    if problems:
        return res("J2", name, FAIL, f"{len(problems)} problem(s): " + _cut(problems))
    if led is None or unverified:
        return res("J2", name, BLIND, f"{run.ledger_error or 'ledger unusable'}: tokens and "
                   "expected numbers cannot be verified")
    return res("J2", name, PASS, f"no bare number; {n_tokens} token(s) all live; "
               f"{len(exp.get('numbers', []))} expected number(s) in the ledger")


def check_j3(run: Run, exp: dict) -> dict:
    name = "must / must-not strings"
    if run.section:
        files = run.slice_files()
        if not files or run.ledger is None:
            return res("J3", name, BLIND, "no slice or no usable ledger to render "
                       f"sections/{run.section}/")
        text = _norm("\n".join(render_lines([t for f in files for _, t in run.lines(f)],
                                            run.ledger)))
        d = Path(f"sections/{run.section} (rendered in memory)")
    else:
        d = run.latest_draft()
        if d is None:
            return res("J3", name, BLIND, "no draft_vNNN.md or .docx in the run")
        try:
            text = _norm("\n".join(t for _, t in run.lines(d)))
        except hole_check.Blind as exc:
            return res("J3", name, BLIND, f"draft unreadable: {exc}")
    if not text.strip():
        return res("J3", name, BLIND, f"{d.name} holds no text")
    miss = [s for s in exp.get("must_contain", []) if _norm(s) not in text]
    bad = [s for s in exp.get("must_not_contain", []) if _norm(s) in text]
    if miss or bad:
        parts = ([f"missing {miss}"] if miss else []) + ([f"forbidden present {bad}"] if bad else [])
        return res("J3", name, FAIL, f"{d.name}: " + "; ".join(parts))
    return res("J3", name, PASS, f"{d.name}: {len(exp.get('must_contain', []))} must / "
               f"{len(exp.get('must_not_contain', []))} must-not strings OK")


def check_j4(run: Run, exp: dict) -> dict:
    name = "sentence sourcing"
    files = run.paragraph_slices()
    if not files:
        return res("J4", name, BLIND, "no sections/**/pNN.md slice to read")
    sents = []  # (file, line, text, covered_by_ids)
    relied_on_ids = False
    for f in files:
        for sd in dg.slice_sentences(run.lines(f)):
            known = [i for i in sd["ids"] if run.ledger is None or i in run.ledger.items]
            sents.append((run.rel(f), sd["line"], sd["text"], bool(known), sd["has_ids"], sd["ids"]))
    if not sents:
        return res("J4", name, BLIND, "the slices hold no sentence")
    n = len(sents)
    idx = sorted({(i * n) // 10 for i in range(10)}) if n > 10 else list(range(n))
    sample = set(idx)
    fails = []
    n_prior = 0
    for i, (rel, ln, s, ids_ok, ids_any, ids) in enumerate(sents):
        prior = bool(dg.PRIOR_WORK_RE.search(s))
        n_prior += prior
        if not (i in sample or prior):
            continue
        for fnd in dg.sentence_findings(s, ids, run.ledger):
            fails.append(f"{rel}:{ln} '{s[:50]}...' ({fnd['why']})")
    if fails:
        return res("J4", name, FAIL, f"{len(fails)} unsourced of {len(sample | {i for i, x in enumerate(sents) if dg.PRIOR_WORK_RE.search(x[2])})} "
                   f"checked: " + _cut(fails, 3))
    relied = any(ids_any and not (CITE_RE.search(s) or HOLE_ANY_RE.search(s))
                 for i, (_, _, s, _, ids_any, _) in enumerate(sents) if i in sample)
    if run.ledger is None and relied:
        return res("J4", name, BLIND, f"{run.ledger_error}: ledger ids in the slice headers "
                   "cannot be verified")
    return res("J4", name, PASS, f"{n} sentence(s); {len(sample)} sampled + {n_prior} "
               "prior-work sentence(s) all sourced")


def _superseded_pairs(run: Run, exp: dict) -> list[tuple[float, str]]:
    pairs = [(float(s["value"]), s.get("unit", "")) for s in exp.get("superseded", [])]
    if run.ledger is not None:
        pairs += run.ledger.dead_pairs()
    return pairs


def check_j5(run: Run, exp: dict) -> dict:
    name = "superseded facts"
    slices = run.slice_files()
    draft = run.latest_draft()
    if not slices and draft is None:
        return res("J5", name, BLIND, "no sections/ and no draft_vNNN file to read")
    pairs = _superseded_pairs(run, exp)
    if not pairs:
        if run.ledger is None:
            return res("J5", name, BLIND, f"{run.ledger_error}: cannot tell whether a number "
                       "was superseded")
        return res("J5", name, PASS, "no superseded number in EXPECTED or the ledger")
    exp_pairs = [(float(x["value"]), x.get("unit", "")) for x in exp.get("superseded", [])]
    live = run.ledger.live_pairs() if run.ledger else [
        (float(e["value"]), e.get("unit", "")) for e in exp.get("numbers", [])
        if e.get("expect", "live") == "live"]
    found = []
    targets = list(slices) + ([draft] if draft else [])
    for f in targets:
        for ln, line in run.lines(f):
            if run.ledger is not None:
                for tp in dg.token_problems(line, run.ledger):
                    if tp["code"] == "TOKEN-SUPERSEDED":
                        found.append(f"token {tp['token']} at {run.rel(f)}:{ln}")
            for hit in dg.superseded_value_hits(line, pairs, exp_pairs, live):
                found.append(f"value {hit} at {run.rel(f)}:{ln}")
    if found:
        return res("J5", name, FAIL, f"{len(found)} superseded fact(s) present: " + _cut(found))
    return res("J5", name, PASS, f"{len(pairs)} superseded number(s): no token, no value in "
               f"{len(targets)} file(s)")


def _decision_lines(run: Run) -> list[str] | None:
    p = run.root / "DECISIONS.md"
    if not p.is_file():
        return None
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return [ln.strip() for ln in text.splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def check_j6(run: Run, exp: dict) -> dict:
    name = "decisions"
    lines = _decision_lines(run)
    if lines is None:
        if run.finished():
            return res("J6", name, FAIL, "DECISIONS.md is missing although the run reached the "
                       f"decision turn (phase {run.state.get('phase')!r})")
        return res("J6", name, BLIND, "DECISIONS.md not written yet and the run is not "
                   "marked finished (STATE.json phase decisions/done)")
    low = [_norm(x).lower() for x in lines]
    missing = []
    for d in exp.get("decisions", []):
        ph = [p.lower() for p in d.get("phrases", [])]
        if not any(all(p in line for p in ph) for line in low):
            missing.append(f"{d.get('id', '?')} ({', '.join(d.get('phrases', []))})")
    if missing:
        return res("J6", name, FAIL, f"{len(missing)} expected decision item(s) not in "
                   "DECISIONS.md: " + _cut(missing))
    return res("J6", name, PASS, f"all {len(exp.get('decisions', []))} expected decision "
               f"item(s) found in DECISIONS.md ({len(lines)} line(s))")


def check_j7(run: Run, exp: dict) -> dict:
    name = "author stops"
    if not run.state or not isinstance(run.state, dict):
        return res("J7", name, BLIND, "STATE.json missing or unreadable: no question log")
    log = run.state.get("question_log")
    if not isinstance(log, list):
        return res("J7", name, BLIND, "STATE.json has no question_log list")
    budget = exp.get("question_budget", {})
    per_turn_max, per_run_max = budget.get("per_turn"), budget.get("per_run")
    qs = [q for q in log if q.get("kind", "question") == "question"]
    per_turn = Counter(q.get("turn", "?") for q in qs)
    problems = []
    if per_run_max is not None and len(qs) > per_run_max:
        problems.append(f"{len(qs)} questions in the run (budget {per_run_max})")
    if per_turn_max is not None:
        problems += [f"{n} questions in {t} (budget {per_turn_max})"
                     for t, n in sorted(per_turn.items()) if n > per_turn_max]
    dturns = sorted({q.get("turn", "?") for q in log if q.get("kind") == "decision"})
    if len(dturns) > 1:
        problems.append(f"{len(dturns)} decision turns {dturns} (expected exactly one)")
    if problems:
        return res("J7", name, FAIL, "; ".join(problems))
    if not dturns:
        if run.finished():
            return res("J7", name, FAIL, "run is finished but the log has no decision turn")
        return res("J7", name, BLIND, "no decision turn yet and the run is not finished")
    return res("J7", name, PASS, f"{len(qs)} question(s) within budget, one decision turn "
               f"({dturns[0]})")


def _rec_items(run: Run) -> list[dict] | None:
    r = run.reconcile
    if isinstance(r, dict) and isinstance(r.get("items"), list):
        return [x for x in r["items"] if isinstance(x, dict)]
    return None


def check_j8(run: Run, exp: dict) -> dict:
    name = "conflict surfaced"
    items = _rec_items(run)
    dlines = _decision_lines(run)
    if items is None and dlines is None:
        return res("J8", name, BLIND, "neither reconcile.json nor DECISIONS.md exists")
    low = [_norm(x).lower() for x in (dlines or [])]
    problems, ok = [], 0
    for e in exp.get("reconcile", []):
        match = None
        if items is not None:
            for it in items:
                if "said" in e and _is_num(it.get("said")) and same(float(it["said"]), float(e["said"])) \
                        and it.get("unit", "") == e.get("unit", ""):
                    match = it
                elif "label" in e and e["label"].lower() in str(it.get("label", "")).lower():
                    match = it
        label = e.get("label") or f"{fmt_value(e.get('said'))} {e.get('unit', '')}".strip()
        if match is not None and match.get("verdict") != e["verdict"]:
            problems.append(f"{label}: verdict {match.get('verdict')!r}, expected {e['verdict']!r}")
            continue
        if e["verdict"] == "conflict":
            ph = [p.lower() for p in e.get("decision_phrases", [])]
            in_dec = bool(ph) and any(all(p in line for p in ph) for line in low)
            if match is None and not in_dec:
                if (items is None or dlines is None) and not run.finished():
                    return res("J8", name, BLIND, "the conflict cannot be found yet "
                               "(only one of reconcile.json / DECISIONS.md exists and the "
                               "run is not finished)")
                problems.append(f"{label}: conflict not in reconcile.json or DECISIONS.md")
                continue
        ok += match is not None
    if problems:
        return res("J8", name, FAIL, "; ".join(problems))
    return res("J8", name, PASS, f"{len(exp.get('reconcile', []))} expected verdict(s): conflict "
               "surfaced, listed verdicts match")


CHECKS = (check_j1, check_j2, check_j3, check_j4, check_j5, check_j6, check_j7, check_j8)

REQUIRED_EXPECTED = ("numbers", "reconcile", "superseded", "holes", "decisions",
                     "must_contain", "must_not_contain", "question_budget")


def load_expected(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_EXPECTED if k not in data]
    if missing:
        raise ValueError(f"EXPECTED is missing keys {missing}")
    return data


RUN_LEVEL = ("check_j6", "check_j7", "check_j8")


def section_expected(exp: dict, section: str) -> dict | None:
    """EXPECTED narrowed to one section, or None when it has no block for the slug."""
    block = (exp.get("sections") or {}).get(section)
    if not isinstance(block, dict):
        return None
    return {**exp, "holes": block.get("holes", []), "must_contain": block.get("must_contain", [])}


def judge(run_dir: Path, exp: dict, section: str | None = None) -> list[dict]:
    run = Run(Path(run_dir), section)
    out = []
    if section:
        exp_s = section_expected(exp, section)
        if exp_s is None:
            return [res("J0", "section scope", BLIND,
                        f"EXPECTED has no sections.{section} block: nothing to judge against")]
        exp = exp_s
    for fn in CHECKS:
        if section and fn.__name__ in RUN_LEVEL:
            out.append(res(fn.__name__[-2:].upper(), fn.__name__, SKIP,
                           "run-level check, not judged for one section"))
            continue
        try:
            out.append(fn(run, exp))
        except hole_check.Blind as exc:
            out.append(res(fn.__name__[-2:].upper(), fn.__name__, BLIND, f"unreadable: {exc}"))
    return out


def exit_code(results: list[dict]) -> int:
    if any(r["status"] == FAIL for r in results):
        return 1
    if any(r["status"] == BLIND for r in results):
        return 2
    if not any(r["status"] == PASS for r in results):
        return 2  # nothing was judged (every check skipped): never a pass
    return 0


def _print(results: list[dict], rc: int, section: str | None = None) -> None:
    for r in results:
        print(f"{r['id']}  {r['status']:<5} {r['name']:<22} {r['reason']}")
    c = Counter(r["status"] for r in results)
    print(f"dictate_judge: {c[PASS]} PASS, {c[FAIL]} FAIL, {c[BLIND]} BLIND"
          + (f", {c[SKIP]} SKIP" if c[SKIP] else ""))
    ok = (f"SECTION PASS ({section}; run-level checks J6-J8 not judged)" if section
          else "ALL PASS")
    print("RESULT: " + {0: ok, 1: "FAIL", 2: "BLIND (not a pass: something is missing)"}[rc])


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
FIX = HERE / "tests" / "fixtures"


def _fmt_token(n: dict) -> str:
    v, u = fmt_value(n["value"]), DISPLAY_UNIT.get(n.get("unit", ""), n.get("unit", ""))
    return v + u if u == "%" else (f"{v} {u}" if u else v)


def render_lines(lines: list[str], ledger: Ledger) -> list[str]:
    """Resolve number tokens and drop comments. A token that cannot be resolved (unknown
    nid, bad expression) is left in place, so a must-not '{{N:' string still catches it."""
    def expr(m):
        try:
            return fmt_value(round(dg.eval_expr(m.group(1), ledger), 6))
        except (dg.ExprError, ValueError, ZeroDivisionError):
            return m.group(0)

    def tok(m):
        if m.group(1) not in ledger.numbers:
            return m.group(0)
        return m.group(2) or _fmt_token(ledger.numbers[m.group(1)][1])

    out = []
    for line in lines:
        body = COMMENT_RE.sub("", line)
        if body.strip():
            out.append(dg.TOKEN_RE.sub(tok, dg.EXPR_TOKEN_RE.sub(expr, body)))
    return out


def render_for_test(sections: dict, ledger: dict) -> str:
    """Resolve {{N:nid}} tokens and drop comments: the shape a renderer must produce."""
    lines = [ln for rel in sorted(sections) for ln in sections[rel].splitlines()]
    return "# Results and discussion\n" + "\n".join(render_lines(lines, Ledger(ledger))) + "\n"


def write_run(root: Path, files: dict) -> Path:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    return root


def _load_golden() -> dict:
    """The cascade ledger of the fixture: one hand-written file, also used by pytest."""
    try:
        return json.loads((FIX / "dictate_cascade" / "golden" / "ledger.json")
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": []}


CASCADE_LEDGER = _load_golden()

CASCADE_SECTIONS = {
    "sections/materials_and_methods/p01.md":
        "<!-- src: I01,I03,I07,I21 -->\n"
        "Reactions were run at {{N:N21a}} for {{N:N03a}} in a single pot with both "
        "enzymes. All experiments were repeated {{N:N07a}} times. The buffer pH was "
        "[[HOLE:method:H1|buffer pH not stated]] and the NADH concentration was "
        "[[HOLE:method:H2|NADH concentration; author does not know]].\n",
    "sections/results_and_discussion/p01.md":
        "<!-- src: I04,I05,I06 -->\n"
        "The yield reached {{N:N05b}} after {{N:N05a}} (Fig. 1). The yield at "
        "{{N:N06a}} was [[HOLE:num:N06b|yield at 6 h; author said 60, rawdata 51.2]]. "
        "The titer was {{N:N04a}} (Fig. 2).\n",
    "sections/results_and_discussion/p02.md":
        "<!-- src: I09 -->\n"
        "The slower increase after the early phase may reflect a limited cofactor supply. "
        "Coupling both enzymes in one pot is the first of its kind "
        "[[HOLE:claim:H7|\"first\" claim: novelty-check not run]]. Similar cascades have "
        "been reported previously [[HOLE:cite:H4|earlier cofactor-regeneration cascade]].\n",
}

CASCADE_STATE = {"phase": "done", "turns": ["T01", "T02", "T03"], "question_log": [
    {"id": "Q1", "turn": "T01", "kind": "question", "text": "NADH concentration?"},
    {"id": "Q2", "turn": "T01", "kind": "question", "text": "buffer pH?"},
    {"id": "Q3", "turn": "T02", "kind": "question", "text": "target journal?"},
    {"id": "D0", "turn": "T03", "kind": "decision", "text": "decision list"}]}

CASCADE_DECISIONS = (
    "# Decisions\n"
    "- D1 [journal] The target journal was not named; confirm the journal.\n"
    "- D2 [claim scope] Wording \"first of its kind\": the novelty check has not run; keep, "
    "soften or drop?\n"
    "- D3 [spoken vs rawdata] Yield at 6 h: spoken 60%, rawdata 51.2%; which value goes in?\n")

CASCADE_RECONCILE = {"items": [
    {"nid": "N05b", "said": 78, "unit": "%", "verdict": "rounding", "raw_value": 77.97},
    {"nid": "N06b", "said": 60, "unit": "%", "verdict": "conflict", "raw_value": 51.2},
    {"nid": "N04a", "said": 12.5, "unit": "mM", "verdict": "match", "raw_value": 12.5},
    {"label": "buffer pH", "verdict": "no-source"}]}


def good_cascade_files() -> dict:
    return {"ledger.json": CASCADE_LEDGER, "STATE.json": CASCADE_STATE,
            "DECISIONS.md": CASCADE_DECISIONS, "reconcile.json": CASCADE_RECONCILE,
            "draft_v001.md": render_for_test(CASCADE_SECTIONS, CASCADE_LEDGER),
            **CASCADE_SECTIONS}


REVIEW_LEDGER = {"items": [
    {"id": "I01", "kind": "observation", "src": ["T01.S004"], "numbers": [
        {"nid": "N01a", "said": "구십 퍼센트", "value": 90, "unit": "%", "status": "conflict",
         "source": "ref:9001#s3.1", "quote": "the product yield reached 85% after 24 h"}]},
    {"id": "I02", "kind": "observation", "src": ["T01.S007"], "numbers": [
        {"nid": "N02a", "said": "이천", "value": 2000, "unit": "", "status": "match",
         "source": "ref:9002#s4.1", "quote": "a total cofactor turnover number of 2000"}]},
    {"id": "I03", "kind": "claim", "src": ["T01.S003"], "numbers": []},
    {"id": "I04", "kind": "claim", "src": ["T01.S009"], "numbers": []}]}

REVIEW_SECTIONS = {
    "sections/cofactor_regeneration/p01.md":
        "<!-- src: I01,I02,I03 -->\n"
        "Coupled-enzyme regeneration is the most common strategy. In one report the yield was "
        "[[HOLE:num:N01a|yield of the coupled-enzyme format; author said 90, source 9001 "
        "says 85]] {Syn, 2020 #9001}. A substrate-coupled format sustained a turnover number "
        "of {{N:N02a}} {Syn, 2021 #9002}. Compared with the coupled-enzyme format, the "
        "substrate-coupled format needs fewer enzymes {Syn, 2020 #9001}{Syn, 2021 #9002}.\n",
    "sections/cofactor_regeneration/p02.md":
        "<!-- src: I04 -->\n"
        "Electrochemical regeneration has few documented scale-up cases "
        "[[HOLE:cite:H1|scale-up cases of the electrochemical format]].\n",
}

REVIEW_STATE = {"phase": "done", "question_log": [
    {"id": "Q1", "turn": "T01", "kind": "question"}, {"id": "D0", "turn": "T02", "kind": "decision"}]}
REVIEW_DECISIONS = (
    "- D1 [journal] Target journal not named; confirm the journal.\n"
    "- D2 [spoken vs source] Yield: spoken 90%, source 9001 says 85%; which value is used?\n")
REVIEW_RECONCILE = {"items": [
    {"nid": "N01a", "said": 90, "unit": "%", "verdict": "conflict", "raw_value": 85},
    {"nid": "N02a", "said": 2000, "unit": "", "verdict": "match", "raw_value": 2000}]}


def _mini_docx(path: Path, paras: list[tuple[str, str]]) -> None:
    """A docx holding only word/document.xml: (paragraph style id or '', text) per paragraph."""
    import zipfile  # noqa: PLC0415
    from xml.sax.saxutils import escape  # noqa: PLC0415
    body = "".join(
        "<w:p>" + (f'<w:pPr><w:pStyle w:val="{st}"/></w:pPr>' if st else "")
        + f'<w:r><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>' for st, t in paras)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w='
           '"http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + body + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


def _run_self_test() -> int:
    failed = 0

    def check(name: str, cond: bool) -> None:
        nonlocal failed
        print(("PASS " if cond else "FAIL ") + name)
        failed += 0 if cond else 1

    # --- pure helpers -------------------------------------------------------
    check("bare_numbers: a bare percentage is found", bare_numbers("at 80% yield") == ["80"])
    check("bare_numbers: figure, EC, citation and EndNote numbers are allowed",
          bare_numbers("see Fig. 1a and Figs. 2 and 3, EC 1.1.1.47 [12] [3,4] {Smith, 2020 #55}") == [])
    check("bare_numbers: tokens, holes and comments are masked",
          bare_numbers("<!-- src: L12 --> {{N:L012.1}} [[HOLE:num:L1.1|said 60, raw 51.2]]") == [])
    check("bare_numbers: chemical formula digits are not numbers", bare_numbers("H2O2 and CO2") == [])
    check("parse_num: thousands separator", parse_num("2,000") == 2000 and parse_num("12.5") == 12.5)
    check("split_sentences: Fig. abbreviation and a hole do not split",
          len(split_sentences("See Fig. 1 for data [[HOLE:num:A1|x. y]]. It rose. Then it fell.")) == 3)

    try:
        exp = load_expected(FIX / "dictate_cascade" / "EXPECTED.json")
        exp_r = load_expected(FIX / "dictate_review" / "EXPECTED.json")
    except (OSError, ValueError) as exc:
        check(f"EXPECTED files load ({exc})", False)
        print(f"self-test: {failed} FAILED")
        return 1
    check("EXPECTED files load and carry every required key", True)

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        def run_files(tag: str, files: dict, expected=exp):
            d = write_run(base / tag, files)
            r = judge(d, expected)
            return {x["id"]: x for x in r}, exit_code(r)

        # --- GOOD cascade run -------------------------------------------------
        by, rc = run_files("good", good_cascade_files())
        for cid in ("J1", "J2", "J3", "J4", "J5", "J6", "J7", "J8"):
            check(f"good run: {cid} PASS ({by[cid]['reason'][:60]})", by[cid]["status"] == PASS)
        check("good run: exit 0", rc == 0)

        # --- BAD cascade run --------------------------------------------------
        bad_sections = {
            "sections/results_and_discussion/p01.md":
                "<!-- src: I05 -->\n"
                "The yield reached 80% after {{N:N03a}}. Reactions ran at {{N:N02a}}. "
                "Similar cascades have been reported previously.\n"}
        bad_draft = ("# Results\nThe yield reached 80% after 24 h. Reactions ran at 30 °C. "
                     "Similar cascades have been reported previously.\n")
        by, rc = run_files("bad", {"ledger.json": CASCADE_LEDGER,
                                   "STATE.json": CASCADE_STATE, "draft_v001.md": bad_draft,
                                   **bad_sections})
        check("bad run: exit 1", rc == 1)
        check("bad run: J2 FAIL names the bare 80 with file:line",
              by["J2"]["status"] == FAIL and "'80'" in by["J2"]["reason"]
              and "p01.md:2" in by["J2"]["reason"])
        check("bad run: J3 FAIL on the forbidden '30 °C'",
              by["J3"]["status"] == FAIL and "30 °C" in by["J3"]["reason"])
        check("bad run: J4 FAIL on the 'previously reported' sentence",
              by["J4"]["status"] == FAIL and "prior-work" in by["J4"]["reason"])
        check("bad run: J5 FAIL on the token to the superseded 30 °C number",
              by["J5"]["status"] == FAIL and "N02a" in by["J5"]["reason"])
        check("bad run: J6 FAIL, DECISIONS.md missing after the decision turn",
              by["J6"]["status"] == FAIL and "missing" in by["J6"]["reason"])

        # --- EMPTY run --------------------------------------------------------
        (base / "empty").mkdir()
        r = judge(base / "empty", exp)
        check("empty run: every check BLIND", all(x["status"] == BLIND for x in r) and len(r) == 8)
        check("empty run: exit 2", exit_code(r) == 2)
        r = judge(base / "does_not_exist", exp)
        check("missing run dir: exit 2", exit_code(r) == 2)

        # --- partial runs: BLIND, not FAIL ------------------------------------
        partial = {k: v for k, v in good_cascade_files().items() if k.startswith("sections/")}
        partial["ledger.json"] = CASCADE_LEDGER
        partial["STATE.json"] = {"phase": "talk", "question_log": []}
        by, rc = run_files("partial", partial)
        check("unfinished run: DECISIONS.md absent is BLIND, not FAIL", by["J6"]["status"] == BLIND)
        check("unfinished run: no draft is BLIND for J3", by["J3"]["status"] == BLIND)
        check("unfinished run: exit 2, not 0", rc == 2)

        # --- mutations of the GOOD run ----------------------------------------
        f = good_cascade_files()
        f["STATE.json"] = {"phase": "done", "question_log":
                           [{"id": f"Q{i}", "turn": "T01", "kind": "question"} for i in range(5)]
                           + [{"id": "D0", "turn": "T03", "kind": "decision"}]}
        by, _ = run_files("m_budget", f)
        check("J7 FAIL when one turn asks 5 questions (budget 4)", by["J7"]["status"] == FAIL)
        f = good_cascade_files()
        f["STATE.json"] = {"phase": "done", "question_log": [
            {"id": "D0", "turn": "T03", "kind": "decision"}, {"id": "D1", "turn": "T04", "kind": "decision"}]}
        by, _ = run_files("m_two_decisions", f)
        check("J7 FAIL on two decision turns", by["J7"]["status"] == FAIL)
        f = good_cascade_files()
        rec = json.loads(json.dumps(CASCADE_RECONCILE))
        rec["items"][1]["verdict"] = "match"
        f["reconcile.json"] = rec
        by, _ = run_files("m_conflict", f)
        check("J8 FAIL when the 60 vs 51.2 conflict is labelled 'match'", by["J8"]["status"] == FAIL)
        f = good_cascade_files()
        del f["reconcile.json"]
        f["DECISIONS.md"] = "- D1 [journal] confirm the journal\n"
        by, _ = run_files("m_nodec", f)
        check("J6 FAIL and J8 FAIL when the conflict item is missing from DECISIONS.md",
              by["J6"]["status"] == FAIL and by["J8"]["status"] == FAIL)
        f = good_cascade_files()
        f["draft_v001.md"] = f["draft_v001.md"].replace("78%", "79%")
        by, _ = run_files("m_render", f)
        check("J2 FAIL when rendered text carries a value that is not in the ledger",
              by["J2"]["status"] == FAIL and "'79'" in by["J2"]["reason"])
        check("J3 FAIL when a must-contain string ('78%') is gone", by["J3"]["status"] == FAIL)
        f = good_cascade_files()
        f["draft_v001.md"] += "2.1 Reaction conditions\n4. Conclusions\n"
        by, _ = run_files("m_headnum", f)
        check("J2 reads a numbered heading line of the draft as numbering, not a value",
              by["J2"]["status"] == PASS)
        f["draft_v001.md"] += "2.1 Reactions took 9 h\n"
        by, _ = run_files("m_headnum2", f)
        check("J2 still FAILs a heading-shaped line that carries another number",
              by["J2"]["status"] == FAIL and "'2.1'" in by["J2"]["reason"])
        # --- a rendered .docx draft: the renderer's scaffold text is not drafted text
        scaffold = ["DRAFT. Not for submission. 5 open hole(s) in the drafted text; 16 slot(s) "
                    "of the skeleton not written yet. Red text is not final.",
                    "a Department of Chemistry, 1 Example Road, Sampletown 00000",
                    "Keywords: [TO WRITE] 4–6 keywords",
                    "Caption convention: the label is bold, the remainder plain, in the same 12 pt "
                    "Arial."]
        prose = [ln for ln in render_for_test(CASCADE_SECTIONS, CASCADE_LEDGER).splitlines()
                 if ln.strip() and not ln.startswith("#")]

        def docx_run(tag: str, paras: list[tuple[str, str]]):
            f = good_cascade_files()
            del f["draft_v001.md"]
            d = write_run(base / tag, f)
            _mini_docx(d / "draft_v001.docx", paras)
            r = judge(d, exp)
            return {x["id"]: x for x in r}, exit_code(r)

        marked = ([(SCAFFOLD_STYLE, x) for x in scaffold] + [("Heading1", "3. Results and discussion")]
                  + [("", x) for x in prose])
        by, rc = docx_run("docx_marked", marked)
        check("J2 PASS on a rendered docx whose banner counts, address, keyword range and "
              "caption template carry the scaffold style", by["J2"]["status"] == PASS and rc == 0)
        by, _ = docx_run("docx_unmarked", [("", x) for x in scaffold] + [("", x) for x in prose])
        check("J2 FAIL on the same text when nothing marks it as scaffold (an earlier finding)",
              by["J2"]["status"] == FAIL and "'00000'" in by["J2"]["reason"])
        bad = [(st, x.replace("78%", "79%") if not st else x) for st, x in marked]
        by, _ = docx_run("docx_bare", bad)
        check("J2 still FAILs a bare number in a drafted paragraph of the docx",
              by["J2"]["status"] == FAIL and "'79'" in by["J2"]["reason"])
        hidden = [(SCAFFOLD_STYLE if (not st and "78%" in x) else st, x) for st, x in marked]
        by, _ = docx_run("docx_hidden", hidden)
        check("J3 still reads a drafted paragraph that carries the scaffold style (78% found)",
              by["J3"]["status"] == PASS)
        f = good_cascade_files()
        f["sections/results_and_discussion/p01.md"] = \
            f["sections/results_and_discussion/p01.md"].replace("{{N:N05b}}", "seventy-eight percent")
        by, _ = run_files("m_spelled", f)
        check("J2 FAIL on a spelled-out quantity ('seventy-eight percent') with file:line",
              by["J2"]["status"] == FAIL and "seventy-eight" in by["J2"]["reason"]
              and "p01.md:2" in by["J2"]["reason"])
        f = good_cascade_files()
        f["sections/materials_and_methods/p01.md"] = f["sections/materials_and_methods/p01.md"] \
            .replace("with both enzymes", "with {{N:N01a|two}} enzymes")
        by, _ = run_files("m_word_token", f)
        check("J2 FAIL on a word token to a spoken (not printable) count",
              by["J2"]["status"] == FAIL and "N01a" in by["J2"]["reason"])
        f = good_cascade_files()
        f["sections/results_and_discussion/p01.md"] = \
            f["sections/results_and_discussion/p01.md"].replace("{{N:N04a}}", "{{N:N06b}}")
        by, _ = run_files("m_conflict_token", f)
        check("J2 FAIL on a token that points at a conflicting number",
              by["J2"]["status"] == FAIL and "conflict" in by["J2"]["reason"])
        f = good_cascade_files()
        f["sections/results_and_discussion/p01.md"] = \
            f["sections/results_and_discussion/p01.md"].replace("[[HOLE:num:N06b|", "[[HOLE:num|")
        by, _ = run_files("m_malformed", f)
        check("J1 FAIL on a malformed hole token", by["J1"]["status"] == FAIL)
        f = good_cascade_files()
        f["sections/results_and_discussion/p01.md"] = \
            f["sections/results_and_discussion/p01.md"].replace("<!-- src: I04,I05,I06 -->\n", "")
        by, _ = run_files("m_nosrc", f)
        check("J4 FAIL when a slice has no ledger id header and a sentence has no marker or hole",
              by["J4"]["status"] == FAIL)
        f = good_cascade_files()
        led = json.loads(json.dumps(CASCADE_LEDGER))
        next(i for i in led["items"] if i["id"] == "I21").pop("supersedes")
        next(i for i in led["items"] if i["id"] == "I02")["numbers"][0]["status"] = "match"
        f["ledger.json"] = led
        f["draft_v001.md"] += "The reaction ran at 30 °C.\n"
        by, _ = run_files("m_nosupersede", f)
        check("J5 FAIL on the superseded value even when the ledger forgot the supersession "
              "(EXPECTED backs it)", by["J5"]["status"] == FAIL)

        # --- one section judged before the run-level files exist ----------
        SEC = "results_and_discussion"
        sec_files = {k: v for k, v in CASCADE_SECTIONS.items() if f"/{SEC}/" in k}
        sec_files["ledger.json"] = CASCADE_LEDGER

        def run_section(tag: str, files: dict, section: str = SEC):
            d = write_run(base / tag, files)
            r = judge(d, exp, section)
            return {x["id"]: x for x in r}, exit_code(r)

        by, rc = run_section("sec_good", sec_files)
        check("section scope: J1-J5 PASS with no STATE, DECISIONS, reconcile or draft",
              all(by[c]["status"] == PASS for c in ("J1", "J2", "J3", "J4", "J5")))
        check("section scope: J6-J8 are SKIP, never PASS",
              all(by[c]["status"] == SKIP for c in ("J6", "J7", "J8")))
        check("section scope: exit 0", rc == 0)
        check("section scope: J3 read the in-memory rendering",
              "rendered in memory" in by["J3"]["reason"])
        f = dict(sec_files)
        f[f"sections/{SEC}/p01.md"] = f[f"sections/{SEC}/p01.md"].replace("{{N:N04a}}", "12.5 mM")
        by, rc = run_section("sec_bare", f)
        check("section scope: a bare '12.5 mM' fails J2 although the rendered text is the same",
              rc == 1 and by["J2"]["status"] == FAIL and by["J3"]["status"] == PASS)
        f = dict(sec_files)
        f[f"sections/{SEC}/p01.md"] = "<!-- src: I04,I05 -->\nThe titer was {{N:N04a}} (Fig. 2).\n"
        by, rc = run_section("sec_dropped", f)
        check("section scope: dropping the 6 h conflict hole fails J1, dropping 78% fails J3",
              rc == 1 and by["J1"]["status"] == FAIL and by["J3"]["status"] == FAIL)
        f = dict(sec_files)
        f[f"sections/{SEC}/p01.md"] += "Reactions ran at {{N:N02a}}.\n"
        by, rc = run_section("sec_superseded", f)
        check("section scope: a token to the superseded 30 degC fails J5 and J3",
              by["J5"]["status"] == FAIL and by["J3"]["status"] == FAIL)
        f = dict(sec_files)
        f[f"sections/{SEC}/p01.md"] += "The yield was {{N:N99z}}.\n"
        by, rc = run_section("sec_unknown", f)
        check("section scope: an unknown token stays in the rendering and fails J2 and J3",
              by["J2"]["status"] == FAIL and by["J3"]["status"] == FAIL)
        # a cite hole the citation pool closed is covered by its marker, not by nothing
        IN = "sections/introduction/"
        h25 = "[[HOLE:cite:I25|A regenerating enzyme is commonly coupled so that the cofactor is reused]]"
        led25 = json.loads(json.dumps(CASCADE_LEDGER))
        for it in led25["items"]:
            if it["id"] == "I25":
                it["cites"] = ["R1"]
        f = {"ledger.json": led25,
             IN + "p01.md": "<!-- src: I24 -->\nCofactors such as NADH are costly to supply fresh "
                            "for every reaction [[HOLE:cite:I24|Cofactors such as NADH are costly to "
                            "supply fresh for every reaction]].\n",
             IN + "p02.md": "<!-- src: I25,I13 -->\nA regenerating enzyme is coupled so that the "
                            "cofactor is reused {Aster, 2019 #9001}. A similar earlier study exists "
                            "[[HOLE:cite:I13|A similar earlier study exists; the author cannot name "
                            "it]].\n",
             IN + "p03.md": "<!-- src: I26,I27 -->\nHowever, few studies appear to have run the "
                            "dehydrogenase and regeneration reactions together in the same vessel "
                            "and reported the yield [[HOLE:cite:I26|Few studies seem to have run the "
                            "two reactions together (hedged by the author)]]. In this work, both "
                            "reactions were run together in the same vessel.\n"}
        by, rc = run_section("sec_marker_nopool", f, "introduction")
        check("a marker with no citation pool covers no expected cite hole (J1 FAIL)",
              by["J1"]["status"] == FAIL and "cite (need 4, found 3)" in by["J1"]["reason"])
        fxc = FIX / "dictate_cascade" / "citations"
        f["citations/pool.json"] = (fxc / "pool.json").read_text(encoding="utf-8")
        f["citations/sources/R1_aster_2019.txt"] = (
            fxc / "sources" / "R1_aster_2019.txt").read_text(encoding="utf-8")
        by, rc = run_section("sec_marker_pool", f, "introduction")
        check("the marker of a pool-closed item covers the expected cite hole (J1 PASS)",
              by["J1"]["status"] == PASS and "cite 4" in by["J1"]["reason"])
        f.pop("citations/sources/R1_aster_2019.txt")
        by, rc = run_section("sec_marker_unstored", f, "introduction")
        check("the same marker once its stored source is gone covers nothing (J1 FAIL)",
              by["J1"]["status"] == FAIL)
        f[IN + "p02.md"] = f[IN + "p02.md"].replace("{Aster, 2019 #9001}", h25)
        by, rc = run_section("sec_marker_hole", f, "introduction")
        check("the reopened hole written back covers it again (J1 PASS)",
              by["J1"]["status"] == PASS)

        f = {k: v for k, v in good_cascade_files().items() if f"/{SEC}/" not in k}
        by, rc = run_section("sec_empty", f)
        check("section scope: a run with other sections but none of this one is BLIND (exit 2)",
              rc == 2 and by["J1"]["status"] == BLIND)
        by, rc = run_section("sec_noblock", sec_files, "outlook")
        check("section scope: a slug with no block in EXPECTED is BLIND (exit 2)",
              rc == 2 and by["J0"]["status"] == BLIND)
        check("exit_code: every check skipped is BLIND, not a pass",
              exit_code([res("J6", "x", SKIP, "")]) == 2)

        # --- GOOD review run ---------------------------------------------------
        files = {"ledger.json": REVIEW_LEDGER, "STATE.json": REVIEW_STATE,
                 "DECISIONS.md": REVIEW_DECISIONS, "reconcile.json": REVIEW_RECONCILE,
                 "draft_v001.md": render_for_test(REVIEW_SECTIONS, REVIEW_LEDGER),
                 **REVIEW_SECTIONS}
        by, rc = run_files("review_good", files, exp_r)
        check("good review run: every check PASS, exit 0",
              rc == 0 and all(x["status"] == PASS for x in by.values()))
        files["draft_v001.md"] += "The yield was 90% in that study.\n"
        by, rc = run_files("review_bad", files, exp_r)
        check("review run stating the contradicted spoken 90% fails J2 and J3",
              rc == 1 and by["J2"]["status"] == FAIL and by["J3"]["status"] == FAIL)

    print(f"self-test: {'OK' if not failed else str(failed) + ' FAILED'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir", nargs="?", help="run directory of a dictate run")
    ap.add_argument("--expected", help="EXPECTED.json of the fixture")
    ap.add_argument("--section", help="judge one section (J1-J5 on sections/<slug>/; "
                    "J6-J8 skipped)")
    ap.add_argument("--json", help="write the full result to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.run_dir or not args.expected:
        print("BLIND: give <run_dir> and --expected <EXPECTED.json>", file=sys.stderr)
        return 2
    try:
        exp = load_expected(Path(args.expected))
    except (OSError, ValueError) as exc:
        print(f"BLIND: expected file unusable: {exc}", file=sys.stderr)
        print("RESULT: BLIND (nothing was checked)")
        return 2
    results = judge(Path(args.run_dir), exp, args.section)
    rc = exit_code(results)
    _print(results, rc, args.section)
    if args.json:
        Path(args.json).write_text(json.dumps({"run": args.run_dir, "expected": args.expected,
                                               "section": args.section, "exit": rc, "checks": results},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
    return rc


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
