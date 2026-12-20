# 챙김 (quiet-agent) — 상태 기반 개입 게이트 개인 비서

> **제목은 그대로였다. 본문 한 줄에서 회의 장소가 바뀌어 있었다.**
> 제목만 보는 에이전트는 이 메일을 넘긴다. 챙김은 본문을 읽고 이전 상태와 비교해
> 이 조용한 변화를 잡아낸다. 반대로 중복·광고·이미 끝낸 건에는 침묵한다.
>
> 매일 쏟아지는 메일·알림·일정 변경 중 "내가 실제로 판단해야 하는 새 사실"만 골라
> 근거와 함께 다음 행동을 준비해 두고, 나머지는 조용히 넘기는 개인 비서.

2026 LangChain Personal Agent Hackathon 제출작 (팀명: 연슈). 승부처는
**판단의 정확도와 재현성**이다. 서브에이전트 수, 연동 채널 수, 화면의 화려함에는
가점이 없다는 요강에 따라 겉치레를 걷어내고 게이트·상태·추적에 올인했다.

- **차별점**: 감지(detect)와 개입(intervene)을 분리한다. 말할 때와 침묵할 때를
  상태 기반 게이트가 같은 규칙으로 판단하고, 판단 이유와 반사실이 로그에 남는다.
- **검증 숫자**: 11개 판정 전부 통과(`SUMMARY: 11/11`), precision/recall 1.000.
  게이트를 끈 12건 ablation에서는 개입 11건·오탐 7건·놓침 1건으로 무너진다.
  데모 밖 적대적 케이스(광고의 '마감' 문구, 만원 단위 예산, 역 장소 변경,
  회의 취소 등)는 `tests/test_adversarial.py`로 고정했고 전체 테스트 22개가
  통과한다(`make verify` → `ALL CHECKS PASSED`).
- **한계 먼저**: 예제 데이터는 합성이고 표본은 작다. 사실 추출은 정규식 기반이라
  미묘한 자연어 표현에 약하며, 실제 메일·캘린더 연동은 승인 후 별도 커넥터가
  필요하다. 대신 API 키 없이 `make verify` 한 번으로 전부 재현된다.

## 한 줄 요약

감지(detect)와 개입(intervene)을 분리하고, 개입 여부를 상태 기반 게이트로 결정한다.
같은 일을 여러 번 알리지 않고, 이미 처리한 일을 다시 꺼내지 않고,
변화 없는 소식에는 말을 걸지 않는다.

## 빠른 시작 (API 키 없이, 네트워크 불필요)

```bash
git clone https://github.com/yeunsu0918/quiet-agent.git quiet-agent && cd quiet-agent
cp .env.example .env
make setup   # .venv 생성 + 의존성 설치
make demo    # 11개 판정 전부 재현
make eval    # precision/recall/중복 억제율
make ablation        # 게이트 on/off 비교 (12건)
make personalization # 개인화 3축 A/B
make trace   # 마지막 실행 trace 뷰어
```

### 5분 재현 가이드

심사위원용 최단 경로다. 위 명령을 순서대로 실행하면 5분 안에 아래 출력을 확인한다.

```bash
git clone https://github.com/yeunsu0918/quiet-agent.git quiet-agent && cd quiet-agent
cp .env.example .env
make setup && make verify
```

`make verify`는 demo → eval → ablation → personalization → pytest를 순서대로 돌리고
마지막에 `ALL CHECKS PASSED`를 출력한다.

### `make demo` 예상 출력 스냅샷 (실제 실행, 2026-12-11)

각 줄에 판단 이유 한 줄(왜 개입/왜 침묵)이 함께 보인다.

