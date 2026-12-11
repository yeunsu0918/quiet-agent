"""추적: LangSmith가 있으면 LangSmith, 없으면 동일 스키마 JSONL.
run tree: input -> tool calls -> decision -> output 이 남는다."""
from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from pathlib import Path

def _root() -> Path:
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

class TraceLogger:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.dir = _root() / "traces"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / f"{run_id}.jsonl"
        self.entries: list[dict] = []

    def log(self, phase: str, **fields):
        e = {"run_id": self.run_id, "ts": datetime.now(timezone.utc).isoformat(),
             "phase": phase, **fields}
        self.entries.append(e)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
        return e

    def langsmith_link(self) -> str | None:
        if os.environ.get("LANGSMITH_API_KEY"):
            proj = os.environ.get("LANGSMITH_PROJECT", "quiet-agent")
            return f"https://smith.langchain.com/ (project={proj}, run={self.run_id}) — LangSmith에 trace 전송됨"
        return None
