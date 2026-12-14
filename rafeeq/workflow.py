"""Approval workflow: a small, explicit state machine with an audit trail."""
from __future__ import annotations

from datetime import datetime

from . import automations, db

# status -> allowed next statuses
TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"in_review", "approved", "rejected", "cancelled"},
    "in_review": {"approved", "rejected", "needs_info", "cancelled"},
    "needs_info": {"in_review", "cancelled"},
    "approved": set(),
    "rejected": set(),
    "cancelled": set(),
}
CLOSED = {"approved", "rejected", "cancelled"}

STATUS_LABELS = {
    "submitted": "Submitted",
    "in_review": "In review",
    "needs_info": "Needs info",
    "approved": "Approved",
    "rejected": "Rejected",
    "cancelled": "Cancelled",
}


class TransitionError(ValueError):
    pass


def submit(parsed: dict, description: str, requester: str, created_at: datetime | None = None) -> int:
    """Create a request from a parsed intake and run the automation rules."""
    details = {k: parsed.get(k) for k in ("start_date", "end_date", "days", "amount") if parsed.get(k)}
    details["signals"] = parsed.get("signals", [])
    details["confidence"] = parsed.get("confidence")
    request_id = db.insert_request(
        title=parsed["title"], description=description, requester=requester,
        category=parsed["category"], priority=parsed["priority"], team=parsed["team"],
        sla_hours=parsed["sla_hours"], details=details, source=parsed.get("source", "rules"),
        created_at=created_at,
    )
    db.add_event(request_id, requester, "submitted",
                 f"Submitted as {parsed['category_label']} · routed to {parsed['team']}", at=created_at)
    automations.on_submit(db.get_request(request_id), at=created_at)
    db.get_db().commit()
    return request_id


def transition(request_id: int, new_status: str, actor: str, comment: str = "",
               at: datetime | None = None) -> dict:
    req = db.get_request(request_id)
    if req is None:
        raise TransitionError("Request not found")
    current = req["status"]
    if new_status not in TRANSITIONS.get(current, set()):
        raise TransitionError(f"Cannot move from {STATUS_LABELS[current]} to "
                              f"{STATUS_LABELS.get(new_status, new_status)}")
    at = at or db.now()
    conn = db.get_db()
    conn.execute("UPDATE requests SET status = ?, decided_at = ? WHERE id = ?",
                 (new_status, db.fmt(at) if new_status in CLOSED else None, request_id))
    msg = f"{STATUS_LABELS[current]} → {STATUS_LABELS[new_status]}"
    if comment:
        msg += f' · "{comment}"'
    db.add_event(request_id, actor, new_status, msg, at=at)
    automations.on_transition(db.get_request(request_id), current, at=at)
    conn.commit()
    return db.get_request(request_id)
