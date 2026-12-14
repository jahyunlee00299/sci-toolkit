#!/usr/bin/env python3
"""figure_ai_tell_audit.py — catch what makes a rendered figure/thumbnail "look AI-made".

figure_lint.py checks the render SCRIPT statically. This tool checks what the reader
actually sees, which is where the "AI look" lives:

  PNG mode (any image, incl. PIL-composed thumbnails):
    default_palette   dominant colors match matplotlib tab10 / seaborn deep|muted|pastel
                      (dE2000 < 6) — the single strongest "template" tell
    tinted_background near-white but tinted canvas (#f5f8fc-style pastel card backgrounds)
    gradient          smooth luminance ramp across the background
    whitespace        > 60 % empty canvas (small hero, big frame)
    pastel_overload   most chromatic colors are high-lightness / low-chroma
    cvd_collision     two dominant colors collapse under deuteranopia (CAM02-UCS dE < 12)
    duplicate_panels  with --grid RxC: two cells are near-identical (dHash)

  Render mode (--render script.py): runs the matplotlib script with savefig patched and
    checks every saved figure for three defect classes a static lint cannot see:
    text_overlap           (tick labels, axis labels, panel letters, annotations, legend,
                            colorbar) — text vs text, `check_text_overlaps(fig)`
    text_graphics_overlap  a label sitting ON TOP of the data it annotates — a
                            legend box covering a busy line region, a band-caption buried
                            under the series it captions, an annotation leader line cutting
                            through contour isolines, donut-center text touching the wedges
                            — text vs plotted lines/patches/scatter/contour lines,
                            `check_text_graphics_overlaps(fig)`
    text_clipped           a clip_on=True text (typically an inline contour label) whose
                            box is not fully inside its own axes — the part outside never
                            renders, `check_text_clipping(fig)`
    Import any of the three to call it directly before savefig.

Exit code 0 = no HIGH finding, 1 otherwise.

Usage:
    python figure_ai_tell_audit.py out/old_render.png [more.png ...] [--grid 2x2] [--json]
    python figure_ai_tell_audit.py --render render_a.py [--json] [--save]
      (savefig is suppressed unless --save; files the script writes by other means are not)
"""
from __future__ import annotations

import json
import runpy
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
from PIL import Image

# Default categorical palettes that read as "untouched template".
DEFAULT_PALETTES = {
    "mpl_tab10": ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
                  "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"],
    "seaborn_deep": ["#4c72b0", "#dd8452", "#55a868", "#c44e52", "#8172b3",
                     "#937860", "#da8bc3", "#8c8c8c", "#ccb974", "#64b5cd"],
    "seaborn_muted": ["#4878d0", "#ee854a", "#6acc64", "#d65f5f", "#956cb4",
                      "#8c613c", "#dc7ec0", "#797979", "#d5bb67", "#82c6e2"],
    "seaborn_pastel": ["#a1c9f4", "#ffb482", "#8de5a1", "#ff9f9b", "#d0bbff",
                       "#debb9b", "#fab0e4", "#cfcfcf", "#fffea3", "#b9f2f0"],
}
# Deliberate color-blind-safe choice; tab10 blue sits dE 1.4 from Okabe-Ito blue, so a
# color that matches Okabe-Ito is never counted as a template default.
OKABE_ITO = ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7"]


def _hex_to_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=float)


