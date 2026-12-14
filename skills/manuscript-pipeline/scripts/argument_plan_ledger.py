#!/usr/bin/env python3
"""Argument plan without a manuscript: born from a dictate ledger (dictate mode).

argument_plan.py reads a plan against a docx. In dictate mode the plan has to exist BEFORE
any section is drafted, so there is no docx to read. This module holds the three plan-only
paths; argument_plan.py routes to them and stays the one command line:

    argument_plan.py init  --from-ledger ledger.json --out PLAN [--decisions DECISIONS.md] [--force]
    argument_plan.py check --plan PLAN --ledger ledger.json [--decisions DECISIONS.md]
    argument_plan.py brief --plan PLAN --plan-only [SECTION]

init   writes a plan with `status: provisional`: the four sections of a research paper
       (Results and discussion merged), one claim per display item the author named and one
       per ledger claim item, each with the ledger ids it rests on, the display table, and a
       `pending` list of what only the author can settle (a deferred decision, a priority
       wording, an interpretation the author did not state). Every value is a recommendation.
       With --decisions the pending items are written as `[plan:<category>]` lines of
       DECISIONS.md; other lines are kept.
check  compares the plan with the ledger it came from:
           CLAIM-LEDGER      a claim cites a ledger item that is gone or superseded
           LEDGER-UNPLANNED  a live claim item or display observation no plan claim cites
           DISPLAY-UNPLANNED a display item of the ledger that the plan does not list
           DECISION-MISSING  a pending item that is not in DECISIONS.md (with --decisions)
           PLAN-UNCONFIRMED  only when the plan is NOT provisional
       A provisional plan with no finding exits 0 and prints "decisions pending: N": the
       author confirms once, at the end, and drafting does not wait for it.
brief  what to hold in view for one section, from the plan alone: job, importance, claims
       with ledger ids and display items, pending decisions. No word counts (no text yet).

exit 0 = no finding, 1 = findings, 2 = BLIND (plan or ledger unreadable, no section, no claim
source in the ledger). 2 is never a pass.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import hole_check  # noqa: E402  (placeholder scan; optional)
except ImportError:  # the placeholder refusal of `init <docx>` is then skipped
    hole_check = None


class dp:  # noqa: N801  (priority and display patterns, shared with the dictate packet)
    PRIORITY_RE = re.compile(
        r"\b(?:first|novel|unprecedented|never\s+(?:been|before)|not\s+(?:been\s+)?reported"
        r"|only\s+(?:one|report|study|example)|for the first time|of its kind)\b", re.I)
    DISPLAY_RE = re.compile(r"\b(Fig|Figure|Table|Scheme)s?\.?\s*(S?\d+)", re.I)

PLAN_TAG = "[plan:"
PENDING_STATUS = ("conflict", "no-source")

# (plan id, slug, title, ledger slot prefixes, recommended job)
SECTIONS = [
    ("1", "introduction", "Introduction", ("introduction.",),
     "context, prior work, the gap, what this paper does"),
    ("2", "materials_and_methods", "Experimental section", ("methods.",),
     "what was done and at which settings, enough to repeat it"),
    ("3", "results_and_discussion", "Results and discussion", ("results.", "discussion."),
     "one display item per paragraph: the result, what explains it, what limits it"),
    ("4", "conclusions", "Conclusions", ("conclusions.",),
     "restate what the results established, with the same scope; nothing new"),
]
DECISION_CATEGORY = {"front.journal": "journal", "front.type": "paper type",
                     "front.audience": "audience"}


class Blind(Exception):
    pass


# --------------------------------------------------------------------------- #
# ledger reading
# --------------------------------------------------------------------------- #
def load_ledger(path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise Blind("ledger cannot be read (%s): %s" % (path, e))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise Blind("ledger has no items list (%s)" % path)
    return data


def live_items(ledger: dict) -> list[dict]:
    items = [it for it in ledger["items"] if isinstance(it, dict) and "id" in it]
    dead: set[str] = set()
    for it in items:
        sup = it.get("supersedes") or []
        dead.update([sup] if isinstance(sup, str) else [s for s in sup if isinstance(s, str)])
    return [it for it in items if it["id"] not in dead]


def display_of(item: dict) -> str | None:
    m = dp.DISPLAY_RE.search(str(item.get("display") or ""))
    if not m:
        return None
    kind = {"fig": "Fig.", "figure": "Fig.", "table": "Table", "scheme": "Scheme"}[m.group(1).lower()]
    return "%s %s" % (kind, m.group(2).upper() if m.group(2)[0] in "sS" else m.group(2))


def section_of(item: dict) -> str | None:
    slot = str(item.get("slot") or "")
    for sid, _, _, prefixes, _ in SECTIONS:
        if any(slot.startswith(p) for p in prefixes):
            return sid
    return None


def _statement(item: dict) -> str:
    """The author's sentence, or the item id alone while one of its numbers is unsettled."""
    bad = [n.get("nid", "?") for n in item.get("numbers") or [] if isinstance(n, dict)
           and (n.get("status") in PENDING_STATUS
                or (n.get("status") == "spoken" and item.get("kind") == "observation"))]
    if bad:
        return "(%s: number pending, %s)" % (item["id"], ", ".join(bad))
    return str(item.get("en") or "").strip()


