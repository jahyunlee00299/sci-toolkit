import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import knum
import restructure_ledger as rl

RL = str(SCRIPTS / "restructure_ledger.py")
SRC = "Tomorrow at 3 we meet about the assay. um uh that thing. Run the lactate dehydrogenase assay at 25 degrees for 12 hours. Write up the results by Friday."


def run(*args):
    p = subprocess.run([sys.executable, "-I", RL, *map(str, args)], capture_output=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def w(self, name, obj):
        p = self.d / name
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False),
                     encoding="utf-8")
        return p


class Coverage(unittest.TestCase):
    def setUp(self):
        self.units = rl.split_units(SRC)

    def test_split_ids(self):
        self.assertEqual([u["id"] for u in self.units], ["S001", "S002", "S003", "S004"])

    def test_full_cover_passes(self):
        led = {"items": [{"id": "I1", "src": ["S001"]}, {"id": "I2", "src": ["S003", "S004"]}],
               "dropped": [{"src": "S002", "why": "filler"}]}
        out = "- meeting at 3\n- LDH assay 25 degrees 12 hours; write-up by Friday"
        self.assertEqual(rl.check(self.units, led, out), [])

    def test_uncovered_and_missing_number(self):
        led = {"items": [{"id": "I1", "src": ["S001", "S003"]}], "dropped": []}
        text = "\n".join(rl.check(self.units, led, "- meeting 3\n- 25 degrees"))
        self.assertIn("uncovered S002", text)
        self.assertIn("uncovered S004", text)
        self.assertIn("number 12 from S003", text)

    def test_drop_needs_reason_and_unknown_id(self):
        led = {"items": [{"id": "I1", "src": ["S999"]}], "dropped": [{"src": "S002"}]}
        text = "\n".join(rl.check(self.units, led, ""))
        self.assertIn("unknown source id S999", text)
        self.assertIn("no reason", text)


class PrefixedSplit(Base):
    def test_prefix_ids_and_default_unchanged(self):
        src = self.w("a.txt", "The yield was fine. Repeat it next week.")
        rc, out = run("split", src, "--prefix", "T01")
        units = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual([u["id"] for u in units], ["T01.S001", "T01.S002"])
        self.assertEqual(units[0]["turn"], "T01")
        rc, out = run("split", src)
        self.assertEqual([u["id"] for u in json.loads(out)], ["S001", "S002"])
        self.assertNotIn("turn", json.loads(out)[0])

    def test_bad_prefix_is_blind(self):
        src = self.w("a.txt", "One.")
        self.assertEqual(run("split", src, "--prefix", "T 1")[0], 2)


class MultiTurnCheck(Base):
    def test_units_json_check(self):
        u1 = rl.split_units("Meeting at 3.", "T01")
        u2 = rl.split_units("Incubate the sample at 25 degrees.", "T02")
        units = self.w("units.json", u1 + u2)
        led = self.w("l.json", {"items": [{"id": "I1", "src": ["T01.S001"]},
                                          {"id": "I2", "src": ["T02.S001"]}], "dropped": []})
        out = self.w("o.md", "- meeting at 3\n- sample at 25 degrees")
        self.assertEqual(run("check", "--units", units, led, out)[0], 0)
        out2 = self.w("o2.md", "- meeting at 3\n- sample")
        rc, text = run("check", "--units", units, led, out2)
        self.assertEqual(rc, 1)
        self.assertIn("number 25 from T02.S001", text)

    def test_unprefixed_id_in_multiturn_ledger_fails(self):
        units = self.w("units.json", rl.split_units("a 3.", "T01"))
        led = self.w("l.json", {"items": [{"id": "I1", "src": ["S001"]}]})
        out = self.w("o.md", "3")
        rc, text = run("check", "--units", units, led, out)
        self.assertEqual(rc, 1)
        self.assertIn("unknown source id S001", text)


