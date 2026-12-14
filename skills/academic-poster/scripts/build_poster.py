#!/usr/bin/env python3
"""build_poster.py - JSON spec -> editable native-shape .pptx at TRUE print size (1 pt on the slide = 1 pt printed).

  build_poster.py SPEC.json --out build/poster_v1.pptx [--allow-grow] [--final-export]

Layouts: `stack` (results-poster house style: header, full-width framed sections, figure grid in Results) and
`proposal3` (A0/A1 proposal: header, takeaway, 3-column section flow, Limitations box, fixed SIM footer).
Rules: type is never shrunk (overflow is REFUSED and the number of words to cut is printed); every run carries an
explicit size, latin font and east-asian font; sub/superscripts are baseline shifts; shapes are named
`AP|role|section|n` (poster_qc.py reads them). Exit 0 built, 1 refused, 2 BLIND (dependency missing).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poster_spec as ps  # noqa: E402

from lxml import etree  # noqa: E402
from PIL import Image  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from pptx.util import Emu, Pt  # noqa: E402

PATENT_RE = re.compile(r"\b(?:US|EP|WO|KR)\s?\d{6,}")
DISCLAIMER = ("Initial public prior-art screen on {d}; not a legal opinion; claims, country and legal status "
              "were not reviewed, and a search without hits is not a clearance.")
SIM_PAD_BELOW = 0.3          # cm between picture and caption
BOX_SLACK = 1.05             # text boxes are 5% taller than the measured text (qc_layout uses a 1.2 line pitch)
MIN_FIG_SCALE = 0.55         # figures may shrink to this fraction of the grid cell; type never shrinks


class Refused(Exception):
    pass


def emu(cm: float) -> int:
    return int(round(cm * 360000))


# ------------------------------------------------------------------- model --
class Ctx:
    def __init__(self, spec: dict):
        self.spec = spec
        self.pre = spec["_preset"]
        self.t = self.pre["type"]
        self.roles = self.t["roles"]
        self.W, self.H = float(self.pre["page"]["w_cm"]), float(self.pre["page"]["h_cm"])
        g = self.pre["grid"]
        self.ml, self.mr = g["margin_l_cm"], g["margin_r_cm"]
        self.cw = self.W - self.ml - self.mr
        self.ilr, self.itb = g.get("inset_lr_cm", 0.25), g.get("inset_tb_cm", 0.13)
        self.pal = self.pre["palette"]
        self.fam, self.fam_ko = self.t["family"], self.t.get("family_ko", "Malgun Gothic")
        self.ops: list[dict] = []
        self.warnings: list[str] = []
        self.chem = spec.get("chem", True)
        self.base = Path(spec.get("_dir", "."))
        self.assets = None

    def role(self, name: str) -> dict:
        r = self.roles[name]
        return r

    def runs(self, x, role_name: str | None = None):
        r = ps.as_runs(x)
        return ps.chem_runs(r) if self.chem else r

    def measure(self, paras, w, role_name, space_after=0.0, pt=None, bold=None):
        r = self.roles[role_name]
        # centered header lines wrap exactly like PowerPoint; justified/left body text keeps a 1.5% wrap safety
        safety = 1.0 if role_name in ("title", "authors", "affil", "contact", "heading", "takeaway") else None
        return ps.measure(paras, w, pt or r["pt"], r.get("line_spacing", 1.0), bold if bold is not None else r.get("bold", False),
                          self.fam, self.ilr, self.itb, space_after, safety)

    def text(self, name, role_name, x, y, w, paras, h=None, **kw):
        m = self.measure(paras, w, role_name, kw.get("space_after", 0.0), kw.get("pt"), kw.get("bold"))
        hh = h if h is not None else m["height_cm"] * BOX_SLACK
        op = {"op": "text", "name": name, "role": role_name, "x": x, "y": y, "w": w, "h": hh, "paras": paras,
              "lines": m["n_lines"], "meas_h": m["height_cm"], **kw}
        self.ops.append(op)
        return op, m

    def resolve_path(self, p):
        p = ps.resolve_prefs(p)
        if not p:
            return None
        q = Path(p)
        if not q.is_absolute():
            q = self.base / q
        return q if q.exists() else None


# --------------------------------------------------------------- text blocks --
def para_list(ctx: Ctx, items, tiered=False):
    """spec paragraphs -> (list of run lists). An item may be {'runs'|'t'..., 'tier': ...}."""
    out = []
    for it in items:
        tier = None
        if isinstance(it, dict) and "tier" in it:
            tier = it["tier"]
            it = it.get("runs", it.get("md") and {"md": it["md"]} or it.get("text", ""))
        runs = ctx.runs(it)
        if tier:
            col = {"direct": ctx.pal.get("teal", "2A9D8F"), "indirect": "7A5C00", "hypothesis": "555555"}[tier]
            runs = [{"t": f"[{tier}] ", "b": True, "color": col}] + runs
        out.append(runs)
    return out


def header_authors(ctx: Ctx, spec) -> list[dict]:
    auths = spec.get("authors", [])
    runs: list[dict] = []
    for i, a in enumerate(auths):
        if i:
            runs.append({"t": ", and " if (i == len(auths) - 1 and len(auths) > 2) else (" and " if i == len(auths) - 1 else ", ")})
        runs.append({"t": a["name"], "u": bool(a.get("presenter") and ctx.pre["header"].get("presenter_underline", True))})
        sup = ",".join(str(n) for n in a.get("affil", []))
        if a.get("corresponding"):
            sup += ("," if sup else "") + "*"
        if sup:
            runs.append({"t": sup, "sup": True})
    return runs


def plan_header(ctx: Ctx, spec) -> float:
    pre, W = ctx.pre, ctx.W
    hd = pre["header"]
    y_logo_bottom = 0.0
    for side in ("left", "right"):
        key = f"logo_{side}"
        ref = (spec.get("logos") or {}).get(side)
        p = ctx.resolve_path(ref) if ref else None
        if not p:
            if ref:
                ctx.warnings.append(f"logo {side} unresolved ({ref}); header built without it")
            continue
        geo = hd.get(key)
        if not geo:
            continue
        iw, ih = Image.open(p).size
        h = geo["h_cm"]
        w = h * iw / ih
        x = geo["x_cm"] if geo["x_cm"] >= 0 else W + geo["x_cm"] - w
        ctx.ops.append({"op": "pic", "name": f"AP|logo|header|{side}", "x": x, "y": geo["y_cm"], "w": w, "h": h, "path": str(p), "kind": "logo"})
        y_logo_bottom = max(y_logo_bottom, geo["y_cm"] + h)
    tw = hd["title_w_frac"] * (ctx.cw if pre["layout"] == "proposal3" else W)
    tx = ctx.ml if pre["layout"] == "proposal3" else (W - tw) / 2
    y = hd["top_cm"]
    if pre["layout"] == "proposal3":
        bt = hd.get("banner_text")
        if bt:
            op, m = ctx.text("AP|banner_top|header|0", "footer", ctx.ml, 0.8, ctx.cw, [ctx.runs(bt)],
                             fill=ctx.pal["sim"], color="000000", align="center", bold=True)
            y = 0.8 + m["height_cm"] + 0.8
    title = ctx.runs(spec.get("title", ""))
    op, m = ctx.text("AP|title|header|0", "title", tx, y, tw, [title])
    if m["n_lines"] > ctx.role("title").get("max_lines", 2):
        raise Refused(f"title is {m['n_lines']} lines at {ctx.role('title')['pt']} pt, max {ctx.role('title').get('max_lines', 2)}: "
                      f"shorten the title by about {(m['n_lines'] - ctx.role('title').get('max_lines', 2)) * 6} words")
    y += m["height_cm"] + 0.4
    for key, role_name, content in (("authors", "authors", [header_authors(ctx, spec)]),
                                    ("affil", "affil", None), ("contact", "contact", None)):
        if key == "affil":
            n_auth_aff = any(a.get("affil") for a in spec.get("authors", []))
            content = []
            for i, a in enumerate(spec.get("affiliations", []), 1):
                content.append(([{"t": str(i), "sup": True}] if n_auth_aff else []) + ctx.runs(a))
        if key == "contact":
            c = ps.resolve_prefs(spec.get("contact")) if spec.get("contact") else None
            if not c:
                if spec.get("contact"):
                    ctx.warnings.append("contact unresolved (prefs/lab.json missing); header built without contact line")
                continue
            content = [ctx.runs(c)]
        if not content or not content[0]:
            continue
        op, m = ctx.text(f"AP|{key}|header|0", role_name, tx, y, tw, content)
        y += m["height_cm"] + 0.4
    bottom = max(y, y_logo_bottom + 0.8)
    if spec.get("takeaway"):
        tk = [ctx.runs(spec["takeaway"])]
        w = ctx.cw
        m = ctx.measure(tk, w, "takeaway")
        ctx.ops.append({"op": "rect", "name": "AP|takeaway_bg|header|0", "x": ctx.ml, "y": bottom, "w": w, "h": m["height_cm"] + 0.6,
                        "fill": ctx.pal.get("panel", "F4F4F4"), "line": ctx.pal["frame"], "line_pt": 0.75})
        ctx.text("AP|takeaway|header|0", "takeaway", ctx.ml, bottom + 0.3, w, tk, color=ctx.pal["accent"], align="center")
        bottom += m["height_cm"] + 0.6 + 0.4
    return max(bottom, float(pre["grid"].get("header_h_cm", 0)) if pre["layout"] == "stack" else bottom)


# ------------------------------------------------------------------ figures --
DEFAULT_SIM = "SIMULATED (literature-based assumptions) - not experimental data / 모의 결과, 실험 데이터 아님"


def sim_text(ctx: Ctx, f) -> list[dict]:
    return [{"t": f"{f.get('sim_id', 'SIM')} | ", "b": True}, {"t": ctx.pre.get("sim_label_text", DEFAULT_SIM), "b": True}]


def ink_top(path: Path, frac: float) -> float:
    im = Image.open(path).convert("RGBA")
    W, H = im.size
    crop = im.crop((0, 0, W, max(1, int(H * frac))))
    px = list(crop.getdata())
    return sum(1 for (r, g, b, a) in px if a > 40 and (r + g + b) / 3 < 225) / max(len(px), 1)


def fig_unit(ctx: Ctx, sec_id: str, f: dict, idx: int, cell_w: float, scale: float = 1.0):
    """Measure one figure unit (picture + optional SIM strip + caption) at width cell_w. Returns dict."""
    p = ctx.resolve_path(f["path"]) or Path(f["path"])
    iw, ih = Image.open(p).size
    pw = cell_w * scale
    ph = pw * ih / iw
    strip = 0.0
    if f.get("kind") == "sim":
        mm = ps.measure([sim_text(ctx, f)], pw, ctx.role("sim_label")["pt"], 1.0, True, ctx.fam, ctx.ilr, ctx.itb)
        strip = mm["height_cm"]
    cap = ps.norm_caption(f.get("caption"))
    cap_runs = ctx.runs(cap)
    cm = ctx.measure([cap_runs], cell_w, "caption")
    return {"f": f, "path": p, "iw": iw, "ih": ih, "pw": pw, "ph": ph, "strip": strip, "cap": cap_runs, "cap_h": cm["height_cm"],
            "lines": cm["n_lines"], "idx": idx}


def emit_fig(ctx: Ctx, sec_id: str, u: dict, x: float, y: float, cell_w: float):
    f, strip = u["f"], u["strip"]
    pw, ph = u["pw"], u["ph"] + u["strip"]
    px = x + (cell_w - pw) / 2
    path = u["path"]
    nm_id = f.get("sim_id") if f.get("kind") == "sim" else str(u["idx"])
    if strip:
        if f.get("reserved_strip"):
            frac = strip / ph
            if ink_top(path, frac) > 0.02:
                raise Refused(f"figure {f.get('id')}: SIM strip would cover data (>2% ink in the top {frac * 100:.0f}% of the picture). "
                              f"Regenerate the panel with a reserved top strip or drop reserved_strip.")
            ph = u["ph"]
            strip_y = y
        else:                                        # pad the PNG with a blank band at the top; the label sits in it
            im = Image.open(path).convert("RGBA")
            band = int(round(strip * u["iw"] / pw))
            canvas = Image.new("RGBA", (u["iw"], u["ih"] + band), (255, 255, 255, 255))
            canvas.paste(im, (0, band))
            assets = ctx.assets
            assets.mkdir(parents=True, exist_ok=True)
            path = assets / f"{f.get('id', nm_id)}_sim_padded.png"
            canvas.save(path, dpi=(300, 300))
            strip_y = y
    kind = "sim_figure" if f.get("kind") == "sim" else "figure"
    ctx.ops.append({"op": "pic", "name": f"AP|{kind}|{sec_id}|{nm_id}", "x": px, "y": y, "w": pw, "h": ph, "path": str(path),
                    "kind": f.get("kind", "data"), "alt": f.get("alt", "")})
    if strip:
        ctx.ops.append({"op": "text", "name": f"AP|sim_label|{sec_id}|{f['sim_id']}", "role": "sim_label", "x": px, "y": strip_y, "w": pw,
                        "h": strip, "paras": [sim_text(ctx, f)], "fill": ctx.pal["sim"], "color": "000000", "bold": True,
                        "align": "center", "anchor": "mid", "lines": 0})
    cap_name = f"AP|caption|{sec_id}|{nm_id}"
    ctx.text(cap_name, "caption", x, y + ph + SIM_PAD_BELOW, cell_w, [u["cap"]])
    return ph


def plan_grid(ctx: Ctx, sec: dict, x: float, w: float, y: float, avail_h: float | None, cols: int, gap: float = 1.0):
    """Lay figures in a cols-wide grid starting at y. Returns total height used. Scales pictures (never type)."""
    figs = sec.get("figures", [])
    if not figs:
        return 0.0
    cell_w = (w - (cols - 1) * gap) / cols
    rows: list[list[tuple[dict, int]]] = [[]]
    used = 0
    for i, f in enumerate(figs, 1):
        span = min(int(f.get("span", [1, 1])[0]), cols)
        if used + span > cols:
            rows.append([]); used = 0
        rows[-1].append((f, span)); used += span

    def row_heights(scale):
        hs = []
        for row in rows:
            us = [fig_unit(ctx, sec["id"], f, 0, cell_w * s + (s - 1) * gap, scale) for f, s in row]
            hs.append(max(u["ph"] + u["strip"] + u["cap_h"] + SIM_PAD_BELOW for u in us))
        return hs
    natural = sum(row_heights(1.0)) + (len(rows) - 1) * gap
    scale, extra_gap = 1.0, 0.0
    if avail_h is not None and natural > avail_h:
        lo, hi = 0.0, 1.0
        for _ in range(24):
            mid = (lo + hi) / 2
            if sum(row_heights(mid)) + (len(rows) - 1) * gap <= avail_h:
                lo = mid
            else:
                hi = mid
        scale = lo
        if scale < MIN_FIG_SCALE:
            deficit = sum(row_heights(MIN_FIG_SCALE)) + (len(rows) - 1) * gap - avail_h
            cap_line = ps._cm(ctx.role("caption")["pt"] * ps.LINE_PITCH)
            lines = int(-(-deficit // cap_line))
            raise Refused(f"section {sec['id']}: figures do not fit even at {MIN_FIG_SCALE:.0%} scale (over by {deficit:.1f} cm "
                          f"~ {lines} caption lines ~ {lines * 8} words): cut caption words or drop a panel; type is never shrunk")
    elif avail_h is not None and len(rows) > 1:
        extra_gap = min((avail_h - natural) / (len(rows) - 1), 3.0)
    cy, n = y, 0
    for row in rows:
        rh = 0.0
        cx = x
        for f, s in row:
            n += 1
            cwid = cell_w * s + (s - 1) * gap
            u = fig_unit(ctx, sec["id"], f, n, cwid, scale)
            ph = emit_fig(ctx, sec["id"], u, cx, cy, cwid)
            rh = max(rh, ph + u["cap_h"] + SIM_PAD_BELOW)
            cx += cwid + gap
        cy += rh + gap + extra_gap
    return cy - gap - extra_gap - y


# ------------------------------------------------------------------ sections --
def sec_role(sec) -> str:
    return sec.get("role") or ("reference" if sec["id"] == "references" else "body")


def sec_text_paras(ctx: Ctx, sec):
    paras = para_list(ctx, sec.get("paragraphs", []))
    texts = " ".join(ps.plain(p) for p in paras)
    if PATENT_RE.search(texts) and ctx.spec.get("screen_date") and "not a legal opinion" not in texts.lower():
        paras.append([{"t": DISCLAIMER.format(d=ctx.spec["screen_date"]), "i": True}])
    return paras


def _sim_rows(sec, w):
    rows = [["Parameter", "Value", "Source"]] + [[r.get("parameter", ""), r.get("value", ""), r.get("source") or "ASSUMED"]
                                                for r in sec["sim_inputs"]]
    return rows, [w * f for f in (0.38, 0.22, 0.40)]


def sim_inputs_height(ctx: Ctx, sec, w) -> float:
    rows, widths = _sim_rows(sec, w)
    return sum(max(ctx.measure([ctx.runs(c)], widths[ci], "caption", bold=(ri == 0))["height_cm"] for ci, c in enumerate(r))
               for ri, r in enumerate(rows))


def sim_inputs_table(ctx: Ctx, sec, x, y, w):
    rows, widths = _sim_rows(sec, w)
    hs = []
    for ri, r in enumerate(rows):
        hs.append(max(ctx.measure([ctx.runs(c)], widths[ci], "caption", bold=(ri == 0))["height_cm"] for ci, c in enumerate(r)) * BOX_SLACK)
    ctx.ops.append({"op": "table", "name": f"AP|sim_inputs|{sec['id']}|0", "x": x, "y": y, "w": w, "h": sum(hs), "rows": rows,
                    "widths": widths, "heights": hs})
    return sum(hs)


def plan_text_block(ctx: Ctx, sec, x, y, w, name_n=0):
    role = sec_role(sec)
    paras = sec_text_paras(ctx, sec)
    if not paras:
        return 0.0, None
    sa = 0.0
    if len(paras) > 1:
        sa = ctx.role(role)["pt"] * 0.5
    op, m = ctx.text(f"AP|{role}|{sec['id']}|{name_n}", role, x, y, w, paras, space_after=sa)
    return m["height_cm"], m


def plan_stack(ctx: Ctx, spec, allow_grow):
    pre, W, H = ctx.pre, ctx.W, ctx.H
    g = pre["grid"]
    hb = plan_header(ctx, spec)
    fr = pre["frame"]
    pad_t, pad_b = g.get("frame_pad_cm", 1.0), 0.6
    banner_above = fr["banner_y_above_cm"]
    bottom_margin = 2.0
    sections = spec["sections"]
    cap = g.get("capacity_h_cm", {})
    heights, text_ms = {}, {}
    fill_sec = next((s for s in sections if s.get("figures")), None)
    for s in sections:
        if s is fill_sec:
            continue
        txt_w = ctx.cw
        paras = sec_text_paras(ctx, s)
        m = ctx.measure(paras, txt_w, sec_role(s), ctx.role(sec_role(s))["pt"] * 0.5 if len(paras) > 1 else 0.0) if paras else {"height_cm": 0, "n_lines": 0}
        h = pad_t + m["height_cm"] + pad_b
        capacity = cap.get(s["id"])
        if capacity and h > capacity + 0.05 and not allow_grow:
            lines_over, words_over = ps.cut_words_needed({"height_cm": h}, capacity, ctx.role(sec_role(s))["pt"],
                                                         ctx.role(sec_role(s)).get("line_spacing", 1.0), txt_w, ctx.fam, ctx.ilr)
            raise Refused(f"section {s['id']} over by {lines_over} lines ~ {words_over} words (box {capacity:.1f} cm, text needs {h:.1f} cm): "
                          f"cut words, never font size (or --allow-grow)")
        heights[s["id"]] = h
    y0 = hb + banner_above + 0.4
    gaps = (len(sections) - 1) * g["gap_cm"]
    fixed = sum(heights.values())
    avail_fill = H - bottom_margin - y0 - fixed - gaps
    y = y0
    for s in sections:
        sid = s["id"]
        if s is fill_sec:
            cols = int((s.get("grid") or {}).get("cols", 2))
            inner_w = ctx.cw - 1.6
            pre_h = 0.0
            paras = sec_text_paras(ctx, s)
            if paras:
                _h, mm = plan_text_block(ctx, s, ctx.ml, y + pad_t, ctx.cw)
                pre_h = _h + 0.4
            avail_inner = avail_fill - pad_t - pad_b - pre_h
            if avail_inner < 4:
                deficit = 4 - avail_inner
                lines = int(-(-deficit // ps._cm(ctx.role("body")["pt"] * ps.LINE_PITCH * ctx.role("body").get("line_spacing", 1.0))))
                raise Refused(f"page full: other sections leave {avail_fill:.1f} cm for {sid}; cut about {lines} text lines "
                              f"(~ {lines * 12} words) from the text sections")
            used = plan_grid(ctx, s, ctx.ml + 0.8, inner_w, y + pad_t + pre_h, avail_inner, cols)
            h = avail_fill
        else:
            h = heights[sid]
            plan_text_block(ctx, s, ctx.ml, y + pad_t, ctx.cw)
        ctx.ops.insert(0, {"op": "rect", "name": f"AP|frame|{sid}|0", "x": ctx.ml, "y": y, "w": ctx.cw, "h": h, "fill": None,
                           "line": pre["palette"]["frame"], "line_pt": fr["line_pt"]})
        bw, bh = fr["banner_w_cm"], fr["banner_h_cm"]
        ctx.ops.append({"op": "text", "name": f"AP|banner|{sid}|0", "role": "heading", "x": ctx.ml + fr["banner_x_inset_cm"], "y": y - banner_above,
                        "w": bw, "h": bh, "paras": [[{"t": s["heading"]}]], "fill": pre["palette"]["accent"], "color": "FFFFFF",
                        "align": "center", "anchor": "mid", "shadow": fr.get("banner_shadow"), "lines": 1})
        y += h + g["gap_cm"]
    return y - g["gap_cm"]


def plan_proposal(ctx: Ctx, spec, allow_grow):
    pre, W, H = ctx.pre, ctx.W, ctx.H
    g, fr = pre["grid"], pre["frame"]
    hb = plan_header(ctx, spec)
    ncol = int(g.get("columns_n", 3))
    gut = g.get("col_gutter_cm", 2.0)
    colw = (ctx.cw - (ncol - 1) * gut) / ncol
    bottom_margin = 1.5
    # bottom block: limitations (+ QR) then footer
    foot_txt = spec.get("footer") or pre.get("footer_text")
    foot_h = ctx.measure([ctx.runs(foot_txt)], ctx.cw, "footer")["height_cm"] if foot_txt else 0.0
    qr = spec.get("qr")
    qr_cm = float(qr["cm"]) if qr else 0.0
    lim_w = ctx.cw - (qr_cm + 1.0 if qr else 0.0)
    lim_runs = [{"t": "Limitations: ", "b": True}] + ctx.runs(spec["limitations"])
    lim_m = ctx.measure([lim_runs], lim_w, "limitations")
    lim_h = max(lim_m["height_cm"], qr_cm) + 0.4
    bottom_y = H - bottom_margin - foot_h - 0.4 - lim_h - 0.8
    start_y = hb + 0.4
    cols_y = [start_y] * ncol
    placed: dict[int, list] = {i: [] for i in range(ncol)}
    sized = []
    for s in spec["sections"]:
        pad_t = fr["banner_h_cm"] + 0.5
        paras = sec_text_paras(ctx, s)
        sa = ctx.role(sec_role(s))["pt"] * 0.5 if len(paras) > 1 else 0.0
        mt = ctx.measure(paras, colw, sec_role(s), sa) if paras else {"height_cm": 0.0}
        h = pad_t + mt["height_cm"] + 0.3
        for f_i, f in enumerate(s.get("figures", []), 1):
            u = fig_unit(ctx, s["id"], f, f_i, colw - 1.0)
            h += u["ph"] + u["strip"] + u["cap_h"] + SIM_PAD_BELOW + 0.5
        if s.get("sim_inputs"):
            h += sim_inputs_height(ctx, s, colw - 0.6) + 0.4
        sized.append((s, h))
    target = sum(h + g["gap_cm"] for _, h in sized) / ncol          # balance the columns instead of filling column 1
    col = 0
    for s, h in sized:
        want = s.get("col")
        if want:
            col = int(want) - 1
        elif col < ncol - 1 and placed[col] and (cols_y[col] - start_y) + h / 2 > target:
            col += 1
        while cols_y[col] + h > bottom_y:
            if col + 1 >= ncol or want:
                deficit = cols_y[col] + h - bottom_y
                lines = int(-(-deficit // ps._cm(ctx.role("body")["pt"] * ps.LINE_PITCH)))
                raise Refused(f"section {s['id']} does not fit in column {col + 1} (over by {deficit:.1f} cm ~ {lines} lines ~ "
                              f"{lines * 4} words): cut words, never font size")
            col += 1
        placed[col].append((s, cols_y[col], h))
        cols_y[col] += h + g["gap_cm"]
    for c, items in placed.items():
        x = ctx.ml + c * (colw + gut)
        for s, y, h in items:
            sid = s["id"]
            ctx.ops.insert(0, {"op": "rect", "name": f"AP|frame|{sid}|0", "x": x, "y": y, "w": colw, "h": h, "fill": None,
                               "line": pre["palette"]["frame"], "line_pt": fr["line_pt"]})
            ctx.ops.append({"op": "text", "name": f"AP|banner|{sid}|0", "role": "heading", "x": x, "y": y, "w": colw,
                            "h": fr["banner_h_cm"], "paras": [[{"t": s["heading"]}]], "fill": pre["palette"]["accent"],
                            "color": "FFFFFF", "align": "left", "anchor": "mid", "lines": 1})
            cy = y + fr["banner_h_cm"] + 0.5
            th, _ = plan_text_block(ctx, s, x, cy, colw)
            cy += th + 0.3
            for f_i, f in enumerate(s.get("figures", []), 1):
                u = fig_unit(ctx, sid, f, f_i, colw - 1.0)
                ph = emit_fig(ctx, sid, u, x + 0.5, cy, colw - 1.0)
                cy += ph + u["cap_h"] + SIM_PAD_BELOW + 0.5
            if s.get("sim_inputs"):
                sim_inputs_table(ctx, s, x + 0.3, cy, colw - 0.6)
    ly = bottom_y + 0.8
    ctx.ops.append({"op": "rect", "name": "AP|limitations_bg|-|0", "x": ctx.ml, "y": ly, "w": ctx.cw, "h": lim_h, "fill": ctx.pal.get("panel"),
                    "line": pre["palette"]["sim"], "line_pt": 2.0})
    ctx.text("AP|limitations|-|0", "limitations", ctx.ml, ly + 0.2, lim_w, [lim_runs])
    if qr:
        try:
            import qrcode
            assets = ctx.assets; assets.mkdir(parents=True, exist_ok=True)
            qp = assets / "qr.png"
            qrcode.make(qr["url"]).save(qp)
            ctx.ops.append({"op": "pic", "name": "AP|qr|-|0", "x": ctx.ml + lim_w + 1.0, "y": ly + 0.2, "w": qr_cm, "h": qr_cm, "path": str(qp), "kind": "logo"})
        except ImportError:
            raise Refused("qr requested but the `qrcode` package is missing (pip install qrcode)") from None
    if foot_txt:
        ctx.text("AP|footer|-|0", "footer", ctx.ml, H - bottom_margin - foot_h, ctx.cw, [ctx.runs(foot_txt)])
    return max(cols_y)


# -------------------------------------------------------------------- emit --
def _rgb(h): return RGBColor.from_string(h)


def _strip_style(shape):
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def _shadow(shape, color):
    spPr = shape._element.spPr
    for e in spPr.findall(qn("a:effectLst")):
        spPr.remove(e)
    eff = etree.SubElement(spPr, qn("a:effectLst"))
    if color:
        sh = etree.SubElement(eff, qn("a:outerShdw"), blurRad="0", dist="38100", dir="2700000", algn="tl", rotWithShape="0")
        c = etree.SubElement(sh, qn("a:srgbClr"), val=color)


def _style_run(ctx: Ctx, r, run: dict, pt: float, bold: bool, color: str):
    f = r.font
    f.size = Pt(float(run.get("pt") or pt))
    f.bold = bool(run.get("b", bold))
    f.italic = bool(run.get("i", False))
    if run.get("u"):
        f.underline = True
    f.name = ctx.fam
    rPr = r._r.get_or_add_rPr()
    rPr.set("sz", str(int(round(float(run.get("pt") or pt) * 100))))      # exact centipoints (Pt(28.55) would truncate to 2854)
    if rPr.find(qn("a:ea")) is None:
        lat = rPr.find(qn("a:latin"))
        ea = etree.Element(qn("a:ea"), typeface=ctx.fam_ko)
        lat.addnext(ea)
    f.color.rgb = _rgb(run.get("color") or color)
    if run.get("sup"):
        rPr.set("baseline", "30000")
    elif run.get("sub"):
        rPr.set("baseline", "-25000")


ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "justify": PP_ALIGN.JUSTIFY, "right": PP_ALIGN.RIGHT}


def fill_text(ctx: Ctx, tf, op):
    r = ctx.roles[op["role"]]
    pt = op.get("pt") or r["pt"]
    bold = op.get("bold", r.get("bold", False))
    color = op.get("color") or r.get("color") or ctx.pal["text"]
    align = ALIGN[op.get("align") or r.get("align", "left")]
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = Emu(emu(ctx.ilr))
    tf.margin_top = tf.margin_bottom = Emu(emu(ctx.itb))
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE if op.get("anchor") == "mid" else MSO_ANCHOR.TOP
    for i, runs in enumerate(op["paras"]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = op.get("spacing") or r.get("line_spacing", 1.0)
        if op.get("space_after"):
            p.space_after = Pt(op["space_after"])
        for run in runs:
            if not run.get("t"):
                continue
            rr = p.add_run()
            rr.text = run["t"]
            _style_run(ctx, rr, run, pt, bold, color)


def emit(ctx: Ctx, out: Path, spec):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(emu(ctx.W)), Emu(emu(ctx.H))
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for ph in list(slide.placeholders):
        ph._element.getparent().remove(ph._element)
    prs.core_properties.title = ps.plain(spec.get("title", "")) or "poster"
    ops = ctx.ops
    if spec.get("draft"):
        ops.insert(0, {"op": "text", "name": "AP|watermark|-|0", "role": "title", "x": ctx.W * 0.1, "y": ctx.H * 0.45, "w": ctx.W * 0.8,
                       "h": 14.0, "paras": [[{"t": "DRAFT - internal", "pt": 150}]], "color": ctx.pal.get("watermark", "D9D9D9"),
                       "bold": True, "align": "center", "rot": -35, "lines": 1})
    geo = []
    for op in ops:
        x, y, w, h = emu(op["x"]), emu(op["y"]), emu(op["w"]), emu(op["h"])
        if op["op"] == "pic":
            s = slide.shapes.add_picture(op["path"], x, y, w, h)
            s.name = op["name"]
            if op.get("alt"):
                s._element.nvPicPr.cNvPr.set("descr", op["alt"])
        elif op["op"] == "rect":
            s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
            s.name = op["name"]
            _strip_style(s)
            if op.get("fill"):
                s.fill.solid(); s.fill.fore_color.rgb = _rgb(op["fill"])
            else:
                s.fill.background()
            if op.get("line"):
                s.line.color.rgb = _rgb(op["line"]); s.line.width = Pt(op.get("line_pt", 0.75))
            else:
                s.line.fill.background()
            _shadow(s, None)
        elif op["op"] == "text":
            filled = bool(op.get("fill"))
            if filled:
                s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
                _strip_style(s)
                s.fill.solid(); s.fill.fore_color.rgb = _rgb(op["fill"]); s.line.fill.background()
                _shadow(s, op.get("shadow"))
            else:
                s = slide.shapes.add_textbox(x, y, w, h)
            s.name = op["name"]
            if op.get("rot"):
                s.rotation = op["rot"]
            fill_text(ctx, s.text_frame, op)
        elif op["op"] == "table":
            gs = slide.shapes.add_table(len(op["rows"]), 3, x, y, w, h)
            gs.name = op["name"]
            tbl = gs.table
            tblPr = tbl._tbl.tblPr
            for a in ("bandRow", "firstRow"):
                tblPr.set(a, "0")
            for ci, cw_ in enumerate(op["widths"]):
                tbl.columns[ci].width = Emu(emu(cw_))
            for ri, row in enumerate(op["rows"]):
                tbl.rows[ri].height = Emu(emu(op["heights"][ri]))
                for ci, val in enumerate(row):
                    cell = tbl.cell(ri, ci)
                    cell.fill.solid(); cell.fill.fore_color.rgb = _rgb(ctx.pal["panel"] if ri == 0 else "FFFFFF")
                    cell.margin_left = cell.margin_right = Emu(emu(ctx.ilr)); cell.margin_top = cell.margin_bottom = Emu(emu(ctx.itb))
                    sub = {"role": "caption", "paras": [ctx.runs(val)], "bold": ri == 0, "color": ctx.pal["text"]}
                    fill_text(ctx, cell.text_frame, sub)
        geo.append({"name": op["name"], "x": round(op["x"], 2), "y": round(op["y"], 2), "w": round(op["w"], 2), "h": round(op["h"], 2),
                    "lines": op.get("lines"), "words": sum(len(" ".join(r.get("t", "") for r in p).split()) for p in op.get("paras", []))})
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return geo


def claim_audit(spec) -> str:
    rows = ["# Claim audit (generated from spec facts[]; edit the spec, not this file)", "",
            "| id | claim | value | source | tier |", "|---|---|---|---|---|"]
    for f in spec.get("facts", []):
        src = f.get("source") or "ASSUMED"
        rows.append(f"| {f.get('id', '')} | {f.get('claim', '')} | {f.get('value', '')} | {src} | {f.get('tier', '')} |")
    for r in next((s.get("sim_inputs") for s in spec["sections"] if s.get("sim_inputs")), []) or []:
        rows.append(f"| sim_input | {r.get('parameter')} | {r.get('value')} | {r.get('source') or 'ASSUMED'} | model-input |")
    rows += ["", "Every number on the poster must appear above with a source or the literal ASSUMED (re-verify each number against its source before printing)."]
    return "\n".join(rows) + "\n"


def build(spec_path, out, allow_grow=False, final_export=False) -> int:
    try:
        spec = ps.load_spec(spec_path)
    except Exception as e:
        print(f"BLIND: spec unreadable: {e}")
        return 2
    errs = ps.validate(spec)
    if errs:
        for e in errs:
            print("REFUSED (spec):", e)
        return 1
    if final_export:
        if spec.get("draft"):
            print("REFUSED: draft:true - an internal draft cannot be exported as final (clear draft after review)")
            return 1
    ctx = Ctx(spec)
    out = Path(out)
    ctx.assets = out.parent / (out.stem + "_assets")
    try:
        if ctx.pre["layout"] == "stack":
            plan_stack(ctx, spec, allow_grow)
        elif ctx.pre["layout"] == "proposal3":
            plan_proposal(ctx, spec, allow_grow)
        else:
            print(f"REFUSED: layout '{ctx.pre['layout']}' is QC-only in v1 (preset {ctx.pre['name']})")
            return 1
    except ps.BlindError as e:
        print("BLIND:", e)
        return 2
    except Refused as e:
        print("REFUSED:", e)
        return 1
    geo = emit(ctx, out, spec)
    side = {"spec": str(spec_path), "preset": ctx.pre["name"], "page_cm": [ctx.W, ctx.H], "page_confirmed": ctx.pre["page"].get("confirmed", False),
            "warnings": ctx.warnings, "shapes": geo, "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    out.with_suffix(".build.json").write_text(json.dumps(side, ensure_ascii=False, indent=1), encoding="utf-8")
    if spec.get("kind") == "proposal":
        (out.parent / "claim_audit.md").write_text(claim_audit(spec), encoding="utf-8")
    if not ctx.pre["page"].get("confirmed"):
        print(f"ASSUMPTION: page {ctx.W} x {ctx.H} cm is not confirmed by a venue notice")
    for w in ctx.warnings:
        print("WARN:", w)
    print(f"built {out} ({len(geo)} shapes)")
    return 0


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-grow", action="store_true")
    ap.add_argument("--final-export", action="store_true")
    a = ap.parse_args(argv)
    return build(a.spec, a.out, a.allow_grow, a.final_export)


if __name__ == "__main__":
    sys.exit(main())
