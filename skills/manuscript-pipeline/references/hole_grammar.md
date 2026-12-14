# Hole grammar — one way to say "not known yet"

A hole is a visible gap left in a draft instead of an invented value, citation or
claim. Every skill that drafts or scaffolds manuscript text writes holes in this
one form, and `scripts/hole_check.py` counts them.

```
[[HOLE:<kind>:<id>|<what is needed>]]
```

| kind | Use when | Example |
|---|---|---|
| `num` | a value is unknown, spoken only, or disagrees with rawdata | `[[HOLE:num:L012.1\|yield at 6 h; author said 60, rawdata 51.2]]` |
| `cite` | a statement needs a source that is not in the reference store | `[[HOLE:cite:H4\|earlier cofactor-regeneration cascade]]` |
| `claim` | a claim's scope or strength is the author's call (first, novel, general) | `[[HOLE:claim:H7\|"first report": novelty-check not run]]` |
| `method` | a setting is missing (temperature, pH, column, n) | `[[HOLE:method:H2\|buffer pH]]` |
| `interp` | an interpretation was not stated by the author and is not in the data | `[[HOLE:interp:H9\|why the rate fell after 6 h]]` |
| `figure` | a display item or panel does not exist yet | `[[HOLE:figure:F3\|panel b, time course]]` |
| `decision` | an author-only decision is pending | `[[HOLE:decision:D1\|target journal]]` |

Rules:

- `id`: letters, digits, `.`, `_`, `-`. One id means one need; the same id may
  appear in several places (the Abstract and the Results can wait on one value).
  One id with two different needs is an `ID-CONFLICT`.
- The text after `|` says what would close the hole, in words the author can act on.
- A hole is never closed by rewording around it. It closes when the value, source or
  decision arrives, and the token is replaced by the grounded text.
- In a dictate run a `cite` hole closes only through the citation pool
  (`scripts/dictate_cite.py`; `ledger_schema.md` section "Citations"): a stored source
  whose text contains a verbatim quote for that hole. The token is then replaced by the
  record's marker `{First author, Year #RecNum}`. A paywalled or missing source, or a
  candidate whose file is not stored, keeps the hole; when the stored source disappears
  the hole reopens and the paragraph is redrafted with it.
- In a docx a hole is rendered as a red run carrying the literal token, so the
  counter reads the same thing the author sees (a docx renderer such as the one `dictate_run.py` calls via `DICTATE_RENDERER`
  refuses to deliver a file whose holes differ from the holes of the slices).

## Legacy dialects (still counted)

`[TO WRITE]`, `[REF NEEDED]` / `[CITATION NEEDED]` / `[CITE]`, `[TBD]` / `[TODO]`,
`[?]`, an EndNote-style marker with an unknown record number (`{Author, Year #?}`),
and a bracket left empty on purpose (`[ ]`; a markdown task box is ignored).
New text uses the canonical form; the legacy forms are counted so that an old
scaffold or a pasted draft cannot hide a hole.

## Counting

```bash
python scripts/hole_check.py <draft.md | draft.docx | sections_dir> --mode draft   # list and count
python scripts/hole_check.py <draft.docx> --mode final                             # any hole = exit 1
```

Exit 0 / 1 / 2. `draft` mode fails only on a malformed token, an unknown kind or an
`ID-CONFLICT`. `final` mode fails on any hole of any dialect, so a manuscript is not
called finished with a hole in it. Exit 2 is BLIND (missing or unreadable input, no
text extracted) and is never a pass.

Why it exists: without it a sentence carrying `{Smith, 2020 #?}` would pass
`proposal_lint.py` with exit 0 ("0 markers") and no gate would recognise the scaffold's
`[TO WRITE]` placeholders, so an unfinished draft would pass every finish check.
