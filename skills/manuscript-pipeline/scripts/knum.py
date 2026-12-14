#!/usr/bin/env python3
"""Normalise spoken Korean numerals (and ASCII numbers) to values.

A numeral is reported ONLY when it is attached to a unit or counter word, so that
particles and ordinary words ("이 결과", "한 것", "일을", "오전", "프로그램") are
never read as numbers.  An ASCII number is always reported, with its unit when one
follows.

    find_numbers(text) -> [Num(value, unit, span, surface), ...]   (sorted by span)

    value    float for a plain number; the surface string for a composite such as
             "10:30" or "3/4" (not a single magnitude)
    unit     canonical unit ("%", "mM", "h", "min", "degC", "fold", "times", "pH", ...)
             or None when an ASCII number carries no unit
    span     (start, end) character offsets into the text
    surface  exact source text of the match

Coverage
    Sino-Korean  영 공 일 이 삼 사 오 육 칠 팔 구 십 백 천 만 억, "점" decimals
                 ("십이 점 오" = 12.5), digit-by-digit strings ("이 영 이 육" = 2026)
    Native       한/두/세/네/다섯 ... 열두 스물한 ..., only before 번 개 배 시간 시
                 달 주 개월
    pH           "pH 7.5", "피에이치 칠 점 오"
    Ranges       "삼십에서 사십 퍼센트": the bare first end inherits the unit

Deliberate misses (documented, tested):
    - "이" or "일" alone (also the demonstrative "this" and the noun "work") counts only
      before a measure unit (퍼센트, 그램, 리터, ...), never before 시간 분 주 일 번 ...
    - a one-syllable numeral joined to an ambiguous unit ("오일", "구배", "사도") is
      not read; with a space ("오 일") it is.
    - ordinals ("두 번째") and "반" (half) are not read; hedged numerals ("약", "정도", "쯤") are read as approx.

Usage:
    knum.py "수율 칠십팔 퍼센트"      print the numbers found, as JSON
    knum.py --self-test

Exit codes: 0 ok / all assertions pass; 1 a self-test assertion failed.
"""
from __future__ import annotations

import json
import re
import sys
from typing import NamedTuple


class Num(NamedTuple):
    value: float | str
    unit: str | None
    span: tuple
    surface: str
    approx: bool = False  # a hedge word accompanies it: "약 칠십팔 퍼센트", "육십 정도"


# --- vocabulary -------------------------------------------------------------

_DIG = {"영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6,
        "칠": 7, "팔": 8, "구": 9}
_MUL = {"십": 10, "백": 100, "천": 1000}
_BIG = {"만": 10 ** 4, "억": 10 ** 8}
_SINO_CH = "영공일이삼사오육칠팔구십백천만억"
_DIG_CH = "영공일이삼사오육칠팔구"

_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50,
         "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_ONES = {"하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4,
         "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}

# canonical unit -> (surface forms, strong?)  strong = measure unit that cannot be
# confused with a particle or a noun, so even "이"/"일" and joined forms are read.
_SINO_UNITS = {
    "%": (("퍼센트", "프로"), True),
    "nM": (("나노몰",), True), "uM": (("마이크로몰",), True),
    "mM": (("밀리몰",), True), "M": (("몰",), True),
    "kg": (("킬로그램",), True), "mg": (("밀리그램",), True),
    "ug": (("마이크로그램",), True), "g": (("그램",), True),
    "mL": (("밀리리터",), True), "uL": (("마이크로리터",), True),
    "L": (("리터",), True),
    "mm": (("밀리미터",), True), "cm": (("센티미터",), True),
    "nm": (("나노미터",), True), "m": (("미터",), True),
    "degC": (("도씨",), True), "rpm": (("알피엠",), True),
    "week": (("주일",), True),
    "h": (("시간",), False), "min": (("분",), False), "s": (("초",), False),
    "day": (("일",), False), "week_": (("주",), False), "month": (("개월",), False),
    "oclock": (("시",), False), "fold": (("배",), False),
    "times": (("번", "회"), False), "count": (("개",), False),
    "degC_": (("도",), False),
}
_NATIVE_UNITS = {"times": ("번",), "count": ("개",), "fold": ("배",), "h": ("시간",),
                 "oclock": ("시",), "month": ("달", "개월"), "week": ("주",)}

