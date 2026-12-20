"""Canonical fact 추출 — 결정론적, LLM 없음. 정규식만 사용.

적대적 케이스(tests/test_adversarial.py)에서 드러난 구멍을 막았다:
- '2027년 1월 5일' 같은 연도 포함 날짜를 2026년으로 오인하지 않는다.
- 마감일은 가장 이른 날짜가 아니라 '마감/제출' 키워드에 가장 가까운 날짜다.
  단, '12/19에서 12/15로 변경' 쌍에서는 변경 후 날짜가 마감일이다.
- 금액은 80,000원뿐 아니라 8만원·5천원·1억2천만원도 읽는다.
- 시간은 19:30뿐 아니라 오후 7시 30분·19시30분도 읽는다.
- 장소는 '3층 세미나실'뿐 아니라 '장소가 선릉역 2번 출구로'도 읽는다.
- 취소는 status=cancelled 로 남겨, 같은 시간의 취소 통보가 중복으로
  침묵하지 않게 한다.
"""
from __future__ import annotations
import hashlib
import re
from datetime import date

DATE_RE = re.compile(
    r"(2026|2027)년\s*(\d{1,2})월\s*(\d{1,2})일"
    r"|(2026|2027)[-/](\d{1,2})[-/](\d{1,2})"
    r"|(\d{1,2})월\s*(\d{1,2})일"
    r"|(\d{1,2})/(\d{1,2})"
)
TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")
KOREAN_TIME_RE = re.compile(r"(오전|오후)?\s*(\d{1,2})시\s*(?:(\d{1,2})분)?")
# 억/만/천 단위까지 한 토큰으로 소비해 이중 계산을 막는다.
MONEY_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*억(?:\s*(\d[\d,]*)\s*천\s*만|\s*(\d[\d,]*)\s*만)?\s*원?"
    r"|(\d[\d,]*)\s*만\s*(?:(\d[\d,]*)\s*천\s*)?원"
    r"|(\d[\d,]*)\s*천\s*원"
    r"|(\d[\d,]*)\s*원"
)

def normalize_text(s: str) -> str:
    s = s or ""
    s = re.sub(r"\s+", " ", s).strip().lower()
    # 발신자·시간표기 차이는 내용 동일성 판단에서 제외
    s = re.sub(r"\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}(:\d{2})?", "", s)
    return s

def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode()).hexdigest()[:16]

def _date_spans(text: str) -> list[tuple[str, int, int]]:
    """(ISO 날짜, 시작, 끝) 목록. 등장 순서 유지."""
    out = []
    for m in DATE_RE.finditer(text or ""):
        g = m.groups()
        if g[0]:        # 2027년 1월 5일
            iso = f"{g[0]}-{int(g[1]):02d}-{int(g[2]):02d}"
        elif g[3]:      # 2027-01-05
            iso = f"{g[3]}-{int(g[4]):02d}-{int(g[5]):02d}"
        elif g[6]:      # 1월 5일
            iso = f"2026-{int(g[6]):02d}-{int(g[7]):02d}"
        else:           # 1/5
            iso = f"2026-{int(g[8]):02d}-{int(g[9]):02d}"
        out.append((iso, m.start(), m.end()))
    return out

def extract_dates(text: str) -> list[str]:
    return sorted({iso for iso, _, _ in _date_spans(text)})

def _pick_deadline(body: str, spans: list[tuple[str, int, int]]) -> str | None:
    if not spans:
        return None
    # '12/19에서 12/15로 변경' — 변경 후 날짜가 새 마감이다.
    for (iso_a, _, end_a), (iso_b, start_b, end_b) in zip(spans, spans[1:]):
        between = body[end_a:start_b]
        after = body[end_b:end_b + 12]
        if "에서" in between and ("로" in after[:4] or "으로" in after[:5]):
            if "마감" in body or "제출" in body:
                return iso_b
    # '마감/제출' 키워드에 가장 가까운 날짜 ('12/25 마감', '마감 12/25').
    keywords = [m.start() for m in re.finditer(r"마감|제출", body)]
    if keywords:
        def distance(span):
            iso, start, end = span
            return min(abs(start - k) if k < start else abs(k - end) for k in keywords)
        return min(spans, key=distance)[0]
    return spans[0][0]

def extract_times(text: str) -> list[str]:
    out = {f"{int(h):02d}:{m}" for h, m in TIME_RE.findall(text or "")}
    for ampm, h, minute in KOREAN_TIME_RE.findall(text or ""):
        hour = int(h)
        if hour > 24:
            continue
        if ampm == "오후" and hour < 12:
            hour += 12
        elif ampm == "오전" and hour == 12:
            hour = 0
        out.add(f"{hour:02d}:{int(minute or 0):02d}")
    return sorted(out)

def _num(s: str | None) -> float:
    return float(s.replace(",", "")) if s else 0.0

def extract_money(text: str) -> list[int]:
    out = set()
    for m in MONEY_RE.finditer(text or ""):
        g = m.groups()
        if g[0]:        # X억 [Y천만원 | Y만원]
            value = _num(g[0]) * 100_000_000
            if g[1]:
                value += _num(g[1]) * 10_000_000
            elif g[2]:
                value += _num(g[2]) * 10_000
        elif g[3]:      # X만[Y천]원
            value = _num(g[3]) * 10_000 + _num(g[4]) * 1_000
        elif g[5]:      # X천원
            value = _num(g[5]) * 1_000
        else:           # X원
            value = _num(g[6])
        if value:
            out.add(int(value))
    return sorted(out)

LOCATION_RE = re.compile(r"(\d층\s*[가-힣a-zA-Z0-9]+\s*실)")
# '장소가 선릉역 2번 출구로 변경' / '장소는 강남역 카페입니다' / '장소: 3층 회의실'
LOCATION_LABEL_RE = re.compile(
    r"장소\s*(?:가|는|:)\s*([가-힣a-zA-Z0-9][가-힣a-zA-Z0-9 ]*?)"
    r"(?:으로|로|입니다|이에요|예요|\.|,|$)"
)
STATION_RE = re.compile(r"([가-힣]+역(?:\s*\d번\s*출구)?)")

def extract_location(text: str) -> str | None:
    text = text or ""
    m = LOCATION_LABEL_RE.search(text)
    if m:
        loc = m.group(1).strip()
        # '장소가 변경되었습니다' 같은 서술은 장소가 아니다.
        if loc and not any(w in loc for w in ("변경", "확정", "미정", "추후")):
            return loc.replace(" ", "")
    m = LOCATION_RE.search(text)
    if m:
        return m.group(1).replace(" ", "")
    m = STATION_RE.search(text)
    if m:
        return m.group(1).replace(" ", "")
    return None

def extract_facts(event: dict) -> dict:
    """이벤트에서 canonical facts 추출. 키는 안정적이어야 한다."""
    body = f"{event.get('subject','')} {event.get('body','')}"
    spans = _date_spans(body)
    dates = sorted({iso for iso, _, _ in spans})
    times = extract_times(body)
    money = extract_money(body)
    facts: dict = {"content_hash": content_hash(body)}
    if dates:
        facts["all_dates"] = dates
    # 마감일: '마감/제출'이 있을 때만, 키워드에 가장 가까운 날짜
    if "마감" in body or "제출" in body:
        facts["deadline"] = _pick_deadline(body, spans)
    if times:
        facts["times"] = times
    if money:
        facts["amounts"] = money
    loc = extract_location(body)
    if loc:
        facts["location"] = loc
    if "취소" in body:
        facts["status"] = "cancelled"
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
