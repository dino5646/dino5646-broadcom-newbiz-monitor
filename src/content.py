"""②-b 내용 검증: AI의 주장이 원문 '내용'과 맞는지, 판정과 다른 계열의 AI에게 다시 묻고 그 답을 코드로 확인한다.

왜 필요한가
- 수치·날짜·출처 대조(verify.py)는 숫자가 원문에 '있는지'만 본다. 그 숫자가 같은 뜻으로 쓰였는지,
  AI의 요약이 기사 내용과 맞는지는 확인하지 못한다.

어떻게 하나 (AI가 판단하고, 코드가 그 판단을 다시 확인한다)
1) 판정 AI(Gemini)와 다른 회사의 모델(Groq의 gpt-oss-120b)에게 원문 발췌와 주장을 주고 묻는다.
   "이 원문이 주장을 뒷받침하는가? 뒷받침하는 문장을 원문에서 그대로 인용하라."
2) 코드가 인용문이 원문에 글자 그대로 있는지 확인한다. 없으면 AI가 근거를 지어낸 것으로 보고 '근거없음' 처리.
3) 결과
   - 지지     : 뒷받침한다고 답했고, 인용문이 원문에 실제로 있음
   - 근거없음 : 뒷받침하지 않거나, 인용문이 원문에 없음
   - 반대     : 원문이 주장과 반대되는 내용을 말함
   - 원문없음 / 미실행 : 원문을 못 열었거나, 키가 없거나, 호출 상한을 넘음
판정 등급에 주는 영향 (verify.py)
- 반대 → 미확인,  근거없음 → 한 단계 낮춤,  지지 → 그대로(올리지는 않는다. 보수적으로)
최종 해석은 여전히 사람이 원문을 보고 승인한다.
"""
import os
import re

from common import DRY_RUN

MODEL = os.environ.get("CONTENT_MODEL", "openai/gpt-oss-120b")
MAX_CALLS = int(os.environ.get("CONTENT_MAX", "30"))  # 한 번 실행에서 부를 상한(무료 한도·시간 대비)
WINDOW = 1800  # 수치 주변 발췌 길이(글자)
MAX_EXCERPT = 6000
_calls = [0]

SYSTEM = """너는 사실 확인 담당자다. 주어진 기사 원문 발췌만 보고, 주장이 원문으로 뒷받침되는지 판정한다.
규칙:
- 원문에 쓰인 내용만 근거로 쓴다. 상식이나 다른 지식으로 보충하지 않는다.
- 수치는 같은 대상·같은 단위·같은 기간을 가리킬 때만 일치로 본다. (예: 22억 달러와 220억 달러는 다르다)
- 뒷받침하면 그 근거가 되는 문장을 원문에서 한 글자도 바꾸지 말고 그대로 인용한다(번역하지 않는다).
- 판단이 어려우면 '근거없음'을 고른다."""


def _clean(text):
    t = re.sub(r"&nbsp;|&#160;", " ", text or "")
    t = re.sub(r"&[a-z]+;|&#\d+;", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _squash(s):
    """인용문 대조용: 공백·따옴표·대소문자 차이를 무시한다."""
    s = (s or "").lower()
    s = re.sub(r"[\u2018\u2019\u201c\u201d'\"`]", "", s)
    return re.sub(r"\s+", "", s)


def excerpt(text, numbers):
    """원문에서 주장의 수치가 나오는 부분을 중심으로 발췌한다. 수치가 없으면 앞부분."""
    t = _clean(text)
    spans = []
    for n in numbers or []:
        for d in re.findall(r"\d+(?:\.\d+)?", n)[:1]:
            i = t.find(d)
            if i >= 0:
                spans.append((max(0, i - WINDOW // 2), i + WINDOW // 2))
    if not spans:
        return t[:MAX_EXCERPT]
    spans.sort()
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return " … ".join(t[a:b] for a, b in merged)[:MAX_EXCERPT]


def quote_found(quote, text):
    q = _squash(quote)
    return len(q) >= 15 and q in _squash(_clean(text))


def check_claim(claim, pages, ask=None):
    """claim: {"text", "numbers"}, pages: article.fetch 결과 목록. {"content_check", "quote", "reason"}를 돌려준다."""
    if not pages:
        return {"content_check": "원문없음", "quote": "", "reason": ""}
    if DRY_RUN:
        return {"content_check": "시험모드", "quote": "", "reason": ""}
    if ask is None:
        from llm import GROQ_KEY, ask_json
        if not GROQ_KEY:
            return {"content_check": "미실행", "quote": "", "reason": "GROQ_API_KEY 없음"}
        ask = lambda sy, us: ask_json(sy, us, None, max_tokens=800, temperature=0, provider="groq", model=MODEL)
    if _calls[0] >= MAX_CALLS:
        return {"content_check": "미실행", "quote": "", "reason": "호출 상한"}
    _calls[0] += 1
    body = "\n\n".join(f"[원문 {i + 1}] {p['url']}\n{excerpt(p['text'], claim.get('numbers'))}" for i, p in enumerate(pages[:2]))
    user = f"""주장: {claim.get('text', '')}
주장에 쓰인 수치: {', '.join(claim.get('numbers') or []) or '(없음)'}

{body}

다음 JSON으로 답하라:
{{"verdict": "지지|근거없음|반대", "quote": "근거 문장을 원문 그대로(지지·반대일 때)", "reason": "한 문장(한국어)"}}"""
    try:
        r = ask(SYSTEM, user) or {}
    except Exception as e:  # 호출 실패는 판정을 바꾸지 않는다
        return {"content_check": "미실행", "quote": "", "reason": f"호출 실패: {str(e)[:120]}"}
    verdict = r.get("verdict", "근거없음")
    quote = (r.get("quote") or "").strip()
    found = any(quote_found(quote, p["text"]) for p in pages) if quote else False
    if verdict in ("지지", "반대") and not found:
        return {"content_check": "근거없음", "quote": quote, "reason": "인용문이 원문에 없음: " + r.get("reason", "")}
    if verdict not in ("지지", "반대"):
        verdict = "근거없음"
    return {"content_check": verdict, "quote": quote, "reason": r.get("reason", "")}


def apply(status, content_check):
    """내용 검증 결과를 판정 등급에 반영한다."""
    if content_check == "반대":
        return "미확인"
    if content_check == "근거없음":
        return {"확인": "부분확인", "부분확인": "미확인"}.get(status, status)
    return status
