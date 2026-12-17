"""② 검증: LLM이 낸 주장을 출처 수·신뢰도, 원문 수치, 원문 게시일로 다시 확인한다.

판정 규칙
- 확인     : 1차 출처(정부·기업·조사기관) 1곳 이상, 또는 서로 다른 매체 2곳 이상(그중 주요 언론 1곳 이상)
- 부분확인 : 주요 언론 1곳, 또는 기타 매체 2곳 이상
- 미확인   : 기타 매체 1곳뿐
원문 확인(v2): 구글뉴스 경유 주소를 원래 기사로 풀어서 연다.
- 숫자 대조: 원문에 수치가 없으면(불일치) 판정을 한 단계 낮춘다.
- 날짜 확인: 근거 원문이 모두 기준일 이전에 게시된 기사면 '기준일이전'으로 보고 미확인 처리한다.
내용 검증(v3, content.py): 판정과 다른 회사의 AI가 원문 발췌로 주장을 다시 판정하고, 근거 인용문이 원문에
  글자 그대로 있는지 코드가 확인한다. 반대 → 미확인, 근거없음 → 한 단계 낮춤, 지지 → 그대로.
  CONTENT_CHECK=0 이면 끈다.
핵심 주장이 모두 미확인이면 요인 판정을 '보류'로 내린다.
"""
import os

import content
from article import fetch, number_found, _norm
from common import DRY_RUN, tier_of

CONTENT_ON = os.environ.get("CONTENT_CHECK", "1") != "0"

RANK = {"확인": 3, "부분확인": 2, "미확인": 1}


def claim_status(domains, cfg):
    doms = sorted(set(d for d in domains if d))
    tiers = [tier_of(d, cfg) for d in doms]
    if 1 in tiers or (len(doms) >= 2 and 2 in tiers):
        return "확인"
    if 2 in tiers or len(doms) >= 2:
        return "부분확인"
    return "미확인"


def check_sources(numbers, sources, since, with_pages=False):
    """원문을 열어 (수치 결과, 날짜 결과, 원문 정보 목록)을 돌려준다. with_pages면 원문 본문 목록도 함께."""
    if DRY_RUN:
        out = (("시험모드" if numbers else "수치없음"), "시험모드", [])
        return out + ([],) if with_pages else out
    pages = [p for p in (fetch(s["url"]) for s in sources[:3]) if p]
    if not pages:
        out = (("원문접근불가" if numbers else "수치없음"), "원문접근불가", [])
        return out + ([],) if with_pages else out
    if numbers:
        texts = [_norm(p["text"]) for p in pages]
        hits = [any(number_found(n, t) for t in texts) for n in numbers]
        nc = "일치" if all(hits) else ("일부불일치" if any(hits) else "불일치")
    else:
        nc = "수치없음"
    dates = [p["date"] for p in pages if p["date"]]
    if not dates:
        dc = "게시일불명"
    elif since and all(d < since for d in dates):
        dc = "기준일이전"  # 옛 기사가 새 소식처럼 다시 노출된 경우
    else:
        dc = "기준일이후"
    info = [{"url": p["url"], "domain": p["domain"], "published": p["date"]} for p in pages]
    return (nc, dc, info, pages) if with_pages else (nc, dc, info)


def verify_factor(cfg, judged, items, since=None):
    out_claims, statuses = [], []
    for c in judged.get("claims", []):
        idx = [i for i in c.get("items", []) if 0 <= i < len(items)]
        src = [items[i] for i in idx]
        st = claim_status([s["domain"] for s in src], cfg)
        nc, dc, info, pages = check_sources(c.get("numbers", []), src, since, with_pages=True)
        # 원래 기사 주소를 알게 됐으면, 매체 신뢰도는 원래 매체 기준으로 다시 본다
        real_domains = [i["domain"] for i in info] or [s["domain"] for s in src]
        st = max(st, claim_status(real_domains, cfg), key=lambda s: RANK[s])
        if nc == "불일치":  # 원문에 수치가 없으면 한 단계 낮춘다(유료벽으로 본문 일부만 보일 수 있어 완전 배제는 안 함)
            st = {"확인": "부분확인", "부분확인": "미확인"}.get(st, st)
        if dc == "기준일이전":
            st = "미확인"
        cc = content.check_claim(c, pages) if CONTENT_ON else {"content_check": "미실행", "quote": "", "reason": "꺼짐"}
        st = content.apply(st, cc["content_check"])
        out_claims.append({**c, "status": st, "number_check": nc, "date_check": dc, "originals": info,
                           "content_check": cc["content_check"], "content_quote": cc["quote"][:300],
                           "content_reason": cc["reason"],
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
