# -*- coding: utf-8 -*-
"""
Reusable cascade renderer for publication-quality enzymatic cascade figures.

API
---
draw_cascade(steps, out_path, title="", figsize=(13, 5))
  steps : list of dict, each describing one reaction panel:
      sub        : SMILES str OR ('text', 'TeX label')
      prod       : SMILES str OR ('text', 'TeX label')
      enzyme     : str (printed near reaction arrow)
      cof_in     : str  (cofactor IN, e.g. 'NAD$^{+}$')
      cof_out    : str  (cofactor OUT, e.g. 'NADH')
      reverse    : bool (reverse the reaction arrow horizontally)
      cof_side   : 'above' or 'below' (where the cofactor curve sits)
      show_cof   : True/False — show cofactor labels for this panel
      y          : vertical center of this panel
"""
import io
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.image as mpimg
from matplotlib.patches import FancyArrowPatch
from matplotlib.path import Path as MplPath
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
import numpy as np
from PIL import Image, ImageChops

# ---------- unified style constants ----------
ARROW_LW          = 1.6     # uniform line width for ALL arrows (reaction + cofactor)
ARROW_HEAD_SCALE  = 16      # reaction arrow head size
COFACTOR_LW       = 1.6     # SAME as reaction arrow (one weight for all arrows)
COFACTOR_HEAD_LEN = 9
COFACTOR_HEAD_W   = 5
DPI               = 350     # render resolution
FS_TITLE      = 15           # bold title; sits above the scheme
FS_ENZYME     = 12           # main productive-line enzyme name above arrow
FS_ENZYME_AUX = 10           # auxiliary / regeneration enzyme name (smaller)
FS_COF        = 12           # shared cofactor band labels (NAD+/NADH/...)
FS_SIDE       = 10           # side-curve byproduct labels (Pi, CO2, ...)
FS_TEXT_SPEC  = 17           # text-only species (glucose, G6P, ATP, ...)
FONT_FAMILY   = "Arial"


from rdkit import Chem
from rdkit.Chem import AllChem, Draw
from rdkit.Chem.Draw import rdMolDraw2D


# ---------- molecule rendering ----------
def _autocrop(img: Image.Image, pad: int = 12,
              keep_transparent: bool = False) -> Image.Image:
    """Trim margin around the molecule.

    Default (opaque): RDKit writes a fully opaque white background, so we detect
    the molecule via RGB difference from white and pad with a transparent border.

    keep_transparent=True: the canvas itself is already transparent (alpha 0
    background) — crop on the alpha channel and DO NOT fill white, so the molecule
    sits cleanly over a colored panel.
    """
    if keep_transparent:
        rgba = img.convert("RGBA")
        bbox = rgba.getchannel("A").getbbox()
        if bbox is None:
            return rgba
        cropped = rgba.crop(bbox)
        w, h = cropped.size
        padded = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (255, 255, 255, 0))
        padded.paste(cropped, (pad, pad), cropped)
        return padded
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, (255, 255, 255))
    diff = ImageChops.difference(rgb, bg)
    bbox = diff.getbbox()
    if bbox is None:
        return img.convert("RGBA")
    rgba = img.convert("RGBA")
    cropped = rgba.crop(bbox)
    w, h = cropped.size
    padded = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (255, 255, 255, 0))
    padded.paste(cropped, (pad, pad), cropped)
    return padded


MOL_CANVAS    = (1400, 950)    # large canvas → high pixel density (publication)
MOL_BOND_PX   = 70             # fixedBondLength in px
MOL_LINE_W    = 6              # thick bonds — strong at print scale
MOL_FONT      = 34             # atom-label font (OH / =O) locked large & legible
MOL_LBL_PAD   = 0.10           # extra padding around atom labels
MOL_PAD       = 24             # transparent margin after autocrop


