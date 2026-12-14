#!/usr/bin/env python3
"""Reconcile the spoken numbers of a dictate ledger with rawdata, protocols and quotes.

A dictated number is only what the author remembered. Before it may be printed it is
compared with its source; this script does the comparison and never picks a winner.

    dictate_reconcile.py <run_dir> [--root DIR] [--apply] [--json out]
    dictate_reconcile.py --self-test

Reads   <run_dir>/ledger.json (references/ledger_schema.md) and, under --root (default: the
        run dir), rawdata tables (raw/, data/, rawdata/: *.csv, *.tsv) and protocol files
        (protocol/, protocols/: PROT-NNN_vN.md, record layout or `- field: value` lines).
Writes  only with --apply: ledger.json (number `source` and `status`), reconcile.json
        ({"items":[{nid, said, unit, verdict, raw_value, pointer, ...}]}) and the
        `[spoken vs source]` lines of DECISIONS.md (one per conflict; other lines are kept).

Per live number:
    has a source pointer   resolve it, compare -> match | rounding | conflict
    source is null         propose candidate pointers deterministically (below); adopt one
                           only when the rule leaves exactly one -> same three verdicts
    several candidates, none singled out     -> unassigned (stays `spoken`; someone must
                           put a pointer in the ledger; the candidates are listed)
    no candidate, physical unit              -> no-source (a `num` hole)
    no candidate, a plain count              -> unchecked (stays `spoken`)
Skipped: numbers of a superseded item, the old value repeated inside the correction that
replaces it, and `derived` numbers.

Candidate rules (no model in the loop):
    file     the item's `display` ("Fig. 1") selects tables whose name carries fig1
    column   the number's unit selects columns by name suffix (yield_pct, titer_mM, time_h)
    key      the first column of a table is its key; a number found in it is a key cell
    rows     a measure is read at the key cells its sibling numbers named (same item);
             one row = that cell, several rows = their mean, no key = all rows
    count    replicate wording + a `replicate` column -> the row count
    protocol fields with the number's unit; a single-valued field outranks a list
A candidate chosen through file or key context is adopted whatever the verdict (that is
how a conflict is found). Without context a candidate is adopted only if it is the one
candidate that agrees with the spoken value.

Tolerance (per hedge):
    plain     half a unit of the last stated decimal (78 -> +-0.5, 12.5 -> +-0.05)
    hedged    (`approx`: true) the larger of half a unit of the last significant digit
              (about 60 -> +-5) and 5 % of the value
    equal -> match; inside the tolerance -> rounding (the paper prints the sourced value);
    outside -> conflict (a `num` hole in the text and a line in the decision list).

Protocol fields whose text says "not recorded" are listed as `no-source` label items.

A `ref:<RecNum>#<loc>` pointer is compared with the number's stored `quote`. When the run has
a citation pool (`citations/pool.json`, dictate_cite.py), the RecNum must also be a pool
record whose stored source is on disk and contains that quote; otherwise the number is
`no-source` (the same record backs the citation marker of the sentence). Without a pool the
quote alone is compared, as before.

Exit: 0 everything settled and on disk | 1 something pending (unassigned number, or ledger /
reconcile.json / DECISIONS.md not yet matching; run with --apply) | 2 BLIND (no ledger, no
number, a pointer that cannot be resolved, or nothing to reconcile against). 2 is never a pass.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_ground as dg  # noqa: E402  (Ledger, same, fmt_value, _is_num)
import dictate_cite as dc  # noqa: E402  (the citation pool a ref: pointer must sit in)

RAW_DIRS = ("raw", "data", "rawdata")
PROT_DIRS = ("protocol", "protocols")
DECISION_TAG = "[spoken vs source]"
PRINTABLE = ("match", "rounding")

# canonical unit -> column-name suffixes (lower case) that carry it
UNIT_SUFFIX = {
    "%": ("pct", "percent", "perc"), "mM": ("mm",), "uM": ("um",), "M": ("molar",),
    "h": ("h", "hr", "hrs", "hour", "hours"), "min": ("min", "mins"), "s": ("s", "sec"),
    "degC": ("c", "degc", "celsius"), "pH": ("ph",), "g/L": ("gl", "gpl"), "mg/mL": ("mgml",),
    "uL": ("ul",), "mL": ("ml",), "fold": ("fold",), "rpm": ("rpm",), "U/mL": ("uml",),
}
TEXT_UNIT = {"°c": "degC", "℃": "degC", "degc": "degC", "%": "%", "mm": "mM", "µm": "uM",
             "um": "uM", "h": "h", "hr": "h", "min": "min", "s": "s", "g/l": "g/L",
             "rpm": "rpm", "ml": "mL", "µl": "uL", "ul": "uL", "ph": "pH", "fold": "fold"}
RAW_RE = re.compile(r"^raw:(?P<path>[^#]+)#(?P<col>[^@|]+)@(?P<key>[^=|]+)=(?P<v>[^|]+)"
                    r"(?:\|agg=(?P<agg>[a-z]+))?$")
PROT_RE = re.compile(r"^prot:(?P<id>[^@#]+)@v(?P<ver>\d+)#(?P<field>.+)$")
REF_RE = re.compile(r"^ref:(?P<rec>[^#]+)(?:#(?P<loc>.*))?$")
DISPLAY_RE = re.compile(r"\b(fig|figure|table|tab|scheme)s?\.?\s*(s?\d+)", re.I)
REPL_RE = re.compile(r"replicat|repeat|triplicate|duplicate", re.I)
NOT_RECORDED_RE = re.compile(r"\b(not recorded|not measured|unknown|n/?a|tbd)\b", re.I)
VALUE_RE = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(°C|℃|%|[A-Za-zµ]+(?:/[A-Za-z]+)?)?")
AGGS = ("mean", "sd", "n", "min", "max")


class Unresolvable(Exception):
    """A pointer that cannot be read: the number is unchecked, never a pass."""


# --------------------------------------------------------------------------- #
# numbers and tolerance
# --------------------------------------------------------------------------- #
def _decimals(v: float) -> int:
    return max(0, -Decimal(str(dg.fmt_value(float(v)))).normalize().as_tuple().exponent
               if "." in dg.fmt_value(float(v)) else 0)


def _last_sig_unit(v: float) -> float:
    """Place value of the last significant digit: 60 -> 10, 65 -> 1, 12.5 -> 0.1."""
    d = Decimal(dg.fmt_value(float(v))).normalize()
    return float(Decimal(1).scaleb(d.as_tuple().exponent)) if d != 0 else 1.0


def tolerance(value: float, approx: bool) -> float:
    if approx:
        return max(_last_sig_unit(value) / 2, abs(value) * 0.05)
    return 0.5 * 10 ** (-_decimals(value))


def verdict_for(value: float, source: float, approx: bool) -> str:
    if dg.same(float(value), float(source)):
        return "match"
    if approx:
        if abs(float(value) - float(source)) <= tolerance(value, True) + 1e-9:
            return "rounding"
    elif dg.same(dg._round_half_up(float(source), _decimals(value)), float(value)):
        return "rounding"  # 7.5 does not round to 7
    return "conflict"


def best_of(value: float, sources: list[float], approx: bool) -> tuple[str, float]:
    rank = {"match": 0, "rounding": 1, "conflict": 2}
    scored = sorted(((rank[verdict_for(value, s, approx)], abs(value - s), s) for s in sources))
    r, _, s = scored[0]
    return [k for k, v in rank.items() if v == r][0], s


def show(v, unit: str) -> str:
    u = {"degC": " °C", "%": "%", "": ""}.get(unit, " " + unit)
    return dg.fmt_value(float(v)) + u if dg._is_num(v) else str(v)


# --------------------------------------------------------------------------- #
# sources: rawdata tables
# --------------------------------------------------------------------------- #
def _num(s) -> float | None:
    try:
        return float(str(s).strip())
    except ValueError:
        return None


class Table:
    def __init__(self, rel: str, path: Path):
        self.rel = rel
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh, delimiter="\t" if path.suffix.lower() == ".tsv" else ","))
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            raise Unresolvable(f"{rel}: empty table")
        self.cols = [c.strip() for c in rows[0]]
        self.rows = [dict(zip(self.cols, (c.strip() for c in r))) for r in rows[1:]]

    def unit_of(self, col: str) -> str | None:
        last = re.split(r"[_\s]+", col.strip())[-1]
        if last in UNIT_SUFFIX:
            return last
        for unit, suff in UNIT_SUFFIX.items():
            if last.lower() in suff and not (unit == "M" and last != "M"):
                return unit
        return None

    def select(self, key: str, v: str) -> list[dict]:
        if key not in self.cols:
            raise Unresolvable(f"{self.rel}: no column {key!r}")
        if v == "all":
            return list(self.rows)
        want = _num(v)
        return [r for r in self.rows
                if (want is not None and _num(r[key]) is not None and dg.same(_num(r[key]), want))
                or r[key] == v]

    def read(self, col: str, key: str, v: str, agg: str | None) -> float:
        if col not in self.cols:
            raise Unresolvable(f"{self.rel}: no column {col!r}")
        rows = self.select(key, v)
        if not rows:
            raise Unresolvable(f"{self.rel}: no row with {key}={v}")
        if agg == "n":
            return float(len(rows))
        vals = [_num(r[col]) for r in rows]
        if any(x is None for x in vals):
            raise Unresolvable(f"{self.rel}: non-numeric cell in {col!r}")
        if agg is None:
            if len({round(x, 12) for x in vals}) != 1:
                raise Unresolvable(f"{self.rel}: {key}={v} selects {len(rows)} rows; "
                                   "the pointer needs |agg=")
            return vals[0]
        if agg not in AGGS:
            raise Unresolvable(f"unknown agg {agg!r}")
        if agg == "sd" and len(vals) < 2:
            raise Unresolvable(f"{self.rel}: sd needs two rows or more")
        out = {"mean": statistics.fmean, "sd": statistics.stdev, "min": min, "max": max}[agg](vals)
        dec = max((len(str(r[col]).split(".")[1]) if "." in str(r[col]) else 0) for r in rows)
        return round(out, dec + 1) if agg in ("mean", "sd") else out


# --------------------------------------------------------------------------- #
# sources: protocols
# --------------------------------------------------------------------------- #
def _text_values(text: str) -> list[tuple[float, str]]:
    out = []
    for m in VALUE_RE.finditer(text):
        unit = TEXT_UNIT.get((m.group(2) or "").lower(), m.group(2) or "")
        out.append((float(m.group(1)), unit))
    return out


class Protocol:
    """`- field: value` lines and a `conditions_default:` block."""

    def __init__(self, pid: str, ver: str, path: Path):
        self.pid, self.ver = pid, ver
        self.fields: dict[str, list[tuple[float, str]]] = {}
        self.missing: list[str] = []
        in_cond = False
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.match(r"^conditions_default\s*:", line):
                in_cond = True
                continue
            m = re.match(r"^\s+([\w/]+)\s*:\s*(.*)$", line) if in_cond else None
            if in_cond and not m:
                in_cond = False
            if m:
                key, val = m.group(1), m.group(2).strip()
                unit = self._key_unit(key)
                if _num(val) is not None:
                    self.fields[key] = [(float(val), unit)]
                continue
            m = re.match(r"^\s*[-*]\s+([^:]+?)\s*:\s*(.+)$", line)
            if not m:
                continue
            field, val = m.group(1).strip(), m.group(2).strip()
            for i, seg in enumerate(s.strip() for s in val.split(";")):
                if NOT_RECORDED_RE.search(seg):
                    what = NOT_RECORDED_RE.sub("", seg).strip(" ,.")
                    self.missing.append((field + " " + what).strip() if what else field)
            vals = _text_values(val)
            if vals:
                self.fields[field] = vals

    @staticmethod
    def _key_unit(key: str) -> str:
        if key.lower() == "ph":
            return "pH"
        last = key.split("_")[-1]
        if last in UNIT_SUFFIX:
            return last
        for unit, suff in UNIT_SUFFIX.items():
            if last.lower() in suff and unit != "M":
                return unit
        return ""

    def pointer(self, field: str) -> str:
        return f"prot:{self.pid}@v{self.ver}#{field}"


class Sources:
    def __init__(self, root: Path):
        self.root = root
        self.pool: dc.Pool | None = None  # set by run() when the run has a citation pool
        self.tables: dict[str, Table] = {}
        self.table_errors: dict[str, str] = {}
        self.protocols: dict[tuple[str, str], Protocol] = {}
        for d in RAW_DIRS:
            for p in sorted((root / d).glob("*")) if (root / d).is_dir() else []:
                if p.suffix.lower() in (".csv", ".tsv"):
                    rel = p.relative_to(root).as_posix()
                    try:
                        self.tables[rel] = Table(rel, p)
                    except (Unresolvable, OSError, UnicodeDecodeError, csv.Error) as e:
                        self.table_errors[rel] = str(e)
        for d in PROT_DIRS:
            for p in sorted((root / d).glob("*.md")) if (root / d).is_dir() else []:
                m = re.match(r"^(.+)_v(\d+)$", p.stem)
                if m:
                    try:
                        self.protocols[(m.group(1), m.group(2))] = Protocol(m.group(1), m.group(2), p)
                    except (OSError, UnicodeDecodeError):
                        pass

    def empty(self) -> bool:
        return not self.tables and not self.protocols

    def table(self, rel: str) -> Table:
        rel = rel.strip().replace("\\", "/")
        if rel in self.tables:
            return self.tables[rel]
        if rel in self.table_errors:
            raise Unresolvable(self.table_errors[rel])
        p = (self.root / rel)
        try:
            p.resolve().relative_to(self.root.resolve())
        except ValueError:
            raise Unresolvable(f"{rel}: outside the source root") from None
        if not p.is_file():
            raise Unresolvable(f"{rel}: file not found under {self.root}")
        if p.suffix.lower() not in (".csv", ".tsv"):
            raise Unresolvable(f"{rel}: only .csv and .tsv tables are read")
        try:
            self.tables[rel] = Table(rel, p)
        except (OSError, UnicodeDecodeError, csv.Error) as e:
            raise Unresolvable(f"{rel}: {e}") from None
        return self.tables[rel]

    def resolve(self, pointer: str, num: dict) -> list[float]:
        """Values the pointer stands for (one, or the members of a list field / quote)."""
        m = RAW_RE.match(pointer)
        if m:
            return [self.table(m["path"]).read(m["col"].strip(), m["key"].strip(),
                                               m["v"].strip(), m["agg"])]
        m = PROT_RE.match(pointer)
        if m:
            prot = self.protocols.get((m["id"].strip(), m["ver"]))
            if prot is None:
                raise Unresolvable(f"protocol {m['id']}@v{m['ver']} not found under {self.root}")
            vals = prot.fields.get(m["field"].strip())
            if not vals:
                raise Unresolvable(f"{m['id']}@v{m['ver']}: no numeric field {m['field']!r}")
            return [v for v, _ in vals]
        if REF_RE.match(pointer):
            quote = num.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                return []
            vals = _text_values(quote)
            unit = num.get("unit", "")
            same_unit = [v for v, u in vals if u == unit] if unit else []
            return same_unit or [v for v, _ in vals]
        raise Unresolvable(f"pointer form not recognised: {pointer!r}")


# --------------------------------------------------------------------------- #
# candidate pointers for a number with no source
# --------------------------------------------------------------------------- #
def display_tables(item: dict, src: Sources) -> list[str]:
    out = []
    for m in DISPLAY_RE.finditer(str(item.get("display") or "")):
        kind, no = m.group(1).lower()[:3], m.group(2).lower()
        pat = re.compile(rf"{kind}[a-z]*[_\-. ]?0*{re.escape(no)}(?!\d)", re.I)
        out += [rel for rel in src.tables if pat.search(Path(rel).stem) and rel not in out]
    return out


def candidates(item: dict, num: dict, src: Sources, keys: dict) -> list[dict]:
    """Every pointer this number could rest on, each with the value it resolves to."""
    value, unit, approx = float(num["value"]), num.get("unit", ""), bool(num.get("approx"))
    shown = display_tables(item, src)
    out: list[dict] = []

    def add(pointer, vals, kind, context):
        v, s = best_of(value, vals, approx)
        out.append({"pointer": pointer, "value": s, "verdict": v, "kind": kind, "context": context})

    for rel, t in src.tables.items():
        if shown and rel not in shown:
            continue
        keycol = t.cols[0]
        for col in t.cols if unit else []:
            if t.unit_of(col) != unit:
                continue
            if col == keycol:
                if t.select(col, dg.fmt_value(value)):
                    add(f"raw:{rel}#{col}@{col}={dg.fmt_value(value)}", [value], "key", bool(shown))
                continue
            sib = keys.get(rel)
            k, v = sib if sib else (keycol, "all")
            rows = t.select(k, v)
            if not rows:
                continue
            if len(rows) == 1 and not sib:
                v = rows[0][keycol]
            agg = "mean" if len(rows) > 1 else None
            try:
                got = t.read(col, k, v, agg)
            except Unresolvable:
                continue
            add(f"raw:{rel}#{col}@{k}={v}" + (f"|agg={agg}" if agg else ""), [got], "raw",
                bool(shown or sib))
        wording = f"{item.get('slot', '')} {item.get('en', '')}"
        if value.is_integer() and unit in ("", "replicate", "replicates") and REPL_RE.search(wording):
            for col in t.cols:
                if col.lower() in ("replicate", "replicates", "rep"):
                    add(f"raw:{rel}#{col}@{col}=all|agg=n", [float(len(t.rows))], "count", False)
    for prot in src.protocols.values():
        for field, vals in prot.fields.items() if unit else []:
            mine = [v for v, u in vals if u == unit]
            if mine:
                add(prot.pointer(field), mine, "prot-single" if len(vals) == 1 else "prot-list", False)
    return out


def choose(item: dict, cands: list[dict]) -> dict | None:
    ctx = [c for c in cands if c["context"]]
    if len(ctx) == 1:
        return ctx[0]
    pool = [c for c in (ctx or cands) if c["verdict"] in PRINTABLE]
    order = (("prot-single", "prot-list", "key", "raw", "count") if item.get("kind") == "method"
             else ("key", "raw", "count", "prot-single", "prot-list"))
    for kind in order:
        group = [c for c in pool if c["kind"] == kind]
        if group:
            return group[0] if len(group) == 1 else None
    return None


# --------------------------------------------------------------------------- #
# the pass over the ledger
# --------------------------------------------------------------------------- #
def _old_values(ledger: dg.Ledger, item: dict) -> set[tuple[float, str]]:
    sup = item.get("supersedes") or []
    sup = [sup] if isinstance(sup, str) else sup
    return {(float(n["value"]), n.get("unit", "")) for s in sup
            for n in (ledger.items.get(s) or {}).get("numbers") or []
            if isinstance(n, dict) and dg._is_num(n.get("value"))}


def _key_of(pointer: str | None) -> tuple[str, tuple[str, str]] | None:
    m = RAW_RE.match(pointer or "")
    if m and m["v"].strip() != "all" and m["col"].strip() == m["key"].strip():
        return m["path"].strip(), (m["key"].strip(), m["v"].strip())
    return None


def reconcile(data: dict, src: Sources) -> dict:
    ledger = dg.Ledger(data)
    rows: list[dict] = []
    for item in ledger.items.values():
        nums = [n for n in item.get("numbers") or [] if isinstance(n, dict) and "nid" in n]
        old = _old_values(ledger, item)
        keys: dict[str, tuple[str, str]] = {}
        for n in nums:
            k = _key_of(n.get("source")) if isinstance(n.get("source"), str) else None
            if k:
                keys[k[0]] = k[1]
        pending = []
        for n in nums:
            row = {"nid": n["nid"], "item": item["id"], "said": n.get("value"),
                   "said_text": n.get("said"), "unit": n.get("unit", ""),
                   "approx": bool(n.get("approx")), "was": n.get("status"),
                   "pointer": n.get("source"), "raw_value": None, "proposed": False}
            rows.append(row)
            if not dg._is_num(n.get("value")):
                row["verdict"], row["why"] = "unreadable", "the number record has no numeric value"
            elif item["id"] in ledger.superseded_items or n.get("status") == "superseded":
                row["verdict"] = "superseded"
            elif n.get("status") == "derived":
                row["verdict"] = "derived"
            elif (float(n["value"]), n.get("unit", "")) in old:
                row["verdict"], row["why"] = "superseded", "the old value inside its correction"
            elif isinstance(n.get("source"), str) and n["source"].strip():
                _compare(row, n, src)
            else:
                pending.append((row, n))
        # key cells first, so that a measure in the same item is read at the row they name
        for want_key in (True, False):
            for row, n in pending:
                if "verdict" in row:
                    continue
                cands = candidates(item, n, src, keys)
                if want_key and not any(c["kind"] == "key" for c in cands):
                    continue
                _propose(row, item, n, cands)
                k = _key_of(row["pointer"])
                if k and row["verdict"] in PRINTABLE:
                    keys[k[0]] = k[1]
    labels = [{"label": miss, "verdict": "no-source",
               "pointer": f"prot:{p.pid}@v{p.ver}", "why": "the protocol says it was not recorded"}
              for p in src.protocols.values() for miss in p.missing]
    return {"rows": rows, "labels": labels}


def _ref_pool_problem(pointer: str, n: dict, src: Sources) -> str | None:
    """Why a ref: pointer is not backed by the run's citation pool (None: it is, or no pool)."""
    m = REF_RE.match(pointer)
    if not m or src.pool is None:
        return None
    rec = src.pool.by_recnum.get(int(m["rec"])) if m["rec"].strip().isdigit() else None
    if rec is None:
        return f"RecNum {m['rec']} is not in the citation pool"
    st = src.pool.stored(rec)
    if st["state"] != "stored":
        return f"{rec['key']}: {st['why']}"
    q = str(n.get("quote") or "")
    if q.strip() and dc.norm(q) not in st["text"]:
        return f"the quote is not found in the stored source of {rec['key']}"
    return None