class CheckFacts(Base):
    UNITS = [{"id": "T01.S003", "turn": "T01", "text": "활성 칠십팔 퍼센트 나왔다"}]

    def test_spoken_numeral_must_be_recorded(self):
        units = self.w("u.json", self.UNITS)
        bare = self.w("l1.json", {"items": [{"id": "I1", "src": ["T01.S003"]}]})
        rc, text = run("check-facts", units, bare)
        self.assertEqual(rc, 1)
        self.assertIn("78", text)
        self.assertIn("T01.S003", text)
        good = self.w("l2.json", {"items": [{"id": "I1", "src": ["T01.S003"], "numbers": [
            {"nid": "N1", "said": "칠십팔 퍼센트", "value": 78, "unit": "%"}]}]})
        self.assertEqual(run("check-facts", units, good)[0], 0)

    def test_number_must_sit_on_item_citing_that_unit(self):
        units = self.w("u.json", self.UNITS + [{"id": "T01.S004", "text": "other remark"}])
        elsewhere = self.w("l.json", {"items": [
            {"id": "I1", "src": ["T01.S003"]},
            {"id": "I2", "src": ["T01.S004"], "numbers": [{"nid": "N1", "value": 78}]}]})
        rc, text = run("check-facts", units, elsewhere)
        self.assertEqual(rc, 1)
        self.assertIn("T01.S003", text)

    def test_dropped_unit_and_duplicate_values(self):
        units = self.w("u.json", [{"id": "S001", "text": "30도에서 삼십 분, 그리고 pH 7.5"},
                                  {"id": "S002", "text": "um uh 5번"}])
        drop = [{"src": "S002", "why": "filler"}]
        one = self.w("l.json", {"items": [{"id": "I1", "src": ["S001"], "numbers": [
            {"value": 30}, {"value": 7.5}]}], "dropped": drop})
        rc, text = run("check-facts", units, one)
        self.assertEqual(rc, 1)  # two 30s need two records
        self.assertIn("number 30", text)
        two = self.w("l2.json", {"items": [{"id": "I1", "src": ["S001"], "numbers": [
            {"value": 30}, {"value": "30"}, {"value": 7.5}]}], "dropped": drop})
        self.assertEqual(run("check-facts", units, two)[0], 0)


class Knum(unittest.TestCase):
    def vua(self, t):
        return [(n.value, n.unit, n.approx) for n in knum.find_numbers(t)]

    def test_counter_attached_only(self):
        found = knum.find_numbers("이 결과는 한 번 더 봐야 해")
        self.assertEqual([(n.value, n.unit, n.surface) for n in found], [(1, "times", "한 번")])
        self.assertEqual(knum.find_numbers("이 결과는 한 것 같고 일을 오전에 했다"), [])

    def test_hedges_and_particles(self):
        self.assertEqual(self.vua("6시간엔 육십 정도"), [(6, "h", False), (60, None, True)])
        self.assertEqual(self.vua("약 칠십팔 퍼센트"), [(78, "%", True)])
        self.assertEqual(self.vua("삼십 도에서"), [(30, "degC", False)])
        self.assertEqual(self.vua("약 12.5 mM"), [(12.5, "mM", True)])
        for t in ("한 정도", "오 정도", "공사 정도", "이 시간", "이 주", "한 것"):
            self.assertEqual(self.vua(t), [], t)

    def test_values(self):
        self.assertEqual(self.vua("십이 점 오 밀리몰"), [(12.5, "mM", False)])
        self.assertEqual(self.vua("삼만 오천 그램"), [(35000, "g", False)])
        self.assertTrue(knum.same_value(78.0, "78%"))
        self.assertFalse(knum.same_value(12.5, 12))

    def test_self_test_passes(self):
        p = subprocess.run([sys.executable, "-I", str(SCRIPTS / "knum.py"), "--self-test"],
                           capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertGreaterEqual(p.stdout.count("PASS"), 15)


class Blind(Base):
    def test_missing_and_unreadable_inputs_exit_2(self):
        src = self.w("s.txt", "One 3.")
        led = self.w("l.json", {"items": [], "dropped": []})
        out = self.w("o.md", "x")
        self.assertEqual(run("check", self.d / "nope.txt", led, out)[0], 2)
        self.assertEqual(run("check", src, self.d / "nope.json", out)[0], 2)
        self.assertEqual(run("check", src, led, self.d / "nope.md")[0], 2)
        self.assertEqual(run("check", src, self.w("bad.json", "{oops"), out)[0], 2)
        self.assertEqual(run("check-facts", self.d / "nope.json", led)[0], 2)
        self.assertEqual(run("check-facts", self.w("u.json", []), led)[0], 2)
        self.assertEqual(run("split", self.d / "nope.txt")[0], 2)


if __name__ == "__main__":
    unittest.main()
