"""판단 게이트 — 이 작품의 심장. 결정론적 규칙 엔진이 우선,
LLM은 사실 추출·문안 작성에만 쓴다. 같은 입력이면 항상 같은 판단."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, time
import re
import yaml
from pathlib import Path

from .facts import extract_facts, days_until

NOISE_WORDS = ["광고", "할인", "이벤트 안내", "뉴스레터", "프로모션", "세일"]

@dataclass
class GateDecision:
    event_id: str
    case_id: str
    classification: str  # NEW/UPDATED/DUPLICATE/RESOLVED/NOISE/CONFLICT
    decision: str  # INTERVENE / SILENT
    reason: str
    counterfactual: str
    facts: dict
    old_facts: dict

def load_profile(path: str | Path) -> dict:
    p = Path(path)
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    data["_name"] = p.stem
    return data

def _in_quiet_hours(now: datetime, quiet: str | None) -> bool:
    if not quiet:
        return False
    try:
        a, b = quiet.split("-")
        ah, am = map(int, a.split(":"))
        bh, bm = map(int, b.split(":"))
        t = now.time()
        start, end = time(ah, am), time(bh, bm)
        if start <= end:
            return start <= t < end
        return t >= start or t < end
    except Exception:
        return False

def _matches_rejected(event: dict, facts: dict, patterns: list[dict]) -> str | None:
    body = f"{event.get('subject','')} {event.get('body','')}"
    for pat in patterns:
        p = pat.get("pattern", "")
        # 패턴 형식: "time_shift_to>=19:30" 또는 자유 텍스트 키워드
        if p.startswith("time_shift_to>="):
            try:
                thresh = p.split(">=", 1)[1].strip()
                for t in facts.get("times", []):
                    if t >= thresh and ("변경" in body or "이동" in body or "연기" in body):
                        return p
            except Exception:
                pass
        elif p and p in body:
            return p
    return None

def classify(event: dict, old_facts: dict, conn, now=None) -> tuple[str, dict]:
    facts = extract_facts(event)
    body = f"{event.get('subject','')} {event.get('body','')}"
    case_id = facts["case_id"]
    # S8: 이미 지난 마감 — 리마인더든 아니든 효력이 없다.
    # 단, 명시 감시(watched) 건은 놓친 마감이므로 침묵하지 않는다.
    if now is not None and facts.get("deadline") and not event.get("watched"):
        from .facts import days_until as _du
        if _du(facts["deadline"], now.date()) is not None and _du(facts["deadline"], now.date()) < 0:
            return "NOISE", facts
    # RESOLVED: 이미 해결된 건 + 새 사실 없음.
    # 해결된 건이라도 시간·장소·금액·취소 같은 실질 변경이 오면 다시 판단한다.
    if conn is not None and case_id and __import__("quiet_agent.state", fromlist=["is_resolved"]).is_resolved(conn, case_id):
        if not old_facts or facts.get("content_hash") == old_facts.get("content_hash"):
            return "RESOLVED", facts
        material = ("deadline", "times", "amounts", "location", "status")
        if not any(k in old_facts and facts.get(k) != old_facts.get(k) for k in material):
            return "RESOLVED", facts
    # NOISE: 광고 문구는 '마감/변경' 단어가 있어도 광고다 ('세일 마감 임박').
    # 명시 감시거나 실제 영향(affects_*)이 표시된 건만 예외로 둔다.
    explicit = bool(event.get("watched") or event.get("affects_deadline")
                    or event.get("affects_calendar") or event.get("affects_money")
                    or event.get("affects_my_schedule"))
    if any(w in body for w in NOISE_WORDS) and not explicit:
        return "NOISE", facts
    if not old_facts:
        return "NEW", facts
    if facts.get("content_hash") == old_facts.get("content_hash"):
        return "DUPLICATE", facts
    # 동일 canonical 사실(마감·시간·금액·장소·상태)인데 발신자만 다르면 DUPLICATE
    # 장소·취소 상태가 다르면 DUPLICATE가 아니다 — S11과 취소 통보가 여기서 잡히면 안 된다
    if facts.get("deadline") == old_facts.get("deadline") and facts.get("times") == old_facts.get("times") \
            and facts.get("amounts") == old_facts.get("amounts") \
            and facts.get("location") == old_facts.get("location") \
            and facts.get("status") == old_facts.get("status"):
        return "DUPLICATE", facts
    # 마감 변경 + 캘린더 충돌이면 CONFLICT, 그 외 변경은 UPDATED
    if facts.get("deadline") and old_facts.get("deadline") and facts["deadline"] != old_facts["deadline"]:
        # 기존 일정과 겹치는지 여부는 호출자가 calendar로 확인; 여기서는 마감 변경 자체를 CONFLICT 후보로
        if event.get("conflicts_calendar"):
            return "CONFLICT", facts
        return "UPDATED", facts
    if facts.get("times") != old_facts.get("times"):
        return "UPDATED", facts
    # S11: 본문 한 줄의 장소 변경 — 제목은 그대로여도 UPDATED
    if facts.get("location") and old_facts.get("location") and facts["location"] != old_facts["location"]:
        return "UPDATED", facts
    if facts.get("location") and not old_facts.get("location") and old_facts:
        return "UPDATED", facts
    return "UPDATED", facts

def decide(event: dict, classification: str, facts: dict, old_facts: dict,
           profile: dict, now: datetime, conn, calendar: list[dict] | None = None) -> GateDecision:
    case_id = facts["case_id"]
    threshold = profile.get("intervention_threshold", "MEDIUM")
    horizon = int(profile.get("deadline_horizon_days", 7))
    quiet = profile.get("quiet_hours")
    budget = profile.get("budget_limit")

    def silent(reason, cf):
        return GateDecision(event["id"], case_id, classification, "SILENT", reason, cf, facts, old_facts)

    def intervene(reason, cf):
        return GateDecision(event["id"], case_id, classification, "INTERVENE", reason, cf, facts, old_facts)

    # 1) 거절 패턴: 영구 반영
    if conn is not None:
        from .state import list_rejected_patterns
        matched = _matches_rejected(event, facts, list_rejected_patterns(conn))
        if matched:
            return silent(f"거절 패턴과 일치({matched}) — 사용자가 거절한 유형의 재제안이라 침묵",
                          "거절 이력이 없었다면 개입했을 건이다")

    # 2) 분류별 침묵 (지난 마감은 classify에 now가 없어도 여기서 잡는다)
    _d = days_until(facts.get("deadline"), now.date())
    if _d is not None and _d < 0 and not event.get("watched"):
        return silent(f"지난 마감({facts.get('deadline')}) — 효력이 없어 재확인 불필요",
                      "마감이 아직 안 지났다면 개입했을 건이다")
    if classification in ("DUPLICATE", "RESOLVED", "NOISE"):
        why = {"DUPLICATE": "이미 같은 내용을 처리·통보함",
               "RESOLVED": "이미 처리·회신 완료된 건",
               "NOISE": "광고·정보성, 판단할 새 사실 없음"}[classification]
        return silent(f"{classification}: {why}", "새 사실이 있었다면 개입했을 건이다")

    # 3) 조용한 시간대: 긴급(마감·일정이 내일까지, 또는 명시 감시)만 예외.
    # 내일 아침 회의가 밤에 바뀌면 조용한 시간대라도 알려야 한다.
    d = days_until(facts.get("deadline"), now.date())
    near_dates = [days_until(x, now.date()) for x in facts.get("all_dates", [])]
    urgent = (d is not None and 0 <= d <= 1) or bool(event.get("watched")) \
        or any(x is not None and 0 <= x <= 1 for x in near_dates)
    if _in_quiet_hours(now, quiet) and not urgent:
        return silent(f"조용한 시간대({quiet})의 비긴급 건", "긴급(마감 24h 이내)이었다면 개입했을 건이다")

    # 4) 예산 초과 '제안' 차단. 이미 내던 금액이 오르는 변경(UPDATED)은
    # 제안이 아니라 판단해야 할 새 사실이라 예산으로 침묵시키지 않는다.
    if budget is not None and facts.get("amounts") \
            and not (classification == "UPDATED" and old_facts.get("amounts")):
        if max(facts["amounts"]) > int(budget):
            return silent(f"예산 초과 제안(최대 {max(facts['amounts'])}원 > 한도 {budget}원)",
                          "예산 안이었다면 개입했을 건이다")

    # 5) 임계값
    # 가족 일정이라도 '내' 캘린더·약속에 영향이 없으면 영향 없음으로 본다(S9).
    # affects_family 단독으로는 개입하지 않고, affects_calendar/affects_my_schedule과 함께일 때만 개입한다.
    affects = bool(event.get("affects_deadline") or event.get("affects_calendar") or event.get("affects_money")
                   or event.get("affects_my_schedule") or facts.get("deadline") or classification == "CONFLICT")
    if threshold == "HIGH":
        if not (classification == "CONFLICT" or bool(event.get("watched")) or (d is not None and d <= horizon)):
            return silent(f"HIGH 임계값: 마감 {d}일 후(기준 {horizon}일 이내)도 아니고 충돌도 아님",
                          "마감이 3일 이내였거나 충돌이었다면 개입했을 건이다")
    elif threshold == "MEDIUM":
        if not (affects or (d is not None and d <= horizon)):
            return silent("MEDIUM 임계값: 마감·일정·금전·가족에 영향 없음",
                          "영향이 있었다면 개입했을 건이다")
    # LOW: NEW/UPDATED/CONFLICT는 모두 개입
    return intervene(
        f"{classification}: 사용자가 판단해야 할 새 사실(마감 {facts.get('deadline') or '—'}, 시간 {facts.get('times') or '—'})",
        "같은 내용의 재수신이었다면 침묵했을 건이다")
