#!/usr/bin/env python3
"""Axis-separated OpenAlex search for novelty claims (read-only, no API key).

Each --axis is LABEL=query (repeatable; same label = several queries of one axis).
Output per axis plus works hit on 2+ axes. --target-terms flags target words that
leaked into a method-axis query (keywords stuck to the target hide cross-domain prior art).

  python novelty_search.py --axis A="malate dehydrogenase thermostable" \
      --axis B="engineered surface salt bridge network thermostability" \
      --target-terms "malate,dehydrogenase" --method-labels B --from-year 2015 -n 8

Exit: 0 ok, 1 usage error, 2 every query failed (BLIND - never a pass).
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kci_search  # noqa: E402  (optional Korean-journal side)

API = "https://api.openalex.org/works"
SELECT = "id,doi,title,publication_year,cited_by_count,primary_location,authorships"


def parse_axis(spec):
    label, sep, query = spec.partition("=")
    label, query = label.strip(), query.strip().strip('"').strip("'")
    if not sep or not label or not query:
        raise ValueError(f"bad --axis {spec!r}: expected LABEL=query")
    return label, query


def leaked_terms(query, target_terms):
    q = query.lower()
    return [t for t in target_terms if t and t.lower() in q]


def build_url(query, from_year, per_page, mailto):
    params = {"search": query, "per-page": str(per_page), "select": SELECT}
    if from_year:
        params["filter"] = f"from_publication_date:{int(from_year)}-01-01"
    if mailto:
        params["mailto"] = mailto
    return API + "?" + urllib.parse.urlencode(params)


def fetch_json(url, retries=3):
    err = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "novelty-check/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # network, HTTP 429/5xx, bad JSON
            err = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(str(err))


def slim(w):
    loc = w.get("primary_location") or {}
    src = (loc.get("source") or {}).get("display_name") or ""
    auth = [(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])[:3]]
    return {"id": w.get("id"), "doi": w.get("doi"), "title": w.get("title") or "",
            "year": w.get("publication_year"), "cited": w.get("cited_by_count", 0),
            "venue": src, "authors": [a for a in auth if a]}


def run(axes, target_terms, method_labels, from_year, n, mailto, fetch=fetch_json):
    """axes: list of (label, query). Returns report dict."""
    report = {"axes": {}, "overlap": [], "warnings": [], "failed": 0, "queries": 0}
    seen = {}  # work key -> {"work": slim, "labels": set}
    for label, query in axes:
        report["queries"] += 1
        if label in method_labels:
            leak = leaked_terms(query, target_terms)
            if leak:
                report["warnings"].append(
                    f"axis {label} query contains target term(s) {leak}: strip them, "
                    "a method-axis query must stay target-independent")
        try:
            data = fetch(build_url(query, from_year, n, mailto))
        except Exception as e:
            report["failed"] += 1
            report["warnings"].append(f"query failed [{label}] {query!r}: {e}")
            continue
        results = [slim(w) for w in (data.get("results") or []) if isinstance(w, dict)]
        meta = data.get("meta") or {}
        report["axes"].setdefault(label, []).append(
            {"query": query, "total": meta.get("count"), "hits": results})
        for w in results:
            key = w["id"] or w["doi"] or w["title"]
            seen.setdefault(key, {"work": w, "labels": set()})["labels"].add(label)
    for v in seen.values():
        if len(v["labels"]) >= 2:
            report["overlap"].append({**v["work"], "axes": sorted(v["labels"])})
    return report


def render(rep):
    out = []
    for label, qs in rep["axes"].items():
        for q in qs:
            out.append(f"## Axis {label}: {q['query']}  (OpenAlex total {q['total']})")
            for i, w in enumerate(q["hits"], 1):
                au = ", ".join(w["authors"]) or "?"
                out.append(f"{i}. {w['title']} - {au} ({w['year']}) {w['venue']} "
                           f"cited {w['cited']} {w['doi'] or w['id']}")
            if not q["hits"]:
                out.append("(0 hits - note the exact query for the claim record)")
    out.append("## On 2+ axes")
    out += [f"- {w['title']} ({w['year']}) axes={','.join(w['axes'])} {w['doi'] or w['id']}"
            for w in rep["overlap"]] or ["(none)"]
    for w in rep["warnings"]:
        out.append(f"WARNING: {w}")
    return "\n".join(out)


def _self_test():
    def fake(url):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["search"][0]
        base = {"id": "W1", "doi": "d1", "title": "Shared", "publication_year": 2026,
                "cited_by_count": 0, "primary_location": None, "authorships": []}
        if "boom" in q:
            raise RuntimeError("net down")
        if "empty" in q:
            return {"meta": {"count": 0}, "results": []}
        if "junk" in q:
            return {"results": [None, "x", {"id": None}]}
        return {"meta": {"count": 1}, "results": [base]}
    assert parse_axis('A="x y"') == ("A", "x y")
    for bad in ("nolabel", "=q", "A=", ""):
        try:
            parse_axis(bad)
            raise SystemExit(f"FAIL parse {bad!r}")
        except ValueError:
            pass
    assert leaked_terms("Malate cascade", ["malate", ""]) == ["malate"]
    r = run([("A", "t"), ("B", "m")], [], set(), None, 5, None, fake)
    assert len(r["overlap"]) == 1 and r["overlap"][0]["axes"] == ["A", "B"]
    r = run([("B", "malate blueprint")], ["malate"], {"B"}, 2015, 5, None, fake)
    assert r["warnings"] and "target term" in r["warnings"][0]
    r = run([("A", "boom")], [], set(), None, 5, None, fake)
    assert r["failed"] == 1 and r["queries"] == 1
    r = run([("A", "empty"), ("B", "junk")], [], set(), None, 5, None, fake)
    assert r["failed"] == 0 and "(0 hits" in render(r)
    assert "from_publication_date%3A2015-01-01" in build_url("q", 2015, 5, None)
    xml = ("<response><header><resultCode>00</resultCode></header><body><totalCount>2</totalCount><items>"
           "<item><ARTI_ID>ART1</ARTI_ID><ARTI_KOR_TITL>포도당 센서</ARTI_KOR_TITL><ARTI_ENG_TITL>Glucose sensor</ARTI_ENG_TITL>"
           "<DOI>10.1/x</DOI><KOR_KEYW>Glucose</KOR_KEYW><ORTE_YN>Y</ORTE_YN></item></items></body></response>").encode()
    k = kci_search.run([("A", "glucose")], 5, fetch=lambda term: xml)
    assert k["queries"] == 1 and k["failed"] == 0 and k["axes"]["A"][0]["hits"][0]["doi"] == "10.1/x"
    assert "KCI axis A" in kci_search.render(k) and "title search" in kci_search.render(k)
    bad = kci_search.run([("A", "x")], 5, fetch=lambda term: b"<response><header><resultCode>30</resultCode>"
                         b"<resultMsg>KEY NOT REGISTERED</resultMsg></header></response>")
    assert bad["failed"] == 1 and "FAILED" in kci_search.render(bad)
    assert kci_search.render({"blind": True, "axes": {}}).startswith("## KCI") and "BLIND" in kci_search.render({"blind": True, "axes": {}})
    print("self-test OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--axis", action="append", default=[], help="LABEL=query (repeatable)")
    ap.add_argument("--target-terms", default="", help="comma list of target words")
    ap.add_argument("--method-labels", default="B", help="comma list of axis labels that must stay target-free")
    ap.add_argument("--from-year", type=int)
    ap.add_argument("-n", type=int, default=8)
    ap.add_argument("--kci", action="append", default=[], metavar="LABEL=term",
                    help="Korean-journal title search (KCI, needs KCI_API_KEY); repeatable, term in Korean or English")
    ap.add_argument("--mailto")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        _self_test()
        return 0
    try:
        axes = [parse_axis(s) for s in a.axis]
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if not axes:
        print("need at least one --axis", file=sys.stderr)
        return 1
    terms = [t.strip() for t in a.target_terms.split(",") if t.strip()]
    labels = {t.strip() for t in a.method_labels.split(",") if t.strip()}
    rep = run(axes, terms, labels, a.from_year, max(1, min(a.n, 50)), a.mailto)
    if a.kci:
        try:
            kci_axes = [parse_axis(x) for x in a.kci]
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        rep["kci"] = kci_search.run(kci_axes, max(1, min(a.n, 50)))
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print(render(rep) + ("\n" + kci_search.render(rep["kci"]) if a.kci else ""))
    return 2 if rep["failed"] == rep["queries"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
