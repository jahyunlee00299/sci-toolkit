"""Synthetic fixtures for the academic-poster tests (no private text, no real logos)."""
from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw

VOCAB = ("enzyme cascade converts substrate into product under mild conditions while cofactor regeneration maintains "
         "the redox balance and the reaction reaches high conversion within several hours at moderate temperature "
         "the optimized system showed stable activity across repeated batches and the yield increased with higher "
         "loading of the dehydrogenase and the oxidase because the intermediate accumulated more slowly than expected "
         "these results indicate that sequential catalysis can avoid thermodynamic limits of single step reactions "
         "and that the integrated process offers a practical route for sustainable production of platform chemicals").split()
CAP_WORDS = [40, 50, 60, 50, 40, 60]            # words per caption (round test values)
SECTION_WORDS = {"abstract": 150, "introduction": 200, "conclusion": 60}


def words(n: int, seed: int) -> str:
    rnd = random.Random(seed)
    out, since = [], 0
    for i in range(n):
        w = rnd.choice(VOCAB)
        since += 1
        if i == 0 or out[-1].endswith("."):
            w = w.capitalize()
        if since >= rnd.randint(9, 15) and i != n - 1:
            w += "."
            since = 0
        out.append(w)
    out[-1] = out[-1].rstrip(".") + "."
    return " ".join(out)