_PARTICLES = ("으로|에서|이라고|입니다|이에요|예요|이었|이고|이며|이다|이나|이랑|부터|"
              "까지|마다|동안|정도|처럼|보다|께서|에는|에도|라고|였|엔|일|씩|쯤|이|가|을|를|은|"
              "는|에|의|로|만|도|과|와|랑")
_PH_PARTICLES = "입니다|이다|이에요|예요|에서|으로|까지|부터|정도|로|를|을|은|는|도|에"
_BOUND = rf"(?:(?![가-힣])|(?=(?:{_PARTICLES})))"
_BOUND_RE = re.compile(_BOUND)
_PH_BOUND = rf"(?:(?![가-힣])|(?=(?:{_PH_PARTICLES})))"


def _canon(u: str) -> str:
    return u.rstrip("_")


def _unit_alt(table):
    surf2canon, strong = {}, {}
    for canon, (forms, st) in table.items():
        for f in forms:
            surf2canon[f] = _canon(canon)
            strong[f] = st
    alt = "|".join(sorted(map(re.escape, surf2canon), key=len, reverse=True))
    return alt, surf2canon, strong


_S_ALT, _S_CANON, _S_STRONG = _unit_alt(_SINO_UNITS)
_N_SURF = {}
for _c, _forms in _NATIVE_UNITS.items():
    for _f in _forms:
        _N_SURF[_f] = _c
_N_ALT = "|".join(sorted(map(re.escape, _N_SURF), key=len, reverse=True))

_SINO = rf"[{_SINO_CH}](?:\s?[{_SINO_CH}])*"
_FRAC = rf"\s*점\s*[{_DIG_CH}](?:\s?[{_DIG_CH}])*"
_SINO_NUM = rf"{_SINO}(?:{_FRAC})?"
_NATIVE = (r"(?:열|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔)?"
           r"(?:하나|한|둘|두|셋|세|넷|네|다섯|여섯|일곱|여덟|아홉)?")

_KOR_RE = re.compile(
    rf"(?<![가-힣])(?:"
    rf"(?=[열스서마쉰예일여아한하둘두셋세넷네다])(?P<nat>{_NATIVE})(?P<ngap>\s*)(?P<nunit>{_N_ALT})"
    rf"|(?P<sino>{_SINO_NUM})(?P<sgap>\s*)(?P<sunit>{_S_ALT})"
    rf"){_BOUND}")

_PH_RE = re.compile(
    rf"(?<![A-Za-z가-힣])(?:[pP][hH]|피에이치|피에치)\s*"
    rf"(?:(?P<a>\d+(?:\.\d+)?)|(?P<k>{_SINO_NUM}){_PH_BOUND})")

_ASCII_UNITS = {
    "%": "%", "℃": "degC", "°C": "degC", "°": "degC",
    "mM": "mM", "μM": "uM", "µM": "uM", "uM": "uM", "nM": "nM",
    "mL": "mL", "ml": "mL", "μL": "uL", "µL": "uL", "uL": "uL",
    "mg": "mg", "μg": "ug", "µg": "ug", "ug": "ug", "kg": "kg",
    "kDa": "kDa", "rpm": "rpm", "min": "min", "sec": "s", "hrs": "h", "hr": "h",
    "nm": "nm", "mm": "mm", "cm": "cm", "bp": "bp", "fold": "fold", "-fold": "fold",
    "g": "g", "L": "L", "M": "M", "h": "h",
}
_JOINED_ONLY = {"s": "s", "d": "day", "x": "fold"}
_A_SPACED = "|".join(sorted(map(re.escape, _ASCII_UNITS), key=len, reverse=True))
_A_JOINED = "|".join(map(re.escape, _JOINED_ONLY))
_ASC_RE = re.compile(
    rf"(?P<num>\d+(?:[.,:/]\d+)*)"
    rf"(?:(?P<pct>%)|\s?(?P<au>{_A_SPACED})(?![A-Za-z])|(?P<aj>{_A_JOINED})(?![A-Za-z])"
    rf"|\s?(?P<ku>{_S_ALT}){_BOUND})?")
_ASC_NUM_FIX = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_HEDGE_BEFORE = re.compile(r"(?<![가-힣])(?:약|대략|거의|한)\s*$")
_HEDGE_AFTER = re.compile(r"\s*(?:정도|쯤|가량|언저리|남짓|안팎)")
_BARE_RE = re.compile(rf"(?<![가-힣])(?P<n>{_SINO_NUM})")
_RANGE_BEFORE = re.compile(rf"(?<![가-힣])(?P<n>{_SINO_NUM})\s*(?:에서|부터|내지|~)\s*$")


