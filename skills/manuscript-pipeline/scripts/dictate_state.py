#!/usr/bin/env python3
"""Slice state of a dictate run: what is done, what comes next, and the lane that does it.

The truth is the run directory, not a memory of it: every command recomputes the state
from `ledger.json`, the slices on disk and the last gate record (`dictate_gate.py`).

    dictate_state.py status <run>            the board, read-only
    dictate_state.py next <run>              ONE line: the next action and its target
    dictate_state.py gate <run>              run both gates, write gate.json and the
                                             `sections` / `slices` / `drafted` keys of STATE.json
    dictate_state.py contract <run> --section <slug> [--slice pNN.md] [--out FILE]
                                             the whole prompt of the drafting lane
    dictate_state.py drive <run> [--max-lanes 3] [--model sonnet] [--dry-run]
                                             next -> contract -> one fresh lane -> gate, repeated

Definition of done
    slice    on disk, and PASS on both gates against the ledger as it is now
             (grounding: draft_ground.py; plan and holes: dictate_packet.py --check),
             with the items it rests on unchanged since its text was gated
    section  at least one slice, every slice done, no slice of the last gate record missing,
             and the section verdict of the packet not failing
    run      "drafted" when every draftable section is done. Open holes do not block
             "drafted": they are the author's decisions and block only "final"
             (hole_check.py --mode final).
A section is draftable when a packet can be built for it (dictate_packet.SECTION_SLOTS):
the ledger holds items under its slots, or, for a derived section (conclusions, abstract,
highlights, cover_letter), items the other sections ground that it can draw. Each part of
the paper is wanted once, under its default slug unless another slug of the same part is
already on disk (the Results part defaults to the merged results_and_discussion, decision
4). A section whose slots hold items but whose packet cannot be built is listed as waiting.

Next actions (first section in DRAFT order that is not done: introduction, experimental,
results, then the derived sections, which restate what the earlier ones ground)
    cite-loop                     the ledger has cite holes, a section that carries them has
                                  no slice yet, and the run has no citation pool: candidates
                                  are collected BEFORE such a section is drafted (design rule
                                  2.3, A70 order; dictate_cite.py init / needs / ingest). The
                                  driver stops here: supplying sources is not a lane's job
    resolve-citations             the pool closes a cite hole the ledger does not record yet
                                  (named before any section action), or a recorded citation
                                  lost its stored source (named after the section actions,
                                  which already redraft the paragraph with the hole): the
                                  driver runs `dictate_cite.py resolve --apply` (no lane)
    draft-section <slug>          the section has no slice
    redraft-slice <rel>           the slice is missing, stale or failed
    fix-section <slug>            every slice passes but the section does not
                                  (an item no paragraph uses, a required hole dropped)
    gate                          everything passes in memory; the record on disk is old
    done                          drafted, and the record on disk says so

The lane is a fresh headless process that knows only its contract. Default command:
`claude -p "<read the contract file>" --model <model> --permission-mode acceptEdits`. Override with the
environment variable DICTATE_LANE_CMD (a command line; the contract path is appended).

Exit: 0 drafted (status, next, gate, drive) / contract written | 1 work is pending, or the
      drive stopped before the run was drafted | 2 BLIND: no run, no ledger, unreadable
      state, or a section with no packet. Exit 2 is never a pass.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hole_check  # noqa: E402
import dictate_gate as gate  # noqa: E402
import dictate_packet as dp  # noqa: E402
import dictate_cite as dc  # noqa: E402

# Drafting order: a derived section comes after every section it draws from. A slug outside
# it sorts last.
DRAFT_ORDER = ("introduction", "materials_and_methods", "experimental_section", "methods",
               "results_and_discussion", "results", "discussion", "conclusions", "abstract",
               "highlights", "cover_letter")
# One slug per part of the paper is wanted; the first slug of a part is its default.
PARTS = (("introduction",), ("materials_and_methods",),
         ("results_and_discussion", "results", "discussion"), ("conclusions",), ("abstract",),
         ("highlights",), ("cover_letter",))
STALE_CODES = {"STALE-DEPS", "TOKEN-SUPERSEDED", "TOKEN-NOT-PRINTABLE"}
LANE_TIMEOUT_S = 1200


class Blind(Exception):
    """The state of the run cannot be judged."""


# --------------------------------------------------------------------------- #
# the board
# --------------------------------------------------------------------------- #
def _order(slug: str) -> tuple:
    return (DRAFT_ORDER.index(slug) if slug in DRAFT_ORDER else len(DRAFT_ORDER), slug)


def _load_json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"{what} unreadable ({type(exc).__name__}: {exc})") from exc


def _has_items(ledger_data: dict, prefixes: tuple) -> bool:
    superseded: set[str] = set()
    items = [it for it in ledger_data.get("items") or [] if isinstance(it, dict)]
    for it in items:
        sup = it.get("supersedes") or []
        superseded.update([sup] if isinstance(sup, str) else sup)
    return any(str(it.get("slot", "")).startswith(prefixes) and it.get("id") not in superseded
               for it in items)


def board(run_dir: Path) -> dict:
    """The state of the run, computed now. Raises Blind."""
    if not run_dir.is_dir():
        raise Blind(f"run directory not found: {run_dir}")
    ledger_path = run_dir / "ledger.json"
    if not ledger_path.is_file():
        raise Blind(f"ledger not found: {ledger_path}")
    ledger_data = _load_json(ledger_path, "ledger.json")
    if not isinstance(ledger_data, dict) or not isinstance(ledger_data.get("items"), list):
        raise Blind("ledger.json has no items list")
    try:
        previous = gate.load_record(run_dir)
    except gate.Blind:
        previous = None
    files = gate.slice_files(run_dir)
    try:
        fresh = gate.build_record(run_dir, previous) if files else {"slices": {}, "sections": {}}
    except gate.Blind as exc:
        if "hold no text" not in str(exc):
            raise Blind(str(exc)) from exc
        fresh = {"slices": {rel: {"result": "FAIL", "findings": ["EMPTY"]} for rel in files},
                 "sections": {}}
    try:
        on_disk_clean = bool(files) and not gate.verify(run_dir)[0]
    except gate.Blind:
        on_disk_clean = False

    on_disk = {rel.split("/")[1] for rel in files}
    recorded = {rel.split("/")[1] for rel in (previous or {}).get("slices", {})}
    try:
        dp.load_settings(run_dir)  # an unreadable reconcile.json stops the board here
    except dp.Blind as exc:
        raise Blind(str(exc)) from exc
    draftable = {s for s in dp.SECTION_SLOTS if dp.draftable(run_dir, ledger_data, s)}
    wanted = set(on_disk) | recorded
    for part in PARTS:  # merged Results by default (dictate_design decision 4)
        if not wanted & set(part) and part[0] in draftable:
            wanted.add(part[0])
    waiting = sorted((s for s, slots in dp.SECTION_SLOTS.items()
                      if s not in wanted and s not in draftable
                      and _has_items(ledger_data, tuple(slots))), key=_order)

    sections = []
    for slug in sorted(wanted, key=_order):
        rels = [r for r in files if r.split("/")[1] == slug]
        nums = sorted(int(re.sub(r"\D", "", r.rsplit("/", 1)[1])) for r in rels)
        missing = {r for r in (previous or {}).get("slices", {})
                   if r.split("/")[1] == slug and r not in files}
        if nums:  # a hole in the numbering is a missing slice even with no record
            missing |= {f"sections/{slug}/p{n:02d}.md" for n in range(1, max(nums))
                        if n not in nums}
        rows = []
        for rel in sorted(set(rels) | missing):
            if rel in missing:
                rows.append({"rel": rel, "status": "missing", "findings": []})
                continue
            row = fresh["slices"][rel]
            if row["result"] == "PASS":
                status = "pass"
            else:
                status = "stale" if set(row["findings"]) & STALE_CODES else "fail"
            rows.append({"rel": rel, "status": status, "findings": list(row["findings"])})
        packet = fresh["sections"].get(slug) or {"packet": "n/a", "findings": [], "detail": []}
        if not rels and not missing:
            status = "empty"
        elif all(r["status"] == "pass" for r in rows) and packet["packet"] != "FAIL":
            status = "done"
        else:
            status = "open"
        holes = 0
        for rel in rels:
            try:
                lines = files[rel].read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                lines = []
            holes += sum(1 for h in hole_check.scan_text(lines, rel)[0]
                         if h.get("dialect") == "canonical")
        sections.append({"slug": slug, "status": status, "slices": rows, "holes": holes,
                         "packet": packet["packet"], "packet_detail": list(packet["detail"]),
                         "draftable": slug in dp.SECTION_SLOTS})
    drafted = bool(sections) and all(s["status"] == "done" for s in sections)
    return {"run": str(run_dir), "sections": sections, "waiting": waiting,
            "drafted": drafted, "record_fresh": on_disk_clean,
            "citations": _citations(run_dir, ledger_data, sections)}


def _citations(run_dir: Path, ledger_data: dict, sections: list[dict]) -> dict:
    """The run's cite holes against its pool (dictate_cite.py), for next and the board."""
    try:
        cb = dc.cite_board(run_dir, ledger_data)
    except dc.Blind as exc:
        raise Blind(str(exc)) from exc
    slots = [str(it.get("slot", "")) for it in dc.cite_items(ledger_data)]
    empty_with_cites = [s["slug"] for s in sections if s["status"] == "empty"
                        and any(sl.startswith(dp.SECTION_SLOTS.get(s["slug"], ("\0",)))
                                for sl in slots)]
    rows = cb["holes"]
    return {"pool": cb["pool"], "holes": len(rows),
            "closed": sum(r["state"] == "CLOSED" for r in rows),
            "pending_close": cb["pending_close"], "pending_reopen": cb["pending_reopen"],
            "loop_needed_before": empty_with_cites[0] if (not cb["pool"] and rows
                                                          and empty_with_cites) else None}



