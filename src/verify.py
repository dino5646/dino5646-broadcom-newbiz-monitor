"""② 검증: LLM이 낸 주장을 출처 수·신뢰도와 원문 수치로 다시 확인한다.

판정 규칙
- 확인     : 1차 출처(정부·기업·조사기관) 1곳 이상, 또는 서로 다른 매체 2곳 이상(그중 주요 언론 1곳 이상)
- 부분확인 : 주요 언론 1곳, 또는 기타 매체 2곳 이상
- 미확인   : 기타 매체 1곳뿐
수치 검사: 근거 기사 원문을 열어 수치 문자열이 실제로 있는지 본다(열리지 않으면 '원문 접근불가').
  원문에 수치가 없으면(불일치) 출처 판정을 한 단계 낮춘다.
핵심 주장이 모두 미확인이면 요인 판정을 '보류'로 내린다.
"""
import re

import requests

from common import DRY_RUN, tier_of

RANK = {"확인": 3, "부분확인": 2, "미확인": 1}


def claim_status(domains, cfg):
    doms = sorted(set(d for d in domains if d))
    tiers = [tier_of(d, cfg) for d in doms]
    if 1 in tiers or (len(doms) >= 2 and 2 in tiers):
        return "확인"
    if 2 in tiers or len(doms) >= 2:
        return "부분확인"
    return "미확인"


def _norm(s):
    return re.sub(r"[\s,]", "", s.lower())


def number_check(numbers, urls):
    if not numbers:
        return "수치없음"
    if DRY_RUN:
        return "시험모드"
    texts = []
    for u in [u for u in urls if "news.google.com" not in u][:3]:  # 구글뉴스 링크는 리다이렉트라 원문이 아님
        try:
            r = requests.get(u, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.ok:
                texts.append(_norm(re.sub(r"<[^>]+>", " ", r.text)))
        except requests.RequestException:
            pass
    if not texts:
        return "원문접근불가"
    hits = [any(_norm(n) in t for t in texts) for n in numbers]
    if all(hits):
        return "일치"
    return "일부불일치" if any(hits) else "불일치"


def verify_factor(cfg, judged, items):
    out_claims, statuses = [], []
    for c in judged.get("claims", []):
        idx = [i for i in c.get("items", []) if 0 <= i < len(items)]
        src = [items[i] for i in idx]
        st = claim_status([s["domain"] for s in src], cfg)
        nc = number_check(c.get("numbers", []), [s["url"] for s in src])
        if nc == "불일치":  # 원문에 수치가 없으면 한 단계 낮춘다(유료벽 등으로 본문 일부만 보일 수 있어 완전 배제는 안 함)
            st = {"확인": "부분확인", "부분확인": "미확인"}.get(st, st)
        out_claims.append({**c, "status": st, "number_check": nc,
                           "sources": [{k: s[k] for k in ("title", "url", "date", "domain")} for s in src]})
        if c.get("key", True):
            statuses.append(st)

    change = judged.get("change", "변화없음")
    if not statuses:
        verification = "해당없음"
    else:
        verification = min(statuses, key=lambda s: RANK[s])
        if change != "변화없음" and all(s == "미확인" for s in statuses):
            change = "보류"  # 근거가 약한 변화는 반영하지 않고 사람 검토로 넘긴다
    return out_claims, verification, change
