#!/usr/bin/env python3
"""Measure the ACTUAL Word formatting of submitted/near-submission manuscripts.

We need the scaffold's docx to look like a real submission, so read the real
ones: page setup, fonts, sizes, spacing, numbering, caption style.
"""
import glob
import os
import sys
from collections import Counter

import docx
from docx.shared import Pt


def emu_to_cm(v):
    return round(v / 360000, 2) if v else None


def measure(path):
    d = docx.Document(path)
    out = {"file": os.path.basename(path)}

    sec = d.sections[0]
    out["page"] = {
        "w_cm": emu_to_cm(sec.page_width), "h_cm": emu_to_cm(sec.page_height),
        "top": emu_to_cm(sec.top_margin), "bottom": emu_to_cm(sec.bottom_margin),
        "left": emu_to_cm(sec.left_margin), "right": emu_to_cm(sec.right_margin),
    }

    # Normal style
    try:
        n = d.styles["Normal"]
        out["normal_font"] = n.font.name
        out["normal_size"] = n.font.size.pt if n.font.size else None
        pf = n.paragraph_format
        out["normal_line_spacing"] = pf.line_spacing
    except Exception as e:
        out["normal_err"] = str(e)

    fonts = Counter()
    sizes = Counter()
    styles = Counter()
    align = Counter()
    line_sp = Counter()
    head_fmt = {}
    caption_samples = []

    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        sname = p.style.name if p.style else "?"
        styles[sname] += 1
        if p.alignment is not None:
            align[str(p.alignment)] += 1
        ls = p.paragraph_format.line_spacing
        if ls:
            line_sp[round(float(ls), 2)] += 1
        for r in p.runs[:4]:
            if r.font.name:
                fonts[r.font.name] += 1
            if r.font.size:
                sizes[r.font.size.pt] += 1
        # heading formatting detail
        if sname.lower().startswith("heading") and sname not in head_fmt:
            r0 = p.runs[0] if p.runs else None
            head_fmt[sname] = {
                "text": t[:50],
                "font": r0.font.name if r0 else None,
                "size": r0.font.size.pt if (r0 and r0.font.size) else None,
                "bold": r0.font.bold if r0 else None,
                "space_before": p.paragraph_format.space_before.pt if p.paragraph_format.space_before else None,
                "space_after": p.paragraph_format.space_after.pt if p.paragraph_format.space_after else None,
            }
        if t[:4].lower() in ("fig.", "figu", "tabl", "sche") and len(caption_samples) < 6:
            r0 = p.runs[0] if p.runs else None
            caption_samples.append({
                "text": t[:90], "style": sname,
                "first_run_bold": r0.font.bold if r0 else None,
                "font": r0.font.name if r0 else None,
                "size": r0.font.size.pt if (r0 and r0.font.size) else None,
            })

    out["fonts"] = fonts.most_common(5)
    out["sizes"] = sizes.most_common(6)
    out["styles"] = styles.most_common(12)
    out["align"] = align.most_common(4)
    out["line_spacing"] = line_sp.most_common(4)
    out["headings"] = head_fmt
    out["captions"] = caption_samples
    out["n_tables"] = len(d.tables)
    return out


def main():
    for path in sys.argv[1:]:
        try:
            r = measure(path)
        except Exception as e:
            print(f"!! {os.path.basename(path)}: {type(e).__name__}: {e}")
            continue
        print("=" * 72)
        print(r["file"])
        print("=" * 72)
        pg = r["page"]
        print(f"page {pg['w_cm']}x{pg['h_cm']} cm  margins T{pg['top']} B{pg['bottom']} L{pg['left']} R{pg['right']}")
        print(f"Normal: {r.get('normal_font')} {r.get('normal_size')}pt  line_spacing={r.get('normal_line_spacing')}")
        print(f"run fonts   : {r['fonts']}")
        print(f"run sizes   : {r['sizes']}")
        print(f"line spacing: {r['line_spacing']}")
        print(f"alignment   : {r['align']}")
        print(f"styles      : {r['styles']}")
        print(f"tables      : {r['n_tables']}")
        print("headings:")
        for k, v in sorted(r["headings"].items()):
            print(f"   {k:12s} {v}")
        print("captions:")
        for c in r["captions"]:
            print(f"   {c}")
        print()


if __name__ == "__main__":
    main()