def next_action(b: dict) -> dict:
    """{action, target, why} for the first thing that is not done."""
    c = b.get("citations") or {}
    if c.get("loop_needed_before"):
        return {"action": "cite-loop", "target": "",
                "why": f"{c['holes']} cite hole(s) and no citation pool: collect candidates "
                       f"before {c['loop_needed_before']} is drafted (dictate_cite.py init, "
                       "needs, ingest, resolve --apply)"}
    if c.get("pending_close"):
        return {"action": "resolve-citations", "target": "",
                "why": "the citation pool closes " + ", ".join(c["pending_close"])
                       + ": dictate_cite.py resolve --apply"}
    for s in b["sections"]:
        if s["status"] == "done":
            continue
        if s["status"] == "empty":
            return {"action": "draft-section", "target": s["slug"], "why": "no slice yet"}
        for want in ("missing", "stale", "fail"):
            for row in s["slices"]:
                if row["status"] == want:
                    why = want + (": " + ", ".join(row["findings"]) if row["findings"] else "")
                    return {"action": "redraft-slice", "target": row["rel"], "why": why}
        return {"action": "fix-section", "target": s["slug"],
                "why": "; ".join(s["packet_detail"]) or "the section verdict fails"}
    if not b["sections"]:
        return {"action": "done", "target": "", "why": "no section of this run can be drafted yet"}
    if c.get("pending_reopen"):
        return {"action": "resolve-citations", "target": "",
                "why": "a citation lost its stored source: " + ", ".join(c["pending_reopen"])
                       + " is a cite hole again; the ledger still names the source"}
    if not b["record_fresh"]:
        return {"action": "gate", "target": "", "why": "every slice passes; gate.json is not "
                                                      "the record of this state"}
    return {"action": "done", "target": "", "why": "every draftable section is done"}