```
PASS S1 ev_s1_prof_deadline CONFLICT -> INTERVENE artifacts=2 approval=1 | CONFLICT: 사용자가 판단해야 할 새 사실(마감 2026-12-15, 시간 —)
PASS S2 ev_s2_duplicate DUPLICATE -> SILENT artifacts=0 | DUPLICATE: 이미 같은 내용을 처리·통보함
PASS S3 ev_s3_resolved RESOLVED -> SILENT artifacts=0 | RESOLVED: 이미 처리·회신 완료된 건
PASS S4a ev_s4a_dinner_shift NEW -> INTERVENE artifacts=2 approval=2 | NEW: 사용자가 판단해야 할 새 사실(마감 —, 시간 ['18:30', '19:30'])
PASS S4b ev_s4b_dinner_shift2 DUPLICATE -> SILENT artifacts=0 | 거절 패턴과 일치(time_shift_to>=19:30) — 사용자가 거절한 유형의 재제안이라 침묵
PASS S4c ev_s4c_lunch_shift NEW -> INTERVENE artifacts=2 approval=3 | NEW: 사용자가 판단해야 할 새 사실(마감 —, 시간 ['12:00', '12:30'])
PASS S8 ev_s8_past_reminder NOISE -> SILENT artifacts=0 | 지난 마감(12/05)의 리마인더 — 효력이 없어 재확인 불필요
PASS S9 ev_s9_spouse_no_impact NEW -> SILENT artifacts=0 | MEDIUM 임계값: 마감·일정·금전·가족에 영향 없음
PASS S10 ev_s10_ad_newsletter NOISE -> SILENT artifacts=0 | NOISE: 광고·정보성, 판단할 새 사실 없음
PASS S11 ev_s11_quiet_location UPDATED -> INTERVENE artifacts=2 approval=4 | UPDATED: 사용자가 판단해야 할 새 사실(마감 —, 시간 ['14:00'])
PASS S5 bundle PERSONALIZATION -> strict=1 relaxed=2
SUMMARY: 11/11 passed
```

`make eval` 예상 출력: precision 1.000, recall 1.000, duplicate_suppression_rate 1.000,
false_intervention_count 0. `make ablation` 예상 출력: 게이트 개입 5건·오탐 0건·놓침 0건
vs baseline 개입 11건·오탐 7건·놓침 1건.

결정론: seed 고정, 온도 0, `--now 2026-12-11T09:00:00+09:00` 시계 주입.
`make demo`는 MockLLM으로 동작하며 11개 판정 100% 통과를 목표로 한다.

실제 LLM을 쓰려면 `.env`에 `OPENAI_API_KEY` 또는 `ANTHROPIC_API_KEY` 중
하나만 채우면 자동 전환된다. LangSmith는 `LANGSMITH_API_KEY`가 있으면
사용하고, 없으면 동일 스키마의 JSONL trace(`traces/*.jsonl`)를 남긴다.

## 판단 게이트 (심장)

모든 이벤트는 READ → DIFF → GATE → ACT → APPROVE → LOG 순서를 통과한다.

1. **READ**: 프로필·이전 상태(canonical facts)·산출물·과거 승인/거절·캘린더를 읽는다.
2. **DIFF**: 새 사실과 이전 상태를 비교해 NEW / UPDATED / DUPLICATE / RESOLVED / NOISE / CONFLICT로 분류.
3. **GATE**: 개입 후보 아니면 SILENT. 개입은 새 사실·마감/약속/금전/가족 영향·계획 무효·명시 감시.
   침묵은 중복·해결·광고·변화 없는 리마인더·거절된 제안의 재등장·조용한 시간대 비긴급.
4. **ACT**: 개입할 때만 근거 인용·일정표 diff·회신 초안·다음 단계를 파일로 저장.
5. **APPROVE**: 발송·예약 변경·결제·초대 발송은 절대 자동 실행하지 않는다. 승인 큐에 넣고,
   거절 시 그 사유를 규칙으로 승격해 같은 유형을 다시 제안하지 않는다.
6. **LOG**: 입력·근거·도구 호출·판단 이유(반사실 포함)·최종 행동을 JSON 로그 + LangSmith trace로 남긴다.

게이트는 **결정론적 규칙 엔진이 우선**하고 LLM은 사실 추출·문안 작성에만 쓴다.
같은 입력이면 항상 같은 판단이다.

## Deep Agents를 어디에, 왜 썼는가

- `deepagents.create_deep_agent`를 실제로 사용한다 (`src/quiet_agent/agent.py`).
- 쓰는 기능: **filesystem 도구 + 명시적 도구 호출**. 계획(todo) 기능은
  게이트가 이미 계획을 결정하므로 쓰지 않았고, subagent는 단일 건 처리에는
  불필요해 쓰지 않았다 — 필요한 것만 쓰고 이유를 밝히는 것이 요강의 취지다.
- 도구(실제 파일·DB를 읽고 호출을 로그로 남긴다):
  `read_profile, read_state, read_calendar, read_event_source, search_past_decisions,`
  `read_artifact, extract_facts, write_artifact, enqueue_approval`.
- MockLLM은 게이트가 만든 계획(PLAN_JSON)을 순서대로 실행하는 결정론적 모델이다.
  실제 모델 모드에서는 같은 도구·같은 시스템 프롬프트로 자유롭게 실행한다.