def claim_sources(ledger: dict) -> tuple[dict, list[dict]]:
    """(display label -> observation items, claim items) among the live items."""
    by_display: dict[str, list[dict]] = {}
    claims = []
    for it in live_items(ledger):
        if it.get("kind") == "claim":
            claims.append(it)
        elif it.get("kind") == "observation" and display_of(it):
            by_display.setdefault(display_of(it), []).append(it)
    return by_display, claims


def pending_of(ledger: dict) -> list[dict]:
    out = []
    for it in live_items(ledger):
        en = str(it.get("en") or "").strip()
        if it.get("kind") == "decision":
            cat = DECISION_CATEGORY.get(str(it.get("slot") or ""), "decision")
            out.append({"id": "D-%s" % it["id"], "category": cat, "ledger": [it["id"]],
                        "text": "%s The author left this open; settle the %s." % (en, cat)})
        elif it.get("kind") == "claim" and dp.PRIORITY_RE.search(en):
            out.append({"id": "D-%s" % it["id"], "category": "claim scope", "ledger": [it["id"]],
                        "text": "\"%s\" The novelty check has not run; keep, soften or drop the "
                                "priority wording?" % en})
        elif it.get("kind") == "interpretation" and it.get("author_stated") is not True:
            out.append({"id": "D-%s" % it["id"], "category": "interpretation", "ledger": [it["id"]],
                        "text": "\"%s\" The author did not say this; keep it as an interpretation "
                                "or drop it?" % en})
    return out


