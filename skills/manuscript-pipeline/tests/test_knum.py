"""knum.py: spoken Korean numerals and ASCII numbers to values, with false-positive guards."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import knum  # noqa: E402


def vu(text):
    return [(n.value, n.unit) for n in knum.find_numbers(text)]


@pytest.mark.parametrize("text,expected", [
    ("수율 칠십팔 퍼센트", [(78, "%")]),
    ("십이 점 오 밀리몰", [(12.5, "mM")]),
    ("삼만 오천 그램", [(35000, "g")]),
    ("이 영 이 육 그램", [(2026, "g")]),
    ("삼십칠 도에서", [(37, "degC")]),
    ("한 시간 두 번 다섯 개", [(1, "h"), (2, "times"), (5, "count")]),
    ("세 배 희석", [(3, "fold")]),
    ("피에이치 칠 점 오입니다", [(7.5, "pH")]),
    ("pH 7.5에서", [(7.5, "pH")]),
    ("삼십에서 사십 퍼센트", [(30, "%"), (40, "%")]),
    ("78% 12.5 mM 37℃ 3시간", [(78, "%"), (12.5, "mM"), (37, "degC"), (3, "h")]),
    ("run 3, 1,000 mg", [(3, None), (1000, "mg")]),
])
def test_numbers_are_found_with_units(text, expected):
    assert vu(text) == expected


@pytest.mark.parametrize("text", [
    "이 결과는 괜찮다", "그건 한 것 같다", "일을 오전에 했다", "프로그램을 짰다",
    "오일 가격이 올랐다", "구배 형태로 본다", "두 번째 시료", "이 분이 말했다", "한국 사람",
])
def test_particles_and_ordinary_words_are_not_numbers(text):
    assert vu(text) == []


def test_surface_and_span_are_exact():
    text = "수율 칠십팔 퍼센트"
    n = knum.find_numbers(text)[0]
    assert text[n.span[0]:n.span[1]] == n.surface == "칠십팔 퍼센트"


def test_hedge_words_mark_approx():
    got = [(n.value, n.unit, n.approx) for n in knum.find_numbers("약 칠십팔 퍼센트")]
    assert got == [(78, "%", True)]
    got = [(n.value, n.unit, n.approx) for n in knum.find_numbers("삼십 도에서")]
    assert got == [(30, "degC", False)]


def test_same_value_and_parse():
    assert knum.same_value(78.0, "78%")
    assert not knum.same_value(12.5, 12)
    assert not knum.same_value(True, 1)
    assert knum.parse_korean("서른다섯") == 35
    assert knum.parse_korean("백이십") == 120


def test_cli_prints_json_and_self_test_passes():
    r = subprocess.run([sys.executable, str(SCRIPTS / "knum.py"), "수율 칠십팔 퍼센트"],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and '"value": 78' in r.stdout
    r = subprocess.run([sys.executable, str(SCRIPTS / "knum.py"), "--self-test"],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "FAIL" not in r.stdout
