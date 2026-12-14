#!/usr/bin/env python3
"""Stage 2: turn fragmentary material into a wired IMRAD skeleton.

This is the piece that addresses the actual beginner problem — not "what sections
exist" (everyone knows IMRAD) but "which of my results goes where, and what claim
does it support". So every emitted heading carries three things:

    - the claim slot        (a verb phrase, or OPEN if we cannot infer it)
    - the evidence wired    (which figure/table/rawdata backs it)
    - a confidence marker   (KNOWN / INFERRED / UNKNOWN)

Anything UNKNOWN becomes a question in the question bank rather than invented prose.
That boundary is the whole safety property: the tool never fabricates a claim it
cannot trace to a file.

Skeleton shape follows references/structure_patterns.md: the four-section form
Introduction / Experimental / Results and discussion / Conclusions, with Results and
Discussion MERGED (no standalone Discussion). A target journal may differ.

Usage:
    python build_scaffold.py --inventory inv.json [--evidence ev.json] [--ledger ledger.json]
                             --type research|review --out scaffold.md
"""
import argparse
import json
import os
import re
import sys

KNOWN, INFERRED, UNKNOWN = "KNOWN", "INFERRED", "UNKNOWN"
MARK = {KNOWN: "[o]", INFERRED: "[~]", UNKNOWN: "[?]"}

# Default skeleton (structure_patterns.md §1). Discussion is NOT standalone.
RESEARCH_SKELETON = [
    ("Abstract", 1, "one-paragraph summary; no citations", []),
    ("1. Introduction", 1, "context -> prior work -> gap -> this work", [
        ("context", "why this field/product matters"),
        ("prior_work", "what has been done"),
        ("gap", "what is missing - the densest move, budget it"),
        ("this_work", "what this paper does + significance"),
    ]),
    ("2. Experimental section", 1, "enough detail to reproduce", [
        ("2.1 Materials", "reagents, strains, feedstock"),
        ("2.2 Strains, plasmids and cloning", "constructs and expression"),
        ("2.3 Enzyme preparation", "purified enzyme or whole-cell catalyst"),
        ("2.4 Reaction conditions and optimization", "conditions, model-guided if applicable"),
        ("2.5 Sample or substrate preparation", "pretreatment, if applicable"),
        ("2.6 Cost analysis", "only if a cost claim is made"),
        ("2.7 Analytical methods", "ALWAYS LAST; statistics after this"),
    ]),
    ("3. Results and discussion", 1, "MERGED - no standalone Discussion", []),
    ("4. Conclusions", 1, "no new data; restate the claim and its limits", []),
    ("References", 1, "", []),
]

REVIEW_SKELETON = [
    ("Abstract", 1, "scope + what the review adds", []),
    ("1. Introduction", 1, "context -> prior reviews -> gap -> scope of THIS review", []),
    ("2. <Domain methods / strategy landscape>", 1, "thematic, not experimental", []),
    ("3. <Target-by-target assessment>", 1, "critical, with explicit criteria", []),
    ("4. Outlook", 1, "", [
        ("4.1 Cost structure and economic considerations", ""),
        ("4.2 Implementation strategies for scale-up", ""),
        ("4.3 Research gaps and milestones", ""),
    ]),
    ("5. Conclusion", 1, "", []),
    ("References", 1, "", []),
]

# Results sub-heading grammar: capability -> reality -> scale -> economics
RESULTS_GRAMMAR = [
    ("Establishment of {module}", "capability", "does the part work at all"),
    ("Establishment of the integrated {system}", "capability", "do the parts work together"),
    ("Conversion of {real_substrate}", "reality", "does it work on the real substrate"),
    ("{Scale}-scale implementation and optimization", "scale", "does it hold when scaled"),
    ("Scale-up and {secondary_target} production", "scale", "the harder scale claim"),
    ("Cost analysis", "economics", "is it worth doing"),
]

# Filename parsing lives in labels.py — see that module's docstring for why.
from labels import fallback_label, float_label  # noqa: E402


def _add_file(unit, path):
    """One file once per unit, whether it came from the inventory or from evidence."""
    if os.path.basename(path) not in [os.path.basename(f) for f in unit["files"]]:
        unit["files"].append(path)