# --------------------------------------------------------------------------- #
# init --from-ledger
# --------------------------------------------------------------------------- #
def draft_from_ledger(ledger: dict, ledger_path: str) -> tuple[str, dict]:
    by_display, claim_items = claim_sources(ledger)
    if not by_display and not claim_items:
        raise Blind("the ledger holds no claim item and no observation with a display item: "
                    "nothing to plan from")
    q = json.dumps
    claims, displays = [], []
    for label in sorted(by_display, key=lambda s: (s.split()[0], s)):
        items = by_display[label]
        owner = next((section_of(it) for it in items if section_of(it)), "3")
        cid = "C%d" % (len(claims) + 1)
        claims.append({"id": cid, "text": " ".join(_statement(it) for it in items),
                       "importance": "A", "why": "carried by a display item", "owner": owner,
                       "ledger": [it["id"] for it in items], "display": [label], "priority": False})
        displays.append({"id": label, "owner": owner, "claims": [cid],
                         "shows": "; ".join(sorted({str(it.get("slot") or "") for it in items}))})
    for it in claim_items:
        en = str(it.get("en") or "").strip()
        claims.append({"id": "C%d" % (len(claims) + 1), "text": en, "importance": "B",
                       "why": "stated by the author, no display item", "owner": section_of(it) or "3",
                       "ledger": [it["id"]], "display": [],
                       "priority": bool(dp.PRIORITY_RE.search(en))})
    central = [c for c, it in zip(claims[len(by_display):], claim_items)
               if str(it.get("slot") or "").startswith(("discussion.summary", "conclusions"))
               and not c["priority"]]
    pending = pending_of(ledger)
    L = ["# Argument plan drafted by argument_plan.py init --from-ledger. No manuscript exists yet.",
         "# EVERY value is a recommendation. `status: provisional` lets drafting go on; the author",
         "# confirms once, at the decision turn (add `confirmed: <yymmdd>`, set `status: confirmed`).",
         "# Format and procedure: manuscript-pipeline/references/argument_plan.md",
         "status: provisional", "source: {ledger: %s}" % q(Path(ledger_path).name),
         "central_claim: %s" % q(central[0]["text"] if len(central) == 1 else ""),
         "limits: {}   # total: <body words>, abstract: <words>, display_items: <n>", "", "sections:"]
    for sid, slug, title, _, job in SECTIONS:
        own = [c for c in claims if c["owner"] == sid]
        imp = "A" if any(c["importance"] == "A" for c in own) else "B" if own else "C"
        L.append("  - {id: %s, title: %s, slug: %s, importance: %s,\n     job: %s}"
                 % (q(sid), q(title), slug, imp, q(job)))
    L += ["", "claims:"]
    for c in claims:
        L.append("  - id: %s" % c["id"])
        L.append("    text: %s" % q(c["text"], ensure_ascii=False))
        L.append("    importance: %s   # recommended: %s" % (c["importance"], c["why"]))
        L.append("    owner: %s" % q(c["owner"]))
        L.append("    ledger: [%s]" % ", ".join(c["ledger"]))
        L.append("    display: %s" % (q(c["display"]) if c["display"] else "none"))
        if c["priority"]:
            L.append("    scope: \"\"   # priority wording: decided at the decision turn")
    L += ["", "display:"]
    for d in displays:
        L.append("  - {id: %s, owner: %s, claims: [%s], shows: %s}"
                 % (q(d["id"]), q(d["owner"]), ", ".join(d["claims"]), q(d["shows"])))
    if not displays:
        L[-1] = "display: []"
    L += ["", "pending:"]
    for p in pending:
        L.append("  - {id: %s, category: %s, ledger: [%s],\n     text: %s}"
                 % (p["id"], q(p["category"]), ", ".join(p["ledger"]), q(p["text"], ensure_ascii=False)))
    if not pending:
        L[-1] = "pending: []"
    return "\n".join(L) + "\n", {"claims": len(claims), "display": len(displays),
                                 "pending": pending}


def decision_line(p: dict) -> str:
    return "- %s %s%s] %s" % (p.get("id"), PLAN_TAG, p.get("category", "decision"),
                               re.sub(r"\s+", " ", str(p.get("text") or "")).strip())


def merged_decisions(existing: str | None, pending: list[dict]) -> str:
    kept = [ln for ln in (existing or "# Decisions\n").splitlines() if PLAN_TAG not in ln]
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept + [decision_line(p) for p in pending]) + "\n"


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


def cmd_init(a) -> int:
    if not a.out:
        print("BLIND: init --from-ledger needs --out <plan file>")
        return 2
    out = Path(a.out)
    try:
        ledger = load_ledger(a.from_ledger)
        text, info = draft_from_ledger(ledger, a.from_ledger)
    except Blind as e:
        print("BLIND: %s" % e)
        return 2
    if out.exists() and not a.force:
        print("refused: %s exists (--force to overwrite a plan; confirmed values would be lost)" % out)
        return 1
    _write(out, text)
    print("[ledger] %s\n[plan] %s written as PROVISIONAL: %d sections, %d claims, %d display items"
          % (a.from_ledger, out, len(SECTIONS), info["claims"], info["display"]))
    if getattr(a, "decisions", None):
        dpath = Path(a.decisions)
        new = merged_decisions(_read(dpath), info["pending"])
        if new != _read(dpath):
            _write(dpath, new)
        print("[decisions] %s: %d plan item(s)" % (dpath, len(info["pending"])))
    print("decisions pending: %d" % len(info["pending"]))
    return 0


