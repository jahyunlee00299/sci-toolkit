#!/usr/bin/env python3
"""Build the drafting packet for ONE section of a dictate run, and check the result.

Dictate mode (references/dictate_design.md): a section is drafted by a fresh
lane that knows nothing of the conversation. Everything the lane may use is decided here,
from the ledger, by rule: which items it writes, which numbers it may print as a token,
which numbers, claims, sources and settings must stay a hole, and which conditions it may
restate. The lane never picks a number out of the whole ledger and never reads the
transcript.

Usage:
    dictate_packet.py <run_dir> --section <slug> [--slots results.,discussion.]
                      [--out packet.md] [--json packet.json]
    dictate_packet.py <run_dir> --section <slug> --check [--json out]
    dictate_packet.py --self-test

Packet (default): the full lane prompt on stdout (or --out). It names the recipe file
and the Korean-to-English rendering rules the lane must read, the slice files it must
write and the gate commands it must run.

--check (after the lane wrote sections/<slug>/pNN.md): findings
    ITEM-UNUSED      an item the packet marked `write` is in no slice header
                     (highlights and cover letter: TOO-FEW-ITEMS instead, see below)
    TOO-FEW-ITEMS    a menu section (highlights, cover letter) uses fewer write items
                     than it must
    HOLE-MISSING     a required hole id is in no slice of the section
    ID-OUTSIDE       a slice header cites an item that is neither a section item nor a
                     listed condition item (or is superseded)
    TOKEN-OUTSIDE    a number token whose item is neither a section item nor a condition
                     item (a derived section reuses only the tokens of its drawn items)
    NO-HEADER        a slice has no `<!-- src: ... -->` header line
    MULTI-PARAGRAPH  a slice holds more than one paragraph (one paragraph per file)
    NO-DISPLAY       a paragraph that uses an item with a display never cites that display
                     (Results-family sections; a derived section may name the display or not)
    HEDGE-DROPPED    a slice rests on an item the author hedged (`write, keep the hedge`
                     or `hedged: true`) and carries no hedge word outside its holes
    STRENGTHENED     a booster (clearly, confirms, demonstrates, proves, establishes, ...)
                     that no item of the slice header states
    HEADING          a `#` heading line in a section that has no subsections, or a heading
                     that is not the first line of its slice, is numbered, ends with a
                     period, carries a priority word or runs past ten words; or later
                     slices open subsections while p01 does not
    SHAPE            the form of a front-matter section: the abstract is one paragraph of at
                     most 250 words; highlights are 3 to 5 slices of one sentence and at
                     most 85 characters each once the tokens are rendered
    CITATION         a citation marker or a cite hole in the abstract or the highlights
    MARKER-MISSING   an item the citation pool closes (`write, with its marker`) whose
                     marker is in no slice that names the item in its src header
    CITE-HOLE-CLOSED a slice still carries the cite hole of an item the pool now closes
The grounding of numbers and sentences is draft_ground.py's job; run both. Whether a marker
is backed by a stored source is draft_ground.py --pool's job (CITE-UNPOOLED, CITE-UNSTORED).

How an item is treated (rule, not judgement):
    observation                       write
    interpretation, author_stated     write, keeping the author's hedge
    interpretation, not author_stated hole `interp`
    claim with priority wording       hole `claim` (first, novel, never before, only, ...)
    claim, other                      write at the stated strength
    cite_wish                         hole `cite` (in the Introduction: every statement
                                      about the field or prior work, gap included), unless
                                      the citation pool closes it: the item's ledger
                                      `cites` names records that are stored and whose quote
                                      for this item is found in the stored text; then
                                      `write, with its marker` ({Author, Year #RecNum}). The
                                      pool is re-read on every build, so a source that is
                                      gone turns the item back into a cite hole
    correction (not superseded)       write: it is the current fact
    method                            write in the Experimental section and in the
                                      Introduction (the aim: what this work did);
                                      note only elsewhere
    answer in the Experimental section  write when every number is printable, else hole
                                      `method` (a setting the author could not give)
    answer / decision elsewhere       note only, no sentence
    any item whose slot ends in `.display`   note only (what a figure shows)
    superseded item                   absent from the packet
Experimental section only: every setting that reconcile.json lists as `no-source` (the
protocol says "not recorded") and that no live item names is a required `method` hole
with the id `M-<label>`.

Derived sections (conclusions, abstract, highlights, cover_letter) have no rawdata of
their own. Their items are DRAWN from the items the other sections ground, by rule:
    introduction.aim items                          write (all four)
    methods.system items                            write (abstract, cover letter)
    results observations with a display and every
    number printable (only importance=main ones
    when any result carries an importance)          write (all four)
    plain claims in discussion. / conclusions.      write (all four)
    priority claims there                           hole `claim` (conclusions, cover letter;
                                                    never in the abstract or the highlights)
    a pending journal decision (front.journal)      hole `decision` (cover letter)
plus any item the ledger files under the section's own slot. They restate only these
items with the same number tokens; the conditions they may restate are the settings of
the Experimental section.

A number is printed as `{{N:nid}}` only when its status is match, rounding or derived.
`conflict` and `no-source` numbers are `num` holes; a `spoken` number is not printed and
not turned into a number word.

Section slugs map to ledger slot prefixes (override with --slots):
    results_and_discussion  results. discussion.      introduction  introduction.
    results                 results.                   materials_and_methods  methods.
    discussion              discussion.                conclusions, abstract, highlights,
                                                       cover_letter  their own slot + drawn

Exit codes (shared 0/1/2 contract):
    0  packet built / check clean
    1  the ledger is malformed for this section (a number with no status, a duplicate
       nid) / the check found something
    2  BLIND: run dir or ledger missing or unreadable, no item for the section, fewer
       than three items to highlight, or (--check) no slice to read. Never a pass.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hole_check  # noqa: E402
import draft_ground as dg  # noqa: E402
import dictate_cite as dc  # noqa: E402

SKILL = HERE.parent
SECTION_SLOTS = {
    "results_and_discussion": ("results.", "discussion."),
    "results": ("results.",),
    "discussion": ("discussion.",),
    "introduction": ("introduction.",),
    "materials_and_methods": ("methods.",),
    "conclusions": ("conclusions.",),
    "abstract": ("abstract.",),
    "highlights": ("highlights.",),
    "cover_letter": ("cover_letter.",),
}
RESULTS_FAMILY = ("results_and_discussion", "results", "discussion")
DERIVED = ("conclusions", "abstract", "highlights", "cover_letter")
# Menu sections pick from their items: at least this many write items must be used.
MENU = {"highlights": 3, "cover_letter": 2}
_RESULTS_RECIPE = "references/dictate_recipe_results.md"
RECIPES = {
    "results_and_discussion": _RESULTS_RECIPE,
    "results": _RESULTS_RECIPE,
    "discussion": _RESULTS_RECIPE,
    "introduction": "references/dictate_recipe_introduction.md",
    "materials_and_methods": "references/dictate_recipe_experimental.md",
    **{s: "references/dictate_recipe_derived.md" for s in DERIVED},
}
RENDERING = "references/dictate_rendering_ko_en.md"
HEADING_SECTIONS = ("materials_and_methods",)
ABSTRACT_MAX_WORDS = 250
HIGHLIGHT_MAX_CHARS = 85
HIGHLIGHT_COUNT = (3, 5)
PRIORITY_RE = re.compile(
    r"\b(?:first|novel|unprecedented|never\s+(?:been|before)|not\s+(?:been\s+)?reported"
    r"|only\s+(?:one|report|study|example)|for the first time|of its kind)\b", re.I)
DISPLAY_RE = re.compile(r"\b(Fig|Figure|Table|Scheme)s?\.?\s*(S?\d+)", re.I)
# The hedge ladder's English end (references/dictate_rendering_ko_en.md): a hedged item
# keeps at least one of these; a booster needs an item that states it.
HEDGE_RE = re.compile(
    r"\b(?:may|might|could|possibly|probably|likely|appears?|appeared|seems?|seemed"
    r"|suggests?|suggested|perhaps|presumably|tentatively|apparently)\b", re.I)
BOOSTER_RE = re.compile(
    r"\b(?:clearly|undoubtedly|certainly|definitely|obviously|conclusively|prove[sdn]?"
    r"|confirm(?:s|ed)?|demonstrat(?:e|es|ed)|establish(?:es|ed)?)\b", re.I)
HEADING_LINE_RE = re.compile(r"^\s*#+\s*(.*?)\s*$")


class Blind(Exception):
    """Something needed to build or check the packet is missing or unreadable."""


# --------------------------------------------------------------------------- #
# model
# --------------------------------------------------------------------------- #
def _clean(text: str) -> str:
    """Text safe inside a hole: no pipe, no closing bracket, single line."""
    return re.sub(r"\s+", " ", str(text).replace("|", ";").replace("]", ")")).strip()


def render_number(n: dict) -> str:
    v = dg.fmt_value(n.get("value")) if dg._is_num(n.get("value")) else str(n.get("value"))
    u = dg.DISPLAY_UNIT.get(n.get("unit", ""), n.get("unit", ""))
    return v + u if u == "%" else (f"{v} {u}" if u else v)


def display_key(display: str) -> tuple:
    m = DISPLAY_RE.search(display or "")
    if not m:
        return (9, 0, display or "")
    order = {"scheme": 0, "fig": 1, "figure": 1, "table": 2}[m.group(1).lower()]
    return (order, int(re.sub(r"\D", "", m.group(2)) or 0), display)


def _nums(item: dict) -> list[dict]:
    return [n for n in item.get("numbers") or [] if isinstance(n, dict) and n.get("nid")]


def _all_printable(item: dict, led: dg.Ledger | None) -> bool:
    return led is not None and all(led.dead_reason(n["nid"]) is None for n in _nums(item))


def treat(item: dict, section: str = "results_and_discussion", led: dg.Ledger | None = None,
          pool: "dc.Pool | None" = None) -> str:
    kind = item.get("kind", "")
    if str(item.get("slot", "")).endswith(".display"):
        return "note"  # says what a figure shows: it drives the plan, it is not a result
    if kind == "observation":
        return "write"
    if kind == "interpretation":
        return "write-hedged" if item.get("author_stated") is True else "hole-interp"
    if kind == "claim":
        return "hole-claim" if PRIORITY_RE.search(item.get("en", "")) else "write"
    if kind == "cite_wish":
        return "write-cited" if pool is not None and pool.effective(item) else "hole-cite"
    if kind == "correction":
        return "write"  # a live correction IS the fact now; the item it replaced is absent
    if kind == "method" and section in ("materials_and_methods", "introduction"):
        return "write"
    if kind == "answer" and section == "materials_and_methods":
        return "write" if _nums(item) and _all_printable(item, led) else "hole-method"
    return "note"


def _slot(item: dict) -> str:
    return str(item.get("slot") or "")


def draw(led: dg.Ledger, section: str) -> list[tuple[dict, str]]:
    """(item, treatment) a derived section takes from the items other sections ground."""
    live = [it for it in led.items.values() if it["id"] not in led.superseded_items]
    obs = [it for it in live if it.get("kind") == "observation"
           and _slot(it).startswith("results.") and not _slot(it).endswith(".display")
           and DISPLAY_RE.search(str(it.get("display") or "")) and _all_printable(it, led)]
    if any(it.get("importance") for it in obs):
        obs = [it for it in obs if it.get("importance") == "main"]
    out = [(it, "write") for it in live if _slot(it).startswith("introduction.aim")
           and it.get("kind") in ("method", "claim", "observation")]
    if section in ("abstract", "cover_letter"):
        out += [(it, "write") for it in live
                if _slot(it).startswith("methods.system") and it.get("kind") == "method"]
    out += [(it, "write") for it in obs]
    for it in live:
        if it.get("kind") == "claim" and _slot(it).startswith(("discussion.", "conclusions.")):
            if not PRIORITY_RE.search(it.get("en", "")):
                out.append((it, "write"))
            elif section in ("conclusions", "cover_letter"):
                out.append((it, "hole-claim"))
    if section == "cover_letter":
        out += [(it, "hole-decision") for it in live
                if it.get("kind") == "decision" and _slot(it) == "front.journal"]
    return out


def setting_id(label: str) -> str:
    return "M-" + (re.sub(r"[^A-Za-z0-9]+", "-", label).strip("-") or "setting")


def build(ledger_data: dict, section: str, slots: tuple, settings: list[str] | None = None,
          pool: "dc.Pool | None" = None) -> dict:
    """The packet as data. Raises Blind / returns problems in packet['problems'].

    `settings` are the labels reconcile.json marks `no-source` (Experimental section only);
    None means the run has no reconcile.json. `pool` is the run's citation pool; None
    = no pool, so every cite_wish stays a cite hole."""
    try:
        led = dg.Ledger(ledger_data)
    except (ValueError, KeyError, TypeError) as exc:
        raise Blind(f"ledger unusable ({type(exc).__name__}: {exc})") from exc
    problems: list[str] = []
    nid_count = Counter(n.get("nid") for it in led.items.values()
                        for n in it.get("numbers") or [] if isinstance(n, dict))
    problems += [f"duplicate nid {nid}" for nid, c in sorted(nid_count.items()) if nid and c > 1]

    def in_section(it: dict) -> bool:
        return any(_slot(it).startswith(p) for p in slots)

    live = [it for it in led.items.values() if it["id"] not in led.superseded_items]
    picked = [(it, treat(it, section, led, pool)) for it in live if in_section(it)]
    if section in DERIVED:
        own = {it["id"] for it, _ in picked}
        picked += [(it, how) for it, how in draw(led, section) if it["id"] not in own]
    picked_ids = {it["id"] for it, _ in picked}

    items, holes, numbers, conditions, citations = [], [], [], [], []
    for it in live:
        if it["id"] in picked_ids:
            continue
        if section in ("introduction", "materials_and_methods"):
            continue  # no restated condition: the aim names no setting, methods own theirs
        if section in DERIVED and not _slot(it).startswith("methods."):
            continue
        for n in _nums(it):
            if led.dead_reason(n["nid"]) is None:
                conditions.append({"nid": n["nid"], "item": it["id"], "renders": render_number(n),
                                   "slot": _slot(it), "en": it.get("en", "")})
    for it, how in picked:
        iid = it["id"]
        hedged = how == "write-hedged" or it.get("hedged") is True
        row = {"id": iid, "kind": it.get("kind", ""), "slot": _slot(it),
               "display": it.get("display", ""), "en": it.get("en", ""),
               "author_stated": it.get("author_stated"), "treat": how, "hedged": hedged}
        items.append(row)
        if how == "write-cited":
            eff = pool.effective(it)
            row["marker"] = eff["marker"]
            citations.append({"item": iid, "marker": eff["marker"], "keys": eff["keys"],
                              "quotes": eff["quotes"], "en": it.get("en", "")})
        label = _clean(it.get("en", "") or iid).rstrip(".")
        if how == "hole-claim":
            holes.append({"id": iid, "kind": "claim", "item": iid,
                          "token": f"[[HOLE:claim:{iid}|{label}: scope and strength are the "
                                   "author's decision; novelty check not run]]"})
        elif how == "hole-cite":
            holes.append({"id": iid, "kind": "cite", "item": iid,
                          "token": f"[[HOLE:cite:{iid}|{label}]]"})
        elif how == "hole-interp":
            holes.append({"id": iid, "kind": "interp", "item": iid,
                          "token": f"[[HOLE:interp:{iid}|{label}: not stated by the author]]"})
        elif how == "hole-method":
            holes.append({"id": iid, "kind": "method", "item": iid,
                          "token": f"[[HOLE:method:{iid}|{label}]]"})
        elif how == "hole-decision":
            holes.append({"id": iid, "kind": "decision", "item": iid,
                          "token": f"[[HOLE:decision:{iid}|{label}; the author decides]]"})
        for n in it.get("numbers") or []:
            nid = n.get("nid") if isinstance(n, dict) else None
            if not nid:
                continue
            st = n.get("status")
            if not st:
                problems.append(f"number {nid} of {iid} has no status")
                continue
            rec = {"nid": nid, "item": iid, "renders": render_number(n), "status": st,
                   "n": n.get("n"), "approx": bool(n.get("approx"))}
            dead = led.dead_reason(nid)
            if dead is None:
                rec["write"] = "{{N:" + nid + "}}"
            elif st in ("conflict", "no-source"):
                src = _clean(n.get("source") or "no source")
                need = (f"author said {render_number(n)}; disagrees with {src}" if st == "conflict"
                        else f"author said {render_number(n)}; no source found")
                rec["write"] = f"[[HOLE:num:{nid}|{label}: {need}]]"
                if how in ("write", "write-hedged"):
                    holes.append({"id": nid, "kind": "num", "item": iid, "token": rec["write"]})
            else:
                rec["write"] = "(not printable: write no number and no number word for it)"
            numbers.append(rec)
    if section == "materials_and_methods":
        for lab in dict.fromkeys(settings or []):
            if any(lab.lower() in str(it.get("en", "")).lower() for it in live):
                continue  # an item names it; that item's own treatment decides
            hid = setting_id(lab)
            holes.append({"id": hid, "kind": "method", "item": None,
                          "token": f"[[HOLE:method:{hid}|{_clean(lab)}: not in the protocol "
                                   "and not stated by the author]]"})
    if not items:
        raise Blind(f"no ledger item with a slot under {', '.join(slots)}"
                    + (" and none to draw from the other sections" if section in DERIVED else ""))
    n_write = sum(1 for r in items if r["treat"] in ("write", "write-hedged"))
    if section == "highlights" and n_write < HIGHLIGHT_COUNT[0]:
        raise Blind(f"only {n_write} item(s) to highlight; highlights need at least "
                    f"{HIGHLIGHT_COUNT[0]}")
    items.sort(key=lambda r: (display_key(r["display"]), r["id"]))
    return {"section": section, "slots": list(slots), "items": items, "numbers": numbers,
            "holes": holes, "conditions": conditions, "problems": problems,
            "citations": citations, "pool": bool(pool is not None and pool.exists),
            "settings_source": None if settings is None else "reconcile.json",
            "derived": section in DERIVED}


# --------------------------------------------------------------------------- #
# the lane prompt
# --------------------------------------------------------------------------- #
def _table(head: list[str], rows: list[list[str]]) -> str:
    def esc(x):
        return str(x).replace("|", "\\|")
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


SHAPES = {
    "results_and_discussion": "One paragraph per display item, in display order; a closing "
                              "paragraph only for items that remain.",
    "introduction": "Context, prior work, gap, then what this work did: usually three or four "
                    "paragraphs. Every statement about the field is a sentence ending in its "
                    "citation marker (when listed under Citation markers) or else in its cite "
                    "hole; the aim is written from the aim item.",
    "materials_and_methods": "One paragraph per subsection. A slice may open with ONE heading "
                             "line `## <subsection title>` (no number; the renderer numbers it); "
                             "if any slice has a heading, p01 has one too.",
    "conclusions": "One or two paragraphs restating what the drawn items say, with their "
                   "tokens; nothing new.",
    "abstract": "ONE slice, one paragraph, at most 250 words: aim, approach, results with "
                "their tokens, the claim. No citation, no hole except those listed.",
    "highlights": "Three to five slices, ONE sentence each, at most 85 characters once the "
                  "tokens are rendered (a token prints as value plus unit). No citation.",
    "cover_letter": "Two to four body paragraphs: what the manuscript reports, its main "
                    "results with tokens, the journal sentence with its decision hole. No "
                    "salutation and no signature: the author adds them.",
}


def prompt(packet: dict, run_dir: Path) -> str:
    sec = packet["section"]
    run = run_dir.resolve().as_posix()
    recipe = (SKILL / RECIPES.get(sec, _RESULTS_RECIPE)).as_posix()
    rendering = (SKILL / RENDERING).as_posix()
    sdir = f"{run}/sections/{sec}"
    how_word = {"write": "write", "write-hedged": "write, keep the hedge",
                "write-cited": "write, with its citation marker",
                "hole-claim": "claim hole", "hole-cite": "cite hole",
                "hole-interp": "interp hole", "hole-method": "method hole",
                "hole-decision": "decision hole", "note": "note only, no sentence"}
    items = _table(["id", "treat", "slot", "display", "what the author said (English rendering)"],
                   [[r["id"], how_word[r["treat"]] + (" (hedged)" if r["hedged"]
                                                     and r["treat"] != "write-hedged" else ""),
                     r["slot"], r["display"] or "-", r["en"]] for r in packet["items"]])
    nums = _table(["nid", "item", "value", "status", "write it as"],
                  [[n["nid"], n["item"], n["renders"] + (" (approx.)" if n["approx"] else "")
                    + (f", n = {n['n']}" if n.get("n") else ""), n["status"], f"`{n['write']}`"]
                   for n in packet["numbers"]]) if packet["numbers"] else "(none)"
    holes = "\n".join(f"- `{h['token']}`" for h in packet["holes"]) or "(none)"
    conds = _table(["nid", "item", "value", "what it is"],
                   [[c["nid"], c["item"], c["renders"], c["en"]] for c in packet["conditions"]]) \
        if packet["conditions"] else "(none)"
    shape = SHAPES.get(sec, SHAPES["results_and_discussion"])
    pool_arg = (f'--pool "{run}/citations/pool.json"' if packet.get("pool") else "--pool none")
    cites = "\n".join(
        f"- `{c['item']}` -> write `{c['marker']}` at the end of the sentence that states "
        f"\"{c['en']}\", before its period. The sentence says no more than this quote:\n"
        + "\n".join(f"  > \"{q['quote']}\" ({q['key']}, {q['loc']})" for q in c["quotes"])
        for c in packet.get("citations") or []) or "(none: every statement about the field is a cite hole)"
    extra = ""
    if packet.get("derived"):
        extra = ("\nThe items below were drawn from the sections that ground them. Restate them "
                 "with the same tokens; add no claim, no number and no source of your own.\n")
    if sec in MENU:
        extra += (f"\nThe items are a menu: use at least {MENU[sec]} of the `write` items; every "
                  "required hole still appears.\n")
    if sec == "materials_and_methods" and packet.get("settings_source") is None:
        extra += ("\n(The run has no reconcile.json, so the settings the protocol leaves open are "
                  "not known here: the required holes come from the ledger only.)\n")
    return f"""You are the drafting lane for one section of a manuscript. Section: `{sec}`.
