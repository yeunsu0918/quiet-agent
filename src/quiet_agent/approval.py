"""승인 큐: 외부 영향 행동은 절대 자동 실행하지 않는다.
승인 시에만 outbox에 기록(mock 어댑터, dry-run 표시). 거절 시 패턴으로 승격."""
from __future__ import annotations
import json
import os
from pathlib import Path

def _root() -> Path:
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

def execute_approved(conn, approval_id: int, now_iso: str) -> dict:
    """승인된 것만 실행. 데모에서는 outbox에 기록 + dry-run 표시, 실제 발송 없음."""
    row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if row is None:
        raise ValueError(f"approval {approval_id} not found")
    if row["status"] != "approved":
        raise ValueError(f"approval {approval_id} is not approved (status={row['status']}) — 실행 불가")
    payload = {"event_id": row["event_id"], "action": row["action"], "dry_run": True,
               "note": "mock 어댑터: 실제 메일 발송·예약 변경을 하지 않고 outbox에만 기록"}
    conn.execute("INSERT INTO outbox(event_id,action,payload,status,created_at) VALUES(?,?,?,?,?)",
                 (row["event_id"], row["action"], json.dumps(payload, ensure_ascii=False), "queued", now_iso))
    conn.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
    conn.commit()
    out = _root() / "outbox" / f"{row['event_id']}_{approval_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
