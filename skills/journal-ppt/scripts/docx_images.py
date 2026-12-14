#!/usr/bin/env python3
"""docx_images.py -- pull the images a manuscript .docx really embeds, with the caption that follows each one.

Usage:  python docx_images.py paper.docx --out DIR

Why: for a deck about the user's OWN paper the images inside the newest manuscript .docx are the ground truth for
what the figures and schemes look like (a project figure folder can hold a WRONG scheme under a generic name while the
docx carries the right one). Output files are <idx>_<paragraph>_<media name>; the caption text of the paragraph
after each image is printed so the file can be matched by CAPTION, never by file name. Read-only on the docx.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path


def extract(docx: Path, out: Path) -> list[tuple[int, str, str]]:
    z = zipfile.ZipFile(docx)
    xml = z.read("word/document.xml").decode("utf8")
    rels = z.read("word/_rels/document.xml.rels").decode("utf8")
    rid2t = {}
    for m in re.finditer(r"<Relationship [^>]*>", rels):
        i = re.search(r'Id="([^"]+)"', m.group(0))
        t = re.search(r'Target="([^"]+)"', m.group(0))
        if i and t:
            rid2t[i.group(1)] = t.group(1)
    paras = re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for k, p in enumerate(paras):
        targets = [rid2t.get(r) for r in re.findall(r'r:embed="(rId\d+)"', p)]
        for tg in [x for x in targets if x]:
            nxt = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", paras[k + 1]))[:90] if k + 1 < len(paras) else ""
            name = f"{len(rows):02d}_{k}_{Path(tg).name}"
            (out / name).write_bytes(z.read("word/" + tg))
            rows.append((k, name, nxt))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("docx")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = Path(a.docx)
    if not d.is_file():
        print("BLIND: docx not found")
        return 2
    rows = extract(d, Path(a.out))
    if not rows:
        print("BLIND: no embedded images found")
        return 2
    for k, name, cap in rows:
        print(f"{name} | next paragraph: {cap}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
