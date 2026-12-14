#!/usr/bin/env python
"""researcher_finder.py - find researchers, list their DOIs, download their OA papers.

Subcommands (all print JSON unless -o is given):
  author    find researchers (OpenAlex -> ORCID -> Semantic Scholar) (+ Google Scholar URL)
  works     list works with DOI/OA; id = OpenAlex A..., ORCID 0000-..., or S2:<id>
  download  download OA PDFs of an author's works (or a DOI list), verify %PDF

No API key is required. Every lookup runs a fallback chain and reports which provider answered.
  kci       Korean-journal articles of a Hangul name grouped by KCI person id (namesake separation)
  kr-univ   Korean universities, Study-in-Korea style filters (region / type)
  faculty   crawl a university/department faculty page -> name, email, links
            and (optional) match each person to an OpenAlex author

Google Scholar blocks scripted requests (captcha), so Scholar itself is read
through Chrome MCP (see SKILL.md); this script only builds the Scholar URLs.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus, urljoin

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I mode drops the script dir
import providers as prov  # noqa: E402
from providers import RateLimited  # noqa: E402

OA_API = "https://api.openalex.org"
UA = {"User-Agent": "Mozilla/5.0 (researcher-finder; academic use)"}


def _setup_stdio() -> None:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")


_SECRETS: dict[str, str | None] = {}


def _secret(name: str) -> str | None:
    """Optional key read from an environment variable; never printed."""
    if name not in _SECRETS:
        _SECRETS[name] = (os.environ.get(name) or "").strip() or None
    return _SECRETS[name]


def _openalex_key() -> str | None:
    """Optional free OpenAlex key from OPENALEX_API_KEY. Without a key all requests share a small
    per-IP daily budget that repeated testing can exhaust (HTTP 429)."""
    return _secret("OPENALEX_API_KEY")


def _get(url: str, params: dict | None = None, retries: int = 3, **kw) -> requests.Response:
    last = None
    if url.startswith(OA_API) and _openalex_key():
        params = dict(params or {}, api_key=_openalex_key())
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30, **kw)
        except requests.RequestException as exc:  # network flake
            last = exc
            time.sleep(1 + i)
            continue
        if r.status_code == 429:
            wait = int(r.headers.get("Retry-After", "0") or 0)
            if wait > 60:  # daily budget exhausted: retrying is pointless
                raise RateLimited(f"OpenAlex daily budget exhausted; resets in {wait // 3600}h{wait % 3600 // 60:02d}m")
            time.sleep(max(wait, 2 * (i + 1)))
            last = "HTTP 429"
            continue
        return r
    raise RuntimeError(f"GET failed: {url}: {last}")


def _short_id(openalex_id: str) -> str:
    return openalex_id.rsplit("/", 1)[-1]


def scholar_urls(name: str, institution: str = "") -> dict:  # institution kept for API stability
    # name ONLY: appending the affiliation to mauthors returned 0 profiles;
    # compare the affiliation shown on each profile card instead.
    q = quote_plus(name)
    return {
        "profile_search": f"https://scholar.google.com/citations?view_op=search_authors&mauthors={q}&hl=en",
        "article_search": f"https://scholar.google.com/scholar?q=author%3A%22{quote_plus(name)}%22&hl=en",
    }


# ---------------------------------------------------------------- author
def _chain(steps: list[tuple[str, object]]) -> tuple[str | None, list, list[dict]]:
    """Run providers in order; the first non-empty answer wins. Failures are recorded, not hidden."""
    tried: list[dict] = []
    for name, fn in steps:
        try:
            res = fn()
        except (RateLimited, RuntimeError, requests.RequestException, ValueError, KeyError) as exc:
            tried.append({"provider": name, "error": str(exc)[:140]})
            continue
        tried.append({"provider": name, "results": len(res or [])})
        if res:
            return name, res, tried
    return None, [], tried


def _name_pairs(name: str) -> list[tuple[str, str]]:
    """(given, family) candidates for ORCID: Hangul via romanisation, Latin in both name orders."""
    if KO_NAME_RE.match(name):
        return [tuple(v.rsplit(" ", 1)) for v in romanize_variants(name)[:3]]
    toks = name.replace(",", " ").split()
    if len(toks) < 2:
        return []
    return [(" ".join(toks[:-1]), toks[-1]), (" ".join(toks[1:]), toks[0])]


def _inst_hint(text: str | None) -> str:
    """One distinctive English word of the institution (ORCID wildcard search): 'Catholic', 'Seoul'."""
    if not text:
        return ""
    if re.search(r"[가-힣]", text):
        try:
            info = prov.ror_institution(text)
        except (RateLimited, RuntimeError, requests.RequestException):
            return ""
        text = info["name"] if info else ""
    words = [w for w in re.findall(r"[A-Za-z]+", text) if w.lower() not in
             {"university", "of", "the", "korea", "national", "institute", "science", "technology"}]
    return words[0] if words else ""


def _hangul_filter(name: str, cands: list[dict]) -> list[dict]:
    """Hangul query: keep only profiles whose name is a romanisation of it (fuzzy hits were other people)."""
    if not KO_NAME_RE.match(name):
        return cands
    forms = _name_forms(name)
    return [c for c in cands if any(_letters(n) in forms for n in c["names"])]


def _authors_orcid(a: argparse.Namespace) -> list[dict]:
    out = []
    for given, family in _name_pairs(a.name)[:3]:
        out += prov.orcid_authors(given.replace("-", " "), family, _inst_hint(a.institution), limit=a.limit)
    return _hangul_filter(a.name, out)


def _authors_s2(a: argparse.Namespace) -> list[dict]:
    qs = romanize_variants(a.name)[:2] if KO_NAME_RE.match(a.name) else [a.name]
    out = []
    for q in qs:
        out += prov.s2_authors(q, a.limit)
    return _hangul_filter(a.name, out)


def cmd_author(a: argparse.Namespace) -> dict:
    steps = []
    if a.source in ("auto", "openalex"):
        steps.append(("openalex", lambda: _authors_openalex(a)))
    if a.source in ("auto", "orcid") and a.name and not a.topic:
        steps.append(("orcid", lambda: _authors_orcid(a)))
    if a.source in ("auto", "s2") and a.name and not a.topic:
        steps.append(("semanticscholar", lambda: _authors_s2(a)))
    provider, res, tried = _chain(steps)
    for r in res:
        r.setdefault("source", "openalex")
        r.setdefault("scholar", scholar_urls(r["name"]))
    return {"provider": provider, "tried": tried, "results": res}


def _authors_openalex(a: argparse.Namespace) -> list[dict]:
    flt = []
    inst_name = ""
    if a.institution:
        ir = _get(f"{OA_API}/institutions", {"search": a.institution, "per-page": 1,
                                             "select": "id,display_name"}).json()
        if not ir.get("results"):
            raise SystemExit(f"institution not found: {a.institution}")
        inst = ir["results"][0]
        inst_name = inst["display_name"]
        flt.append(f"last_known_institutions.id:{_short_id(inst['id'])}")
    if a.korea:
        flt.append("last_known_institutions.country_code:KR")
    params = {"per-page": a.limit,
              "select": "id,display_name,display_name_alternatives,orcid,works_count,cited_by_count,"
                        "summary_stats,last_known_institutions,topics"}
    if a.name:
        params["search"] = a.name
    if a.topic:  # topic-driven discovery: top authors for a topic keyword
        tr = _get(f"{OA_API}/topics", {"search": a.topic, "per-page": 1, "select": "id,display_name"}).json()
        if tr.get("results"):
            flt.append(f"topics.id:{_short_id(tr['results'][0]['id'])}")
            params["sort"] = "cited_by_count:desc"
    if flt:
        params["filter"] = ",".join(flt)
    res = _get(f"{OA_API}/authors", params).json().get("results", [])
    out = []
    for r in res:
        raw = r.get("last_known_institutions") or []
        raw = sorted(raw, key=lambda i: i.get("country_code") != "KR")  # Korean affiliations first
        insts = [i["display_name"] for i in raw[:3]]
        out.append({
            "merged_profile_suspect": len(raw) > 8,  # dozens of affiliations = several people merged
            "kr_affiliation": any(i.get("country_code") == "KR" for i in raw),
            "source": "openalex",
            "id": _short_id(r["id"]),
            "openalex_id": _short_id(r["id"]),
            "name": r["display_name"],
            "alt_names": (r.get("display_name_alternatives") or [])[:4],
            "orcid": r.get("orcid"),
            "institutions": insts,
            "works": r.get("works_count"),
            "citations": r.get("cited_by_count"),
            "h_index": (r.get("summary_stats") or {}).get("h_index"),
            "topics": [t["display_name"] for t in (r.get("topics") or [])[:5]],
            "scholar": scholar_urls(r["display_name"], insts[0] if insts else inst_name),
        })
    return out


# ----------------------------------------------------------------- works
def _pdf_candidates(w: dict) -> list[str]:
    """OA PDF urls, repository copies (PMC, arXiv, institutional) first: publisher hosts 403 bots."""
    locs = [l for l in (w.get("locations") or []) if l.get("is_oa") and l.get("pdf_url")]
    locs.sort(key=lambda l: (l.get("source") or {}).get("type") != "repository")
    return list(dict.fromkeys(l["pdf_url"] for l in locs))


def _work_row(w: dict) -> dict:
    oa = w.get("open_access") or {}
    best = w.get("best_oa_location") or {}
    return {
        "doi": (w.get("doi") or "").replace("https://doi.org/", "") or None,
        "title": w.get("title"),
        "year": w.get("publication_year"),
        "citations": w.get("cited_by_count"),
        "journal": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
        "is_oa": bool(oa.get("is_oa")),
        "oa_status": oa.get("oa_status"),
        "pdf_url": best.get("pdf_url"),
        "landing_url": best.get("landing_page_url") or oa.get("oa_url"),
        "pmcid": (w.get("ids") or {}).get("pmcid"),
        "pdf_candidates": _pdf_candidates(w),
    }


def _works_openalex(a: argparse.Namespace) -> list[dict]:
    flt = [f"author.id:{a.author_id}"]
    if a.oa_only:
        flt.append("is_oa:true")
    if a.since:
        flt.append(f"from_publication_date:{a.since}-01-01")
    rows, cursor = [], "*"
    while len(rows) < a.limit:
        d = _get(f"{OA_API}/works", {
            "filter": ",".join(flt), "per-page": min(100, a.limit), "cursor": cursor,
            "sort": "cited_by_count:desc" if a.sort == "cited" else "publication_date:desc",
            "select": "doi,title,publication_year,cited_by_count,primary_location,open_access,"
                      "best_oa_location,locations,ids"}).json()
        rows += [_work_row(w) for w in d.get("results", [])]
        cursor = (d.get("meta") or {}).get("next_cursor")
        if not cursor or not d.get("results"):
            break
    return rows[: a.limit]


# -------------------------------------------------------------- download
def _enrich_oa(rows: list[dict], cap: int = 25) -> list[dict]:
    """Rows from ORCID/Crossref carry no OA info: ask Semantic Scholar, then Europe PMC (both key-less)."""
    for row in rows[:cap]:
        if row.get("is_oa") is not None or not row.get("doi"):
            continue
        try:
            hit = prov.s2_paper(row["doi"])
        except (RateLimited, RuntimeError, requests.RequestException):
            hit = None
        if hit:
            row.update({k: v for k, v in hit.items() if v and k != "title"})
        if not row.get("is_oa"):
            try:
                pm = prov.europepmc_by_doi(row["doi"])
            except (RateLimited, RuntimeError, requests.RequestException):
                pm = None
            if pm:
                row.update(is_oa=True, pmcid=pm["pmcid"])
        row.setdefault("is_oa", False)
    return rows


def cmd_works(a: argparse.Namespace) -> dict:
    aid = a.author_id
    if prov.ORCID_ID.match(aid):
        steps = [("orcid", lambda: _enrich_oa(prov.orcid_works(aid)))]
    elif aid.upper().startswith("S2:"):
        steps = [("semanticscholar", lambda: prov.s2_author_works(aid, a.limit))]
    else:
        steps = [("openalex", lambda: _works_openalex(a))]
    provider, rows, tried = _chain(steps)
    if a.oa_only:
        rows = [r for r in rows if r.get("is_oa")]
    if a.since:
        rows = [r for r in rows if (r.get("year") or 0) >= a.since]
    if not rows and tried and "error" in tried[-1]:
        tried[-1]["hint"] = "retry with the author's ORCID (0000-...) or S2:<id> from `author` output"
    return {"provider": provider, "tried": tried, "results": rows[: a.limit]}


def _resolve_row(doi: str) -> dict:
    """One DOI -> work row. OpenAlex first, Semantic Scholar second; Europe PMC/arXiv are applied later."""
    if doi.lower().startswith("10.48550/arxiv."):
        return {"doi": doi, "is_oa": True}
    try:
        d = _get(f"{OA_API}/works/doi:{doi}", {"select": "doi,title,publication_year,cited_by_count,"
                 "primary_location,open_access,best_oa_location,locations,ids"}).json()
        got = (d.get("doi") or "").replace("https://doi.org/", "").lower()
        if got and got != doi.lower():  # OpenAlex resolved a different work: never download it
            return {"doi": doi, "is_oa": False, "mismatch": got}
        if got:
            return _work_row(d)
    except (RateLimited, RuntimeError, requests.RequestException, ValueError):
        pass
    try:
        hit = prov.s2_paper(doi)
    except (RateLimited, RuntimeError, requests.RequestException):
        hit = None
    return dict(hit, doi=doi) if hit else {"doi": doi, "is_oa": None}


def _safe_name(doi: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", doi)[:120] + ".pdf"


def _europepmc_pdf(pmcid: str) -> str:
    return f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"


def _europepmc_by_doi(doi: str) -> str | None:
    """PMCID of an open-access full text for this DOI, if Europe PMC has one."""
    try:
        d = _get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                 {"query": f'DOI:"{doi}"', "format": "json", "resultType": "lite"}).json()
    except (RuntimeError, ValueError):
        return None
    for r in (d.get("resultList") or {}).get("result", []):
        if r.get("pmcid") and r.get("isOpenAccess") == "Y":
            return r["pmcid"]
    return None


def _try_pdf(url: str, dest: Path) -> tuple[bool, str]:
    try:
        r = _get(url, retries=2, allow_redirects=True)
    except RuntimeError as exc:
        return False, str(exc)
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    if not r.content.startswith(b"%PDF"):
        return False, "not a PDF (paywall/landing page)"
    dest.write_bytes(r.content)
    return True, f"{len(r.content) // 1024} KB"


def cmd_download(a: argparse.Namespace) -> list[dict]:
    if a.dois:
        rows = [_resolve_row(d) for d in a.dois]
    else:
        a.oa_only = True
        rows = cmd_works(a)["results"]
    out_dir = Path(a.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    report = []
    for row in rows:
        doi = row.get("doi")
        if not doi:
            continue
        dest = out_dir / _safe_name(doi)
        rec = {"doi": doi, "title": row.get("title"), "file": None, "status": "skipped"}
        if dest.exists():
            rec.update(file=str(dest), status="exists")
        elif row.get("mismatch"):
            rec["status"] = f"DOI mismatch (OpenAlex returned {row['mismatch']}); skipped"
        elif row.get("is_oa") is not True and not (row.get("pmcid") or _europepmc_by_doi(doi)):
            rec["status"] = ("not OA (use a library or institutional access)" if row.get("is_oa") is False
                             else "OA status unknown (all lookups failed); retry later or use institutional access")
        else:
            arx = re.match(r"10\.48550/arxiv\.(.+)$", doi, re.I)
            pmcid = (row.get("pmcid") or "").rsplit("/", 1)[-1] or _europepmc_by_doi(doi)
            cands = list(dict.fromkeys(
                ([f"https://arxiv.org/pdf/{arx.group(1)}"] if arx else [])
                + (row.get("pdf_candidates") or [])
                + ([_europepmc_pdf(pmcid)] if pmcid else [])
                + [u for u in (row.get("pdf_url"), f"https://doi.org/{doi}") if u]))
            why = []
            for u in cands:
                ok, msg = _try_pdf(u, dest)
                if ok:
                    rec.update(file=str(dest), status=f"ok ({msg})", source=u)
                    break
                why.append(f"{u[:60]}: {msg}")
            else:
                rec.update(status="OA but PDF unreachable", tried=why,
                           landing_url=row.get("landing_url"))
        report.append(rec)
        time.sleep(0.5)
    return report


# --------------------------------------------------------------- kr-univ
KR_REGION = {  # Study-in-Korea style 소재지 filter -> OpenAlex geo.region / city fragments
    "서울": ["Seoul"], "부산": ["Busan"], "대구": ["Daegu"], "인천": ["Incheon"],
    "광주": ["Gwangju"], "대전": ["Daejeon"], "울산": ["Ulsan"], "세종": ["Sejong"],
    "경기": ["Gyeonggi"], "강원": ["Gangwon"], "충북": ["Chungbuk", "North Chungcheong"],
    "충남": ["Chungnam", "South Chungcheong"], "전북": ["Jeonbuk", "North Jeolla"],
    "전남": ["Jeonnam", "South Jeolla"], "경북": ["Gyeongbuk", "North Gyeongsang"],
    "경남": ["Gyeongnam", "South Gyeongsang"], "제주": ["Jeju"],
}


def _kr_univ_openalex(a: argparse.Namespace) -> list[dict]:
    params = {"filter": "country_code:KR,type:education", "per-page": 200, "sort": "works_count:desc",
              "select": "id,display_name,display_name_alternatives,homepage_url,geo,works_count,ror"}
    if a.search:
        params["search"] = a.search
        params.pop("sort")
    res = _get(f"{OA_API}/institutions", params).json().get("results", [])
    rows = [{"id": _short_id(r["id"]), "name": r["display_name"], "city": (r.get("geo") or {}).get("city"),
             "region": (r.get("geo") or {}).get("region"), "homepage": r.get("homepage_url"),
             "works": r.get("works_count")} for r in res]
    return _region_filter(rows, a.region)


def _region_filter(rows: list[dict], region: str | None) -> list[dict]:
    frags = KR_REGION.get(region, [region]) if region else []
    if not frags:
        return rows
    return [r for r in rows if any(f.lower() in f"{r.get('region') or ''} {r.get('city') or ''}".lower()
                                   for f in frags)]


def cmd_kr_univ(a: argparse.Namespace) -> dict:
    ror_q = a.search or (KR_REGION.get(a.region, [a.region])[0] if a.region else "")  # ROR matches city names
    steps = [("openalex", lambda: _kr_univ_openalex(a)),
             ("ror", lambda: _region_filter(prov.ror_kr_universities(ror_q), a.region))]
    if a.source == "ror":
        steps = steps[1:]
    provider, rows, tried = _chain(steps)
    return {"provider": provider, "tried": tried, "results": rows[: a.limit]}


# ------------------------------------------------------- hangul -> latin
_L = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_V = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we",
      "wi", "yu", "eu", "ui", "i"]
_T = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p",
      "t", "t", "ng", "t", "t", "k", "t", "p", "t"]
SURNAMES = {  # conventional spellings differ from Revised Romanization
    "김": ["Kim"], "이": ["Lee", "Yi"], "박": ["Park", "Bak"], "최": ["Choi"], "정": ["Jung", "Chung", "Jeong"],
    "강": ["Kang"], "조": ["Cho", "Jo"], "윤": ["Yoon", "Yun"], "장": ["Jang", "Chang"], "임": ["Lim", "Im"],
    "한": ["Han"], "오": ["Oh"], "서": ["Seo", "Suh"], "신": ["Shin", "Sin"], "권": ["Kwon"], "황": ["Hwang"],
    "안": ["Ahn", "An"], "송": ["Song"], "류": ["Ryu", "Yoo"], "유": ["Yoo", "Yu"], "전": ["Jeon", "Chun"],
    "홍": ["Hong"], "고": ["Ko", "Go"], "문": ["Moon"], "양": ["Yang"], "손": ["Son"], "배": ["Bae"],
    "백": ["Baek", "Paik"], "허": ["Heo", "Huh"], "남": ["Nam"], "심": ["Shim", "Sim"], "노": ["Noh", "Roh"],
    "하": ["Ha"], "곽": ["Kwak"], "성": ["Sung", "Seong"], "차": ["Cha"], "주": ["Joo", "Ju"], "우": ["Woo", "U"],
    "구": ["Koo", "Gu"], "민": ["Min"], "진": ["Jin"], "지": ["Ji"], "엄": ["Eom", "Um"], "변": ["Byun"],
    "채": ["Chae"], "원": ["Won"], "천": ["Chun", "Cheon"], "방": ["Bang"], "공": ["Gong", "Kong"], "현": ["Hyun"],
    "함": ["Ham"], "여": ["Yeo", "Yu"], "추": ["Choo", "Chu"], "도": ["Do"], "석": ["Seok", "Suk"],
    "선": ["Sun"], "설": ["Seol"], "마": ["Ma"], "연": ["Yeon"], "나": ["Na"], "반": ["Ban"], "황보": ["Hwangbo"],
}


def _rr(text: str) -> str:
    out = []
    for ch in text:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            out.append(_L[c // 588] + _V[(c % 588) // 28] + _T[c % 28])
        else:
            out.append(ch)
    return "".join(out)


def romanize_variants(ko_name: str) -> list[str]:
    """'김민수' -> ['Min Su Kim', 'Minsu Kim', 'Min-Su Kim', ...] (OpenAlex stores Latin names)."""
    sur = ko_name[:2] if ko_name[:2] in SURNAMES else ko_name[:1]
    given = ko_name[len(sur):]
    if not given:
        return []
    g_syl = [_rr(c) for c in given]
    out = []
    for s_lat in SURNAMES.get(sur, [_rr(sur).capitalize()]):
        for g in (" ".join(x.capitalize() for x in g_syl), "".join(g_syl).capitalize(),
                  "-".join(x.capitalize() for x in g_syl)):
            out.append(f"{g} {s_lat}")
    return list(dict.fromkeys(out))


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def _name_forms(ko_name: str) -> set[str]:
    """Every letters-only spelling the Korean name can take, either order (given+surname / surname+given)."""
    forms = set()
    for v in romanize_variants(ko_name):  # 'Min Su Kim' -> given 'minsu', surname 'kim'
        parts = v.rsplit(" ", 1)
        given, sur = _letters(parts[0]), _letters(parts[1])
        forms |= {given + sur, sur + given}
    return forms


def _email_consistent(email: str, display: str) -> bool:
    """mskim@... fits 'Min-Su Kim': surname inside the local part, rest = initials of the given name."""
    local = _letters(email.split("@")[0])
    toks = [t for t in re.split(r"[\s-]+", display.lower()) if t]
    if len(toks) < 2:
        return False
    sur, given = _letters(toks[-1]), toks[:-1]
    if sur not in local:
        return False
    rest = local.replace(sur, "", 1)
    initials = "".join(t[0] for t in given)
    return bool(rest) and (initials.startswith(rest) or rest[0] == initials[0] and len(rest) <= len(_letters("".join(given))))


def _resolve_institution_openalex(text: str, url: str) -> dict | None:
    from urllib.parse import urlparse
    results: list[dict] = []
    pool: list[dict] = []  # everything the search returned; family members need not share the domain
    sel = "id,display_name,homepage_url,country_code"
    if text:
        results = pool = _get(f"{OA_API}/institutions", {"search": text, "filter": "country_code:KR",
                                                         "per-page": 6, "select": sel}).json().get("results", [])
    elif url:
        host = (urlparse(url).hostname or "").lower()
        m = re.search(r"([a-z0-9-]+)\.(?:ac|re|go|or)\.kr$", host)
        if m:
            reg = host[host.index(m.group(1)):]  # registrable part, e.g. catholic.ac.kr
            pool = _get(f"{OA_API}/institutions", {"search": m.group(1), "filter": "country_code:KR",
                                                   "per-page": 8, "select": sel}).json().get("results", [])
            results = [c for c in pool
                       if (urlparse(c.get("homepage_url") or "").hostname or "").lower().endswith(reg)]
    if not results:
        return None
    head = results[0]
    fam = [r for r in pool if r["display_name"].startswith(head["display_name"])]
    return {"id": _short_id(head["id"]), "name": head["display_name"], "source": "openalex",
            "family_ids": [_short_id(r["id"]) for r in fam],
            "names": [r["display_name"] for r in fam]}


def _resolve_institution_ror(text: str, url: str) -> dict | None:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower() if url and not text else ""
    m = re.search(r"([a-z0-9-]+\.(?:ac|re|go|or)\.kr)$", host)
    info = prov.ror_institution(text=text, domain=m.group(1) if m else "")
    if not info:
        return None
    return {"id": None, "name": info["name"], "source": "ror", "family_ids": [], "names": info["names"]}


def resolve_institution(text: str = "", url: str = "") -> dict | None:
    """Korean or English university name, or the faculty-page URL's domain -> institution family
    (the university plus affiliated units such as teaching hospitals) with every name variant.
    OpenAlex gives ids (exact affiliation checks); ROR gives Korean + English names and needs no key."""
    inst = None
    try:
        inst = _resolve_institution_openalex(text, url)
    except (RateLimited, RuntimeError, requests.RequestException, ValueError):
        pass
    try:  # ROR always adds Hangul/English name variants for string matching, and is the fallback;
        # once OpenAlex fixed the English name, ask ROR by that name (a bare domain query can hit lookalikes)
        ror = _resolve_institution_ror(inst["name"] if inst else text, "" if inst else url)
    except (RateLimited, RuntimeError, requests.RequestException, ValueError):
        ror = None
    if inst and ror:
        inst["names"] = sorted(set(inst["names"]) | set(ror["names"]))
    return inst or ror


def _norm_org(text: str) -> str:
    n = re.sub(r"[^0-9a-z가-힣]", "", text.lower())
    return n[3:] if n.startswith("the") else n


def _inst_matches(inst: dict | None, strings: list[str]) -> bool:
    """True if an affiliation string names the university or one of its units (ko or en). Prefix match
    only: '가톨릭대학교 의과대학' is a unit of 가톨릭대학교, but '대구가톨릭대학교' / 'Daegu Catholic University'
    are different universities that merely contain the name."""
    if not inst:
        return False
    names = [n for n in (_norm_org(x) for x in inst["names"]) if len(n) >= 6]
    for st in strings:
        ns = _norm_org(st)
        if len(ns) >= 6 and any(ns.startswith(n) or n.startswith(ns) for n in names):
            return True
    return False


def _cands_openalex(name: str, inst: dict | None, queries: list[str], limit: int) -> list[dict]:
    fam = set(inst["family_ids"]) if inst else set()
    flts = ([("affiliations.institution.id:" + "|".join(sorted(fam)))] if fam else []) + [
        "last_known_institutions.country_code:KR"]
    out, seen = [], set()
    for flt in flts:
        for q in queries:
            res = _get(f"{OA_API}/authors", {
                "search": q, "filter": flt, "per-page": limit,
                "select": "id,display_name,display_name_alternatives,works_count,summary_stats,"
                          "last_known_institutions,affiliations,orcid"}).json().get("results", [])
            for r in res:
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                affs = [x["institution"] for x in (r.get("affiliations") or []) if x.get("institution")]
                out.append({"source": "openalex", "id": _short_id(r["id"]), "name": r["display_name"],
                            "names": [r["display_name"]] + (r.get("display_name_alternatives") or []),
                            "orcid": r.get("orcid"), "works": r["works_count"],
                            "h_index": (r.get("summary_stats") or {}).get("h_index"),
                            "aff_ids": [_short_id(i["id"]) for i in affs],
                            "institutions": [i["display_name"] for i in affs]
                            + [i["display_name"] for i in (r.get("last_known_institutions") or [])],
                            "emails": []})
        if any(set(c["aff_ids"]) & fam for c in out) and fam:
            break
    return out


def _cands_orcid(name: str, inst: dict | None, email: str, name_en: str) -> list[dict]:
    pairs = (_name_pairs(name_en)[:1] if name_en else []) + _name_pairs(name)[:3]
    hint = _inst_hint(inst["name"]) if inst else ""
    out = []
    for i, (given, family) in enumerate(pairs):
        out += prov.orcid_authors(given.replace("-", " "), family, hint, email if i == 0 else "")
    return out


def _cands_kci(name: str) -> list[dict]:
    key = _secret("KCI_API_KEY") or _secret("DATA_GO_KR_KEY")
    if not key:
        raise RuntimeError("no KCI_API_KEY environment variable (data.go.kr key with the KCI paper-info service approved)")
    return prov.kci_api_authors(name, key)


def _cands_s2(name: str, queries: list[str]) -> list[dict]:
    return prov.s2_authors(queries[0], 5)


def _judge(c: dict, forms: set[str], email: str, inst: dict | None, ko_name: str = "") -> dict | None:
    names = c["names"]
    if c.get("email_match"):
        match, evidence = "exact", "email"      # the faculty-page e-mail is registered on this profile
    elif ko_name and ko_name in names:
        match, evidence = "exact", "hangul-name"  # Korean registry (KCI) stores the Hangul name itself
    elif any(_letters(n) in forms for n in names):
        match, evidence = "exact", "name"
    elif email and any(_email_consistent(email, n) for n in names[:3]):
        match, evidence = "maybe", "email-initials"
    else:
        return None
    fam = set(inst["family_ids"]) if inst else set()
    # a registered e-mail equal to the faculty-page e-mail IS the affiliation proof, even when the profile
    # lists no institution (ORCID affiliations are optional and often empty)
    confirmed = (evidence == "email" and match == "exact") or bool(set(c.get("aff_ids") or []) & fam) \
        or _inst_matches(inst, c.get("institutions") or [])
    return {"source": c["source"], "id": c["id"], "name": c["name"], "orcid": c.get("orcid"),
            "works": c.get("works"), "h_index": c.get("h_index"), "name_match": match, "evidence": evidence,
            "affiliation": "confirmed" if confirmed else "other", "institutions": (c.get("institutions") or [])[:3]}


def search_authors_ko(name: str, inst: dict | None, email: str = "", name_en: str = "",
                      limit: int = 5, sources: tuple = ("kci", "orcid", "openalex", "s2")) -> tuple[list[dict], list[dict]]:
    """Match a faculty-page person to a scholarly profile through a key-less provider chain.
    Two independent checks are reported, because a right name at the wrong university is another person:
      name_match   exact = e-mail registered on the profile, or letters equal a romanisation of the Korean
                   name / the page's English name; maybe = consistent with the e-mail local part; others dropped
      affiliation  confirmed = the university or one of its units is in the profile's affiliations
                   (ids when OpenAlex, ko/en name strings otherwise); other = namesake risk
    Providers run in order and stop at the first exact+confirmed hit. Returns (matches, tried)."""
    is_ko = bool(KO_NAME_RE.match(name))
    queries = ([name_en] if name_en else []) + (romanize_variants(name)[:4] if is_ko else [name])
    forms = (_name_forms(name) if is_ko else {_letters(name)}) | ({_letters(name_en)} if name_en else set())
    getters = {"kci": lambda: _cands_kci(name) if is_ko else [],
               "orcid": lambda: _cands_orcid(name, inst, email, name_en),
               "openalex": lambda: _cands_openalex(name, inst, queries, limit),
               "s2": lambda: _cands_s2(name, queries)}
    found: dict[str, dict] = {}
    tried: list[dict] = []
    for src in sources:
        try:
            cands = getters[src]()
        except (RateLimited, RuntimeError, requests.RequestException, ValueError, KeyError) as exc:
            tried.append({"provider": src, "error": str(exc)[:120]})
            continue
        n = 0
        for c in cands:
            j = _judge(c, forms, email, inst, name if is_ko else "")
            if j:
                n += 1
                found.setdefault(j["orcid"] or f"{j['source']}:{j['id']}", j)
        tried.append({"provider": src, "candidates": len(cands), "kept": n})
        if any(v["name_match"] == "exact" and v["affiliation"] == "confirmed" for v in found.values()):
            break
    rank = sorted(found.values(), key=lambda v: (v["affiliation"] != "confirmed", v["name_match"] != "exact",
                                                 v["evidence"] != "email"))
    return rank, tried


def cmd_kci(a: argparse.Namespace) -> dict:
    """Korean-journal side: group a Hangul name's KCI articles by KCI person id (namesake separation)."""
    arts = prov.kci_articles(a.name, a.rows)
    people: dict[str, dict] = {}
    for art in arts:
        for au in art["authors"]:
            if au["name"] != a.name:
                continue
            ent = people.setdefault(au["kci_person"], {"kci_person": au["kci_person"], "name": a.name,
                                                       "articles": []})
            ent["articles"].append({"title": art["title"], "year": art["year"], "kci_article": art["kci_article"],
                                    "coauthors": [x["name"] for x in art["authors"] if x["name"] != a.name][:4]})
    res = sorted(people.values(), key=lambda e: -len(e["articles"]))
    for e in res:
        e["n_articles"] = len(e["articles"])
        e["profile_url"] = ("https://www.kci.go.kr/kciportal/po/citationindex/poCretDetail.kci?citationBean.cretId="
                            + e["kci_person"])
    return {"provider": "kci", "tried": [{"provider": "kci", "results": len(res)}],
            "note": "affiliation is not exposed key-less; open profile_url in Chrome MCP to read it", "results": res}