def _compare(row: dict, n: dict, src: Sources) -> None:
    why = _ref_pool_problem(n["source"].strip(), n, src)
    if why:
        row["verdict"], row["why"] = "no-source", why
        return
    try:
        vals = src.resolve(n["source"].strip(), n)
    except Unresolvable as e:
        row["verdict"], row["why"] = "unresolved", str(e)
        return
    if not vals:
        row["verdict"], row["why"] = "no-source", "reference pointer without a stored quote"
        return
    row["verdict"], row["raw_value"] = best_of(float(n["value"]), vals, row["approx"])


def _propose(row: dict, item: dict, n: dict, cands: list[dict]) -> None:
    row["candidates"] = [{k: c[k] for k in ("pointer", "value", "verdict")} for c in cands]
    pick = choose(item, cands)
    if pick:
        row.update(pointer=pick["pointer"], raw_value=pick["value"], verdict=pick["verdict"],
                   proposed=True)
    elif cands:
        row["verdict"] = "unassigned"
        row["why"] = f"{len(cands)} candidate pointer(s), none singled out"
    elif n.get("unit", "") in UNIT_SUFFIX and item.get("kind") != "cite_wish":
        row["verdict"], row["why"] = "no-source", "no table column or protocol field has this unit"
    else:
        row["verdict"] = "unchecked"


