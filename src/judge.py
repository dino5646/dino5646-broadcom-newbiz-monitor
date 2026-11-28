"""③ 판정: 요인별로 기준선 대비 변화(변화없음/강화/약화/반전/신규)와 영향도 변경 제안을 만든다.

LLM은 근거 기사 번호와 주장(claim)을 함께 내야 하고, 검증 단계(verify.py)가
그 주장을 출처 수·신뢰도·원문 수치로 다시 확인한다. 검증을 통과하지 못한 변화는 '보류'로 내린다.
"""
import json

from llm import ask_json

SYSTEM = """너는 기술경영 컨설턴트다. 기업의 PEST 요인 하나에 대해, 기준 시점 이후의 새 기사들이
기준 판단을 바꾸는지 보수적으로 판정한다.
규칙:
- 기사에 실제로 쓰인 사실만 근거로 쓴다. 기사에 없는 수치를 만들지 않는다.
- 기준일 이전 사건의 재보도는 변화로 보지 않는다.
- 영향도 기준: 상=시장 전체에 영향 & 진행 중, 중=특정 부문 또는 예고 단계, 하=간접적이거나 가능성 단계.
- 변화 유형: 변화없음 / 강화(같은 방향으로 커짐) / 약화 / 반전(방향이 바뀜) / 신규(기준선에 없던 새 사건).
- 확신이 없으면 '변화없음'을 고른다."""


def judge_factor(cfg, factor, items, since):
    listing = "\n".join(
        f"[{i}] ({it['date'] or '날짜없음'}, {it['domain']}) {it['title']} — {it.get('snippet', '')[:200]}"
        for i, it in enumerate(items)
    ) or "(수집된 기사 없음)"
    user = f"""기업: {cfg['meta']['company']}
요인: {factor['id']} {factor['name']} (분류 {factor['cat']})
기준 판단({since}): 영향도 {factor['level']}, 상태: {factor['state']}

기준일 이후 수집 기사:
{listing}

다음 JSON으로 답하라:
{{"relevant_items": [관련 기사 번호],
  "claims": [{{"text": "주장(한국어 한 문장)", "numbers": ["기사에 나온 수치 원문 그대로"], "items": [근거 기사 번호], "key": true}}],
  "change": "변화없음|강화|약화|반전|신규",
  "direction": "예: 완화 → 강화",
  "level_after": "상|중|하",
  "summary": "변화 요약 한두 문장(한국어)",
  "reason": "영향도 판단 이유 한 문장"}}"""

    def dry():
        if not items:
            return {"relevant_items": [], "claims": [], "change": "변화없음", "direction": "",
                    "level_after": factor["level"], "summary": "관련 신규 기사 없음.", "reason": "근거 없음"}
        return {"relevant_items": list(range(len(items))),
                "claims": [{"text": items[0]["title"], "numbers": [], "items": list(range(len(items))), "key": True}],
                "change": "강화", "direction": "시험 모드", "level_after": factor["level"],
                "summary": f"[시험] {items[0]['title']}", "reason": "시험 모드"}

    return ask_json(SYSTEM, user, dry, max_tokens=1500)
