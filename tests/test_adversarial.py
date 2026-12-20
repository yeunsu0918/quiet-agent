"""적대적 케이스 — 데모 11건 밖에서 게이트가 무너지는지 본다.

심사위원이 던질 법한 입력으로 먼저 찔러 보고(수정 전 16건 중 4건 통과),
실패한 구멍을 facts/gate에서 막은 뒤 같은 케이스를 테스트로 고정했다.
전부 결정론적이며 네트워크·API 키가 필요 없다.
"""
from datetime import datetime
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from quiet_agent.facts import extract_facts
from quiet_agent.gate import classify, decide, load_profile
from quiet_agent.state import init_db, mark_resolved

NOW = datetime.fromisoformat("2026-12-11T09:00:00+09:00")
PROFILE = load_profile(Path(__file__).resolve().parents[1] / "data/profile_default.yaml")


def _run(event, old=None, now=NOW, resolved=False):
    conn = init_db(Path(tempfile.mkdtemp()) / "state.db")
    if resolved:
        mark_resolved(conn, event["case_id"], NOW.isoformat())
    cls, facts = classify(event, old or {}, conn, now=now)
    return cls, decide(event, cls, facts, old or {}, PROFILE, now, conn).decision


def test_ad_with_deadline_word_is_still_noise():
    # '세일 마감 임박' — 마감 단어가 있어도 광고는 광고다.
    ev = {"id": "a1", "case_id": "ad1", "subject": "연말 세일",
          "body": "할인 프로모션 마감 12/12까지! 지금 세일 중입니다."}
    assert _run(ev) == ("NOISE", "SILENT")
    ev2 = {"id": "a2", "case_id": "ad2", "subject": "프로모션 일정 변경",
           "body": "광고 이벤트 안내 일정이 변경됐습니다. 할인 혜택 확인하세요."}
    assert _run(ev2) == ("NOISE", "SILENT")


def test_korean_money_units_feed_budget_gate():
    assert extract_facts({"id": "x", "subject": "",
                          "body": "3만원과 5천원과 1억2천만원"})["amounts"] == [5000, 30000, 120000000]
    # 8만원 제안은 한도 50,000원을 넘으므로 침묵 (만원 표기를 못 읽으면 뚫린다).
    ev = {"id": "a3", "case_id": "b1", "subject": "강의 제안",
          "body": "강의 패키지 8만원 제안합니다. 마감 12/13까지 결제해 주세요.",
          "affects_money": True}
    assert _run(ev)[1] == "SILENT"


def test_korean_time_and_year_date_extraction():
    assert extract_facts({"id": "x", "subject": "",
                          "body": "오후 7시 30분으로 변경, 오전 9시 시작"})["times"] == ["09:00", "19:30"]
    assert extract_facts({"id": "x", "subject": "",
                          "body": "2027년 1월 5일 마감"})["deadline"] == "2027-01-05"


def test_deadline_is_date_near_keyword_not_earliest():
    assert extract_facts({"id": "x", "subject": "",
                          "body": "12/20 회의 자료는 12/25 마감입니다."})["deadline"] == "2026-12-25"
    # 변경 쌍에서는 변경 후 날짜가 새 마감이다.
    assert extract_facts({"id": "x", "subject": "",
                          "body": "논문 제출 마감 12/19에서 12/15로 변경합니다."})["deadline"] == "2026-12-15"


def test_station_location_change_intervenes():
    old = extract_facts({"id": "o", "case_id": "meet1", "subject": "회의",
                         "body": "12/17 14:00 회의 장소는 강남역 카페입니다."})
    ev = {"id": "a6", "case_id": "meet1", "subject": "장소 변경",
          "body": "12/17 14:00 회의 장소가 선릉역 2번 출구로 변경되었습니다.",
          "affects_calendar": True}
    assert _run(ev, old=old) == ("UPDATED", "INTERVENE")


def test_resolved_case_with_time_change_intervenes_again():
    ev = {"id": "a9", "case_id": "meet2", "subject": "회의 시간 변경",
          "body": "12/17 회의가 14:00에서 16:00으로 변경되었습니다.",
          "affects_calendar": True}
    old = {"deadline": None, "times": ["14:00"], "content_hash": "old"}
    assert _run(ev, old=old, resolved=True) == ("UPDATED", "INTERVENE")


def test_past_deadline_silent_even_without_reminder_word():
    ev = {"id": "a10", "case_id": "old1", "subject": "제출 안내",
          "body": "보고서 제출 마감 12/05까지였습니다.", "affects_deadline": True}
    assert _run(ev)[1] == "SILENT"


def test_quiet_hours_lets_tomorrow_meeting_through():
    night = datetime.fromisoformat("2026-12-11T23:00:00+09:00")
    tomorrow = {"id": "a12", "case_id": "meet3", "subject": "내일 회의 변경",
                "body": "12/12 09:00 회의가 08:00으로 변경되었습니다.",
                "affects_calendar": True}
    assert _run(tomorrow, now=night)[1] == "INTERVENE"
    far = {"id": "a13", "case_id": "meet4", "subject": "회의 변경",
           "body": "12/20 14:00 회의가 15:00으로 변경되었습니다.",
           "affects_calendar": True}
    assert _run(far, now=night)[1] == "SILENT"


def test_cancellation_is_not_a_duplicate():
    ev = {"id": "a16", "case_id": "meet5", "subject": "회의 취소",
          "body": "12/12 14:00 회의가 취소되었습니다.", "affects_calendar": True}
    assert _run(ev, old={"times": ["14:00"], "content_hash": "old"})[1] == "INTERVENE"


def test_amount_increase_and_paraphrase_duplicate():
    bill = {"id": "a14", "case_id": "bill", "subject": "요금 변경",
            "body": "월 요금이 45,000원으로 변경됩니다.", "affects_money": True}
    assert _run(bill, old={"amounts": [30000], "content_hash": "old"}) == ("UPDATED", "INTERVENE")
    old = extract_facts({"id": "o", "case_id": "notice", "subject": "공지",
                         "body": "장학금 신청 마감 12/20, 포털 신청 바랍니다."})
    dup = {"id": "a15", "case_id": "notice", "subject": "장학금 안내",
           "body": "장학금 신청은 12/20까지 포털에서 신청해 주세요."}
    assert _run(dup, old=old)[1] == "SILENT"
