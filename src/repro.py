"""재현성 시험: 같은 기사 묶음을 같은 AI에 N번 넣고 판정이 얼마나 똑같이 나오는지 잰다.

기사를 한 번만 수집해 고정(스냅샷)한 뒤, 요인별 판정(judge_factor)을 N번 반복한다.
설정(모델·temperature 0.2·프롬프트)은 실제 운영과 같다.

지표
- 완전 일치율: N번 모두 같은 답을 낸 요인 비율
- 쌍별 일치율: 두 번씩 짝지어 비교했을 때 같은 답 비율
- Fleiss 카파: 우연히 같을 확률을 뺀 일치도 (1=완전 일치, 0=우연 수준)
- 근거 기사 겹침(Jaccard): 판정 근거로 고른 기사 번호가 얼마나 겹치는지
기사가 0건인 요인은 '변화없음'이 당연하므로 일치율을 부풀린다 → 기사 있는 요인만 따로도 계산한다.

사용법
  RUNS=3 SINCE=2026-12-05 python src/repro.py
  DRY_RUN=1 python src/repro.py
"""
import itertools
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))

from collect import collect  # noqa: E402
from common import CONFIG, DRY_RUN, ROOT, load_json, save_json, today  # noqa: E402
from judge import judge_factor  # noqa: E402
from llm import USAGE  # noqa: E402


def fleiss(labels_by_item):
    """labels_by_item: 요인별 [run1, run2, ...] 라벨 목록."""
    items = [l for l in labels_by_item if len(l) >= 2]
    if not items:
        return None
    n = len(items[0])
    cats = sorted({x for l in items for x in l})
    P_i, totals = [], Counter()
    for l in items:
        c = Counter(l)
        totals.update(c)
        P_i.append((sum(v * v for v in c.values()) - n) / (n * (n - 1)))
    P_bar = sum(P_i) / len(P_i)
    N = len(items) * n
    P_e = sum((totals[k] / N) ** 2 for k in cats)
    if P_e >= 1:
        return 1.0 if P_bar >= 1 else 0.0
    return round((P_bar - P_e) / (1 - P_e), 3)


def summarize(rows, key):
    labels = [[r[key] for r in row["runs"]] for row in rows]
    if not labels:
        return {"n": 0}
    full = sum(len(set(l)) == 1 for l in labels) / len(labels)
    pairs = [a == b for l in labels for a, b in itertools.combinations(l, 2)]
    return {"n": len(labels), "full_agree": round(full, 3),
            "pairwise": round(sum(pairs) / len(pairs), 3), "fleiss_kappa": fleiss(labels)}


def jaccard(rows):
    vals = []
    for row in rows:
        for a, b in itertools.combinations([set(r["relevant"]) for r in row["runs"]], 2):
            vals.append(1.0 if not a and not b else len(a & b) / len(a | b))
    return round(sum(vals) / len(vals), 3) if vals else None


def main():
    runs = int(os.environ.get("RUNS", "3"))
    cfg = load_json(CONFIG)
    since = os.environ.get("SINCE") or cfg["meta"]["baseline_date"]
    items = collect(cfg, since)  # 한 번만 수집 → 모든 반복에 같은 기사
    rows = []
    for f in cfg["pest"]:
        its = items.get(f["id"], [])
        row = {"id": f["id"], "name": f["name"], "n_items": len(its), "runs": []}
        for k in range(runs):
            j = judge_factor(cfg, f, its, since)
            row["runs"].append({"change": j.get("change", "?"), "level": j.get("level_after", "?"),
                                "relevant": sorted(i for i in j.get("relevant_items", []) if isinstance(i, int)),
                                "summary": j.get("summary", "")})
            print(f"[repro] {f['id']} #{k + 1}: {row['runs'][-1]['change']} / {row['runs'][-1]['level']}", flush=True)
        rows.append(row)

    with_items = [r for r in rows if r["n_items"] > 0]
    result = {
        "date": today(), "since": since, "runs": runs,
        "model": f"{USAGE.get('provider')}:{USAGE.get('model')}", "temperature": 0.2,
        "all": {"change": summarize(rows, "change"), "level": summarize(rows, "level"), "evidence_jaccard": jaccard(rows)},
        "with_items": {"change": summarize(with_items, "change"), "level": summarize(with_items, "level"),
                       "evidence_jaccard": jaccard(with_items)},
        "factors": rows,
    }
    md = report(result)
    if DRY_RUN:
        print(md)
        return
    save_json(ROOT / "data" / "repro" / f"{result['date']}.json", result)
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / f"repro-{result['date']}.md").write_text(md, encoding="utf-8")
    print(md)


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def report(r):
    L = [f"# 재현성 시험 {r['date']}", "",
         f"- 같은 기사 묶음(기준일 {r['since']} 이후)을 같은 AI({r['model']}, temperature {r['temperature']})에 {r['runs']}번 판정",
         "", "| 범위 | 요인 수 | 변화 판정 완전일치 | 쌍별 일치 | Fleiss κ | 영향도 완전일치 | 근거 기사 겹침 |",
         "|---|---|---|---|---|---|---|"]
    for name, key in (("전체 요인", "all"), ("기사 있는 요인만", "with_items")):
        s = r[key]
        L.append(f"| {name} | {s['change'].get('n', 0)} | {pct(s['change'].get('full_agree'))} | "
                 f"{pct(s['change'].get('pairwise'))} | {s['change'].get('fleiss_kappa', '-')} | "
                 f"{pct(s['level'].get('full_agree'))} | {pct(s['evidence_jaccard'])} |")
    L += ["", "## 요인별", "", "| 요인 | 기사 수 | 변화 판정 | 영향도 |", "|---|---|---|---|"]
    for f in r["factors"]:
        ch = " / ".join(x["change"] for x in f["runs"])
        lv = " / ".join(x["level"] for x in f["runs"])
        flag = "" if len({x["change"] for x in f["runs"]}) == 1 else " ⚠️"
        L.append(f"| {f['id']} {f['name']} | {f['n_items']} | {ch}{flag} | {lv} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