# --------------------------------------------------------------- faculty
EMAIL_RE = re.compile(r"[\w.+-]+\s?(?:@|\[at\]|\(at\))\s?[\w-]+(?:\.[\w-]+)+")
KO_NAME_RE = re.compile(r"^[가-힣]{2,4}$")
EN_NAME_RE = re.compile(r"^[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3}$")
NOT_NAMES = {"조교수", "부교수", "교수", "정교수", "명예교수", "연구교수", "겸임교수", "석좌교수", "박사", "연구원", "소속학과", "소속", "연구실", "연구분야", "전공", "학과", "이메일", "연락처", "전화번호", "홈페이지", "홈"}
TITLE_WORDS = ("교수", "Professor", "부교수", "조교수", "연구교수", "겸임", "명예")


def _fetch_html(url: str) -> str:
    try:
        r = _get(url)
    except RuntimeError:
        r = _get(url, verify=False)  # many .ac.kr sites ship broken cert chains
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def _norm_email(raw: str) -> str:
    return re.sub(r"\s+", "", raw).replace("[at]", "@").replace("(at)", "@").lower()


LABEL_SUFFIXES = ("공학", "학과", "학부", "전공", "연구실", "연구소", "대학")  # department/lab labels, not people


def _is_name(tok: str) -> bool:
    return (tok not in NOT_NAMES and not tok.endswith(LABEL_SUFFIXES)
            and bool(KO_NAME_RE.match(tok) or EN_NAME_RE.match(tok)))


