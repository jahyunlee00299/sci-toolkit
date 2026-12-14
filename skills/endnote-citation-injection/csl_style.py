"""
csl_style.py — check, preview and compare CSL styles (Zotero, Mendeley), the CSL counterpart
of ens_style.py for EndNote .ens files. CSL is open XML, so nothing here is reverse-engineered.

    python csl_style.py lint style.csl [--parent-dir DIR]     # exit 1 on ERROR
    python csl_style.py render style.csl items.json [--parent-dir DIR] [--format text|html]
    python csl_style.py diff original.csl edited.csl          # what an edit changed

lint ERRORs: not XML, root is not a CSL <style>, version not 1.0, missing info/title or
info/id, independent style without citation/layout, dependent style (independent-parent link)
that carries citation/bibliography/macro, <text macro=".."> or <key macro=".."> naming an
undefined macro, a macro defined twice, a macro that calls itself (directly or in a cycle),
bibliography without layout. WARNs: unknown variable name, macro never used, no info/updated,
dependent style whose parent is not found in --parent-dir.

render needs citeproc-py (pip install citeproc-py); items.json is CSL-JSON (a list of items,
the same shape as a citation's itemData). A dependent style renders through its parent, which
must be in --parent-dir as <parent-id>.csl (the file name the official repository uses).

Status: tested on five styles from github.com/citation-style-language/styles and on
hand-broken copies of them (tests/test_csl_style.py). Not yet run on a style edited in the
Zotero or Mendeley style editor.
"""

import argparse
import json
import os
import sys

from lxml import etree

NS = "http://purl.org/net/xbiblio/csl"
_C = lambda n: "{%s}%s" % (NS, n)  # noqa: E731

# CSL 1.0.2 variables (standard + number + date + name variables)
VARIABLES = set("""
abstract annote archive archive_collection archive_location archive-place authority call-number
chapter-number citation-key citation-label citation-number collection-number collection-title
container-title container-title-short dimensions division DOI edition event event-title event-place
first-reference-note-number genre ISBN ISSN issue jurisdiction keyword language license locator
medium note number number-of-pages number-of-volumes original-publisher original-publisher-place
original-title page page-first part-number part-title PMCID PMID printing-number publisher
publisher-place references reviewed-genre reviewed-title scale section source status supplement-number
title title-short URL version volume volume-title volume-title-short year-suffix
accessed available-date event-date issued original-date submitted
author chair collection-editor compiler composer container-author contributor curator director
editor editorial-director editor-translator executive-producer guest host illustrator interviewer
narrator organizer original-author performer producer recipient reviewed-author script-writer
series-creator translator
""".split())


class Finding:
    __slots__ = ("level", "code", "msg")

    def __init__(self, level, code, msg):
        self.level, self.code, self.msg = level, code, msg

    def __repr__(self):
        return "%s %s %s" % (self.level, self.code, self.msg)


def load(path):
    return etree.parse(path, etree.XMLParser(remove_comments=True)).getroot()


def info(root):
    i = root.find(_C("info"))
    get = lambda n: (i.findtext(_C(n)) or "").strip() if i is not None else ""  # noqa: E731
    parent = ""
    if i is not None:
        for link in i.findall(_C("link")):
            if link.get("rel") == "independent-parent":
                parent = link.get("href", "")
    return {"title": get("title"), "id": get("id"), "updated": get("updated"), "parent": parent}


def parent_file(parent_href, parent_dir):
    if not parent_href or not parent_dir:
        return None
    p = os.path.join(parent_dir, parent_href.rstrip("/").rsplit("/", 1)[-1] + ".csl")
    return p if os.path.exists(p) else None


def _macro_calls(el):
    """Macros called from <text macro> and from sort <key macro> (APA sorts by macros)."""
    return {t.get("macro") for t in el.iter(_C("text"), _C("key")) if t.get("macro")}


def _cycles(macros):
    calls = {n: _macro_calls(el) for n, el in macros.items()}
    bad, state = set(), {}

    def walk(n, stack):
        state[n] = 1
        for m in calls.get(n, ()):
            if m not in calls:
                continue
            if state.get(m) == 1:
                bad.update(stack[stack.index(m):] if m in stack else [m])
            elif not state.get(m):
                walk(m, stack + [m])
        state[n] = 2

    for n in calls:
        if not state.get(n):
            walk(n, [n])
    return bad


def lint_root(root, parent_dir=None):
    f = []
    if root.tag != _C("style"):
        return [Finding("ERROR", "not-csl", "root is %s, not a CSL <style>" % root.tag)]
    if root.get("version") != "1.0":
        f.append(Finding("ERROR", "version", "version=%r (CSL 1.0.x styles say 1.0)" % root.get("version")))
    meta = info(root)
    for k in ("title", "id"):
        if not meta[k]:
            f.append(Finding("ERROR", "info-" + k, "info/%s is missing" % k))
    if not meta["updated"]:
        f.append(Finding("WARN", "info-updated", "info/updated is missing"))
    cit, bib = root.find(_C("citation")), root.find(_C("bibliography"))
    macros_el = root.findall(_C("macro"))
    if meta["parent"]:
        if cit is not None or bib is not None or macros_el:
            f.append(Finding("ERROR", "dependent-has-body",
                             "dependent style (parent %s) carries citation/bibliography/macro; "
                             "the add-ins ignore it and use the parent" % meta["parent"]))
        if parent_dir and not parent_file(meta["parent"], parent_dir):
            f.append(Finding("WARN", "parent-missing", "parent %s not found in %s" % (meta["parent"], parent_dir)))
        return f
    if root.get("class") not in ("in-text", "note"):
        f.append(Finding("ERROR", "class", "class=%r (in-text or note)" % root.get("class")))
    if cit is None or cit.find(_C("layout")) is None:
        f.append(Finding("ERROR", "no-citation", "independent style without citation/layout"))
    if bib is not None and bib.find(_C("layout")) is None:
        f.append(Finding("ERROR", "bib-no-layout", "bibliography without layout"))
    macros = {}
    for m in macros_el:
        n = m.get("name", "")
        if n in macros:
            f.append(Finding("ERROR", "macro-duplicate", "macro %r defined twice" % n))
        macros[n] = m
    used = _macro_calls(root)
    for n in sorted(used - set(macros)):
        f.append(Finding("ERROR", "macro-undefined", "<text macro=%r> but no such macro" % n))
    for n in sorted(_cycles(macros)):
        f.append(Finding("ERROR", "macro-cycle", "macro %r calls itself (directly or in a cycle)" % n))
    for n in sorted(set(macros) - used):
        f.append(Finding("WARN", "macro-unused", "macro %r is never called" % n))
    seen = set()
    for el in root.iter():
        for attr in ("variable",):
            for v in (el.get(attr) or "").split():
                if v not in VARIABLES and v not in seen:
                    seen.add(v)
                    f.append(Finding("WARN", "variable-unknown", "variable %r (on <%s>) is not a CSL 1.0.2 "
                                     "variable" % (v, etree.QName(el).localname)))
    return f


