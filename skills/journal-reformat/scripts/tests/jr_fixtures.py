"""Shared builders for the journal-reformat tests: tiny synthetic docx files made in code.

All text is textbook material (malate dehydrogenase, E. coli) and invented authors; no
manuscript data. Only the standard library is used, so a test never needs Word or EndNote.
"""
from __future__ import annotations

import base64
import zipfile
from pathlib import Path

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(text: str, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}{run(text)}</w:p>"


def doc_xml(*body: str) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>'
            f'{"".join(body)}<w:sectPr/></w:body></w:document>')


def en_field(recs, result="[1]", data_b64: str | None = None) -> str:
    """One EndNote citation field (instruction text carries the <EndNote> payload)."""
    cite = "".join(f"<Cite><Author>Author</Author><Year>2020</Year><RecNum>{r}</RecNum></Cite>" for r in recs)
    instr = f"ADDIN EN.CITE &lt;EndNote&gt;{cite.replace('<', '&lt;').replace('>', '&gt;')}&lt;/EndNote&gt;"
    begin = ('<w:fldChar w:fldCharType="begin"/>' if data_b64 is None else
             f'<w:fldChar w:fldCharType="begin"><w:fldData xml:space="preserve">{data_b64}</w:fldData></w:fldChar>')
    if data_b64 is not None:
        instr = " ADDIN EN.CITE "
    return (f"<w:r>{begin}</w:r><w:r><w:instrText>{instr}</w:instrText></w:r>"
            f'<w:r><w:fldChar w:fldCharType="separate"/></w:r>{run(result)}'
            f'<w:r><w:fldChar w:fldCharType="end"/></w:r>')


def broken_field(marker="{Author, 2020 #456}") -> str:
    """A field whose stored record data was truncated to one byte (a 'husk')."""
    return en_field([], result=marker, data_b64=base64.b64encode(b"<").decode())


def settings_xml(style: str = "Bioresource Tech", font: str = "Malgun Gothic") -> str:
    lay = (f"&lt;ENLayout&gt;&lt;Style&gt;{style}&lt;/Style&gt;&lt;LeftDelim&gt;{{&lt;/LeftDelim&gt;"
           f"&lt;FontName&gt;{font}&lt;/FontName&gt;&lt;FontSize&gt;10&lt;/FontSize&gt;&lt;/ENLayout&gt;")
    return (f'<?xml version="1.0"?><w:settings {W}><w:docVars>'
            f'<w:docVar w:name="EN.Layout" w:val="{lay}"/>'
            '<w:docVar w:name="EN.InstantFormat" w:val="&lt;ENInstantFormat/&gt;"/>'
            '<w:docVar w:name="EN.Libraries" w:val="&lt;Libraries&gt;&lt;record-ids&gt;1,2&lt;/record-ids&gt;&lt;/Libraries&gt;"/>'
            "</w:docVars></w:settings>")


STYLES = (f'<?xml version="1.0"?><w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr>'
          '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/></w:rPr></w:rPrDefault></w:docDefaults></w:styles>')


def write_docx(path: Path, document: str, settings: str | None = None, styles: str | None = None,
               extra: dict[str, str] | None = None) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"/>')
        z.writestr("word/document.xml", document)
        if settings is not None:
            z.writestr("word/settings.xml", settings)
        if styles is not None:
            z.writestr("word/styles.xml", styles)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return path


def manuscript(journal_line: str, back_order: list[str], number: str = "3.5", cite: str | None = None) -> str:
    """A small main text: journal line, title, abstract, intro, back matter, references."""
    cite = cite if cite is not None else "(A. Author and B. Author, 2020)"
    blocks = [para(journal_line), para("Kinetics of malate dehydrogenase from E. coli"), para("Abstract"),
              para("Malate dehydrogenase converts malate to oxaloacetate."), para("Keywords: enzyme; kinetics; NADH"),
              para("1. Introduction"),
              para(f"The enzyme showed a Km of {number} mM for malate {cite}."),
              para("2. Conclusions"), para("Activity was stable for 12 h.")]
    texts = {"CRediT authorship contribution statement": "A. Author: Conceptualization.",
             "Declaration of competing interest": "None declared.",
             "Acknowledgements": "We thank the teaching laboratory.",
             "Data availability": "Data are available on request."}
    for h in back_order:
        blocks += [para(h), para(texts[h])]
    blocks += [para("References"), para("A. Author, B. Author, Malate dehydrogenase, Biochem. J. 1 (2020) 1-9.")]
    return doc_xml(*blocks)