def _rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB 0-255 (..., 3) -> CIELAB (D65)."""
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def _de2000(lab1: np.ndarray, lab2: np.ndarray) -> float:
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    if C1p * C2p == 0:
        dh = 0
    elif dh > 180:
        dh -= 360
    elif dh < -180:
        dh += 360
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lbp, Cbp = (L1 + L2) / 2, (C1p + C2p) / 2
    hsum = h1p + h2p
    if C1p * C2p == 0:
        hbp = hsum
    elif abs(h1p - h2p) > 180:
        hbp = (hsum + 360) / 2 if hsum < 360 else (hsum - 360) / 2
    else:
        hbp = hsum / 2
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp))
         + 0.32 * np.cos(np.radians(3 * hbp + 6)) - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cbp, 1 + 0.015 * Cbp * T
    Rt = (-2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7))
          * np.sin(np.radians(60 * np.exp(-((hbp - 275) / 25) ** 2))))
    return float(np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2
                         + Rt * (dCp / Sc) * (dHp / Sh)))


def dominant_colors(im: Image.Image, n: int = 16, min_share: float = 0.004) -> list[dict]:
    """Chromatic dominant colors (near-white / gray / black dropped)."""
    small = im.convert("RGB")
    small.thumbnail((500, 500))
    q = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = np.array(q.getpalette()[: n * 3], dtype=float).reshape(-1, 3)
    counts = np.bincount(np.asarray(q).ravel(), minlength=n)
    total = counts.sum()
    out = []
    for rgb, cnt in zip(pal, counts):
        if cnt / total < min_share:
            continue
        L, a, b = _rgb_to_lab(rgb)
        chroma = float(np.hypot(a, b))
        if chroma < 12:          # gray / black / white — not a palette choice
            continue
        out.append({"hex": "#%02x%02x%02x" % tuple(int(v) for v in rgb),
                    "share": round(float(cnt / total), 4), "L": round(float(L), 1),
                    "C": round(chroma, 1), "lab": (L, a, b)})
    return sorted(out, key=lambda d: -d["share"])


def _dhash(im: Image.Image, size: int = 16) -> np.ndarray:
    g = np.asarray(im.convert("L").resize((size + 1, size)), dtype=float)
    return (g[:, 1:] > g[:, :-1]).ravel()


def _content_crop(im: Image.Image) -> Image.Image:
    g = np.asarray(im.convert("L"))
    ys, xs = np.nonzero(g < 235)
    if ys.size < 50:
        return im
    return im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


def _cvd_deutan(rgb: np.ndarray) -> np.ndarray:
    try:
        from colorspacious import cspace_convert
        return np.clip(cspace_convert(rgb / 255.0, {"name": "sRGB1+CVD", "cvd_type": "deuteranomaly",
                                                     "severity": 100}, "sRGB1"), 0, 1) * 255
    except ImportError:  # Brettel-free fallback: Machado 2009 deuteranopia matrix (linear RGB)
        m = np.array([[0.367, 0.861, -0.228], [0.280, 0.673, 0.047], [-0.012, 0.043, 0.969]])
        return np.clip(rgb @ m.T, 0, 255)


def audit_png(path: Path, grid: tuple[int, int] | None = None) -> dict:
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im, dtype=float)
    lab = _rgb_to_lab(arr[::4, ::4])
    L, C = lab[..., 0], np.hypot(lab[..., 1], lab[..., 2])
    findings: list[dict] = []

    near_white = (L > 96) & (C < 3)
    tinted = (L > 90) & (C >= 2.5) & (C < 12)
    ws = float(near_white.mean())
    tint = float(tinted.mean())
    if tint > 0.15:
        findings.append({"rule": "tinted_background", "sev": "HIGH",
                         "msg": f"{tint:.0%} of canvas is a pastel-tinted near-white (card/gradient look). Use pure white."})
    bg = (L > 85) & (C < 12)
    rows = np.array([L[r][bg[r]].mean() if bg[r].sum() > 20 else np.nan for r in range(L.shape[0])])
    rows = rows[~np.isnan(rows)]
    if rows.size > 20:
        k = max(3, rows.size // 20)
        sm = np.convolve(rows, np.ones(k) / k, mode="valid")
        if sm.max() - sm.min() > 4 and np.mean(np.abs(np.diff(sm))) < 0.3:
            findings.append({"rule": "gradient", "sev": "MED",
                             "msg": f"background luminance ramps {sm.max() - sm.min():.1f} L* smoothly — gradient fill."})
    ink = ~((L > 94) & (C < 6))
    ys, xs = np.nonzero(ink)
    fill = 0.0
    if ys.size:
        fill = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1) / ink.size
    if fill < 0.70:
        findings.append({"rule": "whitespace", "sev": "MED",
                         "msg": f"content box covers only {fill:.0%} of the canvas — crop the margins."})

    doms = dominant_colors(im)
    hits = []
    oi_lab = [_rgb_to_lab(_hex_to_rgb(h)) for h in OKABE_ITO]
    for d in doms:
        if d["share"] < 0.005 or any(_de2000(np.array(d["lab"]), o) < 6 for o in oi_lab):
            continue
        for pname, pal in DEFAULT_PALETTES.items():
            for h in pal:
                de = _de2000(np.array(d["lab"]), _rgb_to_lab(_hex_to_rgb(h)))
                if de < 6:
                    hits.append((d["hex"], pname, h, round(de, 1), d["share"]))
    # A template palette shows as several DIFFERENT hues matching one default set;
    # shades of one hue (a colormap, APBS red/blue ramp) matching one entry are not it.
    by_pal: dict[str, set] = {}
    for _, p, h, *_ in hits:
        by_pal.setdefault(p, set()).add(h)
    if any(len(v) >= 2 for v in by_pal.values()):
        share = sum({h[0]: h[4] for h in hits}.values())
        findings.append({"rule": "default_palette", "sev": "HIGH" if share > 0.01 else "MED",
                         "msg": "dominant colors match untouched defaults: "
                                + ", ".join(f"{a}≈{p}:{b} (dE {d})" for a, p, b, d, _ in hits[:6])
                                + " — switch to Okabe-Ito / project SERIES_COLORS."})
    if len(doms) >= 3:
        pastel = [d for d in doms if d["L"] > 75 and d["C"] < 35]
        if len(pastel) / len(doms) > 0.5:
            findings.append({"rule": "pastel_overload", "sev": "MED",
                             "msg": f"{len(pastel)}/{len(doms)} chromatic colours are pastel — reads as UI template, not data."})
    top = doms[:6]
    if len(top) >= 2:
        sim = _cvd_deutan(np.array([_hex_to_rgb(d["hex"]) for d in top]))
        slab = _rgb_to_lab(sim)
        olab = [np.array(d["lab"]) for d in top]
        for i, j in combinations(range(len(top)), 2):
            if _de2000(olab[i], olab[j]) > 20 and _de2000(slab[i], slab[j]) < 12:
                findings.append({"rule": "cvd_collision", "sev": "MED",
                                 "msg": f"{top[i]['hex']} vs {top[j]['hex']} collapse under deuteranopia "
                                        f"(dE {_de2000(slab[i], slab[j]):.1f})."})
    if grid:
        r, c = grid
        H, W = arr.shape[:2]
        cells = [im.crop((j * W // c, i * H // r, (j + 1) * W // c, (i + 1) * H // r))
                 for i in range(r) for j in range(c)]
        hashes = [_dhash(_content_crop(x)) for x in cells]
        for i, j in combinations(range(len(cells)), 2):
            if np.mean(hashes[i] != hashes[j]) < 0.20:
                findings.append({"rule": "duplicate_panels", "sev": "HIGH",
                                 "msg": f"cell {i + 1} and cell {j + 1} are near-identical — a repeated panel."})
    return {"file": str(path), "size": list(im.size), "content_fill": round(fill, 3),
            "tinted_bg": round(tint, 3),
            "dominant": [{k: v for k, v in d.items() if k != "lab"} for d in doms[:8]],
            "findings": findings}


# ── render mode ─────────────────────────────────────────────────────────────
def _text_items(fig, pad_px: float = 1.0):
    """Visible, non-empty Text artists as (Text, padded display-coord Bbox, axes-or-None).

    Shared by every render-mode check below (text x text, text x graphics, clipping) so
    the "which text counts" rule — visible, non-empty, in-range tick labels only — is
    defined once. Out-of-range tick labels exist for every locator tick but are never
    drawn; including them would flag phantom overlaps against text that isn't there.
    """
    import matplotlib.text as mtext
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    skip: set[int] = set()
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            lo, hi = sorted(axis.get_view_interval())
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                loc = tick.get_loc()
                if loc is None or not (lo - 1e-9 * (hi - lo) <= loc <= hi + 1e-9 * (hi - lo)):
                    skip.update({id(tick.label1), id(tick.label2)})
    items = []
    for t in fig.findobj(mtext.Text):
        if id(t) in skip or not t.get_visible() or not t.get_text().strip():
            continue
        try:
            bb = t.get_window_extent(rend)
        except Exception:
            continue
        if bb.width < 1 or bb.height < 1:
            continue
        items.append((t, bb.expanded(1, 1).padded(-pad_px), t.axes))
    return items


def check_text_overlaps(fig, pad_px: float = 1.0) -> list[dict]:
    """Return pairs of visible, non-empty Text artists whose rendered boxes intersect."""
    items = [(t, bb, id(ax) if ax else None) for t, bb, ax in _text_items(fig, pad_px)]
    out = []
    def oblique(t) -> bool:
        return round(t.get_rotation()) % 90 != 0

    for (t1, b1, a1), (t2, b2, a2) in combinations(items, 2):
        # Axis-aligned boxes of two same-angle oblique labels (45° ticks) overlap while
        # the glyphs do not; a box test cannot judge them, so they are left out.
        if oblique(t1) and oblique(t2) and round(t1.get_rotation()) == round(t2.get_rotation()):
            continue
        if b1.overlaps(b2):
            ov = (min(b1.x1, b2.x1) - max(b1.x0, b2.x0)) * (min(b1.y1, b2.y1) - max(b1.y0, b2.y0))
            if ov <= 4:
                continue
            out.append({"a": t1.get_text()[:40], "b": t2.get_text()[:40], "overlap_px2": round(float(ov), 1),
                        "same_axes": a1 == a2})
    return out


# ── text x graphics ─────────────────────────────────────────────────
# check_text_overlaps only ever compares TEXT against TEXT. A label can be clean of every
# other label and still sit on top of the data it is meant to annotate — a legend box over
# a busy line region, a citation band label crossed by the series it's supposed to caption,
# a "base case" callout whose leader line cuts through several contour isolines, a donut
# center label wider than the hole it was drawn in. None of that is a text/text collision,
# so the check above cannot see it; this is the sibling check for text against the actual
# plotted marks.
def _dist_to_bbox(pts: np.ndarray, bbox) -> np.ndarray:
    """Vectorized point-in-bbox test (bbox is a matplotlib Bbox in the same display coords)."""
    return (pts[:, 0] >= bbox.x0) & (pts[:, 0] <= bbox.x1) & (pts[:, 1] >= bbox.y0) & (pts[:, 1] <= bbox.y1)


def _segment_hits_bbox(p0: np.ndarray, p1: np.ndarray, bbox) -> bool:
    """Liang-Barsky segment/rectangle intersection — catches a line that PASSES THROUGH a
    text box between two vertices, which a vertices-only test would miss (e.g. a 2-point
    annotation leader line, or a coarse polyline)."""
    x0, y0 = p0; x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    tmin, tmax = 0.0, 1.0
    for p, q in ((-dx, x0 - bbox.x0), (dx, bbox.x1 - x0), (-dy, y0 - bbox.y0), (dy, bbox.y1 - y0)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            if t > tmax:
                return False
            tmin = max(tmin, t)
        else:
            if t < tmin:
                return False
            tmax = min(tmax, t)
    return tmin <= tmax


def _path_polylines(path, transform) -> list:
    """Real, display-coord polylines from a matplotlib Path — never raw `.vertices`.

    A Path's raw `.vertices` array stores a dummy coordinate (matplotlib convention:
    (0, 0) in the patch's OWN pre-transform space) at every CLOSEPOLY code, because the
    codes array — not that stored value — is what the renderer actually uses to close the
    shape back to its subpath's start. Reading `.vertices` directly (as an earlier version
    of this check did) therefore invents a phantom vertex at the patch's local origin, and
    the segment from the last real vertex to that phantom point can slice straight across
    the shape — for a donut Wedge, straight through the hole where the center label sits,
    producing a false "text overlaps the wedge" finding even when the label never comes
    near the drawn ink. `Path.to_polygons()` resolves CLOSEPOLY the same way the renderer
    does (back to the subpath's actual first vertex) and returns each subpath separately,
    so a bogus cross-subpath segment can't form either.
    """
    try:
        return [np.asarray(poly) for poly in path.to_polygons(transform, closed_only=False) if len(poly)]
    except Exception:
        return []


def _axes_data_artists(ax):
    """(kind, artist, [display-coord polyline, ...]) for the DATA marks a text label could
    collide with: plotted lines, opaque patches (bars, wedges — NOT a semi-transparent
    axvspan/axhspan highlight band, which is decoration, not data), scatter offsets, and
    unfilled contour lines. Excludes: annotation leader arrows (FancyArrowPatch — meant to
    touch its own text by construction), legend handle icons (children of the Legend
    artist, never registered on ax.patches/ax.lines), and filled backgrounds (contourf,
    pcolormesh/imshow, colorbar) which are not iterable point sets and are skipped by the
    try/except below.
    """
    import matplotlib.patches as mpatches
    import matplotlib.collections as mcoll
    try:
        import matplotlib.contour as mcontour
    except Exception:
        mcontour = None
    out = []
    for ln in ax.get_lines():
        polys = _path_polylines(ln.get_path(), ln.get_transform())
        if polys:
            out.append(("line", ln, polys))
    for p in ax.patches:
        if isinstance(p, mpatches.FancyArrowPatch):
            continue
        alpha = p.get_alpha()
        if alpha is not None and alpha < 0.5:
            continue  # a translucent axvspan/axhspan-style highlight band, not a data mark
        # Patch.get_transform() is ALREADY the full patch_transform + data/axes composite
        # matplotlib sets when the patch is added — composing ax.transData again on top (as
        # an earlier version of this check did) double-transforms a Wedge (whose own
        # patch_transform is Identity) and silently produces garbage coordinates. Use
        # get_transform() alone.
        polys = _path_polylines(p.get_path(), p.get_transform())
        if polys:
            out.append(("patch", p, polys))
    for c in ax.collections:
        try:
            if mcontour is not None and isinstance(c, mcontour.ContourSet):
                if getattr(c, "filled", False):
                    continue  # contourf — a filled background, not a line/mark to protect
                tr = c.get_transform()
                polys = [poly for path in c.get_paths() for poly in _path_polylines(path, tr)]
                if polys:
                    out.append(("contour", c, polys))
            elif isinstance(c, mcoll.LineCollection):
                tr = c.get_transform()
                polys = [tr.transform(np.asarray(seg)) for seg in c.get_segments() if len(seg)]
                if polys:
                    out.append(("contour", c, polys))
            elif isinstance(c, mcoll.PathCollection):
                tr = c.get_offset_transform()
                pts = tr.transform(np.asarray(c.get_offsets()))
                if len(pts):
                    out.append(("scatter", c, [pts]))
            # QuadMesh (pcolormesh/imshow-like) and filled PolyCollection are backgrounds —
            # not handled by any branch above, so they fall through untouched.
        except Exception:
            continue
    return out


def check_text_graphics_overlaps(fig, pad_px: float = 1.0) -> list[dict]:
    """Flag a text label whose box sits on top of a DATA mark in the same figure.

    A text with a known `text.axes` (an `ax.legend()` label, a contour inline label, a
    donut-center annotation — checked empirically: `ax.legend()` DOES set each
    label Text's `.axes` to the parent axes) is tested ONLY against that one axes, exactly
    like the text/text check above — this matters because two adjacent subplots in a tight
    grid can have window extents that overlap by a pixel or two, and without this
    restriction a legend label in panel (a) could spuriously "hit" a line living in
    neighboring panel (b). A text with `text.axes is None` — checked empirically: this is
    what `fig.legend(...)` (a figure-level legend shared across several panels, e.g. the
    donut legend below two pie panels) actually does to its labels — falls back to every
    axes whose window extent spatially overlaps the text's own box, since there is no
    `.axes` to key off and the legend can legitimately sit over any one of the panels below it.
    """
    ax_bboxes = {ax: ax.get_window_extent() for ax in fig.axes}
    ax_artists = {ax: _axes_data_artists(ax) for ax in fig.axes}
    findings = []
    seen: set[tuple] = set()
    for t, bb, t_ax in _text_items(fig, pad_px):
        label = t.get_text()[:40]
        candidates = [t_ax] if t_ax is not None else list(ax_bboxes)
        for ax in candidates:
            # `ax.inset_axes(...)` is a real child Axes and its own texts report
            # that axes via `.axes` — but on some matplotlib versions it is not
            # reachable through `fig.axes` (parented under the host axes instead
            # of registered top-level), so it never made it into `ax_bboxes`/
            # `ax_artists` above. Compute its bbox/artists lazily on first sight
            # rather than crashing (a KeyError here on a script using
            # `ax.inset_axes` for a zoomed sub-panel).
            if ax not in ax_bboxes:
                ax_bboxes[ax] = ax.get_window_extent()
                ax_artists[ax] = _axes_data_artists(ax)
            axbb = ax_bboxes[ax]
            if not axbb.overlaps(bb):
                continue
            for kind, artist, polys in ax_artists[ax]:
                hit = False
                for pts in polys:
                    if _dist_to_bbox(pts, bb).any():
                        hit = True
                        break
                    if kind != "scatter":
                        for p0, p1 in zip(pts[:-1], pts[1:]):
                            if _segment_hits_bbox(p0, p1, bb):
                                hit = True
                                break
                    if hit:
                        break
                if hit:
                    key = (id(t), kind, id(artist))
                    if key in seen:
                        continue
                    seen.add(key)
                    artist_lab = artist.get_label() if hasattr(artist, "get_label") else ""
                    artist_lab = artist_lab if artist_lab and not str(artist_lab).startswith("_") else kind
                    findings.append({"rule": "text_graphics_overlap", "sev": "HIGH",
                                     "msg": f"'{label}' overlaps {kind} data ({artist_lab})"})
                    break
    return findings


def check_text_clipping(fig, pad_px: float = 1.0) -> list[dict]:
    """Flag a text whose box is not fully inside its own axes AND actually has a clip
    region set — the part outside is not drawn at all, so this is the "clipped at the axes
    edge" defect.

    `get_clip_on()` alone is NOT sufficient evidence: `Artist.__init__` defaults clip_on to
    True for every artist (panel-letter titles included), but clipping only has an effect
    once a `clip_box` or `clip_path` is actually assigned — which matplotlib does for
    `ax.clabel()`'s inline contour labels specifically, but not for an ordinary title/text
    positioned in axes-fraction coordinates. Checked empirically: a panel-letter
    title from `ax.set_title(loc='left')` has `clip_on=True` but `clip_box=None` and is
    never actually clipped even when it sits in the margin above the axes — flagging on
    clip_on alone produced a false "(a)/(b)/(c)/(d) clipped" on every panel letter in every
    figure. Require a real clip region before treating the axes-boundary test as meaningful."""
    findings = []
    eps = 0.5
    for t, bb, ax in _text_items(fig, pad_px):
        if ax is None or not t.get_clip_on():
            continue
        if t.get_clip_box() is None and t.get_clip_path() is None:
            continue
        axbb = ax.get_window_extent()
        if bb.x0 < axbb.x0 - eps or bb.x1 > axbb.x1 + eps or bb.y0 < axbb.y0 - eps or bb.y1 > axbb.y1 + eps:
            findings.append({"rule": "text_clipped", "sev": "MED",
                             "msg": f"'{t.get_text()[:40]}' bbox extends past its axes with "
                                    "clip_on=True — the part outside is visually cut off."})
    return findings


def audit_render(script: Path, keep_saves: bool = False) -> dict:
    """Run a render script and check every figure it saves.

    savefig becomes a no-op unless keep_saves, so an audit never overwrites outputs.
    Other files the script writes itself (captions, JSON) are NOT intercepted — run
    it in a worktree, or check `git status` afterwards (a caption was once rewritten this way).
    """
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    orig = Figure.savefig
    report: list[dict] = []

    def patched(self, fname, *a, **k):
        report.append({"saved": str(fname), "overlaps": check_text_overlaps(self),
                       "graphics_overlaps": check_text_graphics_overlaps(self),
                       "clipped": check_text_clipping(self)})
        return orig(self, fname, *a, **k) if keep_saves else None

    Figure.savefig = patched
    sys.path.insert(0, str(script.parent))
    old_argv = sys.argv
    sys.argv = [str(script)]
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        Figure.savefig = orig
        sys.argv = old_argv
    findings = [{"rule": "text_overlap", "sev": "HIGH",
                 "msg": f"{Path(r['saved']).name}: '{o['a']}' × '{o['b']}' ({o['overlap_px2']} px²)"}
                for r in report for o in r["overlaps"]]
    findings += [{"rule": g["rule"], "sev": g["sev"], "msg": f"{Path(r['saved']).name}: {g['msg']}"}
                 for r in report for g in r["graphics_overlaps"]]
    findings += [{"rule": g["rule"], "sev": g["sev"], "msg": f"{Path(r['saved']).name}: {g['msg']}"}
                 for r in report for g in r["clipped"]]
    return {"file": str(script), "saves": len(report), "findings": findings}


def _print(r: dict) -> None:
    print(f"\n== {r['file']}")
    if r.get("error"):
        print(f"   [SKIP] {r['error']}")
        return
    if "dominant" in r:
        print("   dominant: " + " ".join(f"{d['hex']}({d['share']:.0%})" for d in r["dominant"]))
    if not r["findings"]:
        print("   OK — no AI-tell findings")
    for f in r["findings"]:
        print(f"   [{f['sev']}] {f['rule']}: {f['msg']}")


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    grid = None
    if "--grid" in argv:
        g = argv[argv.index("--grid") + 1]
        grid = tuple(int(x) for x in g.lower().split("x"))
    results = []
    if "--render" in argv:
        results.append(audit_render(Path(argv[argv.index("--render") + 1]).resolve(),
                                    keep_saves="--save" in argv))
    skip = {"--json", "--grid", "--render", "--save"}
    files = [a for i, a in enumerate(argv) if a not in skip and (i == 0 or argv[i - 1] not in ("--grid", "--render"))]
    for f in files:
        # A missing path (an unexpanded glob with no matches, a typo) or a file PIL can't
        # decode (a non-image) should report the problem, not crash with a raw traceback —
        # this is one of the documented refutation cases (SKILL.md "Known false-positive
        # shapes"): "an empty folder or a non-image file... report 'nothing to audit'."
        p = Path(f)
        if not p.is_file():
            results.append({"file": str(p), "size": None, "findings": [],
                            "error": "not a file — nothing to audit"})
            continue
        try:
            results.append(audit_png(p, grid))
        except Exception as exc:
            results.append({"file": str(p), "size": None, "findings": [],
                            "error": f"unreadable as an image ({exc.__class__.__name__}) — nothing to audit"})
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        for r in results:
            _print(r)
    return 1 if any(f["sev"] == "HIGH" for r in results for f in r["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
