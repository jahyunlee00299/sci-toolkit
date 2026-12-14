---
name: researcher-finder
description: "Find researchers (Google Scholar profile + OpenAlex), list their papers with DOI and open-access status, download their OA PDFs, and discover Korean researchers by walking university/department faculty pages (region > university > department). No API key needed: every lookup runs a key-less fallback chain. Use for: find a researcher or professor, an author's paper list, DOIs of a person's papers, download OA papers, Google Scholar profile, Korean researchers, university faculty page."
license: MIT license
metadata:
    axis: Research
---

# Researcher Finder

One entry point: **who is this researcher -> what did they publish (DOI) -> get the OA PDFs**,
plus **who works on X in Korea** by walking university sites.

Script: `scripts/researcher_finder.py` (run with `python -I`; needs `requests` and `beautifulsoup4`).
Output is JSON; `-o file.json` writes UTF-8.

## Fallback chain (no API key needed)

Every command tries providers in order, returns the first non-empty answer, and prints
`provider` plus `tried` (which sources failed and why), so a silent fallback is never hidden.

| Need | Chain | Notes |
| --- | --- | --- |
| `author` (find a person) | OpenAlex -> ORCID -> Semantic Scholar | `--source orcid` etc. forces one. Hangul queries are romanized and every hit is name-checked |
| `works <id>` | id decides: `A...` OpenAlex, `0000-...` ORCID (+OA lookup), `S2:<id>` Semantic Scholar | OpenAlex down -> rerun with the ORCID / S2 id shown by `author` |
| `download` | OpenAlex row -> Semantic Scholar row; PDF: repository copy -> Europe PMC -> arXiv -> publisher | `%PDF` check; OpenAlex DOI mismatch is skipped |
| `faculty --match` | KCI author registry -> ORCID (e-mail first) -> OpenAlex -> Semantic Scholar (`--providers` to reorder) | stops at the first exact + confirmed hit; `kci` is skipped (noted in `tried`) when `KCI_API_KEY` is absent |
| `kr-univ` | OpenAlex -> ROR | ROR also returns Korean names |
| `kci "<Hangul name>"` | KCI portal search (key-less) | Korean-journal articles grouped by KCI person id |
| Institution name / domain | OpenAlex + ROR | ROR adds Hangul and English name variants and affiliated units |
| Google Scholar profile | browser automation only | scripts get a captcha |
| Subscription (non-OA) PDFs | not here | use your library's proxy or interlibrary loan |

OpenAlex without a key shares a small per-IP daily budget; repeated testing can exhaust it
(HTTP 429). That is why it is only one link of the chain, not a hard dependency. An optional free
key in the environment variable `OPENALEX_API_KEY` is used automatically if present. The optional
`KCI_API_KEY` (or `DATA_GO_KR_KEY`) is a free data.go.kr service key with the KCI paper-info
service approved; it enables the KCI author registry in the `faculty` chain.

### Korean databases (endpoints unverified unless noted)

| Source | Status |
| --- | --- |
| KCI portal HTML search | works key-less; affiliation not exposed (JS page); check the site's terms before bulk use, one request per call |
| **KCI Open API `openApiM330List?certNm=<name>`** (data.go.kr dataset 15085348, developer account auto-approved, 5,000 calls/day) | built and live-verified: Korean researcher registry with Hangul + English name, Korean affiliation, ORCID, KRI id. Key = `KCI_API_KEY`. Official spec: the technical document on the dataset page |
| KISTI ScienceON `target=RESEARCHER` | free key but MAC + IP registration per PC; not built |
| KRI, NTIS researcher info | login/2FA or institution-only: not usable |
| RISS, DBpia, KISS, NANET | scrapers only, not evaluated |

## Workflow A - one researcher

```bash
S=path/to/researcher-finder/scripts/researcher_finder.py
python -I $S author "Jane Q. Author" --institution "Example University"   # -> openalex_id A...
python -I $S works A5xxxxxxxxx --limit 25 --sort cited          # DOI, year, oa_status, pdf_url
python -I $S download A5xxxxxxxxx --limit 5 --out ./author_pdfs
python -I $S download --dois 10.1371/journal.pone.0185542 10.48550/arXiv.1706.03762   # explicit DOI list
```

Topic discovery (top-cited authors on a topic): `author --topic "lactate dehydrogenase" --korea`.

### Google Scholar profile via browser automation
1. Open your own browser tab (close it when done).
2. Navigate to `https://scholar.google.com/citations?view_op=search_authors&mauthors=<NAME>&hl=en`
   (URLs are in each `author` result under `scholar`).
