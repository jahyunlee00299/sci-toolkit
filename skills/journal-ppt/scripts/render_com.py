#!/usr/bin/env python3
"""render_com.py -- export every slide of a deck to PNG through PowerPoint COM (Windows), for the visual pass.

Usage:  python render_com.py deck.pptx [--out DIR] [--sheet]

Writes pNN-style files PowerPoint names itself (Slide1.PNG or the localized name) into a FRESH directory (default
<deck dir>/_render_<stem>_<HHMMSS>); never deletes anything, because the harness blocks Remove-Item. --sheet also
writes contact sheets (4 slides per sheet, sheetN.png) next to the slides so the whole deck can be read in
a few images. Exit 0 = exported, 2 = BLIND (no PowerPoint COM / not Windows); never read 2 as a pass.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path


def export(pptx: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    ps = (
        "$app = New-Object -ComObject PowerPoint.Application;"
        f"$pres = $app.Presentations.Open('{pptx}', $true, $false, $false);"
        f"$pres.Export('{out}', 'PNG', 1280, 720);"
        "$pres.Close(); $app.Quit()"
    )
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    n = len({f.name.lower() for f in out.iterdir() if f.suffix.lower() == ".png"})   # Windows globs are case-blind
    return n if r.returncode == 0 else -1


def sheets(out: Path) -> int:
    from PIL import Image
    files = sorted({f.name.lower(): f for f in out.iterdir() if f.suffix.lower() == ".png"}.values(),
                   key=lambda p: int("".join(c for c in p.stem if c.isdigit()) or 0))
    files = [f for f in files if not f.stem.startswith("sheet")]
    for n in range(0, len(files), 4):
        ims = [Image.open(f).convert("RGB").resize((960, 540)) for f in files[n:n + 4]]
        w = Image.new("RGB", (1920, 540 * ((len(ims) + 1) // 2)), "white")
        for k, im in enumerate(ims):
            w.paste(im, ((k % 2) * 960, (k // 2) * 540))
        w.save(out / f"sheet{n // 4}.png")
    return len(files)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--out")
    ap.add_argument("--sheet", action="store_true")
    a = ap.parse_args()
    if sys.platform != "win32":
        print("BLIND: PowerPoint COM needs Windows (use render_preview.py with LibreOffice elsewhere)")
        return 2
    pptx = Path(a.pptx).resolve()
    out = Path(a.out) if a.out else pptx.parent / f"_render_{pptx.stem}_{time.strftime('%H%M%S')}"
    n = export(pptx, out)
    if n <= 0:
        print("BLIND: PowerPoint export failed or produced no slides")
        return 2
    print(f"exported {n} slides -> {out}")
    if a.sheet:
        print(f"contact sheets for {sheets(out)} slides in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
