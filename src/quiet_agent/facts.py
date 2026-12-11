"""Canonical fact 추출 — 결정론적, LLM 없음. 정규식만 사용."""
from __future__ import annotations
import hashlib
import re
from datetime import date

DATE_RE = re.compile(r"(2026|2027)[-/](\d{1,2})[-/](\d{1,2})|(\d{1,2})월\s*(\d{1,2})일|(\d{1,2})/(\d{1,2})")
TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")
MONEY_RE = re.compile(r"([\d,]+)\s*원")

def normalize_text(s: str) -> str:
    s = s or ""
    s = re.sub(r"\s+", " ", s).strip().lower()
    # 발신자·시간표기 차이는 내용 동일성 판단에서 제외
    s = re.sub(r"\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}(:\d{2})?", "", s)
    return s

def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode()).hexdigest()[:16]

def extract_dates(text: str) -> list[str]:
    out = []
    for m in DATE_RE.finditer(text or ""):
        if m.group(1):
            out.append(f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}")
        elif m.group(4):
            out.append(f"2026-{int(m.group(4)):02d}-{int(m.group(5)):02d}")
        elif m.group(6):
            out.append(f"2026-{int(m.group(6)):02d}-{int(m.group(7)):02d}")
    return sorted(set(out))

def extract_times(text: str) -> list[str]:
    return sorted({f"{int(h):02d}:{m}" for h, m in TIME_RE.findall(text or "")})

def extract_money(text: str) -> list[int]:
    return sorted({int(x.replace(",", "")) for x in MONEY_RE.findall(text or "")})

LOCATION_RE = re.compile(r"(\d층\s*[가-힣a-zA-Z0-9]+\s*실)")

def extract_location(text: str) -> str | None:
    m = LOCATION_RE.search(text or "")
    return m.group(1).replace(" ", "") if m else None

def extract_facts(event: dict) -> dict:
    """이벤트에서 canonical facts 추출. 키는 안정적이어야 한다."""
    body = f"{event.get('subject','')} {event.get('body','')}"
    dates = extract_dates(body)
    times = extract_times(body)
    money = extract_money(body)
    facts: dict = {"content_hash": content_hash(body)}
    # 마감일: '마감' 근처 날짜를 우선, 없으면 첫 날짜
    if "마감" in body or "제출" in body:
        facts["deadline"] = dates[0] if dates else None
        facts["all_dates"] = dates
    if times:
        facts["times"] = times
    if money:
        facts["amounts"] = money
    loc = extract_location(body)
    if loc:
        facts["location"] = loc
    # 주제 키: 건 식별자. event에 case_id가 있으면 그걸, 없으면 subject 핵심어
    facts["case_id"] = event.get("case_id") or event.get("id")
    facts["kind"] = event.get("kind", "general")
    return facts

def days_until(deadline: str | None, now_date: date) -> int | None:
    if not deadline:
        return None
    try:
        y, m, d = map(int, deadline.split("-"))
        return (date(y, m, d) - now_date).days
    except Exception:
        return None
