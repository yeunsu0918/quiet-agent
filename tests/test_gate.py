from datetime import datetime, timezone
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from quiet_agent.gate import classify, decide, load_profile
from quiet_agent.state import init_db
import tempfile, os

NOW = datetime.fromisoformat("2026-12-11T09:00:00+09:00")

def _conn():
    d = tempfile.mkdtemp()
    return init_db(Path(d) / "state.db")

def test_duplicate_is_silent():
    conn = _conn()
    prof = load_profile(Path(__file__).resolve().parents[1] / "data/profile_default.yaml")
    ev = {"id": "x", "case_id": "c1", "subject": "안내", "body": "장학금 신청은 12/20까지 포털에서 신청해 주세요."}
    from quiet_agent.facts import extract_facts
    from quiet_agent.state import set_fact
    for k, v in extract_facts(ev).items():
        set_fact(conn, "c1", k, v, "seed", NOW.isoformat())
    cls, facts = classify(ev, {k: v for k, v in extract_facts(ev).items()}, conn)
    assert cls == "DUPLICATE"
    dec = decide(ev, cls, facts, {}, prof, NOW, conn)
    assert dec.decision == "SILENT"

def test_updated_deadline_intervenes():
    conn = _conn()
    prof = load_profile(Path(__file__).resolve().parents[1] / "data/profile_default.yaml")
    ev = {"id": "y", "case_id": "paper_submission", "subject": "마감 변경", "body": "논문 제출 마감 12/19에서 12/15로 변경합니다.", "affects_deadline": True, "conflicts_calendar": True}
    cls, facts = classify(ev, {"deadline": "2026-12-19", "content_hash": "old"}, conn)
    assert cls in ("UPDATED", "CONFLICT")
    dec = decide(ev, cls, facts, {"deadline": "2026-12-19"}, prof, NOW, conn)
    assert dec.decision == "INTERVENE"

def test_rejected_pattern_silences():
    conn = _conn()
    prof = load_profile(Path(__file__).resolve().parents[1] / "data/profile_default.yaml")
    from quiet_agent.state import add_rejected_pattern
    add_rejected_pattern(conn, "time_shift_to>=19:30", "아이 하원 때문에 불가", NOW.isoformat())
    ev = {"id": "z", "case_id": "dinner_plan", "subject": "저녁 변경", "body": "저녁 약속 18:30에서 19:30으로 변경하는 건 어때? 19:30에 만나자.", "affects_calendar": True}
    cls, facts = classify(ev, {}, conn)
    dec = decide(ev, cls, facts, {}, prof, NOW, conn)
    assert dec.decision == "SILENT"
    assert "거절" in dec.reason
