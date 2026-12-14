"""Fill the database with ~3 weeks of realistic demo activity.

    python seed.py            # adds demo data to instance/rafeeq.sqlite3
    python seed.py --reset    # wipes the database first
"""
from __future__ import annotations

import random
import sys
from datetime import timedelta
from pathlib import Path

from rafeeq import DEMO_USERS, APPROVER, create_app, db, workflow
from rafeeq.intake import parse

SAMPLES = [
    "I need 3 days of annual leave from {d1} for a family event",
    "Requesting sick leave today and tomorrow",
    "Please approve 7 days of vacation starting {d1}, travelling to Abha",
    "My laptop crashes every time I join a Teams call, I can't work — urgent",
    "VPN is not working from home, keeps disconnecting",
    "The printer on the 3rd floor is broken again",
    "Password reset for my Outlook account please",
    "I need access to the GitHub org and Jira for the mobile project",
    "Please give me access to the SAP finance module",
    "Need admin rights on my PC to install Python",
    "We need to buy 4 Figma licenses for the design team, quote is 7,200 SAR",
    "Purchase a second monitor for my desk, around 900 SAR",
    "Order 10 ergonomic chairs for the new team, vendor quote 12,500 SAR",
    "Please reimburse my Careem trips to the client site, total SAR 640, receipts attached",
    "Expense claim for hotel in Jeddah for the client workshop, 2,300 SAR",
    "Flight reimbursement Riyadh–Dammam, SAR 780",
    "The AC in meeting room B is not working",
    "Need a parking badge for the new building",
    "Desk lamp in my office is broken, no rush",
    "المكيف في غرفة الاجتماعات الكبيرة خربان وعندنا اجتماع اليوم، عاجل",
    "أبغى إجازة يومين الأسبوع الجاي",
    "أحتاج صلاحية دخول على نظام الموارد البشرية",
    "Can someone update my job title in the HR system?",
]


def main(reset: bool = False) -> None:
    app = create_app()
    if reset:
        Path(app.config["DATABASE"]).unlink(missing_ok=True)
        app = create_app()
    random.seed(7)
    with app.app_context():
        base = db.now() - timedelta(days=20)
        n = 0
        for day in range(21):
            for _ in range(random.choice([1, 2, 2, 3, 3, 4])):
                created = base + timedelta(days=day, hours=random.randint(7, 16), minutes=random.randint(0, 59))
                if created > db.now():
                    continue
                d1 = (created.date() + timedelta(days=random.randint(3, 20))).strftime("%d/%m")
                text = random.choice(SAMPLES).format(d1=d1)
                parsed = parse(text, today=created.date()).to_dict()
                rid = workflow.submit(parsed, text, random.choice(DEMO_USERS), created_at=created)
                n += 1
                # Older requests get worked on; some teams are slower than others.
                age_h = (db.now() - created).total_seconds() / 3600
                speed = {"IT Service Desk": 0.6, "IT Security": 0.9, "HR": 0.8, "Finance": 1.4,
                         "Procurement": 1.6, "Facilities": 0.7, "Operations": 1.0}[parsed["team"]]
                if age_h < 6 or random.random() < 0.08:
                    continue
                t1 = created + timedelta(hours=min(age_h * 0.3, random.uniform(0.5, 6)))
                workflow.transition(rid, "in_review", APPROVER, at=t1)
                decide_after = parsed["sla_hours"] * speed * random.uniform(0.3, 1.25)
                t2 = created + timedelta(hours=decide_after)
                if t2 >= db.now():
                    continue
                outcome = "rejected" if random.random() < 0.14 else "approved"
                comment = random.choice(["", "", "Looks good", "Approved — enjoy", "Budget not available this quarter"]) \
                    if outcome == "approved" else "Please resubmit with manager sign-off"
                if outcome == "approved" and comment.startswith("Budget"):
                    comment = ""
                workflow.transition(rid, outcome, APPROVER, comment, at=t2)
        print(f"Seeded {n} requests into {app.config['DATABASE']}")


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
