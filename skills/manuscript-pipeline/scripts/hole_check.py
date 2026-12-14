#!/usr/bin/env python3
"""Count the holes left in a draft: one grammar, every legacy dialect.

A hole is a place where the draft says "this is not known yet" instead of
inventing a value, a citation or a claim. Before this script the skills wrote
holes in several dialects ([TO WRITE], [REF NEEDED], [?], '{Smith, 2020 #?}',
'[ ]') and no gate counted any of them, so a draft with holes in it passed
every finish check (proposal_lint exits 0 on a '#?' marker).

Canonical form (references/hole_grammar.md):

    [[HOLE:<kind>:<id>|<what is needed>]]

    kind  num | cite | claim | method | interp | figure | decision
    id    letters, digits, '.', '_' or '-'

Usage:
    hole_check.py <file-or-dir> [more ...] [--mode draft|final] [--json out]
    hole_check.py --self-test

Inputs: .md / .txt / .docx files, or a directory (every *.md under it).

Exit codes (shared 0/1/2 contract):
    0  final mode: no hole.  draft mode: no malformed or duplicate token
       (open holes are listed and counted, they do not fail a draft).
    1  final mode: at least one hole of any dialect.
       either mode: a malformed [[HOLE token, an unknown kind, or one id
       carrying two different needs.
    2  BLIND: an input is missing or unreadable, or no text was extracted.
       Never read as a pass.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

KINDS = ("num", "cite", "claim", "method", "interp", "figure", "decision")

CANON_RE = re.compile(r"\[\[HOLE:([A-Za-z]+):([A-Za-z0-9._-]+)\|([^\]\n]*)\]\]")
OPEN_RE = re.compile(r"\[\[HOLE")

# Legacy dialects. Each is still a hole; `--mode final` fails on all of them.
LEGACY = (
    ("legacy-towrite", re.compile(r"\[TO[ _-]?WRITE\]", re.I)),
    ("legacy-ref", re.compile(
        r"\[(?:REF(?:ERENCE)?S?(?:[ _-]NEEDED)?|CITATION[ _-]NEEDED|CITE)\]", re.I)),
    ("legacy-tbd", re.compile(r"\[(?:TBD|TODO|XX+)\]", re.I)),
    ("legacy-question", re.compile(r"\[\?\]")),
    # An EndNote-style marker whose record number is not known yet.
    ("legacy-cite-unresolved", re.compile(r"\{[^{}\n]{1,120}#\s*\?+\s*\}")),
    # A bracket left empty on purpose ("facts not in the source are left as [ ]").
    # A markdown task box ("- [ ] item") is not a hole.
    ("legacy-blank", re.compile(r"(?<![-*+] )\[ +\]")),
)


class Blind(Exception):
    """The input could not be read, so nothing was checked."""


def _read_lines(path: Path) -> list[str]:
    suf = path.suffix.lower()
    if suf in (".md", ".txt"):
        try:
            return path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise Blind(f"{path}: {exc}") from exc
    if suf == ".docx":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import docx_text  # noqa: PLC0415
            return list(docx_text.paragraphs(str(path), keep_empty=False))
        except Exception as exc:  # zipfile.BadZipFile, KeyError, OSError ...
            raise Blind(f"{path}: {type(exc).__name__}: {exc}") from exc
    raise Blind(f"{path}: unsupported type (use .md, .txt or .docx)")


def _expand(inputs: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            found = sorted(p.rglob("*.md"))
            if not found:
                raise Blind(f"{p}: directory holds no .md file")
            out.extend(found)
        elif p.is_file():
            out.append(p)
        else:
            raise Blind(f"{p}: not found")
    return out


def scan_text(lines: list[str], source: str) -> tuple[list[dict], list[dict]]:
    """Return (holes, problems) for one document."""
    holes: list[dict] = []
    problems: list[dict] = []
    for ln, line in enumerate(lines, 1):
        loc = f"{source}:{ln}"
        spans = []
        for m in CANON_RE.finditer(line):
            spans.append(m.span())
            kind, hid, need = m.group(1).lower(), m.group(2), m.group(3).strip()
            if kind not in KINDS:
                problems.append({"code": "UNKNOWN-KIND", "loc": loc,
                                 "text": m.group(0)})
                continue
            if not need:
                problems.append({"code": "NO-NEED", "loc": loc, "text": m.group(0)})
            holes.append({"kind": kind, "id": hid, "need": need, "loc": loc,
                          "dialect": "canonical"})
        n_open = len(OPEN_RE.findall(line))
        if n_open > len(spans):
            problems.append({"code": "MALFORMED", "loc": loc,
                             "text": line.strip()[:120]})
        # Mask canonical tokens so their body cannot match a legacy pattern.
        masked = CANON_RE.sub(lambda m: " " * len(m.group(0)), line)
        for name, rx in LEGACY:
            for m in rx.finditer(masked):
                holes.append({"kind": name, "id": "", "need": m.group(0),
                              "loc": loc, "dialect": "legacy"})
    return holes, problems


def _duplicate_ids(holes: list[dict]) -> list[dict]:
    needs: dict[str, set[str]] = {}
    for h in holes:
        if h["dialect"] == "canonical":
            needs.setdefault(h["id"], set()).add(f"{h['kind']}|{h['need']}")
    return [{"code": "ID-CONFLICT", "loc": hid,
             "text": " <> ".join(sorted(v))}
            for hid, v in sorted(needs.items()) if len(v) > 1]


def report(inputs: list[str], mode: str = "final") -> tuple[int, dict]:
    paths = _expand(inputs)
    holes: list[dict] = []
    problems: list[dict] = []
    n_lines = 0
    for p in paths:
        lines = _read_lines(p)
        n_lines += sum(1 for x in lines if x.strip())
        h, pr = scan_text(lines, str(p))
        holes.extend(h)
        problems.extend(pr)
    if n_lines == 0:
        raise Blind("no text extracted from the inputs")
    problems.extend(_duplicate_ids(holes))
    by_kind = Counter(h["kind"] for h in holes)
    open_ids = sorted({h["id"] for h in holes if h["dialect"] == "canonical"})
    result = {
        "mode": mode,
        "files": [str(p) for p in paths],
        "holes_total": len(holes),
        "distinct_canonical_ids": len(open_ids),
        "by_kind": dict(sorted(by_kind.items())),
        "legacy_total": sum(1 for h in holes if h["dialect"] == "legacy"),
        "problems": problems,
        "holes": holes,
    }
    if problems or (mode == "final" and holes):
        return 1, result
    return 0, result


def _print(rc: int, res: dict) -> None:
    for h in res["holes"]:
        tag = f"{h['kind']}:{h['id']}" if h["id"] else h["kind"]
        print(f"HOLE  {tag:<28} {h['loc']}  {h['need'][:90]}")
    for p in res["problems"]:
        print(f"PROBLEM  {p['code']:<13} {p['loc']}  {p['text'][:110]}")
    kinds = ", ".join(f"{k} {v}" for k, v in res["by_kind"].items()) or "none"
    print(f"hole_check: {res['holes_total']} hole(s) in {len(res['files'])} file(s)"
          f" | {kinds} | legacy dialect {res['legacy_total']}"
          f" | problems {len(res['problems'])} | mode {res['mode']}")
    if rc == 0 and res["holes_total"]:
        print("RESULT: DRAFT-OK (open holes listed above; --mode final fails on them)")
    else:
        print("RESULT: " + ("PASS (no hole)" if rc == 0 else "FAIL"))


# --------------------------------------------------------------------------- #
def _run_self_test() -> int:
    failed = 0

    def check(name: str, cond: bool) -> None:
        nonlocal failed
        print(("PASS " if cond else "FAIL ") + name)
        failed += 0 if cond else 1

    def rc_of(inputs, mode="final"):
        try:
            return report(inputs, mode)
        except Blind:
            return 2, {}

    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        clean = d / "clean.md"
        clean.write_text("The yield reached 78% after 24 h [12].\n- [ ] task box\n",
                         encoding="utf-8")
        draft = d / "draft.md"
        draft.write_text(
            "Yield was [[HOLE:num:L012.1|yield at 6 h, rawdata says 51.2]].\n"
            "LDH was used before [[HOLE:cite:H2|earlier LDH cascade paper]].\n"
            "The pH was [[HOLE:method:H3|buffer pH not stated]] and again "
            "[[HOLE:method:H3|buffer pH not stated]].\n",
            encoding="utf-8")
        legacy = d / "legacy.md"
        legacy.write_text(
            "[TO WRITE] one sentence\nPrior work {Smith, 2020 #?} showed it.\n"
            "| 3.1 | Figure 1 | `[?]` |\nNeeds a source [REF NEEDED].\n"
            "The titer was [ ] mM.\n", encoding="utf-8")
        bad = d / "bad.md"
        bad.write_text("Broken [[HOLE:num|no id]] and [[HOLE:mood:X1|unknown kind]].\n",
                       encoding="utf-8")
        dup = d / "dup.md"
        dup.write_text("[[HOLE:num:A1|yield]] then [[HOLE:num:A1|titer]]\n",
                       encoding="utf-8")
        empty = d / "empty.md"
        empty.write_text("\n\n", encoding="utf-8")
        trunc = d / "trunc.docx"
        trunc.write_bytes(b"PK\x03\x04 not a zip")

        rc, res = rc_of([str(clean)])
        check("clean text: final rc 0, 0 holes, task box ignored",
              rc == 0 and res["holes_total"] == 0)

        rc, res = rc_of([str(draft)], "draft")
        check("canonical holes: draft mode rc 0", rc == 0)
        check("canonical holes: 4 tokens, 3 distinct ids",
              res["holes_total"] == 4 and res["distinct_canonical_ids"] == 3)
        check("canonical holes: per-kind counts",
              res["by_kind"] == {"cite": 1, "method": 2, "num": 1})
        rc, _ = rc_of([str(draft)], "final")
        check("canonical holes: final mode rc 1", rc == 1)

        rc, res = rc_of([str(legacy)], "final")
        check("legacy dialects: final rc 1", rc == 1)
        check("legacy dialects: all five counted",
              res["by_kind"] == {"legacy-blank": 1, "legacy-cite-unresolved": 1,
                                 "legacy-question": 1, "legacy-ref": 1,
                                 "legacy-towrite": 1})
        rc, _ = rc_of([str(legacy)], "draft")
        check("legacy dialects: draft rc 0 (listed, not failed)", rc == 0)

        rc, res = rc_of([str(bad)], "draft")
        codes = sorted(p["code"] for p in res["problems"])
        check("malformed and unknown kind: rc 1 even in draft mode",
              rc == 1 and codes == ["MALFORMED", "UNKNOWN-KIND"])

        rc, res = rc_of([str(dup)], "draft")
        check("one id with two needs: ID-CONFLICT rc 1",
              rc == 1 and res["problems"][0]["code"] == "ID-CONFLICT")

        check("missing file: rc 2", rc_of([str(d / "nope.md")])[0] == 2)
        check("empty text: rc 2", rc_of([str(empty)])[0] == 2)
        check("truncated docx: rc 2", rc_of([str(trunc)])[0] == 2)
        check("unsupported type: rc 2", rc_of([str(d / "x.pdf")])[0] == 2)

        sub = d / "sections" / "results"
        sub.mkdir(parents=True)
        (sub / "p01.md").write_text("[[HOLE:figure:F1|panel b missing]]\n",
                                    encoding="utf-8")
        rc, res = rc_of([str(d / "sections")], "final")
        check("directory input: finds the slice hole", rc == 1 and
              res["by_kind"] == {"figure": 1})

        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import docx_text  # noqa: PLC0415
            dx = d / "draft.docx"
            docx_text._mk(str(dx), [[("Body text with 78%.", "")],
                                    [("[[HOLE:cite:H9|source for the gap claim]]", "")],
                                    [("[TO WRITE] keywords", "")]])
            rc, res = rc_of([str(dx)], "final")
            check("docx input: canonical and legacy both counted",
                  rc == 1 and res["by_kind"] == {"cite": 1, "legacy-towrite": 1})
        except AttributeError:
            check("docx input: docx_text._mk helper available", False)

    print(f"self-test: {'OK' if not failed else str(failed) + ' FAILED'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("inputs", nargs="*", help=".md/.txt/.docx files or a directory")
    ap.add_argument("--mode", choices=("draft", "final"), default="final")
    ap.add_argument("--json", help="write the full result to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.inputs:
        print("BLIND: no input given", file=sys.stderr)
        return 2
    try:
        rc, res = report(args.inputs, args.mode)
    except Blind as exc:
        print(f"BLIND: {exc}", file=sys.stderr)
        print("RESULT: BLIND (nothing was checked)")
        return 2
    _print(rc, res)
    if args.json:
        Path(args.json).write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    return rc


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
