"""qc_model.py - read a poster .pptx into a flat model (text shapes with resolved runs, pictures, frames, sections).

Geometry is absolute (groups flattened), in cm. Run sizes are resolved through rPr, the shape lstStyle and the
presentation defaultTextStyle; a run that still has no size is counted, never guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

EMU_CM = 360000.0
HANGUL = re.compile(r"[ᄀ-ᇿ㄰-㆏가-힯]")
CAPTION_RE = re.compile(r"^\s*(Fig(?:ure|s)?|Scheme|Table)\b\.?\s*(\d+)", re.I)
HEAD_RE = re.compile(r"^\s*(abstract|introduction|results?|conclusions?|references?|methods?|acknowledg\w*)\s*$", re.I)


@dataclass
class Run:
    t: str
    pt: float | None
    b: bool
    i: bool
    u: bool
    base: int | None
    latin: str | None
    ea: str | None


@dataclass
class TS:
    sh: object
    name: str
    ap: tuple | None
    x: float
    y: float
    w: float
    h: float
    z: int
    paras: list = field(default_factory=list)
    wrap: bool = True
    insets: tuple = (0.254, 0.127, 0.254, 0.127)
    line_spacing: float = 1.0
    role: str | None = None
    section: str | None = None

    @property
    def text(self) -> str:
        return "\n".join("".join(r.t for r in p) for p in self.paras)

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


@dataclass
class Pic:
    sh: object
    name: str
    ap: tuple | None
    x: float
    y: float
    w: float
    h: float
    z: int
    px: tuple | None
    vis_px: tuple | None
    ctype: str
    kind: str = "data"
    section: str | None = None


@dataclass
class Model:
    prs: object
    W: float
    H: float
    texts: list
    pics: list
    frames: list                 # (x, y, w, h, name)
    stale: int
    total_runs: int
    unresolved_runs: int
    sections_how: str = "none"
    section_order: list = field(default_factory=list)


def parse_ap(name: str):
    if name and name.startswith("AP|"):
        p = name.split("|")
        if len(p) >= 4:
            return (p[1], p[2], p[3])
    return None


def _flatten(shapes, ox=0, oy=0, sx=1.0, sy=1.0, out=None):
    out = out if out is not None else []
    for sh in shapes:
        try:
            l, t, w, h = sh.left, sh.top, sh.width, sh.height
        except Exception:
            continue
        if l is None or w is None:
            continue
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            xfrm = sh._element.find(qn("p:grpSpPr")).find(qn("a:xfrm"))
            chOff, chExt = xfrm.find(qn("a:chOff")), xfrm.find(qn("a:chExt"))
            cx, cy = int(chExt.get("cx")) or 1, int(chExt.get("cy")) or 1
            gsx, gsy = w / cx * sx, h / cy * sy
            _flatten(sh.shapes, ox + l * sx - int(chOff.get("x")) * gsx, oy + t * sy - int(chOff.get("y")) * gsy, gsx, gsy, out)
            continue
        out.append((sh, ox + l * sx, oy + t * sy, w * sx, h * sy))
    return out


def _default_sz(prs, lvl: int):
    el = prs._element.find(qn("p:defaultTextStyle"))
    if el is None:
        return None
    pp = el.find(qn(f"a:lvl{lvl}pPr"))
    d = pp.find(qn("a:defRPr")) if pp is not None else None
    return int(d.get("sz")) / 100.0 if d is not None and d.get("sz") else None


def _resolve(prs, r_el, p_el, tx_el):
    rPr = r_el.find(qn("a:rPr")) if r_el is not None else None
    pPr = p_el.find(qn("a:pPr"))
    lvl = int(pPr.get("lvl", 0)) + 1 if pPr is not None else 1
    sz = rPr.get("sz") if rPr is not None else None
    if sz:
        return int(sz) / 100.0
    if tx_el is not None:
        ls = tx_el.find(qn("a:lstStyle"))
        if ls is not None:
            lp = ls.find(qn(f"a:lvl{lvl}pPr"))
            d = lp.find(qn("a:defRPr")) if lp is not None else None
            if d is not None and d.get("sz"):
                return int(d.get("sz")) / 100.0
    d = pPr.find(qn("a:defRPr")) if pPr is not None else None
    if d is not None and d.get("sz"):
        return int(d.get("sz")) / 100.0
    return _default_sz(prs, lvl)


def _runs_of(prs, tx_el):
    paras, total, unres = [], 0, 0
    for p_el in tx_el.findall(qn("a:p")):
        runs = []
        for ch in p_el:
            tag = etree.QName(ch).localname
            if tag in ("r", "fld"):
                t = ch.findtext(qn("a:t")) or ""
                rPr = ch.find(qn("a:rPr"))
                lat = rPr.find(qn("a:latin")) if rPr is not None else None
                ea = rPr.find(qn("a:ea")) if rPr is not None else None
                pt = _resolve(prs, ch, p_el, tx_el)
                if t.strip():
                    total += 1
                    unres += pt is None
                base = rPr.get("baseline") if rPr is not None else None
                runs.append(Run(t, pt, bool(rPr is not None and rPr.get("b") in ("1", "true")),
                                bool(rPr is not None and rPr.get("i") in ("1", "true")),
                                bool(rPr is not None and rPr.get("u") not in (None, "none")),
                                int(base) if base else None,
                                lat.get("typeface") if lat is not None else None,
                                ea.get("typeface") if ea is not None else None))
            elif tag == "br":
                runs.append(Run("\n", None, False, False, False, None, None, None))
        paras.append(runs)
    return paras, total, unres


def _is_stale(sh) -> bool:
    if sh.shape_type != MSO_SHAPE_TYPE.AUTO_SHAPE or sh.has_text_frame and sh.text_frame.text.strip():
        return False
    spPr = sh._element.find(qn("p:spPr"))
    if spPr is None:
        return False
    nofill = spPr.find(qn("a:noFill")) is not None
    ln = spPr.find(qn("a:ln"))
    noline = ln is None or ln.find(qn("a:noFill")) is not None
    return nofill and noline


def _is_frame(sh, W, w_cm, h_cm) -> bool:
    if sh.shape_type not in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.TEXT_BOX):
        return False
    spPr = sh._element.find(qn("p:spPr"))
    ln = spPr.find(qn("a:ln")) if spPr is not None else None
    if ln is None or ln.find(qn("a:solidFill")) is None:
        return False
    fill_ok = spPr.find(qn("a:noFill")) is not None or spPr.find(qn("a:solidFill")) is not None
    return fill_ok and w_cm >= 0.75 * W and h_cm >= 2.5


def load_model(path) -> Model:
    prs = Presentation(str(path))
    W, H = prs.slide_width / EMU_CM, prs.slide_height / EMU_CM
    texts, pics, frames = [], [], []
    stale = total = unres = 0
    slide = prs.slides[0]
    for z, (sh, l, t, w, h) in enumerate(_flatten(slide.shapes)):
        x, y, wc, hc = l / EMU_CM, t / EMU_CM, w / EMU_CM, h / EMU_CM
        name = sh.name or ""
        ap = parse_ap(name)
        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            try:
                iw, ih = sh.image.size
                ct = sh.image.content_type
            except Exception:
                iw = ih = None
                ct = "unknown"
            vis = (iw * max(1 - sh.crop_left - sh.crop_right, 1e-6), ih * max(1 - sh.crop_top - sh.crop_bottom, 1e-6)) if iw else None
            pics.append(Pic(sh, name, ap, x, y, wc, hc, z, (iw, ih) if iw else None, vis, ct))
            continue
        if getattr(sh, "has_table", False) and sh.has_table:
            cy = y
            tbl = sh.table
            for ri, row in enumerate(tbl.rows):
                cx = x
                for ci, cell in enumerate(row.cells):
                    paras, tr, ur = _runs_of(prs, cell._tc.find(qn("a:txBody")))
                    total += tr; unres += ur
                    if any(r.t.strip() for p in paras for r in p):
                        ts = TS(sh, name, ap, cx / 1.0, cy, tbl.columns[ci].width / EMU_CM, row.height / EMU_CM, z, paras)
                        ts.role = ap[0] if ap else None
                        ts.section = ap[1] if ap else None
                        texts.append(ts)
                    cx += tbl.columns[ci].width / EMU_CM
                cy += row.height / EMU_CM
            continue
        if _is_stale(sh):
            stale += 1
            continue
        has_txt = sh.has_text_frame and sh.text_frame.text.strip()
        if _is_frame(sh, W, wc, hc):
            frames.append((x, y, wc, hc, name))
            if not has_txt:
                continue
        if sh.has_text_frame and sh.text_frame.text.strip():
            tx = sh._element.find(qn("p:txBody"))
            paras, tr, ur = _runs_of(prs, tx)
            total += tr; unres += ur
            bp = tx.find(qn("a:bodyPr"))
            ins = (int(bp.get("lIns", 91440)) / EMU_CM, int(bp.get("tIns", 45720)) / EMU_CM,
                   int(bp.get("rIns", 91440)) / EMU_CM, int(bp.get("bIns", 45720)) / EMU_CM) if bp is not None else (0.254, 0.127, 0.254, 0.127)
            ts = TS(sh, name, ap, x, y, wc, hc, z, paras, wrap=(bp is None or bp.get("wrap") != "none"), insets=ins)
            ts.role = ap[0] if ap else None
            ts.section = ap[1] if ap else None
            texts.append(ts)
    return Model(prs, W, H, texts, pics, sorted(frames, key=lambda f: f[1]), stale, total, unres)


def infer(model: Model, preset: dict) -> None:
    """Assign sections (AP names > heading text > geometry > UNRESOLVED) and roles for foreign posters."""
    order = list(preset.get("sections_default") or [])
    fr = model.frames
    ap_frames = [f for f in fr if parse_ap(f[4])]
    how = "ap-names" if any(t.ap for t in model.texts) else "none"
    if fr and order and len(fr) == len(order) and not ap_frames:
        how = "geometry"
        model.section_order = order
    elif ap_frames:
        model.section_order = [parse_ap(f[4])[1] for f in sorted(ap_frames, key=lambda f: f[1])]
        order = model.section_order
        fr = sorted(ap_frames, key=lambda f: f[1])
        how = "ap-names"
    elif fr and order:
        how = "UNRESOLVED"
    elif not fr and how == "none" and preset.get("sections_default") is not None:
        how = "UNRESOLVED"
    model.sections_how = how
    first_top = fr[0][1] - 1.5 if fr else model.H * 0.2
    for t in model.texts:
        if t.section is None:
            if how == "geometry":
                t.section = "header" if t.cy < first_top else next(
                    (order[i] for i, f in enumerate(fr) if f[0] - 1 <= t.cx <= f[0] + f[2] + 1 and f[1] - 0.5 <= t.cy <= f[1] + f[3] + 0.5), None)
            elif how == "ap-names":
                t.section = "header" if t.cy < first_top else None
        if t.role is None:
            m = CAPTION_RE.match(t.text)
            t.role = "caption" if m else None
    for p in model.pics:
        if p.ap:
            p.section = p.ap[1]
            p.kind = {"logo": "logo", "qr": "logo", "sim_figure": "sim"}.get(p.ap[0], "data")
            continue
        top_band = p.y < 0.15 * model.H
        if (p.w <= 16 and p.h <= 16 and top_band) or "logo" in p.name.lower():
            p.kind = "logo"
        elif p.h and p.w / p.h >= 4 and p.h <= 3.6:
            p.kind = "banner"
        if how == "geometry":
            p.section = next((order[i] for i, f in enumerate(fr) if f[0] - 1 <= p.x + p.w / 2 <= f[0] + f[2] + 1 and f[1] - 0.5 <= p.y + p.h / 2 <= f[1] + f[3] + 0.5), None)
    # title / header roles for foreign posters: largest run in the top 20% is the title
    if not any(t.role == "title" for t in model.texts):
        top = [t for t in model.texts if t.y < 0.2 * model.H and t.role is None]
        sized = [(max((r.pt or 0) for p in t.paras for r in p), t) for t in top]
        if sized:
            sized.sort(key=lambda s: -s[0])
            sized[0][1].role = "title"


def run_family(r: Run) -> str | None:
    return r.ea if HANGUL.search(r.t) else r.latin


def md_text(t: TS) -> str:
    """Text with italic runs as *x* and literal asterisks escaped, for lang_gate."""
    out = []
    for p in t.paras:
        s = ""
        for r in p:
            txt = r.t.replace("\\", "\\\\").replace("*", "\\*")
            s += f"*{txt}*" if (r.i and txt.strip()) else txt
        out.append(s)
    return "\n".join(out)
