"""
csl_fields.py — CSL citation payloads of Zotero and Mendeley, decoded into the same cite shape
en_fields.py uses for EndNote.

Where the payload sits in a .docx (from the managers' public docs; NOT yet checked against a
document written by the real add-in — the fixtures are hand-built):

  * Zotero         field  instrText " ADDIN ZOTERO_ITEM CSL_CITATION {json}" (often split over
                          many instrText runs); bibliography "ADDIN ZOTERO_BIBL {..} CSL_BIBLIOGRAPHY"
  * Mendeley Desktop field instrText " ADDIN CSL_CITATION {json}" with a "mendeley" member;
                          bibliography "ADDIN Mendeley Bibliography CSL_BIBLIOGRAPHY"
  * Mendeley Cite  content control <w:sdt> whose <w:tag w:val="MENDELEY_CITATION_v3_<base64 json>">;
                          bibliography tag "MENDELEY_BIBLIOGRAPHY"

The json is a CSL citation object: citationID, properties.formattedCitation (Zotero) or
mendeley.formattedCitation / manualOverride (Mendeley), citationItems[] with id, uris[] and
itemData (CSL-JSON: author[{family, given | literal}], issued.date-parts, DOI, title).

Each cite: {key, manager, author, year, doi, uri, title, recnum: None, db_id: "", display}.
`key` is the identity the guard aligns on: the item URI, else "doi:<doi>", else "id:<id>".
"""

import base64
import json
import re

SDT_PREFIX = "MENDELEY_CITATION_v3_"
_DOI = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.I)


def is_csl_instr(instr):
    s = instr.strip()
    return "CSL_CITATION" in s and (s.startswith("ADDIN ZOTERO_ITEM") or s.startswith("ADDIN CSL_CITATION"))


def is_csl_bibliography(instr):
    return "CSL_BIBLIOGRAPHY" in instr


def manager_of(instr):
    return "zotero" if "ZOTERO_ITEM" in instr else "mendeley"


def norm_doi(d):
    return _DOI.sub("", (d or "").strip()).lower()


def _first_author(item):
    for a in item.get("author") or item.get("editor") or []:
        return (a.get("family") or a.get("literal") or "").strip()
    return ""


def _year(item):
    for k in ("issued", "original-date"):
        dp = (item.get(k) or {}).get("date-parts") or []
        if dp and dp[0] and str(dp[0][0]).strip():
            return str(dp[0][0]).strip()
        raw = (item.get(k) or {}).get("raw") or (item.get(k) or {}).get("literal")
        if raw:
            m = re.search(r"\d{4}", str(raw))
            if m:
                return m.group(0)
    return ""


def cite_of(ci, manager):
    item = ci.get("itemData") or {}
    uris = ci.get("uris") or ci.get("uri") or []
    if isinstance(uris, str):
        uris = [uris]
    uri = uris[0] if uris else ""
    doi = norm_doi(item.get("DOI"))
    cid = ci.get("id", item.get("id", ""))
    key = uri or ("doi:" + doi if doi else "id:%s" % cid)
    return {"key": key, "manager": manager, "author": _first_author(item), "year": _year(item),
            "doi": doi, "uri": uri, "title": (item.get("title") or "").strip(),
            "recnum": None, "db_id": "", "display": ""}


def parse_json(text):
    """First JSON object in `text` (trailing junk such as Zotero's ' RND..' ignored)."""
    i = text.find("{")
    if i < 0:
        raise ValueError("no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(text[i:])
    return obj


def expected_render(obj):
    """What the manager last wrote as the rendering, and whether the user overrode it."""
    men = obj.get("mendeley") or {}
    mo = obj.get("manualOverride") or {}
    props = obj.get("properties") or {}
    formatted = (props.get("plainCitation") or men.get("plainTextFormattedCitation")
                 or mo.get("citeprocText") or props.get("formattedCitation")
                 or men.get("formattedCitation") or "")
    overridden = bool(mo.get("isManuallyOverridden") or props.get("dontUpdate") or obj.get("isEdited"))
    return re.sub(r"<[^>]+>", "", formatted).strip(), overridden


def parse_payload(text, manager):
    """CSL citation json -> (cites, meta). Malformed json -> ([], {"error": ...})."""
    try:
        obj = parse_json(text)
    except ValueError as e:
        return [], {"error": str(e)}
    cites = [cite_of(ci, manager) for ci in obj.get("citationItems") or []]
    exp, overridden = expected_render(obj)
    return cites, {"citation_id": obj.get("citationID", ""), "expected": exp, "overridden": overridden}


def decode_sdt_tag(val):
    """MENDELEY_CITATION_v3_<base64> -> json text ('' when it does not decode)."""
    b64 = val[len(SDT_PREFIX):]
    try:
        return base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8", "replace")
    except Exception:
        return ""
