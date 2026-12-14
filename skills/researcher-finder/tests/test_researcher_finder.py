"""Offline tests for researcher_finder (no network)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import providers as prov  # noqa: E402
import researcher_finder as rf  # noqa: E402

CARD_HTML = """
<div class="card"><span class="faculty-name-ko">이도윤</span><span class="faculty-name-eng">Do-Yun Lee</span>
<ul><li class="desc-input-email">dylee1@example.com</li><li>구조생물학</li></ul></div>
<div class="card"><span class="faculty-name-ko">최하준</span>
<ul><li class="desc-input-email">hjchoi@example.com</li></ul></div>
<p>문의 <a href="mailto:office@example.com">office@example.com</a></p>
"""
TITLE_CARD = """<ul><li><strong>조교수</strong> <a href="/p/1">한서연</a> <span>syhan@example.org</span></li>
<li><a href="/p/2">강태호</a> <span>thkang@example.org</span> 교수</li></ul>"""


class Romanize(unittest.TestCase):
    def test_surname_and_given(self):
        v = rf.romanize_variants("오지안")
        self.assertIn("Ji An Oh", v)
        self.assertIn("Jian Oh", v)
        self.assertIn("Ji-An Oh", v)

    def test_two_syllable_surname(self):
        self.assertTrue(any(x.endswith("Hwangbo") for x in rf.romanize_variants("황보지안")))

    def test_name_forms_either_order(self):
        f = rf._name_forms("한서연")
        self.assertIn("seoyeonhan", f)
        self.assertIn("hanseoyeon", f)


class Matching(unittest.TestCase):
    def test_email_consistent(self):
        self.assertTrue(rf._email_consistent("jaoh@example.org", "Ji-An Oh"))
        self.assertFalse(rf._email_consistent("jaoh@example.org", "Eun Jin Cho"))

    def test_wrong_person_rejected(self):  # fuzzy hit seen live: 한서연 vs 'Seo Yeon Moon'
        self.assertNotIn(rf._letters("Seo Yeon Moon"), rf._name_forms("한서연"))


class Faculty(unittest.TestCase):
    def test_cards_one_per_email(self):
        got = rf.parse_faculty(CARD_HTML, "https://x.ac.kr/")
        self.assertEqual([p["name"] for p in got], ["이도윤", "최하준"])

    def test_title_is_not_a_name(self):
        got = rf.parse_faculty(TITLE_CARD, "https://x.ac.kr/")
        self.assertEqual({p["name"] for p in got}, {"한서연", "강태호"})


class _Resp:
    def __init__(self, results=None, text=""):
        self._r = results
        self.text = text
        self.status_code = 200

    def json(self):
        return {"results": self._r}


def _author(aid, name, aff_ids, alts=()):
    return {"id": f"https://openalex.org/{aid}", "display_name": name, "display_name_alternatives": list(alts),
            "works_count": 10, "summary_stats": {"h_index": 3}, "orcid": None,
            "last_known_institutions": [],
            "affiliations": [{"institution": {"id": f"https://openalex.org/{i}", "display_name": f"Inst {i}"}}
                             for i in aff_ids]}


CATHOLIC = {"id": "I1", "name": "Catholic University of Korea", "family_ids": ["I1", "I2"],
            "names": ["Catholic University of Korea", "가톨릭대학교", "Catholic University of Korea - St. Mary's Hospital"]}


class OpenAlexMatching(unittest.TestCase):
    """Name AND affiliation are judged separately (mocked OpenAlex, no network)."""

    def setUp(self):
        self._orig = rf._get

    def tearDown(self):
        rf._get = self._orig

    def _fake(self, confirmed, other):
        def fake(url, params=None, **kw):
            return _Resp(confirmed if "affiliations.institution.id" in params["filter"] else other)
        rf._get = fake

    def _run(self, name, **kw):
        got, tried = rf.search_authors_ko(name, CATHOLIC, sources=("openalex",), **kw)
        return got

    def test_confirmed_exact(self):
        self._fake([_author("A1", "Seo Yeon Han", ["I2"])], [])
        got = self._run("한서연", email="syhan@example.org")
        self.assertEqual((got[0]["name_match"], got[0]["affiliation"]), ("exact", "confirmed"))

    def test_namesake_flagged_other(self):
        self._fake([], [_author("A9", "Ji-An Oh", ["I77"])])
        got = self._run("오지안", email="jaoh@example.org")
        self.assertEqual((got[0]["name_match"], got[0]["affiliation"]), ("exact", "other"))

    def test_wrong_person_dropped(self):
        self._fake([_author("A5", "Seo Yeon Moon", ["I1"])], [])
        self.assertEqual(self._run("한서연"), [])

    def test_page_english_name_is_an_exact_form(self):
        self._fake([_author("A3", "Do Yun Lee", ["I1"])], [])
        self.assertEqual(self._run("이도윤", name_en="Do Yun Lee")[0]["name_match"], "exact")

    def test_alternative_names_count(self):
        self._fake([_author("A4", "D. Y. Lee", ["I1"], alts=["Do-Yun Lee"])], [])
        self.assertEqual(self._run("이도윤", name_en="Do-Yun Lee")[0]["affiliation"], "confirmed")


class Judge(unittest.TestCase):
    def _c(self, **kw):
        base = {"source": "orcid", "id": "0000-0001", "name": "Tae Ho Kang", "names": ["Tae Ho Kang"], "orcid": None,
                "institutions": [], "emails": [], "aff_ids": []}
        return dict(base, **kw)

    def test_email_hit_confirms_affiliation_even_with_empty_profile(self):
        j = rf._judge(self._c(email_match=True), rf._name_forms("강태호"), "thkang@example.org", CATHOLIC)
        self.assertEqual((j["name_match"], j["evidence"], j["affiliation"]), ("exact", "email", "confirmed"))

    def test_affiliation_by_korean_or_english_string(self):
        for aff in ("The Catholic University of Korea", "가톨릭대학교 의과대학"):
            j = rf._judge(self._c(institutions=[aff]), rf._name_forms("강태호"), "", CATHOLIC)
            self.assertEqual(j["affiliation"], "confirmed", aff)

    def test_lookalike_university_is_not_the_same(self):  # 대구가톨릭대학교 / Daegu Catholic University
        for aff in ("대구가톨릭대학교", "Daegu Catholic University", "Suwon Catholic University", "가톨릭관동대학교"):
            j = rf._judge(self._c(institutions=[aff]), rf._name_forms("강태호"), "", CATHOLIC)
            self.assertEqual(j["affiliation"], "other", aff)

    def test_hangul_registry_name_is_exact(self):
        j = rf._judge(self._c(source="kci_api", name="강태호", names=["강태호"], institutions=["가톨릭대학교"]),
                      rf._name_forms("강태호"), "", CATHOLIC, ko_name="강태호")
        self.assertEqual((j["name_match"], j["evidence"], j["affiliation"]), ("exact", "hangul-name", "confirmed"))

    def test_other_university_is_other(self):
        j = rf._judge(self._c(institutions=["Seoul National University"]), rf._name_forms("강태호"), "", CATHOLIC)
        self.assertEqual(j["affiliation"], "other")

    def test_unrelated_name_dropped(self):
        self.assertIsNone(rf._judge(self._c(name="Eun Jin Cho", names=["Eun Jin Cho"]),
                                    rf._name_forms("오지안"), "", CATHOLIC))


KCI_XML = """<response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE</resultMsg></header>
<body><totalCount>2</totalCount><items>
<item><CRET_ID>CRT001</CRET_ID><KRI_ID>111</KRI_ID><CRET_KOR_NM>한서연</CRET_KOR_NM><CRET_ENG_NM>Seo Yeon Han</CRET_ENG_NM>
<BELO_INSI_NM>가톨릭대학교</BELO_INSI_NM><ORCID>0000-0002-1825-0097</ORCID></item>
<item><CRET_ID>CRT002</CRET_ID><CRET_KOR_NM>한서연</CRET_KOR_NM><BELO_INSI_NM>충북대학교</BELO_INSI_NM></item>
</items></body></response>"""


class _XmlResp:
    def __init__(self, text):
        self.content = text.encode("utf-8")
        self.text = text


class KciApi(unittest.TestCase):
    def test_parse_official_spec_fields(self):
        orig = prov.http_json
        prov.http_json = lambda *a, **k: _XmlResp(KCI_XML)
        try:
            got = prov.kci_api_authors("한서연", "KEY%2Fx")
        finally:
            prov.http_json = orig
        self.assertEqual([g["id"] for g in got], ["CRT001", "CRT002"])
        self.assertEqual(got[0]["institutions"], ["가톨릭대학교"])
        self.assertEqual(got[0]["orcid"], "https://orcid.org/0000-0002-1825-0097")
        self.assertEqual(got[0]["kri_id"], "111")

    def test_error_code_raises(self):
        orig = prov.http_json
        prov.http_json = lambda *a, **k: _XmlResp("<response><header><resultCode>30</resultCode>"
                                                  "<resultMsg>SERVICE KEY IS NOT REGISTERED</resultMsg></header></response>")
        try:
            with self.assertRaises(RuntimeError):
                prov.kci_api_authors("한서연", "k")
        finally:
            prov.http_json = orig


class Chain(unittest.TestCase):
    def test_falls_through_rate_limit_and_records_it(self):
        def boom():
            raise rf.RateLimited("budget gone")
        name, res, tried = rf._chain([("a", boom), ("b", lambda: []), ("c", lambda: [1])])
        self.assertEqual((name, res), ("c", [1]))
        self.assertIn("error", tried[0])
        self.assertEqual(tried[1]["results"], 0)

    def test_all_fail_returns_none_not_exception(self):
        def boom():
            raise RuntimeError("x")
        self.assertEqual(rf._chain([("a", boom)])[0], None)

    def test_hangul_filter_drops_fuzzy_people(self):
        cands = [{"names": ["Min Young Park"]}, {"names": ["Seo Yeon Han"]}]
        self.assertEqual(len(rf._hangul_filter("한서연", cands)), 1)


class Institution(unittest.TestCase):
    def test_openalex_family_by_domain(self):
        orig = rf._get
        try:
            def fake(url, params=None, **kw):
                return _Resp([{"id": "https://openalex.org/I1", "display_name": "Catholic University of Korea",
                               "homepage_url": "https://www.catholic.ac.kr/"},
                              {"id": "https://openalex.org/I2",
                               "display_name": "Catholic University of Korea Seoul St. Mary's Hospital",
                               "homepage_url": "https://www.cmcseoul.or.kr"},
                              {"id": "https://openalex.org/I3", "display_name": "Catholic Kwandong University",
                               "homepage_url": "https://www.cku.ac.kr"}])
            rf._get = fake
            inst = rf._resolve_institution_openalex("", "https://biotech.catholic.ac.kr/biotech/faculty/faculty.do")
        finally:
            rf._get = orig
        self.assertEqual(inst["id"], "I1")
        self.assertEqual(inst["family_ids"], ["I1", "I2"])  # hospital joins, Kwandong does not


KCI_HTML = """
<ul><li class="item"><a class="subject" onclick="fnArtiDetail('ART001')">첫 논문</a>
 <ul><li><a href="/kciportal/po/citationindex/poCretDetail.kci?citationBean.cretId=CRT111&citationBean.artiId=ART001">한서연</a></li>
 <li><a href="/kciportal/po/citationindex/poCretDetail.kci?citationBean.cretId=CRT222&citationBean.artiId=ART001">윤지후</a></li></ul> 2023.12</li>
