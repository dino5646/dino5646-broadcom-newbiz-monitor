"""⑥ AI 델파이: 관점이 다른 페르소나 패널이 신사업 후보를 익명·반복 평가해 합의 여부를 본다.

설계 원칙 (AI 패널이 너무 쉽게 동조하는 문제를 막기 위한 장치)
- 1라운드는 서로의 답을 보지 않고 독립 평가하며, 후보마다 반대 근거를 반드시 쓴다.
- 2라운드부터는 익명 집계(중앙값·사분위 범위·대표 근거)만 보여주고, 의견을 바꾸면 이유를 쓰게 한다.
- 수렴도는 Kendall W(순위 일치도)와 사분위 범위로 측정한다.
- data/human_ratings.csv(조원 평가)가 있으면 AI 패널 결과와의 순위 상관(Spearman)을 계산한다.

사용법: python src/delphi.py [라운드수=3]
"""
import csv
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(__file__))

from common import CONFIG, DRY_RUN, ROOT, last_round, load_json, save_json, today  # noqa: E402
from llm import ask_json  # noqa: E402
from propagate import ahp_rank  # noqa: E402

PANEL = [
    ("기술", "반도체·광통신 기술 전문가. 기술 성숙도, 구현 난이도, 특허 경쟁 상황을 중시한다."),
    ("재무", "반도체 담당 증권사 애널리스트. 시장 규모, 수익성, 자본 부담, 투자 회수 기간을 중시한다."),
    ("규제", "통상·지정학 전문가. 수출통제, 관세, 공급망 집중 위험을 중시한다."),
    ("고객", "하이퍼스케일러 데이터센터 인프라 구매 책임자. 실제 도입 의향, 전력·운영 비용, 공급사 종속을 중시한다."),
    ("반론", "의도적 반대 검토자. 각 후보가 실패할 이유를 가장 먼저 찾는다."),
]
# 이종 모델 델파이: DELPHI_MODE=mixed 이면 관점마다 다른 계열의 모델을 배정해 '같은 모델끼리 동조'를 줄인다
DELPHI_MODE = os.environ.get("DELPHI_MODE", "single")
GROQ_A = os.environ.get("GROQ_MODEL_A") or "openai/gpt-oss-120b"
GROQ_B = os.environ.get("GROQ_MODEL_B") or "qwen/qwen3.8-27b"
MIXED = {"기술": (None, "gemini"), "재무": ("groq", GROQ_A), "규제": ("groq", GROQ_B), "고객": (None, "gemini"), "반론": ("groq", GROQ_A)}


def model_of(persona):
    return MIXED[persona] if DELPHI_MODE == "mixed" else (None, "gemini")


CRIT_KO = {"market": "시장 규모 및 성장잠재력", "fit": "역량 적합성", "competition": "경쟁 강도 (점수가 높을수록 경쟁 압력이 낮아 유리)",
           "investment": "선투자 부담 (점수가 높을수록 부담이 낮아 유리)"}


def kendall_w(rankings):
    """rankings: 평가자별 {후보: 순위} 목록. 1이면 완전 일치."""
    m, items = len(rankings), list(rankings[0])
    n = len(items)
    if m < 2 or n < 2:
        return None
    R = [sum(r[i] for r in rankings) for i in items]
    mean = st.mean(R)
    S = sum((x - mean) ** 2 for x in R)
    return round(12 * S / (m ** 2 * (n ** 3 - n)), 3)


def to_rank(score_map):
    order = sorted(score_map, key=lambda k: -score_map[k])
    return {c: i + 1 for i, c in enumerate(order)}


def spearman(r1, r2):
    n = len(r1)
    d2 = sum((r1[k] - r2[k]) ** 2 for k in r1)
    return round(1 - 6 * d2 / (n * (n * n - 1)), 3)


def overall(scores, w):
    return sum(w[k] * scores[k] for k in w)


def context(cfg):
    rnd = last_round()
    env = ""
    if rnd:
        env = "\n".join(f"- {f['id']}: {f['change']} {f.get('direction', '')} — {f['summary']}"
                        for f in rnd["factors"] if f["change"] not in ("변화없음",))
    cands = "\n".join(f"- {c['id']} {c['name']}: {c['scope']}" for c in cfg["candidates"])
    tech = "\n".join(f"- {t['name']}: {t['judgment']} ({t['evidence']})" for t in cfg.get("tech_areas", []))
    return f"기업: {cfg['meta']['company']}\n신사업 대안:\n{cands}\n\n특허분석 기술영역 판단:\n{tech}\n\n최근 환경 변화({rnd['round_date'] if rnd else '-'}):\n{env or '- 없음'}"


