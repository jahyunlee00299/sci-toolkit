#!/usr/bin/env python3
"""figure_lint.py — enforce figure_aesthetics_rules.md on a figure render script.

THE enforcement layer. The rules SSOT + helpers existed but were opt-in, so every
hand-authored render script re-derived layout/color logic with raw ax.legend(loc=...)
and literal hex — which is why "rules get ignored." This lint turns the rules doc from
advisory into a checked gate.

Scans a render script (text + light AST) and reports rule violations as JSON:
  raw_legend_calls       : ax.legend / plt.legend NOT via smart_legend  (R: legend)
  hardcoded_hex          : '#RRGGBB' literals outside an allowed SSOT line (R: color)
  hardcoded_fontsize     : numeric fontsize=  not theme.FS_*             (R: font)
  set_title_descriptive  : ax.set_title with >3-char non-panel text      (R2: no title)
  layout_manager         : constrained_layout / tight_layout present?    (R4)
  savefig_ok             : savefig dpi >=300 (or owned by theme/rcParams) + bbox tight
  caption_style          : the `<stem>.caption.txt` sidecar the script writes, linted with
                           caption_style.py (same folder; academic-term-rules section 7 items 2/10/11):
                           HIGH = question-word or "X: Y" colon title; MED = interpretive /
                           rhetorical wording, clause-style title, internal-facing content.
                           Sidecar files are located from the literal "*.caption.txt" names in
                           the script, searched under <script dir>/out/** and <repo root>/out/**.
                           The COMMITTED sidecar is read: re-run the script first, and require
                           `git diff -- <sidecar>` to be empty against the intended text
                           (a caption fixed only in the sidecar or the manuscript is regenerated
                           away).
                           Dynamic file names (f-strings) are not resolved.
  external_legend        : bbox_to_anchor outside axes / loc contains 'center'

Inline exemption (legend rules and the R3 on-figure label rule):
    Multi-panel figures legitimately carry ONE shared legend below the whole figure,
    and some axes cannot give up headroom to smart_legend (e.g. a purity axis capped
    at 100%). Mark such a line with a REASONED marker — an empty reason does not
    exempt, so the rule cannot be silenced without stating why:

        # figure-lint: allow shared legend for the 8-panel grid
        fig.legend(handles=handles, loc="lower center", ncol=4, ...)

Exit code: 0 if no HIGH-severity findings, 1 otherwise. Use as a pre-"figure done" gate.

Usage:
    python figure_lint.py render_figN.py [render_figM.py ...]
    python figure_lint.py --json render_figN.py      # machine-readable
"""
from __future__ import annotations
import sys
import re
import json
from pathlib import Path

# Windows' default console is cp949 and dies on non-ASCII output. Force UTF-8 with
# reconfigure(): wrapping the stream in a TextIOWrapper would take ownership of it and
# close the caller's stdout when the wrapper is garbage-collected.
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SIDECAR_NAME_RE = re.compile(r"""['"](?:[^'"\n]*[/\\])?([\w][\w\-. ]*\.caption\.txt)['"]""")