# --------------------------------------------------------------------------- #
# outputs
# --------------------------------------------------------------------------- #
STATUS_OF = {"match": "match", "rounding": "rounding", "conflict": "conflict",
             "no-source": "no-source"}


def updated_ledger(data: dict, rows: list[dict]) -> dict:
    new = json.loads(json.dumps(data))
    by = {r["nid"]: r for r in rows}
    for it in new.get("items", []):
        for n in it.get("numbers") or [] if isinstance(it, dict) else []:
            r = by.get(n.get("nid")) if isinstance(n, dict) else None
            if r and r["verdict"] in STATUS_OF:
                n["status"] = STATUS_OF[r["verdict"]]
                if r["proposed"]:
                    n["source"] = r["pointer"]
    return new


def reconcile_json(result: dict) -> dict:
    keep = ("nid", "item", "said", "said_text", "unit", "approx", "verdict", "raw_value",
            "pointer", "proposed", "why", "candidates")
    return {"items": [{k: r[k] for k in keep if k in r} for r in result["rows"]] + result["labels"]}


def _stable(rj) -> list | None:
    """What makes reconcile.json stale: verdicts, values, pointers (not how they were found)."""
    if not isinstance(rj, dict) or not isinstance(rj.get("items"), list):
        return None
    return [(x.get("nid"), x.get("label"), x.get("verdict"), x.get("raw_value"), x.get("pointer"))
            for x in rj["items"] if isinstance(x, dict)]


