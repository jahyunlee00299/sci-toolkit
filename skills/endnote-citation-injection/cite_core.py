"""
cite_core.py — reference-manager-neutral part of the citation guards.

en_fields.citations() returns citations of every manager in one shape; each cite has a `key`
("en:<RecNum>", a Zotero/Mendeley item URI, "doi:<doi>" or "id:<id>"). What a refresh
(EndNote CWYW, Zotero Refresh, Mendeley Cite refresh) may legitimately do is the same for all
of them: merge adjacent citations and reorder records inside one. What it must not do is put a
different record at a position (SHIFT) or bring back one that only lived in deleted citations
(RESURRECTED). This module checks exactly that, on keys, and knows nothing about any manager.
cwyw_guard.py (EndNote) and csl_guard.py (Zotero, Mendeley) add the manager-specific checks.
"""


def live_groups(cs):
    """Live citation groups in document order: list of tuples of cite keys."""
    return [tuple(x["key"] for x in c["cites"]) for c in cs if not c["deleted"] and c["cites"]]


def deleted_keys(cs):
    return sorted({x["key"] for c in cs if c["deleted"] for x in c["cites"]})


def align(before, after):
    """Walk both group lists; allow k>=1 consecutive before-groups to merge into one after-group
    (compared as multisets — a refresh may reorder records inside a group). Returns problems."""
    problems = []
    i = j = 0
    while i < len(before) and j < len(after):
        target = sorted(after[j])
        acc, k, ok = [], i, False
        while k < len(before) and len(acc) < len(target):
            acc += before[k]
            k += 1
            if sorted(acc) == target:
                ok = True
                break
        if ok:
            i, j = k, j + 1
            continue
        problems.append("position %d: expected %s, refresh produced %s" % (j, list(before[i]), list(after[j])))
        i, j = i + 1, j + 1
    for g in before[i:]:
        problems.append("expected group %s is missing after refresh" % list(g))
    for g in after[j:]:
        problems.append("unexpected extra group %s after refresh" % list(g))
    return problems


def snapshot(cs):
    return {"groups": [list(g) for g in live_groups(cs)], "deleted_keys": deleted_keys(cs)}


def verify_order(snap, cs):
    """Positional half of every guard: SHIFT, missing/extra groups, RESURRECTED."""
    before = [tuple(g) for g in snap["groups"]]
    after = live_groups([c for c in cs if c["kind"] == "field"])
    problems = align(before, after)
    still = {k for g in before for k in g}
    back = sorted({k for g in after for k in g} & (set(snap.get("deleted_keys", [])) - still))
    if back:
        problems.insert(0, "RESURRECTED: record(s) %s were only in deleted citations" % back)
    return problems
