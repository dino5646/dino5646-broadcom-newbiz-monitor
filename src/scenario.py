"""⑦ 시나리오 조기경보: 팀 시나리오 분석의 선행지표 7개를 매주 점검해 지금 S1~S4(또는 혼합 M) 중 어디로 기우는지 판정한다.

판정 규칙은 시나리오 보고서의 정의를 그대로 코드로 옮겼다(LLM이 아니라 코드가 정한다).
- D1 조정: I1(가이던스 하향 2개사 이상) 발생, 또는 D1 지표 2개 이상 발생. 1개만 발생하면 '지속(경계)'.
- D3 경색: I5(232조 확대)와 I7(중국 지침)이 함께 발생. 둘 중 하나만이면 혼합 M. I6(협정 지연)은 경계 신호.
LLM은 지표마다 '신호 발생 / 부분 / 미발생'과 근거만 낸다. 근거가 '미확인'이면 발생으로 세지 않는다.
"""
from collect import gdelt, google_news
from common import DRY_RUN, ROOT, load_json
from llm import ask_json
from verify import verify_factor

SYSTEM = """너는 시나리오 플래닝의 선행지표를 점검하는 분석가다. 기사에 실제로 쓰인 사실만 근거로,
정해진 신호가 기준일 이후 실제로 발생했는지 보수적으로 판정한다. 전망·추측·기준일 이전 사건은 발생으로 보지 않는다."""


def judge_indicator(ind, items, since):
    listing = "\n".join(f"[{i}] ({it['date'] or '날짜없음'}, {it['domain']}) {it['title']} — {it.get('snippet', '')[:200]}"
                        for i, it in enumerate(items)) or "(수집된 기사 없음)"
    user = f"""선행지표: {ind['id']} {ind['name']} (축 {ind['axis']})
경고 신호의 정의: {ind['signal']}
기준일: {since}

기준일 이후 기사:
{listing}

JSON: {{"status": "발생|부분|미발생", "toward": "조정·경색 쪽|지속·안정 쪽|중립",
 "claims": [{{"text": "주장(한국어 한 문장)", "numbers": ["기사 속 수치 원문"], "items": [근거 기사 번호], "key": true}}],
 "summary": "한두 문장"}}
'부분'은 신호의 일부만 나타난 경우다(예: 가이던스 하향이 1개사뿐)."""

    def dry():
        return {"status": "미발생", "toward": "중립", "claims": [], "summary": "시험 모드"}

    return ask_json(SYSTEM, user, dry, max_tokens=1200)


def classify(res):
    fired = {r["id"] for r in res if r["status"] == "발생" and r["verification"] in ("확인", "부분확인")}
    partial = {r["id"] for r in res if r["status"] in ("발생", "부분")} - fired
    d1_fired = [i for i in ("I1", "I2", "I3", "I4") if i in fired]
    if "I1" in fired or len(d1_fired) >= 2:
        d1 = "조정"
    elif d1_fired or any(i in partial for i in ("I1", "I2", "I3", "I4")):
        d1 = "지속(경계)"
    else:
        d1 = "지속"
    i5, i7 = "I5" in fired, "I7" in fired
    if i5 and i7:
        d3 = "경색"
    elif i5 or i7:
        d3 = "혼합"
    elif "I6" in fired or {"I5", "I6", "I7"} & partial:
        d3 = "안정(경계)"
    else:
        d3 = "안정"
    base1 = "조정" if d1 == "조정" else "지속"
    if d3 == "혼합":
        scen = "M" if base1 == "지속" else "S3~S4 경계"
    else:
        base3 = "경색" if d3 == "경색" else "안정"
        scen = {("지속", "안정"): "S1", ("지속", "경색"): "S2", ("조정", "안정"): "S3", ("조정", "경색"): "S4"}[(base1, base3)]
    return d1, d3, scen, sorted(fired), sorted(partial)


def run(cfg, since):
    sc = cfg.get("scenario")
    if not sc:
        return None
    res = []
    for ind in sc["indicators"]:
        if DRY_RUN:
            items = []
        else:
            items, seen = [], set()
            for q in ind["queries"]:
                found = google_news(q[3:], since, lang="ko") if q.startswith("ko:") else google_news(q, since) + gdelt(q, since)
                for it in found:
                    k = it["title"].lower()[:80]
                    if it["url"] and k not in seen and (not it["date"] or it["date"] >= since):
                        seen.add(k)
                        items.append(it)
            items = items[:15]
        j = judge_indicator(ind, items, since)
        claims, verification, _ = verify_factor(cfg, j, items, since)
        ev = {s["url"]: s for c in claims for s in c["sources"]}
        res.append({"id": ind["id"], "axis": ind["axis"], "name": ind["name"], "status": j.get("status", "미발생"),
                    "toward": j.get("toward", "중립"), "summary": j.get("summary", ""), "verification": verification,
                    "evidence": list(ev.values())})
        print(f"[scenario] {ind['id']} {j.get('status')} / 검증 {verification}", flush=True)
    d1, d3, scen, fired, partial = classify(res)
    key = scen if scen in ("S1", "S2", "S3", "S4", "M") else None
    fit = {n: v.get(key) for n, v in sc["fit"].items()} if key else {}
    best = sorted(fit, key=lambda n: -fit[n]) if fit else []
    actions = [a["do"] for a in sc["actions"]
               if (a["when"] == "D1 지속" and d1.startswith("지속")) or (a["when"].split()[0] in fired)]
    return {"indicators": res, "D1": d1, "D3": d3, "scenario": scen,
            "scenario_name": sc["scenarios"].get(scen, {}).get("name", scen),
            "fired": fired, "partial": partial, "fit_now": fit, "best_now": best[:2], "actions": actions,
            "baseline_position": sc["baseline_position"]}
