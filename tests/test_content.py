"""내용 검증 로직 시험 (API 호출 없이, 가짜 AI 답으로)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.pop("DRY_RUN", None)
import content  # noqa: E402

PAGE = {"url": "https://example.com/a", "text": "<p>Marvell said data center revenue reached $22.0 billion in fiscal 2026, up 40% from a year earlier.</p>"}
CLAIM = {"text": "마벨 데이터센터 매출이 220억 달러에 이르렀다.", "numbers": ["$22.0 billion"]}


def fake(verdict, quote):
    return lambda sy, us: {"verdict": verdict, "quote": quote, "reason": "시험"}


def test_supported_with_real_quote():
    r = content.check_claim(CLAIM, [PAGE], ask=fake("지지", "Marvell said data center revenue reached $22.0 billion in fiscal 2026"))
    assert r["content_check"] == "지지"


def test_supported_but_fabricated_quote():
    r = content.check_claim(CLAIM, [PAGE], ask=fake("지지", "Marvell reported record revenue of $22 billion this quarter"))
    assert r["content_check"] == "근거없음"


def test_contradiction():
    r = content.check_claim(CLAIM, [PAGE], ask=fake("반대", "up 40% from a year earlier"))
    assert r["content_check"] == "반대"
    assert content.apply("확인", "반대") == "미확인"


def test_no_page_and_downgrade():
    assert content.check_claim(CLAIM, [], ask=fake("지지", "x"))["content_check"] == "원문없음"
    assert content.apply("확인", "근거없음") == "부분확인"
    assert content.apply("확인", "지지") == "확인"


def test_quote_ignores_spacing_and_case():
    assert content.quote_found("marvell SAID data   center revenue reached $22.0 billion", PAGE["text"])


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
