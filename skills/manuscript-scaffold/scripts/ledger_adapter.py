#!/usr/bin/env python3
"""Read a dictate ledger for the scaffold: what the author already said.

The scaffold and the question bank were built for a folder of files. When the author
has dictated (manuscript-pipeline dictate mode), a ledger exists as well
(manuscript-pipeline `references/ledger_schema.md`), and two things follow:

    evidence   a display item the author named ("Fig. 1") is a result unit with the
               author's own statements as its claim, even before any figure file exists
    filled     a question whose slot the dictation already covers is not asked again,
               and that includes an answer of "I do not know" or "later"

Nothing here writes a sentence of its own. A claim cell holds ledger text with its item
id; an item whose number is in conflict with its source, or has no source, is named by
id only, so a disputed value never reaches the skeleton.

Usage (module):  evidence(ledger), filled(ledger), open_settings(ledger, reconcile)
Usage (CLI):     ledger_adapter.py <ledger.json> [--out evidence.json]
Exit: 0 written | 2 the ledger cannot be read (never a pass)
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from labels import float_label  # noqa: E402  (the one owner of label parsing)

PENDING_STATUS = ("conflict", "no-source")

# question id -> (slot prefixes, kinds or None for any). A live item in one of the
# slots fills the question. Slots follow the ledger convention <section>.<topic>.
QUESTION_SLOTS = {
    "S1": (("discussion.summary", "conclusions", "front.claim", "abstract"), ("claim",)),
    "S2": (("introduction.gap",), None),
    "S3": (("front.journal", "front.type"), None),
    "S4": (("results.display",), None),
    "F1": (("front.audience",), None),
    "F2": (("introduction.prior_work",), None),
    "F3": (("discussion.comparison", "results.comparison"), None),
    "F4": (("discussion.limitation", "results.limitation"), None),
    "M2": (("methods.analytical", "methods.analysis"), None),
}


def load(path):
    """The ledger dict, or raise ValueError when it is not a ledger."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("no items list")
    return data


def live_items(ledger):
    """Items that still stand: a correction removes what it supersedes."""
    items = [it for it in ledger.get("items", []) if isinstance(it, dict) and "id" in it]
    dead = set()
    for it in items:
        sup = it.get("supersedes") or []
        dead.update([sup] if isinstance(sup, str) else [s for s in sup if isinstance(s, str)])
    return [it for it in items if it["id"] not in dead]


def _numbers(item):
    return [n for n in item.get("numbers") or [] if isinstance(n, dict)]


def _pending(item):
    """nids that may not be shown yet: disputed, unsourced, or a measurement only said."""
    out = []
    for n in _numbers(item):
        st = n.get("status")
        if st in PENDING_STATUS or (st == "spoken" and item.get("kind") == "observation"):
            out.append(f"{n.get('nid', '?')} {st}")
    return out


def _sources(item):
    out = []
    for n in _numbers(item):
        src = n.get("source")
        if isinstance(src, str) and src.startswith("raw:"):
            path = src[4:].split("#", 1)[0].strip()
            if path and path not in out:
                out.append(path)
    return out


def evidence(ledger):
    """{"claims": [...]} in the shape build_scaffold.py --evidence reads."""
    groups = {}
    for it in live_items(ledger):
        label = float_label(str(it.get("display") or ""))
        if label:
            groups.setdefault(label, []).append(it)
    claims = []
    for label, items in groups.items():
        parts, stated = [], True
        for it in items:
            pend = _pending(it)
            text = str(it.get("en") or "").replace("|", "/").strip()
            if pend:
                parts.append(f"({it['id']}) number pending: {', '.join(pend)}")
            elif text:
                parts.append(f"({it['id']}) {text}")
            stated = stated and it.get("author_stated") is True
        files = [s for it in items for s in _sources(it)]
        first = {"label": label, "inferred": not stated, "items": [it["id"] for it in items]}
        if parts:
            first["claim"] = "author said: " + " · ".join(parts)
        if files:
            first["source"] = files[0]
        claims.append(first)
        claims += [{"label": label, "source": s} for s in dict.fromkeys(files[1:]) if s != files[0]]
    return {"claims": claims}


def filled(ledger):
    """{question id: [item ids]} for the fixed questions the dictation already covers."""
    out = {}
    for it in live_items(ledger):
        slot, kind = str(it.get("slot") or ""), it.get("kind")
        for qid, (prefixes, kinds) in QUESTION_SLOTS.items():
            if kinds and kind not in kinds:
                continue
            if any(slot == p or slot.startswith(p + ".") for p in prefixes):
                out.setdefault(qid, []).append(it["id"])
    return out


def open_settings(ledger, reconcile):
    """Settings the protocol does not record, split into (still to ask, already answered).

    `reconcile` is reconcile.json of the run (manuscript-pipeline dictate_reconcile.py);
    its label items with verdict no-source are the settings. One is answered when a live
    item names it, whatever the answer was.
    """
    labels = [x["label"] for x in (reconcile or {}).get("items", [])
              if isinstance(x, dict) and x.get("verdict") == "no-source" and x.get("label")]
    live = live_items(ledger)
    ask, answered = [], []
    for lab in dict.fromkeys(labels):
        hit = [it["id"] for it in live if lab.lower() in str(it.get("en") or "").lower()]
        (answered if hit else ask).append({"label": lab, "items": hit})
    return ask, answered


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ledger")
    ap.add_argument("--out")
    args = ap.parse_args()
    try:
        ledger = load(args.ledger)
    except (OSError, ValueError) as e:
        print(f"BLIND: ledger cannot be read: {e}")
        return 2
    ev = evidence(ledger)
    text = json.dumps({**ev, "filled": filled(ledger)}, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"evidence -> {args.out}  ({len({c['label'] for c in ev['claims']})} display item(s))")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
