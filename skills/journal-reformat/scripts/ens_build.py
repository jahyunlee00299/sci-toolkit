#!/usr/bin/env python
"""ens_build.py — apply the journal's reference-format edits to an EndNote .ens style (S3c).

The edits live in a spec next to the profile (profiles/<journal>_ens_edits.json): the bibliography
templates per reference type and the page-number format. The installed style is a user file that an
EndNote update or a re-copy can reset, so the edit is a script, not a one-time GUI session:

  python ens_build.py --src BACKUP/CEJ.ens.orig --out "%USERPROFILE%/Documents/EndNote/Styles/CEJ.ens"
         [--spec profiles/cej_ens_edits.json] [--dry-run]

--src is read only; --out is written (it may be the installed file once --src is a backup of it).
It prints each changed template in the GUI notation (before -> after), writes, then reads the file
back with ens_style and confirms the templates and the page-number setting are what the spec says.
The tool refuses an edit whose field id is not a field of that reference type (Access Date, 51, is
the one allowed exception: no type lists it for Web Page, yet it renders there).
Exit: 0 written and read back | 1 read-back mismatch | 2 bad input
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _ens_modules():
    cand = HERE.parents[1] / "endnote-citation-injection"
    if (cand / "ens_style.py").exists():
        sys.path.insert(0, str(cand))
        import en_reftypes
        import ens_style
        return ens_style, en_reftypes
    raise SystemExit("endnote-citation-injection/ens_style.py not found next to journal-reformat")


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--spec", type=Path, default=HERE.parent / "profiles" / "cej_ens_edits.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    es, rt = _ens_modules()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for p in (a.src, a.spec):
        if not p.exists():
            print(f"ERROR: {p} not found")
            return 2
    if a.out.resolve() == a.src.resolve():
        print("ERROR: --out must differ from --src (the source stays as the backup)")
        return 2
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    types, names = rt.load(), rt.fields()
    root = es.load(a.src)
    before = {c: es.render_template(e, names.get(c, {})) for c, e in es.bibliography_templates(root)}
    print(f"src {a.src} md5 {md5(a.src)}")

    want = {}
    for tname, elems in spec.get("templates", {}).items():
        code = rt.code_for(tname, types)
        for el in elems:
            f = el["field"]
            if f not in (0, es.ACCESS_DATE_ID) and f not in names.get(code, {}):
                print(f"ERROR: field {f} is not a {tname} field")
                return 2
        es.put_template(root, code, elems)
        want[code] = es.render_template(
            [{"field": e["field"], "prefix": e.get("prefix", ""), "suffix": e.get("suffix", ""),
              "bits": e.get("bits", 0)} for e in elems], names.get(code, {}))
    pn = spec.get("page_numbers")
    if pn:
        node = root.find(0x1000, int(pn["tag"], 16))
        if node is None or node.type != es.INTEGER:
            print(f"ERROR: no integer node {pn['tag']}")
            return 2
        print(f"page-number format (tag {pn['tag']}): {node.value} -> {pn['value']}")
        node.value = pn["value"]
    texts = spec.get("text_replacements", [])
    for r in texts:
        node = es.node_at(root, r["path"])
        if node is None or node.text is None:      # a string node or a rich-text container (0020 + 0021)
            print(f"ERROR: no text node at {r['path']}")
            return 2
        cur = node.text
        if cur != r["was"] and cur != r["text"]:
            print(f"ERROR: {r['path']} reads {cur!r}, expected {r['was']!r}: the style is not the one this spec was written for")
            return 2
        print(f"text {r['path']}: {cur!r} -> {r['text']!r}  ({r.get('why', '')})")
        es.set_text(node, r["text"])
    # Style bits are integers repeated inside one panel (1041 holds two 1090 elements), so a path cannot
    # name them; a rule clears `bits` on every integer node with one of `tags` under `under`. `expect` is
    # the number of nodes carrying the bits in the style the rule was written for: any other non-zero
    # count means another style, refused (0 = already cleared, so a re-run on the output is a no-op).
    clears = spec.get("bit_clears", [])
    for r in clears:
        sub = es.node_at(root, r["under"])
        if sub is None:
            print(f"ERROR: no node at {r['under']}")
            return 2
        hit = [n for t in r["tags"] for n in sub.find_all(int(t, 16)) if n.type == es.INTEGER and n.value & r["bits"]]
        if hit and len(hit) != r["expect"]:
            print(f"ERROR: {r['under']} has {len(hit)} node(s) with bits {r['bits']}, expected {r['expect']}: "
                  "the style is not the one this spec was written for")
            return 2
        for n in hit:
            n.value &= ~r["bits"]
        print(f"bits {r['bits']} cleared under {r['under']} on {len(hit)} node(s)  ({r.get('why', '')})")
    for code, text in want.items():
        print(f"\n{types[code]}\n  before: {before.get(code, '(none: the style fell back to its default)')}\n  after : {text}")
    if a.dry_run:
        print("\n(dry run: nothing written)")
        return 0
    es.save(root, a.out)

    back = es.load(a.out)
    got = {c: es.render_template(e, names.get(c, {})) for c, e in es.bibliography_templates(back)}
    bad = [types[c] for c, t in want.items() if got.get(c) != t]
    if pn and back.find(0x1000, int(pn["tag"], 16)).value != pn["value"]:
        bad.append("page_numbers")
    bad += [r["path"] for r in texts if es.node_at(back, r["path"]).text != r["text"]]
    bad += [f"{r['under']} bits {r['bits']}" for r in clears
            if [n for t in r["tags"] for n in es.node_at(back, r["under"]).find_all(int(t, 16))
                if n.type == es.INTEGER and n.value & r["bits"]]]
    untouched = [types[c] for c in before if c not in want and got.get(c) != before[c]]
    print(f"\nwritten {a.out} md5 {md5(a.out)}")
    print(f"read-back: {len(want)} template(s) as specified, "
          f"{len(before) - len([c for c in want if c in before])} other template(s) unchanged"
          f"{'; MISMATCH: ' + ', '.join(bad + untouched) if bad or untouched else ''}")
    return 1 if bad or untouched else 0


if __name__ == "__main__":
    sys.exit(main())
