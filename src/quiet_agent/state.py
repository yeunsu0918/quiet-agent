"""상태 저장소: SQLite(state.db) + 사람이 읽는 JSON 스냅샷. 스키마 버전 1."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

def root() -> Path:
    import os
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

def db_path() -> Path:
    return root() / "state" / "state.db"

def init_db(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS canonical_facts (
      case_id TEXT, fact_key TEXT, value TEXT, source TEXT, updated_at TEXT,
      PRIMARY KEY (case_id, fact_key));
    CREATE TABLE IF NOT EXISTS decisions (
      id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, case_id TEXT,
      classification TEXT, decision TEXT, reason TEXT, profile TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS artifacts (
      id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, kind TEXT, path TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS approvals (
      id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, action TEXT, status TEXT,
      reason TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS rejected_patterns (
      id INTEGER PRIMARY KEY AUTOINCREMENT, pattern TEXT, reason TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS outbox (
      id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, action TEXT, payload TEXT, status TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS resolved_cases (
      case_id TEXT PRIMARY KEY, resolved_at TEXT, note TEXT);
    """)
    conn.execute("INSERT OR IGNORE INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
    conn.commit()
    return conn

def get_facts(conn, case_id: str) -> dict:
    rows = conn.execute("SELECT fact_key, value FROM canonical_facts WHERE case_id=?", (case_id,)).fetchall()
    out = {}
    for r in rows:
        try:
            out[r["fact_key"]] = json.loads(r["value"])
        except Exception:
            out[r["fact_key"]] = r["value"]
    return out

def set_fact(conn, case_id: str, key: str, value, source: str, now_iso: str):
    conn.execute(
        "INSERT INTO canonical_facts(case_id,fact_key,value,source,updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(case_id,fact_key) DO UPDATE SET value=excluded.value, source=excluded.source, updated_at=excluded.updated_at",
        (case_id, key, json.dumps(value, ensure_ascii=False), source, now_iso))
    conn.commit()

def record_decision(conn, event_id, case_id, classification, decision, reason, profile, now_iso):
    conn.execute("INSERT INTO decisions(event_id,case_id,classification,decision,reason,profile,created_at) VALUES(?,?,?,?,?,?,?)",
                 (event_id, case_id, classification, decision, reason, profile, now_iso))
    conn.commit()

def record_artifact(conn, event_id, kind, path, now_iso):
    conn.execute("INSERT INTO artifacts(event_id,kind,path,created_at) VALUES(?,?,?,?)", (event_id, kind, path, now_iso))
    conn.commit()

def enqueue_approval(conn, event_id, action, now_iso) -> int:
    cur = conn.execute("INSERT INTO approvals(event_id,action,status,reason,created_at) VALUES(?,?, 'pending', '', ?)",
                       (event_id, action, now_iso))
    conn.commit()
    return cur.lastrowid

def set_approval(conn, approval_id: int, status: str, reason: str, now_iso: str):
    conn.execute("UPDATE approvals SET status=?, reason=? WHERE id=?", (status, reason, approval_id))
    conn.commit()

def add_rejected_pattern(conn, pattern: str, reason: str, now_iso: str):
    conn.execute("INSERT INTO rejected_patterns(pattern,reason,created_at) VALUES(?,?,?)", (pattern, reason, now_iso))
    conn.commit()

def list_rejected_patterns(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM rejected_patterns").fetchall()]

def list_past_decisions(conn, case_id: str | None = None, limit: int = 20) -> list[dict]:
    if case_id:
        rows = conn.execute("SELECT * FROM decisions WHERE case_id=? ORDER BY id DESC LIMIT ?", (case_id, limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM decisions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]

def mark_resolved(conn, case_id: str, now_iso: str, note: str = ""):
    conn.execute("INSERT OR REPLACE INTO resolved_cases(case_id,resolved_at,note) VALUES(?,?,?)", (case_id, now_iso, note))
    conn.commit()

def is_resolved(conn, case_id: str) -> bool:
    return conn.execute("SELECT 1 FROM resolved_cases WHERE case_id=?", (case_id,)).fetchone() is not None

def snapshot_json(conn, out_path: Path):
    data = {
        "schema_version": SCHEMA_VERSION,
        "canonical_facts": [dict(r) for r in conn.execute("SELECT * FROM canonical_facts").fetchall()],
        "decisions": [dict(r) for r in conn.execute("SELECT * FROM decisions ORDER BY id").fetchall()],
        "artifacts": [dict(r) for r in conn.execute("SELECT * FROM artifacts ORDER BY id").fetchall()],
        "approvals": [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY id").fetchall()],
        "rejected_patterns": [dict(r) for r in conn.execute("SELECT * FROM rejected_patterns ORDER BY id").fetchall()],
        "resolved_cases": [dict(r) for r in conn.execute("SELECT * FROM resolved_cases").fetchall()],
        "outbox": [dict(r) for r in conn.execute("SELECT * FROM outbox ORDER BY id").fetchall()],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