You start with no other context, and this packet is the whole of what you may use.

## What to do
1. Read the recipe, all of it, before writing: `{recipe}`
   and the Korean-to-English rendering rules it points to: `{rendering}`
2. Write the section as slice files `{sdir}/p01.md`, `p02.md`, ... One paragraph per file.
   Line 1 is `<!-- src: <item ids used, comma separated> -->`; line 2 is the paragraph on
   ONE line. No blank paragraph, no other file. Shape of this section: {shape}
3. Run both gates and fix the slices until each exits 0:
   `"$PY" "{(HERE / 'draft_ground.py').as_posix()}" "{sdir}" --ledger "{run}/ledger.json" {pool_arg}`
   `"$PY" "{(HERE / 'dictate_packet.py').as_posix()}" "{run}" --section {sec} --check`
4. Reply with: the files written, the two exit codes, and one line per item you did not
   use in a sentence, with the reason.

## Hard limits
- Do not open the transcript, any rawdata, any EXPECTED or golden file, or another
  section. Do not edit `ledger.json`. Write only under `{sdir}`.
- No digit and no number word in prose except figure, table and scheme numbers. A value
  is written with the exact token from the tables below; a value with no token is a hole.
- Every hole in "Required holes" appears in the text, copied exactly, once.
- Add no fact, cause, comparison or evaluation that no item states.
- Write no citation marker, author name or year except the markers listed under "Citation
  markers", each exactly as given; a statement with no marker there keeps its cite hole.
{extra}
## Items of this section (in display order)
{items}

