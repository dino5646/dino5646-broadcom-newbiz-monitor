# 신사업 환경 모니터 (기술경영 11조 AI 도구)

브로드컴 AI 인프라 신사업 발굴 프로젝트를 위한 **의사결정 지원 AI 에이전트**입니다.
한 번 분석하고 끝나는 대신, 외부 환경이 바뀌면 **PEST → SWOT → 신사업 후보 → AHP 순위**까지
영향을 연쇄적으로 추적하고 전략 수정 방향을 제안합니다.

## 구조

| 모듈 | 파일 | 프로젝트 단계 | 하는 일 |
|---|---|---|---|
| ① 수집 | `src/collect.py` | 산업·시장·기술 전망 | 요인별 검색어로 Google News RSS·GDELT에서 기준일 이후 기사 수집 (API 키 불필요) |
| ② 검증 | `src/verify.py`, `src/content.py` | 전 단계 | 주장별로 출처 신뢰도(1차 출처/주요 언론/기타)와 원문의 수치·게시일을 코드가 대조. 내용은 판정과 다른 회사의 AI(gpt-oss-120b)가 근거 문장을 인용하고, 그 문장이 원문에 있는지 코드가 확인. 근거가 약한 변화는 `보류` |
| ③ 판정 | `src/judge.py` | 전망 갱신 | 기준선 대비 변화(변화없음·강화·약화·반전·신규)와 영향도 변경 제안 |
| ④ 연쇄 갱신 | `src/propagate.py` | 기업 분석 → 기회 도출 → 우선순위 | 바뀐 요인 → SWOT·후보·AHP 기준에 전파, AHP 순위 재계산과 가중치 민감도 분석 |
| ⑤ 기록 | `src/report.py` | — | 회차 보고서(`reports/`), 대시보드 데이터(`docs/data/`), 사람 검토용 GitHub Issue |
| ⑥ AI 델파이 | `src/delphi.py` | 우선순위 평가 검증 | 기술·재무·규제·고객·반론 5개 관점 패널의 익명 반복 평가, Kendall W 수렴도, AHP·조원 평가와 순위 상관 |

기준선은 `config/baseline.json` 하나에 모여 있습니다(PEST 16개 요인, SWOT, 신사업 후보 11개, AHP 가중치·점수, 출처 신뢰도 목록).
각 요인의 `links` 가 어떤 SWOT 항목·후보·AHP 기준에 영향을 주는지 정의합니다.

## 설치 (처음 한 번)

1. 이 저장소를 GitHub에 올립니다.
2. **Settings → Secrets and variables → Actions → New repository secret**: `GEMINI_API_KEY` 등록 (내용 검증·AI 델파이에는 `GROQ_API_KEY` 도 등록)
   (Google AI Studio 에서 무료 발급, 결제 등록 불필요. 무료 티어는 분당 호출 수가 작아 1회 실행에 수 분 걸림)
3. (선택) **Variables** 탭에 `GEMINI_MODEL` 등록. 비우면 `gemini-flash-latest` → 안 되면 다음 후보 모델로 자동 전환.
   Claude API를 쓰려면 `GEMINI_API_KEY` 대신 `ANTHROPIC_API_KEY` 를 등록
4. **Settings → Pages**: Source = `Deploy from a branch`, Branch = `main`, 폴더 = `/docs` → 대시보드 공개
5. **Actions** 탭에서 `환경 변화 감지` → `Run workflow` → `dry_run` 체크로 먼저 시험

## 사용

| 할 일 | 방법 |
|---|---|
| 주간 자동 실행 | 매주 월요일 09:07(한국 시간) 자동 실행 → 결과 커밋 + 검토 이슈 생성 |
| 즉시 실행 | Actions → `환경 변화 감지` → Run workflow (일부 요인만: `P4,E3`) |
| 사람 검토 | 생성된 이슈에 `승인 P4` / `수정 E3 중` / `기각 T2` 댓글 |
| AI 델파이 | Actions → `AI 델파이` → Run workflow (라운드 수 지정) |
| 조원 평가 비교 | `data/human_ratings_template.csv` 를 채워 `data/human_ratings.csv` 로 저장 후 델파이 실행 |
| AHP 결과 반영 | `config/baseline.json` 의 `ahp` 를 조의 실제 결과로 교체 |
| 로컬 시험 | `pip install -r requirements.txt` 후 `DRY_RUN=1 python src/main.py` |

## 효과 지표 (보고서 '효과 논의'용)

| 지표 | 위치 |
|---|---|
| 회차별 출처 수, 확인/부분확인/미확인 주장 수, 보류 건수 | `data/rounds/*.json` 의 `metrics` |
| 반전·영향도 변경 제안 수 (사람이 놓칠 변화를 잡았는가) | 같은 곳 |
| AI 판정 vs 조원 검토 일치율 | 검토 이슈 댓글 |
| AHP 1위 유지 비율 (가중치 ±10%) | `propagation.ahp.sensitivity` |
| 델파이 수렴도(Kendall W), AHP·조원 평가와 순위 상관 | `data/delphi/*.json` |
| 사용 모델, LLM 호출 수·토큰 | `metrics.llm_model`, `llm_calls`, `tokens_in/out` |

## 내용 검증 (2026-12-17 추가)

수치·날짜·출처 대조는 숫자가 원문에 '있는지'만 본다. 그래서 주장이 원문 내용과 맞는지 한 단계 더 확인한다.

1. 판정 모델(Gemini)과 다른 회사의 모델(Groq `openai/gpt-oss-120b`)에게 원문 발췌와 주장을 주고, 뒷받침 여부와 근거 문장 인용을 받는다.
2. 코드가 인용문이 원문에 글자 그대로 있는지 확인한다. 없으면 '근거없음'.
3. 반대 → 미확인, 근거없음 → 한 단계 낮춤, 지지 → 그대로. 해석의 최종 승인은 사람이 한다.

- 코드: `src/content.py` (검증), `src/verify.py` (반영), 시험: `tests/test_content.py`
- 지난 회차에 다시 적용: Actions → "내용 검증 시험" → 회차 입력 (결과: `reports/content_audit_<회차>.md`)
- 끄기: 환경변수 `CONTENT_CHECK=0`. 한 번 실행의 호출 상한: `CONTENT_MAX` (기본 30)

## 한계

- 무료 Gemini 티어는 입력 내용이 Google 서비스 개선에 쓰일 수 있음. 공개 뉴스만 다루므로 문제없지만 비공개 자료는 넣지 말 것.

- 특허(KIPRIS) 갱신은 아직 수동(분기별). KIPRIS Plus API 키를 받으면 수집 모듈에 추가 가능.
- 유료 기사는 원문 수치 확인이 안 될 수 있어 `원문접근불가`로 표시됩니다.
- 출처 신뢰도는 도메인 목록 기반이라 재배포 기사(신디케이션)는 낮게 평가될 수 있습니다.
- AI 델파이 패널은 실제 전문가가 아니며, 조원 평가와의 비교로 그 차이를 측정합니다.
- `baseline.json` 의 AHP 점수는 **임시값**입니다. 조의 AHP 결과로 반드시 교체하세요.
- 1회차(2026-11-28)는 자동화 이전의 AI 보조 수동 실행 결과입니다.