# --- numeral parsing --------------------------------------------------------

def _int_sino(s: str) -> int:
    total = section = 0
    cur = None
    for ch in s:
        if ch in _DIG:
            cur = _DIG[ch] if cur is None else cur * 10 + _DIG[ch]
        elif ch in _MUL:
            section += (1 if cur is None else cur) * _MUL[ch]
            cur = None
        elif ch in _BIG:
            total += ((section + (cur or 0)) or 1) * _BIG[ch]
            section, cur = 0, None
    return total + section + (cur or 0)


def parse_sino(s: str) -> float:
    """'칠십팔' -> 78, '십이 점 오' -> 12.5, '이 영 이 육' -> 2026."""
    s = re.sub(r"\s+", "", s)
    if "점" in s:
        ip, fp = s.split("점", 1)
        frac = "".join(str(_DIG[c]) for c in fp)
        return float(f"{_int_sino(ip)}.{frac}")
    return _int_sino(s)


def parse_native(s: str) -> int:
    """'열두' -> 12, '스물한' -> 21, '다섯' -> 5."""
    total = 0
    for t in sorted(_TENS, key=len, reverse=True):
        if s.startswith(t):
            total += _TENS[t]
            s = s[len(t):]
            break
    for o in sorted(_ONES, key=len, reverse=True):
        if s == o:
            total += _ONES[o]
            s = ""
            break
    if s:
        raise ValueError(f"not a native numeral: {s!r}")
    return total


def parse_korean(s: str):
    """Value of a bare Korean numeral string (sino or native), for tests and callers."""
    s = s.strip()
    try:
        return parse_native(re.sub(r"\s+", "", s))
    except ValueError:
        return parse_sino(s)


# --- scanning ---------------------------------------------------------------

def _ascii_value(txt: str):
    if _ASC_NUM_FIX.match(txt):
        return float(txt.replace(",", ""))
    if re.fullmatch(r"\d+(?:\.\d+)?", txt):
        return float(txt)
    return txt  # composite: "10:30", "3/4", "1,5"


def _overlaps(span, taken):
    return any(span[0] < e and s < span[1] for s, e in taken)


def _scan_korean(text: str, taken: list) -> list:
    out, pos = [], 0
    while True:
        m = _KOR_RE.search(text, pos)
        if not m:
            return out
        pos = m.start() + 1
        if _overlaps(m.span(), taken):
            continue
        if m.group("nat") is not None and m.group("nat") != "":
            try:
                value = parse_native(m.group("nat"))
            except ValueError:
                continue
            unit = _N_SURF[m.group("nunit")]
        elif m.group("sino"):
            raw = m.group("sino")
            compact = re.sub(r"\s+", "", raw)
            surf_unit = m.group("sunit")
            strong = _S_STRONG[surf_unit]
            if compact in ("이", "일") and not strong:
                continue
            if len(compact) == 1 and m.group("sgap") == "" and not strong:
                continue
            if surf_unit == "시" and "점" in compact:
                continue
            value = parse_sino(raw)
            unit = _S_CANON[surf_unit]
            rng = _RANGE_BEFORE.search(text[: m.start()])
            if rng and re.sub(r"\s+", "", rng.group("n")) not in ("이", "일"):
                a = rng.start("n")
                out.append(Num(parse_sino(rng.group("n")), unit,
                               (a, a + len(rng.group("n"))), rng.group("n")))
        else:
            continue
        out.append(Num(value, unit, m.span(), m.group(0)))
        pos = m.end()


def _scan_ph(text: str) -> list:
    out = []
    for m in _PH_RE.finditer(text):
        v = float(m.group("a")) if m.group("a") else parse_sino(m.group("k"))
        if m.group("k") and not 0 <= v <= 14:
            continue  # "pH 사이" parses as 4,2; a pH is 0-14
        out.append(Num(v, "pH", m.span(), m.group(0)))
    return out


