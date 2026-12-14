#!/usr/bin/env python
"""Source-coverage ledger for spoken/fragmented plan restructuring.

split  SRC.txt [--prefix T01]
                          -> numbered source units (S001..., or T01.S001... with --prefix)
check  SRC.txt LEDGER.json OUT.md
check  --units UNITS.json LEDGER.json OUT.md
                          -> exit 0 only if every unit is used or dropped with a reason,
                             no ledger id is unknown, and every number/date/time in a used
                             unit appears in OUT.md.  UNITS.json is a merged list of
                             {id, turn, text} from several turns.
check-facts UNITS.json LEDGER.json
                          -> exit 0 only if every number in every unit (ASCII or spoken
                             Korean, via knum) is in numbers[].value of a ledger item that
                             cites THAT unit, or the unit is dropped with a reason.

Exit codes: 0 pass | 1 problems found | 2 BLIND (missing/unreadable/empty input).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I drops the script dir
import knum  # noqa: E402

SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)\s+|\n+")
NUM_RE = re.compile(r"\d+(?:[.,:/]\d+)*%?")
PREFIX_RE = re.compile(r"[A-Za-z0-9_-]+")


class Blind(Exception):
    """An input is missing, unreadable or empty: the gate cannot judge (exit 2)."""


def load_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Blind(f"cannot read {path}: {e}")


def load_json(path):
    try:
        return json.loads(load_text(path))
    except json.JSONDecodeError as e:
        raise Blind(f"not valid JSON {path}: {e}")


def load_units(path):
    units = load_json(path)
    if (not isinstance(units, list) or not units
            or not all(isinstance(u, dict) and "id" in u and "text" in u for u in units)):
        raise Blind(f"{path} is not a non-empty list of {{id, text}} units")
    return units


def split_units(text, prefix=None):
    units = []
    for line in text.splitlines():
        for part in SPLIT_RE.split(line):
            part = part.strip()
            if part:
                units.append(part)
    if prefix is None:
        return [{"id": f"S{i:03d}", "text": u} for i, u in enumerate(units, 1)]
    return [{"id": f"{prefix}.S{i:03d}", "turn": prefix, "text": u}
            for i, u in enumerate(units, 1)]


def check(units, ledger, out_text):
    ids = {u["id"] for u in units}
    problems = []
    if len(ids) != len(units):
        problems.append("duplicate unit ids: " + ", ".join(
            sorted({u["id"] for u in units if [x["id"] for x in units].count(u["id"]) > 1})))
    by_id = {u["id"]: u["text"] for u in units}
    used = set()
    for item in ledger.get("items", []):
        for s in item.get("src", []):
            if s not in ids:
                problems.append(f"unknown source id {s} in item {item.get('id')}")
            used.add(s)
    for d in ledger.get("dropped", []):
        if not d.get("why"):
            problems.append(f"dropped {d.get('src')} has no reason")
        if d.get("src") not in ids:
            problems.append(f"unknown dropped id {d.get('src')}")
        used.add(d.get("src"))
    for s in sorted(ids - used):
        problems.append(f"uncovered {s}: {by_id[s][:60]}")
    compact = out_text.replace(" ", "")
    for s in sorted(used & ids):
        if any(d.get("src") == s for d in ledger.get("dropped", [])):
            continue
        for n in NUM_RE.findall(by_id[s]):
            if n.replace(" ", "") not in compact:
                problems.append(f"number {n} from {s} missing in output")
    return problems


def _num_label(n):
    v = n.value
    return str(int(v)) if isinstance(v, float) and v == int(v) else str(v)


def check_facts(units, ledger):
    """Per-unit number placement: every number of a unit sits in numbers[] of an item
    that cites that unit (counted per value), unless the unit is dropped with a reason."""
    ids = {u["id"] for u in units}
    problems = []
    dropped = {d.get("src") for d in ledger.get("dropped", []) if d.get("why")}
    placed = {}
    for item in ledger.get("items", []):
        for s in item.get("src", []):
            if s not in ids:
                problems.append(f"unknown source id {s} in item {item.get('id')}")
            placed.setdefault(s, []).extend(
                n.get("value") for n in item.get("numbers", []) if isinstance(n, dict))
    for u in units:
        if u["id"] in dropped:
            continue
        have = list(placed.get(u["id"], []))
        for n in knum.find_numbers(u["text"]):
            hit = next((i for i, h in enumerate(have) if knum.same_value(h, n.value)), None)
            if hit is None:
                problems.append(f"number {_num_label(n)} (said \"{n.surface}\") of unit "
                                f"{u['id']} is not in numbers[] of any item citing it")
            else:
                have.pop(hit)
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split")
    s.add_argument("src")
    s.add_argument("--prefix", help="turn prefix, ids become PREFIX.S001")
    c = sub.add_parser("check")
    c.add_argument("paths", nargs="+", help="SRC LEDGER OUT, or LEDGER OUT with --units")
    c.add_argument("--units", help="merged units.json from several turns, instead of SRC")
    f = sub.add_parser("check-facts")
    f.add_argument("units")
    f.add_argument("ledger")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "split":
            if a.prefix is not None and not PREFIX_RE.fullmatch(a.prefix):
                raise Blind(f"bad --prefix {a.prefix!r}: use letters, digits, _ or -")
            units = split_units(load_text(a.src), a.prefix)
            print(json.dumps(units, ensure_ascii=False, indent=1))
            return 0
        if a.cmd == "check-facts":
            units, ledger = load_units(a.units), load_json(a.ledger)
            problems = check_facts(units, ledger)
        else:
            want = 2 if a.units else 3
            if len(a.paths) != want:
                ap.error("check needs " + ("LEDGER OUT with --units" if a.units
                                           else "SRC LEDGER OUT"))
            if a.units:
                units = load_units(a.units)
            else:
                units = split_units(load_text(a.paths[0]))
                if not units:
                    raise Blind(f"{a.paths[0]} has no text")
            ledger, out = load_json(a.paths[-2]), load_text(a.paths[-1])
            problems = check(units, ledger, out)
    except Blind as e:
        print(f"BLIND {e}")
        return 2
    for p in problems:
        print("FAIL", p)
    print(f"units={len(units)} problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
