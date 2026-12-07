"""⑤ 기록: 회차 결과를 마크다운 보고서(사람 검토용 Issue 본문)와 대시보드 데이터로 만든다."""
from common import DOCS_DATA, REPORTS, ROUNDS, load_json, save_json

ICON = {"반전": "🔄", "강화": "⬆️", "약화": "⬇️", "신규": "🆕", "보류": "⏸️", "변화없음": "–"}


def markdown(cfg, rnd):
    name = {f["id"]: f["name"] for f in cfg["pest"]}
    cname = {c["id"]: c["name"] for c in cfg["candidates"]}
    L = [f"# 환경 변화 감지 보고서 {rnd['round_date']}",
         "", f"- 수집 기간: {rnd['since']} 이후 · 실행 방식: {rnd['mode']}",
         f"- 지표: 출처 {rnd['metrics']['sources']}개 · 확인 {rnd['metrics']['verified']} · 부분확인 {rnd['metrics']['partial']} · "
         f"미확인 {rnd['metrics']['unverified']} · 반전 {rnd['metrics']['reversals']} · 영향도 변경 제안 {rnd['metrics']['level_up_proposed']}",
         f"- 원문 대조: 원문 열람 {rnd['metrics'].get('originals_opened', 0)}건 · 수치 대조 {rnd['metrics'].get('number_checked', 0)}건 (불일치 {rnd['metrics'].get('number_mismatch', 0)}) · 기준일 이전 기사 걸러냄 {rnd['metrics'].get('stale', 0)}건",
         "", "## 1. 요인별 판정", "", "| 요인 | 추세 | 영향도 (브로드컴에 주는 영향) | 검증 | 요약 |", "|---|---|---|---|---|"]
    for f in rnd["factors"]:
        lv = f"{f['level_before']}→**{f['level_after']}**" if f["level_after"] != f["level_before"] else f["level_before"]
        if f.get("level_change_blocked"):
            lv += " (변경 제안은 근거 미확인으로 보류)"
        L.append(f"| {f['id']} {name.get(f['id'], '')} | {ICON.get(f['change'], '')} {f['change']} {f.get('direction', '')} "
                 f"| {lv} | {f['verification']} | {f['summary']} |")
    L += ["", "## 2. 연쇄 영향", ""]
    p = rnd["propagation"]
    for s in p.get("swot", []):
        L.append(f"- SWOT {s['id']}: {s['note']}")
    for c in p.get("candidates", []):
        arrow = c["before"] if c["before"] == c["after"] else f"{c['before']} → **{c['after']}**"
        L.append(f"- 후보 {c['id']} {cname.get(c['id'], '')}: {arrow} — {c['note']}")
    a = p.get("ahp", {})
    if isinstance(a, dict) and a.get("rank_after"):
        L.append(f"- AHP 순위(제안 반영 후): {' > '.join(c for c, _ in a['rank_after'])} "
                 f"(이전: {' > '.join(c for c, _ in a['rank_before'])})")
        s = a["sensitivity"]
        L.append(f"- 민감도: 가중치 ±10% 흔들 때 1위({s['top']}) 유지 비율 {int(s['stability'] * 100)}%"
                 + (f", 뒤집히는 경우: {', '.join(s['flips'])}" if s["flips"] else ""))
    L += ["", f"**전략 수정 방향:** {p.get('strategy', '')}"]
    sc = rnd.get("scenario")
    if sc:
        L += ["", "## 2-1. 시나리오 조기경보", "",
              f"- 현재 위치: **{sc['scenario']} {sc['scenario_name']}** (설비투자 축 {sc['D1']}, 통상 축 {sc['D3']}) · 기준선: {sc['baseline_position']}",
              "", "| 선행지표 | 신호 | 방향 | 검증 | 요약 |", "|---|---|---|---|---|"]
        L += [f"| {i['id']} {i['name']} | {i['status']} | {i['toward']} | {i['verification']} | {i['summary']} |" for i in sc["indicators"]]
        if sc["fit_now"]:
            L.append("- 이 시나리오의 적합도(시나리오 보고서): " + ", ".join(f"{n} {v}점" for n, v in sc["fit_now"].items()))
        L += [f"- 실행 지침: {a}" for a in sc["actions"]]
    L += ["", "## 3. 근거", ""]
    for f in rnd["factors"]:
        ev = f.get("evidence", [])
        if ev:
            L.append(f"**{f['id']} {name.get(f['id'], '')}**")
            L += [f"- [{e['title']}]({e['url']}) ({e.get('domain', '')}, {e.get('date', '')})" for e in ev]
    L += ["", "## 4. 사람 검토", "",
          "요인별로 댓글에 `승인 P4` / `수정 E3 중` / `기각 T2` 형식으로 남겨 주세요. AI 판정과 사람 판정의 일치율을 효과 지표로 씁니다."]
    if rnd.get("unchecked"):
        L.append(f"\n_이번 회차 미점검 요인: {', '.join(rnd['unchecked'])}_")
    return "\n".join(L)


def publish(cfg, rnd):
    md = markdown(cfg, rnd)
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{rnd['round_date']}.md").write_text(md, encoding="utf-8")
    hist = [load_json(p) for p in sorted(ROUNDS.glob("*.json"))]
    save_json(DOCS_DATA / "history.json", hist)
    save_json(DOCS_DATA / "baseline.json", cfg)
    return md
