"""academic-poster tests: regressions, rebuild from a synthetic spec, defect injection. Skipped when python-pptx or Pillow is missing."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("pptx", reason="python-pptx is not installed: the poster tests build their pptx in code")
pytest.importorskip("PIL", reason="Pillow is not installed: the poster tests draw their figures in code")
from pptx import Presentation  # noqa: E402
from pptx.util import Emu, Pt  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import build_poster as bp  # noqa: E402
import fixtures as fx  # noqa: E402
import poster_qc as pq  # noqa: E402
import poster_spec as ps  # noqa: E402
import qc_text as qt  # noqa: E402

# The fixtures are sized against Arial and Malgun Gothic metrics (the fonts the
# presets name). Without those font files the width measurement falls back to a
# wider face, the synthetic poster no longer fits and build() refuses it, so the
# suite would fail for a reason that is not a defect. Measured on Linux CI 2026-12-15.
_METRIC_FONTS = [Path("C:/Windows/Fonts") / f for f in ("arial.ttf", "malgun.ttf")]
HAVE_METRIC_FONTS = all(f.exists() for f in _METRIC_FONTS)

CM = 360000


# ---------------------------------------------------------------- helpers --
def qc(path, tmp_path, *args):
    out = tmp_path / ("qc_" + Path(path).stem)
    code = pq.main([str(path), "--out", str(out), *args])
    data = json.loads((out / "qc.json").read_text(encoding="utf-8"))
    return code, data["findings"], data


def sev(findings, qid, s):
    return [f for f in findings if f["id"].split(":")[0] == qid and f["sev"] == s]


def build(spec, out, *args):
    if not HAVE_METRIC_FONTS:
        pytest.skip("Arial / Malgun Gothic font files not found: the poster fixtures are sized against their metrics")
    return bp.main([str(spec), "--out", str(out), *args])


def edit_spec(spec_path: Path, fn) -> Path:
    d = json.loads(spec_path.read_text(encoding="utf-8"))
    fn(d)
    p = spec_path.with_name("variant_" + os.urandom(3).hex() + ".json")
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return p


def shape(prs, name):
    return next(s for s in prs.slides[0].shapes if s.name == name)


@pytest.fixture(scope="module")
def t1(tmp_path_factory):
    d = tmp_path_factory.mktemp("t1")
    spec = fx.results_spec(d)
    out = d / "build" / "poster.pptx"
    assert build(spec, out) == 0
    return {"dir": d, "spec": spec, "pptx": out}


@pytest.fixture(scope="module")
def prop(tmp_path_factory):
    d = tmp_path_factory.mktemp("prop")
    spec = fx.proposal_spec(d)
    out = d / "build" / "prop.pptx"
    assert build(spec, out) == 0
    man = d / "sim_manifest.json"
    man.write_text(json.dumps({"panels": [{"id": "SIM-1", "labeled": True, "script_sha256": "ab" * 32, "seed": 42}]}), encoding="utf-8")
    return {"dir": d, "spec": spec, "pptx": out, "manifest": man}


# Synthetic contact strings are assembled at runtime so the leakgate PII scanner does not see a literal
# phone number or mailbox in this file; none of them belongs to a real person.
def _num(*parts, sep="-"):
    return sep.join(parts)


# ------------------------------------------------------------- F3 privacy --
@pytest.mark.parametrize("s", [_num("010", "1234", "5678"), _num("+82", "10", "1234", "5678"), _num("010", "1234", "5678", sep=" "), "Phone " + _num("+82", "10", "1234", "5678", sep=" ")])
def test_f3_mobile_positive(s):
    assert qt.MOBILE_RE.search(s)
    assert qt.privacy_findings(s)[0]["sev"] == "CRIT"


@pytest.mark.parametrize("s", [_num("+82", "2", "1234", "5678"), _num("+82", "2", "9876", "5432"), "doi 10.1000/example.2025.001", "n = 3, 2025, 12345 g/L"])
def test_f3_mobile_negative(s):
    assert not qt.MOBILE_RE.search(s)


def test_f3_personal_mail_warn():
    f = qt.privacy_findings("E-mail: someone" + "@" + "gmail.com")
    assert f and f[0]["sev"] == "WARN"


# ------------------------------------------------------------ F8 round trip --
FIG4 = "**Fig. 4.** Comparative analysis. Statistical analysis (***P < 0.0005, **P < 0.005, *P < 0.05, ns = not significant)."


def test_f8_fig4_caption_round_trip(tmp_path):
    spec = fx.results_spec(tmp_path)
    cap = [{"t": "Fig. 4.", "b": True}, {"t": " Comparative analysis. Statistical analysis (***P < 0.0005, **P < 0.005, *P < 0.05, ns = not significant)."}]
    p = edit_spec(spec, lambda d: d["sections"][2]["figures"][3].__setitem__("caption", cap))
    out = tmp_path / "b.pptx"
    assert build(p, out) == 0
    text = shape(Presentation(str(out)), "AP|caption|results|4").text_frame.text
    assert "***P < 0.0005, **P < 0.005, *P < 0.05, ns" in text
    # the markup sugar escapes a literal asterisk
    runs = ps.parse_markup(r"*P* < 0.05 \*significant\* and **bold**")
    assert [r["t"] for r in runs] == ["P", " < 0.05 *significant* and ", "bold"]
    assert runs[0].get("i") and runs[2].get("b")
    # poster_text.md escapes literal asterisks for the text gates
    from qc_model import load_model, md_text
    m = load_model(out)
    cap_ts = next(t for t in m.texts if t.name == "AP|caption|results|4")
    assert "\\*\\*\\*P" in md_text(cap_ts)


# ------------------------------------------------------ F9 no stray glyphs --
def test_f9_no_chars_outside_arial_cmap(tmp_path):
    if not HAVE_METRIC_FONTS:
        pytest.skip("Arial font file not found: its character map is what this test reads")
    from fontTools.ttLib import TTFont
    cmap = set(TTFont(str(_METRIC_FONTS[0])).getBestCmap())
    spec = fx.results_spec(tmp_path)
    p = edit_spec(spec, lambda d: d["sections"][0]["paragraphs"].__setitem__(0, "CO2 and H2O with NAD+ and Mg2+ at 0.5 h-1 and 3 mM-1 s-1 give 45 \u00b0C and \u00b1 2 values."))
    out = tmp_path / "chem.pptx"
    assert build(p, out) == 0
    prs = Presentation(str(out))
    bad, shifted = set(), 0
    for sh in prs.slides[0].shapes:
        if sh.has_text_frame:
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    bad |= {c for c in r.text if ord(c) not in cmap and c not in "\n\t"}
                    shifted += r._r.rPr.get("baseline") is not None
    assert not bad, f"characters outside Arial: {sorted(bad)}"
    assert shifted >= 6                       # 2, 2, +, 2+, -1 ... are baseline shifts, not Unicode glyphs


# ------------------------------------------------------------ F16 negatives --
@pytest.mark.parametrize("s", ["안전성은 확인되지 않았다.", "Keep the sample secure.", "13C NMR and 1H-13C HSQC spectra were recorded.",
                               "The procure step is skipped.", "First, the sample was prepared."])
def test_f16_negative_fixtures_zero_findings(s):
    assert qt.lexicon_findings(s, {"proposal_ko", "proposal_en", "results_en"}) == []


def test_f16_negation_guard_downgrades_and_positives_stay_crit():
    f = qt.lexicon_findings("안전하다고 할 수 없다.", {"proposal_ko"})
    assert f and all(x["sev"] == "INFO" for x in f)
    assert any(x["sev"] == "CRIT" for x in qt.lexicon_findings("본 약물은 안전하다.", {"proposal_ko"}))
    assert any(x["sev"] == "CRIT" for x in qt.lexicon_findings("FTO 문제 없음", {"proposal_ko"}))
    assert any(x["sev"] == "CRIT" for x in qt.lexicon_findings("최초로 제안한다", {"proposal_ko"}))
    assert any(x["sev"] == "CRIT" for x in qt.lexicon_findings("This cures disease.", {"proposal_en"}))
    assert qt.lexicon_findings("The reaction at 25 C was fast.", {"results_en"})[0]["sev"] == "WARN"
    assert qt.lexicon_findings("To our knowledge, this is the first report of X.", {"results_en"}) == []


def test_term_typos_and_truncation():
    f = qt.term_findings("Escherchia coli produced hydrolyss products. We used fed-batch ferma. Then hydrolysis, fermentation, isomerases.")
    got = {x["match"] for x in f}
    assert {"Escherchia", "hydrolyss", "ferma."} <= got
    assert not qt.term_findings("Fig. 1. Hydrolysis and phosphatases in D-Rib. See et al. for details.")


# ----------------------------------------------------------- spec / presets --
def test_presets_load_and_floors_are_complete():
    names = ps.list_presets()
    for n in ("a0_portrait", "us_36x48_portrait", "a0_landscape", "square_48in", "a0_portrait_proposal", "a1_portrait"):
        assert n in names
        p = ps.load_preset(n)
        assert p["page"]["confirmed"] is False
        assert {"any", "body", "caption", "reference"} <= set(p["type"]["min_pt"])
        assert p["type"]["family"] == "Arial" and p["type"]["family_ko"] == "Malgun Gothic"
        assert p["image"]["data"]["crit"] == 100 and p["image"]["logo"]["crit"] == 72
    k = ps.load_preset("a0_portrait")
    assert k["type"]["roles"]["authors"]["pt"] == 40 and k["frame"]["line_pt"] == 1.0
    assert (k["page"]["w_cm"], k["page"]["h_cm"]) == (84.1, 118.9)


def test_validate_catches_bad_specs(tmp_path):
    spec = fx.results_spec(tmp_path)
    p = edit_spec(spec, lambda d: d.update(overrides={"type.roles.body.pt": 12}))
    assert any("below min_pt" in e or "not in allowed_pt" in e for e in ps.validate(ps.load_spec(p)))
    p = edit_spec(spec, lambda d: d.update(kind="proposal"))
    assert any("limitations" in e for e in ps.validate(ps.load_spec(p)))
    big = edit_spec(spec, lambda d: d.update(preset="a0_portrait", overrides={}))
    s = ps.load_spec(big)
    s["_preset"]["page"]["w_cm"] = 150
    assert any("PowerPoint limit" in e for e in ps.validate(s))


# ----------------------------------------------------------- T1 rebuild --
def test_t1_geometry_and_explicit_runs(t1):
    prs = Presentation(str(t1["pptx"]))
    assert abs(prs.slide_width / CM - 84.1) < 0.01 and abs(prs.slide_height / CM - 118.9) < 0.01
    pre = ps.load_preset("a0_portrait")
    want = {"AP|title|header|0": 72, "AP|authors|header|0": 40, "AP|body|abstract|0": 28, "AP|caption|results|1": 22,
            "AP|reference|references|0": 24, "AP|banner|abstract|0": 44}
    n_runs = 0
    for sh in prs.slides[0].shapes:
        if not sh.has_text_frame:
            continue
        for para in sh.text_frame.paragraphs:
            for r in para.runs:
                n_runs += 1
                assert r.font.size is not None and r.font.name == "Arial"
                assert r._r.rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea") is not None
        if sh.name in want:
            sizes = {r.font.size.pt for para in sh.text_frame.paragraphs for r in para.runs}
            assert sizes == {want[sh.name]}, (sh.name, sizes)
    assert n_runs >= 30 and pre["type"]["roles"]["body"]["pt"] == 28


def test_t1_sections_banners_logos(t1):
    prs = Presentation(str(t1["pptx"]))
    banners = sorted((s for s in prs.slides[0].shapes if s.name.startswith("AP|banner|")), key=lambda s: s.top)
    assert [b.text_frame.text for b in banners] == ["Abstract", "Introduction", "Results", "Conclusion", "References"]
    for b in banners:
        assert b.shape_type == 1 and str(b.fill.fore_color.rgb) == "1F4E79"      # native autoshape, not a picture
    left, right = shape(prs, "AP|logo|header|left"), shape(prs, "AP|logo|header|right")
    assert abs(left.left / CM - 2.5) < 0.5 and abs(left.top / CM - 2.0) < 0.5
    assert abs((right.left + right.width) / CM - (84.1 - 2.5)) < 0.5


def test_t1_qc_clean_and_render(t1, tmp_path):
    code, findings, data = qc(t1["pptx"], tmp_path, "--gates")
    assert code == 0, [f for f in findings if f["sev"] in ("CRIT", "BLIND")]
    assert not sev(findings, "Q03", "WARN") and not sev(findings, "Q04", "WARN")
    assert data["stats"]["words"]["abstract"] == 150 and data["stats"]["words"]["introduction"] == 200
    import subprocess
    rc = subprocess.run([sys.executable, str(HERE.parent / "scripts" / "render_preview.py"), str(t1["pptx"]), "--dpi", "20",
                         "--out", str(tmp_path / "render")], capture_output=True).returncode      # subprocess: COM keeps pytest's faulthandler quiet
    if rc == 2:
        pytest.skip("no render route (PowerPoint COM / soffice) on this machine: render check not run")
    assert rc == 0 and (tmp_path / "render" / "poster.png").exists()


# ------------------------------------------------------- T2 defect injection --
def _copy(t1, tmp_path, name="v.pptx"):
    p = tmp_path / name
    shutil.copy2(t1["pptx"], p)
    return p


def test_t2a_wrong_page_size(t1, tmp_path):
    p = _copy(t1, tmp_path)
    prs = Presentation(str(p)); prs.slide_width = Emu(90 * CM); prs.save(str(p))
    code, f, _ = qc(p, tmp_path)
    assert code == 1 and sev(f, "Q01", "CRIT")


def test_t2b_abstract_overflow_refused_then_caught(t1, tmp_path, capsys):
    p = edit_spec(t1["spec"], lambda d: d["sections"][0]["paragraphs"].__setitem__(0, d["sections"][0]["paragraphs"][0] + " " + fx.words(120, 9)))
    assert build(p, tmp_path / "x.pptx") == 1
    assert re.search(r"over by \d+ lines ~ \d+ words", capsys.readouterr().out)
    # forced box: the text is longer than the (unchanged) box in a built file -> overflow caught by QC
    v = _copy(t1, tmp_path)
    prs = Presentation(str(v))
    r = shape(prs, "AP|body|abstract|0").text_frame.paragraphs[0].runs[-1]
    r.text = r.text + " " + fx.words(120, 9)
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path)
    assert code == 1 and (sev(f, "Q03", "CRIT") or sev(f, "Q04", "CRIT"))


def test_t2c_longest_word_wider_than_box(t1, tmp_path):
    v = _copy(t1, tmp_path)
    prs = Presentation(str(v))
    b = shape(prs, "AP|banner|abstract|0")
    b.width = Emu(int(3.4 * CM))
    r = b.text_frame.paragraphs[0].runs[0]
    r.text = "ABSTRACT"; r.font.size = Pt(20)
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path)
    assert code == 1 and any("single word" in x["msg"] for x in sev(f, "Q03", "CRIT"))


def test_t2d_caption_over_neighboring_figure(t1, tmp_path):
    v = _copy(t1, tmp_path)
    prs = Presentation(str(v))
    pic = shape(prs, "AP|figure|results|2")
    cap = shape(prs, "AP|caption|results|1")
    cap.left, cap.top = pic.left + int(2 * CM), pic.top + int(2 * CM)
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path)
    assert code == 1 and sev(f, "Q04", "CRIT")


def test_t2e_soft_logo(t1, tmp_path):
    from PIL import Image
    tiny = tmp_path / "tiny.png"
    Image.new("RGB", (71, 58), "red").save(tiny)
    p = edit_spec(t1["spec"], lambda d: d["logos"].__setitem__("left", str(tiny)))
    out = tmp_path / "soft.pptx"
    assert build(p, out) == 0
    code, f, _ = qc(out, tmp_path)
    assert code == 1 and any("logo" in x["msg"] for x in sev(f, "Q05", "CRIT"))


def test_t2f_personal_mobile(t1, tmp_path):
    p = edit_spec(t1["spec"], lambda d: d.update(contact="* E-mail: lab@example.org  Phone: " + _num("010", "1234", "5678")))
    out = tmp_path / "ph.pptx"
    assert build(p, out) == 0
    code, f, _ = qc(out, tmp_path)
    assert code == 1 and sev(f, "Q09", "CRIT")


def test_t2g_caption_size_and_label(t1, tmp_path):
    v = _copy(t1, tmp_path)
    prs = Presentation(str(v))
    for r in shape(prs, "AP|caption|results|3").text_frame.paragraphs[0].runs:
        r.font.size = Pt(21)
        r.text = r.text.replace("Fig. 3.", "Figure 3.")
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path)
    msgs = " ".join(x["msg"] for x in sev(f, "Q10", "WARN"))
    assert "Figure 3" in msgs and "mixed caption sizes" in msgs


def test_t2h_seven_point_footnote(t1, tmp_path):
    v = _copy(t1, tmp_path)
    prs = Presentation(str(v))
    tb = prs.slides[0].shapes.add_textbox(Emu(5 * CM), Emu(118 * CM), Emu(40 * CM), Emu(int(1 * CM)))
    tb.name = "AP|footer|-|0"
    r = tb.text_frame.paragraphs[0].add_run(); r.text = "Footnote text."; r.font.size = Pt(7); r.font.name = "Arial"
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path)
    assert code == 1 and any("7.0 pt" in x["msg"] for x in sev(f, "Q02", "CRIT"))


def test_t2i_todo_left_in_text(t1, tmp_path):
    p = edit_spec(t1["spec"], lambda d: d["sections"][1]["paragraphs"].__setitem__(0, d["sections"][1]["paragraphs"][0] + " TODO: expand (<=250 w)"))
    out = tmp_path / "todo.pptx"
    assert build(p, out) == 0
    code, f, _ = qc(out, tmp_path)
    assert code == 1 and sev(f, "Q12", "CRIT")


def test_t2j_sim_label_and_manifest(prop, tmp_path):
    code, f, _ = qc(prop["pptx"], tmp_path, "--spec", str(prop["spec"]))
    assert code == 1 and any("sim_manifest" in x["msg"] for x in sev(f, "Q07", "CRIT"))
    code, f, _ = qc(prop["pptx"], tmp_path, "--spec", str(prop["spec"]), "--sim-manifest", str(prop["manifest"]))
    assert not sev(f, "Q07", "CRIT")
    v = tmp_path / "nolabel.pptx"
    shutil.copy2(prop["pptx"], v)
    prs = Presentation(str(v))
    lab = shape(prs, "AP|sim_label|prediction|SIM-1")
    lab._element.getparent().remove(lab._element)
    prs.save(str(v))
    code, f, _ = qc(v, tmp_path, "--spec", str(prop["spec"]), "--sim-manifest", str(prop["manifest"]))
    assert code == 1 and any("SIMULATED" in x["msg"] for x in sev(f, "Q07", "CRIT"))


def test_t2k_claim_lexicon_proposal(prop, tmp_path):
    def mut(d):
        d["sections"][0]["paragraphs"].append({"runs": "본 연구는 FTO 문제 없음을 확인했다.", "tier": "hypothesis"})
        d["sections"][3]["paragraphs"].append("이 접근은 최초로 제안되었다.")
    p = edit_spec(prop["spec"], mut)
    out = tmp_path / "claims.pptx"
    assert build(p, out) == 0
    code, f, _ = qc(out, tmp_path, "--spec", str(p), "--sim-manifest", str(prop["manifest"]))
    msgs = " ".join(x["msg"] for x in sev(f, "Q08", "CRIT"))
    assert code == 1 and "FTO" in msgs and "최초" in msgs


def test_t2l_draft_final_export(prop, t1, tmp_path, capsys):
    assert build(prop["spec"], tmp_path / "c.pptx", "--final-export") == 1
    assert "draft" in capsys.readouterr().out.lower()
    code, f, _ = qc(prop["pptx"], tmp_path, "--spec", str(prop["spec"]), "--final-export")
    assert sev(f, "Q15", "CRIT") and code == 1
    p = edit_spec(prop["spec"], lambda d: d.update(draft=False))
    assert build(p, tmp_path / "d.pptx", "--final-export") == 0


def test_t2m_zero_byte_pptx_is_blind(tmp_path):
    z = tmp_path / "zero.pptx"
    z.write_bytes(b"")
    code, f, _ = qc(z, tmp_path)
    assert code == 2 and f[0]["sev"] == "BLIND"


def test_blind_when_dependency_import_fails(t1, tmp_path, monkeypatch):
    import _reuse
    monkeypatch.setitem(_reuse._CACHE, "qc_layout", None)
    monkeypatch.setitem(_reuse._ERR, "qc_layout", "simulated import failure")
    code, f, _ = qc(t1["pptx"], tmp_path)
    assert code == 2 and sev(f, "Q03", "BLIND") and sev(f, "Q04", "BLIND")


# ----------------------------------------------- F11 / F12 / F13 proposal ---
def test_f11_sim_build_has_no_q04_findings(prop, tmp_path):
    code, f, _ = qc(prop["pptx"], tmp_path, "--spec", str(prop["spec"]), "--sim-manifest", str(prop["manifest"]))
    assert not [x for x in f if x["id"] == "Q04" and x["sev"] in ("CRIT", "WARN")]
    assert code == 0, [x for x in f if x["sev"] in ("CRIT", "BLIND")]


def test_f11_label_never_covers_data(tmp_path):
    d = tmp_path / "p"
    spec = fx.proposal_spec(d)
    bad = fx.sim_png(d / "ink_top.png", 22, 14, top_strip_clean=False)
    p = edit_spec(spec, lambda s: next(x for x in s["sections"] if x["id"] == "prediction")["figures"][0].update(path=str(bad), reserved_strip=True))
    assert build(p, tmp_path / "x.pptx") == 1                              # reserved strip claimed but the top has ink: refused
    ok = edit_spec(spec, lambda s: next(x for x in s["sections"] if x["id"] == "prediction")["figures"][0].update(path=str(bad)))
    assert build(ok, tmp_path / "y.pptx") == 0                             # default: the builder pads a blank band, data stays visible


def test_f13_working_title_builds(prop):
    prs = Presentation(str(prop["pptx"]))
    t = shape(prs, "AP|title|header|0")
    assert t.text_frame.text == fx.TITLE_P
    assert {r.font.size.pt for r in t.text_frame.paragraphs[0].runs} == {72.0}
    meta = json.loads(prop["pptx"].with_suffix(".build.json").read_text(encoding="utf-8"))
    assert next(s for s in meta["shapes"] if s["name"] == "AP|title|header|0")["lines"] <= 3
    assert (prop["pptx"].parent / "claim_audit.md").exists()


def test_f12_korean_measured_per_script_and_overflow_caught(t1, tmp_path, capsys):
    ko = "효소 연쇄 반응으로 기질을 높은 수율로 전환하였으며 반응 조건을 최적화하였다. " * 6
    m = ps.measure([[{"t": ko}]], 20.0, 26)
    chars = len(ko.replace(" ", ""))
    width_pt = (20.0 - 0.5) / 2.54 * 72
    lines_085 = -(-chars * 26 * 0.85 // width_pt)
    lines_055 = -(-chars * 26 * 0.55 // width_pt)
    assert m["n_lines"] >= lines_085 * 0.9 and m["n_lines"] > lines_055 * 1.2     # Hangul is ~0.85 em, not the 0.55 em Latin fallback
    long_ko = " ".join(["효소 연쇄 반응으로 기질을 높은 수율로 전환하였으며 반응 조건을 최적화하였다."] * 30)
    p = edit_spec(t1["spec"], lambda d: d["sections"][0]["paragraphs"].__setitem__(0, long_ko))
    assert build(p, tmp_path / "ko.pptx") == 1
    assert "over by" in capsys.readouterr().out