## Numbers of these items
{nums}

## Required holes (copy exactly)
{holes}

## Citation markers (from the citation pool: stored source, verbatim quote)
{cites}

## Conditions you may restate (from other sections; add the item id to the src header)
{conds}
"""


# --------------------------------------------------------------------------- #
# check the drafted section against the packet
# --------------------------------------------------------------------------- #
def _token_nids(text: str) -> list[str]:
    out = [nid for nid, _ in dg.nid_tokens(text)]
    for expr, _ in dg.expr_tokens(text):
        out += [m.group(1) for m in dg._NAME_RE.finditer(expr) if not m.group(2)]
    return out


def _heading_problem(title: str) -> str | None:
    if not title:
        return "an empty heading"
    if re.match(r"\d", title):
        return "a numbered heading (the renderer numbers subsections)"
    if title.endswith("."):
        return "a heading that ends with a period"
    if PRIORITY_RE.search(title):
        return "a heading that carries a priority word"
    if len(title.split()) > 10:
        return "a heading of more than ten words"
    return None


def _rendered(raw: list[str], ledger_data: dict | None) -> str:
    """The slice as it will read: tokens resolved, comments and headings dropped."""
    body = [ln for ln in raw if not ln.strip().startswith("#")]
    if ledger_data is None:
        return " ".join(dg.COMMENT_RE.sub("", ln).strip() for ln in body).strip()
    import dictate_judge  # noqa: PLC0415  (the one token resolver)
    return " ".join(x.strip() for x in dictate_judge.render_lines(
        body, dg.Ledger(ledger_data))).strip()


def check(packet: dict, run_dir: Path, ledger_data: dict | None = None) -> list[dict]:
    sec = packet["section"]
    sdir = run_dir / "sections" / sec
    files = sorted(p for p in sdir.glob("p*.md") if re.fullmatch(r"p\d+\.md", p.name)) \
        if sdir.is_dir() else []
    if not files:
        raise Blind(f"no pNN.md slice under {sdir}")
    if ledger_data is None and (run_dir / "ledger.json").is_file():
        try:
            ledger_data = json.loads((run_dir / "ledger.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ledger_data = None
    item_by = {r["id"]: r for r in packet["items"]}
    closed_by = {c["item"]: c["marker"] for c in packet.get("citations") or []}
    marked: set[str] = set()
    cond_items = {c["item"] for c in packet["conditions"]}
    allowed_nids = {n["nid"] for n in packet["numbers"]} | {c["nid"] for c in packet["conditions"]}
    results_like = sec in RESULTS_FAMILY or sec not in SECTION_SLOTS
    findings: list[dict] = []
    used: set[str] = set()
    text_all = ""
    n_text = 0
    headed: list[bool] = []
    for f in files:
        try:
            raw = f.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise Blind(f"{f}: unreadable ({exc})") from exc
        paras = list(dg.slice_paragraphs(list(enumerate(raw, 1))))
        ids = paras[0][1] if paras else []
        body = " ".join(b for parts, _, _ in paras for _, b in parts)
        text_all += "\n" + body
        n_text += bool(body.strip())
        if not ids:
            findings.append({"code": "NO-HEADER", "loc": f.name,
                             "text": "no `<!-- src: ... -->` line of its own"})
        if len(paras) > 1:
            findings.append({"code": "MULTI-PARAGRAPH", "loc": f.name,
                             "text": f"{len(paras)} paragraphs in one slice"})
        # headings: only in a section with subsections, only as the first body line
        body_lines = [ln.strip() for ln in raw if dg.COMMENT_RE.sub("", ln).strip()]
        heads = [i for i, ln in enumerate(body_lines) if ln.startswith("#")]
        headed.append(bool(heads) and heads[0] == 0)
        for i in heads:
            title = HEADING_LINE_RE.match(body_lines[i]).group(1)
            if sec not in HEADING_SECTIONS:
                why = "this section has no subsection headings"
            elif i != 0:
                why = "a heading that is not the first line of its slice"
            else:
                why = _heading_problem(title)
            if why:
                findings.append({"code": "HEADING", "loc": f.name, "text": f"{why}: {title!r}"})
        all_ids = ids + [i for _, _, inl in paras for i in inl]
        for i in all_ids:
            if i in closed_by and closed_by[i] in body:
                marked.add(i)
        for h in hole_check.scan_text([body], f.name)[0]:
            if h.get("dialect") == "canonical" and h["kind"] == "cite" and h["id"] in closed_by:
                findings.append({"code": "CITE-HOLE-CLOSED", "loc": f.name,
                                 "text": f"the cite hole of {h['id']} stays, but the citation "
                                         f"pool closes it: write {closed_by[h['id']]} instead"})
        for i in all_ids:
            if i in item_by or i in cond_items:
                used.add(i)
            else:
                findings.append({"code": "ID-OUTSIDE", "loc": f.name,
                                 "text": f"{i} is not an item of the packet"})
        for nid in dict.fromkeys(_token_nids(body)):
            if nid not in allowed_nids:
                findings.append({"code": "TOKEN-OUTSIDE", "loc": f.name,
                                 "text": f"{{{{N:{nid}}}}} belongs to no item of this packet"})
        if results_like:
            cited = {(m.group(1).lower()[:3], m.group(2)) for m in DISPLAY_RE.finditer(body)}
            for i in all_ids:
                m = DISPLAY_RE.search((item_by.get(i) or {}).get("display", "") or "")
                if m and item_by[i]["treat"] in ("write", "write-hedged") \
                        and (m.group(1).lower()[:3], m.group(2)) not in cited:
                    findings.append({"code": "NO-DISPLAY", "loc": f.name,
                                     "text": f"{i} is shown in {item_by[i]['display']}, which the "
                                             "paragraph never cites"})
        plain = dg.HOLE_ANY_RE.sub(" ", body)
        if any((item_by.get(i) or {}).get("hedged") for i in all_ids) and not HEDGE_RE.search(plain):
            hid = [i for i in all_ids if (item_by.get(i) or {}).get("hedged")]
            findings.append({"code": "HEDGE-DROPPED", "loc": f.name,
                             "text": f"{', '.join(hid)} was hedged by the author; the paragraph "
                                     "states it without a hedge"})
        stated = " ".join(str((item_by.get(i) or {}).get("en", "")) for i in all_ids).lower()
        for m in BOOSTER_RE.finditer(plain):
            if m.group(0).lower()[:5] not in stated:
                findings.append({"code": "STRENGTHENED", "loc": f.name,
                                 "text": f"'{m.group(0)}' is stronger than any item of the slice"})
        if sec in ("abstract", "highlights"):
            if dg.CITE_RE.search(body) or re.search(r"\[\[HOLE:cite:", body):
                findings.append({"code": "CITATION", "loc": f.name,
                                 "text": f"no citation and no cite hole in the {sec}"})
            text = _rendered(raw, ledger_data)
            if sec == "abstract" and len(text.split()) > ABSTRACT_MAX_WORDS:
                findings.append({"code": "SHAPE", "loc": f.name,
                                 "text": f"{len(text.split())} words (at most {ABSTRACT_MAX_WORDS})"})
            if sec == "highlights":
                n_s = len(dg.split_sentences(text)) if text else 0
                if n_s != 1:
                    findings.append({"code": "SHAPE", "loc": f.name,
                                     "text": f"{n_s} sentences (a highlight is one sentence)"})
                if len(text) > HIGHLIGHT_MAX_CHARS:
                    findings.append({"code": "SHAPE", "loc": f.name,
                                     "text": f"{len(text)} characters rendered (at most "
                                             f"{HIGHLIGHT_MAX_CHARS})"})
    if not n_text:
        raise Blind(f"the slices under {sdir} hold no text")
    if sec in HEADING_SECTIONS and any(headed[1:]) and not headed[0]:
        findings.append({"code": "HEADING", "loc": files[0].name,
                         "text": "later slices open subsections, so p01 needs a heading too"})
    if sec == "abstract" and len(files) != 1:
        findings.append({"code": "SHAPE", "loc": sec,
                         "text": f"{len(files)} slices (the abstract is one paragraph)"})
    if sec == "highlights" and not HIGHLIGHT_COUNT[0] <= len(files) <= HIGHLIGHT_COUNT[1]:
        findings.append({"code": "SHAPE", "loc": sec,
                         "text": f"{len(files)} highlights (three to five)"})
    writes = [r for r in packet["items"] if r["treat"] in ("write", "write-hedged", "write-cited")]
    for i, mk in closed_by.items():
        if i not in marked:
            findings.append({"code": "MARKER-MISSING", "loc": sec,
                             "text": f"{i} is closed by the citation pool; {mk} is in no slice "
                                     "that names it in its src header"})
    if sec in MENU:
        n_used = sum(1 for r in writes if r["id"] in used)
        need = min(MENU[sec], len(writes))
        if n_used < need:
            findings.append({"code": "TOO-FEW-ITEMS", "loc": sec,
                             "text": f"{n_used} of the write items used (at least {need})"})
    else:
        for r in writes:
            if r["id"] not in used:
                findings.append({"code": "ITEM-UNUSED", "loc": sec,
                                 "text": f"{r['id']} ({r['en'][:60]}) is in no slice header"})
    found_holes = {(h["kind"], h["id"]) for h in hole_check.scan_text(text_all.splitlines(), "s")[0]
                   if h.get("dialect") == "canonical"}
    for h in packet["holes"]:
        if (h["kind"], h["id"]) not in found_holes:
            findings.append({"code": "HOLE-MISSING", "loc": sec,
                             "text": f"{h['kind']} hole {h['id']} is not in the section"})
    return findings


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def load_run_ledger(run_dir: Path) -> dict:
    if not run_dir.is_dir():
        raise Blind(f"run directory not found: {run_dir}")
    p = run_dir / "ledger.json"
    if not p.is_file():
        raise Blind(f"ledger not found: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"ledger unreadable ({type(exc).__name__}: {exc})") from exc


def load_settings(run_dir: Path) -> list[str] | None:
    """Labels reconcile.json lists as `no-source` settings; None when there is no file."""
    p = run_dir / "reconcile.json"
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"reconcile.json unreadable ({type(exc).__name__}: {exc})") from exc
    rows = data.get("items") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise Blind("reconcile.json has no items list")
    return [str(x["label"]) for x in rows if isinstance(x, dict) and x.get("label")
            and x.get("verdict") == "no-source"]


def resolve_slots(section: str, slots_arg: str | None) -> tuple:
    if slots_arg:
        return tuple(s.strip() for s in slots_arg.split(",") if s.strip())
    if section not in SECTION_SLOTS:
        raise Blind(f"unknown section {section!r}: give --slots (known: "
                    + ", ".join(sorted(SECTION_SLOTS)) + ")")
    return SECTION_SLOTS[section]


def build_for_run(run_dir: Path, section: str, ledger_data: dict | None = None,
                  slots_arg: str | None = None) -> dict:
    """The packet of a section of a run: ledger, settings and slots read as the CLI reads
    them (dictate_gate.py and dictate_state.py call this, so all three agree)."""
    slots = resolve_slots(section, slots_arg)
    data = load_run_ledger(run_dir) if ledger_data is None else ledger_data
    settings = load_settings(run_dir) if section == "materials_and_methods" else None
    try:
        pool = dc.load_run_pool(run_dir)
    except dc.Blind as exc:
        raise Blind(str(exc)) from exc
    return build(data, section, slots, settings, pool)


def draftable(run_dir: Path, ledger_data: dict, section: str) -> bool:
    try:
        return not build_for_run(run_dir, section, ledger_data)["problems"]
    except Blind:
        return False


def _run_self_test() -> int:
    failed = 0

    def ok(name: str, cond: bool) -> None:
        nonlocal failed
        print(("PASS " if cond else "FAIL ") + name)
        failed += 0 if cond else 1

    golden = json.loads((HERE / "tests" / "fixtures" / "dictate_cascade" / "golden" / "ledger.json")
                        .read_text(encoding="utf-8"))
    slots = SECTION_SLOTS["results_and_discussion"]
    pk = build(golden, "results_and_discussion", slots)
    by = {r["id"]: r for r in pk["items"]}
    nums = {n["nid"]: n for n in pk["numbers"]}
    ok("items: results and discussion slots only, methods items absent",
       {"I04", "I05", "I06", "I08", "I09", "I12", "I19"} <= set(by) and "I03" not in by)
    ok("items: the introduction cite_wish is not in this section", "I13" not in by)
    ok("items: display order puts Fig. 1 items before the Fig. 2 item",
       [r["id"] for r in pk["items"]].index("I05") < [r["id"] for r in pk["items"]].index("I04"))
    ok("treat: observation = write, hedged author interpretation = write-hedged",
       by["I05"]["treat"] == "write" and by["I09"]["treat"] == "write-hedged")
    ok("treat: the 'first of its kind' claim is a claim hole, the plain claim is written",
       by["I12"]["treat"] == "hole-claim" and by["I19"]["treat"] == "write")
    ok("treat: an answer about the display count and a 'figure N shows' item are notes",
       by["I23"]["treat"] == "note" and by["I14"]["treat"] == "note")
    ok("numbers: a rounding number gets a token", nums["N05b"]["write"] == "{{N:N05b}}")
    ok("numbers: the conflicting 60% is a num hole naming both sides",
       nums["N06b"]["write"].startswith("[[HOLE:num:N06b|") and "60%" in nums["N06b"]["write"]
       and "fig1_yield.csv" in nums["N06b"]["write"])
    ok("numbers: a spoken count is not printable and is no hole",
       "not printable" in nums["N23a"]["write"]
       and ("num", "N23a") not in {(h["kind"], h["id"]) for h in pk["holes"]})
    ok("holes: required = the conflict and the novelty claim",
       {(h["kind"], h["id"]) for h in pk["holes"]} == {("num", "N06b"), ("claim", "I12")})
    ok("holes: every required token is a well-formed hole",
       all(not hole_check.scan_text([h["token"]], "t")[1] for h in pk["holes"]))
    cn = {c["nid"] for c in pk["conditions"]}
    ok("conditions: the corrected 37 degC is offered, the superseded 30 degC is not",
       "N21a" in cn and "N02a" not in cn and "N21b" not in cn)
    with tempfile.TemporaryDirectory() as td:
        run = Path(td)
        (run / "ledger.json").write_text(json.dumps(golden, ensure_ascii=False), encoding="utf-8")
        text = prompt(pk, run)
        ok("prompt: names the recipe, the rendering rules, both gates and every required hole",
           "dictate_recipe_results.md" in text and "dictate_rendering_ko_en.md" in text
           and "draft_ground.py" in text and "--check" in text
           and all(h["token"] in text for h in pk["holes"]))
        ok("prompt: every recipe file it can name exists",
           all((SKILL / p).is_file() for p in set(RECIPES.values()) | {RENDERING}))
        ok("prompt: carries no value of the superseded number as a token",
           "{{N:N02a}}" not in text)
        sdir = run / "sections" / "results_and_discussion"
        sdir.mkdir(parents=True)

        def write(name: str, text: str, d: Path = sdir) -> None:
            d.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text, encoding="utf-8")

        try:
            check(pk, run)
            ok("check: an empty section is BLIND", False)
        except Blind:
            ok("check: an empty section is BLIND", True)
        hole_n = nums["N06b"]["write"]
        hole_c = next(h["token"] for h in pk["holes"] if h["kind"] == "claim")
        write("p01.md", "<!-- src: I05,I06,I08 -->\nThe yield reached {{N:N05b}} after {{N:N05a}} "
              f"(Fig. 1). At {{{{N:N06a}}}} the yield was {hole_n}. The reaction was fast at "
              "first and slowed later.\n")
        write("p02.md", "<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n")
        write("p03.md", "<!-- src: I09,I12,I19 -->\nThe slowing may reflect a limited cofactor "
              f"supply. Both steps ran together in one pot {hole_c}.\n")
        f = check(pk, run)
        ok("check: a complete section is clean" + (f" ({f})" if f else ""), f == [])
        ok("check: the good section also passes draft_ground",
           dg.run_gate(str(sdir), str(run / "ledger.json"))["result"] == "PASS")
        write("p02.md", "<!-- src: I04 -->\nThe titer was {{N:N04a}}.\n")
        ok("check: NO-DISPLAY when the paragraph drops Fig. 2",
           [x["code"] for x in check(pk, run)] == ["NO-DISPLAY"])
        (sdir / "p02.md").unlink()
        ok("check: ITEM-UNUSED when the titer paragraph is deleted",
           any(x["code"] == "ITEM-UNUSED" and "I04" in x["text"] for x in check(pk, run)))
        write("p02.md", "<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n")
        write("p03.md", "<!-- src: I09,I12,I19 -->\nThe slowing may reflect a limited cofactor "
              "supply. Both steps ran together in one pot.\n")
        ok("check: HOLE-MISSING when the claim hole is dropped",
           any(x["code"] == "HOLE-MISSING" and "I12" in x["text"] for x in check(pk, run)))
        write("p03.md", "<!-- src: I09,I12,I19,I02 -->\nThe slowing may reflect a limited "
              f"cofactor supply. Both steps ran together in one pot {hole_c}.\n")
        ok("check: ID-OUTSIDE on a superseded item in the header",
           any(x["code"] == "ID-OUTSIDE" and "I02" in x["text"] for x in check(pk, run)))
        write("p03.md", "The slowing may reflect a limited cofactor supply.\n\n"
              f"Both steps ran together in one pot {hole_c}.\n")
        codes = {x["code"] for x in check(pk, run)}
        ok("check: NO-HEADER and MULTI-PARAGRAPH", {"NO-HEADER", "MULTI-PARAGRAPH"} <= codes)
        # the hedge ladder's mechanical end
        write("p03.md", "<!-- src: I09,I12,I19 -->\nThe slowing reflects a limited cofactor "
              f"supply. Both steps ran together in one pot {hole_c}.\n")
        ok("check: HEDGE-DROPPED when 'may reflect' becomes 'reflects'",
           [x["code"] for x in check(pk, run)] == ["HEDGE-DROPPED"])
        write("p03.md", "<!-- src: I09,I12,I19 -->\nThe slowing may reflect a limited cofactor "
              f"supply. Both steps clearly ran together in one pot {hole_c}.\n")
        ok("check: STRENGTHENED on a booster no item states",
           [x["code"] for x in check(pk, run)] == ["STRENGTHENED"])
        write("p03.md", "<!-- src: I09,I12,I19 -->\nThe slowing may reflect a limited cofactor "
              f"supply. Both steps ran together in one pot {hole_c}.\n")
        write("p02.md", "## Titer\n<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n")
        ok("check: HEADING in a section without subsections",
           [x["code"] for x in check(pk, run)] == ["HEADING"])
        write("p02.md", "<!-- src: I04 -->\nThe titer was {{N:N04a}} (Fig. 2).\n")

    # ---- the other sections, on the golden ledger ----
    settings = ["buffer pH", "NADH concentration"]
    mm = build(golden, "materials_and_methods", SECTION_SLOTS["materials_and_methods"], settings)
    mby = {r["id"]: r for r in mm["items"]}
    ok("methods: method items are written, the live correction too, the superseded 30 degC absent",
       mby["I03"]["treat"] == "write" and mby["I21"]["treat"] == "write" and "I02" not in mby)
    ok("methods: 'NADH concentration: does not know' is a method hole under its item id",
       mby["I20"]["treat"] == "hole-method"
       and ("method", "I20") in {(h["kind"], h["id"]) for h in mm["holes"]})
    ok("methods: a protocol gap nobody named is a method hole; a named one is not doubled",
       {(h["kind"], h["id"]) for h in mm["holes"]} == {("method", "I20"), ("method", "M-buffer-pH")})
    ok("methods: no restated condition (results never feed the methods)", mm["conditions"] == [])
    ok("methods: without reconcile.json the prompt says the protocol gaps are unknown",
       "no reconcile.json" in prompt(build(golden, "materials_and_methods",
                                           SECTION_SLOTS["materials_and_methods"]), Path(".")))
    intro = build(golden, "introduction", SECTION_SLOTS["introduction"])
    iby = {r["id"]: r for r in intro["items"]}
    ok("introduction: context, prior work and gap are cite holes, the aim is written",
       [iby[i]["treat"] for i in ("I13", "I24", "I25", "I26")] == ["hole-cite"] * 4
       and iby["I27"]["treat"] == "write" and intro["conditions"] == [])
    ok("introduction: the gap the author hedged is marked hedged", iby["I26"]["hedged"] is True)
    con = build(golden, "conclusions", SECTION_SLOTS["conclusions"])
    cby = {r["id"]: r["treat"] for r in con["items"]}
    ok("conclusions: drawn = aim, the two results with printable numbers, the plain claim",
       cby == {"I27": "write", "I04": "write", "I05": "write", "I19": "write", "I12": "hole-claim"})
    ok("conclusions: the 6 h result with a conflict is not drawn; numbers are the same tokens",
       "I06" not in cby and {n["nid"] for n in con["numbers"] if n["write"].startswith("{{")}
       == {"N04a", "N05a", "N05b"})
    ok("conclusions: conditions are the Experimental settings only",
       {c["nid"] for c in con["conditions"]} == {"N03a", "N07a", "N21a"})
    ab = build(golden, "abstract", SECTION_SLOTS["abstract"])
    ok("abstract: adds the system, never the priority claim, no hole",
       {r["id"] for r in ab["items"]} == {"I27", "I01", "I04", "I05", "I19"} and ab["holes"] == [])
    hl = build(golden, "highlights", SECTION_SLOTS["highlights"])
    ok("highlights: a menu of four with no hole", len(hl["items"]) == 4 and hl["holes"] == [])
    cl = build(golden, "cover_letter", SECTION_SLOTS["cover_letter"])
    ok("cover letter: the pending journal is a decision hole, the novelty a claim hole",
       {(h["kind"], h["id"]) for h in cl["holes"]} == {("decision", "I22"), ("claim", "I12")})
    ok("derived: the claim hole token is the same text in every section that carries it",
       next(h["token"] for h in con["holes"]) == next(h["token"] for h in pk["holes"]
                                                      if h["id"] == "I12"))
    few = {"items": [it for it in golden["items"] if it["id"] in ("I04", "I05")]}
    try:
        build(few, "highlights", SECTION_SLOTS["highlights"])
        ok("highlights: fewer than three items is BLIND", False)
    except Blind:
        ok("highlights: fewer than three items is BLIND", True)

    with tempfile.TemporaryDirectory() as td:
        run = Path(td)
        (run / "ledger.json").write_text(json.dumps(golden, ensure_ascii=False), encoding="utf-8")
        mdir = run / "sections" / "materials_and_methods"
        ht = {h["id"]: h["token"] for h in mm["holes"]}

        def mwrite(name, text):
            mdir.mkdir(parents=True, exist_ok=True)
            (mdir / name).write_text(text, encoding="utf-8")
        mwrite("p01.md", "<!-- src: I01,I11,I16,I15,I17,I18,I10 -->\n## Enzymes and reaction\n"
               "A dehydrogenase and an NADH-regenerating enzyme were expressed in E. coli, "
               "purified and used at equal amounts. Reactions were run in a phosphate buffer "
               f"(pH {ht['M-buffer-pH']}) with glucose as the substrate of the regeneration "
               "enzyme, mixed by shaking, and the substrate was added in one portion.\n")
        mwrite("p02.md", "<!-- src: I21,I03,I07,I20 -->\n## Conditions\nReactions were run at "
               "{{N:N21a}} for {{N:N03a}} with NADH at " + ht["I20"] + ". Experiments were "
               "repeated {{N:N07a}} times.\n")
        f = check(mm, run)
        ok("methods check: a complete section with subsection headings is clean"
           + (f" ({f})" if f else ""), f == [])
        mwrite("p02.md", "<!-- src: I21,I03,I07,I20 -->\nReactions were run at {{N:N21a}} for "
               "{{N:N03a}} with NADH at " + ht["I20"] + ". Experiments were repeated "
               "{{N:N07a}} times.\n## Statistics\n")
        ok("methods check: a heading after the text is a HEADING finding",
           {x["code"] for x in check(mm, run)} == {"HEADING"})
        mwrite("p02.md", "## 2.2 Conditions\n<!-- src: I21,I03,I07,I20 -->\nReactions were run "
               "at {{N:N21a}} for {{N:N03a}} with NADH at " + ht["I20"] + ".\n")
        ok("methods check: a numbered heading is a HEADING finding",
           [x["code"] for x in check(mm, run)] == ["HEADING"])
        mwrite("p02.md", "## Conditions\n<!-- src: I21,I03,I07,I20 -->\nReactions were run at "
               "{{N:N21a}} for {{N:N03a}} with NADH at " + ht["I20"] + ". The titer was "
               "{{N:N04a}}. Experiments were repeated {{N:N07a}} times.\n")
        ok("methods check: a result token in the methods is TOKEN-OUTSIDE",
           [x["code"] for x in check(mm, run)] == ["TOKEN-OUTSIDE"])
        hdir = run / "sections" / "highlights"
        hdir.mkdir(parents=True)
        (hdir / "p01.md").write_text("<!-- src: I05 -->\nThe yield reached {{N:N05b}} after "
                                     "{{N:N05a}}.\n", encoding="utf-8")
        (hdir / "p02.md").write_text("<!-- src: I04 -->\nThe titer was {{N:N04a}}.\n",
                                     encoding="utf-8")
        codes = [x["code"] for x in check(hl, run)]
        ok("highlights check: two highlights are SHAPE and TOO-FEW-ITEMS",
           sorted(codes) == ["SHAPE", "TOO-FEW-ITEMS"])
        (hdir / "p03.md").write_text("<!-- src: I19,I27 -->\nBoth reactions ran together in the "
                                     "same vessel, and the yield and the titer of the product "
                                     "were both measured at the end.\n", encoding="utf-8")
        ok("highlights check: a highlight longer than 85 characters is SHAPE",
           [x["code"] for x in check(hl, run)] == ["SHAPE"])
        adir = run / "sections" / "abstract"
        adir.mkdir(parents=True)
        (adir / "p01.md").write_text("<!-- src: I27,I01,I04,I05,I19 -->\nA cascade [[HOLE:cite:"
                                     "X1|background]] gave {{N:N05b}} and {{N:N04a}}. Both steps "
                                     "ran in one pot.\n", encoding="utf-8")
        ok("abstract check: a cite hole in the abstract is CITATION",
           [x["code"] for x in check(ab, run)] == ["CITATION"])
    # ---- the citation pool closes a cite hole; an absent source reopens it ----
    import shutil
    with tempfile.TemporaryDirectory() as td:
        run = Path(td)
        shutil.copytree(HERE / "tests" / "fixtures" / "dictate_cascade" / "citations",
                        run / "citations")
        (run / "ledger.json").write_text(json.dumps(golden, ensure_ascii=False), encoding="utf-8")
        pk0 = build_for_run(run, "introduction")
        ok("a pool record alone closes nothing (no ledger cites): I25 stays a cite hole",
           {r["id"]: r["treat"] for r in pk0["items"]}["I25"] == "hole-cite"
           and pk0["citations"] == [])
        cited = json.loads(json.dumps(golden))
        next(i for i in cited["items"] if i["id"] == "I25")["cites"] = ["R1"]
        next(i for i in cited["items"] if i["id"] == "I24")["cites"] = ["R2"]
        (run / "ledger.json").write_text(json.dumps(cited, ensure_ascii=False), encoding="utf-8")
        pk1 = build_for_run(run, "introduction")
        t1 = {r["id"]: r["treat"] for r in pk1["items"]}
        ok("ledger cites R1 + stored source + quote -> I25 write-cited with its marker",
           t1["I25"] == "write-cited" and pk1["citations"][0]["marker"] == "{Aster, 2019 #9001}"
           and ("cite", "I25") not in {(h["kind"], h["id"]) for h in pk1["holes"]})
        ok("ledger cites a candidate with no stored source (R2) -> I24 stays a cite hole",
           t1["I24"] == "hole-cite")
        text = prompt(pk1, run)
        ok("the prompt hands the marker, the quote with its location and the pool gate",
           "{Aster, 2019 #9001}" in text and "(R1, p. 2)" in text
           and '--pool "' in text and "citations/pool.json" in text)
        idir = run / "sections" / "introduction"
        idir.mkdir(parents=True)
        h = {x["id"]: x["token"] for x in pk1["holes"]}
        p01 = ("<!-- src: I24,I25,I13 -->\nCofactors are costly to add fresh {hole24}. A "
               "regenerating enzyme is commonly coupled so that the cofactor is reused{mark}. A "
               "similar study exists {hole13}.\n")
        (idir / "p02.md").write_text("<!-- src: I26,I27 -->\nHowever, few studies appear to have "
                                     "run both reactions together " + h["I26"] + ". In this work, "
                                     "both reactions were run together.\n", encoding="utf-8")
        (idir / "p01.md").write_text(p01.format(hole24=h["I24"], hole13=h["I13"],
                                                mark=" [[HOLE:cite:I25|old]]"), encoding="utf-8")
        ok("citation check: the old cite hole kept -> CITE-HOLE-CLOSED and MARKER-MISSING",
           sorted(x["code"] for x in check(pk1, run)) == ["CITE-HOLE-CLOSED", "MARKER-MISSING"])
        (idir / "p01.md").write_text(p01.format(hole24=h["I24"], hole13=h["I13"],
                                                mark=" {Aster, 2019 #9001}"), encoding="utf-8")
        f = check(pk1, run)
        ok("citation check: the marker in place of the hole -> clean" + (f" ({f})" if f else ""), f == [])
        ok("the same section passes draft_ground --pool",
           dg.run_gate(str(idir), str(run / "ledger.json"), None,
                       str(run / "citations" / "pool.json"))["result"] == "PASS")
        src = run / "citations" / "sources" / "R1_aster_2019.txt"
        src.rename(run / "gone.txt")
        pk2 = build_for_run(run, "introduction")
        ok("stored source removed -> I25 is a cite hole again on the next build",
           {r["id"]: r["treat"] for r in pk2["items"]}["I25"] == "hole-cite"
           and ("cite", "I25") in {(x["kind"], x["id"]) for x in pk2["holes"]})
        ok("and the section that carries the marker misses the reopened hole",
           any(x["code"] == "HOLE-MISSING" and "I25" in x["text"] for x in check(pk2, run)))
        ok("draft_ground --pool now fails the marker (CITE-UNSTORED)",
           dg.run_gate(str(idir), str(run / "ledger.json"), None,
                       str(run / "citations" / "pool.json"))["counts"].get("CITE-UNSTORED") == 1)
        (run / "citations" / "pool.json").write_text("{bad", encoding="utf-8")
        try:
            build_for_run(run, "introduction")
            ok("an unreadable pool is BLIND for the packet", False)
        except Blind:
            ok("an unreadable pool is BLIND for the packet", True)
    try:
        build(golden, "outlook", ("outlook.",))
        ok("build: a section with no item is BLIND", False)
    except Blind:
        ok("build: a section with no item is BLIND", True)
    bad = json.loads(json.dumps(golden))
    next(i for i in bad["items"] if i["id"] == "I04")["numbers"][0].pop("status")
    ok("build: a section number with no status is a problem (exit 1)",
       any("N04a" in p for p in build(bad, "results_and_discussion", slots)["problems"]))
    try:
        build({"nope": 1}, "results", ("results.",))
        ok("build: a ledger with no items list is BLIND", False)
    except Blind:
        ok("build: a ledger with no items list is BLIND", True)
    with tempfile.TemporaryDirectory() as td:
        ok("cli: missing ledger exits 2", main([td, "--section", "results"]) == 2)
        ok("cli: unknown section without --slots exits 2",
           main([td, "--section", "nonsense"]) == 2)
        (Path(td) / "ledger.json").write_text(json.dumps(golden), encoding="utf-8")
        (Path(td) / "reconcile.json").write_text("{broken", encoding="utf-8")
        ok("cli: an unreadable reconcile.json is BLIND for the methods packet",
           main([td, "--section", "materials_and_methods"]) == 2)
    print(f"self-test: {'OK' if not failed else str(failed) + ' FAILED'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir", nargs="?", help="run directory of a dictate run")
    ap.add_argument("--section", help="section slug, e.g. results_and_discussion")
    ap.add_argument("--slots", help="comma-separated ledger slot prefixes (overrides the map)")
    ap.add_argument("--check", action="store_true", help="check the drafted slices")
    ap.add_argument("--out", help="write the lane prompt to this path")
    ap.add_argument("--json", help="write the packet (or the check result) to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    try:
        if not args.run_dir or not args.section:
            raise Blind("give <run_dir> and --section <slug>")
        run_dir = Path(args.run_dir)
        packet = build_for_run(run_dir, args.section, slots_arg=args.slots)
        if packet["problems"]:
            for p in packet["problems"]:
                print(f"LEDGER  {p}")
            print("RESULT: FAIL (the ledger cannot drive this section)")
            return 1
        if args.check:
            findings = check(packet, run_dir)
            for f in findings:
                print(f"{f['code']:<16} {f['loc']}: {f['text']}")
            print(f"dictate_packet --check: {args.section}: {len(findings)} finding(s)")
            print("RESULT: " + ("FAIL" if findings else "PASS"))
            if args.json:
                Path(args.json).write_text(json.dumps(
                    {"section": args.section, "findings": findings}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
            return 1 if findings else 0
    except Blind as exc:
        print(f"BLIND: {exc}", file=sys.stderr)
        print("RESULT: BLIND (nothing was built or checked)")
        return 2
    text = prompt(packet, run_dir)
    if args.json:
        Path(args.json).write_text(json.dumps(packet, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"packet: {args.section}: {len(packet['items'])} item(s), "
              f"{len(packet['numbers'])} number(s), {len(packet['holes'])} required hole(s), "
              f"{len(packet['conditions'])} condition(s) -> {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
