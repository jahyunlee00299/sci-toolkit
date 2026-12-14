"""KCI (Korea Citation Index) title search for novelty checks: the Korean-journal side of a prior-art sweep.

Uses the data.go.kr KCI article-information service (openApiM310List, official spec): `artiNm` is a substring match on the
Korean OR foreign title, several words are ANDed. It is a TITLE search: abstracts and keywords are returned
but not searched, so a Korean paper whose title lacks the term is invisible. Needs the KCI_API_KEY environment
variable (never printed); without it the sweep reports itself BLIND.
"""
from __future__ import annotations

import http.client
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from xml.etree import ElementTree as ET

ENDPOINT = "http://apis.data.go.kr/B552540/KCIOpenApi/artiInfo/openApiM310List"

# Measured 2026-11-27: the data.go.kr gateway answers this service in 2-30+ s and the spread is wide
# (a 0-hit rare term took 14.6 s; one call returned HTTP 504 at 30.1 s). The old timeout=30 cut off
# most rare Korean terms, which surfaced as "FAILED: timed out" and was misread as a dead key or a
# dead endpoint for several runs. A slow call is not a verdict, so retry the gateway's own 5xx too.
TIMEOUT_S = 90
RETRIES = 3
BACKOFF_S = 2.0
_RETRY_CODES = (429, 500, 502, 503, 504)


def load_key() -> str | None:
    key = os.environ.get("KCI_API_KEY", "").strip()
    return key or None


def _fetch(term: str, key: str, rows: int) -> bytes:
    key = urllib.parse.unquote(key) if "%" in key else key
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": 1, "recordCnt": rows, "artiNm": term})
    req = urllib.request.Request(ENDPOINT + "?" + q, headers={"User-Agent": "novelty-check/1.0"})
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in _RETRY_CODES:
                raise  # 401 SERVICE_KEY_IS_NULL and friends are real answers, not slowness
            last = e
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as e:
            last = e
        if attempt < RETRIES - 1:
            time.sleep(BACKOFF_S * (attempt + 1))
    raise RuntimeError(
        f"KCI API unreachable after {RETRIES} tries at {TIMEOUT_S}s: {type(last).__name__}: {last}"
    ) from last


def parse(xml: bytes) -> tuple[int, list[dict]]:
    root = ET.fromstring(xml)
    code = (root.findtext(".//resultCode") or "").strip()
    if code != "00":
        raise RuntimeError(f"KCI API {code}: {(root.findtext('.//resultMsg') or '').strip()}")
    hits = []
    for it in root.iter("item"):
        g = lambda t: (it.findtext(t) or "").strip()  # noqa: E731
        hits.append({"id": g("ARTI_ID"), "title": g("ARTI_KOR_TITL") or g("ARTI_ENG_TITL"),
                     "title_en": g("ARTI_ENG_TITL") or g("ARTI_FOLA_TITL"), "doi": g("DOI") or None,
                     "keywords": (g("KOR_KEYW") or g("ENG_KEYW"))[:80], "has_fulltext": g("ORTE_YN") == "Y"})
    return int((root.findtext(".//totalCount") or "0").strip() or 0), hits


def run(axes: list[tuple[str, str]], rows: int = 8, fetch=None) -> dict:
    """axes = [(label, korean-or-english title term)]. Returns the same shape idea as novelty_search.run."""
    key = None if fetch else load_key()
    out = {"queries": 0, "failed": 0, "axes": {}, "blind": False}
    if not fetch and not key:
        out["blind"] = True  # no key: say so, never present as 'no Korean prior art'
        return out
    for label, term in axes:
        out["queries"] += 1
        try:
            total, hits = parse(fetch(term) if fetch else _fetch(term, key, rows))
            out["axes"].setdefault(label, []).append({"query": term, "total": total, "hits": hits})
        except Exception as e:  # network, HTTP, bad XML, service error
            out["failed"] += 1
            out["axes"].setdefault(label, []).append({"query": term, "total": 0, "hits": [], "error": str(e)[:120]})
    return out


def render(rep: dict) -> str:
    if rep["blind"]:
        return "## KCI (Korean journals)\nBLIND: KCI_API_KEY not set; Korean-journal prior art NOT checked (state this in the verdict scope)."
    out = ["## KCI (Korean journals, title search)"]
    for label, qs in rep["axes"].items():
        for q in qs:
            if q.get("error"):
                out.append(f"## KCI axis {label}: {q['query']}  FAILED: {q['error']}")
                continue
            out.append(f"## KCI axis {label}: {q['query']}  (KCI title matches {q['total']})")
            for i, h in enumerate(q["hits"], 1):
                out.append(f"{i}. {h['title']}" + (f" / {h['title_en']}" if h["title_en"] and h["title_en"] != h["title"] else "")
                           + f" [{h['id']}] {h['doi'] or ''} kw: {h['keywords']}")
            if not q["hits"]:
                out.append("(0 hits - a title search only; a Korean paper without the term in its title is invisible)")
    return "\n".join(out)
