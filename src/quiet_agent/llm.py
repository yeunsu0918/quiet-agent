"""LLM 선택: OPENAI/ANTHROPIC 키가 있으면 실제 모델(온도 0),
없으면 결정론적 MockLLM. Mock은 게이트가 만든 계획(PLAN_JSON)을
순서대로 실행하는 상태 머신이다 — 자유 추론을 흉내 내지 않는다."""
from __future__ import annotations
import json
import os
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class MockChatModel(BaseChatModel):
    """결정론적 Mock. Human 메시지의 PLAN_JSON을 읽어 다음 도구 호출을 반환한다.

    대화 기록에 ToolMessage가 n개 있으면 계획의 n번째 단계를 실행한다.
    계획이 끝나면 최종 답변을 반환한다. seed/온도 개념이 없다 — 항상 동일 출력.
    """

    @property
    def _llm_type(self) -> str:
        return "mock-deterministic"

    def bind_tools(self, tools, **kwargs):  # type: ignore[override]
        # Mock은 PLAN_JSON으로 도구 호출을 결정하므로 바인딩이 필요 없다.
        # Deep Agents가 bind_tools를 호출해도 그대로 자신을 반환한다.
        return self

    def _extract_plan(self, messages) -> list[dict]:
        for m in reversed(messages):
            content = m.content if isinstance(m.content, str) else ""
            if isinstance(content, str) and "PLAN_JSON:" in content:
                try:
                    raw = content.split("PLAN_JSON:", 1)[1].strip()
                    # PLAN_JSON 뒤에 오는 첫 JSON 배열만 파싱
                    start = raw.find("[")
                    # 대괄호 균형으로 끝 찾기
                    depth = 0
                    end = -1
                    for i, ch in enumerate(raw[start:], start):
                        if ch == "[":
                            depth += 1
                        elif ch == "]":
                            depth -= 1
                            if depth == 0:
                                end = i + 1
                                break
                    return json.loads(raw[start:end])
                except Exception:
                    return []
        return []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        plan = self._extract_plan(messages)
        done = sum(1 for m in messages if isinstance(m, ToolMessage))
        if plan and done < len(plan):
            step = plan[done]
            msg = AIMessage(
                content=f"계획 단계 {done+1}/{len(plan)}: {step.get('tool')} 실행",
                tool_calls=[{
                    "id": f"call_{done}",
                    "name": step["tool"],
                    "args": step.get("args", {}),
                }],
            )
            return ChatResult(generations=[ChatGeneration(message=msg)])
        summary = "완료. 계획된 도구 호출을 모두 실행했고 산출물을 저장했다."
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=summary))])


def get_model():
    """실제 키가 있으면 실제 모델, 없으면 Mock. 환경변수 하나로 전환."""
    if os.environ.get("OPENAI_API_KEY"):
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model="gpt-4o-mini", temperature=0, seed=42)
    if os.environ.get("ANTHROPIC_API_KEY"):
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model="claude-sonnet-4-5", temperature=0)
    return MockChatModel()

def model_name() -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return "openai:gpt-4o-mini (temperature=0)"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic:claude-sonnet-4-5 (temperature=0)"
    return "mock-deterministic (no API key)"