<li class="item"><a class="subject" onclick="fnArtiDetail('ART002')">둘째 논문</a>
 <ul><li><a href="/kciportal/po/citationindex/poCretDetail.kci?citationBean.cretId=CRT999&citationBean.artiId=ART002">한서연</a></li></ul> 2015.01</li></ul>
"""


class Kci(unittest.TestCase):
    def test_articles_keep_their_own_authors_and_namesakes_split(self):
        orig = prov.http_json
        prov.http_json = lambda *a, **k: _Resp(text=KCI_HTML)
        try:
            args = type("A", (), {"name": "한서연", "rows": 10})()
            res = rf.cmd_kci(args)["results"]
        finally:
            prov.http_json = orig
        self.assertEqual({e["kci_person"] for e in res}, {"CRT111", "CRT999"})  # same name, two people
        for e in res:
            self.assertEqual(e["n_articles"], 1)  # no cross-attribution between articles
        self.assertEqual(next(e for e in res if e["kci_person"] == "CRT111")["articles"][0]["coauthors"], ["윤지후"])


class Misc(unittest.TestCase):
    def test_scholar_url_name_only(self):
        u = rf.scholar_urls("Jane Q. Author", "Seoul National University")["profile_search"]
        self.assertNotIn("Seoul", u)

    def test_pdf_candidates_repository_first(self):
        w = {"locations": [
            {"is_oa": True, "pdf_url": "https://pub/a.pdf", "source": {"type": "journal"}},
            {"is_oa": True, "pdf_url": "https://repo/a.pdf", "source": {"type": "repository"}}]}
        self.assertEqual(rf._pdf_candidates(w)[0], "https://repo/a.pdf")

    def test_department_label_is_not_a_name(self):
        self.assertFalse(rf._is_name("생명공학"))
        self.assertTrue(rf._is_name("강태호"))


if __name__ == "__main__":
    unittest.main()
