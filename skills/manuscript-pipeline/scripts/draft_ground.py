#!/usr/bin/env python3
"""Reverse grounding gate for drafted slices (dictate mode).

A drafted slice may only state what the ledger carries. This gate reads ONE slice
file, a sections directory or stdin text, and reports every place where prose
says more than the ledger allows. It is also the single implementation of the
number / token / sentence-source rules that `dictate_judge.py` (J2, J4, J5) calls
for a whole run.

Usage:
    draft_ground.py <slice.md | sections_dir | -> --ledger ledger.json
                    [--allow allow.json] [--pool <run>/citations/pool.json | none]
                    [--json out] [--self-test]

Findings (each with file:line and the offending text):
    UNGROUNDED           a bare number in prose that is not a {{N:nid}} token, not inside
                         a [[HOLE:...]], not inside a citation marker and not allowlisted
    SPELLED-NUMBER       an English number word used as a quantity ("seventy-eight
                         percent", "two enzymes", "three replicates", "twofold", "half").
                         A count the ledger carries is written as {{N:nid|word}}
                         (renders as the word; the word must equal the ledger value)
    TOKEN-UNKNOWN        the nid is not in the ledger
    TOKEN-SUPERSEDED     the item of the nid is superseded by another item's `supersedes`
                         (a string or a list), or the number status is `superseded`
    TOKEN-NOT-PRINTABLE  status is spoken, conflict, no-source (only match, rounding and
                         derived are printable)
    TOKEN-WORD-MISMATCH  {{N:nid|word}} where the word is not the ledger value
    TOKEN-EXPR           {{N:= expr | explanation}} whose expression references unknown or
                         dead nids, has no explanation, or does not evaluate with the safe
                         evaluator (+ - * / unary minus, parentheses, round(x[, nd]) half
                         up, mean(a, b, ...); no eval(), no other name or call)
    TOKEN-MALFORMED      a "{{N:" that is not one of the three token forms
    UNSOURCED            a sentence not covered by the slice header `<!-- src: L..,L.. -->`
                         ids that exist in the ledger, with no citation marker and no hole
    PRIOR-WORK           a sentence with prior-work, comparison or mechanism wording that has
                         neither a citation marker, nor a cite/interp hole, nor an
                         `interpretation` item with author_stated true among its ids
    HOLE-BAD             a malformed or conflicting hole token (hole_check's scanner)
  With --pool (dictate mode; `dictate_cite.py` owns the pool), every citation
  marker must be backed by the run's citation pool:
    CITE-UNPOOLED        a numeric marker, or a {Author, Year #RecNum} whose RecNum no pool
                         record carries (an invented reference)
    CITE-MISMATCH        the RecNum is in the pool under another first author or year
    CITE-UNSTORED        the record is a candidate: no stored source on disk (or unreadable)
    CITE-UNSUPPORTED     no quote of the record, found in its stored source, supports an item
                         in the paragraph's src header

Allowlist for bare numbers: Fig./Figure/Table/Scheme/Section/Eq./Panel numbers with panel
letters and ranges (Fig. 1a, Figs. 2 and 3, Fig. 2a-c), EC numbers, citation markers
[12] / {Author, Year #N}, hole bodies, the slice header comment, heading numbering, numbers
inside chemical names (locants "1,3-bisphosphoglycerate", "2-oxo", "6-phosphogluconate"; formulas
"H2O2", "Mg2+"; identifiers such as "pET-28a", "BL21", "OD600"; NAD(P)H has no digit), plus
every regex in --allow (a list, {"allow": [...]} or an EXPECTED.json "bare_number_allow").
A digit run that starts a unit compound ("2-fold", "24-h") is NOT a locant and is flagged.

Number-word exclusions (never flagged):
    "one" as pronoun/determiner: "one of", "one-pot", "the one", "no one", "one another",
        "one report" (flagged only in "one percent", "one hour", "one-fold", "one hundred",
        "twenty-one" and the like, i.e. followed by a unit word, a scale word, or after a
        tens word)
    ordinals: first, second, third ... tenth, so "first-order", "second-generation",
        "third party" pass
    "zero-order"; "two-/three-dimensional"; "half-life/half-lives" and every "half-X"
        compound ("half-maximal"); "hundreds/thousands of" (vague plurals); "single",
        "double", "both", "once", "dozen" and other non-numeric quantifiers
Flagged: two..nineteen, twenty..ninety (+ "-one".."-nine"), "N hundred/thousand/million/
billion", "a hundred", twofold..tenfold, "half" (as in "half of"), twice, thrice, zero.

Exit codes (shared 0/1/2 contract):
    0  clean (PASS)
    1  at least one finding (FAIL)
    2  BLIND: input, ledger or allow file missing or unreadable, or no text. Never a pass.
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hole_check  # noqa: E402

# Printable number statuses (references/ledger_schema.md); every other status
# (spoken, conflict, no-source, superseded) must not be printed as a resolved value.
LIVE_STATUS = {"match", "rounding", "derived"}
# Canonical ledger unit -> text form in a rendered draft.
DISPLAY_UNIT = {"degC": "°C"}

# {{N:nid}} and {{N:nid|word}}; the derived form {{N:= expr | explanation}}.
TOKEN_RE = re.compile(r"\{\{N:([A-Za-z0-9._-]+)(?:\|([A-Za-z]+(?:-[A-Za-z]+)*))?\}\}")
EXPR_TOKEN_RE = re.compile(r"\{\{N:=\s*([^{}|]*?)\s*(?:\|\s*([^{}]*?)\s*)?\}\}")
TOKEN_OPEN_RE = re.compile(r"\{\{N:")
COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
SRC_RE = re.compile(r"^\s*src\s*:\s*(.*?)\s*$", re.I | re.S)
HOLE_ANY_RE = re.compile(r"\[\[HOLE:[^\n]*?\]\]")
CITE_OR_INTERP_HOLE_RE = re.compile(r"\[\[HOLE:(?:cite|interp):", re.I)
# A citation marker: [12], [12,13], [12-14] or an EndNote marker with a record number.
CITE_RE = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]|\{[^{}\n]*#\d+\}")
HEADING_NUM_RE = re.compile(r"^\s*#+\s*\d+(?:\.\d+)*\.?\s")

_ITEM = r"(?:S?\d+(?:\.\d+)*[A-Za-z]?(?:\([a-z]\))?|[a-z](?![A-Za-z]))"
ALLOW_RES = (
    # Figure / table / scheme / section / equation numbers (Fig. 1a, Figs. 1 and 2, Fig. 2a-c).
    re.compile(r"\b(?:Figs?|Figures?|Tables?|Schemes?|Sections?|Eqs?|Equations?|Panels?"
               r"|Entries|Entry)\.?\s*" + _ITEM +
               r"(?:\s*(?:,|and|&|–|-|to)\s*" + _ITEM + r")*"),
    # EC numbers.
    re.compile(r"\bEC\s*\d+(?:\.(?:\d+|-)){1,3}"),
)
# Chemical-name locants ("1,3-bisphosphoglycerate", "2-oxo", "6-phosphogluconate"): digits plus
# hyphen before a letter, unless the digits start a unit compound ("2-fold", "24-h").
LOCANT_RE = re.compile(
    r"(?<![\w.])\d+(?:,\d+)*['′]?-(?=[A-Za-z(α-ω])"
    r"(?!(?:fold|h|hr|hrs|hour|hours|min|mins|minute|minutes|s|sec|day|days|d|week|weeks"
    r"|month|months|year|years|old|step|steps|point|time|times|replicate|replicates"
    r"|cycle|cycles|round|rounds|well|dimensional)\b)")
# Identifiers and formulas: "pET-28a", "BL21", "OD600", "T7" (pH is a measurement, not one).
IDENT_RE = re.compile(r"\b(?!pH)[A-Za-z]{1,6}-?\d+[A-Za-z]*\b")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)*")

# --- spelled-out numbers ------------------------------------------------------------
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_TEENS = "ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_CORE = (rf"(?:(?:{_TENS})(?:[- ](?:{_ONES}))?|{_TEENS}"
         r"|two|three|four|five|six|seven|eight|nine)")
_SCALE = r"(?:hundred|thousand|million|billion)"
_UNITWORD = (r"(?:percent|per\s*cent|fold|times?|hours?|minutes?|mins?|days?|weeks?|months?"
             r"|years?|seconds?|replicates?|repeats?|degrees?|units?|equivalents?|cycles?"
             r"|rounds?|batch(?:es)?|samples?|mol|moles?|mM|[µu]M|nM|mg|kg|mL|[µu]L)")
SPELLED_RE = re.compile("|".join((
    rf"\b{_CORE}(?:[- ]?{_SCALE})?\b(?![- ]dimensional)",
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten)-?fold\b",
    rf"\b(?:a|one)\s+{_SCALE}\b",
    rf"\bone(?:\s+|-){_UNITWORD}\b",
    r"\bhalf\b(?!-[A-Za-z]|\s+(?:life|lives)\b)",
    r"\b(?:twice|thrice)\b",
    r"\bzero\b(?![- ]order)",
)), re.I)

PRIOR_WORK_RE = re.compile(
    r"\b(?:previously|has been reported|have been reported|was reported|were reported"
    r"|has been shown|have been shown|has shown|have shown|consistent with"
    r"|in agreement with|compared with|compared to|in contrast to|well[- ]established"
    r"|well[- ]known|is known to|are known to|attributed to|due to|because of|limited by"
    r"|earlier (?:studies|reports|work)|prior (?:work|studies|reports))\b", re.I)

ABBREV_RE = re.compile(r"\b(Figs?|Eqs?|Refs?|vs|ca|cf|al|sp|approx|No)\.")
EGIE_RE = re.compile(r"\b(?:e\.g|i\.e)\.")

_WORD_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
_WORD_TENS = {w: 10 * i for i, w in enumerate(
    "x x twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "x"}
_WORD_SCALE = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _norm(s: str) -> str:
    return s.replace(" ", " ").replace(" ", " ")


def _cut(items: list[str], n: int = 4) -> str:
    shown = "; ".join(items[:n])
    return shown + (f"; (+{len(items) - n} more)" if len(items) > n else "")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_num(s: str) -> float | None:
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def fmt_value(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def unit_regex(unit: str) -> str:
    return r"\s*".join(re.escape(c) for c in unit if not c.isspace())


def words_to_number(word: str) -> int | None:
    """'seventy-eight' -> 78, 'two hundred' -> 200; None when it is not a number word."""
    toks = [t for t in re.split(r"[-\s]+", word.lower().strip()) if t and t != "and"]
    if not toks:
        return None
    total, cur = 0, 0
    for t in toks:
        if t in _WORD_UNITS:
            cur += _WORD_UNITS[t]
        elif t in _WORD_TENS:
            cur += _WORD_TENS[t]
        elif t in _WORD_SCALE:
            cur = max(cur, 1) * _WORD_SCALE[t]
            if _WORD_SCALE[t] >= 1000:
                total, cur = total + cur, 0
        else:
            return None
    return total + cur


# --------------------------------------------------------------------------- #
# ledger model
# --------------------------------------------------------------------------- #
class Ledger:
    def __init__(self, data: dict):
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ValueError("ledger has no items list")
        self.items = {it["id"]: it for it in items if isinstance(it, dict) and "id" in it}
        self.superseded_items: set[str] = set()
        for it in self.items.values():
            sup = it.get("supersedes") or []
            if isinstance(sup, str):
                sup = [sup]
            self.superseded_items.update(x for x in sup if isinstance(x, str))
        self.numbers: dict[str, tuple[dict, dict]] = {}
        for it in self.items.values():
            for n in it.get("numbers") or []:
                if isinstance(n, dict) and "nid" in n:
                    self.numbers[n["nid"]] = (it, n)

    def is_superseded(self, nid: str) -> bool:
        it, n = self.numbers[nid]
        return n.get("status") == "superseded" or it["id"] in self.superseded_items

    def dead_reason(self, nid: str) -> str | None:
        """None when the number may be printed, else a short reason."""
        if nid not in self.numbers:
            return "unknown ledger id"
        if self.is_superseded(nid):
            return "superseded"
        st = self.numbers[nid][1].get("status", "")
        return None if st in LIVE_STATUS else (st or "no status")

    def live_pairs(self) -> list[tuple[float, str]]:
        return [(float(n["value"]), n.get("unit", ""))
                for nid, (_, n) in self.numbers.items()
                if self.dead_reason(nid) is None and _is_num(n.get("value"))]

    def dead_pairs(self) -> list[tuple[float, str]]:
        return [(float(n["value"]), n.get("unit", ""))
                for nid, (_, n) in self.numbers.items()
                if self.is_superseded(nid) and _is_num(n.get("value"))]

    def stated_interpretation(self, ids) -> bool:
        return any((self.items.get(i) or {}).get("kind") == "interpretation"
                   and (self.items.get(i) or {}).get("author_stated") is True for i in ids)


# --------------------------------------------------------------------------- #
# numbers in prose
# --------------------------------------------------------------------------- #
def mask_prose(line: str, extra: tuple = ()) -> str:
    """Blank out everything that may legitimately carry a digit or a number word."""
    s = COMMENT_RE.sub(lambda m: " " * len(m.group(0)), line)
    s = HEADING_NUM_RE.sub(" ", s)
    for rx in (HOLE_ANY_RE, EXPR_TOKEN_RE, TOKEN_RE, CITE_RE, *ALLOW_RES,
               LOCANT_RE, IDENT_RE, *extra):
        s = rx.sub(lambda m: " " * len(m.group(0)), s)
    return s


def bare_numbers(line: str, extra: tuple = ()) -> list[str]:
    return [m.group(0) for m in NUM_RE.finditer(mask_prose(line, extra))]


def spelled_numbers(line: str, extra: tuple = ()) -> list[str]:
    return [m.group(0) for m in SPELLED_RE.finditer(mask_prose(_norm(line), extra))]


def nid_tokens(line: str) -> list[tuple[str, str | None]]:
    """(nid, word) for every {{N:nid}} / {{N:nid|word}} token on the line."""
    return [(m.group(1), m.group(2)) for m in TOKEN_RE.finditer(line)]


def expr_tokens(line: str) -> list[tuple[str, str | None]]:
    return [(m.group(1), m.group(2)) for m in EXPR_TOKEN_RE.finditer(line)]


def malformed_tokens(line: str) -> int:
    """Number of '{{N:' openers that are not one of the three token forms."""
    return max(0, len(TOKEN_OPEN_RE.findall(line))
               - len(TOKEN_RE.findall(line)) - len(EXPR_TOKEN_RE.findall(line)))


# --- safe arithmetic for derived tokens ------------------------------------------
class ExprError(ValueError):
    pass


def _round_half_up(x: float, nd: int = 0) -> float:
    q = Decimal(1).scaleb(-nd)
    return float(Decimal(repr(float(x))).quantize(q, rounding=ROUND_HALF_UP))


_NAME_RE = re.compile(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_.]*)(\s*\()?")


def eval_expr(expr: str, ledger: Ledger | None, used: list[str] | None = None) -> float:
    """Evaluate a derived-token expression; raises ExprError. No eval()."""
    if len(expr) > 300:
        raise ExprError("expression too long")
    names: dict[str, str] = {}

    def sub(m):
        name, call = m.group(1), m.group(2)
        if call:
            if name not in ("round", "mean"):
                raise ExprError(f"function {name}() is not allowed")
            return m.group(0)
        key = names.setdefault(name, f"_v{len(names)}")
        return key

    py = _NAME_RE.sub(sub, expr)
    try:
        tree = ast.parse(py.strip(), mode="eval")
    except SyntaxError as exc:
        raise ExprError(f"syntax error ({exc.msg})") from exc
    by_var = {v: k for k, v in names.items()}

    def val(nid: str) -> float:
        if ledger is None:
            raise ExprError("no ledger to resolve " + nid)
        why = ledger.dead_reason(nid)
        if why:
            raise ExprError(f"{nid} is {why}")
        v = ledger.numbers[nid][1].get("value")
        if not _is_num(v):
            raise ExprError(f"{nid} has no numeric value")
        if used is not None:
            used.append(nid)
        return float(v)

    def ev(node, depth=0):
        if depth > 20:
            raise ExprError("expression too deep")
        if isinstance(node, ast.Expression):
            return ev(node.body, depth + 1)
        if isinstance(node, ast.Constant) and _is_num(node.value):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in by_var:
            return val(by_var[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            x = ev(node.operand, depth + 1)
            return -x if isinstance(node.op, ast.USub) else x
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(node.left, depth + 1), ev(node.right, depth + 1)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if b == 0:
                raise ExprError("division by zero")
            return a / b
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            args = [ev(a, depth + 1) for a in node.args]
            if node.func.id == "mean" and args:
                return sum(args) / len(args)
            if node.func.id == "round" and len(args) in (1, 2):
                nd = 0
                if len(args) == 2:
                    if not args[1].is_integer() or not 0 <= args[1] <= 12:
                        raise ExprError("round() digits must be an integer 0..12")
                    nd = int(args[1])
                return _round_half_up(args[0], nd)
            raise ExprError(f"bad call {node.func.id}()")
        raise ExprError(f"unsupported syntax ({type(node).__name__})")

    out = ev(tree)
    if not math.isfinite(out):
        raise ExprError("result is not finite")
    return out


def token_problems(line: str, ledger: Ledger | None) -> list[dict]:
    """One dict per bad token: {code, token, why}. Superseded tokens carry TOKEN-SUPERSEDED."""
    out: list[dict] = []
    for nid, word in nid_tokens(line):
        tok = "{{N:%s%s}}" % (nid, f"|{word}" if word else "")
        if ledger is None:
            continue
        if nid not in ledger.numbers:
            out.append({"code": "TOKEN-UNKNOWN", "token": tok, "why": "unknown ledger id"})
            continue
        why = ledger.dead_reason(nid)
        if why == "superseded":
            out.append({"code": "TOKEN-SUPERSEDED", "token": tok, "why": "superseded"})
            continue
        if why:
            out.append({"code": "TOKEN-NOT-PRINTABLE", "token": tok, "why": why})
            continue
        if word:
            wv = words_to_number(word)
            lv = ledger.numbers[nid][1].get("value")
            if wv is None:
                out.append({"code": "TOKEN-WORD-MISMATCH", "token": tok,
                            "why": f"'{word}' is not a number word"})
            elif not (_is_num(lv) and same(float(lv), float(wv))):
                out.append({"code": "TOKEN-WORD-MISMATCH", "token": tok,
                            "why": f"'{word}' means {wv} but the ledger value is {lv}"})
    for m in EXPR_TOKEN_RE.finditer(line):
        expr, expl = m.group(1), m.group(2)
        tok = m.group(0)
        if not expr.strip():
            out.append({"code": "TOKEN-EXPR", "token": tok, "why": "empty expression"})
        elif not (expl or "").strip():
            out.append({"code": "TOKEN-EXPR", "token": tok, "why": "no explanation after '|'"})
        elif ledger is None:
            continue
        else:
            try:
                eval_expr(expr, ledger)
            except ExprError as exc:
                out.append({"code": "TOKEN-EXPR", "token": tok, "why": str(exc)})
    return out


def derived_values(line: str, ledger: Ledger | None) -> list[float]:
    """Values of the derived tokens on a line that evaluate cleanly (renderers print these)."""
    vals = []
    for expr, _ in expr_tokens(line):
        try:
            vals.append(eval_expr(expr, ledger))
        except ExprError:
            pass
    return vals


def superseded_value_hits(line: str, pairs: list[tuple[float, str]],
                          exp_pairs: list[tuple[float, str]],
                          live: list[tuple[float, str]]) -> list[str]:
    """Rendered 'value unit' strings of superseded numbers found in the plain text of a line."""
    plain = _norm(HOLE_ANY_RE.sub(" ", COMMENT_RE.sub(" ", line)))
    hits = []
    for v, u in pairs:
        if not u:
            continue
        if (v, u) not in exp_pairs and any(same(v, lv) and u == lu for lv, lu in live):
            continue  # ledger-derived pair that is also live: a coincidence
        rx = re.compile(r"(?<![\w.])" + re.escape(fmt_value(v)) + r"(?:\.0+)?\s*"
                        + unit_regex(DISPLAY_UNIT.get(u, u)))
        if rx.search(plain):
            hits.append(f"{fmt_value(v)} {u}")
    return hits


# --------------------------------------------------------------------------- #
# sentences and slices
# --------------------------------------------------------------------------- #
def split_sentences(text: str) -> list[str]:
    kept: list[str] = []

    def keep(m):
        kept.append(m.group(0))
        return f"\x1fH{len(kept) - 1}\x1f"

    s = HOLE_ANY_RE.sub(keep, text)
    s = EGIE_RE.sub(lambda m: m.group(0).replace(".", "\x02"), s)
    s = ABBREV_RE.sub(lambda m: m.group(1) + "\x02", s)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\x1f{\[(\"'])", s.strip())
    out = []
    for p in parts:
        p = re.sub(r"\x1fH(\d+)\x1f", lambda m: kept[int(m.group(1))], p)
        p = p.replace("\x02", ".").strip()
        if p:
            out.append(p)
    return out


def slice_paragraphs(lines: list[tuple[int, str]]):
    """Yield (parts[(line, body)], slice_ids, inline_ids) per paragraph of one slice.

    A `<!-- src: ... -->` comment on its own line covers every paragraph of the slice;
    a comment on a paragraph line covers that paragraph. Heading lines are skipped.
    """
    slice_ids: list[str] = []
    paras: list[list] = []
    cur: list | None = None
    for ln, raw in lines:
        if not raw.strip():
            cur = None
            continue
        body = COMMENT_RE.sub("", raw).strip()
        ids: list[str] = []
        for c in COMMENT_RE.findall(raw):
            m = SRC_RE.match(c)
            if m:
                ids += [x for x in re.split(r"[,\s]+", m.group(1)) if x]
        if not body:
            slice_ids += ids
            continue
        if body.startswith("#"):
            cur = None
            continue
        if cur is None:
            cur = [[], []]
            paras.append(cur)
        cur[0].append((ln, body))
        cur[1] += ids
    for parts, ids in paras:
        yield parts, slice_ids, ids


def slice_sentences(lines: list[tuple[int, str]]) -> list[dict]:
    """Every sentence of a slice: {line, text, ids (slice + inline), has_ids}."""
    out = []
    for parts, sids, iids in slice_paragraphs(lines):
        joined, starts = "", []
        for ln, body in parts:
            starts.append((len(joined), ln))
            joined += (" " if joined else "") + body
        cursor = 0
        for s in split_sentences(joined):
            pos = joined.find(s, cursor)
            pos = cursor if pos < 0 else pos
            cursor = pos + len(s)
            ln = next((l for st, l in reversed(starts) if st <= pos), parts[0][0])
            out.append({"line": ln, "text": s, "ids": sids + iids, "has_ids": bool(sids + iids)})
    return out


def sentence_findings(text: str, ids: list[str], ledger: Ledger | None) -> list[dict]:
    """UNSOURCED / PRIOR-WORK for one sentence: [{code, why}]. ledger None = ids taken as given."""
    has_marker = bool(CITE_RE.search(text))
    has_hole = bool(HOLE_ANY_RE.search(text))
    known = [i for i in ids if ledger is None or i in ledger.items]
    if PRIOR_WORK_RE.search(text):
        ok = (has_marker or bool(CITE_OR_INTERP_HOLE_RE.search(text))
              or (ledger is not None and ledger.stated_interpretation(known)))
        return [] if ok else [{"code": "PRIOR-WORK", "why": "prior-work or comparison wording "
                               "without a citation marker, cite/interp hole or stated interpretation"}]
    if known or has_marker or has_hole:
        return []
    why = ("no ledger id in range, citation marker or hole" if ids
           else "no ledger id header, citation marker or hole")
    return [{"code": "UNSOURCED", "why": why}]


# --------------------------------------------------------------------------- #
# the gate
# --------------------------------------------------------------------------- #
def _finding(code: str, name: str, ln: int, text: str, why: str = "") -> dict:
    return {"code": code, "file": name, "line": ln, "loc": f"{name}:{ln}",
            "text": text.strip()[:140], "why": why}


def scan_lines(raw_lines: list[str], name: str, ledger: Ledger,
               extra: tuple = (), pool=None) -> tuple[list[dict], int]:
    """All findings for one slice; returns (findings, sentence count).

    `pool` (a dictate_cite.Pool, or None to skip) judges every citation marker against the
    run's citation pool and the paragraph's src ids."""
    findings: list[dict] = []
    numbered = list(enumerate(raw_lines, 1))
    for ln, line in numbered:
        for p in token_problems(line, ledger):
            findings.append(_finding(p["code"], name, ln, p["token"], p["why"]))
        if malformed_tokens(line):
            findings.append(_finding("TOKEN-MALFORMED", name, ln, line, "not a {{N:...}} token form"))
        for b in bare_numbers(line, extra):
            findings.append(_finding("UNGROUNDED", name, ln, b, "bare number: write {{N:nid}} or a hole"))
        for w in spelled_numbers(line, extra):
            findings.append(_finding("SPELLED-NUMBER", name, ln, w,
                                     "write {{N:nid|word}} for a ledger count, else a hole"))
    sents = slice_sentences(numbered)
    for s in sents:
        for f in sentence_findings(s["text"], s["ids"], ledger):
            findings.append(_finding(f["code"], name, s["line"], s["text"], f["why"]))
        if pool is not None:
            for f in pool.marker_findings(s["text"], s["ids"]):
                findings.append(_finding(f["code"], name, s["line"], f["token"], f["why"]))
    holes, problems = hole_check.scan_text(raw_lines, name)
    for p in problems:
        loc = p["loc"]
        ln = int(loc.rsplit(":", 1)[1]) if ":" in loc and loc.rsplit(":", 1)[1].isdigit() else 0
        findings.append(_finding("HOLE-BAD", name, ln, p["text"], p["code"]))
    findings.sort(key=lambda f: (f["line"], f["code"]))
    return findings, len(sents)


class Blind(Exception):
    """Something needed to judge the slice is missing or unreadable."""


def read_stdin() -> str:
    buf = getattr(sys.stdin, "buffer", None)
    return (buf.read().decode("utf-8") if buf is not None else sys.stdin.read())


def load_ledger(path: str | None) -> Ledger:
    if not path:
        raise Blind("no --ledger given")
    p = Path(path)
    if not p.is_file():
        raise Blind(f"ledger not found: {p}")
    try:
        return Ledger(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Blind(f"ledger unreadable ({type(exc).__name__}: {exc})") from exc


def load_allow(path: str | None) -> tuple:
    if not path:
        return ()
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("allow", data.get("bare_number_allow", []))
        if not isinstance(data, list):
            raise ValueError("expected a list of regular expressions")
        return tuple(re.compile(str(x)) for x in data)
    except (OSError, ValueError, re.error) as exc:
        raise Blind(f"allow file unusable: {p}: {type(exc).__name__}: {exc}") from exc


def load_slices(arg: str) -> list[tuple[str, list[str]]]:
    if arg == "-":
        try:
            text = read_stdin()
        except (OSError, UnicodeDecodeError) as exc:
            raise Blind(f"stdin unreadable: {exc}") from exc
        return [("<stdin>", text.splitlines())]
    p = Path(arg)
    try:
        paths = hole_check._expand([arg]) if p.exists() else []
        if not paths:
            raise Blind(f"{arg}: not found")
        return [(str(q), hole_check._read_lines(q)) for q in paths]
    except hole_check.Blind as exc:
        raise Blind(str(exc)) from exc


def load_pool(path: str | None):
    """None (no pool check), an empty pool for `none`, or the pool file; raises Blind."""
    if not path:
        return None
    import dictate_cite  # noqa: PLC0415  (imports this module; loaded only when asked)
    if path.strip().lower() == "none":
        return dictate_cite.Pool.empty()
    try:
        return dictate_cite.load_pool_file(Path(path))
    except dictate_cite.Blind as exc:
        raise Blind(str(exc)) from exc


def run_gate(arg: str, ledger_path: str | None, allow_path: str | None = None,
             pool_path: str | None = None) -> dict:
    """Full gate result; raises Blind."""
    ledger = load_ledger(ledger_path)
    extra = load_allow(allow_path)
    pool = load_pool(pool_path)
    slices = load_slices(arg)
    if not any(ln.strip() for _, lines in slices for ln in lines):
        raise Blind("no text in the input")
    findings: list[dict] = []
    n_sent = 0
    all_holes: list[dict] = []
    for name, lines in slices:
        f, n = scan_lines(lines, name, ledger, extra, pool)
        findings += f
        n_sent += n
        all_holes += hole_check.scan_text(lines, name)[0]
    for p in hole_check._duplicate_ids(all_holes):
        findings.append(_finding("HOLE-BAD", p["loc"], 0, p["text"], p["code"]))
    counts = Counter(f["code"] for f in findings)
    return {"input": arg, "ledger": ledger_path, "files": len(slices), "sentences": n_sent,
            "findings": findings, "counts": dict(counts),
            "result": "FAIL" if findings else "PASS"}


CODES = ("UNGROUNDED", "SPELLED-NUMBER", "TOKEN-UNKNOWN", "TOKEN-SUPERSEDED",
         "TOKEN-NOT-PRINTABLE", "TOKEN-WORD-MISMATCH", "TOKEN-EXPR", "TOKEN-MALFORMED",
         "UNSOURCED", "PRIOR-WORK", "HOLE-BAD", "CITE-UNPOOLED", "CITE-MISMATCH",
         "CITE-UNSTORED", "CITE-UNSUPPORTED")


def _print(res: dict) -> None:
    for f in res["findings"]:
        print(f"{f['code']:<20} {f['loc']}  {f['text']}" + (f"  ({f['why']})" if f["why"] else ""))
    c = res["counts"]
    tally = ", ".join(f"{k} {c[k]}" for k in CODES if c.get(k)) or "none"
    print(f"draft_ground: {len(res['findings'])} finding(s) in {res['files']} file(s), "
          f"{res['sentences']} sentence(s): {tally}")
    print(f"RESULT: {res['result']}")


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
def _mini_ledger(count_value: int = 2) -> Ledger:
    def num(nid, value, unit, status, **kw):
        return {"nid": nid, "value": value, "unit": unit, "status": status, **kw}
    return Ledger({"items": [
        {"id": "I01", "kind": "method", "src": ["T01.S001"], "numbers": [
            num("N01a", count_value, "enzyme", "match")]},
        {"id": "I02", "kind": "method", "src": ["T01.S002"], "numbers": [
            num("N02a", 30, "degC", "spoken")]},
        {"id": "I03", "kind": "observation", "src": ["T01.S005"], "numbers": [
            num("N03a", 78, "%", "rounding"), num("N03b", 60, "%", "conflict"),
            num("N03c", 12.5, "mM", "match"), num("N03d", 24, "h", "match"),
            num("N03e", 5, "", "no-source")]},
        {"id": "I04", "kind": "interpretation", "author_stated": True, "src": ["T01.S009"],
         "numbers": []},
        {"id": "I05", "kind": "interpretation", "author_stated": False, "src": ["T01.S010"],
         "numbers": []},
        {"id": "I06", "kind": "correction", "src": ["T02.S002"], "supersedes": ["I02", "I99"],
         "numbers": [num("N06a", 37, "degC", "match")]},
    ]})


def _run_self_test() -> int:
    import io
    import tempfile
    failed = 0
    n_assert = 0

    def check(name: str, cond: bool) -> None:
        nonlocal failed, n_assert
        n_assert += 1
        print(("PASS " if cond else "FAIL ") + name)
        failed += 0 if cond else 1

    led = _mini_ledger()

    def codes(text: str, ledger: Ledger = led, extra: tuple = ()) -> Counter:
        f, _ = scan_lines(text.splitlines(), "t.md", ledger, extra)
        return Counter(x["code"] for x in f)

    H = "<!-- src: I01,I03 -->\n"
    good = (H + "The yield reached {{N:N03a}} after {{N:N03d}} (Fig. 1a). The titer was "
            "{{N:N03c}}. Reactions were run at {{N:N06a}} with {{N:N01a|two}} enzymes "
            "[[HOLE:method:H1|buffer pH]].\n")
    check("golden-style slice: no finding", not codes(good))
    check("bare 80% -> exactly one UNGROUNDED", codes(H + "The yield was 80%.") == Counter(UNGROUNDED=1))
    check("'seventy-eight percent' -> one SPELLED-NUMBER, no UNGROUNDED",
          codes(H + "The yield was seventy-eight percent.") == Counter({"SPELLED-NUMBER": 1}))
    check("'two enzymes', 'three replicates', 'twofold', 'half of' are SPELLED-NUMBER",
          all(codes(H + t)["SPELLED-NUMBER"] == 1 for t in (
              "It used two enzymes.", "We ran three replicates.", "A twofold gain.",
              "Half of the substrate remained.")))
    check("word token {{N:N01a|two}} with ledger value 2 -> 0",
          not codes(H + "It used {{N:N01a|two}} enzymes."))
    check("word token with ledger value 3 -> one TOKEN-WORD-MISMATCH",
          codes(H + "It used {{N:N01a|two}} enzymes.", _mini_ledger(3)) == Counter({"TOKEN-WORD-MISMATCH": 1}))
    check("word token with a non-number word -> TOKEN-WORD-MISMATCH",
          codes(H + "It used {{N:N01a|many}} enzymes.")["TOKEN-WORD-MISMATCH"] == 1)
    check("token to the superseded 30 degC number -> one TOKEN-SUPERSEDED",
          codes(H + "Run at {{N:N02a}}.") == Counter({"TOKEN-SUPERSEDED": 1}))
    check("token to the conflict 60 -> one TOKEN-NOT-PRINTABLE",
          codes(H + "Yield {{N:N03b}}.") == Counter({"TOKEN-NOT-PRINTABLE": 1}))
    check("token to a no-source number -> TOKEN-NOT-PRINTABLE",
          codes(H + "Count {{N:N03e}}.")["TOKEN-NOT-PRINTABLE"] == 1)
    check("token to an unknown nid -> TOKEN-UNKNOWN", codes(H + "Yield {{N:N77}}.")["TOKEN-UNKNOWN"] == 1)
    check("derived token with live nids and a safe expression -> 0",
          not codes(H + "Rate {{N:= round(mean(N03a, N03c) * 2, 1) | mean of yield and titer}}."))
    check("derived token with an unknown nid -> TOKEN-EXPR",
          codes(H + "Rate {{N:= N03a / N99 | ratio}}.")["TOKEN-EXPR"] == 1)
    check("derived token with a conflict nid -> TOKEN-EXPR",
          codes(H + "Rate {{N:= N03b - N03a | gap}}.")["TOKEN-EXPR"] == 1)
    check("derived token with ** or a call is refused, not evaluated",
          codes(H + "A {{N:= N03a ** 2 | sq}}. B {{N:= open('x') | io}}.")["TOKEN-EXPR"] == 2)
    check("derived token without an explanation -> TOKEN-EXPR",
          codes(H + "Rate {{N:= N03a + N03c}}.")["TOKEN-EXPR"] == 1)
    check("eval_expr: round is half-up and division works",
          eval_expr("round(N03a / 8, 1)", led) == 9.8 and eval_expr("round(2.5)", led) == 3.0)
    check("malformed '{{N:' opener -> TOKEN-MALFORMED", codes(H + "Yield {{N:N03a.")["TOKEN-MALFORMED"] == 1)
    check("previously-reported sentence without marker -> one PRIOR-WORK",
          codes(H + "Similar cascades were previously reported.") == Counter({"PRIOR-WORK": 1}))
    check("prior-work sentence with a cite hole -> 0",
          not codes(H + "Similar cascades were previously reported [[HOLE:cite:H1|earlier cascade]]."))
    check("prior-work sentence with an interp hole or a citation marker -> 0",
          not codes(H + "The drop is due to cofactor loss [[HOLE:interp:H2|why]].")
          and not codes(H + "The drop is due to cofactor loss {Smith, 2020 #55}."))
    check("prior-work wording covered by an author-stated interpretation item -> 0",
          not codes("<!-- src: I04 -->\nThe slowing is due to a limited cofactor supply."))
    check("prior-work wording covered by an inferred interpretation (author_stated false) -> 1",
          codes("<!-- src: I05 -->\nThe slowing is due to a limited cofactor supply.")["PRIOR-WORK"] == 1)
    check("sentence with no header, marker or hole -> UNSOURCED",
          codes("The reaction was fast.") == Counter({"UNSOURCED": 1}))
    check("header id that is not in the ledger does not cover -> UNSOURCED",
          codes("<!-- src: I77 -->\nThe reaction was fast.")["UNSOURCED"] == 1)
    check("sentence with a hole, or a citation marker, is sourced",
          not codes("A cofactor is needed [[HOLE:cite:H1|source]]. It is stable {Doe, 2019 #3}."))
    check("inline paragraph comment covers that paragraph",
          not codes("The reaction was fast. <!-- src: I03 -->"))
    for t in ("(Fig. 1a)", "Figs. 2 and 3", "Fig. 2a-c", "Table S2", "Section 2.3", "Figure 4(b)",
              "EC 1.1.1.47", "1,3-bisphosphoglycerate", "fructose 1,6-bisphosphate", "6-phosphogluconate", "H2O2 and Mg2+",
              "pET-28a and BL21", "NAD(P)H", "OD600", "[12]", "{Smith, 2020 #55}"):
        check(f"allowlist: '{t}' -> 0 bare numbers", not bare_numbers("See " + t + " here."))
    check("a unit compound '2-fold' / '24-h' is not a locant", bare_numbers("a 2-fold gain in 24-h runs") == ["2", "24"])
    check("number words excluded: one of / one-pot / the one / no one",
          not spelled_numbers("One of the one-pot runs, the one that, no one knew."))
    check("number words excluded: first-order / second-generation / third / half-life / zero-order",
          not spelled_numbers("A first-order, second-generation, third step with half-life and zero-order decay."))
    check("number words excluded: three-dimensional, hundreds of",
          not spelled_numbers("A three-dimensional model of hundreds of variants."))
    check("number words flagged: twenty-one, one hundred, one percent, one-fold",
          len(spelled_numbers("twenty-one, one hundred, one percent and one-fold")) == 4)
    check("heading numbering and the header comment are not findings",
          not codes("## 2.1 Methods\n<!-- src: I01 -->\nBoth enzymes were used."))
    check("--allow regex lets a bare number pass", codes(H + "Strain DH5 grew.", led, (re.compile(r"DH5"),)) == Counter()
          and codes(H + "In 1999 it grew.")["UNGROUNDED"] == 1)
    check("malformed hole token -> HOLE-BAD", codes(H + "pH was [[HOLE:method|x]].")["HOLE-BAD"] == 1)
    check("findings carry file:line and the offending text",
          scan_lines(["", "<!-- src: I03 -->", "Yield 80% here."], "s.md", led)[0][0]["loc"] == "s.md:3")

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        (base / "ledger.json").write_text(json.dumps(
            {"items": list(led.items.values())}), encoding="utf-8")
        (base / "ok.md").write_text(good, encoding="utf-8")
        (base / "sec").mkdir()
        (base / "sec" / "p01.md").write_text(good, encoding="utf-8")
        (base / "sec" / "p02.md").write_text(H + "Yield 80%.\n", encoding="utf-8")
        lg = str(base / "ledger.json")

        def rc(*argv) -> int:
            import contextlib
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return main(list(argv))
        check("CLI: clean slice exits 0", rc(str(base / "ok.md"), "--ledger", lg) == 0)
        check("CLI: sections dir with one bad slice exits 1", rc(str(base / "sec"), "--ledger", lg) == 1)
        check("CLI: missing ledger exits 2", rc(str(base / "ok.md"), "--ledger", str(base / "no.json")) == 2)
        check("CLI: missing input exits 2", rc(str(base / "none.md"), "--ledger", lg) == 2)
        (base / "empty.md").write_text("\n", encoding="utf-8")
        check("CLI: empty text exits 2", rc(str(base / "empty.md"), "--ledger", lg) == 2)
        (base / "bad.json").write_text("{not json", encoding="utf-8")
        check("CLI: unreadable ledger exits 2", rc(str(base / "ok.md"), "--ledger", str(base / "bad.json")) == 2)
        outj = base / "out.json"
        rc(str(base / "sec"), "--ledger", lg, "--json", str(outj))
        data = json.loads(outj.read_text(encoding="utf-8"))
        check("CLI: --json holds result and findings", data["result"] == "FAIL"
              and data["counts"] == {"UNGROUNDED": 1})
        global read_stdin
        saved = read_stdin
        try:
            read_stdin = lambda: good  # noqa: E731
            check("CLI: stdin '-' works (exit 0)", rc("-", "--ledger", lg) == 0)
            read_stdin = lambda: H + "Yield 80%.\n"  # noqa: E731
            check("CLI: stdin with a bare number exits 1", rc("-", "--ledger", lg) == 1)
        finally:
            read_stdin = saved
        # the pool gate on citation markers
        import shutil
        fxc = HERE / "tests" / "fixtures" / "dictate_cascade" / "citations"
        shutil.copytree(fxc, base / "citations")
        pool_p = str(base / "citations" / "pool.json")
        (base / "c.md").write_text("<!-- src: I01 -->\nA cofactor is reused "
                                   "{Aster, 2019 #9001}.\n", encoding="utf-8")
        check("CLI: without --pool a marker is not judged (exit 0)",
              rc(str(base / "c.md"), "--ledger", lg) == 0)
        check("CLI --pool: a stored record that supports no item of the slice exits 1",
              rc(str(base / "c.md"), "--ledger", lg, "--pool", pool_p) == 1)
        check("CLI --pool none: any marker is an invented reference (exit 1)",
              rc(str(base / "c.md"), "--ledger", lg, "--pool", "none") == 1)
        (base / "c.md").write_text("<!-- src: I01 -->\nThe reaction ran.\n", encoding="utf-8")
        check("CLI --pool none on a slice with no marker exits 0",
              rc(str(base / "c.md"), "--ledger", lg, "--pool", "none") == 0)
        check("CLI --pool to a missing pool file is BLIND (exit 2)",
              rc(str(base / "c.md"), "--ledger", lg, "--pool", str(base / "nope.json")) == 2)
    print(f"self-test: {'OK' if not failed else str(failed) + ' FAILED'} ({n_assert} assertions)")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("input", nargs="?", help="slice file, sections directory, or - for stdin")
    ap.add_argument("--ledger", help="ledger.json (references/ledger_schema.md)")
    ap.add_argument("--allow", help="allow.json: extra bare-number regexes")
    ap.add_argument("--pool", help="citation pool (dictate_cite.py) every marker must resolve "
                                   "to; 'none' = the run has no pool, so no marker may appear")
    ap.add_argument("--json", help="write the full result to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.input:
        print("BLIND: give a slice file, a sections directory or - (stdin)", file=sys.stderr)
        print("RESULT: BLIND")
        return 2
    try:
        res = run_gate(args.input, args.ledger, args.allow, args.pool)
    except Blind as exc:
        print(f"BLIND: {exc}", file=sys.stderr)
        print("draft_ground: nothing was checked")
        print("RESULT: BLIND")
        return 2
    _print(res)
    if args.json:
        Path(args.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
