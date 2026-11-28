"""④ 연쇄 갱신: 바뀐 PEST 요인 → SWOT 항목 → 신사업 후보 → AHP 순위로 영향을 전파하고 전략 수정안을 만든다.

- 어떤 항목이 영향을 받는지는 baseline.json 의 links 로 결정(규칙 기반, 재현 가능).
- 후보별 AHP 점수 조정폭(±0.1 이내)과 전략 수정 문장은 LLM이 제안하고, 순위 재계산·민감도는 코드가 한다.
"""
import copy

from llm import ask_json

CHANGED = {"강화", "약화", "반전", "신규"}


def ahp_rank(criteria, scores):
    total = {c: sum(criteria[k] * s[k] for k in criteria) for c, s in scores.items()}
    return sorted(total.items(), key=lambda x: -x[1])


def sensitivity(criteria, scores, delta=0.10):
    """기준 가중치를 하나씩 ±delta(상대값) 흔들고 재정규화했을 때 1위가 유지되는 비율."""
    top = ahp_rank(criteria, scores)[0][0]
    trials, kept, flips = 0, 0, []
    for k in criteria:
        for sgn in (-1, 1):
            w = dict(criteria)
            w[k] = max(0.0, w[k] * (1 + sgn * delta))
            tot = sum(w.values())
            w = {a: b / tot for a, b in w.items()}
            new_top = ahp_rank(w, scores)[0][0]
            trials += 1
            if new_top == top:
                kept += 1
            else:
                flips.append(f"{k}{'+' if sgn > 0 else '-'}{int(delta * 100)}% → {new_top}")
    return {"top": top, "stability": round(kept / trials, 2), "flips": flips}


def propagate(cfg, factor_results):
    changed = [r for r in factor_results if r["change"] in CHANGED]
    by_id = {f["id"]: f for f in cfg["pest"]}
    swot_hit, cand_hit, ahp_hit = {}, {}, {}
    for r in changed:
        links = by_id[r["id"]]["links"]
        for s in links["swot"]:
            swot_hit.setdefault(s, []).append(r["id"])
        for c in links["candidates"]:
            cand_hit.setdefault(c, []).append(r["id"])
        for a in links["ahp"]:
            ahp_hit.setdefault(a, []).append(r["id"])

    ahp = cfg["ahp"]
    before = ahp_rank(ahp["criteria"], ahp["scores"])
    lines = "\n".join(f"- {r['id']} {by_id[r['id']]['name']}: {r['change']} ({r['direction']}) — {r['summary']} [검증:{r['verification']}]"
                      for r in changed) or "- (변화 없음)"
    cands = "\n".join(f"- {c['id']} {c['name']}: {c['judgment']} (성장 {c['growth']}, 연결 {c['link']}) 근거: {c['evidence']}"
                      for c in cfg["candidates"])
    user = f"""기업: {cfg['meta']['company']}
이번 회차에 바뀐 외부 요인:
{lines}

영향받는 후보: {cand_hit}
영향받는 AHP 기준: {ahp_hit}  (기준: {list(ahp['criteria'])})
현재 후보 판단:
{cands}
현재 AHP 점수(0~1): {ahp['scores']}

다음 JSON으로 답하라. 근거가 '확인' 또는 '부분확인'인 변화만 반영하고, 조정은 보수적으로 한다.
{{"score_adjustments": [{{"candidate": "C1", "criterion": "risk", "delta": -0.1, "reason": "..."}}],
  "candidate_updates": [{{"id": "C1", "after": "우선 검토|조건부|탐색|유보", "note": "..."}}],
  "swot_notes": [{{"id": "T2", "note": "..."}}],
  "strategy": "전략 수정 방향 2~3문장(한국어)"}}"""

    def dry():
        return {"score_adjustments": [], "candidate_updates": [
            {"id": c["id"], "after": c["judgment"], "note": "시험 모드: 유지"} for c in cfg["candidates"]],
            "swot_notes": [{"id": s, "note": f"관련 요인 {v}"} for s, v in swot_hit.items()],
            "strategy": "시험 모드: 전략 유지."}

    sugg = ask_json("너는 신사업 전략 담당자다. 외부 변화가 신사업 후보 평가에 주는 영향을 보수적으로 반영한다.",
                    user, dry, max_tokens=1800)

    new_scores = copy.deepcopy(ahp["scores"])
    applied = []
    for a in sugg.get("score_adjustments", []):
        c, k = a.get("candidate"), a.get("criterion")
        if c in new_scores and k in new_scores[c]:
            d = max(-0.1, min(0.1, float(a.get("delta", 0))))
            new_scores[c][k] = round(min(1.0, max(0.0, new_scores[c][k] + d)), 3)
            applied.append({**a, "delta": d})
    after = ahp_rank(ahp["criteria"], new_scores)
    before_cand = {c["id"]: c["judgment"] for c in cfg["candidates"]}

    return {
        "swot": sugg.get("swot_notes", []),
        "candidates": [{"id": u["id"], "before": before_cand.get(u["id"]), "after": u.get("after"), "note": u.get("note", "")}
                       for u in sugg.get("candidate_updates", [])],
        "ahp": {
            "affected_criteria": ahp_hit,
            "adjustments": applied,
            "rank_before": [[c, round(v, 3)] for c, v in before],
            "rank_after": [[c, round(v, 3)] for c, v in after],
            "sensitivity": sensitivity(ahp["criteria"], new_scores),
        },
        "strategy": sugg.get("strategy", ""),
        "new_scores": new_scores,
    }
