#!/usr/bin/env python3
"""render_preview.py - poster -> PNG (+PDF) at the POSTER aspect, plus zoom crop tiles, so the PNG can be Read and judged.

  render_preview.py FILE.pptx|FILE.pdf [--dpi 40] [--crops 3x4 --crop-dpi 110] [--pdf] [--out DIR]

Route 1 (Windows + PowerPoint): COM export of a COPY (never the original) at W_in*dpi x H_in*dpi. journal-ppt's
render_com.py is NOT used: it hard-codes 1280x720 and would distort a poster.
Route 2: soffice --headless (when on PATH). Route 3: a PDF input is rasterised with PyMuPDF.
Exit 0 = PNG written (paths printed). Exit 2 = no route available (BLIND). Never a silent pass.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _crops(png: Path, out: Path, grid: str, pdf_or_pptx: Path, crop_dpi: int, base_dpi: int, pdf: Path | None) -> list[Path]:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    rows, cols = [int(x) for x in grid.lower().split("x")]
    src = png
    if pdf is not None and pdf.exists():                      # crisp tiles straight from the vector PDF
        import fitz
        doc = fitz.open(str(pdf))
        pix = doc[0].get_pixmap(dpi=crop_dpi)
        src = out / (png.stem + f"_{crop_dpi}dpi.png")
        pix.save(str(src))
    im = Image.open(src)
    W, H = im.size
    paths = []
    for r in range(rows):
        for c in range(cols):
            tile = im.crop((c * W // cols, r * H // rows, (c + 1) * W // cols, (r + 1) * H // rows))
            p = out / f"{png.stem}_crop_r{r + 1}c{c + 1}.png"
            tile.save(p)
            paths.append(p)
    return paths


def render_com(pptx: Path, out: Path, dpi: int, want_pdf: bool):
    import pythoncom
    import win32com.client
    from pptx import Presentation
    prs = Presentation(str(pptx))
    w_in, h_in = prs.slide_width / 914400.0, prs.slide_height / 914400.0
    wpx, hpx = int(round(w_in * dpi)), int(round(h_in * dpi))
    tmp = Path(tempfile.mkdtemp(prefix="ap_render_"))
    work = tmp / pptx.name
    shutil.copy2(pptx, work)
    pythoncom.CoInitialize()
    app = win32com.client.Dispatch("PowerPoint.Application")
    pres = None
    try:
        pres = app.Presentations.Open(str(work), True, False, False)   # ReadOnly, Untitled, WithWindow=False
        png = out / (pptx.stem + ".png")
        pres.Slides(1).Export(str(png), "PNG", wpx, hpx)
        pdf = None
        if want_pdf:
            pdf = out / (pptx.stem + ".pdf")
            pres.SaveAs(str(pdf), 32)
        return png, pdf
    finally:
        if pres is not None:
            pres.Close()
        shutil.rmtree(tmp, ignore_errors=True)


def render_soffice(pptx: Path, out: Path, dpi: int):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return None, None
    subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(out), str(pptx)], check=True, capture_output=True, timeout=300)
    pdf = out / (pptx.stem + ".pdf")
    return render_pdf(pdf, out, dpi)[0], pdf


def render_pdf(pdf: Path, out: Path, dpi: int):
    import fitz
    doc = fitz.open(str(pdf))
    png = out / (pdf.stem + ".png")
    doc[0].get_pixmap(dpi=dpi).save(str(png))
    return png, pdf


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("file")
    ap.add_argument("--dpi", type=int, default=40)
    ap.add_argument("--crops")
    ap.add_argument("--crop-dpi", type=int, default=110)
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    src = Path(a.file).resolve()
    if not src.exists() or src.stat().st_size == 0:
        print(f"BLIND: {src} missing or empty")
        return 2
    out = Path(a.out).resolve() if a.out else src.parent / (src.stem + "_render")
    out.mkdir(parents=True, exist_ok=True)
    png = pdf = None
    notes = []
    if src.suffix.lower() == ".pdf":
        png, pdf = render_pdf(src, out, a.dpi)
    else:
        try:
            png, pdf = render_com(src, out, a.dpi, a.pdf or bool(a.crops))
        except Exception as e:                       # noqa: BLE001 - fall through to the next route, but say why
            notes.append(f"COM route failed: {type(e).__name__}: {e}")
            try:
                png, pdf = render_soffice(src, out, a.dpi)
            except Exception as e2:                  # noqa: BLE001
                notes.append(f"soffice route failed: {e2}")
    for n in notes:
        print("NOTE:", n)
    if png is None or not png.exists():
        print("BLIND: no render route available (PowerPoint COM and soffice both failed); install LibreOffice "
              "(journal-ppt/scripts/install_libreoffice_userland.sh) or open the file in PowerPoint and export a PNG by hand")
        return 2
    print("PNG:", png)
    if pdf is not None and pdf.exists():
        print("PDF:", pdf)
    if a.crops:
        for p in _crops(png, out, a.crops, src, a.crop_dpi, a.dpi, pdf):
            print("CROP:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
