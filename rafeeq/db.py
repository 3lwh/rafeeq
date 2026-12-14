"""SQLite storage. Plain SQL, no ORM, so every query is easy to read."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    description   TEXT NOT NULL,
    requester     TEXT NOT NULL,
    category      TEXT NOT NULL,
    priority      TEXT NOT NULL,
    team          TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'submitted',
    sla_hours     INTEGER NOT NULL,
    details       TEXT NOT NULL DEFAULT '{}',
    source        TEXT NOT NULL DEFAULT 'rules',
    created_at    TEXT NOT NULL,
    due_at        TEXT NOT NULL,
    decided_at    TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES requests(id),
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL,
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES requests(id),
    at          TEXT NOT NULL,
    channel     TEXT NOT NULL,
    message     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_events_request ON events(request_id);
"""

TS = "%Y-%m-%d %H:%M:%S"


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def fmt(dt: datetime) -> str:
    return dt.strftime(TS)


def parse_ts(s: str | None) -> datetime | None:
    return datetime.strptime(s, TS) if s else None


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    get_db().executescript(SCHEMA)


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    if "details" in d:
        d["details"] = json.loads(d["details"] or "{}")
    return d


def insert_request(*, title, description, requester, category, priority, team,
                   sla_hours, details, source, created_at: datetime | None = None) -> int:
    created = created_at or now()
    due = created + timedelta(hours=sla_hours)
    cur = get_db().execute(
        """INSERT INTO requests (title, description, requester, category, priority, team,
                                 sla_hours, details, source, created_at, due_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, description, requester, category, priority, team, sla_hours,
         json.dumps(details), source, fmt(created), fmt(due)),
    )
    return cur.lastrowid


def add_event(request_id: int, actor: str, kind: str, message: str, at: datetime | None = None) -> None:
    get_db().execute(
        "INSERT INTO events (request_id, at, actor, kind, message) VALUES (?, ?, ?, ?, ?)",
        (request_id, fmt(at or now()), actor, kind, message),
    )


def add_notification(request_id: int, channel: str, message: str, at: datetime | None = None) -> None:
    get_db().execute(
        "INSERT INTO notifications (request_id, at, channel, message) VALUES (?, ?, ?, ?)",
        (request_id, fmt(at or now()), channel, message),
    )


def get_request(request_id: int) -> dict | None:
    row = get_db().execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    return row_to_dict(row) if row else None


def list_requests(status: str | None = None, category: str | None = None,
                  team: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM requests WHERE 1=1", []
    for col, val in (("status", status), ("category", category), ("team", team)):
        if val:
            sql += f" AND {col} = ?"
            args.append(val)
    sql += " ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, due_at"
    return [row_to_dict(r) for r in get_db().execute(sql, args).fetchall()]


def events_for(request_id: int) -> list[dict]:
    rows = get_db().execute("SELECT * FROM events WHERE request_id = ? ORDER BY at, id", (request_id,))
    return [dict(r) for r in rows.fetchall()]


def notifications_for(request_id: int | None = None, limit: int = 50) -> list[dict]:
    if request_id is None:
        rows = get_db().execute("SELECT * FROM notifications ORDER BY at DESC, id DESC LIMIT ?", (limit,))
    else:
        rows = get_db().execute("SELECT * FROM notifications WHERE request_id = ? ORDER BY at, id",
                                (request_id,))
    return [dict(r) for r in rows.fetchall()]