def draw_mol(smi: str, transparent_bg: bool = False) -> Image.Image:
    """Monochrome publication rendering on a LARGE fixed canvas.

    History: flexiCanvas (-1,-1) gave ~130x64 px blurry bitmaps; ACS1996Mode kept
    the label:bond ratio but at our display scale the OH/=O labels shrank to a few
    px and vanished.  Manual styling (no ACS1996Mode) with big fixedBondLength,
    thick bondLineWidth and a locked large min/maxFontSize gives crisp, bold
    structures with clearly readable OH / =O labels and stereo wedges.  The cropped
    molecule is ~600x340 px; _draw_species must only DOWN-scale it.

    transparent_bg=True drops the white canvas (sets RGBA bg alpha 0) so the
    molecule sits cleanly on a colored panel instead of inside a white box.
    """
    mol = Chem.MolFromSmiles(smi)
    if mol is None:
        raise ValueError(f"RDKit could not parse SMILES: {smi!r}")
    AllChem.Compute2DCoords(mol)
    d = rdMolDraw2D.MolDraw2DCairo(*MOL_CANVAS)
    opts = d.drawOptions()
    opts.clearBackground = True
    if transparent_bg:
        opts.setBackgroundColour((1, 1, 1, 0))
    opts.useBWAtomPalette()
    opts.fixedBondLength = MOL_BOND_PX
    opts.bondLineWidth = MOL_LINE_W
    opts.minFontSize = MOL_FONT
    opts.maxFontSize = MOL_FONT
    opts.additionalAtomLabelPadding = MOL_LBL_PAD
    rdMolDraw2D.PrepareAndDrawMolecule(d, mol)
    d.FinishDrawing()
    raw = Image.open(io.BytesIO(d.GetDrawingText())).convert("RGBA")
    return _autocrop(raw, pad=MOL_PAD, keep_transparent=transparent_bg)


def _draw_species(ax, spec, x_center, y_center, zoom=None,
                  target_data_width=2.6, name=None, name_offset=0.8,
                  transparent_bg=False):
    """Place a molecule (or text) at (x_center, y_center).
    If `zoom` is None, auto-compute it so the molecule occupies exactly
    `target_data_width` data units horizontally.
    If `name` is given, a centered compound-name label is drawn `name_offset`
    data units BELOW the species.
    transparent_bg=True renders the molecule with no white box (for colored
    panels). Returns half-width in data units.
    """
    if isinstance(spec, tuple) and spec[0] == "text":
        ax.text(x_center, y_center, spec[1], ha="center", va="center",
                fontsize=FS_TEXT_SPEC, family=FONT_FAMILY, color="black",
                zorder=2)
        if name is not None and spec[1] != name:
            ax.text(x_center, y_center - name_offset, name,
                    ha="center", va="top",
                    fontsize=FS_TEXT_SPEC - 2, family=FONT_FAMILY,
                    color="black", zorder=2)
        # Approximate half-width: 0.6 × number of chars × (FS_TEXT_SPEC pt → data units)
        # Using rough conversion: 1pt ≈ figure.dpi / 72 px
        fig = ax.figure
        approx_px = len(spec[1]) * FS_TEXT_SPEC * (fig.dpi / 72.0) * 0.5
        p0 = ax.transData.transform((0, 0))
        p1 = ax.transData.transform((1, 0))
        px_per_data = abs(p1[0] - p0[0])
        return (approx_px / px_per_data) / 2
    else:
        img = draw_mol(spec, transparent_bg=transparent_bg)
        fig = ax.figure
        # Compute zoom WITHOUT calling fig.canvas.draw() — use the axes' current
        # transData (already valid after set_xlim/set_ylim).  This avoids ghost
        # artifacts that appeared when draw() was triggered between adds.
        if zoom is None:
            p0 = ax.transData.transform((0, 0))
            p1 = ax.transData.transform((1, 0))
            px_per_data = abs(p1[0] - p0[0])
            target_px = target_data_width * px_per_data
            zoom = target_px / (img.width * (fig.dpi / 72.0))
        arr = np.array(img)
        oi = OffsetImage(arr, zoom=zoom, interpolation="lanczos")
        ab = AnnotationBbox(oi, (x_center, y_center),
                            xycoords="data",
                            frameon=False, pad=0.0, zorder=2,
                            box_alignment=(0.5, 0.5),
                            annotation_clip=False)
        ax.add_artist(ab)
        # Draw compound name clear below the structure
        if name:
            # molecule display height in px = img.height * zoom * (dpi/72)
            px_h = img.height * zoom * (fig.dpi / 72.0)
            p0y = ax.transData.transform((0, 0))[1]
            p1y = ax.transData.transform((0, 1))[1]
            px_per_data_y = abs(p1y - p0y)
            img_h_data = px_h / px_per_data_y
            ax.text(x_center, y_center - img_h_data / 2 - 0.35, name,
                    ha="center", va="top",
                    fontsize=FS_TEXT_SPEC - 2, family=FONT_FAMILY,
                    color="black", zorder=2)
        # Return half-width in data units, computed analytically
        px_w = img.width * zoom * (fig.dpi / 72.0)
        p0 = ax.transData.transform((0, 0))
        p1 = ax.transData.transform((1, 0))
        px_per_data = abs(p1[0] - p0[0])
        return (px_w / px_per_data) / 2