def decision_lines(data: dict, rows: list[dict]) -> list[str]:
    en = {it["id"]: str(it.get("en") or "") for it in data.get("items", []) if isinstance(it, dict)}
    out = []
    for r in rows:
        if r["verdict"] != "conflict":
            continue
        said = ("about " if r["approx"] else "") + show(r["said"], r["unit"])
        out.append(f"- D-{r['nid']} {DECISION_TAG} {r['item']} \"{en.get(r['item'], '')}\": "
                   f"spoken {said}, source {show(r['raw_value'], r['unit'])} ({r['pointer']}); "
                   "which value goes in?")
    return out


def merged_decisions(existing: str | None, lines: list[str]) -> str:
    kept = [ln for ln in (existing or "# Decisions\n").splitlines() if DECISION_TAG not in ln]
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept + lines) + "\n"


def _write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def run(run_dir: Path, root: Path | None = None, apply: bool = False) -> dict:
    """{"exit", "rows", "labels", "pending", "blind"}; writes only when apply is true."""
    lp = run_dir / "ledger.json"
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
        dg.Ledger(data)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return {"exit": 2, "blind": [f"ledger.json cannot be read: {e}"], "rows": [], "labels": [],
                "pending": []}
    src = Sources(root or run_dir)
    if (run_dir / dc.POOL_REL).is_file():
        try:
            src.pool = dc.load_run_pool(run_dir)
        except dc.Blind as e:
            return {"exit": 2, "blind": [str(e)], "rows": [], "labels": [], "pending": []}
    result = reconcile(data, src)
    rows = result["rows"]
    blind = []
    if not rows:
        blind.append("the ledger holds no number record")
    live = [r for r in rows if r["verdict"] not in ("superseded", "derived", "unchecked")]
    has_quote = any(REF_RE.match(str(r["pointer"] or "")) for r in rows)
    if live and src.empty() and not has_quote:
        blind.append(f"no rawdata table ({', '.join(RAW_DIRS)}) and no protocol "
                     f"({', '.join(PROT_DIRS)}) under {src.root}: nothing to reconcile against")
    blind += [f"{r['nid']}: {r.get('why', r['verdict'])}" for r in rows
              if r["verdict"] in ("unresolved", "unreadable")]
    blind += [f"{rel}: {why}" for rel, why in src.table_errors.items()]
    new_ledger = updated_ledger(data, rows)
    rj = reconcile_json(result)
    dp = run_dir / "DECISIONS.md"
    lines = decision_lines(data, rows)
    dec_now = _read(dp)
    dec_new = merged_decisions(dec_now, lines) if (lines or dec_now is not None) else None
    pending = [f"{r['nid']}: unassigned, {r['why']}" for r in rows if r["verdict"] == "unassigned"]
    out = {"rows": rows, "labels": result["labels"], "blind": blind, "written": []}
    if blind:
        out.update(exit=2, pending=pending)
        return out
    todo = []
    if new_ledger != data:
        todo.append(("ledger.json", lp, json.dumps(new_ledger, ensure_ascii=False, indent=1) + "\n"))
    try:
        rj_now = json.loads(_read(run_dir / "reconcile.json") or "null")
    except ValueError:
        rj_now = None
    if _stable(rj_now) != _stable(rj):
        todo.append(("reconcile.json", run_dir / "reconcile.json",
                     json.dumps(rj, ensure_ascii=False, indent=1) + "\n"))
    if dec_new is not None and dec_new != dec_now:
        todo.append(("DECISIONS.md", dp, dec_new))
    if apply:
        for name, path, text in todo:
            _write(path, text)
            out["written"].append(name)
    else:
        pending += [f"{name}: not written yet (run with --apply)" for name, _, _ in todo]
    out.update(exit=1 if pending else 0, pending=pending)
    return out


