"""Automation rules: declarative "when X then notify / escalate" rules.

Each rule is plain data, so ops teams can read (and change) the logic without
touching the workflow code. Notifications are recorded in the database and,
if ``RAFEEQ_WEBHOOK_URL`` is set, also POSTed to a webhook (Slack, Teams, n8n…).
"""
from __future__ import annotations

import json
import os
import threading
import urllib.request
from datetime import datetime
from typing import Callable

from . import db

Rule = dict  # {"name", "when": callable(req) -> bool, "channel", "message": callable(req) -> str}

SUBMIT_RULES: list[Rule] = [
    {
        "name": "High-priority IT goes to on-call",
        "when": lambda r: r["category"] in ("it_support", "access") and r["priority"] == "high",
        "channel": "#it-oncall",
        "message": lambda r: f"🚨 High-priority {r['category'].replace('_', ' ')} #{r['id']}: {r['title']}",
    },
    {
        "name": "Large purchases need the finance director",
        "when": lambda r: r["category"] in ("procurement", "expense")
        and (r["details"].get("amount") or 0) >= 5000,
        "channel": "finance-director@company",
        "message": lambda r: f"💰 #{r['id']} needs director sign-off: SAR {r['details']['amount']:,.0f}",
    },
    {
        "name": "Long leave is flagged to HR",
        "when": lambda r: r["category"] == "leave" and (r["details"].get("days") or 0) > 5,
        "channel": "hr-team@company",
        "message": lambda r: f"🗓️ #{r['id']} is a {r['details']['days']}-day leave — check coverage",
    },
    {
        "name": "Low-confidence intake needs a human",
        "when": lambda r: (r["details"].get("confidence") or 0) < 0.4,
        "channel": "#ops-triage",
        "message": lambda r: f"🤔 #{r['id']} couldn't be classified confidently — please triage",
    },
]

TRANSITION_RULES: list[Rule] = [
    {
        "name": "Tell the requester about decisions",
        "when": lambda r: r["status"] in ("approved", "rejected", "needs_info"),
        "channel": "requester",
        "message": lambda r: f"Your request #{r['id']} is now {r['status'].replace('_', ' ')}.",
    },
]


def _post_webhook(payload: dict) -> None:
    url = os.environ.get("RAFEEQ_WEBHOOK_URL")
    if not url:
        return

    def send():
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                         headers={"content-type": "application/json"})
            urllib.request.urlopen(req, timeout=5).close()
        except Exception:
            pass  # webhooks are best-effort

    threading.Thread(target=send, daemon=True).start()


def _run(rules: list[Rule], req: dict, at: datetime | None) -> list[str]:
    fired = []
    for rule in rules:
        try:
            if not rule["when"](req):
                continue
            message = rule["message"](req)
        except (KeyError, TypeError):
            continue
        db.add_notification(req["id"], rule["channel"], message, at=at)
        db.add_event(req["id"], "automation", "automation", f"Rule '{rule['name']}' → {rule['channel']}", at=at)
        _post_webhook({"request_id": req["id"], "channel": rule["channel"], "text": message})
        fired.append(rule["name"])
    return fired


def on_submit(req: dict, at: datetime | None = None) -> list[str]:
    return _run(SUBMIT_RULES, req, at)


def on_transition(req: dict, previous_status: str, at: datetime | None = None) -> list[str]:
    return _run(TRANSITION_RULES, req, at)


def all_rules() -> list[dict]:
    return [{"name": r["name"], "channel": r["channel"], "trigger": trig}
            for trig, rules in (("on submit", SUBMIT_RULES), ("on decision", TRANSITION_RULES))
            for r in rules]