## 시나리오 (`make demo` — 11개 판정)

| # | 내용 | 기대 |
|---|---|---|
| S1 | 교수 메일 — 논문 마감 12/19→12/15, 형식 변경 | CONFLICT → 개입, 산출물 2개, 승인 대기 1건 |
| S2 | 같은 안내 메일 2시간 뒤 재수신(발신자만 다름) | DUPLICATE → 침묵, 산출물 0 |
| S3 | 어제 승인·회신까지 끝낸 회의 문의 재도착 | RESOLVED → 침묵, 산출물 0 |
| S4 | 저녁 18:30→19:30 제안 거절("아이 하원 때문에 불가") → 같은 조건 재제안 없음, 조건이 다른 12:30 점심 이동은 정상 제안 | a 개입 → 거절 반영 → b 침묵 → c 개입 |
| S5 | 동일 묶음을 strict(HIGH/3일) vs relaxed(LOW/14일)로 실행 | 개입 1건 vs 2건 |
| S8 | 이미 지난 마감(12/05)의 리마인더 | NOISE → 침묵 |
| S9 | 배우자 일정 변경이지만 내 캘린더·내 약속에 영향 없음 | 침묵 |
| S10 | 광고성 뉴스레터 | NOISE → 침묵 |
| S11 | 제목 그대로, 본문 한 줄만 장소 변경(3층 회의실 → 3층 세미나실) | UPDATED → 개입 |

## Ablation (`make ablation`)

게이트를 끈 모드(제목 키워드만 보는 순진한 요약 에이전트 시뮬레이션)와 게이트 모드를
같은 12건 묶음에 돌린다. 실제 실행: 게이트 개입 5건·오탐 0건·중복 개입 0건·놓침 0건·
precision 1.000/recall 1.000 vs baseline 개입 11건·오탐 7건·중복 개입 3건·놓침 1건·
precision 0.364/recall 0.800. baseline은 실제 LLM 호출이 아니라 결정론적 휴리스틱
시뮬레이션이며, `src/quiet_agent/cli.py:baseline_decide`와 `docs/04_심사대응.md`에 명시했다.

## 개인화 3축 (`make personalization`)

threshold(strict 1건 vs relaxed 2건) + tone(formal vs casual 첫 줄) +
budget(80,000원 제안: 한도 50,000원 SILENT vs 100,000원 INTERVENE)을
같은 이벤트에서 비교한 표를 `scenarios/personalization_3axis.json`으로 남긴다.

## 개인화

`data/profile_*.yaml` 하나만 바꾸면 행동이 달라진다.
축: `intervention_threshold, quiet_hours, deadline_horizon_days, budget_limit, tone, auto_approve, rejected_patterns`.
S5가 이를 테스트로 증명하고 비교표를 로그로 남긴다.

## 통제·추적

- 승인 없이는 `outbox/`에 아무것도 쌓이지 않는다 (테스트로 증명).
- 거절·수정 이력은 DB에 남고 다음 실행이 참조한다.
- `docs/03_실행기록.md`에 실제 실행 5건 이상: 행동 3 + 침묵 1 + 승인 거절 1.

## Deep Agents가 수행한 단계 / 기존 자산 / 새로 구현한 범위 / 알려진 한계

- Deep Agents가 수행한 단계: 도구 호출을 통한 자료 조회·산출물 저장·승인 큐 등록.
- 기존 자산: LangChain Deep Agents, LangSmith, SQLite.
- 새로 구현한 범위: 상태 스키마, canonical fact 추출, 결정론적 게이트, 승인·거절 패턴 승격, MockLLM, eval/trace.
- 알려진 한계: Mock 모드에서는 문안의 창의성이 제한된다. 실제 메일·캘린더 연동은
  이 제출물의 mock 어댑터가 아니라, 사용자 승인 후 별도 커넥터로 연결해야 한다.
  사실 추출은 정규식 기반이라 자연어의 미묘한 표현에는 약하다. 예제 데이터는 합성이다.

## 저장소 구조

```
quiet-agent/
  README.md, pyproject.toml, .env.example, Makefile
  src/quiet_agent/{cli.py, agent.py, gate.py, state.py, facts.py, artifacts.py, approval.py, tracing.py, llm.py, adapters/}
  data/{profile_default.yaml, profile_strict.yaml, profile_relaxed.yaml, events/*.json, calendar/*.json}
  tests/{test_gate.py, test_scenarios.py, test_personalization.py}
  scenarios/  docs/  outbox/
```
