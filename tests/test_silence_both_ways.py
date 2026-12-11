"""A. 침묵 정확도 양방향 증명: 중요해 보여도 침묵(S8/S9/S10), 조용해 보여도 개입(S11)."""
import json
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from quiet_agent.gate import classify, decide, load_profile
from quiet_agent.state import init_db
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime.fromisoformat("2026-12-11T09:00:00+09:00")

def _conn():
    return init_db(Path(tempfile.mkdtemp()) / "state.db")

def _load(eid):
    return json.loads((ROOT / f"data/events/{eid}.json").read_text())

def _decide(eid, old=None, seed_loc=None):
    conn = _conn()
    prof = load_profile(ROOT / "data/profile_default.yaml")
    ev = _load(eid)
    old = old or {}
    if seed_loc:
        old["location"] = seed_loc
        old["times"] = ["14:00"]
    cls, facts = classify(ev, old, conn, now=NOW)
    return cls, decide(ev, cls, facts, old, prof, NOW, conn)

def test_s8_past_reminder_silent():
    cls, dec = _decide("ev_s8_past_reminder")
    assert cls == "NOISE" and dec.decision == "SILENT"

def test_s9_spouse_no_impact_silent():
    cls, dec = _decide("ev_s9_spouse_no_impact")
    assert dec.decision == "SILENT", dec.reason

def test_s10_ad_silent():
    cls, dec = _decide("ev_s10_ad_newsletter")
    assert cls == "NOISE" and dec.decision == "SILENT"

def test_s11_quiet_location_intervenes():
    cls, dec = _decide("ev_s11_quiet_location", old={"content_hash": "x"}, seed_loc="3층회의실")
    assert cls == "UPDATED", cls
    assert dec.decision == "INTERVENE", dec.reason

def test_s4c_different_condition_intervenes():
    # D: 거절 후 조건이 다른 제안은 정상 제안된다
    conn = _conn()
    from quiet_agent.state import add_rejected_pattern
    add_rejected_pattern(conn, "time_shift_to>=19:30", "아이 하원 때문에 불가", NOW.isoformat())
    prof = load_profile(ROOT / "data/profile_default.yaml")
    ev = _load("ev_s4c_lunch_shift")
    cls, facts = classify(ev, {}, conn, now=NOW)
    dec = decide(ev, cls, facts, {}, prof, NOW, conn)
    assert dec.decision == "INTERVENE", dec.reason
