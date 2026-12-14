#!/usr/bin/env python
"""endnote_style.py — read or set the EndNote output style stored in a docx (S3a).

EndNote CWYW keeps the document's style in the `EN.Layout` document variable
(word/settings.xml). Setting it here and then running
endnote-citation-injection/cwyw_update.py re-renders every citation and the bibliography
in that style, with no GUI step.

The bibliography font also lives in EN.Layout (FontName). A non-English-locale EndNote may write
its UI font there (for example a CJK font), which would set the reference list in that font;
`set` therefore also writes the document's default Latin font unless --keep-font.

Usage:
  python endnote_style.py show DOC.docx
  python endnote_style.py set IN.docx OUT.docx --profile cej [--keep-font] [--init-from REF.docx]

--init-from: for a document that CWYW never formatted (a typed-citation SI that was just given
unformatted {Author, Year #N} markers) it has no EN.Layout. The three EndNote document variables
(EN.Layout, EN.InstantFormat, EN.Libraries) are copied from REF.docx (a manuscript of the same
library) with the record-id list emptied; CWYW rebuilds that list on the next update.
Exit: 0 ok | 1 refused | 2 bad input
"""
from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jr_common as jc  # noqa: E402

_VAR = re.compile(r'(<w:docVar w:name="EN\.Layout" w:val=")([^"]*)(")')


def layout(settings: str) -> str | None:
    m = _VAR.search(settings)
    return html.unescape(m.group(2)) if m else None


def field(lay: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", lay)
    return m.group(1) if m else None


def style_metadata(ens: Path) -> str:
    """Name, comments, category, based-on and creator of an .ens file, read by
    endnote-citation-injection's ens_style parser instead of a
    byte scan. Raises ens_style.FormatError for a file that is not an output style."""
    sys.path.insert(0, str(jc.endnote_script("ens_style.py").parent))
    import ens_style
    meta = ens_style.info(ens_style.load(ens))
    return " | ".join(str(meta.get(k) or "") for k in ("name", "comments", "category", "based_on", "created_by"))


_ANYVAR = r'<w:docVar w:name="{n}" w:val="[^"]*"/>'


def init_vars(settings: str, ref_settings: str) -> str:
    """Insert EN.Layout / EN.InstantFormat / EN.Libraries (copied from a reference document) into settings."""
    if "<w:docVars>" not in settings:
        raise ValueError("target settings.xml has no <w:docVars>")
    add = []
    for n in ("EN.InstantFormat", "EN.Layout", "EN.Libraries"):
        m = re.search(_ANYVAR.format(n=re.escape(n)), ref_settings)
        if not m:
            raise ValueError(f"reference document has no {n}")
        v = m.group(0)
        if n == "EN.Libraries":                   # keep the library identity, drop the cited-record list
            v = re.sub(r"&lt;record-ids&gt;.*?&lt;/record-ids&gt;", "&lt;record-ids&gt;&lt;/record-ids&gt;", v, flags=re.S)
        add.append(v)
    return settings.replace("<w:docVars>", "<w:docVars>" + "".join(add), 1)


def default_font(styles: str) -> str | None:
    m = re.search(r'<w:rPrDefault>.*?w:ascii="([^"]+)"', styles, re.S)
    return m.group(1) if m else None


def main():
    jc.setup_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show")
    s.add_argument("doc", type=Path)
    t = sub.add_parser("set")
    t.add_argument("input", type=Path)
    t.add_argument("output", type=Path)
    t.add_argument("--profile", required=True)
    t.add_argument("--keep-font", action="store_true")
    t.add_argument("--init-from", type=Path, help="reference docx supplying the EN.* document variables")
    a = ap.parse_args()

    doc_path = a.doc if a.cmd == "show" else a.input
    settings = jc.read_member(doc_path, "word/settings.xml")
    lay = layout(settings)
    inited = False
    if lay is None and a.cmd == "set" and a.init_from:
        try:
            settings = init_vars(settings, jc.read_member(a.init_from, "word/settings.xml"))
        except (ValueError, KeyError) as exc:
            print(f"REFUSED: cannot initialise EndNote variables: {exc}")
            sys.exit(1)
        lay, inited = layout(settings), True
        print("initialised EN.Layout / EN.InstantFormat / EN.Libraries from", a.init_from.name)
    if lay is None:
        print("REFUSED: no EN.Layout document variable (document never formatted by EndNote CWYW)")
        sys.exit(1)
    if a.cmd == "show":
        print(f"style={field(lay, 'Style')!r} font={field(lay, 'FontName')!r} size={field(lay, 'FontSize')!r}")
        sys.exit(0)

    prof = jc.load_profile(a.profile)
    want = prof["endnote_style"]
    searched = jc.endnote_styles_dirs()
    style_file = next((d / f"{want}.ens" for d in searched if (d / f"{want}.ens").exists()), None)
    if style_file is None:
        print(f"REFUSED: EndNote style file {want}.ens not found in: " + "; ".join(str(d) for d in searched)
              + " (set ENDNOTE_STYLES to the folder holding it)")
        sys.exit(1)
    try:
        named = style_metadata(style_file)
    except ValueError as exc:                    # ens_style.FormatError
        print(f"REFUSED: {style_file.name} is not a readable EndNote output style: {exc}")
        sys.exit(1)
    if prof["journal"].lower() not in named.lower():
        print(f"REFUSED: {style_file.name} does not name {prof['journal']!r} in its metadata "
              f"(found: {named[:120]!r}). A renamed copy of another journal's style renders that "
              f"journal's format; pick the right .ens or fix the profile.")
        sys.exit(1)
    new = re.sub(r"<Style>.*?</Style>", f"<Style>{want}</Style>", lay, count=1)
    font = None if a.keep_font else default_font(jc.read_member(a.input, "word/styles.xml"))
    if font:
        new = re.sub(r"<FontName>.*?</FontName>", f"<FontName>{font}</FontName>", new, count=1)
    if new == lay and not inited:
        print("no change")
        sys.exit(0)
    enc = html.escape(new, quote=True).replace("&#x27;", "'")
    new_settings = _VAR.sub(lambda m: m.group(1) + enc + m.group(3), settings, count=1)
    if layout(new_settings) != new:
        print("REFUSED: round-trip of EN.Layout failed")
        sys.exit(1)
    try:
        jc.write_member(a.input, a.output, "word/settings.xml", new_settings.encode("utf-8"))
    except (OSError, KeyError, ValueError) as exc:
        print(f"REFUSED: could not write the output: {exc}")
        sys.exit(1)
    sys.exit(0 if a.output.exists() else 1)


if __name__ == "__main__":
    main()