def _print(out: dict) -> None:
    for r in out["rows"]:
        src = f"{dg.fmt_value(r['raw_value'])}" if dg._is_num(r["raw_value"]) else "-"
        mark = " (proposed)" if r.get("proposed") else ""
        print(f"  {r['verdict']:<11} {r['nid']:<6} said {show(r['said'], r['unit']):<10} "
              f"source {src:<8} {r['pointer'] or '-'}{mark}")
        if r["verdict"] == "unassigned":
            for c in r.get("candidates", []):
                print(f"      candidate {c['pointer']} = {dg.fmt_value(c['value'])} ({c['verdict']})")
    for lab in out["labels"]:
        print(f"  {'no-source':<11} {lab['label']} ({lab['pointer']})")
    from collections import Counter
    n = Counter(r["verdict"] for r in out["rows"])
    print("\n" + ", ".join(f"{v} {k}" for k, v in sorted(n.items())) +
          (f"; written: {', '.join(out['written'])}" if out.get("written") else ""))
    for b in out["blind"]:
        print(f"BLIND    {b}")
    for p in out["pending"]:
        print(f"PENDING  {p}")
    print({0: "RESULT: reconciled (every conflict is in DECISIONS.md)",
           1: "RESULT: pending", 2: "RESULT: BLIND (not a pass)"}[out["exit"]])


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
def _fixture(root: Path, ledger: dict, yield6: str = "51.2") -> Path:
    (root / "raw").mkdir(parents=True, exist_ok=True)
    (root / "protocol").mkdir(exist_ok=True)
    (root / "raw" / "fig1_yield.csv").write_text(
        f"time_h,yield_pct\n0,0\n6,{yield6}\n24,77.6\n24,78.4\n24,77.9\n", encoding="utf-8")
    (root / "raw" / "fig2_titer.csv").write_text(
        "replicate,titer_mM\n1,12.3\n2,12.5\n3,12.7\n", encoding="utf-8")
    (root / "protocol" / "PROT-001_v1.md").write_text(
        "- temperature: 37 °C\n- time: 24 h\n- sampling times: 0 h, 6 h, 24 h\n"
        "- buffer: phosphate; pH not recorded\n- NADH concentration: not recorded\n",
        encoding="utf-8")
    (root / "ledger.json").write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
    return root


