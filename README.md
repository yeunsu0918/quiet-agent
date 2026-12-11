# 챙김 (quiet-agent) — 상태 기반 개입 게이트 개인 비서

> 매일 쏟아지는 메일·알림·일정 변경 중 "내가 실제로 판단해야 하는 새 사실"만 골라
> 근거와 함께 다음 행동을 준비해 두고, 나머지는 조용히 넘기는 개인 비서.

2026 LangChain Personal Agent Hackathon 제출작. 목표는 수상이 아니라
**판단의 정확도와 재현성**이다. 서브에이전트 수, 연동 채널 수, 화면의 화려함에는
가점이 없다는 요강에 따라 겉치레를 걷어내고 게이트·상태·추적에 올인했다.

## 한 줄 요약

감지(detect)와 개입(intervene)을 분리하고, 개입 여부를 상태 기반 게이트로 결정한다.
같은 일을 여러 번 알리지 않고, 이미 처리한 일을 다시 꺼내지 않고,
변화 없는 소식에는 말을 걸지 않는다.

## 빠른 시작 (API 키 없이, 네트워크 불필요)

```bash
git clone <repo> quiet-agent && cd quiet-agent
cp .env.example .env
make setup   # .venv 생성 + 의존성 설치
make demo    # 5개 시나리오 전부 재현
make eval    # precision/recall/중복 억제율
make trace   # 마지막 실행 trace 뷰어
```

결정론: seed 고정, 온도 0, `--now 2026-12-11T09:00:00+09:00` 시계 주입.
`make demo`는 MockLLM으로 동작하며 5개 시나리오 100% 통과를 목표로 한다.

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

## 5개 시나리오 (`make demo`)

| # | 내용 | 기대 |
|---|---|---|
| S1 | 교수 메일 — 논문 마감 12/19→12/15, 형식 변경 | CONFLICT → 개입, 산출물 2개, 승인 대기 1건 |
| S2 | 같은 안내 메일 2시간 뒤 재수신(발신자만 다름) | DUPLICATE → 침묵, 산출물 0 |
| S3 | 어제 승인·회신까지 끝낸 회의 문의 재도착 | RESOLVED → 침묵, 산출물 0 |
| S4 | 저녁 18:30→19:30 제안 거절("아이 하원 때문에 불가") → 같은 조건 재제안 없음 | a 개입 → 거절 반영 → b 침묵 |
| S5 | 동일 묶음을 strict(HIGH/3일) vs relaxed(LOW/14일)로 실행 | 개입 1건 vs 2건, 톤 차이 |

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
