import pytest

from rafeeq import db, workflow
from rafeeq.intake import parse


def submit(text):
    return workflow.submit(parse(text).to_dict(), text, "Tester")


def test_submit_routes_and_audits(app):
    with app.app_context():
        rid = submit("My VPN is not working, urgent")
        req = db.get_request(rid)
        assert req["team"] == "IT Service Desk" and req["status"] == "submitted"
        kinds = [e["kind"] for e in db.events_for(rid)]
        assert kinds[0] == "submitted" and "automation" in kinds


def test_valid_transitions_and_decided_at(app):
    with app.app_context():
        rid = submit("Need access to Jira")
        workflow.transition(rid, "in_review", "Boss")
        req = workflow.transition(rid, "approved", "Boss", "ok")
        assert req["status"] == "approved" and req["decided_at"]


def test_closed_requests_cannot_reopen(app):
    with app.app_context():
        rid = submit("Need access to Jira")
        workflow.transition(rid, "rejected", "Boss")
        with pytest.raises(workflow.TransitionError):
            workflow.transition(rid, "approved", "Boss")


def test_large_purchase_escalates_to_director(app):
    with app.app_context():
        rid = submit("Buy 10 chairs for the team, vendor quote 12,500 SAR")
        channels = [n["channel"] for n in db.notifications_for(rid)]
        assert "finance-director@company" in channels


def test_small_purchase_does_not_escalate(app):
    with app.app_context():
        rid = submit("Purchase a monitor, around 900 SAR")
        assert "finance-director@company" not in [n["channel"] for n in db.notifications_for(rid)]


def test_requester_is_notified_on_decision(app):
    with app.app_context():
        rid = submit("Need access to Jira")
        workflow.transition(rid, "approved", "Boss")
        assert any(n["channel"] == "requester" for n in db.notifications_for(rid))
