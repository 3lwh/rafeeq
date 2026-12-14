"""Rafeeq — an AI-first internal requests & approvals hub."""
from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for

from . import analytics, automations, db, llm, workflow
from .intake import CATEGORIES

__version__ = "1.0.0"

DEMO_USERS = ["Sara Al-Qahtani", "Faisal Al-Dossary", "Noura Al-Otaibi", "Omar Al-Harbi", "Lama Al-Shehri"]
APPROVER = "Ops Manager"


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("RAFEEQ_SECRET", "dev-only-change-me"),
        DATABASE=os.environ.get("RAFEEQ_DB", str(Path(app.instance_path) / "rafeeq.sqlite3")),
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    app.teardown_appcontext(db.close_db)
    with app.app_context():
        db.init_db()

    @app.context_processor
    def globals_():
        return {"STATUS_LABELS": workflow.STATUS_LABELS, "CATEGORIES": CATEGORIES,
                "AI_ENABLED": llm.enabled(), "VERSION": __version__}

    @app.template_filter("hours_left")
    def hours_left(due: str) -> str:
        delta = (db.parse_ts(due) - db.now()).total_seconds() / 3600
        if delta < 0:
            late = abs(delta)
            return f"{late:.0f}h overdue" if late < 48 else f"{late / 24:.0f}d overdue"
        return f"{delta:.0f}h left" if delta < 48 else f"{delta / 24:.0f}d left"

    # ------------------------------------------------------------------ pages
    @app.get("/")
    def home():
        return render_template("index.html", users=DEMO_USERS,
                               recent=[r for r in db.list_requests() if r["status"] not in workflow.CLOSED][:5])

    @app.post("/requests")
    def create_request():
        text = (request.form.get("text") or "").strip()
        requester = request.form.get("requester") or DEMO_USERS[0]
        if len(text) < 5:
            flash("Describe what you need in a sentence or two.", "error")
            return redirect(url_for("home"))
        parsed = llm.smart_parse(text).to_dict()
        rid = workflow.submit(parsed, text, requester)
        flash(f"Request #{rid} submitted and routed to {parsed['team']}.", "ok")
        return redirect(url_for("request_detail", request_id=rid))

    @app.get("/queue")
    def queue():
        status = request.args.get("status") or None
        category = request.args.get("category") or None
        items = db.list_requests(status=status, category=category)
        if not status:
            items = [r for r in items if r["status"] not in workflow.CLOSED]
        return render_template("queue.html", items=items, status=status, category=category,
                               now=db.fmt(db.now()))

    @app.get("/requests/<int:request_id>")
    def request_detail(request_id: int):
        req = db.get_request(request_id) or abort(404)
        return render_template(
            "request.html", r=req, events=db.events_for(request_id),
            notifications=db.notifications_for(request_id),
            next_statuses=sorted(workflow.TRANSITIONS[req["status"]]),
            now=db.fmt(db.now()),
        )

    @app.post("/requests/<int:request_id>/transition")
    def request_transition(request_id: int):
        try:
            workflow.transition(request_id, request.form["status"], APPROVER,
                                (request.form.get("comment") or "").strip())
            flash("Updated.", "ok")
        except (workflow.TransitionError, KeyError) as exc:
            flash(str(exc), "error")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.get("/dashboard")
    def dashboard():
        return render_template("dashboard.html", m=analytics.compute(),
                               feed=db.notifications_for(limit=8), rules=automations.all_rules())

    # -------------------------------------------------------------------- API
    @app.post("/api/parse")
    def api_parse():
        text = (request.get_json(silent=True) or {}).get("text", "")
        return jsonify(llm.smart_parse(text).to_dict())

    @app.get("/api/requests")
    def api_requests():
        return jsonify(db.list_requests(status=request.args.get("status"),
                                        category=request.args.get("category")))

    @app.post("/api/requests")
    def api_create():
        data = request.get_json(silent=True) or {}
        text = (data.get("text") or "").strip()
        if len(text) < 5:
            return jsonify(error="text is required"), 400
        parsed = llm.smart_parse(text).to_dict()
        rid = workflow.submit(parsed, text, data.get("requester") or "API")
        return jsonify(db.get_request(rid)), 201

    @app.post("/api/requests/<int:request_id>/transition")
    def api_transition(request_id: int):
        data = request.get_json(silent=True) or {}
        try:
            req = workflow.transition(request_id, data.get("status", ""), data.get("actor") or APPROVER,
                                      data.get("comment", ""))
        except workflow.TransitionError as exc:
            return jsonify(error=str(exc)), 409
        return jsonify(req)

    @app.get("/api/metrics")
    def api_metrics():
        m = analytics.compute()
        m["overdue_list"] = [{"id": r["id"], "title": r["title"], "due_at": r["due_at"]} for r in m["overdue_list"]]
        return jsonify(m)

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "ai": llm.enabled()}

    return app
