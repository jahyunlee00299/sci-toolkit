"""Key-less fallback providers for researcher_finder.

Every function returns plain dicts in ONE normalized shape so the caller can swap sources:
  author: {source, id, name, names[], orcid, institutions[], emails[], works, h_index}
  work:   {doi, title, year, citations, journal, is_oa, pdf_candidates[], pmcid, landing_url}
Network or quota failures raise (RateLimited / RuntimeError); the caller owns the fallback order.
No function here needs an API key or sends the user's e-mail address anywhere.
"""
from __future__ import annotations

import re
import time

import requests

UA = {"User-Agent": "Mozilla/5.0 (researcher-finder; academic use)", "Accept": "application/json"}
ORCID_ID = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


class RateLimited(RuntimeError):
    """Daily budget or hard quota exhausted: retrying the same source is pointless."""


def http_json(url: str, params: dict | None = None, retries: int = 3, **kw) -> requests.Response:
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30, **kw)
        except requests.RequestException as exc:
            last = exc
            time.sleep(1 + i)
            continue
        if r.status_code == 429:
            wait = int(r.headers.get("Retry-After", "0") or 0)
            if wait > 60:
                raise RateLimited(f"{url.split('/')[2]} budget exhausted; resets in {wait // 3600}h{wait % 3600 // 60:02d}m")
            time.sleep(max(wait, 2 * (i + 1)))
            last = "HTTP 429"
            continue
        return r
    if last == "HTTP 429":
        raise RateLimited(f"{url.split('/')[2]} keeps answering HTTP 429")
    raise RuntimeError(f"GET failed: {url}: {last}")


