#!/usr/bin/env python3
"""Run lifecycle of a dictate run: the front door that the mode text calls
(an optional host integration may call it too; none is shipped here).

Dictate mode (references/dictate_design.md, section 2.1): the author starts talking, each
turn is kept verbatim, the model turns it into ledger items (references/dictate_intake.md),
one command drafts and renders everything the ledger can feed, and ONE decision list closes
the run. Every command reads the state from disk; nothing here asks the author anything.

    dictate_run.py start [PAPER_ID] [--root DIR] [--data-root DIR] [--session SID]
        new run folder <root>/<paper_id> (default root ~/manuscript-drafts, a git repo outside
        any synced library), STATE.json phase `talk`, and the OPEN-RUN POINTER set to it.
        An existing paper id is refused (exit 1, nothing written); with no id the next free
        `draft-<yymmdd>[-N]` is used. --data-root names the folder holding raw/ and protocol/
        for the reconcile step (default: the run folder). The pointer is BOUND to the Claude
        Code session SID (default: $CLAUDE_CODE_SESSION_ID); an optional host integration (not
        shipped here) may capture prompts and check stops for that session only. A start message
        such an integration saved for that session
        (<pointer dir>/dictate_start/<SID>.txt, under 6 h old) is recorded as turn T01.
    dictate_run.py resume PAPER_ID|RUN_DIR [--root DIR] [--session SID]
        point the open-run pointer at an existing run, bound to SID (default as for start)
    dictate_run.py bind [--session SID]   re-bind the open run to SID (after /clear or in a new
                                          session); exit 1 when no run is open
    dictate_run.py which                  the open run: path, phase and bound session (exit 1
                                          when none is open)
    dictate_run.py turn [RUN] --text-file F|-
        the author's turn, byte for byte, as transcript/T##.txt; its units appended to
        units.json (restructure_ledger.split_units with prefix T##); the turn recorded in
        STATE.json. The same text twice is recorded once (exit 0, "ALREADY"). No open run =
        exit 1 and nothing recorded. The text is never altered.
    dictate_run.py ask [RUN] --text Q [--recommend R] [--slot S]
        record a question of the current turn in STATE.json question_log. Budget: 4 per turn,
        20 per run; over budget = exit 1, nothing recorded (write the gap as a hole instead).
        A question answered "I do not know" is never asked again (same slot or same text).
    dictate_run.py answer [RUN] QID (--unknown | --text A)
    dictate_run.py intake-check [RUN]     the mechanical check after each intake (below)
    dictate_run.py intake-contract [RUN] [--out F]   the prompt for a model that does the intake
    dictate_run.py drive [RUN] [--max-lanes 10] [--model sonnet] [--no-render]
        the whole middle from a ledger: intake-check, reconcile --apply, the provisional plan
        (init --from-ledger --decisions, check --ledger), the citation steps that need no lane
        (init, needs, ingest of citations/candidates.json), the section lanes and the gate
        (dictate_state.py drive), and the Word render. Stops with exit 1 and one line at the
        first step that is not done; a spoken-vs-rawdata conflict is NOT such a step (it is a
        hole plus a decision-list line)
    dictate_run.py status [RUN]           the fixed reply of section 2.1, from disk
    dictate_run.py close-turn [RUN]       the same reply, and the turn marked as answered
    dictate_run.py decisions [RUN]        phase `decisions`, the ONE decision list in DECISIONS.md
                                          (reconcile conflicts, plan items, open citations), the
                                          decision turn recorded; a second one is refused
    dictate_run.py finish [RUN]           phase `done`; the pointer no longer names the run
    dictate_run.py stop-check [RUN]       what an optional host Stop hook may call; no lane, no network

RUN defaults to the open run of the pointer.

Open-run pointer (an optional host integration may read it): `~/.manuscript_dictate/open_run.json`, overridden by
the environment variable DICTATE_POINTER or `--pointer FILE` (tests always pass one).
    {"schema": 2, "paper_id": "<id>", "run": "<absolute run path>", "opened": "<ISO time>",
     "session": "<Claude Code session id>" | null}
No file, or `"run": null`, means no run is open; `"session": null` (or a schema-1 pointer)
means the run is open but bound to no session, so no integration acts on it until `bind`. State
root: `~/manuscript-drafts`, overridden by DICTATE_ROOT or `--root DIR`.

Intake check (intake-check, also part of drive and stop-check)
    restructure_ledger.py `check` (every unit cited by an item or dropped with a reason, no
    unknown id) and `check-facts` (every number of a unit, ASCII or spoken Korean, sits in
    numbers[] of an item citing that unit) on units.json and ledger.json, plus the schema of
    references/ledger_schema.md: KIND, SLOT (a prefix some section reads), EN, NUMBER
    (nid unique, said, numeric value, unit, status word), SUPERSEDES (target exists; a
    correction names one), DISPLAY (Fig./Table/Scheme N), DROPPED-NUMBER (a unit with a number
    dropped for a reason other than duplicate), TRANSCRIPT-ALTERED (a transcript file whose
    sha256 is not the one recorded at `turn`).

Stop check: pending = intake problems, gate record findings (dictate_gate.verify: stale,
unrecorded, failed or missing slices), the latest turn not answered with close-turn. Drafting
progress is NOT a stop reason (a drive can wait on the author); it is on the reply board.

Exit codes: 0 done / nothing pending | 1 refused or pending (nothing recorded when refused)
| 2 BLIND (unreadable STATE.json, pointer or ledger; missing sibling script). BLIND is never
printed as a pass and writes nothing.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dictate_gate as gate  # noqa: E402
import dictate_state as ds  # noqa: E402
import dictate_cite as dc  # noqa: E402
import dictate_packet as dp  # noqa: E402

PER_TURN, PER_RUN = 4, 20
KINDS = {"method", "observation", "interpretation", "claim", "cite_wish", "answer",
         "correction", "decision"}
STATUSES = {"spoken", "match", "rounding", "conflict", "no-source", "derived"}
SLOT_PREFIXES = tuple(sorted({p for v in dp.SECTION_SLOTS.values() for p in v} | {"front."}))
PAPER_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
TURN_FILE_RE = re.compile(r"T(\d{2,})\.txt")
CITE_TAG = "[citations]"
SCHEMA = 1                      # STATE.json
POINTER_SCHEMA = 2              # the open-run pointer (2 = carries the bound session)
SESSION_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")
STASH_MAX_AGE_S = 6 * 3600      # a saved start message older than this is ignored


class Blind(Exception):
    """The state cannot be judged; nothing is written."""


class Refused(Exception):
    """The command does not apply to this state (exit 1); nothing is written."""


# --------------------------------------------------------------------------- #
# paths, pointer, files
# --------------------------------------------------------------------------- #
def _restructure():
    """restructure_ledger.py: the source-coverage ledger module that ships beside this script."""
    import restructure_ledger  # noqa: PLC0415
    return restructure_ledger


def _render_script() -> Path:
    """Optional docx renderer: any script that accepts `--prose RUN` and writes draft_vNNN.docx."""
    env = os.environ.get("DICTATE_RENDERER")
    if env and Path(env).expanduser().is_file():
        return Path(env).expanduser()
    raise Blind("no docx renderer found: set DICTATE_RENDERER to a render_docx.py that accepts "
                "`--prose RUN`, or drive without the render step (--no-render) and build the docx yourself")


def pointer_path(arg: str | None) -> Path:
    raw = arg or os.environ.get("DICTATE_POINTER") or ""
    return Path(raw).expanduser() if raw else Path.home() / ".manuscript_dictate" / "open_run.json"


def root_path(arg: str | None) -> Path:
    raw = arg or os.environ.get("DICTATE_ROOT") or ""
    return Path(raw).expanduser() if raw else Path.home() / "manuscript-drafts"


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _write_json(path: Path, data) -> None:
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _read_json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"{what} unreadable ({type(exc).__name__}: {exc})") from exc


def read_pointer(ptr: Path) -> dict | None:
    """The open run as the pointer names it, or None. Raises Blind on an unreadable pointer."""
    if not ptr.is_file():
        return None
    data = _read_json(ptr, f"pointer {ptr}")
    if not isinstance(data, dict):
        raise Blind(f"pointer {ptr} is not an object")
    return data if data.get("run") else None


def write_pointer(ptr: Path, paper_id: str | None, run: Path | None,
                  session: str | None = None) -> None:
    _write_json(ptr, {"schema": POINTER_SCHEMA, "paper_id": paper_id,
                      "run": str(run.resolve()) if run else None, "opened": _now(),
                      "session": session if run else None})


def session_id(arg: str | None) -> str | None:
    """The session to bind: --session, else $CLAUDE_CODE_SESSION_ID (set in every Bash call of
    a Claude Code session; the id an optional host integration would see). An id that is not a plain
    token is refused, since an integration may compare it textually and use it as a file name."""
    raw = arg if arg is not None else os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    raw = (raw or "").strip()
    if not raw:
        return None
    if not SESSION_RE.fullmatch(raw):
        raise Refused(f"bad session id {raw!r}: letters, digits, '_' or '-', at most 80")
    return raw


def _bind_line(session: str | None) -> str:
    if session:
        return (f"  bound to session {session}: an optional host integration may record this "
                "session's prompts as turns and check its stops")
    return ("  UNBOUND: no session id (--session or $CLAUDE_CODE_SESSION_ID); no integration acts on "
            "this run until `dictate_run.py bind` runs in the talking session")


def stash_path(ptr: Path, session: str) -> Path:
    """Where an optional host integration may save a start message that carries content."""
    return ptr.parent / "dictate_start" / f"{session}.txt"


def _take_stash(ptr: Path, session: str | None, run: Path) -> None:
    """Record the saved start message of this session as the first turn, then delete it."""
    if not session:
        return
    sp = stash_path(ptr, session)
    try:
        if not sp.is_file():
            return
        import time  # noqa: PLC0415
        if time.time() - sp.stat().st_mtime > STASH_MAX_AGE_S:
            print(f"  a saved start message older than 6 h is ignored: {sp}")
            return
        data = sp.read_bytes()
    except OSError as exc:
        print(f"  the saved start message is unreadable ({exc}); record it by hand if needed")
        return
    print("  the start message carried content; recording it as the first turn:")
    try:
        rc = cmd_turn(run, data)
    except (Refused, Blind) as exc:
        print(f"  start message NOT recorded ({exc}); it stays at {sp}")
        return
    if rc == 0:
        with contextlib.suppress(OSError):
            sp.unlink()


def resolve_run(arg: str | None, ptr: Path) -> Path | None:
    if arg:
        return Path(arg)
    p = read_pointer(ptr)
    return Path(p["run"]) if p else None


def load_state(run: Path) -> dict:
    sp = run / "STATE.json"
    if not run.is_dir():
        raise Blind(f"run directory not found: {run}")
    if not sp.is_file():
        raise Blind(f"STATE.json not found in {run} (not a dictate run; `start` makes one)")
    state = _read_json(sp, "STATE.json")
    if not isinstance(state, dict):
        raise Blind("STATE.json is not an object")
    for key, typ in (("turns", list), ("question_log", list)):
        if not isinstance(state.setdefault(key, []), typ):
            raise Blind(f"STATE.json key {key!r} is not a list")
    return state


def save_state(run: Path, state: dict) -> None:
    _write_json(run / "STATE.json", state)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _slice_hashes(run: Path) -> dict:
    return {rel: _sha(p.read_bytes()) for rel, p in gate.slice_files(run).items()}


def _latest_turn(state: dict) -> dict | None:
    return state["turns"][-1] if state["turns"] else None


# --------------------------------------------------------------------------- #
# start / resume / which
# --------------------------------------------------------------------------- #
def _synced(path: Path) -> bool:
    return any(part.lower().startswith(("onedrive", "dropbox", "google drive")) for part in path.resolve().parts)


def cmd_start(paper_id: str | None, root: Path, data_root: str | None, ptr: Path,
              session: str | None = None) -> int:
    if _synced(root):
        raise Blind(f"state root {root} is inside a synced library: the run folder is a git "
                    "repo outside a cloud-synced folder (dictate_design decision 1)")
    if paper_id is None:
        base = "draft-" + _dt.date.today().strftime("%y%m%d")
        paper_id, k = base, 1
        while (root / paper_id).exists():
            k += 1
            paper_id = f"{base}-{k}"
    if not PAPER_ID_RE.fullmatch(paper_id):
        raise Refused(f"bad paper id {paper_id!r}: letters, digits, '_' or '-', at most 64")
    run = root / paper_id
    if run.exists():
        raise Refused(f"EXISTS {run}: nothing written (`dictate_run.py resume {paper_id}` "
                      "reopens it)")
    if data_root and not Path(data_root).is_dir():
        raise Refused(f"--data-root {data_root} is not a directory: nothing written")
    try:
        previous = read_pointer(ptr)
    except Blind as exc:
        print(f"  the open-run pointer was unreadable and is replaced ({exc})")
        previous = None
    (run / "transcript").mkdir(parents=True)
    state = {"schema": SCHEMA, "paper_id": paper_id, "phase": "talk", "created": _now(),
             "turns": [], "question_log": []}
    if data_root:
        state["data_root"] = str(Path(data_root).resolve())
    save_state(run, state)
    git = shutil.which("git")
    repo = "not a git repo (git not found)"
    if git:
        r = subprocess.run([git, "init", "-q", str(run)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        repo = "git repo" if r.returncode == 0 else f"git init failed: {r.stderr.strip()[:120]}"
    write_pointer(ptr, paper_id, run, session)
    print(f"START {paper_id}: {run.resolve()} (phase talk, {repo})")
    print(f"  open-run pointer: {ptr}")
    print(_bind_line(session))
    if previous and Path(previous["run"]).resolve() != run.resolve():
        print(f"  the previously open run is left as it is: {previous['run']}")
    _take_stash(ptr, session, run)
    print("  next: the author talks; each turn is recorded by `dictate_run.py turn`")
    return 0


def cmd_resume(target: str, root: Path, ptr: Path, session: str | None = None) -> int:
    run = Path(target) if (os.sep in target or "/" in target) else root / target
    if not run.is_dir():
        raise Refused(f"NO-SUCH-RUN {run}: nothing changed")
    state = load_state(run)
    write_pointer(ptr, state.get("paper_id"), run, session)
    print(f"RESUME {state.get('paper_id')}: {run.resolve()} (phase {state.get('phase')})")
    print(_bind_line(session))
    print("  next: `dictate_run.py status`, then `dictate_run.py drive`")
    return 0


def cmd_bind(ptr: Path, session: str | None) -> int:
    p = read_pointer(ptr)
    if not p:
        raise Refused("no open dictate run to bind (`start` or `resume` opens one): nothing changed")
    if not session:
        raise Refused("no session id (--session or $CLAUDE_CODE_SESSION_ID): nothing changed")
    run = Path(p["run"])
    load_state(run)
    write_pointer(ptr, p.get("paper_id"), run, session)
    old = p.get("session")
    print(f"BIND {p.get('paper_id')}: {run} -> session {session}"
          + (f" (was {old})" if old and old != session else ""))
    return 0


def cmd_which(ptr: Path) -> int:
    p = read_pointer(ptr)
    if not p:
        print("no open dictate run")
        return 1
    state = load_state(Path(p["run"]))
    print(f"{p['run']}\t{state.get('phase')}\t{p.get('paper_id')}\t"
          f"session={p.get('session') or 'UNBOUND'}")
    return 0


# --------------------------------------------------------------------------- #
# turn
# --------------------------------------------------------------------------- #
def _load_units(run: Path) -> list:
    up = run / "units.json"
    if not up.is_file():
        return []
    units = _read_json(up, "units.json")
    if not isinstance(units, list):
        raise Blind("units.json is not a list")
    return units


def cmd_turn(run: Path, data: bytes) -> int:
    state = load_state(run)
    if state.get("phase") == "done":
        raise Refused("the run is done: nothing recorded (a finished run is edited in "
                      "section-revise mode)")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Blind(f"the turn is not UTF-8 text ({exc}): nothing recorded") from exc
    if not text.strip():
        raise Refused("EMPTY turn: nothing recorded")
    sha = _sha(data)
    for t in state["turns"]:
        if t.get("sha256") == sha:
            print(f"ALREADY {t['id']}: the same text is recorded as {t.get('file')}; "
                  "nothing recorded")
            return 0
    rl = _restructure()
    units = _load_units(run)
    tdir = run / "transcript"
    nums = [int(m.group(1)) for p in (tdir.iterdir() if tdir.is_dir() else [])
            if (m := TURN_FILE_RE.fullmatch(p.name))]
    nums += [int(t["id"][1:]) for t in state["turns"] if re.fullmatch(r"T\d+", str(t.get("id")))]
    tid = f"T{max(nums, default=0) + 1:02d}"
    new_units = rl.split_units(text, tid)
    if any(str(u.get("id", "")).startswith(tid + ".") for u in units):
        raise Blind(f"units.json already holds units of {tid} with no transcript: state disagrees")
    tfile = tdir / f"{tid}.txt"
    if tfile.exists():
        raise Blind(f"{tfile} exists but STATE.json does not record it: nothing recorded")
    tdir.mkdir(exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{tid}.", suffix=".tmp", dir=str(tdir))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if _sha(Path(tmp).read_bytes()) != sha:
            raise Blind("the transcript did not read back byte-identical: nothing recorded")
        os.replace(tmp, tfile)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    _write_json(run / "units.json", units + new_units)
    state["turns"].append({"id": tid, "file": f"transcript/{tid}.txt", "sha256": sha,
                           "units": len(new_units), "at": _now(), "closed": False,
                           "slices_at_start": _slice_hashes(run)})
    save_state(run, state)
    span = f"{new_units[0]['id']}..{new_units[-1]['id']}" if new_units else "no unit"
    print(f"TURN {tid} recorded: {tfile.relative_to(run).as_posix()}, {len(new_units)} unit(s) "
          f"({span})")
    print("  next: intake (references/dictate_intake.md), `dictate_run.py intake-check`, "
          "`dictate_run.py drive`, `dictate_run.py close-turn`")
    return 0


# --------------------------------------------------------------------------- #
# question log
# --------------------------------------------------------------------------- #
def _norm_q(s: str) -> str:
    return re.sub(r"[\W_]+", " ", str(s or "")).strip().lower()


def cmd_ask(run: Path, text: str, recommend: str | None, slot: str | None) -> int:
    state = load_state(run)
    if state.get("phase") != "talk":
        raise Refused(f"phase {state.get('phase')!r}: questions are asked only while the author "
                      "talks; nothing recorded")
    turn = _latest_turn(state)
    if turn is None:
        raise Refused("no turn recorded yet: nothing to ask about; nothing recorded")
    log = state["question_log"]
    qs = [q for q in log if q.get("kind") == "question"]
    same = [q for q in qs if (slot and q.get("slot") == slot)
            or _norm_q(q.get("text")) == _norm_q(text)]
    for q in same:
        if q.get("status") == "unknown":
            raise Refused(f"ALREADY-UNKNOWN {q['id']}: the author answered 'I do not know'; it is "
                          "a hole and is never asked again; nothing recorded")
        if q.get("status") == "open":
            raise Refused(f"DUPLICATE {q['id']} is still open; nothing recorded")
    n_turn = sum(1 for q in qs if q.get("turn") == turn["id"])
    if n_turn >= PER_TURN:
        raise Refused(f"OVER-BUDGET {turn['id']} already has {n_turn} question(s) (budget "
                      f"{PER_TURN} per turn): nothing recorded; leave the gap as a hole")
    if len(qs) >= PER_RUN:
        raise Refused(f"OVER-BUDGET the run already has {len(qs)} question(s) (budget {PER_RUN} "
                      "per run): nothing recorded; leave the gap as a hole")
    qid = f"Q{len(qs) + 1}"
    log.append({"id": qid, "turn": turn["id"], "kind": "question", "text": text,
                "recommended": recommend, "slot": slot, "status": "open", "at": _now()})
    save_state(run, state)
    print(f"ASKED {qid} ({turn['id']}: {n_turn + 1}/{PER_TURN}, run: {len(qs) + 1}/{PER_RUN})")
    return 0


def cmd_answer(run: Path, qid: str, unknown: bool, text: str | None) -> int:
    state = load_state(run)
    q = next((q for q in state["question_log"] if q.get("id") == qid
              and q.get("kind") == "question"), None)
    if q is None:
        raise Refused(f"no question {qid}: nothing recorded")
    if q.get("status") != "open":
        raise Refused(f"{qid} is already {q.get('status')}: nothing recorded")
    turn = _latest_turn(state)
    q.update({"status": "unknown" if unknown else "answered",
              "answer": None if unknown else text,
              "answered_turn": turn["id"] if turn else None})
    save_state(run, state)
    print(f"ANSWER {qid}: {q['status']}" + (" (a hole; never asked again)" if unknown else ""))
    return 0


# --------------------------------------------------------------------------- #
# intake check
# --------------------------------------------------------------------------- #
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def transcript_problems(run: Path, state: dict) -> list[str]:
    out = []
    for t in state["turns"]:
        p = run / str(t.get("file", ""))
        if not p.is_file():
            out.append(f"TRANSCRIPT-ALTERED {t.get('id')}: {t.get('file')} is missing")
        elif _sha(p.read_bytes()) != t.get("sha256"):
            out.append(f"TRANSCRIPT-ALTERED {t.get('id')}: {t.get('file')} is not the text "
                       "recorded at `turn` (it is written once and only read)")
    return out


def schema_problems(ledger: dict, units: list) -> list[str]:
    rl = _restructure()
    out: list[str] = []
    items = ledger.get("items")
    if not isinstance(items, list):
        return ["SCHEMA ledger.json has no items list"]
    ids, nids = set(), set()
    for it in items:
        if not isinstance(it, dict):
            out.append("SCHEMA an item is not an object")
            continue
        iid = it.get("id")
        if not iid or iid in ids:
            out.append(f"SCHEMA item id {iid!r} missing or repeated")
        ids.add(iid)
    for it in [x for x in items if isinstance(x, dict)]:
        iid = it.get("id")
        if it.get("kind") not in KINDS:
            out.append(f"KIND {iid}: {it.get('kind')!r} (use " + ", ".join(sorted(KINDS)) + ")")
        if not isinstance(it.get("src"), list) or not it.get("src"):
            out.append(f"SCHEMA {iid}: src must be a non-empty list of unit ids")
        slot = str(it.get("slot") or "")
        if not slot.startswith(SLOT_PREFIXES) or slot.endswith("."):
            out.append(f"SLOT {iid}: {slot!r} (a prefix some section reads: "
                       + ", ".join(SLOT_PREFIXES) + " plus a name)")
        if not str(it.get("en") or "").strip():
            out.append(f"EN {iid}: no English rendering")
        sup = it.get("supersedes")
        sups = [sup] if isinstance(sup, str) else (sup or [])
        for s in sups:
            if s not in ids or s == iid:
                out.append(f"SUPERSEDES {iid}: {s!r} is not another item of the ledger")
        if it.get("kind") == "correction" and not sups:
            out.append(f"SUPERSEDES {iid}: a correction names the item it replaces")
        if it.get("display") and not dp.DISPLAY_RE.search(str(it["display"])):
            out.append(f"DISPLAY {iid}: {it['display']!r} (write `Fig. 1`, `Table 2`, `Scheme 1`)")
        for n in it.get("numbers") or []:
            if not isinstance(n, dict):
                out.append(f"NUMBER {iid}: a number record is not an object")
                continue
            nid = n.get("nid")
            if not nid or nid in nids:
                out.append(f"NUMBER {iid}: nid {nid!r} missing or repeated")
            nids.add(nid)
            if not str(n.get("said") or "").strip():
                out.append(f"NUMBER {nid}: `said` (the surface form, as spoken) is empty")
            if not _num(n.get("value")):
                out.append(f"NUMBER {nid}: value {n.get('value')!r} is not a number")
            if not isinstance(n.get("unit"), str):
                out.append(f"NUMBER {nid}: unit must be a string ('' for a bare count)")
            if n.get("status") not in STATUSES:
                out.append(f"NUMBER {nid}: status {n.get('status')!r} (intake writes `spoken`)")
    by_id = {u.get("id"): u.get("text", "") for u in units if isinstance(u, dict)}
    for d in ledger.get("dropped") or []:
        if not isinstance(d, dict):
            continue
        why = str(d.get("why") or "").strip().lower()
        text = by_id.get(d.get("src"))
        if text and not why.startswith("duplicate") and rl.knum.find_numbers(text):
            out.append(f"DROPPED-NUMBER {d.get('src')}: dropped as {d.get('why')!r} but it "
                       f"carries a number: {text[:60]}")
    return out


def intake_problems(run: Path, state: dict) -> tuple[list[str], dict]:
    """Problems of the current intake, and counts. Raises Blind; ledger missing = pending."""
    rl = _restructure()
    units = _load_units(run)
    problems = transcript_problems(run, state)
    info = {"units": len(units), "items": 0, "dropped": 0, "uncovered": len(units)}
    if not units:
        if state["turns"]:
            raise Blind("units.json is empty although turns are recorded")
        return problems, info
    lp = run / "ledger.json"
    if not lp.is_file():
        return problems + [f"INTAKE-PENDING no ledger.json yet: {len(units)} unit(s) to classify"], info
    ledger = _read_json(lp, "ledger.json")
    if not isinstance(ledger, dict):
        raise Blind("ledger.json is not an object")
    cov = rl.check(units, ledger, json.dumps(ledger, ensure_ascii=False))
    facts = rl.check_facts(units, ledger)
    problems += [f"COVERAGE {p}" for p in cov] + [f"FACTS {p}" for p in facts]
    problems += schema_problems(ledger, units)
    info.update(items=len(ledger.get("items") or []), dropped=len(ledger.get("dropped") or []),
                uncovered=sum(1 for p in cov if p.startswith("uncovered")))
    return problems, info


def cmd_intake_check(run: Path) -> int:
    state = load_state(run)
    problems, info = intake_problems(run, state)
    for p in problems:
        print(f"FAIL {p}")
    print(f"intake: units={info['units']} items={info['items']} dropped={info['dropped']} "
          f"problems={len(problems)}")
    if not info["units"]:
        print("RESULT: BLIND (no unit recorded: nothing to check)")
        return 2
    print("RESULT: " + ("PASS" if not problems else "FAIL"))
    return 1 if problems else 0


def intake_contract(run: Path) -> str:
    state = load_state(run)
    units = _load_units(run)
    if not units:
        raise Blind("no unit recorded yet: nothing to take in")
    ref = (HERE.parent / "references" / "dictate_intake.md").resolve()
    me = Path(__file__).resolve()
    turns = ", ".join(f"`{(run / t['file']).resolve().as_posix()}`" for t in state["turns"])
    has_ledger = (run / "ledger.json").is_file()
    return f"""# Intake contract (dictate mode, {state.get('paper_id')})

