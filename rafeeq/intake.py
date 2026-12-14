"""Natural-language intake: turn a free-text request into a structured ticket.

Works fully offline with a transparent rule-based parser (English + Arabic).
If an LLM is configured (see ``llm.py``) its answer is merged on top, but the
rule-based result is always available as a fallback.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta

# --------------------------------------------------------------------------
# Categories: keywords (EN + AR), the team that approves them and the SLA.
# --------------------------------------------------------------------------
CATEGORIES: dict[str, dict] = {
    "leave": {
        "label": "Leave request",
        "team": "HR",
        "sla_hours": 48,
        "keywords": ["leave", "vacation", "day off", "days off", "time off", "holiday",
                     "sick", "annual leave", "off work", "إجازة", "اجازة", "عطلة", "مرضية"],
    },
    "it_support": {
        "label": "IT support",
        "team": "IT Service Desk",
        "sla_hours": 8,
        "keywords": ["laptop", "computer", "pc", "printer", "wifi", "wi-fi", "internet",
                     "vpn", "email not", "outlook", "crash", "~broken", "~not working",
                     "~error", "screen", "keyboard", "mouse", "~slow", "password reset", "teams call",
                     "حاسب", "لابتوب", "طابعة", "انترنت", "شبكة", "~عطل", "~خربان"],
    },
    "access": {
        "label": "System access",
        "team": "IT Security",
        "sla_hours": 24,
        "keywords": ["access", "permission", "account", "login", "credentials", "jira",
                     "github", "sap", "erp", "crm", "admin rights", "shared drive",
                     "صلاحية", "صلاحيات", "حساب", "دخول"],
    },
    "procurement": {
        "label": "Purchase request",
        "team": "Procurement",
        "sla_hours": 72,
        "keywords": ["buy", "purchase", "order", "license", "licence", "subscription",
                     "monitor", "equipment", "software", "quote", "vendor",
                     "شراء", "طلب شراء", "ترخيص", "اشتراك"],
    },
    "expense": {
        "label": "Expense claim",
        "team": "Finance",
        "sla_hours": 72,
        "keywords": ["reimburse", "reimbursement", "expense", "receipt", "claim",
                     "taxi", "uber", "careem", "flight", "hotel", "travel", "per diem",
                     "مصروف", "مصاريف", "فاتورة", "تعويض", "سفر"],
    },
    "facilities": {
        "label": "Facilities",
        "team": "Facilities",
        "sla_hours": 24,
        "keywords": [" ac ", "air conditioning", "desk", "chair", "~room", "lamp", "light",
                     "parking", "badge", "cleaning", "leak", "meeting room",
                     "مكيف", "تكييف", "مكتب", "كرسي", "موقف", "بطاقة", "غرفة الاجتماعات"],
    },
}
DEFAULT_CATEGORY = "hr_general"
CATEGORIES[DEFAULT_CATEGORY] = {
    "label": "General request",
    "team": "Operations",
    "sla_hours": 48,
    "keywords": [],
}

URGENT_WORDS = ["urgent", "asap", "immediately", "critical", "emergency", "blocked",
                "can't work", "cannot work", "down", "today", "عاجل", "ضروري", "حالاً", "طارئ"]
LOW_WORDS = ["whenever", "no rush", "not urgent", "low priority", "when possible", "مو مستعجل"]

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "a couple of": 2, "a few": 3}


@dataclass
class ParsedRequest:
    category: str
    category_label: str
    team: str
    sla_hours: int
    priority: str
    title: str
    start_date: str | None = None
    end_date: str | None = None
    days: int | None = None
    amount: float | None = None
    confidence: float = 0.0
    signals: list[str] = field(default_factory=list)
    source: str = "rules"

    def to_dict(self) -> dict:
        return asdict(self)


def _score_categories(text: str) -> tuple[str, float, list[str]]:
    """Strong keywords score 1, generic ones (prefixed "~", e.g. "broken") score 0.5."""
    best, best_score, best_hits = DEFAULT_CATEGORY, 0.0, []
    for key, cfg in CATEGORIES.items():
        score, hits = 0.0, []
        for kw in cfg["keywords"]:
            weak = kw.startswith("~")
            word = kw.lstrip("~")
            if word in text:
                score += 0.5 if weak else 1.0
                hits.append(word.strip())
        if score > best_score:
            best, best_score, best_hits = key, score, hits
    return best, best_score, best_hits


def _priority(text: str) -> tuple[str, list[str]]:
    hits = [w for w in URGENT_WORDS if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)]
    if hits:
        return "high", hits
    low = [w for w in LOW_WORDS if w in text]
    if low:
        return "low", low
    return "normal", []


def _next_weekday(today: date, weekday: int) -> date:
    delta = (weekday - today.weekday()) % 7 or 7
    return today + timedelta(days=delta)


def _parse_date_token(tok: str, today: date) -> date | None:
    tok = tok.strip().lower().rstrip(".,")
    if tok in ("today", "اليوم"):
        return today
    if tok in ("tomorrow", "بكرة", "غدا", "غداً"):
        return today + timedelta(days=1)
    if tok in WEEKDAYS:
        return _next_weekday(today, WEEKDAYS.index(tok))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", tok)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", tok)
    if m:  # day/month (Saudi convention)
        d, mo = int(m[1]), int(m[2])
        y = int(m[3]) if m[3] else today.year
        y = y + 2000 if y < 100 else y
        try:
            out = date(y, mo, d)
        except ValueError:
            return None
        if not m[3] and out < today:
            out = date(y + 1, mo, d)
        return out
    m = re.fullmatch(r"(\d{1,2})\s*([a-z]{3})[a-z]*", tok) or re.fullmatch(r"([a-z]{3})[a-z]*\s*(\d{1,2})", tok)
    if m:
        a, b = m[1], m[2]
        day, mon = (int(a), b) if a.isdigit() else (int(b), a)
        if mon in MONTHS:
            out = date(today.year, MONTHS[mon], day)
            return out if out >= today else date(today.year + 1, MONTHS[mon], day)
    return None


DATE_TOKEN = (r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{1,2}\s*[a-z]{3,9}|[a-z]{3,9}\s*\d{1,2}"
              r"|today|tomorrow|" + "|".join(WEEKDAYS) + ")")


def _dates(text: str, today: date) -> tuple[date | None, date | None, int | None, list[str]]:
    signals: list[str] = []
    start = end = None
    days = None

    rng = re.search(rf"(?:from\s+)?{DATE_TOKEN}\s*(?:to|until|till|-|–)\s*{DATE_TOKEN}", text)
    if rng:
        start, end = _parse_date_token(rng[1], today), _parse_date_token(rng[2], today)
        if start and end:
            signals.append(f"date range '{rng[0].strip()}'")

    m = re.search(r"(\d+|" + "|".join(WORD_NUMBERS) + r")\s*(?:working\s+)?days?", text)
    if m:
        raw = m[1]
        days = int(raw) if raw.isdigit() else WORD_NUMBERS[raw]
        signals.append(f"duration '{m[0]}'")

    if not start:
        if "next week" in text or "الأسبوع الجاي" in text or "الاسبوع القادم" in text:
            start = _next_weekday(today, 6)  # Sunday: start of the Saudi work week
            signals.append("'next week'")
        else:
            single = re.search(rf"(?:on|from|starting|for)\s+{DATE_TOKEN}", text) or \
                re.search(r"(?<!\w)(today|tomorrow)(?!\w)", text)
            if single:
                start = _parse_date_token(single[1], today)
                if start:
                    signals.append(f"date '{single[1]}'")

    if days is None:
        ar = re.search(r"(\d+)\s*(?:أيام|ايام|يوم)|(يومين)", text)
        if ar:
            days = int(ar[1]) if ar[1] else 2
            signals.append(f"duration '{ar[0]}'")

    if start and not end and days:
        end = start + timedelta(days=days - 1)
    if start and end and not days:
        days = (end - start).days + 1
    return start, end, days, signals


def _amount(text: str) -> tuple[float | None, list[str]]:
    m = re.search(r"(?:sar|sr|ريال)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:sar|sr|riyals?|ريال)", text)
    if not m:
        return None, []
    raw = (m[1] or m[2]).replace(",", "")
    try:
        return float(raw), [f"amount '{m[0].strip()}'"]
    except ValueError:
        return None, []


def _title(text: str, label: str) -> str:
    first = re.split(r"[.!?\n]", text.strip(), maxsplit=1)[0].strip()
    if len(first) > 70:
        first = first[:67].rsplit(" ", 1)[0] + "…"
    return first[:1].upper() + first[1:] if first else label


def parse(text: str, today: date | None = None) -> ParsedRequest:
    """Parse a free-text request with transparent, testable rules."""
    today = today or date.today()
    original = text or ""
    low = " " + original.lower() + " "

    category, score, cat_hits = _score_categories(low)
    priority, pri_hits = _priority(low)
    start, end, days, date_signals = _dates(low, today)
    amount, amt_signals = _amount(low)

    # Light disambiguation: money mentioned + travel words → expense
    if amount and category in (DEFAULT_CATEGORY, "procurement") and any(
            w in low for w in ("reimburse", "receipt", "claim", "taxi", "flight", "hotel")):
        category = "expense"

    cfg = CATEGORIES[category]
    signals = [f"keyword '{h}'" for h in cat_hits] + [f"priority '{p}'" for p in pri_hits] \
        + date_signals + amt_signals
    confidence = min(0.95, 0.35 + 0.2 * score + (0.1 if date_signals or amt_signals else 0))
    if category == DEFAULT_CATEGORY:
        confidence = 0.3

    return ParsedRequest(
        category=category,
        category_label=cfg["label"],
        team=cfg["team"],
        sla_hours=cfg["sla_hours"],
        priority=priority,
        title=_title(original, cfg["label"]),
        start_date=start.isoformat() if start else None,
        end_date=end.isoformat() if end else None,
        days=days,
        amount=amount,
        confidence=round(confidence, 2),
        signals=signals,
    )
