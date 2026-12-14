"""Operational metrics: volume, SLA compliance and resolution time."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from statistics import median

from . import db
from .intake import CATEGORIES
from .workflow import CLOSED


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def compute(reference: datetime | None = None) -> dict:
    ref = reference or db.now()
    rows = [db.row_to_dict(r) for r in db.get_db().execute("SELECT * FROM requests").fetchall()]

    open_reqs = [r for r in rows if r["status"] not in CLOSED]
    decided = [r for r in rows if r["decided_at"]]

    overdue = sorted(
        (r for r in open_reqs if db.parse_ts(r["due_at"]) < ref),
        key=lambda r: r["due_at"],
    )
    on_time = [r for r in decided if db.parse_ts(r["decided_at"]) <= db.parse_ts(r["due_at"])]
    resolution = [_hours(db.parse_ts(r["created_at"]), db.parse_ts(r["decided_at"])) for r in decided]

    by_cat = Counter(r["category"] for r in rows)
    by_status = Counter(r["status"] for r in rows)

    # SLA compliance per team (decided requests only)
    teams: dict[str, dict] = {}
    for r in decided:
        t = teams.setdefault(r["team"], {"team": r["team"], "decided": 0, "on_time": 0, "hours": []})
        t["decided"] += 1
        t["hours"].append(_hours(db.parse_ts(r["created_at"]), db.parse_ts(r["decided_at"])))
        if db.parse_ts(r["decided_at"]) <= db.parse_ts(r["due_at"]):
            t["on_time"] += 1
    team_rows = sorted(
        ({"team": t["team"], "decided": t["decided"],
          "sla_pct": round(100 * t["on_time"] / t["decided"]),
          "median_hours": round(median(t["hours"]), 1)} for t in teams.values()),
        key=lambda t: t["sla_pct"],
    )

    days = [(ref - timedelta(days=i)).date() for i in range(13, -1, -1)]
    created_per_day = Counter(db.parse_ts(r["created_at"]).date() for r in rows)
    daily = [{"date": d.isoformat(), "label": d.strftime("%d %b"), "count": created_per_day.get(d, 0)}
             for d in days]

    approved = by_status.get("approved", 0)
    rejected = by_status.get("rejected", 0)
    return {
        "total": len(rows),
        "open": len(open_reqs),
        "overdue": len(overdue),
        "overdue_list": overdue[:6],
        "sla_pct": round(100 * len(on_time) / len(decided)) if decided else None,
        "median_resolution_hours": round(median(resolution), 1) if resolution else None,
        "approval_rate": round(100 * approved / (approved + rejected)) if approved + rejected else None,
        "by_category": [{"key": k, "label": CATEGORIES[k]["label"], "count": by_cat.get(k, 0)}
                        for k in CATEGORIES if by_cat.get(k)],
        "by_status": dict(by_status),
        "teams": team_rows,
        "daily": daily,
        "ai_share": round(100 * sum(1 for r in rows if r["source"] == "claude") / len(rows)) if rows else 0,
    }
