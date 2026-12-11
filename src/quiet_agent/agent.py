"""Deep Agents 오케스트레이션.
판단은 gate.py(결정론적 규칙)가 하고, Deep Agent는 자료 조회부터
산출물 저장까지의 '작업 완수'를 담당한다. planning(todo)/filesystem/
subagent 중 이 작품이 쓰는 것은 filesystem 도구와 명시적 도구 호출이며,
그 이유는 README에 적는다. MockLLM은 게이트가 만든 계획을 순서대로
실행하는 결정론적 모델이다.
"""
from __future__ import annotations
import json
import os
from pathlib import Path

from langchain_core.tools import tool

from .artifacts import schedule_diff_text, reply_draft_text, write_artifact_file
from .facts import extract_facts as _extract_facts
from .llm import get_model
from .state import record_artifact, enqueue_approval as _enqueue, list_past_decisions, get_facts


def _root() -> Path:
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

def build_tools(ctx: dict):
    conn = ctx["conn"]; profile = ctx["profile"]; event = ctx["event"]
    trace = ctx["trace"]; now_iso = ctx["now_iso"]
    root = _root()

    @tool("read_profile")
    def read_profile() -> str:
        """사용자 프로필(profile.yaml)을 읽는다."""
        trace.log("tool_call", tool="read_profile", event_id=event["id"])
        return json.dumps(profile, ensure_ascii=False)

    @tool("read_state")
    def read_state(case_id: str) -> str:
        """해당 건의 이전 canonical facts를 상태 저장소에서 읽는다."""
        trace.log("tool_call", tool="read_state", event_id=event["id"], case_id=case_id)
        return json.dumps(get_facts(conn, case_id), ensure_ascii=False)

    @tool("read_calendar")
    def read_calendar() -> str:
        """관련 캘린더·마감 목록을 읽는다."""
        trace.log("tool_call", tool="read_calendar", event_id=event["id"])
        files = sorted((root / "data" / "calendar").glob("*.json"))
        out = []
        for f in files:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        return json.dumps(out, ensure_ascii=False)

    @tool("read_event_source")
    def read_event_source(event_id: str) -> str:
        """이벤트 원문을 인용 가능한 형태(source, offset, quote)로 읽는다."""
        trace.log("tool_call", tool="read_event_source", event_id=event_id)
        p = root / "data" / "events" / f"{event_id}.json"
        if not p.exists():
            return json.dumps({"error": f"event file not found: {event_id}"}, ensure_ascii=False)
        data = json.loads(p.read_text(encoding="utf-8"))
        body = data.get("body", "")
        return json.dumps({"source": data.get("source", "data/events"),
                           "offset": 0, "quote": body, "event": data}, ensure_ascii=False)

    @tool("search_past_decisions")
    def search_past_decisions(case_id: str) -> str:
        """과거 승인·거절·수정 결정을 검색한다."""
        trace.log("tool_call", tool="search_past_decisions", event_id=event["id"], case_id=case_id)
        return json.dumps(list_past_decisions(conn, case_id), ensure_ascii=False)

    @tool("read_artifact")
    def read_artifact(path: str) -> str:
        """이미 만든 산출물을 읽는다."""
        trace.log("tool_call", tool="read_artifact", event_id=event["id"], path=path)
        p = Path(path)
        if not p.exists():
            return json.dumps({"error": "not found"}, ensure_ascii=False)
        return p.read_text(encoding="utf-8")

    @tool("extract_facts")
    def extract_facts(event_id: str) -> str:
        """새 이벤트에서 canonical fact를 추출한다."""
        trace.log("tool_call", tool="extract_facts", event_id=event_id)
        return json.dumps(_extract_facts(event), ensure_ascii=False)

    @tool("write_artifact")
    def write_artifact(kind: str, content: str) -> str:
        """산출물(일정표 diff·회신 초안)을 파일로 저장한다."""
        trace.log("tool_call", tool="write_artifact", event_id=event["id"], kind=kind)
        path = write_artifact_file(event["id"], kind, content)
        record_artifact(conn, event["id"], kind, path, now_iso)
        return json.dumps({"path": path}, ensure_ascii=False)

    @tool("enqueue_approval")
    def enqueue_approval(action: str) -> str:
        """외부 영향 행동을 승인 큐에 넣는다. 자동 실행하지 않는다."""
        trace.log("tool_call", tool="enqueue_approval", event_id=event["id"], action=action)
        aid = _enqueue(conn, event["id"], action, now_iso)
        return json.dumps({"approval_id": aid, "status": "pending"}, ensure_ascii=False)

    return [read_profile, read_state, read_calendar, read_event_source,
            search_past_decisions, read_artifact, extract_facts,
            write_artifact, enqueue_approval]


def build_deep_agent(ctx: dict):
    from deepagents import create_deep_agent
    tools = build_tools(ctx)
    system_prompt = (
        "너는 개인 비서 '챙김'의 작업 에이전트다. 판단은 이미 결정론적 게이트가 끝냈다. "
        "너의 일은 주어진 PLAN_JSON의 도구 호출을 순서대로 정확히 실행해 산출물을 저장하고 "
        "승인 큐에 넣는 것이다. 메일 발송·예약 변경·결제를 직접 실행하지 마라. "
        "계획에 없는 도구를 호출하지 마라. 완료 후에는 실행한 도구와 산출물 경로를 한 줄로 요약하라."
    )
    agent = create_deep_agent(model=get_model(), tools=tools, system_prompt=system_prompt)
    return agent


def run_intervention(ctx: dict, decision) -> dict:
    """개입 건에 대해 Deep Agent를 실제로 실행한다. 반환: 산출물·승인 정보."""
    event = ctx["event"]; profile = ctx["profile"]; trace = ctx["trace"]
    old = decision.old_facts; new = decision.facts
    diff = schedule_diff_text(event, old, new)
    draft = reply_draft_text(event, new, profile)
    plan = [
        {"tool": "read_profile", "args": {}},
        {"tool": "read_state", "args": {"case_id": decision.case_id}},
        {"tool": "read_event_source", "args": {"event_id": event["id"]}},
        {"tool": "extract_facts", "args": {"event_id": event["id"]}},
        {"tool": "write_artifact", "args": {"kind": "schedule_diff", "content": diff}},
        {"tool": "write_artifact", "args": {"kind": "reply_draft", "content": draft}},
        {"tool": "enqueue_approval", "args": {"action": "send_reply_draft"}},
    ]
    prompt = (
        f"이벤트 {event['id']}에 개입한다. 판단: {decision.classification} — {decision.reason}\n"
        f"아래 계획을 순서대로 실행하라. 각 도구는 정확히 한 번씩, 순서대로 호출하라.\n"
        f"PLAN_JSON: {json.dumps(plan, ensure_ascii=False)}\n"
    )
    trace.log("agent_start", event_id=event["id"], decision=decision.decision,
              classification=decision.classification, plan=plan)
    agent = build_deep_agent(ctx)
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    trace.log("agent_end", event_id=event["id"],
              output=str(result.get("messages", [])[-1].content) if result.get("messages") else "")
    # 검증: 산출물이 실제로 저장됐는지 확인
    artifacts = list(Path(_root() / "artifacts").glob(f"{event['id']}_*.md"))
    approvals = ctx["conn"].execute(
        "SELECT * FROM approvals WHERE event_id=? ORDER BY id DESC LIMIT 1", (event["id"],)).fetchone()
    return {"artifacts": [str(p) for p in sorted(artifacts)],
            "approval_id": approvals["id"] if approvals else None,
            "approval_status": approvals["status"] if approvals else None}