def reaction_arrow_between(ax, x_left_mol, half_w_left,
                           x_right_mol, half_w_right, y,
                           gap=0.30, reverse=False):
    """Draw a reaction arrow that starts `gap` beyond the right edge of the
    LEFT molecule and ends `gap` before the left edge of the RIGHT molecule.
    Returns (x0, x1, mid) for placing enzyme labels / cofactor arcs.
    """
    x0 = x_left_mol + half_w_left + gap
    x1 = x_right_mol - half_w_right - gap
    reaction_arrow(ax, x0, x1, y, reverse=reverse)
    return x0, x1, (x0 + x1) / 2


# ---------- arrows ----------
def reaction_arrow(ax, x0, x1, y, reverse=False, equilibrium=False,
                   gap=0.12):
    """Uniform reaction arrow — same lw and head size everywhere.

    equilibrium=True draws TWO offset half-headed harpoons (⇌) for reversible
    isomerization / epimerization steps; otherwise a single full arrow (→) for
    irreversible / thermodynamically-trapped steps.
    """
    if equilibrium:
        # forward harpoon slightly above center, reverse slightly below
        dy = gap
        ax.add_patch(FancyArrowPatch(
            (x0, y + dy), (x1, y + dy), arrowstyle="-|>",
            mutation_scale=ARROW_HEAD_SCALE * 0.8, color="black",
            lw=ARROW_LW, shrinkA=0, shrinkB=0, zorder=3))
        ax.add_patch(FancyArrowPatch(
            (x1, y - dy), (x0, y - dy), arrowstyle="-|>",
            mutation_scale=ARROW_HEAD_SCALE * 0.8, color="black",
            lw=ARROW_LW, shrinkA=0, shrinkB=0, zorder=3))
        return
    s, e = ((x1, y), (x0, y)) if reverse else ((x0, y), (x1, y))
    ax.add_patch(FancyArrowPatch(
        s, e, arrowstyle="-|>", mutation_scale=ARROW_HEAD_SCALE,
        color="black", lw=ARROW_LW, shrinkA=0, shrinkB=0, zorder=3,
    ))


def cofactor_arc(ax, x_left, x_right, y_base, arc_height=0.5, side="above",
                 color="black", lw=None):
    if lw is None:
        lw = COFACTOR_LW
    y_label = y_base + arc_height if side == "above" else y_base - arc_height
    dy = y_label - y_base
    ctrl_y = y_base - dy / 3.0
    bow_x = (x_right - x_left) * 0.15
    c1 = (x_left + bow_x, ctrl_y)
    c2 = (x_right - bow_x, ctrl_y)
    verts = [(x_left, y_label), c1, c2, (x_right, y_label)]
    codes = [MplPath.MOVETO, MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4]
    path = MplPath(verts, codes)
    arrow = FancyArrowPatch(
        path=path,
        arrowstyle="-|>,head_length=8,head_width=5",
        mutation_scale=1, color=color, lw=lw, zorder=4,
    )
    arrow.set_fill(True)
    arrow.set_facecolor(color)
    ax.add_patch(arrow)
    return y_label


def add_label(ax, x, y, text, size=None, color="black", ha="center", va="bottom"):
    if size is None:
        size = FS_COF
    ax.text(x, y, text, color=color, fontsize=size, ha=ha, va=va,
            family=FONT_FAMILY, zorder=5)


