#!/usr/bin/env python3
"""render_preview.py -- render a .pptx to PNG pages (and 2x2 contact sheets) with headless LibreOffice.

Use when PowerPoint COM is unreachable (for example a Linux session without Windows interop) or on a machine
without Office. LibreOffice wraps text slightly differently from PowerPoint: it is a layout check (overflow, overlap,
clipped text, source note position), not a pixel-exact preview.

    python render_preview.py deck.pptx [--out DIR] [--dpi 80] [--soffice PATH] [--pages 1 5 9]

soffice lookup: --soffice, then PATH, then ~/.cache/journal-ppt/lo/lo_x/opt/libreoffice*/program/soffice (what
install_libreoffice_userland.sh creates). Exit 2 = no soffice found (BLIND, never a pass).
Writes DIR/pdf/<deck>.pdf, DIR/pNN.png and DIR/sheetN.png (4 slides per sheet).
"""
import argparse
import glob
import shutil
import subprocess
import sys
from pathlib import Path


def find_soffice(explicit=None):
    if explicit and Path(explicit).exists():
        return explicit
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    hits = sorted(glob.glob(str(Path.home() / ".cache" / "journal-ppt" / "lo" / "lo_x" / "opt" / "libreoffice*" / "program" / "soffice")))
    return hits[-1] if hits else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pptx")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dpi", type=int, default=80)
    ap.add_argument("--soffice", default=None)
    ap.add_argument("--pages", type=int, nargs="*", default=None)
    a = ap.parse_args(argv)
    src = Path(a.pptx).resolve()
    out = Path(a.out) if a.out else src.parent / (src.stem + "_render")
    pdf_dir = out / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    so = find_soffice(a.soffice)
    if not so:
        print("BLIND: no soffice found; run scripts/install_libreoffice_userland.sh first", file=sys.stderr)
        return 2
    profile = out / "lo_profile"
    r = subprocess.run([so, "--headless", "-env:UserInstallation=file://" + str(profile), "--convert-to", "pdf",
                        "--outdir", str(pdf_dir), str(src)], capture_output=True, text=True, timeout=300)
    pdf = pdf_dir / (src.stem + ".pdf")
    if not pdf.exists():
        print("conversion failed:", r.stdout[-300:], r.stderr[-300:], file=sys.stderr)
        return 1
    import fitz
    from PIL import Image
    doc = fitz.open(pdf)
    pages = a.pages or list(range(1, len(doc) + 1))
    files = []
    for n in pages:
        f = out / f"p{n:02d}.png"
        doc[n - 1].get_pixmap(dpi=a.dpi).save(f)
        files.append(f)
    for k in range(0, len(files), 4):
        ims = [Image.open(f).convert("RGB") for f in files[k:k + 4]]
        w, h = ims[0].size
        sheet = Image.new("RGB", (w * 2, h * 2), "white")
        for i, im in enumerate(ims):
            sheet.paste(im, ((i % 2) * w, (i // 2) * h))
        sheet.save(out / f"sheet{k // 4 + 1}.png")
    print(f"{len(files)} page(s) -> {out} (PDF: {pdf}); open the sheetN.png files and the pNN.png of anything unclear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