def ask_round(cfg, persona, desc, rnd_no, summary, mine):
    crit = ", ".join(f"{k}({v})" for k, v in CRIT_KO.items())
    if rnd_no == 1:
        task = "다른 패널의 의견은 보지 않고 독립적으로 평가하라. 후보마다 찬성 근거와 반대 근거를 하나씩 반드시 쓴다."
    else:
        task = (f"아래는 직전 라운드의 익명 집계다. 네 직전 평가와 비교해 유지하거나 수정하라. "
                f"수정하면 이유를 쓴다. 다수 의견이라는 이유만으로 바꾸지 않는다.\n익명 집계:\n{summary}\n네 직전 평가: {mine}")
    user = f"""{context(cfg)}

너의 역할: {persona} — {desc}
라운드 {rnd_no}. {task}
각 후보를 기준별 1~9점으로 평가하라. 기준: {crit}
모든 대안({', '.join(c['id'] for c in cfg['candidates'])})을 빠짐없이 평가한다. 찬반 근거는 각 한 문장으로 짧게 쓴다.
JSON: {{"ratings": {{"N1": {{"market": 7, "fit": 8, "competition": 6, "investment": 5, "pro": "...", "con": "...", "changed_because": ""}}}}}}"""

    def dry():
        import random
        rng = random.Random(f"{persona}{rnd_no}")
        base = {c["id"]: 7 - i // 3 for i, c in enumerate(cfg["candidates"])}
        spread = 2 if rnd_no == 1 else 1
        return {"ratings": {c: {**{k: max(1, min(9, b + rng.randint(-spread, spread))) for k in CRIT_KO},
                                "pro": "시험", "con": "시험", "changed_because": ""} for c, b in base.items()}}

    prov, mdl = model_of(persona)
    raw = ask_json(f"너는 델파이 패널의 '{persona}' 위원이다. 한국어로 근거를 쓴다.", user, dry, provider=prov, model=mdl,
                    max_tokens=5000 if prov is None else 4000, temperature=0.7 if rnd_no == 1 else 0.4).get("ratings", {})
    # 빠진 대안·기준이나 숫자가 아닌 값은 중립값 5로 채운다(누락 건수는 기록)
    out, missing = {}, 0
    for c in cfg["candidates"]:
        r = raw.get(c["id"], {}) or {}
        row = {}
        for k in CRIT_KO:
            try:
                row[k] = max(1, min(9, float(r[k])))
            except (KeyError, TypeError, ValueError):
                row[k], missing = 5, missing + 1
        out[c["id"]] = {**row, "pro": r.get("pro", ""), "con": r.get("con", ""), "changed_because": r.get("changed_because", "")}
    if missing:
        print(f"[delphi] {persona} 라운드 {rnd_no}: 누락 {missing}개를 중립값으로 채움", flush=True)
    return out


def summarize(cfg, all_ratings, w):
    lines, stats = [], {}
    for c in cfg["candidates"]:
        cid = c["id"]
        vals = [overall({k: r[cid][k] for k in w}, w) for r in all_ratings.values()]
        q = st.quantiles(vals, n=4) if len(vals) >= 2 else [vals[0]] * 3
        stats[cid] = {"median": round(st.median(vals), 2), "iqr": round(q[2] - q[0], 2)}
        cons = [r[cid].get("con", "") for r in all_ratings.values()][:2]
        lines.append(f"- {cid} {c['name']}: 종합 중앙값 {stats[cid]['median']}, 사분위 범위 {stats[cid]['iqr']}, 대표 반대 근거: {' / '.join(cons)}")
    return "\n".join(lines), stats


def human_compare(cfg, w, ai_median):
    path = ROOT / "data" / "human_ratings.csv"
    if not path.exists():
        return None
    by = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):  # rater,candidate,market,fit,competition,investment
            by.setdefault(row["candidate"], []).append(overall({k: float(row[k]) for k in w}, w))
    hum = {c: st.median(v) for c, v in by.items() if c in ai_median}
    if len(hum) < 2:
        return None
    ai = {c: ai_median[c] for c in hum}
    ra, rh = to_rank(ai), to_rank(hum)
    return {"human_median": {c: round(v, 2) for c, v in hum.items()}, "n_raters": max(len(v) for v in by.values()),
            "spearman": spearman(ra, rh), "same_top": min(ra, key=ra.get) == min(rh, key=rh.get)}


def main():
    cfg = load_json(CONFIG)
    w = cfg["ahp"]["criteria"]
    rounds_n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    history, prev, summary = [], {}, ""
    for rn in range(1, rounds_n + 1):
        ratings = {p: ask_round(cfg, p, d, rn, summary, prev.get(p, "")) for p, d in PANEL}
        summary, stats = summarize(cfg, ratings, w)
        ranks = [to_rank({c: overall({k: r[c][k] for k in w}, w) for c in r}) for r in ratings.values()]
        W = kendall_w(ranks)
        history.append({"round": rn, "ratings": ratings, "stats": stats, "kendall_w": W,
                        "mean_iqr": round(st.mean(s["iqr"] for s in stats.values()), 2)})
        prev = {p: {c: {k: r[c][k] for k in w} for c in r} for p, r in ratings.items()}
        print(f"[delphi] 라운드 {rn}: Kendall W={W}, 평균 사분위 범위={history[-1]['mean_iqr']}")

    final = history[-1]["stats"]
    ai_median = {c: v["median"] for c, v in final.items()}
    ahp = [c for c, _ in ahp_rank(w, cfg["ahp"]["scores"])]
    out = {
        "date": today(), "mode": "dry-run" if DRY_RUN else "auto", "panel": [p for p, _ in PANEL], "rounds": history,
        "panel_mode": DELPHI_MODE, "panel_models": {p: model_of(p)[1] for p, _ in PANEL},
        "final_rank": sorted(ai_median, key=lambda c: -ai_median[c]), "ahp_rank": ahp,
        "ahp_spearman": spearman(to_rank(ai_median), {c: i + 1 for i, c in enumerate(ahp)}),
        "human": human_compare(cfg, w, ai_median),
    }
    if not DRY_RUN:  # 시험 모드 결과는 저장하지 않는다
        save_json(ROOT / "data" / "delphi" / f"{out['date']}-{DELPHI_MODE}.json", out)
        save_json(ROOT / "docs" / "data" / "delphi_latest.json", out)
    print(f"[delphi] 최종 순위 {out['final_rank']} / AHP 순위 {ahp} / 순위상관 {out['ahp_spearman']}")
    if out["human"]:
        print(f"[delphi] 조원 평가와 순위상관 {out['human']['spearman']}, 1위 일치 {out['human']['same_top']}")


if __name__ == "__main__":
    main()