def _doi(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", value.strip(), flags=re.I) or None


# ------------------------------------------------------------------ ORCID
ORCID = "https://pub.orcid.org/v3.0"


def orcid_authors(given: str, family: str, institution_hint: str = "", email: str = "",
                  limit: int = 5) -> list[dict]:
    """ORCID public search. An e-mail query is tried first: a hit on the e-mail printed on the
    faculty page is the strongest identity evidence there is (flagged email_match)."""
    qs = []
    if email:
        qs.append((f'email:"{email}"', True))
    base = f"given-names:{given} AND family-name:{family}"
    if institution_hint:
        qs.append((f"{base} AND affiliation-org-name:*{institution_hint}*", False))
    qs.append((base, False))
    out, seen = [], set()
    for q, by_email in qs:
        d = http_json(f"{ORCID}/expanded-search/", {"q": q, "rows": limit}).json()
        for r in d.get("expanded-result") or []:
            oid = r["orcid-id"]
            if oid in seen:
                continue
            seen.add(oid)
            name = " ".join(x for x in (r.get("given-names"), r.get("family-names")) if x)
            out.append({"source": "orcid", "id": oid, "name": name,
                        "names": [name] + list(r.get("other-name") or []) + ([r["credit-name"]] if r.get("credit-name") else []),
                        "orcid": f"https://orcid.org/{oid}",
                        "institutions": list(r.get("institution-name") or []),
                        "emails": [e.lower() for e in (r.get("email") or [])],
                        "email_match": by_email or (email.lower() in [e.lower() for e in (r.get("email") or [])]),
                        "works": None, "h_index": None})
        if out and by_email:
            break  # an e-mail hit settles identity; skip the looser name queries
    return out


def orcid_works(orcid: str) -> list[dict]:
    d = http_json(f"{ORCID}/{orcid}/works").json()
    rows = []
    for g in d.get("group") or []:
        ids = {e["external-id-type"]: e["external-id-value"] for e in (g.get("external-ids") or {}).get("external-id", [])}
        s = (g.get("work-summary") or [{}])[0]
        year = ((s.get("publication-date") or {}).get("year") or {}).get("value")
        rows.append({"doi": _doi(ids.get("doi")), "pmcid": ids.get("pmc"),
                     "title": ((s.get("title") or {}).get("title") or {}).get("value"),
                     "year": int(year) if year else None, "citations": None,
                     "journal": (s.get("journal-title") or {}).get("value")})
    return rows


# ------------------------------------------------------- Semantic Scholar
S2 = "https://api.semanticscholar.org/graph/v1"


def s2_authors(name: str, limit: int = 5) -> list[dict]:
    d = http_json(f"{S2}/author/search", {"query": name, "limit": limit,
                                          "fields": "name,aliases,affiliations,paperCount,hIndex,externalIds"}).json()
    return [{"source": "s2", "id": f"S2:{a['authorId']}", "name": a["name"],
             "names": [a["name"]] + list(a.get("aliases") or []),
             "orcid": (f"https://orcid.org/{a['externalIds']['ORCID']}" if (a.get("externalIds") or {}).get("ORCID") else None),
             "institutions": list(a.get("affiliations") or []), "emails": [],
             "works": a.get("paperCount"), "h_index": a.get("hIndex")} for a in d.get("data") or []]


def _s2_work(p: dict) -> dict:
    ext = p.get("externalIds") or {}
    oa = p.get("openAccessPdf") or {}
    cands = [oa["url"]] if oa.get("url") else []
    if ext.get("ArXiv"):
        cands.append(f"https://arxiv.org/pdf/{ext['ArXiv']}")
    return {"doi": _doi(ext.get("DOI")), "title": p.get("title"), "year": p.get("year"),
            "citations": p.get("citationCount"), "journal": (p.get("venue") or None),
            "is_oa": bool(p.get("isOpenAccess")) or bool(cands),
            "pdf_candidates": cands, "pmcid": ("PMC" + ext["PubMedCentral"]) if ext.get("PubMedCentral") else None,
            "landing_url": oa.get("url")}


S2_FIELDS = "title,year,citationCount,venue,externalIds,openAccessPdf,isOpenAccess"


def s2_author_works(author_id: str, limit: int = 25) -> list[dict]:
    d = http_json(f"{S2}/author/{author_id.replace('S2:', '')}/papers",
                  {"fields": S2_FIELDS, "limit": min(limit, 100)}).json()
    rows = [_s2_work(p) for p in d.get("data") or []]
    return sorted(rows, key=lambda w: -(w["citations"] or 0))[:limit]


def s2_paper(doi: str) -> dict | None:
    r = http_json(f"{S2}/paper/DOI:{doi}", {"fields": S2_FIELDS})
    return _s2_work(r.json()) if r.status_code == 200 else None


# ---------------------------------------------------------------- Crossref
def crossref_works(author: str, affiliation: str = "", limit: int = 25) -> list[dict]:
    """Last-resort works list by name (+affiliation). No OA info; weak identity, so callers must warn."""
    p = {"query.author": author, "rows": limit, "sort": "is-referenced-by-count", "order": "desc",
         "select": "DOI,title,issued,container-title,is-referenced-by-count,author"}
    if affiliation:
        p["query.affiliation"] = affiliation
    items = http_json("https://api.crossref.org/works", p).json().get("message", {}).get("items", [])
    return [{"doi": _doi(i.get("DOI")), "title": (i.get("title") or [None])[0],
             "year": ((i.get("issued") or {}).get("date-parts") or [[None]])[0][0],
             "citations": i.get("is-referenced-by-count"), "journal": (i.get("container-title") or [None])[0]}
            for i in items]


# --------------------------------------------------------------- Europe PMC
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def europepmc_by_doi(doi: str) -> dict | None:
    d = http_json(EPMC, {"query": f'DOI:"{doi}"', "format": "json", "resultType": "lite"}).json()
    for r in (d.get("resultList") or {}).get("result", []):
        if r.get("pmcid") and r.get("isOpenAccess") == "Y":
            return {"pmcid": r["pmcid"], "title": r.get("title"), "year": r.get("pubYear")}
    return None


# --------------------------------------------------------------------- ROR
def ror_institution(text: str = "", domain: str = "") -> dict | None:
    """Korean/English university name or web domain -> every name variant ROR knows (ko + en + aliases)."""
    q = text or (domain.split(".")[0] if domain else "")
    if not q:
        return None
    items = http_json("https://api.ror.org/v2/organizations",
                      {"query": q, "filter": "country.country_code:KR"}).json().get("items", [])
    if domain:  # keep only orgs whose website lives on that registrable domain
        from urllib.parse import urlparse

        def on_domain(link: str) -> bool:  # host equality: 'suwoncatholic.ac.kr' must NOT match 'catholic.ac.kr'
            host = (urlparse(link if "//" in link else "//" + link).hostname or "").lower()
            return host == domain or host.endswith("." + domain)
        items = [i for i in items if any(on_domain(l.get("value") or "") for l in i.get("links", []))]
    if not items:
        return None
    head = items[0]
    ename = next((n["value"] for n in head["names"] if "ror_display" in n.get("types", [])), head["names"][0]["value"])
    family = [i for i in items if any(n["value"].startswith(ename) for n in i["names"])]
    names = {n["value"] for i in family for n in i["names"]}
    return {"ror": head["id"], "name": ename, "names": sorted(names)}


def ror_kr_universities(query: str = "", pages: int = 3) -> list[dict]:
    """Korean education organizations from ROR (key-less): name, city, region, website. Fallback for kr-univ."""
    rows = []
    for page in range(1, pages + 1):
        d = http_json("https://api.ror.org/v2/organizations",
                      {"query": query or "university", "page": page,
                       "filter": "country.country_code:KR,types:education"}).json()
        for i in d.get("items", []):
            loc = ((i.get("locations") or [{}])[0].get("geonames_details")) or {}
            ename = next((n["value"] for n in i["names"] if "ror_display" in n.get("types", [])), i["names"][0]["value"])
            ko = next((n["value"] for n in i["names"] if n.get("lang") == "ko"), None)
            site = next((l["value"] for l in i.get("links", []) if l.get("type") == "website"), None)
            rows.append({"id": i["id"], "name": ename, "name_ko": ko, "city": loc.get("name"),
                         "region": loc.get("country_subdivision_name"), "homepage": site, "works": None})
        if len(d.get("items", [])) < 20:
            break
    return rows


# --------------------------------------------------------------------- KCI
KCI_SEARCH = "https://www.kci.go.kr/kciportal/po/search/poArtiSearList.kci"


def kci_articles(query: str, rows: int = 50) -> list[dict]:
    """Korea Citation Index portal search (key-less, one GET per call). Matches the query anywhere in the
    record, so callers filter by author name. Every author carries KCI's own person id (cretId): the same
    Hangul name under different cretIds = different people. The author detail page is JavaScript-rendered,
    so affiliation is NOT available here; treat identity as unverified."""
    from bs4 import BeautifulSoup
    r = http_json(KCI_SEARCH, {"poSearchBean.queryText": query, "poSearchBean.searType": "article",
                               "poSearchBean.docsCount": rows, "poSearchBean.startPg": 1}, verify=False)
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for a in soup.select("a.subject"):
        blk = a  # climb to the largest ancestor that still holds only THIS article's title link
        while blk.parent is not None and len(blk.parent.select("a.subject")) == 1:
            blk = blk.parent
        if blk is a:
            continue
        authors = []
        for x in blk.select("a[href*=poCretDetail]"):
            m = re.search(r"cretId=(CRT\d+)", x["href"])
            if m:
                authors.append({"name": x.get_text(strip=True), "kci_person": m.group(1)})
        m = re.search(r"fnArtiDetail\('(ART\d+)'\)", a.get("onclick", ""))
        meta = re.sub(r"\s+", " ", blk.get_text(" ", strip=True))
        year = re.search(r"\b(19|20)\d{2}\.\d{2}\b", meta)
        out.append({"title": a.get_text(" ", strip=True), "kci_article": m.group(1) if m else None,
                    "authors": authors, "year": int(year.group(0)[:4]) if year else None,
                    "meta": meta[:240]})
    return out


# ------------------------------------------------- KCI Open API (data.go.kr)
KCI_API = "http://apis.data.go.kr/B552540/KCIOpenApi/artiInfo"


def kci_api_authors(name: str, key: str, rows: int = 100, max_pages: int = 5) -> list[dict]:
    """KCI 'author info' service (openApiM330List, official spec): Korean researcher registry searched by
    author name. Returns Hangul + English name, affiliation (Korean), ORCID and the KRI researcher id, so a
    Hangul name and a Korean affiliation can be compared directly. Needs a data.go.kr service key
    (free; the KCI paper-info service must be applied for once). Pages until totalCount is reached."""
    from urllib.parse import unquote
    from xml.etree import ElementTree as ET
    key = unquote(key) if "%" in key else key  # the portal hands out an Encoding and a Decoding key
    out: list[dict] = []
    for page in range(1, max_pages + 1):
        r = http_json(f"{KCI_API}/openApiM330List",
                      {"serviceKey": key, "pageNo": page, "recordCnt": rows, "certNm": name})
        root = ET.fromstring(r.content)
        code = (root.findtext(".//resultCode") or "").strip()
        if code != "00":
            raise RuntimeError(f"KCI API {code}: {root.findtext('.//resultMsg') or r.text[:80]}")
        items = list(root.iter("item"))
        for it in items:
            g = lambda tag: (it.findtext(tag) or "").strip()  # noqa: E731
            kor, eng = g("CRET_KOR_NM"), g("CRET_ENG_NM")
            out.append({"source": "kci_api", "id": g("CRET_ID"), "kri_id": g("KRI_ID") or None,
                        "name": kor or eng,
                        "names": [n for n in (kor, eng, g("SEAR_CRET_ENG_NM")) if n],
                        "orcid": (f"https://orcid.org/{g('ORCID')}" if g("ORCID") else None),
                        "institutions": [g("BELO_INSI_NM")] if g("BELO_INSI_NM") else [], "emails": [],
                        "works": None, "h_index": None})
        total = int((root.findtext(".//totalCount") or "0").strip() or 0)
        if not items or len(out) >= total:
            break
    return out
