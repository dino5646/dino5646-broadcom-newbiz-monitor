"""Claude API 호출 래퍼. JSON 응답만 받는다.

DRY_RUN=1 이면 API를 부르지 않고 호출자가 준 dry 값을 돌려준다(흐름 시험용).
"""
import json
import os
import re

from common import DRY_RUN

MODEL = os.environ.get("CLAUDE_MODEL") or "claude-sonnet-5-5"
_client = None
USAGE = {"calls": 0, "input_tokens": 0, "output_tokens": 0}


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()  # ANTHROPIC_API_KEY 환경변수 사용
    return _client


def _extract_json(text):
    m = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(raw)


def ask_json(system, user, dry, max_tokens=2000, temperature=0.2):
    if DRY_RUN:
        return dry() if callable(dry) else dry
    client = _get_client()
    last_err = None
    for _ in range(2):
        msg = client.messages.create(
            model=MODEL, max_tokens=max_tokens, temperature=temperature,
            system=system + "\n반드시 JSON 하나만 출력한다. 설명 문장은 JSON 밖에 쓰지 않는다.",
            messages=[{"role": "user", "content": user}],
        )
        USAGE["calls"] += 1
        USAGE["input_tokens"] += msg.usage.input_tokens
        USAGE["output_tokens"] += msg.usage.output_tokens
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            return _extract_json(text)
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
    raise RuntimeError(f"LLM JSON 파싱 실패: {last_err}")
