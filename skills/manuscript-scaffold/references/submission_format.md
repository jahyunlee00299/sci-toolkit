# Submission format used by the renderer

`scripts/render_docx.py` writes a Word file in a common manuscript-submission layout.
The constants are defaults, not a journal's rules: check the target journal's guide for
authors and change the constants at the top of `render_docx.py` when they differ.

| Property | Value |
| --- | --- |
| Page | A4, 21.0 x 29.7 cm (US Letter is the usual alternative for North American journals) |
| Margins | top 3.0 cm, others 2.54 cm |
| Body font | Arial 12 pt |
| Line spacing | 2.0 (double) |
| Heading 1 | 14 pt, e.g. `1. Introduction` |
| Heading 2 | 12 pt, e.g. `2.1 Materials` |
| Heading 3 | 12 pt, e.g. `2.4.1 ...` |
| Caption prefix | `Fig. N.` / `Table N.` / `Scheme N.` |
| Caption label | bold label, plain remainder, same 12 pt |
| Reference style | paragraph style `EndNote Bibliography` (reserved; the list itself is not written) |

## East-Asian font trap

python-docx sets only `w:ascii` and `w:hAnsi` when you assign `run.font.name`. Word then
falls back to the East-Asian default font for any run it decides is East-Asian, including
plain ASCII text in some configurations. The renderer writes all four attributes
(`w:ascii`, `w:hAnsi`, `w:eastAsia`, `w:cs`) on the Normal style and on every run. Skipping
`w:eastAsia` yields a manuscript that looks right on the authoring machine and wrong on the
editor's.

## What the renderer deliberately does not do

- No tracked changes: the scaffold is a new document. When it is edited later, resolve
  tracked changes before any text extraction.
- No reference-manager field codes. It writes the `References` heading and a `[TO WRITE]`
  marker; inserting `{Author, Year #N}` tokens belongs to the reference-manager step, which
  owns the library (see `endnote-citation-injection`).
- No embedded figures. Captions are written, images are not placed. Map a figure into the
  document by its caption, never by its filename.
- No overwrite: `render_docx.py` exits 2 rather than replace an existing file.

## Verification

Measure any docx, a generated one or a submitted one, with the same script:

```bash
python scripts/measure_format.py <file>.docx
```

Acceptance (pinned in `scripts/tests/test_render_docx.py`): page 21.0 x 29.7, top margin
3.0, Normal = Arial 12 pt, line spacing 2.0, Heading 1 at 14 pt, every caption starting
`Fig. ` with a bold first run, and the zip container reopening with `[Content_Types].xml`,
`word/document.xml`, `word/styles.xml` and `_rels/.rels` present.
