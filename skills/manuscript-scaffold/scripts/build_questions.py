#!/usr/bin/env python3
"""Stage 3: generate the question bank from what the scaffold could NOT resolve.

Design rule: a question is emitted only when its answer changes the scaffold.
"Tell me about your research" is not a question — it is a prompt for an essay.
Every question here names the slot it fills and what happens to the document
once answered.

Questions are ordered by leverage: scope questions first (they invalidate
downstream structure if answered late), then per-result claims, then framing.

Usage:
    python build_questions.py --inventory inv.json --scaffold scaffold.md
                              --out questions.md [--json questions.json]
                              [--ledger ledger.json [--reconcile reconcile.json]]

With --ledger (a dictate run) the bank is speech-aware: a fixed question whose slot the
dictation already covers is listed as answered and not asked again ("I do not know" and
"later" count as answers), and the generic methods question M1 is replaced by one
question per setting the protocol does not record (reconcile.json, default: next to the
ledger). Without --ledger the bank is unchanged.
"""
import argparse
import json
import os
import re

# (id, tier, question, why_it_matters, fills)
SCOPE_QUESTIONS = [
    ("S1", "scope",
     "State the claim of this paper in one sentence: \"We achieved Y by doing X.\"",
     "This one sentence decides the this-work move of the Introduction and the Conclusions "
     "at the same time. If it is empty, the other sections have an order but no argument.",
     "1. Introduction (this_work) · 4. Conclusions"),
    ("S2", "scope",
     "What could not be done before this work? Where do existing methods fail?",
     "Raw material of the gap move. The gap is the densest move of an Introduction and "
     "the one beginners write thinnest.",
     "1. Introduction (gap)"),
    ("S3", "scope",
     "Target journal or paper type? (research / review / thesis chapter, journal name)",
     "Section numbering, word limit and whether Results and Discussion are merged depend "
     "on this.",
     "whole skeleton"),
    ("S4", "scope",
     "Is the final number and order of figures and tables decided? If not, which few are certain?",
     "Result unit = one figure = one claim. Once the count is fixed, so is the number of "
     "sub-headings in section 3.",
     "3. Results and discussion"),
]

FRAMING_QUESTIONS = [
    ("F1", "framing",
     "Is the reader in this field or in an adjacent one?",
     "Sets the length of the context move: adjacent readers need more background, "
     "same-field readers go straight to the gap.",
     "1. Introduction (context)"),
    ("F2", "framing",
     "Which three earlier papers are closest to this work? (Answer \"unknown\" if none.)",
     "Backbone of the prior_work move and the control the gap is set against. "
     "\"Unknown\" routes the slot to a literature search first.",
     "1. Introduction (prior_work)"),
    ("F3", "framing",
     "Is there a metric that can be compared numerically with earlier work "
     "(yield, titer, conversion, cost)?",
     "Comparison sentences in Results and the significance claim in Conclusions hang on "
     "this number. Without one, the claim must be written down to a qualitative one.",
     "3. Results and discussion · 4. Conclusions"),
    ("F4", "framing",
     "Which limitations of this study are already known to you?",
     "Discussion is merged into Results, so each limitation sits beside its result unit. "
     "Collecting them at the end defeats the merged form.",
     "3. Results and discussion (limitation)"),
]

METHOD_QUESTIONS = [
    ("M1", "method",
     "Which conditions needed for reproduction are not documented yet? "
     "(strain, plasmid, buffer, temperature, time)",
     "Fills the empty slots of the Experimental section directly.",
     "2. Experimental section"),
    ("M2", "method",
     "Are the analytical conditions (chromatography, spectroscopy) final?",
     "Analytical methods is the last subsection of Methods; statistics follow it.",
     "2.x Analytical methods"),
]


