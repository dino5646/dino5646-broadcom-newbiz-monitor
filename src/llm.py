"""LLM 호출 래퍼. JSON 응답만 받는다.

공급자 선택 (환경변수)
- GEMINI_API_KEY 가 있으면 Google Gemini 무료 티어 (기본)
- 없고 ANTHROPIC_API_KEY 가 있으면 Claude API
DRY_RUN=1 이면 API를 부르지 않고 호출자가 준 dry 값을 돌려준다(흐름 시험용).

Gemini 무료 티어는 분당 요청 수가 작아(약 10회 내외) 호출 사이에 간격을 두고, 429(한도 초과)면 기다렸다 재시도한다.
"""
import json
import os
import re
import time

import requests

from common import DRY_RUN

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
PROVIDER = "gemini" if GEMINI_KEY else ("claude" if ANTHROPIC_KEY else "none")
GEMINI_MODELS = [m for m in [os.environ.get("GEMINI_MODEL"), "gemini-flash-latest", "gemini-3-flash-preview", "gemini-2.5-flash"] if m]
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL") or "claude-sonnet-5-5"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
MIN_INTERVAL = float(os.environ.get("LLM_MIN_INTERVAL", "7"))  # 초. 무료 티어 분당 한도 대비

USAGE = {"provider": PROVIDER, "model": "", "calls": 0, "input_tokens": 0, "output_tokens": 0}
_last_call = [0.0]
_client = None


def _extract_json(text):
    m = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(raw)


def _throttle():
    wait = MIN_INTERVAL - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()


_dead = set()  # 이번 실행에서 못 쓰는 모델(이름 오류·일일 한도 소진)


def _retry_delay(r):
    m = re.search(r'"retryDelay":\s*"(\d+)', r.text) or re.search(r"retry in ([\d.]+)s", r.text, re.I)
    return min(60, float(m.group(1)) + 2) if m else 30


def _gemini(system, user, max_tokens, temperature):
    headers = {"Authorization": f"Bearer {GEMINI_KEY}", "Content-Type": "application/json"}
    last = "응답 없음"
    for model in [m for m in GEMINI_MODELS if m not in _dead]:
        for attempt in range(3):
            _throttle()
            # 최신 Gemini는 내부 추론에도 토큰을 써서, 답이 잘리지 않게 한도를 넉넉히 준다
            body = {"model": model, "temperature": temperature, "max_tokens": max(4000, max_tokens * 3),
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            try:
                r = requests.post(GEMINI_URL, headers=headers, json=body, timeout=90)
            except requests.RequestException as e:
                last = f"네트워크 오류 {e}"
                print(f"[llm] {model} {last}", flush=True)
                continue
            last = f"{r.status_code} {r.text[:300]}"
            if r.status_code == 200:
                data = r.json()
                u = data.get("usage", {}) or {}
                USAGE["model"] = model
                USAGE["input_tokens"] += u.get("prompt_tokens", 0)
                USAGE["output_tokens"] += u.get("completion_tokens", 0)
                print(f"[llm] {model} 200 OK", flush=True)
                return data["choices"][0]["message"]["content"] or ""
            print(f"[llm] {model} {last}", flush=True)
            if r.status_code in (401, 403):
                raise RuntimeError(f"Gemini API 키 오류(등록한 GEMINI_API_KEY 확인): {last}")
            if r.status_code == 429:
                if re.search(r"PerDay|per day|limit: 0|free_tier.*limit", r.text, re.I):
                    _dead.add(model)  # 일일 한도 소진이나 무료 한도 0: 기다려도 소용없으니 다음 모델로
                    break
                time.sleep(_retry_delay(r))  # 분당 한도: 안내된 시간만큼만 기다림
                continue
            if r.status_code in (400, 404):
                _dead.add(model)  # 모델 이름을 못 쓰면 다음 후보로
                break
            time.sleep(10)  # 5xx 일시 오류
    raise RuntimeError(f"Gemini 호출 실패 (모델 {GEMINI_MODELS}, 제외 {sorted(_dead)}). 마지막 응답: {last}")


def _claude(system, user, max_tokens, temperature):
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    msg = _client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens,  # 최신 SDK·모델은 temperature 미지원
                                  system=system, messages=[{"role": "user", "content": user}])
    USAGE["model"] = CLAUDE_MODEL
    USAGE["input_tokens"] += msg.usage.input_tokens
    USAGE["output_tokens"] += msg.usage.output_tokens
    return "".join(b.text for b in msg.content if b.type == "text")


def ask_json(system, user, dry, max_tokens=2000, temperature=0.2):
    if DRY_RUN:
        return dry() if callable(dry) else dry
    if PROVIDER == "none":
        raise RuntimeError("API 키가 없습니다. 저장소 Secrets 에 GEMINI_API_KEY 를 등록하세요.")
    system = system + "\n반드시 JSON 하나만 출력한다. 설명 문장은 JSON 밖에 쓰지 않는다."
    call = _gemini if PROVIDER == "gemini" else _claude
    last_err = None
    for _ in range(2):
        text = call(system, user, max_tokens, temperature)
        USAGE["calls"] += 1
        try:
            return _extract_json(text)
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
    raise RuntimeError(f"LLM JSON 파싱 실패: {last_err}")
