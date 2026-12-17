"""환경 변화 감지 루프 1회 실행: 수집 → 판정 → 검증 → 연쇄 갱신 → 기록.

사용법
  python src/main.py                 # 실제 실행 (ANTHROPIC_API_KEY 필요)
  DRY_RUN=1 python src/main.py       # API·네트워크 없이 흐름 시험
  ONLY=P4,E3 python src/main.py      # 일부 요인만
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from collect import collect  # noqa: E402
from common import CONFIG, ROUNDS, load_json, last_round, save_json, today  # noqa: E402
from judge import judge_factor  # noqa: E402
from llm import USAGE  # noqa: E402
from propagate import propagate  # noqa: E402
from report import markdown, publish  # noqa: E402
from scenario import run as run_scenario  # noqa: E402
from verify import verify_factor  # noqa: E402


def main():
    cfg = load_json(CONFIG)
    prev = last_round()
    since = os.environ.get("SINCE") or (prev["round_date"] if prev else cfg["meta"]["baseline_date"])
    rdate = today()
    only = set(filter(None, os.environ.get("ONLY", "").split(",")))
    factors = [copy.deepcopy(f) for f in cfg["pest"] if not only or f["id"] in only]

    # 직전 회차 판정을 기준 상태에 덧붙여, 이미 반영된 변화를 다시 '변화'로 세지 않게 한다
    prev_map = {f["id"]: f for f in (prev or {}).get("factors", [])}
    for f in factors:
        p = prev_map.get(f["id"])
        if p and p["change"] not in ("변화없음", "보류"):
            f["state"] += f" / 직전 회차({prev['round_date']}): {p['change']} {p.get('direction', '')} — {p['summary']}"
            # 검증되지 않은 영향도 변경 제안은 다음 회차의 기준으로 넘기지 않는다
            if not p.get("level_change_proposed") or p.get("verification") in ("확인", "부분확인"):
                f["level"] = p["level_after"]

    items = collect(cfg, since)
    results, n_src = [], set()
    for f in factors:
        its = items.get(f["id"], [])
        j = judge_factor(cfg, f, its, since)
        rel = [its[i] for i in j.get("relevant_items", []) if 0 <= i < len(its)]
        claims, verification, change = verify_factor(cfg, j, its, since)
        ev = {s["url"]: s for c in claims for s in c["sources"]}
        # 영향도 변경은 근거가 '확인' 또는 '부분확인'일 때만 제안한다 (미확인 근거로 등급을 바꾸지 않음)
        lvl, blocked = j.get("level_after", f["level"]), False
        if lvl != f["level"] and verification not in ("확인", "부분확인"):
            lvl, blocked = f["level"], True
        n_src.update(ev)
        results.append({
            "id": f["id"], "change": change, "direction": j.get("direction", ""),
            "level_before": f["level"], "level_after": lvl,
            "level_change_proposed": lvl != f["level"], "level_change_blocked": blocked,
            "summary": j.get("summary", ""), "reason": j.get("reason", ""),
            "verification": verification, "claims": claims,
            "evidence": list(ev.values()), "n_collected": len(its), "n_relevant": len(rel),
        })
        print(f"[judge] {f['id']}: {change} / 검증 {verification}", flush=True)

    prop = propagate(cfg, results)
    scen = run_scenario(cfg, since)
    allc = [c for r in results for c in r["claims"]]
    rnd = {
        "round_date": rdate, "since": since, "mode": "dry-run" if os.environ.get("DRY_RUN") == "1" else "auto",
        "factors": results,
        "unchecked": [f["id"] for f in cfg["pest"] if f["id"] not in {x["id"] for x in factors}],
        "propagation": {k: v for k, v in prop.items() if k != "new_scores"},
        "proposed_ahp_scores": prop["new_scores"],
        "scenario": scen,
        "metrics": {
            "sources": len(n_src),
            "verified": sum(c["status"] == "확인" for c in allc),
            "partial": sum(c["status"] == "부분확인" for c in allc),
            "unverified": sum(c["status"] == "미확인" for c in allc),
            "reversals": sum(r["change"] == "반전" for r in results),
            "level_up_proposed": sum(r["level_change_proposed"] for r in results),
            "strengthened": sum(r["change"] == "강화" for r in results),
            "held": sum(r["change"] == "보류" for r in results),
            "number_mismatch": sum(c.get("number_check") in ("불일치", "일부불일치") for c in allc),
            "number_checked": sum(c.get("number_check") in ("일치", "불일치", "일부불일치") for c in allc),
            "stale": sum(c.get("date_check") == "기준일이전" for c in allc),
            "originals_opened": sum(bool(c.get("originals")) for c in allc),
            "content_supported": sum(c.get("content_check") == "지지" for c in allc),
            "content_unsupported": sum(c.get("content_check") == "근거없음" for c in allc),
            "content_contradicted": sum(c.get("content_check") == "반대" for c in allc),
            "llm_provider": USAGE["provider"], "llm_model": USAGE["model"], "llm_calls": USAGE["calls"], "tokens_in": USAGE["input_tokens"], "tokens_out": USAGE["output_tokens"],
        },
    }
    if rnd["mode"] == "dry-run":  # 시험 모드는 결과를 저장하지 않고 화면에만 출력
        print(markdown(cfg, rnd))
        return
    path = ROUNDS / f"{rdate}.json"
    if path.exists():  # 같은 날 두 번째 실행이면 기존 회차를 덮어쓰지 않는다
        rdate = f"{rdate}-{len(list(ROUNDS.glob(rdate + '*.json'))) + 1}"
        rnd["round_date"], path = rdate, ROUNDS / f"{rdate}.json"
    save_json(path, rnd)
    md = publish(cfg, rnd)
    print(md)


if __name__ == "__main__":
    main()