3. Read the page text: cards show name, affiliation, verified e-mail domain, Cited by, interests.
4. **Name only in `mauthors`.** Adding the affiliation to the query returned zero profiles; pick the
   right card by its affiliation line instead.
5. Open `.../citations?user=<ID>&hl=en&sortby=pubdate` for the paper list. Scholar gives titles,
   not DOIs: resolve DOIs through `works`.
6. Never loop Scholar requests; one profile at a time. A captcha means stop and hand it to a human.

## Workflow B - Korean researchers (region > university > department)

The Study-in-Korea portal narrows in the order **region -> school type -> degree -> department**.
Same order here, with the university's own homepage as the last hop:

```bash
python -I $S kr-univ --region 대구 --limit 10            # universities + homepage_url + OpenAlex id
# open the homepage, find the department faculty page (Faculty / members), then:
python -I $S faculty <faculty-page-url> --institution "Example National University" --match
```

`faculty` extracts one record per distinct e-mail (name, English name if the page shows one,
e-mail, profile links, `is_professor`). `--institution` takes a Korean or English university name;
omitted, it is inferred from the page's domain (`dept.catholic.ac.kr` -> Catholic University of
Korea). The institution resolves to a family: the university plus affiliated units whose name
starts with it (teaching hospitals).

`--match` links each person to OpenAlex and reports **two independent checks**, because a
right name at the wrong university is a different person:

| field | value | meaning |
| --- | --- | --- |
| `name_match` | `exact` | the e-mail printed on the page is registered on the profile (`evidence: email`, strongest), the Hangul name equals the KCI registry name (`evidence: hangul-name`), or letters equal a romanization of the Hangul name (e.g. the Hangul name of Min-Su Kim -> Min Su Kim / Minsu Kim; surname Jung -> Jung/Chung/Jeong) or the English name on the page (`evidence: name`) |
| | `maybe` | fuzzy hit consistent with the e-mail local part (mskim -> M. S. Kim) |
| | (dropped) | anything else - raw fuzzy OpenAlex hits were wrong people in testing |
| `affiliation` | `confirmed` | the e-mail matched, or the university / an affiliated unit appears in the profile's affiliations (ids for OpenAlex, Hangul + English name strings for ORCID/S2) |
| | `other` | same name, different institution: a namesake until proven otherwise |

Trust `exact` + `confirmed`. Anything else needs a human look (lab page, ORCID, a shared paper).

Affiliation text is compared by PREFIX only: a faculty of University X belongs to University X,
but "Daegu University X" does not (a substring rule got this wrong). The same Hangul name under
several KCI ids is normal (namesakes and duplicate registrations): trust `affiliation`, not the count.

Known limits: names whose conventional spelling is not predictable (e.g. Hyung-Kwon vs
Hyeonggwon) can miss; check the e-mail-based `maybe` list, then search by hand. Pages that load
the faculty list by JavaScript need the page text read in a real browser first, then the HTML or
e-mails pasted in. Sites with broken certificates are retried with `verify=False` (read-only GET,
no credentials).

## Download behavior

- Publisher hosts (OUP, Wiley, Cell, Elsevier) answer scripts with HTTP 403 even for "OA" papers.
  The script therefore tries **repository copies -> Europe PMC (PMCID from OpenAlex or by DOI) ->
  publisher PDF -> doi.org**, and accepts a file only if it starts with `%PDF`.
- `status` is `ok`, `exists`, `not OA`, `OA but PDF unreachable` (with `tried`), or `DOI mismatch`.
  For "unreachable" OA papers open `landing_url` in a real browser (it passes the 403). Report the
  count honestly: a DOI list is not a PDF count.
- A DOI that OpenAlex resolves to a *different* DOI is skipped (`DOI mismatch`), never downloaded.
- Downloaded PDFs go to `--out`; file them into your reference library afterwards.

## Rules

- Names of private individuals found on faculty pages stay in the working session; do not compile
  them into a shared or public file (no cross-source personal dossiers).
- Contacting a researcher is a mail-draft task done by a person; never send from here.
- A paper count or h-index that enters a manuscript or report must be re-verified at the OpenAlex
  record (`works_count` merges profiles; `merged_profile_suspect: true` means several people share
  the profile).

## Tests

`python -I -m pytest -q skills/researcher-finder` (offline: romanization, name matching, faculty
parsing, mocked affiliation matching, provider chain). Live smoke: the commands in Workflow A/B.

## Related skills

`research-search` (generic paper search routing), `openalex-database` (raw API reference),
`web-scraping` (general crawling and academic fetching), `pubmed-database`, `novelty-check`
(KCI title search for Korean-journal prior art; same `KCI_API_KEY`).