def lint(path, parent_dir=None):
    try:
        root = load(path)
    except (etree.XMLSyntaxError, OSError) as e:
        return [Finding("ERROR", "not-xml", str(e))]
    return lint_root(root, parent_dir)


def render(style_path, items, parent_dir=None, fmt="text"):
    """-> (citations: list[str] one per item, bibliography: list[str])."""
    from citeproc import (Citation, CitationItem, CitationStylesBibliography, CitationStylesStyle,
                          formatter)
    from citeproc.source.json import CiteProcJSON

    meta = info(load(style_path))
    if meta["parent"]:
        p = parent_file(meta["parent"], parent_dir)
        if not p:
            raise FileNotFoundError("dependent style: parent %s not in --parent-dir" % meta["parent"])
        style_path = p
    items = [dict(it, id=str(it.get("id", i))) for i, it in enumerate(items)]
    style = CitationStylesStyle(style_path, validate=False)
    bib = CitationStylesBibliography(style, CiteProcJSON(items), getattr(formatter, fmt if fmt != "text" else "plain"))
    cits = [Citation([CitationItem(it["id"])]) for it in items]
    for c in cits:
        bib.register(c)
    out_c = [str(bib.cite(c, lambda _item: None)) for c in cits]
    out_b = [str(x) for x in bib.bibliography()] if style.root.find(_C("bibliography")) is not None else []
    return out_c, out_b


def _canon(el):
    return etree.tostring(el, method="c14n").decode()


def diff(a_path, b_path):
    a, b = load(a_path), load(b_path)
    out = []
    ma = {m.get("name"): _canon(m) for m in a.findall(_C("macro"))}
    mb = {m.get("name"): _canon(m) for m in b.findall(_C("macro"))}
    out += ["macro removed: %s" % n for n in sorted(set(ma) - set(mb))]
    out += ["macro added:   %s" % n for n in sorted(set(mb) - set(ma))]
    out += ["macro changed: %s" % n for n in sorted(set(ma) & set(mb)) if ma[n] != mb[n]]
    for part in ("citation", "bibliography"):
        pa, pb = a.find(_C(part)), b.find(_C(part))
        if (pa is None) != (pb is None):
            out.append("%s %s" % (part, "added" if pa is None else "removed"))
            continue
        if pa is None:
            continue
        for k in sorted(set(pa.attrib) | set(pb.attrib)):
            if pa.get(k) != pb.get(k):
                out.append("%s/@%s: %r -> %r" % (part, k, pa.get(k), pb.get(k)))
        la, lb = pa.find(_C("layout")), pb.find(_C("layout"))
        if la is not None and lb is not None and _canon(la) != _canon(lb):
            out.append("%s/layout changed" % part)
    ia, ib = info(a), info(b)
    for k in ("id", "title", "parent"):
        if ia[k] != ib[k]:
            out.append("info/%s: %r -> %r" % (k, ia[k], ib[k]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("lint"); p.add_argument("style"); p.add_argument("--parent-dir")
    p = sub.add_parser("render"); p.add_argument("style"); p.add_argument("items")
    p.add_argument("--parent-dir"); p.add_argument("--format", default="text", choices=("text", "html"))
    p = sub.add_parser("diff"); p.add_argument("a"); p.add_argument("b")
    args = ap.parse_args(argv)

    if args.cmd == "lint":
        f = lint(args.style, args.parent_dir)
        meta = info(load(args.style)) if not any(x.code == "not-xml" for x in f) else {}
        print("%s  %s%s" % (os.path.basename(args.style), meta.get("title", ""),
                            ("  (dependent on %s)" % meta["parent"]) if meta.get("parent") else ""))
        for x in f:
            print("  %-5s %-17s %s" % (x.level, x.code, x.msg))
        errors = sum(x.level == "ERROR" for x in f)
        print("lint: %s" % ("%d error(s)" % errors if errors else "ok"))
        return 1 if errors else 0
    if args.cmd == "render":
        with open(args.items, encoding="utf-8") as fh:
            items = json.load(fh)
        cits, bib = render(args.style, items if isinstance(items, list) else [items], args.parent_dir, args.format)
        print("citations:")
        for c in cits:
            print("  " + c)
        if bib:
            print("bibliography:")
            for b in bib:
                print("  " + b)
        return 0
    changes = diff(args.a, args.b)
    for c in changes:
        print("  " + c)
    print("diff: %s" % ("%d change(s)" % len(changes) if changes else "no structural change"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
