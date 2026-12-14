#!/usr/bin/env python3
"""Tests for avoid-ai-visuals scripts, on fixtures built in code (no binary files).

deck_audit tests are skipped when python-pptx is not installed.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import form_variety_check as fvc  # noqa: E402

try:
    import pptx  # noqa: F401
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    HAVE_PPTX = True
except ImportError:
    HAVE_PPTX = False


class FormVarietyTests(unittest.TestCase):
    def rows(self, kinds):
        return [{"file": f"fig{i}.png", "chart_kind": k} for i, k in enumerate(kinds)]

    def test_dominant_form_is_high(self):
        r = fvc.check_variety(self.rows(["bar"] * 4 + ["line"]))
        self.assertEqual(r["verdict"], "HIGH")
        self.assertEqual(r["top_kind"], "bar")

    def test_varied_set_is_ok(self):
        r = fvc.check_variety(self.rows(["bar", "line", "scatter", "box"]))
        self.assertEqual(r["verdict"], "OK")

    def test_too_few_and_empty(self):
        self.assertEqual(fvc.check_variety(self.rows(["bar", "bar"]))["verdict"], "TOO_FEW")
        self.assertEqual(fvc.check_variety([])["verdict"], "EMPTY")

    def test_malformed_row_is_skipped_not_guessed(self):
        r = fvc.check_variety([{"file": "a.png"}, {"file": "b.png", "chart_kind": "bar"}], min_n=1)
        self.assertEqual(r["n"], 1)
        self.assertEqual(len(r["errors"]), 1)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "m.json"
            m.write_text(json.dumps(self.rows(["bar"] * 5)), encoding="utf-8")
            p = subprocess.run([sys.executable, str(SCRIPTS / "form_variety_check.py"), str(m)],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 1)
            self.assertIn("HIGH", p.stdout)
            m.write_text(json.dumps(self.rows(["bar", "line", "scatter"])), encoding="utf-8")
            p = subprocess.run([sys.executable, str(SCRIPTS / "form_variety_check.py"), str(m)],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0)


@unittest.skipUnless(HAVE_PPTX, "python-pptx not installed")
class DeckAuditTests(unittest.TestCase):
    def build(self, path, dark=False, with_picture=False):
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.33), Inches(7.5)
        for i in range(5):
            s = prs.slides.add_slide(prs.slide_layouts[6])
            if dark:
                s.background.fill.solid()
                s.background.fill.fore_color.rgb = RGBColor(0x0B, 0x0B, 0x12)
            tb = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(12), Inches(1))
            tb.text_frame.text = f"Slide {i}"
            tb.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
            body = s.shapes.add_textbox(Inches(0.5), Inches(2), Inches(12), Inches(3))
            body.text_frame.text = "Activity 12.5 U/mg, 3.4 mM, 7.8 percent"
            body.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
            if with_picture:
                png = Path(path).with_suffix(".png")
                if not png.exists():
                    _write_png(png)
                s.shapes.add_picture(str(png), Inches(1), Inches(3), Inches(2), Inches(2))
        prs.save(str(path))

    def run_audit(self, path, *extra):
        return subprocess.run([sys.executable, str(SCRIPTS / "deck_audit.py"), str(path), *extra],
                              capture_output=True, text=True, encoding="utf-8")

    def test_dark_text_only_deck_is_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "dark.pptx"
            self.build(p, dark=True)
            r = self.run_audit(p, "--json")
            self.assertEqual(r.returncode, 1)
            rules = {f[1] for f in json.loads(r.stdout)["findings"]}
            self.assertIn("dark_ground", rules)
            self.assertIn("no_exhibit", rules)

    def test_light_deck_with_pictures_has_no_high(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "light.pptx"
            self.build(p, dark=False, with_picture=True)
            r = self.run_audit(p, "--json")
            highs = [f for f in json.loads(r.stdout)["findings"] if f[0] == "HIGH"]
            self.assertEqual(highs, [])

    def test_unreadable_file_is_blind(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.pptx"
            p.write_bytes(b"not a zip")
            r = self.run_audit(p)
            self.assertEqual(r.returncode, 2)
            self.assertIn("BLIND", r.stdout)


def _write_png(path):
    import struct
    import zlib

    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return c + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x80\x80\x80" * 4 for _ in range(4))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    Path(path).write_bytes(png)


if __name__ == "__main__":
    unittest.main()