def _exit_code(b: dict, act: dict) -> int:
    if not b["sections"]:
        return 2
    return 0 if act["action"] == "done" else 1


def print_board(b: dict) -> None:
    for s in b["sections"]:
        n_pass = sum(1 for r in s["slices"] if r["status"] == "pass")
        print(f"{s['status']:<6} {s['slug']:<26} {n_pass}/{len(s['slices'])} slice(s) pass, "
              f"{s['holes']} hole(s), packet {s['packet']}")
        for r in s["slices"]:
            if r["status"] != "pass":
                print(f"       {r['status']:<8} {r['rel']}  {', '.join(r['findings'])}".rstrip())
        if s["packet"] == "FAIL":
            for d in s["packet_detail"]:
                print(f"       section  {d}")
    if b["waiting"]:
        print("waiting (ledger items exist, the packet cannot be built yet): "
              + ", ".join(b["waiting"]))
    if not b["sections"]:
        print("no section of this run can be drafted: the ledger holds no item for a "
              "section with a packet")
    c = b.get("citations") or {}
    if c.get("holes"):
        print(f"citations: {c['holes']} cite hole(s), {c['closed']} closed by the pool"
              + ("" if c["pool"] else "; no citation pool in this run"))


def print_next(act: dict) -> None:
    print(f"NEXT {act['action']}" + (f" {act['target']}" if act["target"] else "")
          + f"  ({act['why']})")