def _spoken(nid, value, unit, **kw):
    return {"nid": nid, "said": str(value), "value": value, "unit": unit, "source": None,
            "status": "spoken", **kw}


def _test_ledger() -> dict:
    return {"items": [
        {"id": "I02", "kind": "method", "src": ["S2"], "numbers": [_spoken("N02a", 30, "degC")]},
        {"id": "I03", "kind": "method", "src": ["S3"], "numbers": [_spoken("N03a", 24, "h")]},
        {"id": "I04", "kind": "observation", "src": ["S4"], "display": "Fig. 2",
         "numbers": [_spoken("N04a", 12.5, "mM")]},
        {"id": "I05", "kind": "observation", "src": ["S5"], "display": "Fig. 1",
         "numbers": [_spoken("N05b", 78, "%"), _spoken("N05a", 24, "h")]},
        {"id": "I06", "kind": "observation", "src": ["S6"], "display": "Fig. 1",
         "en": "The yield was about 60% at 6 h.",
         "numbers": [_spoken("N06a", 6, "h"), _spoken("N06b", 60, "%", approx=True)]},
        {"id": "I07", "kind": "method", "src": ["S7"], "slot": "methods.replicates",
         "numbers": [_spoken("N07a", 3, "")]},
        {"id": "I10", "kind": "method", "src": ["S10"], "numbers": [_spoken("N10a", 1, "addition")]},
        {"id": "I21", "kind": "correction", "src": ["S21"], "supersedes": "I02",
         "numbers": [_spoken("N21a", 37, "degC"), _spoken("N21b", 30, "degC")]}]}