You turn the author's spoken turns into ledger items. You do NOT draft prose and you do not
ask the author anything in this task.

1. Read `{ref.as_posix()}` completely. It is the procedure; follow it exactly.
2. Read the units `{(run / 'units.json').resolve().as_posix()}` (one entry per spoken unit, id
   `T##.S###`) and, for context, the transcripts {turns}. Never edit a transcript or units.json.
3. {"Extend" if has_ledger else "Write"} `{(run / 'ledger.json').resolve().as_posix()}`: every unit
   is cited by at least one item (`src`) or listed in `dropped` with a reason.{" Keep the items that are there; add items for the new units; a correction is a NEW item that supersedes the old one." if has_ledger else ""}
4. Run `"{sys.executable}" "{me.as_posix()}" intake-check "{run.resolve().as_posix()}"` and fix the
   ledger until it prints `RESULT: PASS` (exit 0). Never change the units or the transcripts to
   make it pass.
5. Write nothing else in `{run.resolve().as_posix()}`. Reply with one line: the item count, the
   dropped count and the check result.
"""


# --------------------------------------------------------------------------- #
# the middle: reconcile, plan, citations, lanes, render
# --------------------------------------------------------------------------- #
def _py(script: Path, *args, timeout: int | None = None) -> tuple[int, str]:
    r = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       env={**os.environ, "PYTHONUTF8": "1"})
    return r.returncode, (r.stdout or "") + (("\n" + r.stderr) if r.stderr.strip() else "")


def _last_line(out: str, pattern: str = "") -> str:
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if pattern:
        hit = [ln for ln in lines if re.search(pattern, ln)]
        if hit:
            return hit[-1]
    return lines[-1] if lines else "(no output)"


def step_reconcile(run: Path, state: dict) -> tuple[int, str]:
    root = state.get("data_root") or str(run)
    rc, out = _py(HERE / "dictate_reconcile.py", run, "--root", root, "--apply")
    return rc, _last_line(out, r"^RESULT|BLIND")


def step_plan(run: Path) -> tuple[int, str]:
    plan, led, dec = run / "ARGUMENT_PLAN.yaml", run / "ledger.json", run / "DECISIONS.md"
    script = HERE / "argument_plan.py"
    made = ""
    if not plan.is_file():
        rc, out = _py(script, "init", "--from-ledger", led, "--out", plan, "--decisions", dec)
        if rc != 0:
            return rc, "plan init: " + _last_line(out)
        made = "provisional plan written; "
    rc, out = _py(script, "check", "--plan", plan, "--ledger", led, "--decisions", dec)
    if rc == 1 and not made and re.search(r"(?m)^status:\s*provisional\s*$",
                                          plan.read_text(encoding="utf-8")):
        # a provisional plan is the script's own recommendation: rebuild it from the ledger
        rc0, out0 = _py(script, "init", "--from-ledger", led, "--out", plan, "--decisions", dec,
                        "--force")
        if rc0 != 0:
            return rc0, "plan re-init: " + _last_line(out0)
        made = "provisional plan rebuilt from the ledger; "
        rc, out = _py(script, "check", "--plan", plan, "--ledger", led, "--decisions", dec)
    if rc == 1:
        return 1, made + "the plan disagrees with the ledger and it is not provisional (the " \
                         "author confirmed it): " + _last_line(out)
    return rc, made + _last_line(out, r"decisions pending|RESULT|BLIND")


def step_citations(run: Path) -> tuple[int, str]:
    try:
        cb = dc.cite_board(run)
    except dc.Blind as exc:
        return 2, f"citations: BLIND: {exc}"
    rows = cb["holes"]
    if not rows and not cb["pool"]:
        return 0, "citations: no cite hole"
    notes = []
    if not cb["pool"]:
        rc, out = _py(HERE / "dictate_cite.py", "init", run)
        if rc != 0:
            return rc, "citations init: " + _last_line(out)
        notes.append("empty pool created")
    cand = run / "citations" / "candidates.json"
    if cand.is_file():
        rc, out = _py(HERE / "dictate_cite.py", "ingest", run, cand)
        if rc == 2:
            return 2, "citations ingest: " + _last_line(out)
        notes.append("candidates ingested" + ("" if rc == 0 else " (" + _last_line(out) + ")"))
    rc, out = _py(HERE / "dictate_cite.py", "needs", run, "--out", run / "citations" / "needs.json")
    if rc == 2:
        return 2, "citations needs: " + _last_line(out)
    cb = dc.cite_board(run)
    n_open = sum(1 for r in cb["holes"] if r["state"] != "CLOSED")
    notes.append(f"{len(cb['holes'])} cite hole(s), {n_open} open; citations/needs.json is the "
                 "request for a search step (research-search); open ones are drafted as holes")
    return 0, "citations: " + "; ".join(notes)


def step_sections(run: Path, max_lanes: int, model: str) -> tuple[int, str]:
    rc, out = _py(HERE / "dictate_state.py", "drive", run, "--max-lanes", max_lanes,
                  "--model", model)
    for line in out.splitlines():
        if line.strip():
            print("    " + line.rstrip())
    return rc, _last_line(out, r"STOPPED|^NEXT|BLIND")


def step_render(run: Path, state: dict) -> tuple[int, str]:
    gp = run / "gate.json"
    if not gp.is_file():
        return 2, "render: no gate.json"
    gsha = _sha(gp.read_bytes())
    last = state.get("rendered") or {}
    if last.get("gate_sha256") == gsha and (run / str(last.get("docx", ""))).is_file():
        return 0, f"render: {last['docx']} is the render of this gate record (not rendered again)"
    before = set(p.name for p in run.glob("draft_v*.docx"))
    rc, out = _py(_render_script(), "--prose", run)
    if rc != 0:
        return rc, "render: " + _last_line(out, r"REFUSED|BLIND|not what|refusing")
    new = sorted(set(p.name for p in run.glob("draft_v*.docx")) - before)
    if not new:
        return 1, "render: exit 0 but no new draft_vNNN.docx in the run (not a render)"
    holes = _last_line(out, r"holes:")
    state = load_state(run)
    state["rendered"] = {"gate_sha256": gsha, "docx": new[-1], "at": _now()}
    save_state(run, state)
    return 0, f"render: {new[-1]} ({holes})"


def cmd_drive(run: Path, max_lanes: int, model: str, render: bool) -> int:
    state = load_state(run)
    if state.get("phase") == "done":
        raise Refused("the run is done: nothing to drive")
    problems, info = intake_problems(run, state)
    if not info["units"]:
        print("DRIVE STOPPED at intake: no turn recorded yet")
        return 1
    if problems:
        print(f"DRIVE STOPPED at intake: {len(problems)} problem(s), first: {problems[0]} "
              "(take the turn in: references/dictate_intake.md, then `intake-check`)")
        return 1
    print(f"  intake     PASS ({info['units']} unit(s), {info['items']} item(s))")
    steps = (("reconcile", lambda: step_reconcile(run, state)), ("plan", lambda: step_plan(run)),
             ("citations", lambda: step_citations(run)),
             ("sections", lambda: step_sections(run, max_lanes, model)))
    for name, fn in steps:
        rc, line = fn()
        print(f"  {name:<10} {'ok' if rc == 0 else ('BLIND' if rc == 2 else 'STOPPED')}  {line}")
        if rc != 0:
            print(f"DRIVE STOPPED at {name}: {line}")
            return 2 if rc == 2 else 1
    if render:
        rc, line = step_render(run, load_state(run))
        print(f"  {'render':<10} {'ok' if rc == 0 else 'STOPPED'}  {line}")
        if rc != 0:
            print(f"DRIVE STOPPED at render: {line}")
            return 2 if rc == 2 else 1
    print("DRIVE done: the ledger is drafted" + (" and rendered" if render else "")
          + "; the decision list waits for the end of the talk (`dictate_run.py decisions`)")
    return 0


# --------------------------------------------------------------------------- #
# the reply (section 2.1, step 2), decisions, finish, stop-check
# --------------------------------------------------------------------------- #
def _words(text: str) -> int:
    body = [ln for ln in text.splitlines() if not ln.lstrip().startswith(("<!--", "#"))]
    return len(re.findall(r"\S+", " ".join(body)))


def reply(run: Path, state: dict) -> str:
    turn = _latest_turn(state)
    out = [f"DICTATE {state.get('paper_id')}  phase {state.get('phase')}  "
           f"turn {turn['id'] if turn else '-'}  ({run.resolve().as_posix()})", "", "Board"]
    try:
        problems, info = intake_problems(run, state)
        out.append(f"  intake   {info['units']} unit(s), {info['items']} item(s), "
                   + ("checked" if not problems and info["units"] else
                      f"{len(problems)} problem(s) pending"))
    except Blind as exc:
        out.append(f"  intake   BLIND ({exc})")
    if (run / "ledger.json").is_file():
        try:
            b = ds.board(run)
            for s in b["sections"]:
                n_pass = sum(1 for r in s["slices"] if r["status"] == "pass")
                out.append(f"  {s['status']:<8} {s['slug']:<24} {n_pass}/{len(s['slices'])} "
                           f"slice(s) pass, {s['holes']} hole(s)")
            act = ds.next_action(b)
            out.append(f"  next     {act['action']} {act['target']}".rstrip())
        except ds.Blind as exc:
            out.append(f"  drafting BLIND ({exc})")
    else:
        out.append("  drafting nothing yet (no ledger)")
    out += ["", "Written this turn"]
    now = _slice_hashes(run)
    before = (turn or {}).get("slices_at_start") or {}
    changed: dict[str, list[str]] = {}
    for rel, sha in sorted(now.items()):
        if before.get(rel) != sha:
            changed.setdefault(rel.split("/")[1], []).append(rel)
    for slug, rels in changed.items():
        words = sum(_words((run / r).read_text(encoding="utf-8", errors="replace")) for r in rels)
        out.append(f"  {slug:<24} {len(rels)} paragraph(s), {words} words")
    if not changed:
        out.append("  (nothing)")
    qs = [q for q in state["question_log"] if q.get("kind") == "question"
          and q.get("status") == "open" and turn and q.get("turn") == turn["id"]]
    older = [q for q in state["question_log"] if q.get("kind") == "question"
             and q.get("status") == "open" and q not in qs]
    out += ["", f"Questions ({len(qs)}/{PER_TURN}; none blocks: an unanswered one stays a hole)"]
    for q in qs:
        out.append(f"  {q['id']}  {q.get('text')}  (recommended: {q.get('recommended') or '-'})")
    if not qs:
        out.append("  (none)")
    if older:
        out.append(f"  still open from earlier turns: {', '.join(q['id'] for q in older)}")
    docs = sorted(run.glob("draft_v*.docx"))
    out += ["", "Docx  " + (docs[-1].resolve().as_posix() if docs else "not rendered yet")]
    return "\n".join(out)


def cmd_status(run: Path, close: bool) -> int:
    state = load_state(run)
    print(reply(run, state))
    if close:
        turn = _latest_turn(state)
        if turn is None:
            raise Refused("no turn recorded yet: nothing to close")
        state = load_state(run)
        state["turns"][-1].update(closed=True, closed_at=_now())
        save_state(run, state)
    return 0


def _cite_lines(run: Path) -> list[str]:
    try:
        cb = dc.cite_board(run)
    except dc.Blind as exc:
        raise Blind(f"citations: {exc}") from exc
    open_ = [r for r in cb["holes"] if r["state"] != "CLOSED"]
    if not open_:
        return []
    ids = ", ".join(r["hole"] for r in open_)
    return [f"- C1 {CITE_TAG} {len(open_)} statement(s) about the field have no stored source "
            f"({ids}): supply a source for the reference store, or keep them as cite holes"]


def cmd_decisions(run: Path) -> int:
    state = load_state(run)
    if state.get("phase") not in ("talk", "decisions"):
        raise Refused(f"phase {state.get('phase')!r}: the decision turn is over")
    dturn = [q for q in state["question_log"] if q.get("kind") == "decision"]
    if dturn:
        raise Refused(f"DECISION-TURN-EXISTS {dturn[0]['id']} at {dturn[0].get('turn')}: there is "
                      "ONE decision list per run; nothing recorded")
    if not (run / "ledger.json").is_file():
        raise Refused("no ledger yet: there is nothing to decide; nothing recorded")
    for name, fn in (("reconcile", lambda: step_reconcile(run, state)),
                     ("plan", lambda: step_plan(run))):
        rc, line = fn()
        if rc != 0:
            if rc == 2:
                raise Blind(f"{name}: {line}")
            raise Refused(f"{name} is not settled ({line}): `dictate_run.py drive` first; "
                          "nothing recorded")
    dp_ = run / "DECISIONS.md"
    text = dp_.read_text(encoding="utf-8") if dp_.is_file() else "# Decisions\n"
    kept = [ln for ln in text.splitlines() if CITE_TAG not in ln]
    while kept and not kept[-1].strip():
        kept.pop()
    new = "\n".join(kept + _cite_lines(run)) + "\n"
    if new != text:
        _write_text(dp_, new)
    turn = _latest_turn(state)
    state = load_state(run)
    state["question_log"].append({"id": "D1", "turn": turn["id"] if turn else None,
                                  "kind": "decision", "text": "the one decision list",
                                  "at": _now()})
    state["phase"] = "decisions"
    save_state(run, state)
    items = [ln.strip() for ln in new.splitlines() if ln.strip() and not ln.startswith("#")]
    print(f"DECISIONS {len(items)} item(s) (DECISIONS.md); the author answers once:")
    for k, ln in enumerate(items, 1):
        print(f"  {k}. {ln.lstrip('- ').strip()}")
    print("  then: rewrite what the answers change (a correction turn + `drive`), "
          "`dictate_run.py finish`; from there on it is section-revise")
    return 0


def cmd_finish(run: Path, ptr: Path) -> int:
    state = load_state(run)
    if not any(q.get("kind") == "decision" for q in state["question_log"]):
        raise Refused("no decision turn recorded: `dictate_run.py decisions` first; nothing changed")
    state["phase"] = "done"
    state["finished"] = _now()
    save_state(run, state)
    p = read_pointer(ptr)
    if p and Path(p["run"]).resolve() == run.resolve():
        write_pointer(ptr, None, None)
    print(f"FINISH {state.get('paper_id')}: phase done; the open-run pointer is cleared; edits "
          "from here on are section-revise")
    return 0


def stop_pending(run: Path, state: dict) -> list[str]:
    pending = []
    problems, info = intake_problems(run, state)
    if problems:
        pending.append(f"intake: {len(problems)} problem(s), first: {problems[0]}")
    if gate.slice_files(run):
        try:
            findings, _ = gate.verify(run)
        except gate.Blind as exc:
            findings = [{"code": "UNGATED", "slice": str(exc)}]
        if findings:
            codes = sorted({f["code"] for f in findings})
            pending.append(f"gate: {len(findings)} finding(s) ({', '.join(codes)}): "
                           "`dictate_run.py drive` redrafts and re-gates")
    turn = _latest_turn(state)
    if turn and not turn.get("closed"):
        pending.append(f"reply: {turn['id']} has no reply yet (`dictate_run.py close-turn`)")
    return pending


def cmd_stop_check(run: Path | None) -> int:
    if run is None:
        print("stop-check: no open dictate run")
        return 0
    state = load_state(run)
    if state.get("phase") == "done":
        print(f"stop-check: {state.get('paper_id')} is done")
        return 0
    pending = stop_pending(run, state)
    for line in pending[:5]:
        print(f"PENDING {line}")
    print(f"stop-check: {state.get('paper_id')} phase {state.get('phase')}: "
          + ("RESULT: CLEAR" if not pending else f"RESULT: PENDING ({len(pending)})"))
    return 1 if pending else 0


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
def _run_self_test() -> int:
    n_fail = 0

    def check(name: str, cond: bool) -> None:
        nonlocal n_fail
        n_fail += not cond
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}")

    def cli(*argv: str, stdin: bytes | None = None) -> tuple[int, str]:
        buf = io.StringIO()
        old_stdin = sys.stdin
        if stdin is not None:
            sys.stdin = io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(list(argv))
        finally:
            sys.stdin = old_stdin
        return rc, buf.getvalue()

    fix = HERE / "tests" / "fixtures" / "dictate_cascade"
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        ptr, root = str(t / "state" / "open.json"), str(t / "drafts")
        P = ("--pointer", ptr)
        rc, out = cli("turn", "--text-file", str(fix / "transcript" / "T01.txt"), *P)
        check("turn with no open run: exit 1, nothing recorded",
              rc == 1 and "no open" in out.lower() and not (t / "drafts").exists())
        rc, out = cli("stop-check", *P)
        check("stop-check with no open run is clear (exit 0)", rc == 0)
        rc, out = cli("start", "p1", "--root", root, *P)
        run = t / "drafts" / "p1"
        state0 = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        check("start makes the run, STATE.json phase talk with an empty log, and the pointer",
              rc == 0 and state0["phase"] == "talk" and state0["question_log"] == []
              and state0["turns"] == []
              and json.loads(Path(ptr).read_text(encoding="utf-8"))["run"] == str(run.resolve()))
        check("start makes the run a git repo when git exists",
              (run / ".git").is_dir() or shutil.which("git") is None)
        (run / "marker.txt").write_text("keep", encoding="utf-8")
        rc, out = cli("start", "p1", "--root", root, *P)
        check("start on an existing paper id: exit 1, nothing overwritten",
              rc == 1 and "EXISTS" in out and (run / "marker.txt").is_file()
              and json.loads((run / "STATE.json").read_text(encoding="utf-8")) == state0)
        rc, out = cli("start", "x/y", "--root", root, *P)
        check("start with a bad paper id: exit 1", rc == 1)
        check("a state root inside a synced library is BLIND (exit 2)",
              cli("start", "p9", "--root", str(t / "Dropbox" / "d"), *P)[0] == 2
              and not (t / "Dropbox").exists())

        t01 = (fix / "transcript" / "T01.txt").read_bytes()
        rc, out = cli("turn", "--text-file", str(fix / "transcript" / "T01.txt"), *P)
        check("turn records T01 byte for byte with its 20 units",
              rc == 0 and (run / "transcript" / "T01.txt").read_bytes() == t01
              and len(json.loads((run / "units.json").read_text(encoding="utf-8"))) == 20)
        rc, out = cli("turn", "--text-file", str(fix / "transcript" / "T01.txt"), *P)
        check("the same turn text recorded twice: ALREADY, exit 0, nothing new",
              rc == 0 and "ALREADY" in out and not (run / "transcript" / "T02.txt").exists()
              and len(json.loads((run / "STATE.json").read_text(encoding="utf-8"))["turns"]) == 1)
        rc, out = cli("turn", "--text-file", "-", *P, stdin=(fix / "transcript" / "T02.txt").read_bytes())
        check("turn from stdin is T02", rc == 0 and "TURN T02" in out
              and (run / "transcript" / "T02.txt").read_bytes()
              == (fix / "transcript" / "T02.txt").read_bytes())
        check("an empty turn is refused (exit 1)",
              cli("turn", "--text-file", "-", *P, stdin=b"  \n")[0] == 1)

        for k in range(4):
            rc, _ = cli("ask", "--text", f"question {k}?", "--recommend", "x", *P)
        st = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        check("four questions in one turn are recorded",
              rc == 0 and [q["turn"] for q in st["question_log"]] == ["T02"] * 4)
        rc, out = cli("ask", "--text", "a fifth one?", *P)
        st2 = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        check("a fifth question in one turn: exit 1, OVER-BUDGET, nothing recorded",
              rc == 1 and "OVER-BUDGET" in out and st2 == st)
        cli("answer", "Q1", "--unknown", *P)
        rc, out = cli("ask", "--text", "Question 0?", *P)
        check("a question answered 'I do not know' is never asked again (exit 1)",
              rc == 1 and "ALREADY-UNKNOWN" in out)
        st = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        st["question_log"] += [{"id": f"Q{k}", "turn": f"T9{k % 5}", "kind": "question",
                                "text": f"old {k}", "status": "answered"} for k in range(5, 21)]
        (run / "STATE.json").write_text(json.dumps(st), encoding="utf-8")
        cli("turn", "--text-file", "-", *P, stdin=(fix / "transcript" / "T03.txt").read_bytes())
        rc, out = cli("ask", "--text", "the twenty-first?", *P)
        check("a 21st question in a run: exit 1, OVER-BUDGET, nothing recorded",
              rc == 1 and "OVER-BUDGET" in out and "per run" in out)

        rc, out = cli("intake-check", *P)
        check("intake-check with no ledger: pending (exit 1)", rc == 1 and "INTAKE-PENDING" in out)
        shutil.copy(fix / "golden" / "ledger.json", run / "ledger.json")
        rc, out = cli("intake-check", *P)
        check("intake-check passes the golden ledger on the three recorded turns", rc == 0)
        led = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
        for it in led["items"]:
            if it["id"] == "I06":
                it["numbers"] = [n for n in it["numbers"] if n["nid"] != "N06b"]
        (run / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
        rc, out = cli("intake-check", *P)
        check("a spoken number that vanished from the ledger: exit 1 (FACTS, the 60)",
              rc == 1 and "FACTS" in out and "60" in out)
        led = json.loads((fix / "golden" / "ledger.json").read_text(encoding="utf-8"))
        byid = {i["id"]: i for i in led["items"]}
        byid["I01"]["kind"] = "todo"
        byid["I02"]["slot"] = "misc.thing"
        byid["I21"]["supersedes"] = "I99"
        led["items"] = [i for i in led["items"] if i["id"] != "I19"]
        led["dropped"].append({"src": "T01.S005", "why": "filler"})
        (run / "ledger.json").write_text(json.dumps(led, ensure_ascii=False), encoding="utf-8")
        rc, out = cli("intake-check", *P)
        check("an uncovered unit, a plan kind, an unread slot, a dangling supersedes and a "
              "dropped unit that carries a number each fail",
              rc == 1 and "uncovered T01.S019" in out and "KIND I01" in out and "SLOT I02" in out
              and "SUPERSEDES I21" in out and "DROPPED-NUMBER T01.S005" in out)
        shutil.copy(fix / "golden" / "ledger.json", run / "ledger.json")
        (run / "transcript" / "T02.txt").write_bytes(b"edited")
        rc, out = cli("intake-check", *P)
        check("a transcript edited after `turn` is TRANSCRIPT-ALTERED (exit 1)",
              rc == 1 and "TRANSCRIPT-ALTERED T02" in out)
        (run / "transcript" / "T02.txt").write_bytes((fix / "transcript" / "T02.txt").read_bytes())

        rc, out = cli("status", *P)
        check("status prints the fixed reply shape from disk",
              rc == 0 and all(h in out for h in ("Board", "Written this turn", "Questions (",
                                                 "Docx  not rendered yet")))
        rc, out = cli("stop-check", *P)
        check("stop-check names the turn with no reply (exit 1)", rc == 1 and "close-turn" in out)
        cli("close-turn", *P)
        rc, out = cli("stop-check", *P)
        check("after close-turn, with a clean intake and no slice, stop-check is clear",
              rc == 0 and "CLEAR" in out)
        sdir = run / "sections" / "results_and_discussion"
        sdir.mkdir(parents=True)
        (sdir / "p01.md").write_text("<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n",
                                     encoding="utf-8")
        rc, out = cli("stop-check", *P)
        check("stop-check on a slice that was never gated: exit 1 (gate)",
              rc == 1 and "gate:" in out)
        ds.run_gate(run)
        (sdir / "p01.md").write_text("<!-- src: I04 -->\nThe titer reached {{N:N04a}} (Fig. 2).\n",
                                     encoding="utf-8")
        rc, out = cli("stop-check", *P)
        check("stop-check on a run with a stale slice: exit 1 (STALE-SLICE)",
              rc == 1 and "STALE-SLICE" in out)

        rc, out = cli("finish", *P)
        check("finish before the decision turn: exit 1", rc == 1)
        st = json.loads((run / "STATE.json").read_text(encoding="utf-8"))
        st["question_log"].append({"id": "D1", "turn": "T03", "kind": "decision"})
        (run / "STATE.json").write_text(json.dumps(st), encoding="utf-8")
        before = (run / "STATE.json").read_bytes()
        rc, out = cli("decisions", *P)
        check("a second decision turn: exit 1, nothing recorded",
              rc == 1 and "DECISION-TURN-EXISTS" in out and (run / "STATE.json").read_bytes() == before)
        rc, out = cli("finish", *P)
        check("finish: phase done and the pointer cleared",
              rc == 0 and json.loads((run / "STATE.json").read_text(encoding="utf-8"))["phase"] == "done"
              and json.loads(Path(ptr).read_text(encoding="utf-8"))["run"] is None)
        check("turn after finish: no open run, exit 1",
              cli("turn", "--text-file", "-", *P, stdin=b"more")[0] == 1)

        rc, out = cli("start", "p2", "--root", root, *P)
        run2 = t / "drafts" / "p2"
        (run2 / "STATE.json").write_text("{broken", encoding="utf-8")
        rc, out = cli("turn", "--text-file", "-", *P, stdin=b"text")
        check("an unreadable STATE.json: turn exits 2 and writes nothing",
              rc == 2 and (run2 / "STATE.json").read_text(encoding="utf-8") == "{broken"
              and not any((run2 / "transcript").iterdir()))
        for cmd in (("ask", "--text", "q?"), ("decisions",), ("stop-check",), ("status",)):
            rc, _ = cli(*cmd, *P)
            check(f"an unreadable STATE.json: {cmd[0]} exits 2, nothing overwritten",
                  rc == 2 and (run2 / "STATE.json").read_text(encoding="utf-8") == "{broken")
        Path(ptr).write_text("{bad", encoding="utf-8")
        check("an unreadable pointer is BLIND for stop-check (exit 2)", cli("stop-check", *P)[0] == 2)
        rc, out = cli("start", "--root", root, *P)
        check("start with no id picks draft-<yymmdd> and overwrites only the pointer",
              rc == 0 and "START draft-" in out)

        # session binding: an integration acts only for the session the pointer names
        def ptr_json() -> dict:
            return json.loads(Path(ptr).read_text(encoding="utf-8"))

        saved_env = os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        try:
            rc, out = cli("start", "b1", "--root", root, "--session", "sess-A", *P)
            check("start --session binds the pointer (schema 2, session sess-A)",
                  rc == 0 and ptr_json()["schema"] == 2 and ptr_json()["session"] == "sess-A"
                  and "bound to session sess-A" in out)
            rc, out = cli("which", *P)
            check("which names the bound session", rc == 0 and "session=sess-A" in out)
            rc, out = cli("start", "b2", "--root", root, *P)
            check("start with no --session and no $CLAUDE_CODE_SESSION_ID: open but UNBOUND",
                  rc == 0 and ptr_json()["session"] is None and "UNBOUND" in out)
            os.environ["CLAUDE_CODE_SESSION_ID"] = "sess-env"
            rc, out = cli("bind", *P)
            check("bind with no --session takes $CLAUDE_CODE_SESSION_ID; run unchanged",
                  rc == 0 and ptr_json()["session"] == "sess-env"
                  and ptr_json()["run"] == str((t / "drafts" / "b2").resolve()))
            rc, out = cli("bind", "--session", "sess-B", *P)
            check("bind --session re-binds and names the old session",
                  rc == 0 and ptr_json()["session"] == "sess-B" and "was sess-env" in out)
            before = Path(ptr).read_bytes()
            rc, out = cli("bind", "--session", "bad/id", *P)
            check("bind with a session id that is not a plain token: exit 1, pointer unchanged",
                  rc == 1 and Path(ptr).read_bytes() == before)
            rc, out = cli("resume", "b1", "--root", root, "--session", "sess-C", *P)
            check("resume --session binds the resumed run",
                  rc == 0 and ptr_json()["session"] == "sess-C"
                  and ptr_json()["run"] == str((t / "drafts" / "b1").resolve()))
            st_b1 = json.loads((t / "drafts" / "b1" / "STATE.json").read_text(encoding="utf-8"))
            st_b1["phase"] = "decisions"
            st_b1["question_log"].append({"id": "D1", "turn": "T01", "kind": "decision"})
            (t / "drafts" / "b1" / "STATE.json").write_text(json.dumps(st_b1), encoding="utf-8")
            cli("finish", *P)
            check("finish clears run and session",
                  ptr_json()["run"] is None and ptr_json()["session"] is None)
            rc, out = cli("bind", "--session", "sess-D", *P)
            check("bind with no open run: exit 1", rc == 1 and "no open" in out)

            # a start message that carried content, saved by the prompt router for this session
            said = "내가 말할 테니 논문 써줘.\n첫째, 반응은 30 °C에서 6시간 돌렸다.\r\n".encode("utf-8")
            sp = Path(ptr).parent / "dictate_start" / "sess-S.txt"
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_bytes(said)
            rc, out = cli("start", "s1", "--root", root, "--session", "sess-S", *P)
            run_s1 = t / "drafts" / "s1"
            check("start records the saved start message as T01 byte for byte and deletes it",
                  rc == 0 and "TURN T01" in out and not sp.exists()
                  and (run_s1 / "transcript" / "T01.txt").read_bytes() == said)
            sp.write_bytes(said)
            rc, out = cli("start", "s2", "--root", root, "--session", "other", *P)
            check("a start message saved for another session is not taken",
                  rc == 0 and sp.exists() and not (t / "drafts" / "s2" / "transcript" / "T01.txt").exists())
            old = sp.stat().st_mtime - STASH_MAX_AGE_S - 60
            os.utime(sp, (old, old))
            rc, out = cli("start", "s3", "--root", root, "--session", "sess-S", *P)
            check("a saved start message older than 6 h is ignored",
                  rc == 0 and "older than 6 h" in out
                  and not (t / "drafts" / "s3" / "transcript" / "T01.txt").exists())
        finally:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            if saved_env is not None:
                os.environ["CLAUDE_CODE_SESSION_ID"] = saved_env

    print(f"self-test: {'ALL PASSED' if not n_fail else f'{n_fail} FAILED'}")
    return 1 if n_fail else 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
RUN_CMDS = ("turn", "ask", "answer", "intake-check", "intake-contract", "drive", "status",
            "close-turn", "decisions", "finish", "stop-check")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("start")
    p.add_argument("paper_id", nargs="?")
    p.add_argument("--root")
    p.add_argument("--data-root")
    p.add_argument("--session", help="session to bind (default $CLAUDE_CODE_SESSION_ID)")
    p = sub.add_parser("resume")
    p.add_argument("target")
    p.add_argument("--root")
    p.add_argument("--session", help="session to bind (default $CLAUDE_CODE_SESSION_ID)")
    p = sub.add_parser("bind")
    p.add_argument("--session", help="session to bind (default $CLAUDE_CODE_SESSION_ID)")
    sub.add_parser("which")
    for name in RUN_CMDS:
        p = sub.add_parser(name)
        if name == "answer":
            p.add_argument("qid")
        p.add_argument("run_dir", nargs="?", help="default: the open run of the pointer")
        if name == "turn":
            p.add_argument("--text-file", required=True, help="the turn text, or - for stdin")
        if name == "ask":
            p.add_argument("--text", required=True)
            p.add_argument("--recommend")
            p.add_argument("--slot")
        if name == "answer":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--unknown", action="store_true")
            g.add_argument("--text")
        if name == "intake-contract":
            p.add_argument("--out")
        if name == "drive":
            p.add_argument("--max-lanes", type=int, default=10)
            p.add_argument("--model", default="sonnet")
            p.add_argument("--no-render", action="store_true")
    for p in list(sub.choices.values()):
        p.add_argument("--pointer", help="open-run pointer file (default "
                                         "~/.manuscript_dictate/open_run.json or $DICTATE_POINTER)")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.cmd:
        ap.error("a command is required")
    ptr = pointer_path(args.pointer)
    try:
        if args.cmd == "start":
            return cmd_start(args.paper_id, root_path(args.root), args.data_root, ptr,
                             session_id(args.session))
        if args.cmd == "resume":
            return cmd_resume(args.target, root_path(args.root), ptr, session_id(args.session))
        if args.cmd == "bind":
            return cmd_bind(ptr, session_id(args.session))
        if args.cmd == "which":
            return cmd_which(ptr)
        run = resolve_run(args.run_dir, ptr)
        if args.cmd == "stop-check":
            return cmd_stop_check(run)
        if run is None:
            raise Refused("no open dictate run (`dictate_run.py start` opens one): nothing recorded")
        if args.cmd == "turn":
            if args.text_file == "-":
                data = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
            else:
                try:
                    data = Path(args.text_file).read_bytes()
                except OSError as exc:
                    raise Blind(f"turn text unreadable: {exc}") from exc
            return cmd_turn(run, data)
        if args.cmd == "ask":
            return cmd_ask(run, args.text, args.recommend, args.slot)
        if args.cmd == "answer":
            return cmd_answer(run, args.qid, args.unknown, args.text)
        if args.cmd == "intake-check":
            return cmd_intake_check(run)
        if args.cmd == "intake-contract":
            text = intake_contract(run)
            if args.out:
                _write_text(Path(args.out), text)
                print(f"intake contract -> {args.out}")
            else:
                print(text)
            return 0
        if args.cmd == "drive":
            return cmd_drive(run, args.max_lanes, args.model, not args.no_render)
        if args.cmd in ("status", "close-turn"):
            return cmd_status(run, args.cmd == "close-turn")
        if args.cmd == "decisions":
            return cmd_decisions(run)
        if args.cmd == "finish":
            return cmd_finish(run, ptr)
    except Refused as exc:
        print(f"dictate_run {args.cmd}: {exc}")
        return 1
    except (Blind, ds.Blind, gate.Blind) as exc:
        print(f"dictate_run {args.cmd}: BLIND: {exc}")
        print("RESULT: BLIND (not a pass: nothing was written)")
        return 2
    return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