def _scan_ascii(text: str, taken: list) -> list:
    out = []
    for m in _ASC_RE.finditer(text):
        if _overlaps(m.span(), taken):
            continue
        unit = None
        if m.group("pct"):
            unit = "%"
        elif m.group("au"):
            unit = _ASCII_UNITS[m.group("au")]
        elif m.group("aj"):
            unit = _JOINED_ONLY[m.group("aj")]
        elif m.group("ku"):
            unit = _S_CANON[m.group("ku")]
        out.append(Num(_ascii_value(m.group("num")), unit, m.span(), m.group(0)))
    return out


def _hedged(text: str, span) -> bool:
    return bool(_HEDGE_BEFORE.search(text[: span[0]]) or _HEDGE_AFTER.match(text, span[1]))


def _scan_hedged_bare(text: str, taken: list) -> list:
    """A numeral of two or more syllables with a multiplier or 점 and NO unit is read only
    next to a hedge word ("육십 정도", "약 칠십팔", "한 육십"), unit None, approx True.
    Plain digit strings ("사이", "공사") never qualify."""
    out = []
    for m in _BARE_RE.finditer(text):
        raw = m.group("n")
        compact = re.sub(r"\s+", "", raw)
        if len(compact) < 2 or not re.search(r"[십백천만억점]", compact):
            continue
        if _overlaps(m.span(), taken) or not _BOUND_RE.match(text, m.end()):
            continue
        if not _hedged(text, m.span()):
            continue
        out.append(Num(parse_sino(raw), None, m.span(), raw, True))
    return out


def find_numbers(text: str) -> list:
    """Every number in `text`: Korean numerals attached to a unit, pH values, ASCII numbers."""
    found = _scan_ph(text)
    taken = [n.span for n in found]
    kor = _scan_korean(text, taken)
    found += kor
    taken += [n.span for n in kor]
    asc = _scan_ascii(text, taken)
    found += asc
    taken += [n.span for n in asc]
    found = [n._replace(approx=n.approx or _hedged(text, n.span)) for n in found]
    found += _scan_hedged_bare(text, taken)
    found.sort(key=lambda n: n.span)
    return found


def same_value(a, b) -> bool:
    """Equality of two values as returned by find_numbers or read from a ledger."""
    def norm(x):
        if isinstance(x, bool):
            return None
        if isinstance(x, (int, float)):
            return float(x)
        if isinstance(x, str):
            t = x.strip().rstrip("%").replace(",", "") if re.fullmatch(
                r"\s*\d[\d,]*(?:\.\d+)?%?\s*", x) else None
            if t is not None:
                return float(t)
            return re.sub(r"\s+", "", x)
        return None
    na, nb = norm(a), norm(b)
    if na is None or nb is None:
        return False
    if isinstance(na, float) and isinstance(nb, float):
        return abs(na - nb) <= 1e-9 * max(1.0, abs(na), abs(nb))
    return na == nb


# --- self-test --------------------------------------------------------------