def _run_self_test() -> int:
    failed = 0

    def check(name: str, cond: bool) -> None:
        nonlocal failed
        print(f"  {'PASS' if cond else 'FAIL'}  {name}")
        failed += not cond

    check("plain 78 vs 77.97 -> rounding", verdict_for(78, 77.97, False) == "rounding")
    check("plain 78 vs 77.4 -> conflict", verdict_for(78, 77.4, False) == "conflict")
    check("plain 12.5 vs 12.5 -> match", verdict_for(12.5, 12.5, False) == "match")
    check("plain 12.5 vs 12.44 -> conflict (one stated decimal)",
          verdict_for(12.5, 12.44, False) == "conflict")
    check("hedged 60 vs 51.2 -> conflict", verdict_for(60, 51.2, True) == "conflict")
    check("hedged 60 vs 56 -> rounding (about 60 covers 55 to 65)",
          verdict_for(60, 56, True) == "rounding")
    check("plain 60 vs 56 -> conflict (no hedge, no slack)", verdict_for(60, 56, False) == "conflict")
    check("hedged 65 vs 63 -> rounding (5 % of the value)", verdict_for(65, 63, True) == "rounding")

    with tempfile.TemporaryDirectory() as td:
        root = _fixture(Path(td), _test_ledger())
        dry = run(root)
        by = {r["nid"]: r for r in dry["rows"]}
        check("dry run: exit 1, nothing written",
              dry["exit"] == 1 and not (root / "reconcile.json").exists())
        check("conflict found through display + sibling key: 60 vs 51.2",
              by["N06b"]["verdict"] == "conflict" and by["N06b"]["raw_value"] == 51.2
              and by["N06b"]["pointer"] == "raw:raw/fig1_yield.csv#yield_pct@time_h=6")
        check("mean of the three 24 h rows: 78 vs 77.97 -> rounding, key listed after the measure",
              by["N05b"]["verdict"] == "rounding" and by["N05b"]["raw_value"] == 77.97
              and by["N05b"]["pointer"] == "raw:raw/fig1_yield.csv#yield_pct@time_h=24|agg=mean")
        check("replicate mean without a key: 12.5 -> match on replicate=all|agg=mean",
              by["N04a"]["verdict"] == "match"
              and by["N04a"]["pointer"] == "raw:raw/fig2_titer.csv#titer_mM@replicate=all|agg=mean")
        check("method time: the single-valued protocol field outranks the list and the table",
              by["N03a"]["pointer"] == "prot:PROT-001@v1#time" and by["N03a"]["verdict"] == "match")
        check("replicate count from the row count",
              by["N07a"]["pointer"] == "raw:raw/fig2_titer.csv#replicate@replicate=all|agg=n"
              and by["N07a"]["verdict"] == "match")
        check("superseded item and the old value inside its correction are skipped",
              by["N02a"]["verdict"] == "superseded" and by["N21b"]["verdict"] == "superseded"
              and by["N21a"]["verdict"] == "match")
        check("a plain count with no candidate stays unchecked", by["N10a"]["verdict"] == "unchecked")
        check("protocol 'not recorded' -> no-source labels",
              {x["label"] for x in dry["labels"]} == {"buffer pH", "NADH concentration"})
        done = run(root, apply=True)
        led = dg.Ledger(json.loads((root / "ledger.json").read_text(encoding="utf-8")))
        dec = (root / "DECISIONS.md").read_text(encoding="utf-8")
        check("apply: exit 0, three files written",
              done["exit"] == 0 and set(done["written"]) == {"ledger.json", "reconcile.json",
                                                             "DECISIONS.md"})
        check("apply: ledger carries the conflict and its pointer; counts stay spoken",
              led.numbers["N06b"][1]["status"] == "conflict"
              and led.numbers["N06b"][1]["source"].endswith("@time_h=6")
              and led.numbers["N10a"][1]["status"] == "spoken"
              and led.numbers["N21b"][1]["status"] == "spoken")
        check("apply: one decision line with both values",
              dec.count(DECISION_TAG) == 1 and "60%" in dec and "51.2%" in dec)
        again = run(root, apply=True)
        check("second apply: exit 0 and writes nothing (idempotent)",
              again["exit"] == 0 and again["written"] == [])
        (root / "DECISIONS.md").write_text("# Decisions\n- D1 [journal] confirm the journal\n" +
                                           "- D-N99 [spoken vs source] stale line\n", encoding="utf-8")
        run(root, apply=True)
        dec = (root / "DECISIONS.md").read_text(encoding="utf-8")
        check("other decision lines are kept, a stale conflict line is replaced",
              "[journal]" in dec and "D-N99" not in dec and "D-N06b" in dec)
        # the source changes after the ledger was reconciled
        _fixture(root, json.loads((root / "ledger.json").read_text(encoding="utf-8")), yield6="59.6")
        drift = run(root)
        check("rawdata edited to 59.6: dry run exits 1 and the verdict becomes rounding",
              drift["exit"] == 1
              and {r["nid"]: r for r in drift["rows"]}["N06b"]["verdict"] == "rounding")
        run(root, apply=True)
        check("after apply the stale decision line is gone",
              DECISION_TAG not in (root / "DECISIONS.md").read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as td:
        led = {"items": [{"id": "I01", "kind": "observation", "src": ["S1"], "numbers": [
            {"nid": "N1", "value": 78, "unit": "%", "status": "match",
             "source": "raw:raw/fig1_yield.csv#yield_pct@time_h=6"}]}]}
        root = _fixture(Path(td), led)
        r = run(root)
        check("a ledger that says match where the source says 51.2 -> conflict, exit 1",
              r["exit"] == 1 and r["rows"][0]["verdict"] == "conflict")
        for bad, why in (("raw:raw/missing.csv#yield_pct@time_h=6", "missing file"),
                         ("raw:raw/fig1_yield.csv#nope@time_h=6", "missing column"),
                         ("raw:raw/fig1_yield.csv#yield_pct@time_h=24", "three rows, no agg"),
                         ("raw:../ledger.json#a@b=1", "path outside the root"),
                         ("prot:PROT-009@v1#time", "missing protocol"),
                         ("see my notebook", "unknown pointer form")):
            led["items"][0]["numbers"][0]["source"] = bad
            (root / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
            r = run(root, apply=True)
            check(f"unresolvable pointer ({why}) -> exit 2, nothing written",
                  r["exit"] == 2 and r["written"] == [] and not (root / "reconcile.json").exists())

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        check("no ledger -> exit 2", run(root)["exit"] == 2)
        (root / "ledger.json").write_text(json.dumps(_test_ledger()), encoding="utf-8")
        r = run(root, apply=True)
        check("no rawdata and no protocol -> exit 2, not a ledger full of no-source",
              r["exit"] == 2 and r["written"] == [])
        (root / "ledger.json").write_text('{"items": [{"id": "I1", "kind": "claim", "src": ["S1"]}]}',
                                          encoding="utf-8")
        check("a ledger with no number -> exit 2", run(root)["exit"] == 2)

    with tempfile.TemporaryDirectory() as td:
        led = {"items": [
            {"id": "I01", "kind": "observation", "src": ["S1"], "numbers": [_spoken("N1", 12.5, "mM")]},
            {"id": "I02", "kind": "observation", "src": ["S2"], "numbers": [_spoken("N2", 95, "%")]},
            {"id": "I03", "kind": "observation", "src": ["S3"], "numbers": [_spoken("N3", 4, "g/L")]}]}
        root = _fixture(Path(td), led)
        (root / "raw" / "fig3_titer.csv").write_text("replicate,titer_mM\n1,12.5\n2,12.5\n",
                                                     encoding="utf-8")
        r = run(root, apply=True)
        by = {x["nid"]: x for x in r["rows"]}
        check("two tables agree with 12.5 and nothing singles one out -> unassigned, exit 1",
              r["exit"] == 1 and by["N1"]["verdict"] == "unassigned"
              and len(by["N1"]["candidates"]) == 2)
        check("95 % with no display and no agreeing column is unassigned, never a guessed conflict",
              by["N2"]["verdict"] == "unassigned")
        check("a measured unit that no source carries -> no-source", by["N3"]["verdict"] == "no-source")
        led2 = dg.Ledger(json.loads((root / "ledger.json").read_text(encoding="utf-8")))
        check("unassigned stays spoken with no pointer written",
              led2.numbers["N1"][1]["status"] == "spoken" and led2.numbers["N1"][1]["source"] is None
              and led2.numbers["N3"][1]["status"] == "no-source")

    with tempfile.TemporaryDirectory() as td:
        led = {"items": [
            {"id": "I01", "kind": "observation", "src": ["S1"], "numbers": [
                {"nid": "N01a", "value": 90, "unit": "%", "status": "spoken", "source": "ref:9001#s3.1",
                 "quote": "the product yield reached 85% after 24 h"}]},
            {"id": "I02", "kind": "observation", "src": ["S2"], "numbers": [
                {"nid": "N02a", "value": 2000, "unit": "", "status": "spoken", "source": "ref:9002#s4.1",
                 "quote": "a total cofactor turnover number of 2000"}]},
            {"id": "I03", "kind": "observation", "src": ["S3"], "numbers": [
                {"nid": "N03a", "value": 40, "unit": "%", "status": "match", "source": "ref:9003#p2"}]}]}
        root = Path(td)
        (root / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
        r = run(root, apply=True)
        by = {x["nid"]: x for x in r["rows"]}
        check("reference quote: 90 vs '85%' (not the 24 of '24 h') -> conflict",
              by["N01a"]["verdict"] == "conflict" and by["N01a"]["raw_value"] == 85)
        check("reference quote: 2000 -> match", by["N02a"]["verdict"] == "match")
        check("reference pointer with no quote -> no-source, even if the ledger said match",
              by["N03a"]["verdict"] == "no-source" and r["exit"] == 0)

    with tempfile.TemporaryDirectory() as td:  # ref: pointers and the citation pool
        led = {"items": [
            {"id": "I01", "kind": "observation", "src": ["S1"], "numbers": [
                {"nid": "N01a", "value": 85, "unit": "%", "status": "spoken", "source": "ref:9001#p. 3",
                 "quote": "the product yield reached 85% after 24 h"}]},
            {"id": "I02", "kind": "observation", "src": ["S2"], "numbers": [
                {"nid": "N02a", "value": 2000, "unit": "", "status": "spoken", "source": "ref:9002#s4.1",
                 "quote": "a total cofactor turnover number of 2000"}]},
            {"id": "I03", "kind": "observation", "src": ["S3"], "numbers": [
                {"nid": "N03a", "value": 40, "unit": "%", "status": "spoken", "source": "ref:4242#p2",
                 "quote": "the conversion reached 40% in the second run"}]},
            {"id": "I04", "kind": "observation", "src": ["S4"], "numbers": [
                {"nid": "N04a", "value": 85, "unit": "%", "status": "spoken", "source": "ref:9001#p. 3",
                 "quote": "the yield was 85% in every repeat"}]}]}
        root = Path(td)
        (root / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
        fxc = Path(__file__).resolve().parent / "tests" / "fixtures" / "dictate_cascade" / "citations"
        (root / "citations" / "sources").mkdir(parents=True)
        (root / "citations" / "pool.json").write_bytes((fxc / "pool.json").read_bytes())
        for f in (fxc / "sources").iterdir():
            (root / "citations" / "sources" / f.name).write_bytes(f.read_bytes())
        by = {x["nid"]: x for x in run(root)["rows"]}
        check("pool: a ref: quote found in the stored source of its record -> match",
              by["N01a"]["verdict"] == "match")
        check("pool: a ref: pointer to a candidate with no stored source -> no-source",
              by["N02a"]["verdict"] == "no-source" and "no stored source" in by["N02a"]["why"])
        check("pool: a ref: RecNum that is not in the pool -> no-source",
              by["N03a"]["verdict"] == "no-source" and "not in the citation pool" in by["N03a"]["why"])
        check("pool: a quote the stored source does not contain -> no-source",
              by["N04a"]["verdict"] == "no-source" and "not found" in by["N04a"]["why"])
        (root / "citations" / "pool.json").write_text("{bad", encoding="utf-8")
        check("pool: an unreadable pool is BLIND", run(root)["exit"] == 2)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "protocols").mkdir()
        (root / "protocols" / "PROT-007_v3.md").write_text(
            "---\nid: PROT-007\nconditions_default:\n  T_C: 37\n  pH: 7.5\n  buffer: null\n"
            "  total_volume_uL: 200\nmatrix_config: null\n---\n# title\n", encoding="utf-8")
        led = {"items": [{"id": "I01", "kind": "method", "src": ["S1"], "numbers": [
            _spoken("N1", 37, "degC"), _spoken("N2", 7, "pH"), _spoken("N3", 200, "uL")]}]}
        (root / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
        by = {x["nid"]: x for x in run(root)["rows"]}
        check("conditions_default: T_C 37 -> prot:PROT-007@v3#T_C match",
              by["N1"]["pointer"] == "prot:PROT-007@v3#T_C" and by["N1"]["verdict"] == "match")
        check("pH 7 said, 7.5 in the protocol: not adopted as a guess (unassigned)",
              by["N2"]["verdict"] == "unassigned")
        check("total_volume_uL 200 -> match", by["N3"]["verdict"] == "match")

    print(f"\nself-test: {'OK' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir", nargs="?")
    ap.add_argument("--root", help="directory holding raw/ and protocol/ (default: the run dir)")
    ap.add_argument("--apply", action="store_true", help="write ledger, reconcile.json, DECISIONS.md")
    ap.add_argument("--json", help="also write the full result to this path")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if a.self_test:
        return _run_self_test()
    if not a.run_dir or not Path(a.run_dir).is_dir():
        print("BLIND    run directory not given or not a directory\nRESULT: BLIND (not a pass)")
        return 2
    out = run(Path(a.run_dir), Path(a.root) if a.root else None, apply=a.apply)
    _print(out)
    if a.json:
        _write(Path(a.json), json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return out["exit"]


if __name__ == "__main__":
    sys.exit(main())