def parse_open_units(scaffold_path):
    """Pull the result units the scaffold left OPEN."""
    units = []
    if not os.path.exists(scaffold_path):
        return units
    with open(scaffold_path, encoding="utf-8") as f:
        for line in f:
            if not line.startswith("| 3."):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 5 and "[?]" in cells[4]:
                units.append({"num": cells[0], "label": cells[1], "evidence": cells[2]})
    return units


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--scaffold", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", dest="js")
    ap.add_argument("--ledger")
    ap.add_argument("--reconcile")
    args = ap.parse_args()

    answered, ask_settings, known_settings, n_display = {}, [], [], 0
    if args.ledger:
        import sys
        import ledger_adapter
        try:
            ledger = ledger_adapter.load(args.ledger)
        except (OSError, ValueError) as e:
            print(f"BLIND: ledger cannot be read: {e}")
            sys.exit(2)
        answered = ledger_adapter.filled(ledger)
        n_display = len({c["label"] for c in ledger_adapter.evidence(ledger)["claims"]})
        rp = args.reconcile or os.path.join(os.path.dirname(os.path.abspath(args.ledger)),
                                            "reconcile.json")
        reconcile = None
        if os.path.exists(rp):
            try:
                reconcile = json.load(open(rp, encoding="utf-8"))
            except ValueError as e:
                print(f"BLIND: reconcile.json cannot be read: {e}")
                sys.exit(2)
        elif args.reconcile:
            print(f"BLIND: reconcile file not found: {rp}")
            sys.exit(2)
        ask_settings, known_settings = ledger_adapter.open_settings(ledger, reconcile)
        if reconcile is not None and not ask_settings:
            answered.setdefault("M1", [i for s in known_settings for i in s["items"]])
    skipped = []

    def fixed(bank):
        for qid, tier, q, why, fills in bank:
            if qid in answered:
                skipped.append({"id": qid, "question": q, "items": answered[qid]})
                continue
            if qid == "M1" and ask_settings:
                for k, s in enumerate(ask_settings, 1):
                    yield (f"M1.{k}", tier,
                           f"Value of {s['label']}? (not recorded in the protocol; answer \"unknown\" if you do not know)",
                           "This setting is in neither the protocol nor the dictation. Without an answer it stays an open slot in the text.",
                           fills)
                continue
            yield qid, tier, q, why, fills

    inventory = json.load(open(args.inventory, encoding="utf-8"))
    open_units = parse_open_units(args.scaffold)
    missing = inventory.get("missing", [])

    qs = []
    lines = []
    W = lines.append

    W("# Question bank")
    W("")
    W("Answer top-down. Each question names the slot it fills — a question whose")
    W("answer would not change the scaffold is not asked.")
    W("")
    W("**Answering `unknown` is a valid answer** and is more useful than a guess: it routes")
    W("that slot to a literature search or an experiment instead of into fabricated prose.")
    W("")

    W("## Tier 1 — scope (answer these first; they invalidate structure if answered late)")
    W("")
    for qid, tier, q, why, fills in fixed(SCOPE_QUESTIONS):
        W(f"### {qid}. {q}")
        W(f"- **Why it matters**: {why}")
        W(f"- **Slot it fills**: `{fills}`")
        W("")
        qs.append({"id": qid, "tier": tier, "question": q, "why": why, "fills": fills})

    W("## Tier 2 — result claims (one per unwired result unit)")
    W("")
    if open_units:
        W(f"{len(open_units)} result unit(s) have no claim yet. For each, write a "
          "**one-sentence claim** as a verb phrase (an assertion, not a label).")
        W("")
        W("> Good: `the coupled system keeps conversion at the level of the purified enzyme while lowering cost`")
        W("> Bad: `HPLC results` (a label, not a claim; sub-headings of this kind are not wanted)")
        W("")
        for u in open_units:
            qid = f"R{u['num'].replace('3.', '')}"
            q = f"{u['label']}: what does this figure or data set show, as a one-sentence claim?"
            W(f"### {qid}. {q}")
            W(f"- **Evidence file**: {u['evidence']}")
            W("- **Also**: is this claim about (a) whether it works at all, (b) the real "
              "substrate or sample, (c) scale, or (d) economics? The answer sets its place "
              "in section 3.")
            W("")
            qs.append({"id": qid, "tier": "result", "question": q,
                       "why": "wires the result to its claim", "fills": f"3.{u['num']}",
                       "evidence": u["evidence"]})
    else:
        if n_display:
            W(f"_Nothing to ask._ All {n_display} result unit(s) carry what the author said.")
        else:
            W("_No result units detected._ Provide figures, raw data or slides first.")
        W("")

    W("## Tier 3 — framing")
    W("")
    for qid, tier, q, why, fills in fixed(FRAMING_QUESTIONS):
        W(f"### {qid}. {q}")
        W(f"- **Why it matters**: {why}")
        W(f"- **Slot it fills**: `{fills}`")
        W("")
        qs.append({"id": qid, "tier": tier, "question": q, "why": why, "fills": fills})

    W("## Tier 4 — methods")
    W("")
    for qid, tier, q, why, fills in fixed(METHOD_QUESTIONS):
        W(f"### {qid}. {q}")
        W(f"- **Why it matters**: {why}")
        W(f"- **Slot it fills**: `{fills}`")
        W("")
        qs.append({"id": qid, "tier": tier, "question": q, "why": why, "fills": fills})

    if skipped or known_settings:
        W("## Answered in the dictation (not asked again)")
        W("")
        for s in skipped:
            W(f"- {s['id']} — ledger {', '.join(s['items']) or '-'}")
        for s in known_settings:
            W(f"- setting `{s['label']}` — ledger {', '.join(s['items'])}")
        W("")

    if n_display:
        missing = [f"figure files — the dictation names {n_display} display item(s); no figure "
                   "file exists for them yet" if m.startswith("figures or slides") else m
                   for m in missing]
    if missing:
        W("## Blocking gaps in the material itself")
        W("")
        W("These are not questions — they are things that must exist before the")
        W("corresponding section can be written at all.")
        W("")
        for m in missing:
            W(f"- {m}")
        W("")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"questions -> {args.out}")
    print(f"  {len(qs)} questions ({len(open_units)} result-claim questions)")
    if args.ledger:
        print(f"  answered in the dictation, not asked: {len(skipped)}"
              + (f" ({', '.join(s['id'] for s in skipped)})" if skipped else ""))

    if args.js:
        with open(args.js, "w", encoding="utf-8") as f:
            json.dump({"questions": qs, "missing": missing, "answered": skipped,
                       "answered_settings": known_settings}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