def _card_name(card) -> str | None:
    """Prefer an element whose class says 'name'; else the first name-shaped token."""
    for node in card.find_all(class_=re.compile(r"name|tit", re.I)):
        tok = node.get_text(" ", strip=True)
        if _is_name(tok):
            return tok
    for node in card.find_all(["a", "strong", "b", "h2", "h3", "h4", "h5", "span", "dt", "td", "p"]):
        tok = node.get_text(" ", strip=True)
        if _is_name(tok):
            return tok
    m = re.search(r"([가-힣]{2,4})\s*(?:교수|박사)", card.get_text(" ", strip=True))
    return m.group(1) if m else None


def parse_faculty(html: str, base_url: str) -> list[dict]:
    """One person per distinct e-mail: climb from the e-mail text to the largest ancestor that
    still holds exactly that one address (the profile card), then read name/links from it."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header"]):
        t.decompose()
    people, seen = [], set()
    for node in soup.find_all(string=EMAIL_RE):
        email = _norm_email(EMAIL_RE.search(node).group(0))
        if email in seen:
            continue
        card = node.parent
        while card.parent is not None and card.parent.name not in ("body", "html"):
            up = {_norm_email(e) for e in EMAIL_RE.findall(card.parent.get_text(" "))}
            if len(up) > 1:
                break
            card = card.parent
        name = _card_name(card)
        if not name:
            continue
        seen.add(email)
        text = card.get_text(" ", strip=True)
        links = [urljoin(base_url, x["href"]) for x in card.find_all("a", href=True)
                 if x["href"].startswith(("http", "/")) and not x["href"].startswith("mailto")][:3]
        en = next((t for t in (n.get_text(" ", strip=True) for n in card.find_all(["span", "p", "strong", "a", "dd"]))
                   if EN_NAME_RE.match(t)), "")
        people.append({"name": name, "name_en": en, "email": email, "links": links,
                       "is_professor": any(w in text for w in TITLE_WORDS)})
    return people


def cmd_faculty(a: argparse.Namespace) -> list[dict]:
    people = parse_faculty(_fetch_html(a.url), a.url)
    if a.match:
        inst = resolve_institution(a.institution or "", a.url if not a.institution else "")
        for p in people[: a.match_limit]:
            p["institution_resolved"] = inst["name"] if inst else None
            p["matches"], p["tried"] = search_authors_ko(p["name"], inst, p["email"], p.get("name_en", ""),
                                                         sources=tuple(a.providers.split(",")))
            time.sleep(0.2)
    return people


# ------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> int:
    _setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-o", "--output", help="write JSON here instead of stdout")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("author")
    s.add_argument("name", nargs="?", default="")
    s.add_argument("--institution")
    s.add_argument("--topic", help="topic keyword; ranks top-cited authors")
    s.add_argument("--korea", action="store_true", help="restrict to Korean institutions")
    s.add_argument("--source", choices=["auto", "openalex", "orcid", "s2"], default="auto",
                   help="auto = fallback chain OpenAlex -> ORCID -> Semantic Scholar")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(fn=cmd_author)

    s = sub.add_parser("works")
    s.add_argument("author_id", help="OpenAlex A5012345678 | ORCID 0000-0002-1825-0097 | S2:2035778")
    s.add_argument("--oa-only", action="store_true")
    s.add_argument("--since", type=int, help="from year")
    s.add_argument("--sort", choices=["cited", "recent"], default="cited")
    s.add_argument("--limit", type=int, default=25)
    s.set_defaults(fn=cmd_works)

    s = sub.add_parser("download")
    s.add_argument("author_id", nargs="?")
    s.add_argument("--dois", nargs="+")
    s.add_argument("--since", type=int)
    s.add_argument("--sort", choices=["cited", "recent"], default="cited")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--out", default="./researcher_pdfs")
    s.set_defaults(fn=cmd_download)

    s = sub.add_parser("kci", help="Korean-journal articles of a Hangul name, grouped by KCI person id")
    s.add_argument("name")
    s.add_argument("--rows", type=int, default=50)
    s.set_defaults(fn=cmd_kci)

    s = sub.add_parser("kr-univ")
    s.add_argument("--region", help="서울/부산/대구/.../경북/경남/제주 or English name")
    s.add_argument("--search")
    s.add_argument("--source", choices=["auto", "ror"], default="auto", help="ror = skip OpenAlex")
    s.add_argument("--limit", type=int, default=30)
    s.set_defaults(fn=cmd_kr_univ)

    s = sub.add_parser("faculty")
    s.add_argument("url")
    s.add_argument("--institution", help="university, Korean or English; default: inferred from the page domain")
    s.add_argument("--match", action="store_true")
    s.add_argument("--providers", default="kci,orcid,openalex,s2",
                   help="match order, comma separated (kci, orcid, openalex, s2); kci needs a data.go.kr key and is "
                        "skipped (recorded in `tried`) without one; first exact+confirmed hit stops the chain")
    s.add_argument("--match-limit", type=int, default=15)
    s.set_defaults(fn=cmd_faculty)

    a = p.parse_args(argv)
    if a.cmd == "download" and not (a.author_id or a.dois):
        p.error("download needs an author_id or --dois")
    if a.cmd == "author" and not (a.name or a.topic or a.institution):
        p.error("author needs a name, --topic or --institution")
    try:
        data = a.fn(a)
    except RateLimited as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if a.output:
        Path(a.output).write_text(text, encoding="utf-8")
        print(f"wrote {a.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
