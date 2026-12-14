"""endnote_style: EN.Layout read/set, variable copy for a never-formatted document, style lookup refusal."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
pytest.importorskip("yaml")
import endnote_style as es  # noqa: E402
import jr_common as jc  # noqa: E402
from jr_fixtures import STYLES, doc_xml, para, settings_xml, write_docx  # noqa: E402


def test_layout_and_field_read():
    lay = es.layout(settings_xml("Bioresource Tech", "Some Font"))
    assert es.field(lay, "Style") == "Bioresource Tech"
    assert es.field(lay, "FontName") == "Some Font"


def test_default_font_from_styles():
    assert es.default_font(STYLES) == "Times New Roman"


def test_init_vars_copies_layout_and_empties_record_ids():
    bare = '<w:settings><w:docVars></w:docVars></w:settings>'
    out = es.init_vars(bare, settings_xml())
    assert "EN.Layout" in out and "EN.InstantFormat" in out and "EN.Libraries" in out
    assert "1,2" not in out and "&lt;record-ids&gt;&lt;/record-ids&gt;" in out


def test_init_vars_refuses_reference_without_variables():
    with pytest.raises(ValueError):
        es.init_vars("<w:settings><w:docVars></w:docVars></w:settings>", "<w:settings/>")


def run_cli(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPTS / "endnote_style.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})})


def test_show_prints_style(tmp_path):
    d = write_docx(tmp_path / "d.docx", doc_xml(para("x")), settings=settings_xml(), styles=STYLES)
    r = run_cli("show", d)
    assert r.returncode == 0 and "Bioresource Tech" in r.stdout


def test_set_refuses_document_never_formatted(tmp_path):
    d = write_docx(tmp_path / "d.docx", doc_xml(para("x")), settings="<w:settings><w:docVars/></w:settings>")
    r = run_cli("set", d, tmp_path / "o.docx", "--profile", "cej")
    assert r.returncode == 1 and "EN.Layout" in r.stdout


def test_set_refuses_when_style_file_is_missing(tmp_path):
    empty = tmp_path / "styles"
    empty.mkdir()
    d = write_docx(tmp_path / "d.docx", doc_xml(para("x")), settings=settings_xml(), styles=STYLES)
    r = run_cli("set", d, tmp_path / "o.docx", "--profile", "cej", env={"ENDNOTE_STYLES": str(empty), "HOME": str(tmp_path),
                                                                      "USERPROFILE": str(tmp_path)})
    assert r.returncode == 1 and "CEJ.ens" in r.stdout and not (tmp_path / "o.docx").exists()


def test_styles_dirs_honor_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("ENDNOTE_STYLES", str(tmp_path))
    assert jc.endnote_styles_dirs()[0] == tmp_path
