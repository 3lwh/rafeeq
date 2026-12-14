"""Optional LLM enrichment for intake.

If ``ANTHROPIC_API_KEY`` is set, the request text is sent to Claude with a strict
JSON schema and the answer is merged over the rule-based parse. Any failure
(no key, timeout, bad JSON) silently falls back to the rules, so the app never
depends on a network call to work.
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import date

from .intake import CATEGORIES, ParsedRequest, parse

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = os.environ.get("RAFEEQ_MODEL", "claude-haiku-5-5")

PROMPT = """You classify internal workplace requests for an operations team in Saudi Arabia.
Requests may be in English or Arabic. Reply with ONLY a JSON object with these keys:
category (one of: {cats}), priority ("low" | "normal" | "high"),
title (short English summary, max 70 chars),
start_date and end_date (ISO YYYY-MM-DD or null), days (integer or null),
amount (number in SAR or null).
Today is {today}.

Request:
\"\"\"{text}\"\"\"
"""


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _call_claude(text: str, today: date) -> dict:
    body = {
        "model": DEFAULT_MODEL,
        "max_tokens": 300,
        "messages": [{
            "role": "user",
            "content": PROMPT.format(cats=", ".join(CATEGORIES), today=today.isoformat(), text=text),
        }],
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode(),
        headers={
            "content-type": "application/json",
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
        },
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.load(resp)
    raw = "".join(block.get("text", "") for block in payload.get("content", []))
    start, end = raw.find("{"), raw.rfind("}")
    return json.loads(raw[start:end + 1])


def smart_parse(text: str, today: date | None = None) -> ParsedRequest:
    """Rule-based parse, upgraded by Claude when an API key is configured."""
    today = today or date.today()
    result = parse(text, today)
    if not enabled():
        return result
    try:
        ai = _call_claude(text, today)
    except Exception:  # network, auth, JSON… never block the user
        result.signals.append("AI unavailable — used rules")
        return result

    cat = ai.get("category")
    if cat in CATEGORIES:
        cfg = CATEGORIES[cat]
        result.category, result.category_label = cat, cfg["label"]
        result.team, result.sla_hours = cfg["team"], cfg["sla_hours"]
    if ai.get("priority") in ("low", "normal", "high"):
        result.priority = ai["priority"]
    for key in ("title", "start_date", "end_date", "days", "amount"):
        if ai.get(key) not in (None, ""):
            setattr(result, key, ai[key])
    result.confidence = max(result.confidence, 0.9)
    result.source = "claude"
    result.signals.append("classified by Claude")
    return result
