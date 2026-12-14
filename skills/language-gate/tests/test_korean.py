# lang-gate: skip-file  (test data carries seeded errors on purpose)
"""Korean rule table and jongseong-aware rules: one seeded and one clean case per class."""
import pytest

from langgate import INFO, WARNING, Options, check_text
from langgate.korean import jong

K = Options(checks=("ko",))


def ko(text):
    return [f for f in check_text(text, "md", "", K) if f.category.startswith("ko-")]


SEEDED = [
    # (sentence, wrong token contained in the finding, expected fix or None, certain)
    ("반응이 시작되요.", "되요", "돼요", True),
    ("효소가 비활성화되서 떨어졌다.", "되서", "돼서", True),
    ("피팅은 어제 갱신됬다.", "됬", "됐", True),
    ("원본과 대조되야 한다.", "되야", "돼야", True),
    ("사용돼는 시료", "돼는", "되는", True),
    ("수정하면 않 된다.", "않", "안", True),
    ("변성되지 안는다.", "안는다", "않는다", False),
    ("회신 주시길 바램.", "바램", "바람", False),
    ("배양은 몇일 더 한다.", "몇일", "며칠", True),
    ("이 피크를 어떻해 처리할까.", "어떻해", None, False),   # error is certain, fix is ambiguous
    ("마감인데 어떻하지?", "어떻하", "어떡하", True),
    ("이걸 어떡해 해석할지", "어떡해", "어떻게", False),
    ("용액이 금새 탁해졌다.", "금새", "금세", False),
    ("최종 수률은 72%다.", "수률", "수율", True),
    ("확율이 낮다.", "확율", "확률", True),
    ("수득율은 58%다.", "수득율", "수득률", True),
    ("같은 스크립트로 재현할수 있다.", "할수 있", "할 수 있", True),
    ("HPLC로 측정할 수있다.", "수있", "수 있", True),
    ("부산물인 것같다.", "것같", "것 같", True),
    ("희석할때 피펫을 바꾼다.", "할때", "할 때", False),
    ("원본과 대조해야한다.", "해야한다", "해야 한다", True),
    ("보정을 하지않는다.", "지않", "지 않", True),
    ("몇번 반복했는지 적는다.", "몇번", "몇 번", True),
    ("피크가 두개로 갈라졌다.", "두개", "두 개", True),
    ("오류 메세지를 붙인다.", "메세지", "메시지", True),
    ("발표 컨텐츠는 영어로 쓴다.", "컨텐츠", "콘텐츠", True),
    ("원본 데이타는 저장소에 둔다.", "데이타", "데이터", True),
    ("타겟 단백질을 비교했다.", "타겟", "타깃", True),
    ("기질를 늘렸다.", "기질를", "기질을", True),
    ("예비 실험와 본 실험", "실험와", "실험과", True),
    ("효소으로 처리했다.", "효소으로", "효소로", True),
    ("같은 방법로 반복했다.", "방법로", "방법으로", False),
    ("정제한 효소을 녹였다.", "효소을", "효소를", False),
    ("이 효소은 열에 약하다.", "효소은", "효소는", False),
    ("각 효소의 역활을 정리했다.", "역활", "역할", True),
    ("콜로니 갯수를 세었다.", "갯수", "개수", True),
    ("내일 다시 측정할께요.", "할께요", "할게요", True),
    ("결과가 나올 거에요.", "거에요", "거예요", True),
    ("회의에서 뵈요.", "뵈요", "봬요", True),
    ("그건 효소이예요.", "효소이예요", "효소예요", True),
    ("그건 결정이예요.", "결정이예요", "결정이에요", True),
]


@pytest.mark.parametrize("text,wrong,fix,certain", SEEDED)
def test_seeded_korean_error_is_found(text, wrong, fix, certain):
    fs = ko(text)
    hit = [f for f in fs if wrong in f.token or f.token in wrong]
    assert hit, (text, [(f.token, f.rule) for f in fs])
    f = hit[0]
    assert f.severity == WARNING
    assert f.certain is certain
    if fix is not None:
        assert fix in (f.fix or "") or (f.fix or "") in fix


HARD_NEGATIVES = [
    "바람이 세게 불었다.", "용매 회수 장치를 설치했다.", "이 처리의 효과가 컸다.",
    "대사 경로를 단순화했다.", "시골마을 공동 실험실을 썼다.", "새 건물을 지을 계획이다.",
    "온도가 높을수록 반응이 빨라진다.", "날것 그대로의 데이터를 본다.", "용액이 금세 맑아졌다.",
    "며칠 뒤에 다시 측정한다.", "이제 다 돼요.", "그건 안 돼요.", "좋은 결과가 나오길 바랍니다.",
    "비율과 확률을 따로 계산했다.", "수율과 전환율, 검출률을 함께 보고한다.", "할 수 있는 일부터 한다.",
    "여과 단계에서 손실이 컸다.", "선생님들께 결과를 보고했다.", "법률 검토를 받았다.", "선율이 아름답다.",
    "두개골 표본을 관찰했다.", "공동 연구진과 협력했다.", "바라 마지않는 결과가 나왔다.",
    "그는 염화수은을 다뤘다.", "용광로 온도를 기록했다.", "근로 시간을 지켰다.", "효소와 기질을 섞었다.",
    "실험 결과는 표 2에 정리했다.", "그 외의 조건은 바꾸지 않았다.", "어떻게 보정할지 정해야 한다.",
    "통로 쪽 선반에 시약을 둔다.", "이때는 보정이 필요 없다.", "결정이에요.", "효소예요.",
    "스프레드시트를 열었다.", "아니에요, 다시 볼게요.",
]


@pytest.mark.parametrize("text", HARD_NEGATIVES)
def test_valid_lookalikes_are_not_flagged(text):
    assert ko(text) == [], [(f.token, f.rule) for f in ko(text)]


def test_quoted_korean_example_is_info_and_never_certain():
    fs = ko('AI 티 예: "~해야한다" 같은 권고형 결말')
    assert fs and all(f.severity == INFO and not f.certain for f in fs)


def test_jong_helper():
    assert jong("가") == 0 and jong("간") == 4 and jong("갈") == 8 and jong("a") == -1


def test_english_and_code_are_untouched_by_korean_rules():
    assert ko("`되요 = 1` and https://x.org/몇일 and C:\\몇일\\a.txt") == []