def infer_result_units(inventory, evidence):
    """One figure = one claim (slides mostly carry one image each).

    Returns a list of result units, each with whatever evidence we could trace.
    """
    units = {}

    # A figure (or a numbered table) IS a claim unit. Rawdata and slides are
    # *evidence* — they attach to a unit when their name carries the same number,
    # and otherwise sit in an unattached pool rather than inventing a claim of
    # their own. Treating rawdata_hplc.csv as a result unit produced the nonsense
    # prompt "what does this figure show?" for a CSV.
    for item in inventory.get("by_role", {}).get("figure", []):
        name = item["name"]
        key = float_label(name) or fallback_label(name)
        u = units.setdefault(key, {"label": key, "files": [], "claim": None,
                                   "confidence": UNKNOWN, "roles": set()})
        u["files"].append(item["path"])
        u["roles"].add("figure")

    # Evidence (slide titles, or a dictate ledger through ledger_adapter.py) may name a
    # display item that has no figure file yet. Those units must exist BEFORE rawdata is
    # attached: when this loop ran last, a spoken "Figure 1" unit and fig1_yield.csv sat
    # side by side, the file listed as unattached evidence.
    for e in (evidence or {}).get("claims", []):
        key = e.get("label") or f"[unnumbered] {e.get('claim','')[:40]}"
        u = units.setdefault(key, {"label": key, "files": [], "claim": None,
                                   "confidence": UNKNOWN, "roles": set()})
        if e.get("claim"):
            u["claim"] = e["claim"]
            u["confidence"] = INFERRED if e.get("inferred", True) else KNOWN
        if e.get("source"):
            _add_file(u, e["source"])

    unattached = []
    for role in ("rawdata", "slides"):
        for item in inventory.get("by_role", {}).get(role, []):
            name = item["name"]
            lab = float_label(name)
            if lab and lab in units:
                _add_file(units[lab], item["path"])
                units[lab]["roles"].add(role)
            elif any(os.path.basename(item["path"]) == os.path.basename(f)
                     for u in units.values() for f in u["files"]):
                continue  # the evidence already named this file as a unit's source
            else:
                unattached.append({"path": item["path"], "name": name, "role": role})

    out = []
    for u in units.values():
        u["roles"] = sorted(u["roles"])
        # A unit backed by both a figure and rawdata is traceable; claim still unknown
        # unless something supplied it.
        if u["claim"] is None:
            u["confidence"] = UNKNOWN
        out.append(u)
    out.sort(key=lambda x: (x["label"].startswith("[unnumbered]"), x["label"]))
    return out, unattached