# ---------- two-step productive line: A → B → C on one row ----------
def two_step_line(ax, species_A, species_B, species_C,
                  enz1, enz2, y,
                  cof_in1, cof_out1, cof_side1,
                  cof_in2, cof_out2, cof_side2,
                  show_cof1=False, show_cof2=False,
                  positions=None,
                  name_A=None, name_B=None, name_C=None):
    """One horizontal row holding three species (A, B, C) linked by two
    reaction arrows: A→B (enzyme enz1, cofactor pair 1) and B→C (enz2, pair 2).

    species_X : SMILES str OR ('text', 'TeX label')
    name_X    : optional compound-name label drawn below the species
    positions : dict with x positions (overrides defaults)
    """
    p = dict(xA=1.5, xB=6.0, xC=10.5,
             a1_x0=3.3, a1_x1=4.3,
             a2_x0=7.8, a2_x1=8.8)
    if positions:
        p.update(positions)

    _draw_species(ax, species_A, p["xA"], y, target_data_width=2.6, name=name_A)
    _draw_species(ax, species_B, p["xB"], y, target_data_width=2.6, name=name_B)
    _draw_species(ax, species_C, p["xC"], y, target_data_width=2.6, name=name_C)

    # Reaction arrow 1 (A → B)
    reaction_arrow(ax, p["a1_x0"], p["a1_x1"], y)
    # Reaction arrow 2 (B → C)
    reaction_arrow(ax, p["a2_x0"], p["a2_x1"], y)

    out = {}
    for tag, (x0, x1, enz, cin, cout, side, show) in [
        ("a1", (p["a1_x0"], p["a1_x1"], enz1, cof_in1, cof_out1, cof_side1, show_cof1)),
        ("a2", (p["a2_x0"], p["a2_x1"], enz2, cof_in2, cof_out2, cof_side2, show_cof2)),
    ]:
        pad = (x1 - x0) * 0.10
        x_arc_L = x0 + pad
        x_arc_R = x1 - pad
        y_label = None
        if cin or cout:
            y_label = cofactor_arc(ax, x_arc_L, x_arc_R, y,
                                   arc_height=0.45, side=side)
            if show:
                if side == "above":
                    add_label(ax, x_arc_L, y_label + 0.08, cin,  va="bottom")
                    add_label(ax, x_arc_R, y_label + 0.08, cout, va="bottom")
                else:
                    add_label(ax, x_arc_L, y_label - 0.08, cin,  va="top")
                    add_label(ax, x_arc_R, y_label - 0.08, cout, va="top")
        # Enzyme label opposite cofactor curve
        enz_y = y - 0.22 if side == "above" else y + 0.22
        enz_va = "top" if side == "above" else "bottom"
        ax.text((x0 + x1) / 2, enz_y, enz, ha="center", va=enz_va,
                fontsize=FS_ENZYME, family=FONT_FAMILY,
                color="black", zorder=5)
        out[tag] = dict(x_arc_L=x_arc_L, x_arc_R=x_arc_R, y_label=y_label)
    return out


# ---------- one panel ----------
def panel(ax, step, x_left_mol=0.9, x_right_mol=5.1,
          arrow_x0=2.2, arrow_x1=3.8):
    y = step["y"]
    _draw_species(ax, step["sub"],  x_left_mol, y)
    _draw_species(ax, step["prod"], x_right_mol, y)
    reaction_arrow(ax, arrow_x0, arrow_x1, y, reverse=step.get("reverse", False))

    pad = (arrow_x1 - arrow_x0) * 0.10
    x_arc_L = arrow_x0 + pad
    x_arc_R = arrow_x1 - pad
    side = step.get("cof_side", "above")

    # If no cofactor for this step, skip the cofactor curve entirely
    y_label = None
    if step.get("cof_in") or step.get("cof_out"):
        y_label = cofactor_arc(ax, x_arc_L, x_arc_R, y, arc_height=0.45, side=side)

        if step.get("show_cof", True):
            if side == "above":
                add_label(ax, x_arc_L, y_label + 0.08, step["cof_in"],  va="bottom")
                add_label(ax, x_arc_R, y_label + 0.08, step["cof_out"], va="bottom")
            else:
                add_label(ax, x_arc_L, y_label - 0.08, step["cof_in"],  va="top")
                add_label(ax, x_arc_R, y_label - 0.08, step["cof_out"], va="top")

    # Enzyme label opposite the cofactor curve
    enz_y = y - 0.20 if side == "above" else y + 0.20
    enz_va = "top" if side == "above" else "bottom"
    ax.text((arrow_x0 + arrow_x1) / 2, enz_y, step["enzyme"],
            ha="center", va=enz_va, fontsize=FS_ENZYME, family=FONT_FAMILY,
            color="black", zorder=5)

    return {"x_arc_L": x_arc_L, "x_arc_R": x_arc_R, "y_label": y_label}


# ---------- top-level driver ----------
def draw_cascade(steps, out_path, title="", figsize=(13, 5),
                 ylim=(-1.7, 1.7), xlim=(-0.2, 6.2), shared_cof_band=None):
    """If shared_cof_band is a dict {y, x_left, x_right, in, out},
    NAD+/NADH labels are drawn there instead of inside each panel."""
    fig, ax = plt.subplots(figsize=figsize, dpi=200)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.axis("off")

    if title:
        fig.text(0.04, 0.94, title, fontsize=FS_TITLE, family=FONT_FAMILY,
                 weight="bold")

    for s in steps:
        panel(ax, s)

    if shared_cof_band is not None:
        bands = shared_cof_band if isinstance(shared_cof_band, list) else [shared_cof_band]
        for b in bands:
            add_label(ax, b["x_left"], b["y"], b["in"],  size=FS_COF, va="center")
            add_label(ax, b["x_right"], b["y"], b["out"], size=FS_COF, va="center")

    try:
        fig.savefig(out_path, dpi=300, bbox_inches="tight", facecolor="white")
    finally:
        plt.close(fig)
    print("OK", out_path)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
