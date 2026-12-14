"""docx_images.py, render_com.py, render_preview.py: BLIND contract (exit 2, never 0) and the pure helpers."""
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import docx_images as DI  # noqa: E402
import render_com as RC  # noqa: E402
import render_preview as RP  # noqa: E402

PIL_Image = pytest.importorskip("PIL.Image")


def _png_bytes(color=(10, 120, 60)):
    b = io.BytesIO()
    PIL_Image.new("RGB", (8, 8), color).save(b, "PNG")
    return b.getvalue()


def _w(text):
    return f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>'


def _docx(path, with_image=True):
    """Minimal docx: image paragraph followed by a caption paragraph."""
    body = _w("Intro about malate dehydrogenase.")
    if with_image:
        body += '<w:p><w:r><w:drawing><a:blip r:embed="rId5"/></w:drawing></w:r></w:p>'
        body += _w("Figure 1. Malate dehydrogenase activity in E. coli lysate.")
    doc = ('<?xml version="1.0" encoding="UTF-8"?><w:document '
           'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
           f'<w:body>{body}</w:body></w:document>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId5" Type="image" Target="media/image1.png"/></Relationships>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels", rels)
        if with_image:
            z.writestr("word/media/image1.png", _png_bytes())
    return path


# ---------------- docx_images ----------------

def test_docx_images_extracts_png_with_following_caption(tmp_path, capsys):
    d = _docx(tmp_path / "paper.docx")
    out = tmp_path / "imgs"
    rows = DI.extract(d, out)
    assert len(rows) == 1
    k, name, cap = rows[0]
    assert name.endswith("image1.png") and name.startswith("00_")
    assert cap.startswith("Figure 1. Malate dehydrogenase")
    assert (out / name).read_bytes() == _png_bytes()          # real bytes written, not a stub


def test_docx_images_cli_exit_codes(tmp_path, monkeypatch, capsys):
    good = _docx(tmp_path / "good.docx")
    none = _docx(tmp_path / "none.docx", with_image=False)
    monkeypatch.setattr(sys, "argv", ["docx_images.py", str(good), "--out", str(tmp_path / "o1")])
    assert DI.main() == 0
    assert "Figure 1." in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["docx_images.py", str(none), "--out", str(tmp_path / "o2")])
    assert DI.main() == 2                                        # no image = BLIND, never a pass
    monkeypatch.setattr(sys, "argv", ["docx_images.py", str(tmp_path / "missing.docx"), "--out", str(tmp_path / "o3")])
    assert DI.main() == 2


# ---------------- render_com ----------------

def test_render_com_not_windows_is_blind(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(RC.sys, "platform", "linux")
    monkeypatch.setattr(sys, "argv", ["render_com.py", str(tmp_path / "d.pptx")])
    assert RC.main() == 2
    assert "BLIND" in capsys.readouterr().out


def test_render_com_failed_or_empty_export_is_blind(monkeypatch, tmp_path):
    monkeypatch.setattr(RC.sys, "platform", "win32")
    monkeypatch.setattr(sys, "argv", ["render_com.py", str(tmp_path / "d.pptx"), "--out", str(tmp_path / "o")])
    for n in (-1, 0):
        monkeypatch.setattr(RC, "export", lambda p, o, n=n: n)
        assert RC.main() == 2


def test_render_com_success_exit_zero_and_sheets(monkeypatch, tmp_path, capsys):
    out = tmp_path / "o"
    out.mkdir()
    for i in range(1, 6):
        PIL_Image.new("RGB", (64, 36), (i * 40, 0, 0)).save(out / f"Slide{i}.PNG")
    monkeypatch.setattr(RC.sys, "platform", "win32")
    monkeypatch.setattr(RC, "export", lambda p, o: 5)
    monkeypatch.setattr(sys, "argv", ["render_com.py", str(tmp_path / "d.pptx"), "--out", str(out), "--sheet"])
    assert RC.main() == 0
    assert "exported 5 slides" in capsys.readouterr().out
    assert (out / "sheet0.png").exists() and (out / "sheet1.png").exists()   # 5 slides -> 2 sheets


def test_render_com_sheets_counts_only_slides(tmp_path):
    for i in (1, 2):
        PIL_Image.new("RGB", (64, 36), "white").save(tmp_path / f"Slide{i}.PNG")
    assert RC.sheets(tmp_path) == 2
    assert RC.sheets(tmp_path) == 2                              # re-run ignores its own sheet*.png


# ---------------- render_preview ----------------

def test_find_soffice_explicit_path_and_absent(monkeypatch, tmp_path):
    fake = tmp_path / "soffice"
    fake.write_text("x", encoding="utf-8")
    assert RP.find_soffice(str(fake)) == str(fake)
    monkeypatch.setattr(RP.shutil, "which", lambda n: None)
    monkeypatch.setattr(RP.Path, "home", classmethod(lambda cls: tmp_path))
    assert RP.find_soffice(None) is None
    assert RP.find_soffice(str(tmp_path / "nope")) is None


def test_find_soffice_prefers_path_lookup(monkeypatch):
    monkeypatch.setattr(RP.shutil, "which", lambda n: "/usr/bin/" + n if n == "soffice" else None)
    assert RP.find_soffice(None) == "/usr/bin/soffice"


def test_render_preview_without_soffice_is_blind(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(RP, "find_soffice", lambda explicit=None: None)
    rc = RP.main([str(tmp_path / "d.pptx"), "--out", str(tmp_path / "o")])
    assert rc == 2
    assert "BLIND" in capsys.readouterr().err


def test_render_preview_conversion_failure_is_not_zero(monkeypatch, tmp_path):
    class R:
        stdout = ""
        stderr = "boom"
    monkeypatch.setattr(RP, "find_soffice", lambda explicit=None: "soffice")
    monkeypatch.setattr(RP.subprocess, "run", lambda *a, **k: R())      # writes no PDF
    assert RP.main([str(tmp_path / "d.pptx"), "--out", str(tmp_path / "o")]) == 1


def test_render_preview_success_writes_pages_and_sheets(monkeypatch, tmp_path):
    fitz = pytest.importorskip("fitz")
    src = tmp_path / "deck.pptx"
    src.write_bytes(b"x")
    out = tmp_path / "o"

    def fake_run(cmd, **k):
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        doc = fitz.open()
        for i in range(5):
            doc.new_page().insert_text((72, 72), f"slide {i}")
        doc.save(str(outdir / "deck.pdf"))

        class R:
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(RP, "find_soffice", lambda explicit=None: "soffice")
    monkeypatch.setattr(RP.subprocess, "run", fake_run)
    assert RP.main([str(src), "--out", str(out), "--dpi", "20"]) == 0
    assert (out / "p01.png").exists() and (out / "p05.png").exists()
    assert (out / "sheet1.png").exists() and (out / "sheet2.png").exists()
    # --pages selects a subset
    out2 = tmp_path / "o2"
    assert RP.main([str(src), "--out", str(out2), "--dpi", "20", "--pages", "2"]) == 0
    assert (out2 / "p02.png").exists() and not (out2 / "p01.png").exists()
