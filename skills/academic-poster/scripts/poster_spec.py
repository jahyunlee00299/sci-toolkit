#!/usr/bin/env python3
"""poster_spec.py - presets, spec schema, run lists, text measurement (shared library + CLI).

CLI:
  poster_spec.py presets
  poster_spec.py check SPEC.json            validation + word budget per section   (exit 0/1/2)

Text everywhere is a LIST OF RUNS: [{"t": "...", "b": true, "i": true, "u": true, "sup": true, "sub": true}].
A plain string is one literal run (no markup). {"md": "..."} is optional sugar: *italic* **bold** __underline__
^sup^ ~sub~, escape a literal marker with a backslash. Chemical formulas/units (CO2, NAD+, h-1 ...) become
baseline-shifted runs via chem_runs(); Unicode subscripts are never emitted (Arial has no glyph for them).
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _reuse  # noqa: E402

SKILL = Path(__file__).resolve().parents[1]
PRESET_DIR = SKILL / "presets"
PREFS = SKILL / "prefs" / "lab.json"
MAX_SIDE_CM = 142.2          # PowerPoint hard limit, 56 in
SIM_SUPSUB = 0.67            # PowerPoint renders baseline-shifted text at about 2/3 size
WRAP_SAFETY = 0.985          # PowerPoint wraps justified Arial slightly earlier than PIL advance widths (measured on the abstract render)
LINE_PITCH = 1.15            # Arial line pitch measured against 14 reference text boxes 
FIG_KINDS = {"data", "scheme", "sim", "logo", "photo"}
TIERS = {"direct", "indirect", "hypothesis"}


class BlindError(RuntimeError):
    """A dependency needed to judge is missing: callers exit 2, never pass."""


# ------------------------------------------------------------------ presets --
def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def set_dotted(d: dict, dotted: str, value) -> None:
    cur = d
    parts = dotted.split(".")
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


def list_presets() -> list[str]:
    out = []
    for p in sorted(PRESET_DIR.glob("*.json")):
        try:
            if json.loads(p.read_text(encoding="utf-8")).get("schema", "").startswith("academic-poster/preset"):
                out.append(p.stem)
        except Exception:
            pass
    return out


def load_preset(name_or_path: str) -> dict:
    p = Path(name_or_path)
    if not p.suffix:
        p = PRESET_DIR / f"{name_or_path}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("extends"):
        data = deep_merge(load_preset(data["extends"]), {k: v for k, v in data.items() if k != "extends"})
    return data


def resolve_prefs(ref):
    """'@prefs:lab.logo_left' -> absolute path (or literal string) or None when the private prefs are absent."""
    if not isinstance(ref, str) or not ref.startswith("@prefs:"):
        return ref
    key = ref.split(".", 1)[1] if "." in ref else ref[7:]
    try:
        val = json.loads(PREFS.read_text(encoding="utf-8")).get(key)
    except Exception:
        return None
    if val and not str(val).startswith("*") and ("/" in str(val) or "\\" in str(val)) and not Path(str(val)).is_absolute():
        val = str(PREFS.parent / val)
    return val


def load_spec(path) -> dict:
    path = Path(path)
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["_dir"] = str(path.parent)
    pre = load_preset(spec.get("preset", "a0_portrait"))
    for k, v in (spec.get("overrides") or {}).items():
        set_dotted(pre, k, v)
    if spec.get("page"):
        pre["page"] = deep_merge(pre["page"], {k: v for k, v in spec["page"].items() if k in ("w_cm", "h_cm")})
    spec["_preset"] = pre
    return spec


# ---------------------------------------------------------------- run lists --
_FLAGS = ("b", "i", "u", "sup", "sub")
_TOK = re.compile(r"(\\.|\*\*|\*|__|\^|~)")


def parse_markup(s: str) -> list[dict]:
    st = {"b": False, "i": False, "u": False, "sup": False, "sub": False}
    runs, buf = [], ""

    def flush():
        nonlocal buf
        if buf:
            runs.append({"t": buf, **{k: v for k, v in st.items() if v}})
            buf = ""
    for tok in _TOK.split(s):
        if tok == "":
            continue
        if tok.startswith("\\") and len(tok) == 2:
            buf += tok[1]
        elif tok in ("**", "*", "__", "^", "~"):
            flush()
            key = {"**": "b", "*": "i", "__": "u", "^": "sup", "~": "sub"}[tok]
            st[key] = not st[key]
        else:
            buf += tok
    flush()
    return runs


def as_runs(x) -> list[dict]:
    """Normalize str | {'md': str} | run dict | list of those into a list of run dicts."""
    if x is None:
        return []
    if isinstance(x, str):
        return [{"t": x}] if x else []
    if isinstance(x, dict):
        if "md" in x:
            return parse_markup(x["md"])
        return [dict(x)] if x.get("t") else []
    out: list[dict] = []
    for item in x:
        out.extend(as_runs(item))
    return out


_CHEM_SRC = ["CO~2~", "O~2~", "H~2~O~2~", "H~2~O", "N~2~", "H~2~", "NH~4~^+^", "NAD^+^", "NADP^+^", "Mg^2+^", "Mn^2+^",
             "Zn^2+^", "Ca^2+^", "Fe^2+^", "Fe^3+^", "Co^2+^", "Ni^2+^", "Cu^2+^", "HCO~3~^-^", "PO~4~^3-^", "SO~4~^2-^"]
CHEM = {re.sub(r"[~^]", "", s): parse_markup(s) for s in _CHEM_SRC}
_CHEM_RE = re.compile(r"(?<![\w])(" + "|".join(sorted((re.escape(k) for k in CHEM), key=len, reverse=True)) +
                      r")(?![\w])|(?<![\w-])(h|s|min|M|mM|L)-1(?![\w])")


def chem_runs(runs: list[dict]) -> list[dict]:
    """Split plain runs so formulas/units use baseline shifts (never Unicode sub/superscript characters)."""
    out = []
    for r in runs:
        if r.get("sup") or r.get("sub") or not r.get("t"):
            out.append(r)
            continue
        pos = 0
        for m in _CHEM_RE.finditer(r["t"]):
            if m.start() > pos:
                out.append({**r, "t": r["t"][pos:m.start()]})
            if m.group(1):
                for piece in CHEM[m.group(1)]:
                    out.append({**{k: v for k, v in r.items() if k not in ("t",)}, **piece})
            else:
                base = {k: v for k, v in r.items() if k != "t"}
                out += [{**base, "t": m.group(2)}, {**base, "t": "−1", "sup": True}]
            pos = m.end()
        if pos < len(r["t"]):
            out.append({**r, "t": r["t"][pos:]})
    return out


def plain(runs) -> str:
    return "".join(r.get("t", "") for r in as_runs(runs))


def word_count(runs) -> int:
    return len(plain(runs).split())


def caption_runs(n: int, lead: str, body: str = "", label: str = "Fig.") -> list[dict]:
    """'Fig. 4.' bold + bold lead sentence + plain body (literal text, so '***P < 0.0005' survives untouched)."""
    out = [{"t": f"{label} {n}.", "b": True}, {"t": " " + lead, "b": True}]
    if body:
        out.append({"t": " " + body})
    return out


def norm_caption(c):
    """A caption may be {'n':4,'lead':..,'body':..,'label':..} or any run input."""
    if isinstance(c, dict) and "n" in c and "lead" in c:
        out = caption_runs(c["n"], c["lead"], c.get("body", ""), c.get("label", "Fig."))
        if c.get("label_text"):                        # e.g. "SIM-1." instead of "Fig. 1."
            out[0] = {"t": c["label_text"], "b": True}
        return out
    return as_runs(c)


# ---------------------------------------------------------------- measuring --
def _qc():
    mod = _reuse.load("qc_layout")
    if mod is None:
        raise BlindError("qc_layout import failed: " + str(_reuse.missing("qc_layout")))
    return mod


def _cm(pt: float) -> float:
    return pt / 72.0 * 2.54


def measure(paras, width_cm: float, pt: float, spacing: float = 1.0, bold: bool = False, family: str = "Arial",
            inset_lr_cm: float = 0.25, inset_tb_cm: float = 0.13, space_after_pt: float = 0.0,
            safety: float | None = None) -> dict:
    """Greedy word wrap of a list of paragraphs (each a run list), per-run size/bold, per-script TTF
    (Arial for Latin, Malgun Gothic for Hangul via qc_layout.text_width_pt). Returns
    {lines, n_lines, height_cm, longest_word_cm, per_para}."""
    ql = _qc()
    width_pt = (width_cm - 2 * inset_lr_cm) / 2.54 * 72.0 * (WRAP_SAFETY if safety is None else safety)
    sp_w = ql.text_width_pt(" ", family, False, pt)
    per_para, total_pt, longest = [], 0.0, 0.0
    paras = [as_runs(p) for p in paras]
    for pi, runs in enumerate(paras):
        words, cur, glue = [], [], False          # word = (segments [(text, size, bold)], glue: no space before)

        def flush(glue_after=False):
            nonlocal cur, glue
            if cur:
                words.append((cur, glue))
                cur = []
            glue = glue_after
        for r in runs:
            size = float(r.get("pt") or pt) * (SIM_SUPSUB if (r.get("sup") or r.get("sub")) else 1.0)
            b = bool(r.get("b", bold))
            for piece in re.split(r"(\s+|\n)", r.get("t", "")):
                if piece == "":
                    continue
                if piece.isspace():
                    flush()
                    if "\n" in piece:
                        words.append(None)
                else:                              # PowerPoint also breaks after a hyphen that precedes a letter
                    for i, part in enumerate(re.split(r"(?<=-)(?=[A-Za-z])", piece)):
                        if i:
                            flush(True)
                        cur.append((part, size, b))
        flush()
        sizes_on_line, line_sizes, cw = [], [], 0.0
        for item in words:
            if item is None:
                line_sizes.append(max(sizes_on_line or [pt])); cw = 0.0; sizes_on_line = []
                continue
            w, gl = item
            ww = sum(ql.text_width_pt(t, family, b, s) for t, s, b in w)
            longest = max(longest, ww)
            wsz = max(s for _, s, _ in w)
            if ww > width_pt:                     # unbreakable token wider than the box: hard break by character
                if cw > 0:
                    line_sizes.append(max(sizes_on_line or [pt])); cw = 0.0; sizes_on_line = []
                n_extra = int(ww // width_pt)
                for _ in range(n_extra):
                    line_sizes.append(wsz)
                cw = ww - n_extra * width_pt
                sizes_on_line = [wsz]
                continue
            add = ww if (cw == 0 or gl) else sp_w * (wsz / pt) + ww
            if cw > 0 and cw + add > width_pt:
                line_sizes.append(max(sizes_on_line or [pt])); cw = ww; sizes_on_line = [wsz]
            else:
                cw += add; sizes_on_line.append(wsz)
        line_sizes.append(max(sizes_on_line or [pt]))
        h = sum(s * LINE_PITCH * spacing for s in line_sizes)
        per_para.append(len(line_sizes))
        total_pt += h + (space_after_pt if pi < len(paras) - 1 else 0.0)
    return {"lines": per_para, "n_lines": sum(per_para), "height_cm": _cm(total_pt) + 2 * inset_tb_cm,
            "longest_word_cm": _cm(longest), "text_pt": total_pt}


def cut_words_needed(m: dict, box_h_cm: float, pt: float, spacing: float, width_cm: float, family: str = "Arial",
                     inset_lr_cm: float = 0.25) -> tuple[int, int]:
    """(lines over, approx words to cut) for a measured block that exceeds box_h_cm."""
    line_cm = _cm(pt * LINE_PITCH * spacing)
    over_lines = max(0, int(-(-(m["height_cm"] - box_h_cm) // line_cm)))
    avg_words = max(3, int((width_cm - 2 * inset_lr_cm) / 2.54 * 72 / (pt * 0.5 * 5.8)))   # ~words per line
    return over_lines, over_lines * avg_words


# --------------------------------------------------------------- validation --
def section_words(sec: dict) -> int:
    n = sum(word_count(p) for p in sec.get("paragraphs", []))
    n += sum(word_count(norm_caption(f.get("caption"))) for f in sec.get("figures", []))
    return n


def validate(spec: dict) -> list[str]:
    errs: list[str] = []
    pre = spec.get("_preset") or load_preset(spec.get("preset", "a0_portrait"))
    if not str(spec.get("schema", "")).startswith("academic-poster/spec/"):
        errs.append("schema must start with academic-poster/spec/")
    kind = spec.get("kind", "results")
    if kind not in ("results", "proposal"):
        errs.append(f"kind '{kind}' not results|proposal")
    page = pre["page"]
    for side in ("w_cm", "h_cm"):
        if not (0 < float(page[side]) <= MAX_SIDE_CM):
            errs.append(f"page {side}={page[side]} outside 0..{MAX_SIDE_CM} cm (PowerPoint limit)")
    roles = pre["type"]["roles"]
    allowed = set(float(x) for x in pre["type"]["allowed_pt"])
    mn = pre["type"]["min_pt"]
    for k, v in (spec.get("overrides") or {}).items():
        m = re.fullmatch(r"type\.roles\.(\w+)\.pt", k)
        if m:
            role = m.group(1)
            if role not in roles:
                errs.append(f"override {k}: unknown role '{role}'")
            elif float(v) not in allowed:
                errs.append(f"override {k}={v}: pt not in allowed_pt")
            elif float(v) < float(mn.get(role, mn["any"])):
                errs.append(f"override {k}={v}: below min_pt[{role}]={mn.get(role, mn['any'])}")
    for role, d in roles.items():
        pt = float(d["pt"])
        if pt < float(mn.get(role, mn["any"])):
            errs.append(f"preset role {role} {pt} pt below its floor {mn.get(role, mn['any'])}")
    secs = spec.get("sections") or []
    if not secs:
        errs.append("no sections")
    ids = [s.get("id") for s in secs]
    if len(ids) != len(set(ids)):
        errs.append("duplicate section ids")
    base = Path(spec.get("_dir", "."))
    for s in secs:
        if not s.get("heading"):
            errs.append(f"section {s.get('id')}: empty heading")
        if not (s.get("paragraphs") or s.get("figures") or s.get("sim_inputs")):
            errs.append(f"section {s.get('id')}: no content")
        for f in s.get("figures", []):
            if f.get("kind", "data") not in FIG_KINDS:
                errs.append(f"figure {f.get('id')}: kind {f.get('kind')} not in {sorted(FIG_KINDS)}")
            if not (base / f.get("path", "")).exists() and not Path(f.get("path", "")).exists():
                errs.append(f"figure {f.get('id')}: file missing {f.get('path')}")
            if f.get("kind") == "sim" and not f.get("sim_id"):
                errs.append(f"figure {f.get('id')}: kind sim needs sim_id (SIM-1 ...)")
            if kind == "proposal" and not f.get("source"):
                errs.append(f"figure {f.get('id')}: proposal figure needs source (script path or citation)")
        for p in s.get("paragraphs", []):
            if isinstance(p, dict) and p.get("tier") and p["tier"] not in TIERS:
                errs.append(f"section {s.get('id')}: tier '{p['tier']}' not in {sorted(TIERS)}")
    if kind == "proposal":
        if not spec.get("limitations"):
            errs.append("proposal needs a limitations text (mandatory Limitations box)")
        if spec.get("patents") and not spec.get("screen_date"):
            errs.append("patents[] needs screen_date (prior-art screen date for the disclaimer)")
    return errs


# --------------------------------------------------------------------- CLI --
def cmd_check(path: str) -> int:
    try:
        spec = load_spec(path)
    except Exception as e:
        print(f"BLIND: spec unreadable: {e}")
        return 2
    errs = validate(spec)
    pre = spec["_preset"]
    bw = pre.get("budget_words", {})
    print(f"preset {pre['name']} page {pre['page']['w_cm']} x {pre['page']['h_cm']} cm"
          f"{'' if pre['page'].get('confirmed') else '  (ASSUMED size, confirm with the venue notice)'}")
    total = 0
    for s in spec.get("sections", []):
        n = section_words(s)
        total += n
        b = bw.get(s["id"], bw.get("per_section"))
        print(f"  {s['id']:<14} {n:>4} words" + (f" / budget {b}" if b else ""))
    print(f"  total {total}" + (f" / budget {bw['total']}" if bw.get("total") else ""))
    for e in errs:
        print("ERROR:", e)
    return 1 if errs else 0


def main(argv=None) -> int:
    import argparse
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("presets")
    c = sub.add_parser("check"); c.add_argument("spec")
    a = ap.parse_args(argv)
    if a.cmd == "presets":
        for n in list_presets():
            p = load_preset(n)["page"]
            print(f"{n:<24} {p['w_cm']} x {p['h_cm']} cm  confirmed={p.get('confirmed', False)}"
                  f"{'  QC-only' if load_preset(n).get('qc_only') else ''}")
        return 0
    if a.cmd == "check":
        return cmd_check(a.spec)
    return 2


if __name__ == "__main__":
    sys.exit(main())
