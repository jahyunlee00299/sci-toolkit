#!/usr/bin/env python3
"""Gate record of a dictate run: which slice passed the grounding gate, and on what bytes.

A drafted paragraph (`sections/<slug>/pNN.md`) may be rendered into the manuscript only
when `draft_ground.py` passed on exactly the bytes that are on disk now, against exactly
the ledger that is on disk now. "It passed earlier" is not that: a correction that
supersedes a number, a reconcile that turns a value into a conflict, or a hand edit of
the slice all leave an old PASS behind. This script writes the record and answers the
question; the renderer (any script given as `DICTATE_RENDERER`, called with `--prose RUN`) refuses a
run whose answer is not clean.

    dictate_gate.py <run> --record     run the gate on every slice, write <run>/gate.json
    dictate_gate.py <run>              verify: is every slice on disk recorded, fresh and PASS

Two gates are recorded: `draft_ground.py` on every slice, and `dictate_packet.py --check`
on every section the packet knows (dictate_packet.SECTION_SLOTS: the Results family,
introduction, materials_and_methods, conclusions, abstract, highlights, cover_letter);
another section is recorded as `"packet": "n/a"`, grounding gate only.

gate.json
    {"schema": 2, "gates": ["draft_ground", "dictate_packet"],
     "ledger_sha256": "...", "allow_sha256": "..." | null, "reconcile_sha256": "..." | null,
     "pool_sha256": "..." | null, "pool_sources": "..." | null,
     "slices": {"sections/<slug>/pNN.md": {"sha256": "...", "deps_sha256": "...",
                                             "result": "PASS" | "FAIL", "findings": ["CODE", ...]}},
     "sections": {"<slug>": {"packet": "PASS" | "FAIL" | "n/a", "findings": ["CODE", ...],
                             "detail": ["..."]}}}

`deps_sha256` is a fingerprint of the ledger items the slice rests on (header ids, the
owners of its number tokens and of its holes) taken when the slice text was first gated.
A re-record keeps it while the slice bytes are the same, so an item that changed under an
unchanged paragraph (a reconcile that moved a status, an edited statement) is STALE-DEPS:
the paragraph must be rewritten, or accepted as it stands with `--record --accept-deps`.

Citation pool (`dictate_cite.py`): the grounding gate runs with the run's pool
(`citations/pool.json`; no pool = an empty one), so a marker the pool cannot back with a
stored source and a quote fails its slice (CITE-UNPOOLED, CITE-MISMATCH, CITE-UNSTORED,
CITE-UNSUPPORTED). The dependency fingerprint of a slice also holds the citation its items
carry now and the state of every record it cites, so a source that appears (a hole closed by
`dictate_cite.py resolve --apply`) or disappears (a citation that no longer stands) makes the
paragraph STALE-DEPS. The record keeps the sha256 of the pool file and a fingerprint of every
stored source; a change of either after the gate is STALE-POOL.

Verify findings
    GATE-FAIL          the recorded result of the slice, or of its section, is FAIL
    STALE-SLICE        the slice changed after it was gated
    STALE-LEDGER       the ledger (or the allow list) changed after the gate ran
    STALE-POOL         the citation pool, or a stored source it points to, changed after the gate
    UNRECORDED         a slice on disk has no record
    MISSING            a recorded slice is no longer on disk (the record is older than the run)

An optional `<run>/allow.json` (extra bare-number patterns, `draft_ground.py --allow`) is
used when present and is part of the freshness check. So is `<run>/reconcile.json`: the
packet of the Experimental section reads its `no-source` settings (required method holes).

Exit: 0 every slice recorded, fresh and PASS | 1 a finding above (or, with --record, a
      slice that fails the gate) | 2 BLIND: no run, no ledger, no slice, no or unreadable
      record. Exit 2 is never a pass.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hole_check  # noqa: E402
import draft_ground as dg  # noqa: E402
import dictate_packet as dp  # noqa: E402
import dictate_cite as dc  # noqa: E402

SCHEMA = 2
RECORD = "gate.json"
SLICE_RE = re.compile(r"p\d+\.md")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_]*")


class Blind(Exception):
    """Something needed to gate or to verify the run is missing or unreadable."""


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise Blind(f"{path}: unreadable ({exc})") from exc


def slice_files(run_dir: Path) -> dict[str, Path]:
    """rel path (posix) -> file, for every sections/<slug>/pNN.md of the run, in order."""
    root = run_dir / "sections"
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out
    for sec in sorted(p for p in root.iterdir() if p.is_dir() and SLUG_RE.fullmatch(p.name)):
        for f in sorted(q for q in sec.iterdir() if q.is_file() and SLICE_RE.fullmatch(q.name)):
            out[f"sections/{sec.name}/{f.name}"] = f
    return out


def _inputs(run_dir: Path) -> tuple[Path, Path | None, dict[str, Path]]:
    if not run_dir.is_dir():
        raise Blind(f"run directory not found: {run_dir}")
    ledger = run_dir / "ledger.json"
    if not ledger.is_file():
        raise Blind(f"ledger not found: {ledger}")
    files = slice_files(run_dir)
    if not files:
        raise Blind(f"no sections/<slug>/pNN.md slice under {run_dir}")
    allow = run_dir / "allow.json"
    return ledger, (allow if allow.is_file() else None), files


def _pool(run_dir: Path) -> dc.Pool:
    try:
        return dc.load_run_pool(run_dir)
    except dc.Blind as exc:
        raise Blind(str(exc)) from exc


def _item_payload(item):
    """An item as the fingerprint sees it: its ledger `cites` are replaced by the citation
    the pool backs now (below), so bringing the ledger in line after a source vanished
    does not stale the paragraph a second time."""
    if isinstance(item, dict) and "cites" in item:
        return {k: v for k, v in item.items() if k != "cites"}
    return item


def slice_deps(lines: list[str], ledger: dg.Ledger, pool: dc.Pool | None = None) -> str:
    """Fingerprint of the ledger items a slice rests on (and of their citations)."""
    ids: set[str] = set()
    for _, hdr, inline in dg.slice_paragraphs(list(enumerate(lines, 1))):
        ids.update(hdr)
        ids.update(inline)
    nids: list[str] = []
    for line in lines:
        nids += [nid for nid, _ in dg.nid_tokens(line)]
        for expr, _ in dg.expr_tokens(line):
            try:
                dg.eval_expr(expr, ledger, nids)
            except (dg.ExprError, ValueError, ZeroDivisionError):
                pass
    for h in hole_check.scan_text(lines, "s")[0]:
        if h.get("dialect") == "canonical":
            if h["id"] in ledger.numbers:
                nids.append(h["id"])
            else:
                ids.add(h["id"])
    for nid in nids:
        ids.add(ledger.numbers[nid][0]["id"] if nid in ledger.numbers else "?" + nid)
    payload = [[i, _item_payload(ledger.items.get(i)), i in ledger.superseded_items]
               for i in sorted(ids)]
    if pool is not None:
        cites = []
        for i in sorted(ids):
            eff = pool.effective(ledger.items[i]) if i in ledger.items else None
            if eff:
                cites.append(["cited", i, eff["keys"], eff["marker"], eff["sha256"],
                              eff["quotes"]])
        cites += pool.marker_deps("\n".join(lines))
        if cites:  # a slice with no citation keeps the fingerprint it had before
            payload.append(cites)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def _packet_gate(run_dir: Path, ledger_data: dict, slug: str, slices: dict) -> dict:
    """dictate_packet --check for one section; per-file findings land on the slice rows."""
    if slug not in dp.SECTION_SLOTS:
        return {"packet": "n/a", "findings": [],
                "detail": ["no packet for this section yet: grounding gate only"]}
    try:
        packet = dp.build_for_run(run_dir, slug, ledger_data)
        found = dp.check(packet, run_dir, ledger_data)
    except dp.Blind as exc:
        return {"packet": "FAIL", "findings": ["PACKET-BLIND"], "detail": [str(exc)]}
    codes, detail = set(), []
    for f in found:
        rel = f"sections/{slug}/{f['loc']}"
        if rel in slices:
            slices[rel]["result"] = "FAIL"
            if f["code"] not in slices[rel]["findings"]:
                slices[rel]["findings"].append(f["code"])
        else:
            codes.add(f["code"])
            detail.append(f"{f['code']}: {f['text']}")
    if packet["problems"]:
        codes.add("LEDGER-MALFORMED")
        detail += packet["problems"]
    return {"packet": "FAIL" if codes else "PASS", "findings": sorted(codes), "detail": detail}


def build_record(run_dir: Path, previous: dict | None = None,
                 accept_deps: bool = False) -> dict:
    """Run both gates on every slice; raises Blind. `previous` (the record on disk) lets an
    unchanged slice keep the dependency fingerprint it was drafted against."""
    ledger_path, allow_path, files = _inputs(run_dir)
    try:
        ledger = dg.load_ledger(str(ledger_path))
        ledger_data = json.loads(ledger_path.read_text(encoding="utf-8"))
        extra = dg.load_allow(str(allow_path) if allow_path else None)
    except dg.Blind as exc:
        raise Blind(str(exc)) from exc
    pool = _pool(run_dir)
    prev_slices = (previous or {}).get("slices") or {}
    slices: dict[str, dict] = {}
    holes: list[dict] = []
    n_text = 0
    for rel, path in files.items():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise Blind(f"{path}: unreadable ({exc})") from exc
        n_text += any(dg.COMMENT_RE.sub("", ln).strip() for ln in lines)
        findings, _ = dg.scan_lines(lines, rel, ledger, extra, pool)
        codes = sorted({f["code"] for f in findings})
        if not any(dg.COMMENT_RE.sub("", ln).strip() for ln in lines):
            codes.append("EMPTY")
        sha, deps = _sha(path), slice_deps(lines, ledger, pool)
        old = prev_slices.get(rel) if isinstance(prev_slices.get(rel), dict) else {}
        if old.get("sha256") == sha and old.get("deps_sha256") and not accept_deps:
            if old["deps_sha256"] != deps:
                codes.append("STALE-DEPS")
            deps = old["deps_sha256"]
        slices[rel] = {"sha256": sha, "deps_sha256": deps,
                       "result": "FAIL" if codes else "PASS", "findings": codes}
        holes += hole_check.scan_text(lines, rel)[0]
    if not n_text:
        raise Blind(f"the slices under {run_dir / 'sections'} hold no text")
    # One hole id with two different needs is a defect of every slice that carries the id.
    for p in hole_check._duplicate_ids(holes):
        for h in holes:
            if h.get("dialect") == "canonical" and h["id"] == p["loc"]:
                rel = h["loc"].rsplit(":", 1)[0]
                slices[rel]["result"] = "FAIL"
                if "HOLE-BAD" not in slices[rel]["findings"]:
                    slices[rel]["findings"].append("HOLE-BAD")
    sections = {slug: _packet_gate(run_dir, ledger_data, slug, slices)
                for slug in sorted({rel.split("/")[1] for rel in files})}
    return {"schema": SCHEMA, "gates": ["draft_ground", "dictate_packet"],
            "ledger_sha256": _sha(ledger_path),
            "allow_sha256": _sha(allow_path) if allow_path else None,
            "reconcile_sha256": _reconcile_sha(run_dir),
            "pool_sha256": dc.pool_sha(run_dir), "pool_sources": pool.fingerprint(),
            "slices": slices, "sections": sections}


def _reconcile_sha(run_dir: Path) -> str | None:
    p = run_dir / "reconcile.json"
    return _sha(p) if p.is_file() else None


def write_record(run_dir: Path, record: dict) -> Path:
    """Temp file in the run directory, then os.replace; the temp is removed on failure."""
    target = run_dir / RECORD
    fd, tmp = tempfile.mkstemp(prefix=".gate_", suffix=".json", dir=str(run_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return target


def load_record(run_dir: Path) -> dict:
    p = run_dir / RECORD
    if not p.is_file():
        raise Blind(f"no gate record: {p} (run dictate_gate.py <run> --record)")
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"gate record unreadable ({type(exc).__name__}: {exc})") from exc
    if not isinstance(rec, dict) or rec.get("schema") != SCHEMA \
            or not isinstance(rec.get("slices"), dict) or not rec.get("ledger_sha256"):
        raise Blind(f"{p}: not a schema-{SCHEMA} gate record")
    return rec


def verify(run_dir: Path) -> tuple[list[dict], dict[str, Path]]:
    """(findings, slice files). Empty findings = every slice on disk is recorded, fresh
    and PASS. Raises Blind when that cannot be judged."""
    ledger_path, allow_path, files = _inputs(run_dir)
    rec = load_record(run_dir)
    findings: list[dict] = []
    if rec["ledger_sha256"] != _sha(ledger_path):
        findings.append({"code": "STALE-LEDGER", "loc": "ledger.json",
                         "text": "the ledger changed after the gate ran"})
    if rec.get("allow_sha256") != (_sha(allow_path) if allow_path else None):
        findings.append({"code": "STALE-LEDGER", "loc": "allow.json",
                         "text": "the allow list changed after the gate ran"})
    if rec.get("reconcile_sha256") != _reconcile_sha(run_dir):
        findings.append({"code": "STALE-LEDGER", "loc": "reconcile.json",
                         "text": "reconcile.json changed after the gate ran"})
    pool = _pool(run_dir)
    if rec.get("pool_sha256") != dc.pool_sha(run_dir) \
            or rec.get("pool_sources") != pool.fingerprint():
        findings.append({"code": "STALE-POOL", "loc": str(dc.POOL_REL.as_posix()),
                         "text": "the citation pool or a stored source changed after the gate ran"})
    for rel, path in files.items():
        row = rec["slices"].get(rel)
        if not isinstance(row, dict):
            findings.append({"code": "UNRECORDED", "loc": rel, "text": "slice was never gated"})
        elif row.get("sha256") != _sha(path):
            findings.append({"code": "STALE-SLICE", "loc": rel,
                             "text": "slice changed after it was gated"})
        elif row.get("result") != "PASS":
            findings.append({"code": "GATE-FAIL", "loc": rel,
                             "text": ", ".join(row.get("findings") or []) or "recorded as failed"})
    for slug in sorted({rel.split("/")[1] for rel in files}):
        row = (rec.get("sections") or {}).get(slug)
        if isinstance(row, dict) and row.get("packet") == "FAIL":
            findings.append({"code": "GATE-FAIL", "loc": f"sections/{slug}",
                             "text": "; ".join(row.get("detail") or row.get("findings") or [])})
    for rel in sorted(set(rec["slices"]) - set(files)):
        findings.append({"code": "MISSING", "loc": rel,
                         "text": "recorded slice is no longer on disk"})
    return findings, files


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _print_record(record: dict) -> int:
    bad = 0
    for rel, row in record["slices"].items():
        bad += row["result"] != "PASS"
        print(f"{row['result']:<5} {rel}" + (f"  {', '.join(row['findings'])}"
                                              if row["findings"] else ""))
    for slug, row in record["sections"].items():
        bad += row["packet"] == "FAIL"
        print(f"{row['packet']:<5} sections/{slug} (packet)"
              + (f"  {'; '.join(row['detail'])}" if row["detail"] else ""))
    n = len(record["slices"]) + len(record["sections"])
    print(f"dictate_gate: {n - bad} of {n} slice and section verdict(s) not failing, "
          "record written")
    print("RESULT: " + ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


def _print_verify(findings: list[dict], n: int) -> int:
    for f in findings:
        print(f"{f['code']:<13} {f['loc']}  {f['text']}")
    print(f"dictate_gate: {n} slice(s) on disk, {len(findings)} finding(s)")
    print("RESULT: " + ("PASS (every slice recorded, fresh and passing)" if not findings
                        else "FAIL"))
    return 1 if findings else 0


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
        {"id": "I02", "kind": "observation", "src": ["T01.S002"], "slot": "results.early",
         "en": "The early yield was about 60%.",
         "numbers": [num("N02a", 60, "%", "conflict")]}]}
    good1 = "<!-- src: I01 -->\nThe yield reached {{N:N01a}} after {{N:N01b}} (Fig. 1).\n"
    good2 = ("<!-- src: I02 -->\nThe early yield was "
             "[[HOLE:num:N02a|early yield; author said 60, rawdata differs]].\n")

    def make(root: Path, slices: dict, led: dict | None = ledger) -> Path:
        run = root / "run"
        run.mkdir()
        if led is not None:
            (run / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
        for rel, text in slices.items():
            p = run / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return run

    def codes(run: Path) -> list[str]:
        return sorted(f["code"] for f in verify(run)[0])

    def cli(*argv: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return main(list(argv))

    def blind(fn) -> bool:
        try:
            fn()
        except Blind:
            return True
        return False

    two = {"sections/results/p01.md": good1, "sections/results/p02.md": good2}
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        check("no record yet is BLIND, not a pass", blind(lambda: verify(run)))
        rec = build_record(run)
        write_record(run, rec)
        check("two grounded slices are recorded as PASS",
              [r["result"] for r in rec["slices"].values()] == ["PASS", "PASS"])
        check("a fresh passing record verifies clean", codes(run) == [])
        check("no temp file is left beside the record",
              sorted(p.name for p in run.iterdir()) == ["gate.json", "ledger.json", "sections"])
        (run / "sections/results/p01.md").write_text(good1 + " ", encoding="utf-8")
        check("an edited slice is STALE-SLICE", codes(run) == ["STALE-SLICE"])
        (run / "sections/results/p01.md").write_text(good1, encoding="utf-8")
        check("restoring the bytes makes it fresh again", codes(run) == [])
        (run / "sections/results/p03.md").write_text(good1, encoding="utf-8")
        check("a slice written after the gate is UNRECORDED", codes(run) == ["UNRECORDED"])
        (run / "sections/results/p03.md").unlink()
        (run / "sections/results/p02.md").unlink()
        check("a recorded slice that was deleted is MISSING", codes(run) == ["MISSING"])
        (run / "sections/results/p02.md").write_text(good2, encoding="utf-8")
        led2 = json.loads(json.dumps(ledger))
        led2["items"].append({"id": "I03", "kind": "correction", "src": ["T02.S001"],
                              "supersedes": "I01", "numbers": []})
        (run / "ledger.json").write_text(json.dumps(led2), encoding="utf-8")
        check("a ledger changed after the gate is STALE-LEDGER", codes(run) == ["STALE-LEDGER"])
        rec2 = build_record(run)
        write_record(run, rec2)
        check("re-gating after the correction fails the slice that prints the superseded number",
              rec2["slices"]["sections/results/p01.md"]["result"] == "FAIL"
              and "TOKEN-SUPERSEDED" in rec2["slices"]["sections/results/p01.md"]["findings"]
              and rec2["slices"]["sections/results/p02.md"]["result"] == "PASS")
        check("a fresh record of a failed slice verifies as GATE-FAIL", codes(run) == ["GATE-FAIL"])
        (run / "allow.json").write_text('["\\\\b24\\\\b"]', encoding="utf-8")
        check("an allow list added after the gate is stale too",
              codes(run) == ["GATE-FAIL", "STALE-LEDGER"])

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/results/p01.md": "<!-- src: I01 -->\nThe yield was 78%.\n"})
        rec = build_record(run)
        check("a bare number fails the slice (UNGROUNDED)",
              "UNGROUNDED" in rec["slices"]["sections/results/p01.md"]["findings"])

    with tempfile.TemporaryDirectory() as t:
        clash = {"sections/results/p01.md": good2,
                 "sections/discussion/p01.md":
                     "<!-- src: I02 -->\nThe value [[HOLE:num:N02a|another need]] is open.\n"}
        rec = build_record(make(Path(t), clash))
        check("one hole id with two needs fails both slices that carry it",
              all(r["result"] == "FAIL" and "HOLE-BAD" in r["findings"]
                  for r in rec["slices"].values()))

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/results/p01.md": good1,
                             "sections/results/p02.md": "<!-- src: I01 -->\n",
                             "sections/results/notes.md": "The yield was 78%.\n",
                             "sections/Bad Name/p01.md": "The yield was 78%.\n"})
        rec = build_record(run)
        check("a slice with a header and no text is recorded as EMPTY",
              "EMPTY" in rec["slices"]["sections/results/p02.md"]["findings"])
        check("only sections/<slug>/pNN.md files are slices",
              sorted(rec["slices"]) == ["sections/results/p01.md", "sections/results/p02.md"])

    # ---- the packet gate and the dependency fingerprint ----
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/results/p01.md": good1})
        rec = build_record(run)
        check("a write item in no slice fails the section, not the slice (ITEM-UNUSED)",
              rec["sections"]["results"]["packet"] == "FAIL"
              and "ITEM-UNUSED" in rec["sections"]["results"]["findings"]
              and rec["slices"]["sections/results/p01.md"]["result"] == "PASS")
        write_record(run, rec)
        check("a failed section verdict verifies as GATE-FAIL on the section",
              [(f["code"], f["loc"]) for f in verify(run)[0]] == [("GATE-FAIL", "sections/results")])
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/results/p01.md":
                             "<!-- src: I01 -->\nThe yield reached {{N:N01a}} after {{N:N01b}}.\n",
                             "sections/results/p02.md": good2})
        rec = build_record(run)
        check("a paragraph that never cites its display fails that slice (NO-DISPLAY)",
              rec["slices"]["sections/results/p01.md"]["findings"] == ["NO-DISPLAY"]
              and rec["slices"]["sections/results/p02.md"]["result"] == "PASS")
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/methods/p01.md":
                             "<!-- src: I01 -->\nThe run took {{N:N01b}}.\n"})
        rec = build_record(run)
        check("a section the packet does not know is recorded as n/a, grounding gate only",
              rec["sections"]["methods"]["packet"] == "n/a"
              and rec["slices"]["sections/methods/p01.md"]["result"] == "PASS")
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        write_record(run, build_record(run))
        led3 = json.loads(json.dumps(ledger))
        led3["items"].append({"id": "I09", "kind": "answer", "src": ["T02.S009"],
                              "slot": "front.journal", "en": "later", "numbers": []})
        (run / "ledger.json").write_text(json.dumps(led3), encoding="utf-8")
        rec = build_record(run, load_record(run))
        check("a ledger change that touches no cited item leaves every slice PASS after a re-gate",
              [r["result"] for r in rec["slices"].values()] == ["PASS", "PASS"])
        write_record(run, rec)
        led3["items"][1]["numbers"][0]["status"] = "rounding"   # reconcile settled the conflict
        (run / "ledger.json").write_text(json.dumps(led3), encoding="utf-8")
        rec = build_record(run, load_record(run))
        check("an item that changed under an unchanged paragraph is STALE-DEPS on that slice only",
              rec["slices"]["sections/results/p02.md"]["findings"] == ["STALE-DEPS"]
              and rec["slices"]["sections/results/p01.md"]["result"] == "PASS")
        write_record(run, rec)
        rec = build_record(run, load_record(run))
        check("STALE-DEPS survives a second re-gate of the same bytes",
              rec["slices"]["sections/results/p02.md"]["findings"] == ["STALE-DEPS"])
        (run / "sections/results/p02.md").write_text(
            "<!-- src: I02 -->\nThe early yield was {{N:N02a}}.\n", encoding="utf-8")
        rec = build_record(run, load_record(run))
        check("rewriting the paragraph clears it",
              rec["slices"]["sections/results/p02.md"]["result"] == "PASS")
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        write_record(run, build_record(run))
        led4 = json.loads(json.dumps(ledger))
        led4["items"][0]["en"] = "The yield reached 78% after one day."
        (run / "ledger.json").write_text(json.dumps(led4), encoding="utf-8")
        check("CLI --record reports the stale paragraph (exit 1)", cli(str(run), "--record") == 1)
        check("CLI --record --accept-deps takes the text as it stands (exit 0)",
              cli(str(run), "--record", "--accept-deps") == 0 and codes(run) == [])

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/materials_and_methods/p01.md":
                             "<!-- src: I01 -->\nThe yield reached {{N:N01a}} (Fig. 1).\n"})
        rec = build_record(run)
        check("a methods section  with no method item in the ledger fails "
              "its packet instead of passing as n/a",
              rec["sections"]["materials_and_methods"]["packet"] == "FAIL"
              and rec["sections"]["materials_and_methods"]["findings"] == ["PACKET-BLIND"])
        write_record(run, rec)
        (run / "reconcile.json").write_text('{"items": []}', encoding="utf-8")
        check("a reconcile.json written after the gate is STALE-LEDGER",
              "STALE-LEDGER" in codes(run))

    # ---- the citation pool ----
    import shutil
    intro = {"items": [
        {"id": "I25", "kind": "cite_wish", "src": ["T03.S002"], "slot": "introduction.prior_work",
         "en": "A regenerating enzyme is commonly coupled so that the cofactor is reused.",
         "numbers": [], "cites": ["R1"]},
        {"id": "I27", "kind": "method", "src": ["T03.S004"], "slot": "introduction.aim",
         "en": "In this work, both reactions were run together.", "numbers": []}]}
    cited = ("<!-- src: I25,I27 -->\nA regenerating enzyme is commonly coupled so that the "
             "cofactor is reused {Aster, 2019 #9001}. In this work, both reactions were run "
             "together.\n")
    fxc = HERE / "tests" / "fixtures" / "dictate_cascade" / "citations"
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/introduction/p01.md": cited}, led=intro)
        shutil.copytree(fxc, run / "citations")
        rec = build_record(run)
        write_record(run, rec)
        check("a marker the pool backs (stored, quote found) passes both gates",
              rec["slices"]["sections/introduction/p01.md"]["result"] == "PASS"
              and rec["sections"]["introduction"]["packet"] == "PASS" and codes(run) == []
              and rec["pool_sha256"] and rec["pool_sources"])
        src = run / "citations" / "sources" / "R1_aster_2019.txt"
        src.rename(run / "moved.txt")
        check("the stored source removed after the gate -> verify says STALE-POOL",
              codes(run) == ["STALE-POOL"])
        rec = build_record(run, load_record(run))
        row = rec["slices"]["sections/introduction/p01.md"]
        check("re-gated, the paragraph fails: CITE-UNSTORED, STALE-DEPS, and the reopened "
              "hole is missing from the section",
              {"CITE-UNSTORED", "STALE-DEPS"} <= set(row["findings"])
              and "HOLE-MISSING" in rec["sections"]["introduction"]["findings"])
        (run / "moved.txt").rename(src)
        check("the same bytes back -> fresh again", codes(run) == [])
        (run / "sections/introduction/p01.md").write_text(
            cited.replace("#9001", "#4242"), encoding="utf-8")
        rec = build_record(run, load_record(run))
        check("an invented RecNum fails the slice (CITE-UNPOOLED)",
              "CITE-UNPOOLED" in rec["slices"]["sections/introduction/p01.md"]["findings"])
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/introduction/p01.md": cited}, led=intro)
        rec = build_record(run)
        check("a run with no pool fails any marker (CITE-UNPOOLED); no pool keys recorded",
              "CITE-UNPOOLED" in rec["slices"]["sections/introduction/p01.md"]["findings"]
              and rec["pool_sha256"] is None and rec["pool_sources"] is None)
        (run / "citations").mkdir()
        (run / "citations" / "pool.json").write_text("{bad", encoding="utf-8")
        check("an unreadable pool is BLIND", blind(lambda: build_record(run)))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        write_record(run, build_record(run))
        before = json.loads((run / RECORD).read_text(encoding="utf-8"))["slices"]
        check("slices with no citation keep their earlier fingerprint shape (no pool keys "
              "in their deps)", before["sections/results/p01.md"]["deps_sha256"]
              == slice_deps(good1.splitlines(), dg.Ledger(ledger)))

    with tempfile.TemporaryDirectory() as t:
        check("a missing run directory is BLIND", blind(lambda: build_record(Path(t) / "none")))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two, led=None)
        check("a run with no ledger is BLIND", blind(lambda: build_record(run)))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {})
        check("a run with no slice is BLIND", blind(lambda: build_record(run)))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), {"sections/results/p01.md": "<!-- src: I01 -->\n"})
        check("slices with no text at all are BLIND", blind(lambda: build_record(run)))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        (run / RECORD).write_text("{not json", encoding="utf-8")
        check("an unreadable record is BLIND", blind(lambda: verify(run)))
        (run / RECORD).write_text('{"schema": 0, "slices": {}}', encoding="utf-8")
        check("a record of another schema is BLIND", blind(lambda: verify(run)))
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), two)
        check("CLI --record on a clean run exits 0", cli(str(run), "--record") == 0)
        check("CLI verify on the same run exits 0", cli(str(run)) == 0)
        (run / "sections/results/p02.md").write_text(good2 + "x", encoding="utf-8")
        check("CLI verify exits 1 once a slice is stale", cli(str(run)) == 1)
        check("CLI on a missing run exits 2", cli(str(Path(t) / "none")) == 2)

    print(f"self-test: {'ALL PASSED' if not n_fail else f'{n_fail} FAILED'}")
    return 1 if n_fail else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run_dir", nargs="?", help="run directory of a dictate run")
    ap.add_argument("--record", action="store_true",
                    help="run the gate on every slice and write gate.json")
    ap.add_argument("--accept-deps", action="store_true",
                    help="with --record: take the current ledger items as the basis of every "
                         "slice (clears STALE-DEPS for text that was re-read and still holds)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.run_dir:
        ap.error("run_dir is required")
    run = Path(args.run_dir)
    try:
        if args.record:
            try:
                previous = load_record(run)
            except Blind:
                previous = None
            record = build_record(run, previous, args.accept_deps)
            write_record(run, record)
            return _print_record(record)
        findings, files = verify(run)
        return _print_verify(findings, len(files))
    except Blind as exc:
        print(f"dictate_gate: BLIND: {exc}")
        print("RESULT: BLIND (not a pass: something is missing)")
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