# --------------------------------------------------------------------------- #
# check --ledger
# --------------------------------------------------------------------------- #
def provisional(plan: dict) -> bool:
    return str(plan.get("status") or "").strip().lower() == "provisional" and not plan.get("confirmed")


def check_plan(plan: dict, ledger: dict, decisions_text: str | None, want_decisions: bool) -> dict:
    F: list[dict] = []

    def add(code, where, msg):
        F.append({"code": code, "where": where, "msg": msg})

    if not plan["sections"]:
        raise Blind("the plan has no section")
    live = {it["id"]: it for it in live_items(ledger)}
    every = {it["id"] for it in ledger["items"] if isinstance(it, dict) and "id" in it}
    cited: set[str] = set()
    for c in plan["claims"]:
        ids = [str(x) for x in (c.get("ledger") or [])]
        cited.update(ids)
        gone = [i for i in ids if i not in every]
        dead = [i for i in ids if i in every and i not in live]
        if gone or dead:
            add("CLAIM-LEDGER", str(c.get("id")),
                "rests on ledger items that are %s" % "; ".join(
                    x for x in ("missing: " + ", ".join(gone) if gone else "",
                                "superseded: " + ", ".join(dead) if dead else "") if x))
    by_display, claim_items = claim_sources(ledger)
    loose = [it["id"] for it in claim_items if it["id"] not in cited] + \
            [it["id"] for items in by_display.values() for it in items if it["id"] not in cited]
    if loose:
        add("LEDGER-UNPLANNED", "ledger", "no plan claim cites: %s (re-run init --from-ledger "
            "--force while the plan is provisional, or add the claim)" % ", ".join(sorted(loose)))
    planned = {str(d.get("id")) for d in plan["display"]}
    for label in sorted(by_display):
        if label not in planned:
            add("DISPLAY-UNPLANNED", label, "named in the ledger, not in the plan's display list")
    pending = [p for p in (plan.get("pending") or []) if isinstance(p, dict)]
    if want_decisions:
        have = decisions_text or ""
        for p in pending:
            if decision_line(p) not in have:
                add("DECISION-MISSING", str(p.get("id")),
                    "pending item is not in DECISIONS.md (init --from-ledger --decisions writes it)")
    todo_s = [str(s.get("id")) for s in plan["sections"] if not (s.get("confirmed") or plan.get("confirmed"))]
    todo_c = [str(c.get("id")) for c in plan["claims"] if not (c.get("confirmed") or plan.get("confirmed"))]
    is_prov = provisional(plan)
    if (todo_s or todo_c) and not is_prov:
        add("PLAN-UNCONFIRMED", "plan", "not confirmed by the author: sections [%s]; claims [%s]"
            % (", ".join(todo_s) or "-", ", ".join(todo_c) or "-"))
    return {"findings": F, "pending": pending, "provisional": is_prov,
            "unconfirmed": len(todo_s) + len(todo_c)}


def cmd_check(a, load_plan) -> int:
    try:
        plan = load_plan(Path(a.plan)) if a.plan else None
    except Exception as e:
        print("BLIND: cannot read the plan %s (%s)" % (a.plan, e))
        return 2
    if plan is None:
        print("BLIND: check --ledger needs --plan <plan file>")
        return 2
    try:
        ledger = load_ledger(a.ledger)
        dtext = _read(Path(a.decisions)) if getattr(a, "decisions", None) else None
        res = check_plan(plan, ledger, dtext, bool(getattr(a, "decisions", None)))
    except Blind as e:
        print("BLIND: %s" % e)
        return 2
    print("[plan] %s (%s)\n[ledger] %s" % (a.plan, plan.get("status") or "draft", a.ledger))
    for f in res["findings"]:
        print("%-18s %s: %s" % (f["code"], f["where"], f["msg"]))
    if res["provisional"]:
        print("decisions pending: %d (%d plan value(s) not yet confirmed by the author; a provisional "
              "plan does not stop drafting)" % (len(res["pending"]), res["unconfirmed"]))
        for p in res["pending"]:
            print("  %s" % decision_line(p)[2:])
    print("\nRESULT: %s (%d finding%s)" % ("FINDINGS" if res["findings"] else "PASS",
                                          len(res["findings"]), "" if len(res["findings"]) == 1 else "s"))
    return 1 if res["findings"] else 0