def build(inventory, evidence, ptype):
    skeleton = REVIEW_SKELETON if ptype == "review" else RESEARCH_SKELETON
    if ptype != "review":
        units, unattached = infer_result_units(inventory, evidence)
    else:
        units, unattached = [], []

    lines = []
    W = lines.append

    W("# Manuscript scaffold (first pass, no user input)")
    W("")
    W("Generated by `manuscript-scaffold`. Structure follows the conventions in")
    W("`references/structure_patterns.md` (merged Results and discussion), not a bare IMRAD template.")
    W("")
    W(f"- paper type: **{ptype}**")
    W(f"- material scanned: {inventory.get('n_files', 0)} files "
      f"({', '.join(f'{k} {v}' for k, v in sorted(inventory.get('role_counts', {}).items()))})")
    W(f"- result units detected: **{len(units)}**")
    W("")
    W(f"Confidence markers: `{MARK[KNOWN]}` traced to a file · "
      f"`{MARK[INFERRED]}` inferred from filenames/titles · "
      f"`{MARK[UNKNOWN]}` **must be answered by the author**")
    W("")
    W("---")
    W("")

    for title, level, note, subs in skeleton:
        W(f"{'#' * (level + 1)} {title}")
        if note:
            W(f"> {note}")
        W("")

        if title.startswith("1. Introduction"):
            W("| move | content | status |")
            W("| --- | --- | --- |")
            for mv, desc in subs:
                st = UNKNOWN
                W(f"| `{mv}` | {desc} | {MARK[st]} needs author input |")
            W("")
            W("**Gap move — guidance.** The gap is the *densest* move of a good")
            W("Introduction and it *recurs*: state prior work,")
            W("cut it with a limitation, state the next body, cut again.")
            W("Cue phrases that signal the cut: `however`, `has been well established`,")
            W("`bottleneck`, `constrained by`, `unresolved`.")
            W("")
            W("Template shapes (fill; never emit with a guessed slot):")
            W("")
            W("```")
            W("In the production of <target>, <the easy route> has been well established,")
            W("with numerous studies reporting <achievement>. However, <the route this")
            W("paper takes> remains <unaddressed / constrained by ...>.")
            W("```")
            W("")

        elif title.startswith("3. Results and discussion"):
            W("Measured grammar: **capability -> reality -> scale -> economics**.")
            W("Each sub-heading asserts a claim as a verb phrase; it never labels data.")
            W("(A label such as `3.1 HPLC data` is not a claim.)")
            W("")
            if units:
                W("| # | result unit | evidence traced | claim | status |")
                W("| --- | --- | --- | --- | --- |")
                for i, u in enumerate(units, 1):
                    ev = ", ".join(os.path.basename(f) for f in u["files"][:3]) or "-"
                    if len(u["files"]) > 3:
                        ev += f" (+{len(u['files']) - 3})"
                    claim = u["claim"] or "**OPEN — what does this figure show?**"
                    W(f"| 3.{i} | {u['label']} | {ev} | {claim} | {MARK[u['confidence']]} |")
                W("")
            else:
                W("_No result units detected._ Provide figures, rawdata, or slides.")
                W("")
            if unattached:
                W(f"**Unattached evidence ({len(unattached)})** — present but not tied to")
                W("any figure. Either it backs a figure whose number is not in its filename,")
                W("or it is a result unit with no figure drawn yet. Ask which.")
                W("")
                for x in unattached[:12]:
                    W(f"- `{x['name']}` ({x['role']})")
                if len(unattached) > 12:
                    W(f"- … +{len(unattached) - 12} more")
                W("")
            W("**Ordering slots** (assign each unit above to one):")
            W("")
            for pat, phase, why in RESULTS_GRAMMAR:
                W(f"- `{phase:10s}` {pat} — {why}")
            W("")
            W("**Discussion is written inside this section, not after it.** Per result unit:")
            W("interpret -> compare with literature (agreements first, then discrepancies)")
            W("-> mechanism -> limitation. Do not open a separate Discussion heading.")
            W("")

        elif subs:
            for sub, desc in subs:
                W(f"- **{sub}** — {desc} {MARK[UNKNOWN]}")
            W("")

    W("---")
    W("")
    W("## What this scaffold does NOT claim")
    W("")
    W("- No sentence above asserts a scientific result. Claims marked "
      f"`{MARK[UNKNOWN]}` are questions, not findings.")
    W("- Evidence wiring is by filename and slide title only. A figure named")
    W("  `Fig3_final_v2.png` is traced to \"Figure 3\"; its *content* was not read.")
    W("- Section numbering follows the default convention; the target journal may differ.")
    W("")
    return "\n".join(lines), units


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--evidence")
    ap.add_argument("--ledger", help="dictate ledger.json: display items the author named "
                                     "become result units with the author's statements")
    ap.add_argument("--type", default="research", choices=["research", "review"])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    inventory = json.load(open(args.inventory, encoding="utf-8"))
    evidence = json.load(open(args.evidence, encoding="utf-8")) if args.evidence else None
    if args.ledger:
        import ledger_adapter
        try:
            from_ledger = ledger_adapter.evidence(ledger_adapter.load(args.ledger))
        except (OSError, ValueError) as e:
            print(f"BLIND: ledger cannot be read: {e}")
            sys.exit(2)
        evidence = {"claims": (evidence or {}).get("claims", []) + from_ledger["claims"]}

    text, units = build(inventory, evidence, args.type)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    _, unattached = infer_result_units(inventory, evidence) if args.type != "review" else ([], [])

    n_open = sum(1 for u in units if u["confidence"] == UNKNOWN)
    print(f"scaffold -> {args.out}")
    print(f"  result units: {len(units)}  (open claims: {n_open})")
    print(f"  unattached evidence: {len(unattached)}")
    if units and n_open == len(units):
        print("  NOTE: every claim is OPEN — the question bank is the next step.")


if __name__ == "__main__":
    main()