def _load_caption_style():
    """Import caption_style.py (same folder) by path; None if unavailable."""
    import importlib.util
    cand = Path(__file__).resolve().parent / "caption_style.py"
    if not cand.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location("caption_style", cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["caption_style"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _repo_root(start: Path) -> Path:
    for d in [start, *start.parents]:
        if (d / ".git").exists():
            return d
    return start


def find_sidecars(script: Path, text: str) -> list[Path]:
    """Sidecar files a render script writes, resolved from literal names in its source."""
    names = sorted(set(SIDECAR_NAME_RE.findall(text)))
    if not names:
        return []
    script = script.resolve()
    roots = [script.parent / "out", _repo_root(script.parent) / "out"]
    found: list[Path] = []
    for nm in names:
        for r in roots:
            if not r.is_dir():
                continue
            hits = sorted(r.rglob(nm))
            if hits:
                found.extend(h for h in hits if h not in found)
                break
    return found


def lint_sidecar_style(script: Path, text: str) -> list[dict]:
    """caption_style findings for every resolvable sidecar: [{file, sev, code, msg}]."""
    cs = _load_caption_style()
    if cs is None:
        return []
    out = []
    for sc in find_sidecars(script, text):
        try:
            cap = sc.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for f in cs.analyze(cap, include_internal=True):
            out.append({"file": sc.name, "sev": f["sev"], "code": f["code"], "msg": f["msg"]})
    return out

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")
# Whether the line is a color-SSOT definition (allowed): literals inside a
# SERIES_COLORS/OKABE_ITO/palette dict are permitted.
SSOT_COLOR_HINT = re.compile(r"OKABE_ITO|SERIES_COLORS|_COLORS\s*=|PALETTE|NEUTRAL")
# fontsize=<number> (a literal, not theme.FS_*)
FONTSIZE_LIT_RE = re.compile(r"fontsize\s*=\s*([0-9]+(?:\.[0-9]+)?)")
# raw legend() calls
RAW_LEGEND_RE = re.compile(r"\b(?:ax\w*|axes\[[^\]]*\]|plt)\.legend\s*\(")
EXTERNAL_LEGEND_RE = re.compile(r"bbox_to_anchor|loc\s*=\s*['\"][^'\"]*center")
SETTITLE_RE = re.compile(r"\.set_title\s*\(\s*([fr]?['\"])(.*?)\1")
SAVEFIG_RE = re.compile(r"\.savefig\s*\(")
SUPTITLE_RE = re.compile(r"\.suptitle\s*\(")
# In-axes text annotation calls. ax.text(...) - matches the `.text(` call itself so it
# still catches cases where transAxes is on the same or next line (set_xlabel/ylabel/title
# are not .text and are irrelevant). Combined with the condition-word check to decide.
AXTEXT_RE = re.compile(r"\b\w*ax\w*\.text\s*\(|\baxes\[[^\]]*\]\.text\s*\(")
# R3 forbidden: condition/scenario/description keywords (caption material). A bare
# enzyme name alone is exempt. Data-value labels (a reference-line 'X% yield', the
# yield/time text at the center of a donut) are excluded on purpose - only
# "unnecessary description/condition" text is caught. yield/titer/selectivity are
# excluded because those values are common (only scenario words are caught).
COND_WORDS = re.compile(
    r"\b(flask|fermentor|bioreactor|deterministic|marginal\w*|variants?|"
    r"medium|induction|IPTG|substrate|hydrolysate|env\.|scenario|condition)\b", re.I)
# Unit notation for measurement conditions (things like "5 g/L" floating in a data
# region). reference-line % is excluded (it ends as a standalone value like yield).
COND_UNIT = re.compile(r"\b\d+\s*(?:°C|rpm|g\s*DCW|DCW\s*/?\s*L)\b|pH\s*\d")


LINT_ALLOW_RE = re.compile(r"#\s*figure-lint:\s*allow\b(?P<reason>.*)$")


def _has_lint_allow(lines: list[str], idx: int, lookback: int = 6) -> bool:
    """True when the 1-based line idx carries an inline exemption marker.

    A `# figure-lint: allow <reason>` marker counts when it is a trailing comment on the
    same line or sits in the comment block directly above (at most `lookback` lines).
    **An empty reason does not exempt**: silencing a rule without stating why is the
    fastest way to kill a linter.
    """
    def _marker(s: str) -> bool:
        m = LINT_ALLOW_RE.search(s)
        return bool(m and m.group("reason").strip())

    if idx - 1 < len(lines) and _marker(lines[idx - 1]):
        return True
    # only the contiguous comment block directly above counts (a blank line or code stops it)
    j = idx - 2
    seen = 0
    while j >= 0 and seen < lookback:
        s = lines[j].strip()
        if not s:
            break
        if not s.startswith("#"):
            break
        if _marker(lines[j]):
            return True
        j -= 1
        seen += 1
    return False


def _strip_comment(line: str) -> str:
    """Strip anything after a comment (#); a # inside a string is ignored by this simple
    approximation. Used for literal detection."""
    # position of the first # outside quotes
    in_s = None
    for i, ch in enumerate(line):
        if ch in ("'", '"'):
            if in_s is None:
                in_s = ch
            elif in_s == ch:
                in_s = None
        elif ch == "#" and in_s is None:
            return line[:i]
    return line


def lint_script(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    findings = {
        "raw_legend_calls": [], "hardcoded_hex": [], "hardcoded_fontsize": [],
        "set_title_descriptive": [], "external_legend": [],
        "suptitle": [], "condition_label": [],
        "caption_style": [], "time_axis": [],
    }
    is_theme_module = path.name in ("theme.py", "aesthetic_helpers.py", "paper_theme.py")
    # This linter's rules all assume a script that builds a matplotlib Figure. A script that
    # draws nothing - e.g. an editing script that swaps a picture inside a document and fixes
    # its caption - has no layout manager and no savefig, so every rule would be a false
    # positive. Judged by CONTENT, not file name: with no figure-making call the linter has
    # nothing to say.
    _FIGURE_MAKERS = ("plt.figure", "plt.subplots", "Figure(", "add_subplot",
                      "subplot_mosaic", "plt.plot", "sns.")
    if not any(m in text for m in _FIGURE_MAKERS):
        return {
            "file": str(path.name),
            "findings": findings,
            "layout_manager_present": True,
            "savefig_issues": [],
            "counts": {k: 0 for k in list(findings) + ["savefig_issues"]},
            "high_severity": 0,
            "med_severity": 0,
            "pass": True,
            "not_a_figure_script": True,
        }
    # A layout-study script (…_variants.py) writes only into a variants folder and builds
    # no published figure. Comparing several layout candidates side by side is its purpose,
    # so stage labels baked into each variant are intended and cannot move into a caption.
    # R3 (caption separation) and the hex rule assume a final published figure, so this
    # class is exempt.
    if path.name.endswith("_variants.py") or "/out/variants/" in text.replace("\\", "/"):
        return {
            "file": str(path.name),
            "findings": findings,
            "layout_manager_present": True,
            "savefig_issues": [],
            "counts": {k: 0 for k in list(findings) + ["savefig_issues"]},
            "high_severity": 0,
            "med_severity": 0,
            "pass": True,
            "is_layout_study": True,
        }
    # A schematic/construct diagram (SBOL glyph artwork) is not a data plot, so it is exempt
    # from style rules (hardcoded hex/fontsize, layout manager): glyph colors and the precise
    # placement used for imshow compositing are unrelated to theme.FS_*/constrained_layout.
    # Semantic rules (suptitle, external/center legend, R3 condition label) still apply.
    # Judged by CONTENT, never by file name: the exemption exists for SBOL glyph artwork,
    # which is recognisable by the glyph primitives it uses. Keying it off a name such as
    # "scheme" or "diagram" let a script that hardcoded every color, size and layout pass.
    # An explicit opt-out marker is honored for cases the glyph check cannot see.
    src = "\n".join(lines)
    _SBOL_GLYPHS = ("draw_promoter", "draw_rbs", "draw_cds", "draw_terminator",
                    "draw_backbone", "dnaplotlib", "draw_operator")
    is_schematic = (
        "# figure-lint: schematic" in src
        or any(g in src for g in _SBOL_GLYPHS)
    )

    for i, raw in enumerate(lines, 1):
        line = _strip_comment(raw)
        if not line.strip():
            continue
        # Inline exemption: a reasoned marker on this line (or in the comment block directly
        # above) passes. The reason text after the marker is required so a rule is never
        # silenced without saying why -> `# figure-lint: allow <reason>`.
        exempt = _has_lint_allow(lines, i)
        # raw legend (routing through smart_legend is fine). A schematic diagram (axes-off
        # artwork) is exempt: its legend doubles as the glyph caption, a bottom horizontal
        # layout is conventional there, and the corner rule does not apply.
        if not is_schematic and not exempt and RAW_LEGEND_RE.search(line) and "smart_legend" not in line:
            findings["raw_legend_calls"].append({"line": i, "text": line.strip()[:90]})
        # external / center legend (exempt for schematics: axes-off means no corner concept)
        if not is_schematic and not exempt and EXTERNAL_LEGEND_RE.search(line) and ".legend(" in line:
            findings["external_legend"].append({"line": i, "text": line.strip()[:90]})
        # hardcoded hex (exempt: theme module, color-SSOT definition lines, schematic diagrams)
        if not is_theme_module and not is_schematic and HEX_RE.search(line) and not SSOT_COLOR_HINT.search(line):
            for m in HEX_RE.findall(line):
                findings["hardcoded_hex"].append({"line": i, "hex": m, "text": line.strip()[:90]})
        # hardcoded fontsize (a number, not theme.FS_*; exempt for schematics)
        if not is_schematic:
            for m in FONTSIZE_LIT_RE.finditer(line):
                findings["hardcoded_fontsize"].append({"line": i, "value": m.group(1), "text": line.strip()[:90]})
        # descriptive set_title (exempt: panel letters like '(a)'/'a', 3 chars or fewer)
        mt = SETTITLE_RE.search(line)
        if mt:
            title_txt = mt.group(2)
            stripped = re.sub(r"[()\s]", "", title_txt)
            if len(stripped) > 3 and "loc" not in line.split(".set_title")[0][-30:]:
                # a loc='left' panel-letter usage is still a violation if the text is long
                if len(stripped) > 3:
                    findings["set_title_descriptive"].append({"line": i, "title": title_txt[:40]})
        # suptitle forbidden (R3: no figure title)
        if SUPTITLE_RE.search(line):
            findings["suptitle"].append({"line": i, "text": line.strip()[:80]})
        # in-axes condition/description label (R3: caption material). Two paths:
        #  (1) a direct ax.text(...transAxes...) call carrying a condition word/unit
        #  (2) a panel_tag/tag/label-style helper call carrying a condition string
        #      (when the call site and ax.text are separated)
        # A bare enzyme/sample name alone (identifies the panel) is exempt: only caught
        # when a condition word/unit is also present.
        is_axtext = AXTEXT_RE.search(line)
        is_tag_call = re.search(r"\b(panel_tag|panel_subtitle|cond_label|annotate_cond)\s*\(", line)
        if (is_axtext or is_tag_call) and not exempt and (COND_WORDS.search(line) or COND_UNIT.search(line)):
            strs = re.findall(r"['\"]([^'\"]{2,60})['\"]", line)
            # matplotlib argument values ('right'/'center'/'italic'/'bold'...) used to be merged
            # into the label, so a one-word row header ('Flask') was misread as a condition
            # sentence ("Flask right center"). Argument values are not labels.
            _ARGV = {"left","right","center","top","bottom","baseline",
                     "italic","normal","bold","oblique","round","square",
                     "none","white","black","k","w","data","axes fraction",
                     "offset points","--","-.",":"}
            label = " ".join(s for s in strs
                             if "transAxes" not in s and s != "%" and "$" not in s
                             and s.strip().lower() not in _ARGV)
            if not label.strip():
                continue      # only argument values were left: not a label
            # A one-word axis/row header made of a condition word ('Flask', 'Fermentor') only
            # identifies the panel; it is not a condition sentence. Treat it as caption
            # material only when something else accompanies the condition word (panel
            # letter, number, unit, a second word).
            if len(label.split()) < 2:
                continue
            findings["condition_label"].append({"line": i, "label": (label or line.strip())[:60]})

    # layout manager / savefig global checks (a schematic diagram uses precise
    # subplots_adjust placement -> exempt). Giving add_gridspec/GridSpec explicit margins
    # (left/right/top/bottom) is equally legitimate: it controls the layout directly, as
    # subplots_adjust does, and more explicitly.
    _gridspec_margins = re.search(
        r"(add_gridspec|GridSpec)\s*\((?:[^()]|\([^()]*\))*?\b(left|right|top|bottom)\s*=", text)
    # A full-bleed figure - a single fig.add_axes([0,0,1,1]) and no subplots/add_subplot/
    # subplot2grid - has no subplot grid to lay out. constrained_layout would do nothing
    # and tight_layout warns on add_axes axes. Setting the margins to 0 explicitly is the
    # same class as the _gridspec_margins exemption above. Decided by how the axes are
    # created, not by file name or marker.
    _has_subplot_grid = re.search(r"\.subplots\s*\(|add_subplot\s*\(|subplot2grid\s*\(", text)
    _fullbleed_axes = re.search(
        r"add_axes\s*\(\s*\[\s*0(?:\.0*)?\s*,\s*0(?:\.0*)?\s*,\s*1(?:\.0*)?\s*,\s*1(?:\.0*)?\s*\]", text)
    _fullbleed = bool(_fullbleed_axes) and not bool(_has_subplot_grid)
    layout_manager = is_schematic or _fullbleed or bool(_gridspec_margins) or bool(re.search(
        r"constrained_layout\s*=\s*True|layout\s*=\s*[\"\']\s*(?:constrained|tight|compressed)\s*[\"\']"
        r"|\.tight_layout\s*\(|fig\.set_layout_engine|subplots_adjust", text))
    savefig_calls = [i for i, ln in enumerate(lines, 1) if SAVEFIG_RE.search(_strip_comment(ln))]
    savefig_issues = []
    # When a theme/helper owns saving (the recommended path), dpi and bbox need not be
    # repeated at each call. A helper such as theme.savefig_print() that also corrects the
    # saved width to the print spec beats a literal dpi=300, so it is not a violation.
    savefig_via_theme = bool(re.search(r"savefig_print\s*\(|theme\.save\w*\s*\(", text))
    bbox_via_rc = bool(re.search(r"savefig\.bbox[\"']?\s*:\s*[\"']tight", text))
    # rcParams are usually set by the imported theme module, not the script. Read the theme.py
    # in the same directory too, or "the theme owns dpi" is never recognized and every
    # script that sets 600 dpi through rcParams fails.
    _sidecar = ""
    try:
        _dir = Path(path).resolve().parent
        for _name in ("theme.py", "shared/theme.py", "../shared/theme.py"):
            _cand = _dir / _name
            if _cand.exists():
                _sidecar += _cand.read_text(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if _sidecar:
        savefig_via_theme = savefig_via_theme or bool(
            re.search(r"def\s+savefig_print", _sidecar))
        bbox_via_rc = bbox_via_rc or bool(
            re.search(r"savefig\.bbox[\"']?\s*:\s*[\"']tight", _sidecar))
    for ln_no in savefig_calls:
        # a savefig call can span multiple lines, so check +-2 lines combined
        ctx = " ".join(lines[max(0, ln_no - 1):ln_no + 2])
        # dpi: a literal is checked for >=300; none means savefig.dpi in rcParams owns it.
        # A check that demands the string "dpi=300" fails every script that sets 600 globally
        # through rcParams, which is the better practice: Elsevier asks for 1000 dpi line art /
        # 500 combination / 300 halftone, so 300 is below spec for line art plus text.
        m_dpi = re.search(r"dpi\s*=\s*(\d+)", ctx)
        theme_dpi = re.search(r"savefig\.dpi[\"']?\s*:\s*(\d+)", text + _sidecar)
        # A call that passes a computed dpi (dpi=save_dpi) has no literal. Deriving the save
        # dpi from the target width against the tight bbox is a legitimate way to hit the print
        # width without touching font sizes. A variable dpi passes when its assignment contains
        # a base dpi literal such as 600/300; otherwise it fails as before.
        m_dpi_var = re.search(r"dpi\s*=\s*([A-Za-z_]\w*)", ctx)
        if m_dpi:
            dpi_val = int(m_dpi.group(1))
            dpi_ok = dpi_val >= 300
        elif theme_dpi or savefig_via_theme:
            dpi_val, dpi_ok = None, True      # the theme/helper owns dpi
        elif m_dpi_var:
            var = m_dpi_var.group(1)
            assign = re.search(re.escape(var) + r"\s*=\s*(.+)", text)
            base = re.findall(r"(\d{3,5})(?:\.\d+)?", assign.group(1)) if assign else []
            dpi_ok = any(int(b) >= 300 for b in base)
            dpi_val = f"{var}={assign.group(1).strip()}" if assign else var
        else:
            dpi_val, dpi_ok = None, False
        has_bbox = ("bbox_inches" in ctx and "tight" in ctx) or bbox_via_rc or savefig_via_theme
        if not (dpi_ok and has_bbox):
            savefig_issues.append({"line": ln_no, "dpi": dpi_val,
                                   "dpi_ok": dpi_ok, "has_bbox_tight": has_bbox})

    # Two time-axis traps for time-course figures: the upper rows lose their ticks/label
    # under sharex, and the x range starts at a margin before the first sample (-0.2 h)
    # instead of 0. Both can be judgment calls, so they are MED (warning) only.
    time_axis = []
    code_lines = [(i, _strip_comment(ln)) for i, ln in enumerate(lines, 1)]
    xlabel_time = [i for i, ln in code_lines
                   if re.search(r"set_xlabel|supxlabel|xlabel\s*\(", ln)
                   and re.search(r"[Tt]ime|\(\s*(h|min|s|d)\s*\)", ln)]
    if xlabel_time:
        shared = [i for i, ln in code_lines if re.search(r"sharex\s*=\s*(True|['\"](all|col)['\"])", ln)]
        labelled = bool(re.search(r"labelbottom\s*=\s*True", text))
        if shared and not labelled:
            time_axis.append({"line": shared[0], "kind": "sharex_unlabelled",
                              "note": "sharex=True hides the time ticks/label on the upper rows; label every panel "
                                      "(tick_params(labelbottom=True) and set_xlabel on each axes)"})
        pinned = bool(re.search(
            r"set_xlim\s*\(\s*(left\s*=\s*)?0(\.0)?\s*[,)]|xlim\s*\(\s*(left\s*=\s*)?0(\.0)?\s*[,)]"
            r"|xlim\s*=\s*\(\s*0(\.0)?\s*,|margins\s*\(\s*x\s*=\s*0\s*\)|\.autoscale\w*\(.*tight",
            text))
        if not pinned:
            time_axis.append({"line": xlabel_time[0], "kind": "time_axis_not_from_zero",
                              "note": "a time course starts its x axis at exactly 0: set_xlim(left=0) "
                                      "(do not invent a t=0 data point)"})
    findings["time_axis"] = time_axis

    # tally severity
    # set_title_descriptive is MED, not HIGH. A panel subtitle ('(b) Detail view') breaks R2
    # but is customary and legitimate in multi-panel schematics, and the check is
    # inconsistent within one file (titles with mathtext slip through). A blocking rule on a
    # judgment call gets the whole hook switched off, so it stays a warning for a human.
    findings["caption_style"] = lint_sidecar_style(path, text)
    style_high = sum(1 for f in findings["caption_style"] if f["sev"] == "HIGH")
    style_med = len(findings["caption_style"]) - style_high
    high = (len(findings["raw_legend_calls"]) + len(findings["external_legend"])
            + style_high
            + len(findings["hardcoded_hex"])
            + len(findings["suptitle"]) + len(findings["condition_label"])
            + (0 if layout_manager else 1) + len(savefig_issues))
    med = (len(findings["hardcoded_fontsize"]) + len(findings["set_title_descriptive"])
           + style_med + len(findings["time_axis"]))

    return {
        "file": str(path.name),
        "findings": findings,
        "layout_manager_present": layout_manager,
        "savefig_issues": savefig_issues,
        "counts": {
            "raw_legend_calls": len(findings["raw_legend_calls"]),
            "hardcoded_hex": len(findings["hardcoded_hex"]),
            "hardcoded_fontsize": len(findings["hardcoded_fontsize"]),
            "set_title_descriptive": len(findings["set_title_descriptive"]),
            "external_legend": len(findings["external_legend"]),
            "suptitle": len(findings["suptitle"]),
            "condition_label": len(findings["condition_label"]),
            "caption_style": len(findings["caption_style"]),
            "time_axis": len(findings["time_axis"]),
            "savefig_issues": len(savefig_issues),
        },
        "high_severity": high,
        "med_severity": med,
        "pass": high == 0,
    }


def _print_human(r: dict):
    mark = "PASS" if r["pass"] else "FAIL"
    print(f"\n=== {r['file']}  [{mark}]  high={r['high_severity']} med={r['med_severity']} ===")
    c = r["counts"]
    if c["raw_legend_calls"]:
        print(f"  [HIGH] raw ax.legend(loc=...) x{c['raw_legend_calls']} — use smart_legend()")
        for f in r["findings"]["raw_legend_calls"]:
            print(f"         L{f['line']}: {f['text']}")
    if c["external_legend"]:
        print(f"  [HIGH] external/center legend x{c['external_legend']} — corners only, inside axes")
        for f in r["findings"]["external_legend"]:
            print(f"         L{f['line']}: {f['text']}")
    if c["hardcoded_hex"]:
        print(f"  [HIGH] hardcoded hex x{c['hardcoded_hex']} — route via series_color()/SERIES_COLORS")
        for f in r["findings"]["hardcoded_hex"][:12]:
            print(f"         L{f['line']}: {f['hex']}  ({f['text']})")
    if c["set_title_descriptive"]:
        print(f"  [MED]  descriptive set_title x{c['set_title_descriptive']} - R2: no graph title (judgment call: legitimate for a multi-panel subtitle)")
        for f in r["findings"]["set_title_descriptive"]:
            print(f"         L{f['line']}: {f['title']}")
    if c["suptitle"]:
        print(f"  [HIGH] suptitle x{c['suptitle']} — R3: no figure title")
        for f in r["findings"]["suptitle"]:
            print(f"         L{f['line']}: {f['text']}")
    if c["condition_label"]:
        print(f"  [HIGH] on-figure condition/description label x{c['condition_label']} — R3: move to caption")
        for f in r["findings"]["condition_label"]:
            print(f"         L{f['line']}: \"{f['label']}\"  (strip condition; keep bare entity name only)")
    if not r["layout_manager_present"]:
        print("  [HIGH] no layout manager — add constrained_layout=True or tight_layout()")
    if r["savefig_issues"]:
        print(f"  [HIGH] savefig: dpi<300 or bbox not tight x{len(r['savefig_issues'])}")
        for f in r["savefig_issues"]:
            print(f"         L{f['line']}: dpi={f['dpi']} ok={f['dpi_ok']} bbox_tight={f['has_bbox_tight']}")
    for f in r["findings"].get("time_axis", []):
        print(f"  [MED]  time axis L{f['line']}: {f['kind']} - {f['note']}")
    for f in r["findings"].get("caption_style", []):
        print(f"  [{f['sev']}] caption sidecar {f['file']}: {f['code']} — {f['msg']}")
    if c["hardcoded_fontsize"]:
        print(f"  [MED]  hardcoded fontsize x{c['hardcoded_fontsize']} — use theme.FS_*")
        for f in r["findings"]["hardcoded_fontsize"][:8]:
            print(f"         L{f['line']}: fontsize={f['value']}")
    if r["pass"] and not r["med_severity"]:
        print("  clean.")


def main(argv):
    as_json = "--json" in argv
    files = [a for a in argv if not a.startswith("--")]
    if not files:
        print("usage: figure_lint.py [--json] render_figN.py ...", file=sys.stderr)
        return 2
    results = [lint_script(Path(f)) for f in files]
    if as_json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        for r in results:
            _print_human(r)
        total_high = sum(r["high_severity"] for r in results)
        n_fail = sum(1 for r in results if not r["pass"])
        print(f"\n{'='*50}\nTOTAL: {len(results)} files, {n_fail} FAIL, {total_high} high-severity findings")
    return 0 if all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