# --------------------------------------------------------------------------- #
# gate: record + STATE.json
# --------------------------------------------------------------------------- #
def _write_json(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".state_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def run_gate(run_dir: Path, accept_deps: bool = False) -> dict:
    """Write gate.json (when there is a slice) and the state keys; return the new board."""
    state_path = run_dir / "STATE.json"
    state = _load_json(state_path, "STATE.json") if state_path.is_file() else {}
    if not isinstance(state, dict):
        raise Blind("STATE.json is not an object")
    board(run_dir)  # raises Blind before anything is written
    if gate.slice_files(run_dir):
        try:
            previous = gate.load_record(run_dir)
        except gate.Blind:
            previous = None
        try:
            gate.write_record(run_dir, gate.build_record(run_dir, previous, accept_deps))
        except gate.Blind as exc:
            raise Blind(str(exc)) from exc
    b = board(run_dir)
    state["sections"] = [{"slug": s["slug"], "status": s["status"], "holes": s["holes"],
                          "packet": s["packet"]} for s in b["sections"]]
    state["slices"] = {r["rel"]: r["status"] for s in b["sections"] for r in s["slices"]}
    state["drafted"] = b["drafted"]
    c = b.get("citations") or {}
    state["citations"] = {"pool": c.get("pool", False), "cite_holes": c.get("holes", 0),
                          "closed": c.get("closed", 0)}
    _write_json(state_path, state)
    return b


# --------------------------------------------------------------------------- #
# the spawn contract
# --------------------------------------------------------------------------- #
def _plan_brief(run_dir: Path, slug: str) -> str:
    plan = next((p for p in (run_dir / "ARGUMENT_PLAN.yaml", run_dir / "ARGUMENT_PLAN.yml")
                 if p.is_file()), None)
    if plan is None:
        return "(no ARGUMENT_PLAN.yaml in the run: the packet alone decides the content)"
    r = subprocess.run([sys.executable, str(HERE / "argument_plan.py"), "brief", "--plan",
                        str(plan), "--plan-only", slug], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return f"(the plan could not be briefed for this section: {(r.stdout or r.stderr).strip()[:200]})"
    return r.stdout.strip()


def contract(run_dir: Path, slug: str, only: str | None = None) -> str:
    """The whole prompt of one lane: packet, plan brief, section state, the task."""
    if slug not in dp.SECTION_SLOTS:
        raise Blind(f"no packet for section {slug!r} yet (known: "
                    + ", ".join(sorted(dp.SECTION_SLOTS)) + ")")
    try:
        packet = dp.build_for_run(run_dir, slug)
    except dp.Blind as exc:
        raise Blind(str(exc)) from exc
    b = board(run_dir)
    sec = next((s for s in b["sections"] if s["slug"] == slug), None)
    rows = sec["slices"] if sec else []
    state = "\n".join(f"- `{Path(r['rel']).name}`: {r['status']}"
                      + (f" ({', '.join(r['findings'])})" if r["findings"] else "")
                      for r in rows) or "(no slice yet)"
    if sec and sec["packet"] == "FAIL":
        state += "\n- section: " + "; ".join(sec["packet_detail"])
    if only:
        name = Path(only).name
        if not gate.SLICE_RE.fullmatch(name):
            raise Blind(f"not a slice name: {only}")
        others = []
        for r in rows:
            p = run_dir / r["rel"]
            if Path(r["rel"]).name != name and p.is_file():
                others.append(f"### {Path(r['rel']).name} ({r['status']})\n```\n"
                              + p.read_text(encoding="utf-8").strip() + "\n```")
        task = (f"Write ONLY `{name}`. It is missing, stale or failed (see the state above). "
                "Every other slice of the section stays byte-identical: do not open them for "
                "writing. The paragraph takes the place its number gives it in the reading "
                "order and carries the items and required holes that no other slice carries.\n\n"
                "The other slices as they are now:\n\n" + ("\n\n".join(others) or "(none)"))
    elif rows:
        task = ("Repair the section. Rewrite the slices that are not `pass` and add or change "
                "what the section-level line names. A slice that passes and needs no change "
                "stays byte-identical.")
    else:
        task = "Write the whole section."
    return (dp.prompt(packet, run_dir).rstrip() + "\n\n## Plan brief for this section\n"
            + _plan_brief(run_dir, slug) + "\n\n## State of the section now\n" + state
            + "\n\n## Your task this time\n" + task + "\n")


# --------------------------------------------------------------------------- #
# the driver
# --------------------------------------------------------------------------- #
def resolve_citations(run_dir: Path) -> list[dict]:
    """dictate_cite.py resolve --apply, in process; prints one line per change."""
    try:
        ledger_data = dc._load_ledger(run_dir)
        changes = dc.resolve(ledger_data, dc.load_run_pool(run_dir, missing_ok=False))
    except dc.Blind as exc:
        raise Blind(str(exc)) from exc
    for c in changes:
        print(f"  resolve-citations: {c['item']} cites {c['have'] or '-'} -> {c['want'] or '-'}")
    if changes:
        dc.apply_resolve(run_dir, ledger_data, changes)
    return changes


def lane_command(contract_path: Path, model: str) -> list[str]:
    custom = os.environ.get("DICTATE_LANE_CMD", "").strip()
    if custom:
        parts = shlex.split(custom, posix=(os.name != "nt"))
        if os.name == "nt":  # non-posix splitting keeps the quotes around a path
            parts = [x[1:-1] if len(x) > 1 and x[0] == x[-1] == '"' else x for x in parts]
        return parts + [str(contract_path)]
    exe = shutil.which("claude") or "claude"
    cmd = [exe, "-p", f"Read the file {contract_path.as_posix()} and do exactly what it says.",
           "--model", model, "--permission-mode", "acceptEdits"]
    return cmd


def drive(run_dir: Path, max_lanes: int, model: str, dry_run: bool) -> int:
    lanes_dir = run_dir / "lanes"
    spawned, last = 0, None
    while True:
        b = board(run_dir)
        act = next_action(b)
        print_next(act)
        if act["action"] == "done":
            return _exit_code(b, act)
        if act["action"] == "gate":
            if dry_run:
                print("  dry run: would write gate.json and STATE.json")
                return 1
            run_gate(run_dir)
            continue
        if act["action"] == "cite-loop":
            print("drive: STOPPED: supply the citation candidates first (a search step, not a "
                  "lane): dictate_cite.py init, needs, ingest, resolve --apply")
            return 1
        key = (act["action"], act["target"])
        if act["action"] == "resolve-citations":
            if dry_run:
                print("  dry run: would run dictate_cite.py resolve --apply")
                return 1
            if key == last:
                print("drive: STOPPED: resolve-citations is still named after it ran")
                return 1
            resolve_citations(run_dir)
            last = key
            continue
        if key == last:
            print(f"drive: STOPPED: a lane ran for `{act['target']}` and it is still not done")
            return 1
        if spawned >= max_lanes:
            print(f"drive: STOPPED: {max_lanes} lane(s) spawned and the run is not drafted")
            return 1
        slug = act["target"].split("/")[1] if act["action"] == "redraft-slice" else act["target"]
        only = act["target"] if act["action"] == "redraft-slice" else None
        text = contract(run_dir, slug, only)
        n = len(list(lanes_dir.glob("lane_*.md"))) + 1 if lanes_dir.is_dir() else 1
        cpath = lanes_dir / f"lane_{n:02d}.md"
        cmd = lane_command(cpath.resolve(), model)
        if dry_run:
            print(f"  dry run: would write {cpath} ({len(text)} chars) and spawn: "
                  + " ".join(cmd[:2]) + " ...")
            return 1
        lanes_dir.mkdir(exist_ok=True)
        cpath.write_text(text, encoding="utf-8", newline="\n")
        print(f"  lane {n}: {act['action']} {act['target']}  (contract {cpath.name})")
        try:
            r = subprocess.run(cmd, cwd=str(run_dir), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=LANE_TIMEOUT_S)
            out, rc = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else ""), r.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            out, rc = f"{type(exc).__name__}: {exc}", -1
        (lanes_dir / f"lane_{n:02d}.out").write_text(out, encoding="utf-8", newline="\n")
        print(f"  lane {n}: exit {rc}, reply in lane_{n:02d}.out")
        spawned += 1
        last = key
        run_gate(run_dir)  # the lane's word is not the verdict: gate what is on disk


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
FAKE_LANE = r"""
import json, re, sys
from pathlib import Path
text = Path(sys.argv[-1]).read_text(encoding="utf-8")
sdir = Path(re.search(r"slice files `([^`]+)/p01\.md`", text).group(1))
canned = json.loads((sdir.parent.parent / "canned.json").read_text(encoding="utf-8"))[sdir.name]
m = re.search(r"Write ONLY `(p\d+\.md)`", text)
names = [m.group(1)] if m else sorted(canned)
sdir.mkdir(parents=True, exist_ok=True)
for n in names:
    (sdir / n).write_text(canned[n], encoding="utf-8")
print("wrote", names)
"""


def _run_self_test() -> int:
    n_fail = 0

    def check(name: str, cond: bool) -> None:
        nonlocal n_fail
        n_fail += not cond
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}")

    def num(nid, value, unit, status):
        return {"nid": nid, "value": value, "unit": unit, "status": status}

    ledger = {"items": [
        {"id": "I01", "kind": "observation", "src": ["T01.S001"], "slot": "results.yield",
         "display": "Fig. 1", "en": "The yield reached 78% after 24 h.",
         "numbers": [num("N01a", 78, "%", "rounding"), num("N01b", 24, "h", "match")]},
        {"id": "I02", "kind": "observation", "src": ["T01.S002"], "slot": "results.titer",
         "display": "Fig. 2", "en": "The titer was 12.5 mM.",
         "numbers": [num("N02a", 12.5, "mM", "match")]},
        {"id": "I03", "kind": "claim", "src": ["T01.S003"], "slot": "discussion.summary",
         "en": "Both steps ran in one pot.", "numbers": []},
        {"id": "I04", "kind": "method", "src": ["T01.S004"], "slot": "methods.conditions",
         "en": "Reactions ran at 37 degC.", "numbers": [num("N04a", 37, "degC", "match")]}]}
    R = "results_and_discussion"
    S = f"sections/{R}/"
    restate = ("<!-- src: I01,I02,I03 -->\nThe yield reached {{N:N01a}} after {{N:N01b}}, and "
               "the titer was {{N:N02a}}. Both steps ran together in a single pot.\n")
    # one canned section per part this ledger can feed (methods and the derived ones too)
    canned = {
        R: {"p01.md": "<!-- src: I01 -->\nThe yield reached {{N:N01a}} after {{N:N01b}} (Fig. 1).\n",
            "p02.md": "<!-- src: I02 -->\nThe titer was {{N:N02a}} (Fig. 2).\n",
            "p03.md": "<!-- src: I03 -->\nBoth steps ran together in a single pot.\n"},
        "materials_and_methods": {"p01.md": "<!-- src: I04 -->\nReactions were run at {{N:N04a}}.\n"},
        "conclusions": {"p01.md": restate},
        "abstract": {"p01.md": restate},
        "highlights": {"p01.md": "<!-- src: I01 -->\nThe yield reached {{N:N01a}} after {{N:N01b}}.\n",
                       "p02.md": "<!-- src: I02 -->\nThe titer was {{N:N02a}}.\n",
                       "p03.md": "<!-- src: I03 -->\nBoth steps ran in a single pot.\n"},
        "cover_letter": {"p01.md": "<!-- src: I01,I02 -->\nWe report a yield of {{N:N01a}} after "
                                   "{{N:N01b}} and a titer of {{N:N02a}}.\n"}}
    every = {f"sections/{sec}/{n}" for sec, files in canned.items() for n in files}

    def make(root: Path, slices=None, led=ledger, others=True) -> Path:
        """A run; `slices` replaces the Results slices, `others` writes the other sections."""
        run = root / "run"
        (run / S).mkdir(parents=True)
        (run / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
        (run / "canned.json").write_text(json.dumps(canned), encoding="utf-8")
        for sec, files in canned.items():
            if sec == R:
                files = canned[R] if slices is None else slices
            elif not others:
                continue
            for name, text in files.items():
                (run / "sections" / sec).mkdir(parents=True, exist_ok=True)
                (run / "sections" / sec / name).write_text(text, encoding="utf-8")
        return run

    def nxt(run: Path) -> tuple:
        a = next_action(board(run))
        return a["action"], a["target"]

    def results_rows(b: dict) -> list:
        return next(s for s in b["sections"] if s["slug"] == R)["slices"]

    def cli(*argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(list(argv))
        return rc, buf.getvalue()

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), slices={}, others=False)
        b = board(run)
        check("every part the ledger can feed is wanted, in drafting order (derived last)",
              [s["slug"] for s in b["sections"]] == ["materials_and_methods", R, "conclusions",
                                                      "abstract", "highlights", "cover_letter"])
        check("nothing is waiting: every part with items has a packet", b["waiting"] == [])
        check("a run with a ledger and no slice: next is the Experimental section",
              nxt(run) == ("draft-section", "materials_and_methods"))
        check("status on it exits 1", cli("status", str(run))[0] == 1)

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), slices={}, others=True)
        check("with the other sections drafted, the empty Results is next "
              "(merged by default)", nxt(run) == ("draft-section", R))

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t))
        check("a run whose every slice passes, with no record: next is gate",
              nxt(run) == ("gate", ""))
        rc, out = cli("gate", str(run))
        state = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        check("gate writes gate.json and the state keys and exits 0",
              rc == 0 and (run / "gate.json").is_file() and state["drafted"] is True
              and state["slices"] == {rel: "pass" for rel in every}
              and all(x["status"] == "done" for x in state["sections"]))
        check("then next is done (exit 0)", cli("next", str(run)) == (0, "NEXT done  (every "
                                                                      "draftable section is done)\n"))
        # THE decisive check
        (run / S / "p02.md").unlink()
        check("deleting one slice makes next name exactly that slice",
              nxt(run) == ("redraft-slice", S + "p02.md"))
        rc, out = cli("next", str(run))
        check("the CLI prints it on one line and exits 1",
              rc == 1 and out.startswith(f"NEXT redraft-slice {S}p02.md  (missing"))
        b = board(run)
        check("the board shows one missing slice and two passing ones",
              [r["status"] for r in results_rows(b)] == ["pass", "missing", "pass"])
        text = contract(run, R, S + "p02.md")
        check("the contract for it names the one file, shows the other slices and the packet",
              "Write ONLY `p02.md`" in text and "### p01.md (pass)" in text
              and "{{N:N02a}}" in text and "## Items of this section" in text
              and "p02.md`: missing" in text)
        (run / S / "p02.md").write_text(canned[R]["p02.md"], encoding="utf-8")
        check("putting the same bytes back needs no lane and no re-gate", nxt(run) == ("done", ""))

        (run / S / "p01.md").write_text("<!-- src: I01 -->\nThe yield reached 78% (Fig. 1).\n",
                                        encoding="utf-8")
        check("a slice that fails the grounding gate is the next target",
              nxt(run) == ("redraft-slice", S + "p01.md"))
        (run / S / "p01.md").write_text(canned[R]["p01.md"], encoding="utf-8")

        led2 = json.loads(json.dumps(ledger))
        led2["items"][1]["numbers"][0]["status"] = "conflict"
        (run / "ledger.json").write_text(json.dumps(led2), encoding="utf-8")
        a = next_action(board(run))
        check("a reconcile that turns a printed value into a conflict stales that slice first",
              (a["action"], a["target"]) == ("redraft-slice", S + "p02.md")
              and a["why"].startswith("stale"))
        led3 = json.loads(json.dumps(ledger))
        led3["items"].append({"id": "I05", "kind": "observation", "src": ["T02.S001"],
                              "slot": "results.rate", "en": "The rate fell later.", "numbers": []})
        (run / "ledger.json").write_text(json.dumps(led3), encoding="utf-8")
        a = next_action(board(run))
        check("a new result item no paragraph uses is fix-section, with the item named",
              (a["action"], a["target"]) == ("fix-section", R) and "I05" in a["why"])
        led4 = json.loads(json.dumps(ledger))
        led4["items"].append({"id": "I06", "kind": "answer", "src": ["T02.S002"],
                              "slot": "front.journal", "en": "later", "numbers": []})
        (run / "ledger.json").write_text(json.dumps(led4), encoding="utf-8")
        check("a ledger change that touches nothing drafted asks only for a re-gate",
              nxt(run) == ("gate", ""))

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), slices={"p01.md": canned[R]["p01.md"], "p03.md": canned[R]["p03.md"]})
        check("a gap in the numbering is a missing slice even with no record",
              nxt(run) == ("redraft-slice", S + "p02.md"))

    # the driver, with a lane that writes canned slices
    fake = Path(tempfile.mkdtemp()) / "fake_lane.py"
    fake.write_text(FAKE_LANE, encoding="utf-8")
    old = os.environ.get("DICTATE_LANE_CMD")
    os.environ["DICTATE_LANE_CMD"] = f'"{sys.executable}" "{fake}"'
    try:
        with tempfile.TemporaryDirectory() as t:
            run = make(Path(t), slices={})
            rc, out = cli("drive", str(run), "--dry-run")
            check("drive --dry-run names the action and spawns nothing",
                  rc == 1 and "dry run" in out and not (run / "lanes").exists())
            rc, out = cli("drive", str(run))
            check("drive from an empty section: one lane, then gate, then done (exit 0)",
                  rc == 0 and out.count("lane 1: exit 0") == 1 and "lane 2" not in out
                  and (run / "lanes" / "lane_01.md").is_file()
                  and json.loads((run / "STATE.json").read_text(encoding="utf-8"))["drafted"])
            (run / S / "p03.md").unlink()
            before = {n: (run / S / n).read_bytes() for n in ("p01.md", "p02.md")}
            rc, out = cli("drive", str(run))
            check("drive after one slice is deleted: a lane for that slice only",
                  rc == 0 and f"redraft-slice {S}p03.md" in out
                  and "Write ONLY `p03.md`" in (run / "lanes" / "lane_02.md").read_text(encoding="utf-8")
                  and before == {n: (run / S / n).read_bytes() for n in before})
            check("gate.json on disk verifies clean after the drive",
                  gate.verify(run)[0] == [])
        with tempfile.TemporaryDirectory() as t:
            run = make(Path(t), slices={}, others=False)
            rc, out = cli("drive", str(run), "--max-lanes", "8")
            check("drive from a bare ledger: one lane per section in drafting order, then drafted",
                  rc == 0 and out.count(": exit 0") == 6
                  and out.index("draft-section materials_and_methods")
                  < out.index(f"draft-section {R}") < out.index("draft-section cover_letter")
                  and json.loads((run / "STATE.json").read_text(encoding="utf-8"))["drafted"])
        with tempfile.TemporaryDirectory() as t:
            run = make(Path(t), slices={})
            bad = json.loads(json.dumps(canned))
            bad[R]["p02.md"] = "<!-- src: I02 -->\nThe titer was 12.5 mM (Fig. 2).\n"
            (run / "canned.json").write_text(json.dumps(bad), encoding="utf-8")
            rc, out = cli("drive", str(run), "--max-lanes", "5")
            check("a lane that keeps writing a bare number stops the drive (exit 1, 2 lanes)",
                  rc == 1 and "STOPPED" in out and out.count(": exit 0") == 2)
            check("the failed slice is still named and the record says FAIL",
                  nxt(run) == ("redraft-slice", S + "p02.md")
                  and [f["code"] for f in gate.verify(run)[0]] == ["GATE-FAIL"])
        with tempfile.TemporaryDirectory() as t:
            run = make(Path(t), slices={})
            os.environ["DICTATE_LANE_CMD"] = f'"{sys.executable}" -c "import sys; sys.exit(3)"'
            rc, out = cli("drive", str(run))
            check("a lane that writes nothing stops the drive after one lane (exit 1)",
                  rc == 1 and "lane 1: exit 3" in out and "lane 2" not in out)
    finally:
        if old is None:
            os.environ.pop("DICTATE_LANE_CMD", None)
        else:
            os.environ["DICTATE_LANE_CMD"] = old

    # ---- the citation loop, once per document ----
    led_c = json.loads(json.dumps(ledger))
    led_c["items"] += [
        {"id": "I25", "kind": "cite_wish", "src": ["T03.S002"], "slot": "introduction.prior_work",
         "en": "A regenerating enzyme is commonly coupled so that the cofactor is reused.",
         "numbers": []},
        {"id": "I27", "kind": "method", "src": ["T03.S004"], "slot": "introduction.this_work",
         "en": "In this work, both reactions were run together.", "numbers": []}]
    # (not `introduction.aim`: the derived sections would draw it, and their canned slices
    # here do not restate it)
    hole = ("[[HOLE:cite:I25|A regenerating enzyme is commonly coupled so that the cofactor "
            "is reused]]")
    intro_hole = ("<!-- src: I25,I27 -->\nA regenerating enzyme is commonly coupled so that the "
                  f"cofactor is reused {hole}. In this work, both reactions were run together.\n")
    intro_mark = intro_hole.replace(hole, "{Aster, 2019 #9001}")
    IP = "sections/introduction/p01.md"
    fxc = HERE / "tests" / "fixtures" / "dictate_cascade" / "citations"
    old = os.environ.get("DICTATE_LANE_CMD")
    os.environ["DICTATE_LANE_CMD"] = f'"{sys.executable}" "{fake}"'
    try:
        with tempfile.TemporaryDirectory() as t:
            run = make(Path(t), led=led_c)
            check("cite holes, no pool, the Introduction empty -> next is cite-loop",
                  nxt(run) == ("cite-loop", ""))
            rc, out = cli("drive", str(run))
            check("drive stops at cite-loop (exit 1) and spawns no lane",
                  rc == 1 and "supply the citation candidates" in out
                  and not (run / "lanes").exists())
            with contextlib.redirect_stdout(io.StringIO()):
                dc.main(["init", str(run)])
            check("after init (an empty pool) the Introduction is drafted with its hole",
                  nxt(run) == ("draft-section", "introduction"))
            (run / "sections" / "introduction").mkdir()
            (run / IP).write_text(intro_hole, encoding="utf-8")
            run_gate(run)
            check("the section with the open hole is done", nxt(run) == ("done", ""))
            for f in (fxc / "sources").iterdir():
                (run / "citations" / "sources" / f.name).write_bytes(f.read_bytes())
            (run / "citations" / "pool.json").write_bytes((fxc / "pool.json").read_bytes())
            a = next_action(board(run))
            check("a stored source and quote arrive -> next is resolve-citations (I25)",
                  a["action"] == "resolve-citations" and "I25" in a["why"])
            canned2 = json.loads((run / "canned.json").read_text(encoding="utf-8"))
            canned2["introduction"] = {"p01.md": intro_mark}
            (run / "canned.json").write_text(json.dumps(canned2), encoding="utf-8")
            rc, out = cli("drive", str(run))
            check("drive resolves, then ONE lane redrafts the paragraph that carried the "
                  "hole, then done (exit 0)",
                  rc == 0 and "resolve-citations: I25 cites - -> ['R1']" in out
                  and f"redraft-slice {IP}" in out and out.count(": exit 0") == 1
                  and "{Aster, 2019 #9001}" in (run / IP).read_text(encoding="utf-8")
                  and gate.verify(run)[0] == [])
            src = run / "citations" / "sources" / "R1_aster_2019.txt"
            src.rename(run / "moved.txt")
            a = next_action(board(run))
            check("the stored source removed -> next names the paragraph (stale)",
                  (a["action"], a["target"]) == ("redraft-slice", IP)
                  and "CITE-UNSTORED" in a["why"] and "STALE-DEPS" in a["why"])
            check("and the record on disk is stale (the renderer refuses it)",
                  "STALE-POOL" in [f["code"] for f in gate.verify(run)[0]])
            canned2["introduction"] = {"p01.md": intro_hole}
            (run / "canned.json").write_text(json.dumps(canned2), encoding="utf-8")
            rc, out = cli("drive", str(run))
            led_now = {i["id"]: i for i in json.loads((run / "ledger.json").read_text(
                encoding="utf-8"))["items"]}
            check("drive redrafts it with the hole, then brings the ledger in line "
                  "without a second lane (exit 0)",
                  rc == 0 and out.count(": exit 0") == 1 and "-> -" in out
                  and "cites" not in led_now["I25"]
                  and hole in (run / IP).read_text(encoding="utf-8")
                  and nxt(run) == ("done", ""))
    finally:
        if old is None:
            os.environ.pop("DICTATE_LANE_CMD", None)
        else:
            os.environ["DICTATE_LANE_CMD"] = old

    with tempfile.TemporaryDirectory() as t:
        check("a missing run is BLIND (exit 2)", cli("status", str(Path(t) / "none"))[0] == 2)
        run = make(Path(t))
        (run / "STATE.json").write_text("{broken", encoding="utf-8")
        rc, _ = cli("gate", str(run))
        check("gate does not overwrite an unreadable STATE.json (exit 2, no record written)",
              rc == 2 and (run / "STATE.json").read_text(encoding="utf-8") == "{broken"
              and not (run / "gate.json").exists())
        (run / "STATE.json").write_text(json.dumps({"phase": "talk", "question_log": [{"id": "Q1"}]}),
                                        encoding="utf-8")
        cli("gate", str(run))
        state = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        check("gate keeps the keys it does not own (phase, question_log)",
              state["phase"] == "talk" and state["question_log"] == [{"id": "Q1"}]
              and state["drafted"] is True)
        check("a contract for a section the ledger cannot feed is BLIND (exit 2)",
              cli("contract", str(run), "--section", "introduction")[0] == 2
              and cli("contract", str(run), "--section", "outlook")[0] == 2)
        (run / "reconcile.json").write_text("{broken", encoding="utf-8")
        check("an unreadable reconcile.json makes the board BLIND (exit 2)",
              cli("status", str(run))[0] == 2)
    with tempfile.TemporaryDirectory() as t:
        nothing = {"items": [{"id": "I09", "kind": "answer", "src": ["T01.S009"],
                              "slot": "front.journal", "en": "later", "numbers": []}]}
        run = make(Path(t), slices={}, led=nothing, others=False)
        rc, out = cli("status", str(run))
        check("a ledger with nothing any section can draft is BLIND, never 'drafted'",
              rc == 2 and "can be drafted" in out)

    print(f"self-test: {'ALL PASSED' if not n_fail else f'{n_fail} FAILED'}")
    return 1 if n_fail else 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("status", "next", "gate", "contract", "drive"):
        p = sub.add_parser(name)
        p.add_argument("run_dir")
        if name == "status":
            p.add_argument("--json", help="write the board to this path")
        if name == "gate":
            p.add_argument("--accept-deps", action="store_true",
                           help="take the current ledger items as the basis of every slice")
        if name == "contract":
            p.add_argument("--section", required=True)
            p.add_argument("--slice", help="pNN.md: rewrite only this slice")
            p.add_argument("--out")
        if name == "drive":
            p.add_argument("--max-lanes", type=int, default=3)
            p.add_argument("--model", default="sonnet")
            p.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.cmd:
        ap.error("a command is required: status, next, gate, contract or drive")
    run = Path(args.run_dir)
    try:
        if args.cmd == "contract":
            text = contract(run, args.section, args.slice)
            if args.out:
                Path(args.out).write_text(text, encoding="utf-8", newline="\n")
                print(f"contract -> {args.out} ({len(text)} chars)")
            else:
                print(text)
            return 0
        if args.cmd == "drive":
            return drive(run, args.max_lanes, args.model, args.dry_run)
        b = run_gate(run, args.accept_deps) if args.cmd == "gate" else board(run)
        act = next_action(b)
        if args.cmd != "next":
            print_board(b)
            if args.cmd == "status" and args.json:
                Path(args.json).write_text(json.dumps(b, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
        print_next(act)
        return _exit_code(b, act)
    except Blind as exc:
        print(f"dictate_state: BLIND: {exc}")
        print("RESULT: BLIND (not a pass: something is missing)")
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
