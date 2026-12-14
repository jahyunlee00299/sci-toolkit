#!/usr/bin/env python3
"""poster_qc.py - the single poster QC gate (layout + content), English report + JSON.

  poster_qc.py FILE.pptx [--preset P | --spec spec.json] [--kind results|proposal] [--pdf FILE.pdf] [--review]
                [--sim-manifest M.json] [--redact NAME ...] [--final-export] [--gates] [--json] [--out DIR]

Exit 0 = pass (WARN allowed) | 1 = at least one CRIT | 2 = BLIND (cannot judge: unreadable file, dependency missing,
sections unresolvable where a per-section budget exists). A BLIND result is never a pass.
Checks: Q01 page, Q02 font floor, Q03 overflow, Q04 geometry, Q05 image dpi, Q06 words, Q07 SIM labels, Q08 claims/terms,
Q09 privacy, Q10 captions, Q11 fonts, Q12 placeholders, Q13 PDF, Q15 export, Q16-Q18 proposal lint, --gates (lang_gate).
Not in v1: Q14 docx diff, white-space grid (phase 2).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _reuse  # noqa: E402
import poster_spec as ps  # noqa: E402
import qc_model as qm  # noqa: E402
import qc_text as qt  # noqa: E402

SKILL = Path(__file__).resolve().parents[1]
SEV_ORDER = {"CRIT": 0, "BLIND": 1, "WARN": 2, "INFO": 3}
FLOOR_ROLE = {"banner": "heading", "banner_top": "footer", "sim_inputs": "caption", "takeaway_bg": None, "watermark": None}
EXEMPT_Q04 = ("AP|watermark", "AP|sim_label", "AP|banner_top")
EVIDENCE_SECS = {"background", "evidence", "gap", "hypothesis"}
TIER_CHIP = re.compile(r"^\s*\[(direct|indirect|hypothesis)\]")


class Report:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, qid, sev, msg, **kw):
        self.items.append({"id": qid, "sev": sev, "msg": msg, **kw})

    def count(self, sev):
        return sum(1 for i in self.items if i["sev"] == sev)

    def exit_code(self):
        return 1 if self.count("CRIT") else 2 if self.count("BLIND") else 0


def _dominant_pt(t: qm.TS) -> float | None:
    sizes = [(r.pt, len(r.t.split())) for p in t.paras for r in p if r.pt and r.t.strip()]
    if not sizes:
        return None
    acc = {}
    for pt, n in sizes:
        acc[pt] = acc.get(pt, 0) + max(n, 1)
    return max(acc.items(), key=lambda kv: kv[1])[0]


# ------------------------------------------------------------------ checks --
def q01(rep, model, pre, spec):
    page = pre["page"]
    wexp, hexp = float(page["w_cm"]), float(page["h_cm"])
    if abs(model.W - wexp) > 0.1 or abs(model.H - hexp) > 0.1:
        near = [o for o in page.get("observed_sizes", []) if abs(o["w_cm"] - model.W) <= 0.1 and abs(o["h_cm"] - model.H) <= 0.1]
        extra = f" (matches observed size: {near[0]['where']})" if near else ""
        rep.add("Q01", "CRIT", f"slide is {model.W:.2f} x {model.H:.2f} cm but the preset/spec expects {wexp:.2f} x {hexp:.2f} cm{extra}. "
                f"{page.get('note', '')}")
    elif not page.get("confirmed") and not (spec and spec.get("page", {}).get("source") == "venue-notice"):
        rep.add("Q01", "INFO", f"ASSUMED size {wexp:.1f} x {hexp:.1f} cm: {page.get('source', '')}. Confirm with the venue notice.")


def q02(rep, model, pre):
    mn = pre["type"]["min_pt"]
    if model.total_runs and model.unresolved_runs / model.total_runs > 0.5:
        rep.add("Q02", "BLIND", f"{model.unresolved_runs} of {model.total_runs} runs have no resolvable size: font floor cannot be judged")
        return
    if model.unresolved_runs:
        rep.add("Q02", "INFO", f"{model.unresolved_runs} of {model.total_runs} runs inherit their size and could not be resolved (not judged)")
    bad: dict = {}
    for t in model.texts:
        role = FLOOR_ROLE.get(t.ap[0], t.ap[0]) if t.ap else None
        if t.ap and t.ap[0] in FLOOR_ROLE and FLOOR_ROLE[t.ap[0]] is None:
            continue
        floor = float(mn.get(role, mn["any"])) if role else float(mn["any"])
        for p in t.paras:
            for r in p:
                if r.pt is None or not r.t.strip():
                    continue
                eff = r.pt * (0.67 if r.base else 1.0)
                if r.base:                       # sub/superscripts are judged at their base size
                    eff = r.pt
                if eff < floor - 0.01:
                    k = (round(r.pt, 2), floor, role or "any")
                    d = bad.setdefault(k, {"runs": 0, "words": 0, "shapes": []})
                    d["runs"] += 1
                    d["words"] += len(r.t.split())
                    if t.name not in d["shapes"]:
                        d["shapes"].append(t.name)
    for (pt, floor, role), d in sorted(bad.items()):
        rep.add("Q02", "CRIT", f"{d['runs']} runs ({d['words']} words) at {pt} pt are below the {floor:g} pt floor ({role}); e.g. {', '.join(d['shapes'][:3])}",
                shapes=d["shapes"][:10])


def _own_bottom_in(t, it, pre):
    """Text bottom (in) with the hyphen-aware measure (PowerPoint breaks after 'L-' in 'D-Glucose 6-phosphate'; qc_layout does not)."""
    paras = []
    for p in t.paras:
        runs = []
        for r in p:
            if r.pt is None and r.t.strip():
                return None
            runs.append({"t": r.t, "pt": r.pt or 18.0, "b": r.b, "i": r.i, "sup": bool(r.base and r.base > 0), "sub": bool(r.base and r.base < 0)})
        paras.append(runs)
    if not t.sh.has_text_frame:
        return None
    ls = t.sh.text_frame.paragraphs[0].line_spacing
    m = ps.measure(paras, t.w, 18.0, ls if isinstance(ls, float) else 1.0, False, pre["type"]["family"], t.insets[0], t.insets[1], safety=1.0)
    h = m["text_pt"] / 72.0
    bp = t.sh._element.find(qn("p:txBody")).find(qn("a:bodyPr"))
    anchor = (bp.get("anchor") if bp is not None else None) or "t"
    box_t, box_b = it.top, it.bottom
    mt, mb = t.insets[1] / 2.54, t.insets[3] / 2.54
    if anchor == "ctr":
        return (box_t + box_b) / 2 + h / 2
    if anchor == "b":
        return box_b - mb
    return box_t + mt + h


def _ink_downgrade(ql, prs, findings, sev_map, model=None, pre=None):
    """the blank-ink downgrade applied to L1.invade as qc_layout already does for L2."""
    try:
        tcol = ql.ThemeColors(prs)
        sw, sh_ = prs.slide_width / 914400.0, prs.slide_height / 914400.0
        items = ql._build_items(prs.slides[0], tcol, sw, sh_)
    except Exception:
        return
    by_id = {}
    for it in items:
        by_id.setdefault(it.sid, it)
    for f in findings:
        if f.rule == "L1.invade" and model is not None:
            it0 = by_id.get(f.shape_id)
            t0 = next((x for x in model.texts if x.sh.shape_id == f.shape_id), None)
            mt_ = re.search(r"into '(.+?)' \(top ([\d.]+)in\)", f.message)
            if it0 is not None and t0 is not None and mt_:
                ob = _own_bottom_in(t0, it0, pre)
                if ob is not None and ob <= float(mt_.group(2)) + 0.06:
                    sev_map[id(f)] = "INFO"
                    f.message += " (hyphen-aware re-measure: text ends above the neighbor)"
                    continue
        if f.rule == "L2.overlap" and "picture vs picture" in f.message:
            mid = re.search(r"\(id (\d+)\)", f.message)
            a_it, b_it = by_id.get(f.shape_id), by_id.get(int(mid.group(1))) if mid else None
            if a_it is not None and b_it is not None:
                reg = (max(a_it.left, b_it.left), max(a_it.top, b_it.top), min(a_it.right, b_it.right), min(a_it.bottom, b_it.bottom))
                if reg[2] > reg[0] and reg[3] > reg[1]:
                    fa, fb = ql._picture_ink_fraction(a_it, reg), ql._picture_ink_fraction(b_it, reg)
                    if fa is not None and fb is not None:
                        if max(fa, fb) < ql.BLANK_INK_FRAC:
                            sev_map[id(f)] = "INFO"; f.message += " (both pictures are blank in the overlap: margin only, is blank)"
                        elif min(fa, fb) < ql.BLANK_INK_FRAC:
                            sev_map[id(f)] = "WARN"
            continue
        if f.rule != "L1.invade":
            continue
        m = re.search(r"into '(.+?)' \(top", f.message)
        it = by_id.get(f.shape_id)
        if not m or it is None or it.ink is None:
            continue
        for ot in items:
            if ot.name == m.group(1) and ot.kind == "card":
                sev_map[id(f)] = "WARN"          # text spills out of its colored band/background: no ink hidden
                break
            if ot.name == m.group(1) and ot.kind == "picture":
                reg = (max(it.ink[0], ot.left), max(it.ink[1], ot.top), min(it.ink[2], ot.right), min(it.est_bottom, ot.bottom))
                if reg[2] > reg[0] and reg[3] > reg[1]:
                    frac = ql._picture_ink_fraction(ot, reg)
                    if frac is not None and frac < ql.BLANK_INK_FRAC:
                        sev_map[id(f)] = "INFO"
                break


def q03_q04_q05_q12(rep, model, pre, prs):
    ql = _reuse.load("qc_layout")
    if ql is None:
        for q in ("Q03", "Q04", "Q12"):
            rep.add(q, "BLIND", "qc_layout import failed: " + str(_reuse.missing("qc_layout")))
    else:
        try:
            fs = ql.check_layout(prs, floor_in=model.H / 2.54, rules=("L1", "L2", "L4", "L5"))
        except Exception as e:                   # noqa: BLE001
            for q in ("Q03", "Q04", "Q12"):
                rep.add(q, "BLIND", f"qc_layout failed: {type(e).__name__}: {e}")
            fs = []
        sev_map: dict = {}
        _ink_downgrade(ql, prs, fs, sev_map, model, pre)
        boxes = []
        for f in fs:
            if any(f.shape_name.startswith(x) for x in EXEMPT_Q04) or any(f"'{x}" in f.message for x in EXEMPT_Q04):
                continue
            sev = sev_map.get(id(f), "CRIT" if f.severity == "CRITICAL" else "WARN")
            if "is blank" in f.message:
                sev = "INFO"
            if f.rule == "L1.box":
                boxes.append(f)
            elif f.rule.startswith("L1"):
                rep.add("Q03", sev, f"{f.shape_name}: {f.message}")
            elif f.rule == "L2.overlap":
                rep.add("Q04", sev, f"{f.shape_name}: {f.message}")
            elif f.rule == "L5.aspect":
                rep.add("Q05", sev, f"{f.shape_name}: {f.message}")
            elif f.rule == "L4.placeholder":
                rep.add("Q12", "CRIT", f"{f.shape_name}: {f.message}")
        if boxes:
            rep.add("Q03", "WARN", f"{len(boxes)} text boxes measure taller than their own box (tight or stale boxes; no neighbor touched). "
                    f"First: {boxes[0].shape_name}: {boxes[0].message}")
    ps_measure_longest(rep, model, pre)


def ps_measure_longest(rep, model, pre):
    """Q03 poster-specific: a word wider than its box (ABSTR/ACT)."""
    try:
        ps._qc()
    except ps.BlindError as e:
        rep.add("Q03", "BLIND", str(e))
        return
    for t in model.texts:
        if not t.wrap or t.sh.shape_type is None or (t.ap and t.ap[0] == "watermark") or getattr(t.sh, "rotation", 0):
            continue
        paras = []
        okp = True
        for p in t.paras:
            runs = []
            for r in p:
                if r.t == "\n":
                    runs.append({"t": "\n"}); continue
                if r.pt is None:
                    okp = False; break
                runs.append({"t": r.t, "pt": r.pt, "b": r.b, "i": r.i, "sup": bool(r.base and r.base > 0), "sub": bool(r.base and r.base < 0)})
            if not okp:
                break
            paras.append(runs)
        if not okp or not paras:
            continue
        pt0 = next((r["pt"] for p in paras for r in p if r.get("pt")), 18.0)
        m = ps.measure(paras, t.w, pt0, 1.0, False, pre["type"]["family"], t.insets[0], t.insets[1])
        inner = t.w - t.insets[0] - t.insets[2]
        if m["longest_word_cm"] > inner + 0.05 and len(t.text.split()) <= 12 and inner > 0.5:
            rep.add("Q03", "CRIT", f"{t.name}: a single word is {m['longest_word_cm']:.1f} cm wide but the box inner width is {inner:.1f} cm: it will break mid-word")


def q04_extra(rep, model, pre):
    g = pre["grid"]
    mm = g.get("min_margin_cm", 1.5)
    for t in list(model.texts) + list(model.pics):
        name = t.name
        if any(name.startswith(x) for x in EXEMPT_Q04) or (isinstance(t, qm.TS) and not t.text.strip()):
            continue
        if t.w >= model.W - 0.2:
            continue
        xr, yb = t.x + t.w, t.y + t.h
        if xr <= 0 or t.x >= model.W or yb <= 0 or t.y >= model.H:
            rep.add("Q04", "WARN", f"{name} lies entirely outside the slide (x {t.x:.1f}..{xr:.1f}, y {t.y:.1f}..{yb:.1f} cm): not printed, leftover or lost content")
        elif max(xr - model.W, -t.x, yb - model.H, -t.y) > 1.0:
            rep.add("Q04", "CRIT", f"{name} is cut by the page edge (x {t.x:.1f}..{xr:.1f}, y {t.y:.1f}..{yb:.1f} cm on a {model.W:.1f} x {model.H:.1f} cm page)")
        elif xr > model.W + 0.05 or t.x < -0.05 or yb > model.H + 0.05 or t.y < -0.05:
            rep.add("Q04", "WARN", f"{name} box slightly overhangs the page edge (<= 1 cm; x {t.x:.1f}..{xr:.1f}, y {t.y:.1f}..{yb:.1f} cm)")
        elif t.x < mm or xr > model.W - mm or t.y < mm * 0.5 or yb > model.H - mm * 0.5:
            rep.add("Q04", "WARN", f"{name} is inside the {mm} cm margin (x {t.x:.1f}..{xr:.1f}, y {t.y:.1f}..{yb:.1f} cm)")
    fr = model.frames
    gap = g.get("gap_cm", 2.0)
    for a, b in zip(fr, fr[1:]):
        d = b[1] - (a[1] + a[3])
        if 0 <= d < 0.5 * gap:
            rep.add("Q04", "WARN", f"frames {a[4]} and {b[4]} are only {d:.1f} cm apart (preset gap {gap} cm)")


def q05(rep, model, pre):
    th = pre["image"]
    low300, n = 0, 0
    for p in model.pics:
        if p.vis_px is None or p.ctype not in ("image/png", "image/jpeg", "image/jpg", "image/bmp", "image/tiff", "image/gif") or p.w < 1.0:
            continue
        n += 1
        dpi = p.vis_px[0] / (p.w / 2.54)
        kind = "logo" if p.kind == "logo" else "data"
        t = th[kind]
        if dpi < t["crit"]:
            rep.add("Q05", "CRIT", f"{p.name} ({kind}) is {dpi:.1f} dpi at its placed size {p.w:.1f} x {p.h:.1f} cm (< {t['crit']} dpi): soft or pixelated in print; supply vector or >= 300 dpi")
        elif dpi < t["warn"]:
            rep.add("Q05", "WARN", f"{p.name} ({kind}) is {dpi:.0f} dpi at {p.w:.1f} cm wide (< {t['warn']} dpi)")
        if dpi < th.get("info", 300):
            low300 += 1
    if n:
        rep.add("Q05", "INFO", f"{low300} of {n} raster pictures are below {th.get('info', 300)} dpi (150 dpi is accepted for wall viewing)")


def section_words(model):
    words, caps = {}, []
    for t in model.texts:
        if t.ap and t.ap[0] in ("banner", "banner_top", "watermark"):
            continue                              # headings are pictures in the old files, so they never counted as words
        if t.role == "caption":
            caps.append(t)
        elif t.section and t.section != "header":
            words[t.section] = words.get(t.section, 0) + t.words
    return words, caps


def q06(rep, model, pre, kind):
    bw = pre.get("budget_words") or {}
    words, caps = section_words(model)
    total = sum(t.words for t in model.texts if not (t.ap and t.ap[0] in ("watermark", "banner", "banner_top")))
    per_sec = {k: v for k, v in bw.items() if k in (pre.get("sections_default") or []) or k in words}
    need_sections = bool(per_sec) or "per_section" in bw
    if need_sections and model.sections_how in ("UNRESOLVED", "none") and not any(t.ap for t in model.texts):
        rep.add("Q06", "BLIND", "sections could not be resolved (no AP names, no heading text, no frame geometry): per-section word budgets not judged")
    else:
        for sec, n in sorted(words.items()):
            b = bw.get(sec) or (bw.get("per_section") if pre.get("kind") == "proposal" and sec not in ("references",) else None)
            if not b:
                continue
            _ratio(rep, f"section '{sec}'", n, b)
        if model.sections_how != "none":
            rep.add("Q06", "INFO", "words per section: " + ", ".join(f"{k} {v}" for k, v in sorted(words.items())) + f" (sections by {model.sections_how})")
    if bw.get("total"):
        _ratio(rep, "page total", total, bw["total"])
    ce = bw.get("caption_each")
    if ce:
        for c in caps:
            if c.words > ce and not (c.ap and c.ap[0] == "sim_inputs"):
                rep.add("Q06", "WARN", f"{c.name}: caption has {c.words} words (> {ce}): cut words, never font size")


def _ratio(rep, what, n, budget):
    if n > budget * 1.5:
        rep.add("Q06", "CRIT", f"{what}: {n} words, budget {budget} (+{(n / budget - 1) * 100:.0f}%)")
    elif n > budget * 1.2:
        rep.add("Q06", "WARN", f"{what}: {n} words, budget {budget} (+{(n / budget - 1) * 100:.0f}%)")


def _caption_units(model, mode="gap"):
    """Each data picture joins the nearest caption (gap-first or center-first); returns units + the picture map."""
    caps = [t for t in model.texts if t.role == "caption"]
    pics = [p for p in model.pics if p.kind in ("data", "sim") and p.w >= 6 and p.h >= 4]
    units = {id(c): {"cap": c, "box": [c.x, c.y, c.x + c.w, c.y + c.h], "pics": []} for c in caps}
    for p in pics:
        def dist(c):
            dx = max(0.0, p.x - (c.x + c.w), c.x - (p.x + p.w))
            dy = max(0.0, p.y - (c.y + c.h), c.y - (p.y + p.h))
            cd = math.hypot(p.x + p.w / 2 - c.cx, p.y + p.h / 2 - c.cy)
            return (math.hypot(dx, dy), cd) if mode == "gap" else (cd, math.hypot(dx, dy))
        c = min(caps, key=dist) if caps else None
        if c is None:
            continue
        u = units[id(c)]
        b = u["box"]
        u["box"] = [min(b[0], p.x), min(b[1], p.y), max(b[2], p.x + p.w), max(b[3], p.y + p.h)]
        u["pics"].append(id(p))
    return list(units.values())


def reading_order(units):
    """Row bands by vertical overlap, left to right inside a band."""
    us = sorted(units, key=lambda u: u["box"][1])
    bands = []
    for u in us:
        h = u["box"][3] - u["box"][1]
        for b in bands:
            ov = min(b["y1"], u["box"][3]) - max(b["y0"], u["box"][1])
            if ov > 0.5 * min(b["y1"] - b["y0"], h):
                b["items"].append(u)
                b["y0"], b["y1"] = min(b["y0"], u["box"][1]), max(b["y1"], u["box"][3])
                break
        else:
            bands.append({"y0": u["box"][1], "y1": u["box"][3], "items": [u]})
    return [u for b in sorted(bands, key=lambda b: b["y0"]) for u in sorted(b["items"], key=lambda u: u["box"][0])]


def q10(rep, model, pre):
    cs = pre.get("caption_style", {})
    want = cs.get("label", "Fig.")
    caps = [t for t in model.texts if t.role == "caption" and qm.CAPTION_RE.match(t.text)]
    nums: dict = {}
    for c in caps:
        m = qm.CAPTION_RE.match(c.text)
        kind = "Fig" if m.group(1).lower().startswith("fig") else m.group(1).title()
        nums.setdefault(kind, []).append((int(m.group(2)), c))
        label = m.group(1)
        if kind == "Fig" and want.startswith("Fig.") and label.lower().startswith("figure"):
            rep.add("Q10", "WARN", f"{c.name}: label 'Figure {m.group(2)}' (house style is 'Fig. {m.group(2)}.')")
        elif kind == "Fig" and want == "Figure" and label.lower().startswith("fig") and not label.lower().startswith("figure"):
            rep.add("Q10", "WARN", f"{c.name}: label 'Fig.' (this preset uses 'Figure n.')")
        if not re.match(r"^\s*[A-Za-z]+\.?\s*\d+\s*[.:]", c.text):
            rep.add("Q10", "WARN", f"{c.name}: no period after the figure number ('{c.text[:24].strip()}...')")
    for kind, lst in nums.items():
        ns = sorted(n for n, _ in lst)
        dup = sorted({n for n in ns if ns.count(n) > 1})
        if dup:
            rep.add("Q10", "CRIT", f"{kind} number(s) {dup} used by more than one caption")
        missing = [n for n in range(1, max(ns) + 1) if n not in ns]
        if missing:
            rep.add("Q10", "CRIT", f"{kind} number(s) {missing} missing between 1 and {max(ns)}")
    fig_caps = {id(c): n for n, c in nums.get("Fig", [])}
    if len(fig_caps) >= 3:
        # two picture associations (gap-first and center-first): an inversion is reported only when BOTH agree, because the
        # caption sits beside, above or below its picture and the association is ambiguous on irregular layouts
        views = [_caption_units(model, "gap"), _caption_units(model, "center")]
        poss = []
        for v in views:
            order = reading_order(v)
            poss.append({fig_caps[id(u["cap"])]: i for i, u in enumerate(order) if id(u["cap"]) in fig_caps})
        nums = sorted(poss[0])
        bad = [(n, n + 1) for n in nums if n + 1 in poss[0] and all(p[n + 1] < p[n] for p in poss)]
        if bad:
            rep.add("Q10", "WARN", f"figure {bad[0][1]} comes before figure {bad[0][0]} in the reading order (row bands, left to right) in both "
                    f"caption-to-picture associations; inverted pairs {bad}")
        else:
            rep.add("Q10", "INFO", "figure reading order: no unanimous inversion (association is ambiguous on irregular layouts: LOOK at the render)")
    sizes = {c.name + str(c.z): _dominant_pt(c) for c in caps}
    vals = [v for v in sizes.values() if v]
    if vals and max(vals) - min(vals) > 0.6:
        rep.add("Q10", "WARN", f"mixed caption sizes {sorted(set(round(v, 1) for v in vals))} pt")
    cap_pt = pre["type"]["roles"].get("caption", {}).get("pt")
    if pre.get("house_style") and cap_pt and vals and abs(statistics.median(vals) - cap_pt) > 0.6:
        rep.add("Q10", "WARN", f"captions are {statistics.median(vals):g} pt, house style is {cap_pt:g} pt")
    cal = _reuse.load("caption_academic_lint")
    if cal is None:
        rep.add("Q10", "BLIND", "caption_academic_lint import failed: " + str(_reuse.missing("caption_academic_lint")))
    else:
        for c in caps:
            for f in cal.lint_text(qm.md_text(c)):
                if f["rule"] in ("RANGE_HYPHEN", "N_NOT_ITALIC", "CAPTION_STYLE", "NAD_PLAIN"):   # spelling is the lang_gate job
                    rep.add("Q10", "WARN", f"{c.name}: {f['rule']} '{f['match']}' -> {f['fix']}")


def q11(rep, model, pre):
    fam, ko = pre["type"]["family"], pre["type"].get("family_ko", "Malgun Gothic")
    stray: dict = {}
    for t in model.texts:
        if t.ap and t.ap[0] == "watermark":
            continue
        for p in t.paras:
            for r in p:
                f = qm.run_family(r)
                want = ko if qm.HANGUL.search(r.t) else fam
                if f and f.lower() != want.lower() and r.t.strip():
                    stray.setdefault(f, []).append(t.name)
    for f, names in stray.items():
        rep.add("Q11", "WARN", f"{len(names)} runs use font '{f}' (allowed: {fam}, and {ko} for Hangul); e.g. {names[0]}")


def q12_text(rep, model):
    for t in model.texts:
        for f in qt.placeholder_findings(t.text):
            rep.add("Q12", "CRIT", f"{t.name}: placeholder '{f['match']}'")
    for t in model.texts:
        if t.ap and t.ap[0] == "banner" and not t.text.strip():
            rep.add("Q12", "CRIT", f"{t.name}: empty heading")


def q08_q09(rep, model, pre, kind, redact):
    lexs = set(pre.get("lexicon") or (["proposal_ko", "proposal_en"] if kind == "proposal" else ["results_en"]))
    seen = set()
    for t in model.texts:
        if t.ap and t.ap[0] in ("watermark",):
            continue
        txt = t.text
        sec_ref = t.section == "references" or (t.ap and t.ap[0] == "reference")
        if not sec_ref:
            for f in qt.lexicon_findings(txt, lexs) + qt.term_findings(txt):
                k = (f["rule"], f["match"], t.name)
                if k in seen:
                    continue
                seen.add(k)
                rep.add("Q08", f["sev"], f"{t.name}: [{f['rule']}] '{f['match']}': {f['suggest']}" + (f" (context: {f['ctx']})" if f.get("ctx") and f["rule"].startswith("proposal") else ""))
        for f in qt.privacy_findings(txt, redact):
            rep.add("Q09", f["sev"], f"{t.name}: '{f['match']}' ({f['rule']}): {f['suggest']}")


def q07_q15_q16_q17_q18(rep, model, pre, kind, spec, manifest_path, final_export):
    sims = [p for p in model.pics if p.ap and p.ap[0] == "sim_figure"]
    labels = [t for t in model.texts if t.ap and t.ap[0] == "sim_label"]
    floor = pre["type"]["min_pt"].get("sim_label", pre["type"]["min_pt"]["any"])
    all_text = "\n".join(t.text for t in model.texts)
    if kind == "proposal":
        for p in sims:
            sid = p.ap[2]
            inside = [t for t in labels if p.x - 0.3 <= t.cx <= p.x + p.w + 0.3 and p.y - 0.3 <= t.cy <= p.y + p.h + 0.3]
            if not inside or not any("SIMULATED" in t.text.upper() for t in inside):
                rep.add("Q07", "CRIT", f"{p.name}: no 'SIMULATED' label shape inside the picture {sid}")
            else:
                pts = [r.pt for t in inside for pp in t.paras for r in pp if r.pt]
                if pts and min(pts) < floor:
                    rep.add("Q07", "CRIT", f"{sid} label is {min(pts):g} pt, floor {floor:g} pt")
        if not sims and re.search(r"\bSIM-\d", all_text) and not labels:
            rep.add("Q07", "CRIT", "text mentions SIM panels but no AP|sim_label shape exists (foreign poster: label by hand and re-check)")
        if (sims or re.search(r"\bSIM-\d", all_text)) and "model outputs under stated assumptions" not in all_text:
            rep.add("Q07", "CRIT", "fixed SIM footer ('Panels SIM-x are model outputs under stated assumptions; no experiments were performed.') missing")
        if sims:
            if not manifest_path:
                rep.add("Q07", "CRIT", "sim_manifest.json not given (--sim-manifest): script sha, seed and labeled flag per SIM panel are required")
            else:
                try:
                    mj = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
                    panels = mj.get("panels", mj) if isinstance(mj, dict) else mj
                    pm = {x.get("id"): x for x in panels}
                    for p in sims:
                        e = pm.get(p.ap[2])
                        if not e or not e.get("labeled") or not (e.get("script_sha256") or e.get("sha256")) or e.get("seed") is None:
                            rep.add("Q07", "CRIT", f"manifest entry for {p.ap[2]} missing or incomplete (needs labeled:true, script sha256, seed)")
                except Exception as e:           # noqa: BLE001
                    rep.add("Q07", "BLIND", f"sim manifest unreadable: {e}")
        for t in model.texts:
            if t.ap and t.ap[0] == "caption" and t.ap[2].startswith("SIM"):
                m = re.search(r"\bp ?[<=>]|\bn ?= ?\d|\*|±|\bs\.?d\.?\b", t.text)
                if m:
                    rep.add("Q17", "CRIT", f"{t.name}: statistic mark '{m.group(0)}' on a simulated panel (no p-values, stars, n or error bars on model output)")
        for t in model.texts:
            if t.ap and t.ap[0] == "sim_inputs":
                pass
        rows = {}
        for t in model.texts:
            if t.ap and t.ap[0] == "sim_inputs":
                rows.setdefault(round(t.y, 2), []).append(t)
        for y, cells in rows.items():
            cells.sort(key=lambda c: c.x)
            if len(cells) < 3 and any(c.text.strip() for c in cells):
                rep.add("Q17", "CRIT", f"sim_inputs row at y={y} has no source cell: every parameter needs a SOURCE or the literal ASSUMED")
        for t in model.texts:
            if t.ap and t.ap[0] == "body" and t.ap[1] in EVIDENCE_SECS:
                miss = [p for p in t.text.split("\n") if p.strip() and not TIER_CHIP.match(p)]
                if miss:
                    rep.add("Q17", "WARN", f"{t.name}: {len(miss)} paragraph(s) without an evidence chip [direct]/[indirect]/[hypothesis]")
        if PATENT_RE_any(all_text) and not any(mk in all_text.lower() for mk in qt.DISCLAIMER_MARKERS):
            rep.add("Q18", "CRIT", "patent numbers appear without the fixed disclaimer ('initial public prior-art screen on <date>; not a legal opinion; ...')")
        if not any((t.ap and t.ap[0] == "limitations") or re.match(r"\s*(Limitations|한계)", t.text) for t in model.texts):
            rep.add("Q18", "CRIT", "no Limitations box on a proposal poster")
        if spec is None:
            rep.add("Q16", "BLIND", "number trace needs --spec (facts[]): every number must be sourced or ASSUMED; not judged")
        else:
            facts = " ".join(f"{f.get('value', '')} {f.get('claim', '')}" for f in spec.get("facts", []))
            for s in spec.get("sections", []):
                for r in s.get("sim_inputs", []) or []:
                    facts += f" {r.get('value', '')}"
            skip = ("references",)
            untraced = []
            for t in model.texts:
                if (t.ap and t.ap[0] in ("reference", "contact", "footer", "banner", "banner_top", "sim_label", "watermark")) or t.section in skip or t.section == "header":
                    continue
                txt = re.sub(r"SIM-\d+|Fig\. ?\d+|(?:US|EP|WO|KR) ?\d{6,}\w*|\b(?:19|20)\d\d\b|10\.\d{4,}/\S+", " ", t.text)
                for m in re.finditer(r"\d+(?:\.\d+)?(?: ?%)?", txt):
                    tok = m.group(0)
                    if ("." in tok or "%" in tok or len(tok.strip()) >= 2) and tok.strip() not in facts and tok.strip().replace(" ", "") not in facts.replace(" ", ""):
                        untraced.append(tok.strip())
            if untraced:
                u = sorted(set(untraced))
                rep.add("Q16", "WARN", f"{len(u)} number(s) on the poster are not in facts[]/sim_inputs with a source or ASSUMED: {', '.join(u[:10])}")
    if final_export:
        if any(t.ap and t.ap[0] == "watermark" for t in model.texts) or "draft - internal" in all_text.lower():
            rep.add("Q15", "CRIT", "DRAFT watermark present in a final export")


def PATENT_RE_any(text: str) -> bool:
    return bool(qt.PATENT_RE.search(text))


PDF_NAME = {"arialmt": "Arial", "arial-boldmt": "Arial", "arial-italicmt": "Arial", "arial-bolditalicmt": "Arial", "arial": "Arial",
            "malgungothic": "Malgun Gothic", "malgungothic-bold": "Malgun Gothic", "malgungothicbold": "Malgun Gothic"}


def q13(rep, pdf_path, pre, model):
    try:
        import fitz
    except ImportError:
        rep.add("Q13", "BLIND", "PyMuPDF (fitz) missing: PDF not checked")
        return
    try:
        doc = fitz.open(str(pdf_path))
        page = doc[0]
    except Exception as e:                       # noqa: BLE001
        rep.add("Q13", "BLIND", f"PDF unreadable: {e}")
        return
    wcm, hcm = page.rect.width / 72 * 2.54, page.rect.height / 72 * 2.54
    exp_w, exp_h = (model.W, model.H) if model else (float(pre["page"]["w_cm"]), float(pre["page"]["h_cm"]))
    if abs(wcm - exp_w) > 0.1 or abs(hcm - exp_h) > 0.1:
        rep.add("Q13", "CRIT", f"PDF page is {wcm:.2f} x {hcm:.2f} cm, expected {exp_w:.2f} x {exp_h:.2f} cm")
    else:
        rep.add("Q13", "INFO", f"PDF page size {wcm:.2f} x {hcm:.2f} cm matches")
    hangul = bool(model and any(qm.HANGUL.search(t.text) for t in model.texts))
    allowed = {pre["type"]["family"].lower()} | ({pre["type"].get("family_ko", "Malgun Gothic").lower()} if hangul else set())
    for fo in page.get_fonts(full=True):
        xref, base = fo[0], fo[3]
        nm = base.split("+")[-1]
        norm = PDF_NAME.get(nm.lower(), nm)
        try:
            ext = doc.extract_font(xref)[1]
        except Exception:
            ext = "?"
        if ext == "n/a":
            rep.add("Q13", "CRIT", f"font {nm} is not embedded in the PDF")
        if norm.lower() not in allowed:
            rep.add("Q13", "WARN", f"stray font in the PDF: {nm}")
    th = pre["image"]
    for info in page.get_image_info():
        bw = (info["bbox"][2] - info["bbox"][0]) / 72
        if bw < 0.4 or not info.get("width"):
            continue
        dpi = info["width"] / bw
        small = bw * 2.54 <= 16 and info["bbox"][1] / 72 * 2.54 < 0.15 * exp_h
        t = th["logo" if small else "data"]
        if dpi < t["crit"]:
            rep.add("Q13", "CRIT", f"PDF image {info['width']}x{info['height']} px placed {bw * 2.54:.1f} cm wide = {dpi:.0f} dpi (< {t['crit']})")


def run_gates(rep, model, out_dir, kind):
    text_md = out_dir / "poster_text.md"
    ts = sorted(model.texts, key=lambda t: (round(t.y, 0), t.x))
    text_md.write_text("\n\n".join(qm.md_text(t) for t in ts if t.text.strip()) + "\n", encoding="utf-8")
    lg = _reuse.cli_path("lang_gate")
    if lg is None:
        rep.add("G.lang_gate", "BLIND", "lang_gate.py not found")
    else:
        r = subprocess.run([sys.executable, str(lg), "check", str(text_md), "--format", "json", "--fail-on", "critical"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode in (0, 1):
            try:
                for f in json.loads(r.stdout).get("findings", []):
                    sev = "CRIT" if f["severity"] == "CRITICAL" else "WARN" if f["severity"] == "WARNING" else "INFO"
                    if sev != "INFO":
                        rep.add("G.lang_gate", sev, f"line {f['line']} '{f['token']}': {f['message']}")
            except Exception as e:               # noqa: BLE001
                rep.add("G.lang_gate", "BLIND", f"lang_gate output unreadable: {e}")
        else:
            rep.add("G.lang_gate", "BLIND", f"lang_gate exit {r.returncode}")


# ------------------------------------------------------------------ report --
def rubric_items():
    p = SKILL / "references" / "review-rubric.md"
    out = []
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*- \[(AUTO:([\w,]+)|LOOK)\]\s*(.+)", ln)
            if m:
                out.append((m.group(2).split(",") if m.group(2) else None, m.group(3)))
    return out


def write_report(rep, out_dir, src, pre, kind, model, review, how, stats=None):
    items = sorted(rep.items, key=lambda i: (SEV_ORDER[i["sev"]], i["id"]))
    c = {s: rep.count(s) for s in ("CRIT", "WARN", "INFO", "BLIND")}
    exit_code = rep.exit_code()
    verdict = {0: "PASS (WARN allowed)", 1: "FAIL (CRIT present)", 2: "BLIND (could not judge, not a pass)"}[exit_code]
    L = [f"# Poster QC report: {Path(src).name}", "",
         f"- Verdict: **{verdict}** (exit {exit_code})",
         f"- CRIT {c['CRIT']} / BLIND {c['BLIND']} / WARN {c['WARN']} / INFO {c['INFO']}",
         f"- Preset: {pre['name']}, kind: {kind}, slide {model.W:.2f} x {model.H:.2f} cm" if model else f"- Preset: {pre['name']}, kind: {kind}",
         f"- Section detection: {how}", ""]
    for sev, title in (("CRIT", "Critical (must fix)"), ("BLIND", "Could not judge (needs a check)"), ("WARN", "Warnings"), ("INFO", "Notes")):
        sel = [i for i in items if i["sev"] == sev]
        if sel:
            L += [f"## {title}", ""] + [f"- [{sev}] {i['id']}: {i['msg']}" for i in sel] + [""]
    if review:
        L += ["## Review checklist (AUTO = result of the checks above, LOOK = judge on the render)", ""]
        bad_ids = {i["id"].split(":")[0] for i in items if i["sev"] in ("CRIT", "WARN")}
        for ids, text in rubric_items():
            if ids is None:
                L.append(f"- [LOOK] {text}")
            else:
                st = "FAIL" if any(i in bad_ids for i in ids) else "PASS"
                L.append(f"- [AUTO {st} {','.join(ids)}] {text}")
        L.append("")
    (out_dir / "qc_report.md").write_text("\n".join(L), encoding="utf-8")
    (out_dir / "qc.json").write_text(json.dumps({"file": str(src), "preset": pre["name"], "kind": kind, "exit": exit_code, "counts": c,
                                                  "sections_how": how, "stats": stats or {}, "findings": items}, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("file")
    ap.add_argument("--preset")
    ap.add_argument("--spec")
    ap.add_argument("--kind", choices=["results", "proposal"])
    ap.add_argument("--pdf")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--sim-manifest")
    ap.add_argument("--redact", action="append", default=[], help="a name that must not appear on the poster (repeatable)")
    ap.add_argument("--final-export", action="store_true")
    ap.add_argument("--gates", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    src = Path(a.file)
    spec = None
    try:
        if a.spec:
            spec = ps.load_spec(a.spec)
            pre = spec["_preset"]
        else:
            pre = ps.load_preset(a.preset or "a0_portrait")
    except Exception as e:                       # noqa: BLE001
        print(f"BLIND: preset/spec unreadable: {e}")
        return 2
    kind = a.kind or (spec or {}).get("kind") or pre.get("kind", "results")
    # Default output stays out of the input folder: the input often sits in a synced cloud library.
    out_dir = Path(a.out) if a.out else Path.cwd() / "academic_poster_qc" / (src.stem + "_qc")
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = Report()
    model = None
    redact = list(a.redact)
    if src.suffix.lower() == ".pdf":
        q13(rep, src, pre, None)
        write_report(rep, out_dir, src, pre, kind, None, a.review, "n/a (PDF only)")
        return _finish(rep, a, out_dir)
    if not src.exists() or src.stat().st_size == 0:
        rep.add("Q00", "BLIND", f"{src} is missing or zero bytes")
        write_report(rep, out_dir, src, pre, kind, None, a.review, "n/a")
        return _finish(rep, a, out_dir)
    try:
        model = qm.load_model(src)
    except Exception as e:                       # noqa: BLE001
        rep.add("Q00", "BLIND", f"cannot open as pptx: {type(e).__name__}: {e}")
        write_report(rep, out_dir, src, pre, kind, None, a.review, "n/a")
        return _finish(rep, a, out_dir)
    qm.infer(model, pre)
    if model.stale:
        rep.add("Q04", "INFO", f"{model.stale} empty stale shapes (no text, no fill, no line) ignored")
    q01(rep, model, pre, spec)
    q02(rep, model, pre)
    q03_q04_q05_q12(rep, model, pre, model.prs)
    q04_extra(rep, model, pre)
    q05(rep, model, pre)
    q06(rep, model, pre, kind)
    q10(rep, model, pre)
    q11(rep, model, pre)
    q12_text(rep, model)
    q08_q09(rep, model, pre, kind, redact)
    q07_q15_q16_q17_q18(rep, model, pre, kind, spec, a.sim_manifest, a.final_export)
    if a.pdf:
        q13(rep, Path(a.pdf), pre, model)
    if a.gates:
        run_gates(rep, model, out_dir, kind)
    else:
        (out_dir / "poster_text.md").write_text("\n\n".join(qm.md_text(t) for t in sorted(model.texts, key=lambda t: (round(t.y, 0), t.x)) if t.text.strip()) + "\n", encoding="utf-8")
    words, caps = section_words(model)
    stats = {"words": words, "caption_words": [c.words for c in caps], "total_words": sum(t.words for t in model.texts if not (t.ap and t.ap[0] in ("watermark", "banner", "banner_top"))),
             "stale_shapes": model.stale, "runs": model.total_runs, "unresolved_runs": model.unresolved_runs}
    write_report(rep, out_dir, src, pre, kind, model, a.review, model.sections_how, stats)
    return _finish(rep, a, out_dir)


def _finish(rep, a, out_dir):
    c = {s: rep.count(s) for s in ("CRIT", "BLIND", "WARN", "INFO")}
    if a.json:
        print((out_dir / "qc.json").read_text(encoding="utf-8"))
    else:
        for i in sorted(rep.items, key=lambda i: (SEV_ORDER[i["sev"]], i["id"])):
            if i["sev"] != "INFO":
                print(f"[{i['sev']}] {i['id']}: {i['msg']}")
        print(f"\nposter QC: CRIT={c['CRIT']} BLIND={c['BLIND']} WARN={c['WARN']} INFO={c['INFO']}  report: {out_dir / 'qc_report.md'}")
    return rep.exit_code()


if __name__ == "__main__":
    sys.exit(main())
