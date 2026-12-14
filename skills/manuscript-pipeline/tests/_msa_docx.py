"""Tiny synthetic .docx builder shared by the manuscript-pipeline tests (no python-docx needed)."""
import zipfile
from pathlib import Path

NS = ("xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main' "
      "xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'")
_RPR = {
    "": "",
    "sup": '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>',
    "sub": '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr>',
    "i": "<w:rPr><w:i/></w:rPr>",
}


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_docx(path, paragraphs):
    """paragraphs: list of str, or list of (text, kind) runs; kind in '', sup, sub, i."""
    body = []
    for para in paragraphs:
        runs = [(para, "")] if isinstance(para, str) else para
        body.append("<w:p>" + "".join(
            f"<w:r>{_RPR[k]}<w:t xml:space='preserve'>{_esc(t)}</w:t></w:r>" for t, k in runs) + "</w:p>")
    doc = (f"<?xml version='1.0' encoding='UTF-8' standalone='yes'?><w:document {NS}>"
           f"<w:body>{''.join(body)}</w:body></w:document>")
    path = Path(path)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", doc)
    return str(path)
