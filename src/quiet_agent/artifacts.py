"""산출물 생성: 일정표 diff, 회신 초안, 체크리스트. 파일로 저장하고 이벤트 ID와 연결."""
from __future__ import annotations
import os
from pathlib import Path

def _root() -> Path:
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

def artifact_dir() -> Path:
    d = _root() / "artifacts"
    d.mkdir(parents=True, exist_ok=True)
    return d

def schedule_diff_text(event: dict, old_facts: dict, new_facts: dict) -> str:
    lines = [f"# 일정 변경표 — {event.get('subject','')} (event {event.get('id')})", ""]
    lines.append("| 항목 | 이전 | 변경 후 |")
    lines.append("|---|---|---|")
    lines.append(f"| 마감일 | {old_facts.get('deadline','—')} | {new_facts.get('deadline','—')} |")
    lines.append(f"| 시간 | {', '.join(old_facts.get('times',[]) or ['—'])} | {', '.join(new_facts.get('times',[]) or ['—'])} |")
    if old_facts.get("location") or new_facts.get("location"):
        lines.append(f"| 장소 | {old_facts.get('location','—')} | {new_facts.get('location','—')} |")
    if new_facts.get("amounts"):
        lines.append(f"| 금액 | — | {new_facts['amounts']}원 |")
    lines.append("")
    lines.append(f"근거: {event.get('source','')} — “{event.get('body','')[:200]}”")
    return "\n".join(lines)

def reply_draft_text(event: dict, new_facts: dict, profile: dict) -> str:
    tone = profile.get("tone", "formal")
    if tone == "casual":
        greeting = "안녕하세요! 메일 잘 받았어요."
        closing = "확인 부탁드려요. 감사합니다!"
    else:
        greeting = "안녕하십니까. 메일 잘 받았습니다."
        closing = "확인 부탁드립니다. 감사합니다."
    body = event.get("body", "")
    lines = [greeting, "",
             f"말씀하신 변경 사항({new_facts.get('deadline','')} 마감, {new_facts.get('times','')}) 확인했습니다.",
             "변경된 일정에 맞춰 준비하겠습니다.", "",
             closing, "",
             f"[초안 — 발송 전 승인 필요 / event {event.get('id')}]"]
    return "\n".join(lines)

def write_artifact_file(event_id: str, kind: str, content: str) -> str:
    p = artifact_dir() / f"{event_id}_{kind}.md"
    p.write_text(content, encoding="utf-8")
    return str(p)