def _run_self_test() -> int:
    failed = 0

    def check(name, ok):
        nonlocal failed
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
        failed += 0 if ok else 1

    def vu(text):
        return [(n.value, n.unit) for n in find_numbers(text)]

    check("sino 칠십팔 퍼센트 = 78 %", vu("수율 칠십팔 퍼센트") == [(78, "%")])
    check("decimal 십이 점 오 밀리몰 = 12.5 mM", vu("십이 점 오 밀리몰") == [(12.5, "mM")])
    check("large 삼만 오천 그램 = 35000 g", vu("삼만 오천 그램") == [(35000, "g")])
    check("year-style digits 이 영 이 육 그램 = 2026", vu("이 영 이 육 그램") == [(2026, "g")])
    check("zero 영 점 오 퍼센트 = 0.5", vu("영 점 오 퍼센트") == [(0.5, "%")])
    check("프로 = percent", vu("삼십 프로") == [(30, "%")])
    check("temperature 삼십칠 도 = 37 degC", vu("삼십칠 도에서") == [(37, "degC")])
    check("native 한 시간 / 두 번 / 다섯 개",
          vu("한 시간 두 번 다섯 개") == [(1, "h"), (2, "times"), (5, "count")])
    check("native compound 열두 시간, 스물한 번",
          vu("열두 시간 스물한 번") == [(12, "h"), (21, "times")])
    check("native 세 배 = 3 fold", vu("세 배 희석") == [(3, "fold")])
    check("sino 삼 일 동안 = 3 day, 일 주일 = 1 week",
          vu("삼 일 동안 일 주일") == [(3, "day"), (1, "week")])
    check("pH Korean prefix = 7.5", vu("피에이치 칠 점 오입니다") == [(7.5, "pH")])
    check("pH ASCII prefix = 7.5", vu("pH 7.5에서") == [(7.5, "pH")])
    check("range inherits unit 삼십에서 사십 퍼센트",
          vu("삼십에서 사십 퍼센트") == [(30, "%"), (40, "%")])
    check("삼십일 퍼센트 = 31 (greedy numeral)", vu("삼십일 퍼센트") == [(31, "%")])
    check("삼십 일 = 30 day", vu("삼십 일") == [(30, "day")])
    check("clock 세 시 삼십 분", vu("세 시 삼십 분") == [(3, "oclock"), (30, "min")])
    check("ASCII 78% / 12.5 mM / 37℃ / 3시간",
          vu("78% 12.5 mM 37℃ 3시간") ==
          [(78, "%"), (12.5, "mM"), (37, "degC"), (3, "h")])
    check("ASCII no unit, thousands, composite",
          vu("run 3, 1,000 mg, 10:30") == [(3, None), (1000, "mg"), ("10:30", None)])
    ok_fp = all(vu(t) == [] for t in (
        "이 결과는 괜찮다", "그건 한 것 같다", "일을 오전에 했다", "프로그램을 짰다",
        "이 시간에 육개장을 먹었다", "오일 가격이 올랐다", "구배 형태로 본다",
        "두 번째 시료", "pH 사이에서", "이 분이 말했다", "이 주에 끝낸다", "한국 사람"))
    check("false positives: particles and ordinary words are not numbers", ok_fp)
    check("한 번 더: only the counter-attached numeral",
          vu("이 결과는 한 번 더 봐야 해") == [(1, "times")])
    check("weak 이 before a measure unit is read: 이 그램", vu("이 그램") == [(2, "g")])
    check("surface and span are exact",
          (lambda n: n.surface == "칠십팔 퍼센트" and "수율 칠십팔 퍼센트"[n.span[0]:n.span[1]] == n.surface)
          (find_numbers("수율 칠십팔 퍼센트")[0]))
    def vua(text):
        return [(n.value, n.unit, n.approx) for n in find_numbers(text)]

    check("particle-suffixed unit + hedged bare numeral: 6시간엔 육십 정도",
          vua("6시간엔 육십 정도") == [(6, "h", False), (60, None, True)])
    check("hedge before: 약 칠십팔 퍼센트 = 78 % approx", vua("약 칠십팔 퍼센트") == [(78, "%", True)])
    check("삼십 도에서 = 30 degC, not approx", vua("삼십 도에서") == [(30, "degC", False)])
    check("이 정도면 충분해 -> nothing", vua("이 정도면 충분해") == [])
    check("colloquial 한 육십 나왔어 = 60 approx", vua("한 육십 나왔어") == [(60, None, True)])
    check("hedge after a unit numeral: 삼십 도 정도 / 약 12.5 mM",
          vua("삼십 도 정도") == [(30, "degC", True)] and vua("약 12.5 mM") == [(12.5, "mM", True)])
    check("other hedges: 칠십팔쯤, 오십 가량, 육십 언저리, 대략 삼십",
          [x[0] for x in vua("칠십팔쯤 오십 가량 육십 언저리 대략 삼십")] == [78, 50, 60, 30])
    check("single-syllable or digit-only hedged numerals stay unread",
          all(vua(t) == [] for t in ("한 정도", "오 정도", "그 사이 정도", "공사 정도")))
    check("unit followed by 였/엔 ok, 한 개인적 not read",
          vua("퍼센트였어") == [] and vua("삼십 퍼센트였어") == [(30, "%", False)]
          and vua("한 개인적으로") == [])
    check("same_value: 78.0 == '78%' and 12.5 != 12", same_value(78.0, "78%") and not same_value(12.5, 12))
    check("parse_korean native and sino", parse_korean("서른다섯") == 35 and parse_korean("백이십") == 120)
    print(f"self-test: {'OK' if not failed else str(failed) + ' FAILED'}")
    return 1 if failed else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--self-test" in argv:
        return _run_self_test()
    if not argv:
        print(__doc__)
        return 0
    for text in argv:
        print(json.dumps([n._asdict() for n in find_numbers(text)], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