def figure_png(path: Path, w_cm: float, h_cm: float, dpi: int = 300, seed: int = 1) -> Path:
    W, H = int(w_cm / 2.54 * dpi), int(h_cm / 2.54 * dpi)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    rnd = random.Random(seed)
    d.rectangle([W * 0.08, H * 0.05, W * 0.97, H * 0.88], outline="black", width=max(3, W // 400))
    for k in range(5):
        x0 = W * (0.12 + 0.17 * k)
        d.rectangle([x0, H * (0.88 - rnd.uniform(0.2, 0.7)), x0 + W * 0.1, H * 0.88], fill=(110, 110, 110) if k % 2 else (40, 40, 40))
    im.save(path, dpi=(dpi, dpi))
    return path


def make_assets(d: Path) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    figs = []
    for i, (w, h) in enumerate([(25, 16), (22, 18), (30, 11), (26, 14), (24, 12), (26, 13)], 1):
        figure_png(d / f"fig{i}.png", w, h, 300, i)
        figs.append(d / f"fig{i}.png")
    crest = figure_png(d / "logo_left.png", 6.0, 8.0, 300, 11)
    lab = figure_png(d / "logo_right.png", 9.0, 8.0, 300, 12)
    return {"figs": figs, "left": crest, "right": lab}


def results_spec(d: Path, preset: str = "a0_portrait", kind: str = "results") -> Path:
    a = make_assets(d)
    caps = []
    for i, n in enumerate(CAP_WORDS, 1):
        lead = words(8, 100 + i).rstrip(".")
        body_n = n - 2 - 8
        caps.append({"n": i, "lead": lead + ".", "body": words(body_n, 200 + i)})
    spec = {
        "schema": "academic-poster/spec/1", "kind": kind, "preset": preset,
        "title": "Coupled Dehydrogenase Cascade with Cofactor Recycling for Glucose Oxidation",
        "authors": [{"name": "A. Author", "affil": [1], "presenter": True},
                    {"name": "B. Coauthor", "affil": [1]},
                    {"name": "P. Investigator", "affil": [1], "corresponding": True}],
        "affiliations": ["Department of Biotechnology, Example University, Example City 00000, Country"],
        "contact": "* E-mail: lab@example.org  Phone: +00-0-0000-0000",
        "logos": {"left": str(a["left"]), "right": str(a["right"])},
        "sections": [
            {"id": "abstract", "heading": "Abstract", "paragraphs": [words(SECTION_WORDS["abstract"], 1)]},
            {"id": "introduction", "heading": "Introduction",
             "paragraphs": [words(SECTION_WORDS["introduction"] // 2, 2), words(SECTION_WORDS["introduction"] // 2, 3)]},
            {"id": "results", "heading": "Results", "grid": {"cols": 2},
             "figures": [{"id": f"fig{i}", "path": str(p), "kind": "data", "caption": caps[i - 1]} for i, p in enumerate(a["figs"], 1)]},
            {"id": "conclusion", "heading": "Conclusion", "paragraphs": [words(SECTION_WORDS["conclusion"], 4)]},
            {"id": "references", "heading": "References",
             "paragraphs": [[{"t": "Author, A., Coauthor, B. (2025). Synthetic title of the source article. "},
                             {"t": "Journal of Examples", "i": True}, {"t": ", 12, 1-10."}]]},
        ],
        "draft": False, "version": "v1",
    }
    f = d / "spec.json"
    f.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    return f


TITLE_P = "Malate dehydrogenase loading and NADH recycling: a simulation proposal"


def sim_png(path: Path, w_cm: float = 22, h_cm: float = 14, top_strip_clean: bool = True, seed: int = 5) -> Path:
    """A SIM-like panel; the top band is blank unless top_strip_clean is False (ink there would be covered by the label)."""
    W, H = int(w_cm / 2.54 * 300), int(h_cm / 2.54 * 300)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    y0 = H * (0.02 if not top_strip_clean else 0.10)
    d.rectangle([W * 0.1, y0, W * 0.95, H * 0.9], outline="black", width=6)
    d.line([W * 0.12, H * 0.8, W * 0.4, H * 0.3, W * 0.9, H * 0.7], fill=(31, 58, 95), width=10)
    im.save(path, dpi=(300, 300))
    return path


def proposal_spec(d: Path, **over) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    sim1 = sim_png(d / "sim1.png", 22, 14)
    spec = {
        "schema": "academic-poster/spec/1", "kind": "proposal", "preset": "a0_portrait_proposal",
        "title": TITLE_P,
        "authors": [{"name": "Student Name", "affil": [1], "presenter": True}],
        "affiliations": ["Course Example, Example University (placeholder)"],
        "sections": [
            {"id": "question", "heading": "Question",
             "paragraphs": ["How much malate dehydrogenase is needed before NADH recycling stops being the limiting step of a coupled assay?"]},
            {"id": "evidence", "heading": "Evidence so far",
             "paragraphs": [{"runs": "Malate dehydrogenase converts oxaloacetate and NADH to malate and NAD+ in a reversible reaction.", "tier": "direct"},
                            {"runs": "Lactate dehydrogenase assays show a similar saturation of turnover with enzyme loading.", "tier": "indirect"}]},
            {"id": "hypothesis", "heading": "Hypothesis",
             "paragraphs": [{"runs": "H1: NAD+ turnover saturates once the enzyme loading exceeds the supply of oxaloacetate.", "tier": "hypothesis"}]},
            {"id": "model", "heading": "Model",
             "paragraphs": ["A two-state ordinary differential equation model of the cofactor pool, with Michaelis-Menten rates taken from the cited sources."]},
            {"id": "prediction", "heading": "Predicted turnover",
             "figures": [{"id": "sim1", "path": str(sim1), "kind": "sim", "sim_id": "SIM-1", "source": "sim/model.py",
                          "caption": {"n": 1, "lead": "NAD+ turnover versus enzyme loading.", "body": "Shaded band is parameter uncertainty.", "label_text": "SIM-1."}}],
             "sim_inputs": [{"parameter": "Enzyme loading", "value": "ASSUMED 2 U/mL", "source": "ASSUMED"},
                            {"parameter": "Michaelis constant", "value": "0.1 mM", "source": "10.1000/example.km.002"}]},
            {"id": "references", "heading": "References", "role": "reference",
             "paragraphs": ["1. Author et al. (2023) Example Journal 13. doi:10.1000/example.2023.001"]},
        ],
        "limitations": "The model covers one enzyme at one temperature; behavior outside 0.1 to 10 mM substrate is not examined.",
        "screen_date": "2026-01-15",
        "facts": [{"id": "f1", "claim": "search date", "value": "2026-01-15", "source": "search_log", "tier": "direct"},
                  {"id": "f2", "claim": "enzyme loading", "value": "2 U/mL", "source": "ASSUMED", "tier": "hypothesis"},
                  {"id": "f3", "claim": "Michaelis constant", "value": "0.1 mM", "source": "10.1000/example.km.002", "tier": "indirect"},
                  {"id": "f4", "claim": "substrate range", "value": "10 mM", "source": "ASSUMED", "tier": "hypothesis"}],
        "draft": True, "version": "v1",
    }
    spec.update(over)
    f = d / "spec.json"
    f.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    return f
