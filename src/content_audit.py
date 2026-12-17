"""내용 검증 시험: 이미 저장된 회차(기본 2026-12-03)의 주장들에 내용 검증(content.py)을 다시 적용한다.

판정과 점수는 바꾸지 않고, 결과만 따로 저장한다.
- data/content_audit/<회차>.json
- reports/content_audit_<회차>.md  (주장별: 기존 등급, 내용 검증 결과, 근거 인용문, 반영 시 등급)

사용법
  ROUND=2026-12-03 python src/content_audit.py
  DRY_RUN=1 ROUND=2026-12-03 python src/content_audit.py
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))

import content  # noqa: E402
from article import fetch  # noqa: E402
from common import DRY_RUN, ROOT, load_json, save_json  # noqa: E402

ROUND = os.environ.get("ROUND", "2026-12-03")


def main():
    rnd = load_json(ROOT / "data" / "rounds" / f"{ROUND}.json")
    rows = []
    for f in rnd["factors"]:
        for c in f.get("claims", []):
            pages = [] if DRY_RUN else [p for p in (fetch(s["url"]) for s in c.get("sources", [])[:3]) if p]
            cc = content.check_claim(c, pages)
            rows.append({"factor": f["id"], "text": c.get("text", ""), "numbers": c.get("numbers", []),
                         "status_before": c.get("status", ""), "number_check": c.get("number_check", ""),
                         "opened": len(pages), **cc,
                         "status_after": content.apply(c.get("status", ""), cc["content_check"])})
            print(f"[content] {f['id']}: {c.get('status')} → {cc['content_check']}", flush=True)

    cnt = Counter(r["content_check"] for r in rows)
    changed = sum(r["status_before"] != r["status_after"] for r in rows)
    out = {"round": ROUND, "model": content.MODEL, "n": len(rows), "counts": dict(cnt), "status_changed": changed, "rows": rows}
    if DRY_RUN:
        print(out["counts"])
        return
    save_json(ROOT / "data" / "content_audit" / f"{ROUND}.json", out)

    md = [f"# 내용 검증 시험 — {ROUND} 회차", "",
          f"- 모델: {content.MODEL} (판정 모델 Gemini와 다른 회사)",
          f"- 주장 {len(rows)}건 · 지지 {cnt.get('지지', 0)} · 근거없음 {cnt.get('근거없음', 0)} · 반대 {cnt.get('반대', 0)}"
          f" · 원문없음 {cnt.get('원문없음', 0)} · 미실행 {cnt.get('미실행', 0)}",
          f"- 반영했다면 등급이 바뀌는 주장: {changed}건", "",
          "| 요인 | 기존 등급 | 내용 검증 | 반영 시 | 수치 | 주장 | 근거 인용 / 이유 |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        q = (r["quote"][:120] + "…") if len(r["quote"]) > 120 else r["quote"]
        why = f"“{q}”" if q else r["reason"]
        md.append(f"| {r['factor']} | {r['status_before']} | {r['content_check']} | {r['status_after']} | "
                  f"{', '.join(r['numbers'])} | {r['text']} | {why} |".replace("\n", " "))
    path = ROOT / "reports" / f"content_audit_{ROUND}.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
