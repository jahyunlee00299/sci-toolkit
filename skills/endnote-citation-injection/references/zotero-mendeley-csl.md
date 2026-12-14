# Zotero and Mendeley citations, and CSL styles

`en_fields.citations()` also reads the CSL citations of the other two reference managers, in the
same document-order walk, into the same cite shape. Every cite carries a manager-neutral `key`
(`en:<RecNum>`, the item URI, `doi:<doi>` or `id:<id>`) and every citation a `manager`.
`cite_core.py` holds the alignment both guards share (merging adjacent groups and reordering
inside a group are allowed; SHIFT and RESURRECTED fail); `cwyw_guard.py` looks only at EndNote
citations and `csl_guard.py` at the CSL ones.

| manager | where the payload sits (decoded by `csl_fields.py`) |
| --- | --- |
| Zotero | field `ADDIN ZOTERO_ITEM CSL_CITATION {json}`, split over many instrText runs |
| Mendeley Desktop | field `ADDIN CSL_CITATION {json}` with a `mendeley` member |
| Mendeley Cite | content control `<w:tag w:val="MENDELEY_CITATION_v3_<base64 json>">` |

## `csl_guard.py`

```bash
"$PY" csl_guard.py precheck doc.docx            # BLOCK: tracked-deleted citation, malformed json
"$PY" csl_guard.py snapshot doc.docx -o s.json  # then Refresh in Zotero / Mendeley
"$PY" csl_guard.py verify s.json doc.docx       # exit 1 = do not trust the refresh
```

WARN cases: manual override / `dontUpdate`, a rendering hand-edited away from what the manager
wrote, an item with no URI (unlinked), a copy-pasted citationID, EndNote and CSL citations in one
document (each add-in sees only its own), other tracked changes in the document.

**Status: fixtures only.** The payload formats come from the managers' public docs and the
fixtures in `tests/test_csl_guard.py` are hand-built; no round trip through a real Refresh has
been observed. Treat the first real document as a test case, not as routine. Writing records into
Zotero (Web API / connector) or Mendeley (cloud API, OAuth) is not covered.

## `csl_style.py`

The counterpart of `ens_style.py` for CSL styles. CSL is open XML, so nothing is reverse-engineered.

```bash
"$PY" csl_style.py lint style.csl --parent-dir styles/     # exit 1 on ERROR
"$PY" csl_style.py render style.csl items.json --parent-dir styles/   # needs citeproc-py
"$PY" csl_style.py diff original.csl edited.csl            # macros / layout / options changed
```

`lint` ERRORs: not a CSL 1.0 `<style>`, missing info id/title, an independent style without a
citation layout, a dependent style (`rel="independent-parent"`) carrying its own body, an
undefined / duplicate / self-calling macro (a sort `<key macro>` counts as a call). WARNs: unknown
variable, unused macro, parent not found. A dependent style renders through its parent
(`<parent-id>.csl` in `--parent-dir`, the official repository's file names). The citeproc-py
render is a preview, not the add-ins' renderer (citeproc-js): it drops the space after the ACS
number label (`(1)Kim`). Tests: `"$PY" tests/test_csl_style.py [dir-of-real-styles]` (synthetic
checks; APA 7, Elsevier Harvard, ACS and two dependent journal styles lint clean).
