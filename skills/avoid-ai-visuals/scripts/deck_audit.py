"""Structural AI-tell audit for a .pptx deck (see references/slide_tells.md).

Reads the file with python-pptx only: no render, no network. It measures what the XML states, so a
rendered look still has to be checked by eye (render the slides and view the contact sheet).

Exit 0 = no HIGH finding, 1 = at least one HIGH/MED/LOW finding, 2 = BLIND (unreadable or no slides).
A theme-intended rule line or palette is reported as LOW, never HIGH.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

CAPS_EYEBROW = re.compile(r"^[A-Z][A-Z0-9 \-·&/]{5,}$")
MARKER = re.compile(r"^\s*\d{2}\s{1,3}\S")
NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?")
SECTION = re.compile(r"^\d+\.\s+\S")
SENTENCE_END = re.compile(r"[.?!]$")


def lum(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def solid_rgb(fill):
    try:
        if fill.type == 1:
            c = fill.fore_color.rgb
            return (c[0], c[1], c[2])
    except (AttributeError, TypeError, KeyError):
        pass
    return None


def frames(slide):
    """(shape, text, size_pt) for every non-empty text frame; size = largest run size or None."""
    out = []
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
            out.append((sh, sh.text_frame.text.strip(), max(sizes) if sizes else None))
    return out


def audit(path):
    prs = Presentation(str(path))
    slides = list(prs.slides)
    if not slides:
        return None
    n = len(slides)
    inner = range(1, n - 1) if n > 2 else range(n)
    rows, titles = [], []
    fonts, colors = set(), set()
    for i, s in enumerate(slides):
        fr = frames(s)
        sized = [f for f in fr if f[2]]
        title = max(sized, key=lambda f: f[2]) if sized else (fr[0] if fr else None)
        t_text = title[1].replace("\n", " ") if title else ""
        t_top = title[0].top if title else 0
        pics = sum(1 for sh in s.shapes if sh.shape_type == 13)
        tables = sum(1 for sh in s.shapes if sh.has_table)
        charts = sum(1 for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
        # a diagram drawn from 4+ real autoshapes (boxes, arrows) counts as one exhibit; thin rules and
        # full-bleed backgrounds do not
        parts = [sh for sh in s.shapes if sh.shape_type == 1 and sh.height >= Emu(45720)
                 and not (sh.width >= prs.slide_width * 0.95 and sh.height >= prs.slide_height * 0.95)]
        charts += 1 if len(parts) >= 4 else 0
        bg = solid_rgb(s.background.fill)
        full = [solid_rgb(sh.fill) for sh in s.shapes
                if sh.shape_type == 1 and sh.width >= prs.slide_width * 0.95 and sh.height >= prs.slide_height * 0.95]
        full = [c for c in full if c]
        ground = bg or (full[0] if full else None)
        eyebrow = [f for f in fr if f[2] and f[2] <= 16 and f[0].top < t_top and f is not title]
        body = [f for f in fr if f is not title and f not in eyebrow and not (f[2] and f[2] <= 11)]
        words = sum(len(f[1].split()) for f in body)
        nums = sum(len(NUM_TOKEN.findall(f[1])) for f in body)
        thin = [sh for sh in s.shapes if sh.shape_type == 1 and sh.height < Emu(45720) and sh.width > Emu(1828800)
                and title and 0 <= sh.top - (title[0].top + title[0].height) < Emu(548640)]
        for sh in s.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            fonts.add(r.font.name)
                        try:
                            c = r.font.color.rgb
                            colors.add((c[0], c[1], c[2]))
                        except (AttributeError, TypeError):
                            pass
            c = solid_rgb(sh.fill) if sh.shape_type == 1 else None
            if c:
                colors.add(c)
        rows.append(dict(i=i + 1, title=t_text, exhibits=pics + tables + charts, dark=bool(ground and lum(ground) < 0.2),
                         eyebrow=bool(eyebrow), caps=any(CAPS_EYEBROW.match(f[1]) for f in eyebrow + ([title] if title else [])),
                         marker=bool(MARKER.match(t_text)), words=words, nums=nums, thin_rule=bool(thin)))
        titles.append(t_text)
    return n, inner, rows, fonts, colors, titles


def is_neutral(c, tol=28):
    return max(c) - min(c) <= tol


def findings(n, inner, rows, fonts, colors):
    out = []
    inner_rows = [rows[i] for i in inner]
    dark = [r["i"] for r in rows if r["dark"]]
    if len(dark) >= n * 0.5:
        out.append(("HIGH", "dark_ground", f"{len(dark)}/{n} slides have a near-black ground; academic default is white unless a dark room was asked for"))
    bare = [r["i"] for r in inner_rows if r["exhibits"] == 0]
    # Thresholds calibrated on public CC-BY research decks (human baseline: 17-25% of content slides
    # without an exhibit, 3-22% numeric text-only slides); an AI-built deck measured 100% and 50%.
    if inner_rows and len(bare) > 0.4 * len(inner_rows):
        out.append(("HIGH", "no_exhibit", f"{len(bare)}/{len(inner_rows)} content slides have no figure, table or chart: {bare}"))
    numeric = [r["i"] for r in inner_rows if r["exhibits"] == 0 and r["nums"] >= 3]
    if len(numeric) >= 3 and len(numeric) > 0.3 * len(inner_rows):
        out.append(("HIGH", "numbers_as_bullets", f"slides {numeric} carry 3+ numbers as text only; a table or chart reads faster"))
    eb = [r["i"] for r in rows if r["eyebrow"]]
    if len(eb) >= 0.6 * n:
        out.append(("MED", "eyebrow_repeat", f"a small label sits above the title on {len(eb)}/{n} slides (template chrome)"))
    caps = [r["i"] for r in rows if r["caps"]]
    if len(caps) >= 2:
        out.append(("MED", "caps_eyebrow", f"ALL-CAPS Latin label on slides {caps}"))
    mk = [r["i"] for r in rows if r["marker"]]
    if len(mk) >= 3:
        out.append(("MED", "number_markers", f"decorative 01/02/03 markers in titles on {len(mk)} slides"))
    # "2. Results" style numbered section headings are the usual journal-club format, not topic-label titles
    labels = [r["i"] for r in inner_rows if not (len(r["title"].split()) >= 4 or SENTENCE_END.search(r["title"]) or SECTION.match(r["title"]))]
    if inner_rows and len(labels) > 0.5 * len(inner_rows):
        out.append(("MED", "label_titles", f"{len(labels)}/{len(inner_rows)} titles are topic labels, not takeaways: {labels}"))
    # About 40 words is the usual advice; the public human decks averaged 38-49 words per slide, so only
    # slides far above that are flagged.
    heavy = [(r["i"], r["words"]) for r in inner_rows if r["words"] > 70]
    if heavy:
        out.append(("MED", "word_budget", f"over 70 words of body text: {heavy}"))
    rule = [r["i"] for r in rows if r["thin_rule"]]
    if len(rule) >= 0.6 * n:
        out.append(("LOW", "title_rule", f"thin rule under the title on {len(rule)}/{n} slides (fine if the theme is rule-based)"))
    if len(fonts) > 1:
        out.append(("MED", "font_count", f"{len(fonts)} font families: {sorted(fonts)}"))
    chroma = {c for c in colors if not is_neutral(c)}
    if len(chroma) > 3:
        out.append(("LOW", "palette_size", f"{len(chroma)} distinct non-neutral colors (academic default: 3 or fewer)"))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        res = audit(Path(a.pptx))
    except Exception as e:  # unreadable file is BLIND, not a pass
        print(f"BLIND: cannot read deck: {e}")
        return 2
    if res is None:
        print("BLIND: deck has no slides")
        return 2
    n, inner, rows, fonts, colors, titles = res
    fl = findings(n, inner, rows, fonts, colors)
    if a.json:
        print(json.dumps({"slides": n, "findings": fl, "titles": titles}, ensure_ascii=False, indent=1))
    else:
        print("GHOST DECK (read the titles in order; do they tell the argument?)")
        for r in rows:
            print(f"  {r['i']:>2}. {r['title']}")
        for sev, rule, msg in fl:
            print(f"{sev:4} {rule}: {msg}")
        print(f"slides={n} findings={len(fl)} high={sum(1 for f in fl if f[0] == 'HIGH')}")
    return 1 if fl else 0


if __name__ == "__main__":
    sys.exit(main())