# --------------------------------------------------------------------------- #
# brief --plan-only
# --------------------------------------------------------------------------- #
def _find_section(plan: dict, name: str) -> dict | None:
    key = name.strip().lower()
    for s in plan["sections"]:
        if key in (str(s.get("id")).lower(), str(s.get("slug") or "").lower(),
                   str(s.get("title") or "").lower()):
            return s
    return None


def cmd_brief(a, load_plan) -> int:
    try:
        plan = load_plan(Path(a.plan)) if a.plan else None
    except Exception as e:
        print("BLIND: cannot read the plan %s (%s)" % (a.plan, e))
        return 2
    if plan is None or not plan["sections"]:
        print("BLIND: brief --plan-only needs --plan <plan file> with sections")
        return 2
    name = a.section or a.docx
    pending = [p for p in (plan.get("pending") or []) if isinstance(p, dict)]
    print("[plan] %s (%s), no manuscript: plan-only brief" % (a.plan, plan.get("status") or "draft"))

    def show_claim(c):
        print("%s [%s] %s" % (c.get("id"), str(c.get("importance") or "B")[:1], c.get("text", "")))
        print("    ledger %s | display %s | scope `%s`"
              % (", ".join(str(x) for x in c.get("ledger") or []) or "-",
                 ", ".join(c["display"]) or ("none" if c["_no_display"] else "-"), c.get("scope") or "-"))
        for p in pending:
            if set(str(x) for x in p.get("ledger") or []) & set(str(x) for x in c.get("ledger") or []):
                print("    pending %s" % decision_line(p)[2:])

    if not name:
        print("central claim: %s\n" % (plan.get("central_claim") or "(not written)"))
        for c in plan["claims"]:
            show_claim(c)
        print("\ndecisions pending: %d" % len(pending))
        return 0
    sec = _find_section(plan, name)
    if sec is None:
        print("BLIND: `%s` is not a section of the plan (ids: %s)"
              % (name, ", ".join(str(s.get("slug") or s.get("id")) for s in plan["sections"])))
        return 2
    print("== %s %s ==" % (sec.get("id"), sec.get("title") or ""))
    print("job: %s" % (sec.get("job") or "(none written)"))
    print("length: no text yet%s | importance %s"
          % (", target %s" % sec["words"] if sec.get("words") else ", no target",
             str(sec.get("importance") or "C")[:1]))
    own = [c for c in plan["claims"] if str(c.get("owner")) == str(sec.get("id"))]
    print("claims owned here: %d" % len(own))
    for c in own:
        show_claim(c)
    for d in plan["display"]:
        if str(d.get("owner")) == str(sec.get("id")):
            print("display %s: %s (claims %s)" % (d.get("id"), d.get("shows") or "-",
                                                  ", ".join(str(x) for x in d.get("claims") or []) or "-"))
    return 0


# --------------------------------------------------------------------------- #
# init <docx>: refuse a placeholder skeleton
# --------------------------------------------------------------------------- #
def placeholder_share(paragraphs: list[str]) -> tuple[int, int]:
    """(paragraphs that hold a hole or a placeholder, paragraphs) of the claim sections."""
    n = 0
    if hole_check is None:
        return 0, len(paragraphs)
    for p in paragraphs:
        holes, bad = hole_check.scan_text([p], "plan-init")
        n += bool(holes or bad)
    return n, len(paragraphs)


def placeholder_refusal(doc) -> str | None:
    """Why `init <docx>` must not read this file, or None when it is a manuscript."""
    tops = doc.tops("body")
    concl = [i for i in tops if re.search(r"conclu", doc.secs[i]["title"], re.I)]
    paras = [p for i in list(doc.tops("abstract")) + concl for p in doc.secs[i]["paras"]]
    n, total = placeholder_share(paras)
    if total and n * 2 >= total:
        return ("%d of %d paragraphs of the Abstract and Conclusions are placeholders: this is a "
                "skeleton, and a plan read from it would turn a placeholder into a claim. Draft the "
                "plan from the ledger: init --from-ledger <ledger.json> --out <plan>" % (n, total))
    return None
