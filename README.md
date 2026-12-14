# Rafeeq · رفيق

**An AI-first internal requests & approvals hub.** Employees describe what they need in plain English or Arabic. Rafeeq classifies the request, routes it to the right team, sets an SLA, runs automation rules and gives operations a live dashboard of where work is getting stuck.

![CI](https://github.com/3lwh/rafeeq/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-0f5c4d)
![Flask](https://img.shields.io/badge/flask-3.x-0f5c4d)
![License](https://img.shields.io/badge/license-MIT-c9a86a)

![Intake with live understanding](docs/screenshots/intake.png)

---

## The problem

In most organisations, internal requests (leave, laptop issues, system access, purchases, expense claims, a broken AC) arrive through scattered emails, WhatsApp messages and forms. Nobody knows who owns what, deadlines slip silently, and managers can't see where approvals get stuck.

## What Rafeeq does

| | |
|---|---|
| 🧠 **Natural-language intake** | Type *"I need 3 days of annual leave from 21/12"* or *"المكيف في غرفة الاجتماعات خربان، عاجل"*. Rafeeq extracts the category, team, priority, dates, duration and amount **live as you type**, and shows *why* (the signals it matched) with a confidence score. |
| 🔀 **Smart routing + SLAs** | Every category maps to an owning team and a service-level target (IT: 8h, access: 24h, HR: 48h, finance: 72h…). |
| ✅ **Approval workflow** | An explicit state machine (`submitted → in review → approved / rejected / needs info`) that blocks invalid moves and writes a full **audit trail**. |
| ⚡ **Automation rules** | Declarative "when X → notify Y" rules: urgent IT pages on-call, purchases ≥ SAR 5,000 escalate to the finance director, long leave is flagged to HR, unclear requests go to human triage. Optional webhook to Slack / Teams / n8n. |
| 📊 **Ops dashboard** | Open and overdue work, SLA compliance, median time-to-decision, approval rate, daily volume and **SLA by team**, so you can see that Finance is the bottleneck, not IT. |
| 🤖 **AI-optional by design** | Works 100% offline with a transparent rules engine. Set `ANTHROPIC_API_KEY` and Claude upgrades the classification, falling back to the rules automatically if the API is slow or down. |
| 🔌 **REST API** | Everything in the UI is also available as JSON, ready for a mobile app, a chatbot or an n8n workflow. |

### Screenshots

| Approval queue | Request detail & audit trail |
|---|---|
| ![Queue](docs/screenshots/queue.png) | ![Request](docs/screenshots/request.png) |

**Arabic intake**

![Arabic intake](docs/screenshots/intake-arabic.png)

**Ops dashboard**

![Dashboard](docs/screenshots/dashboard.png)

---

## Architecture

```mermaid
flowchart LR
    U[Employee<br/>free text EN/AR] --> I[Intake parser<br/>rules engine]
    I -. optional .-> C[Claude API<br/>structured JSON]
    C -. fallback on error .-> I
    I --> W[Workflow<br/>state machine]
    W --> DB[(SQLite<br/>requests · events · notifications)]
    W --> A[Automation rules]
    A --> N[Notifications<br/>+ optional webhook]
    DB --> D[Analytics<br/>SLA · volume · teams]
    D --> UI[Ops dashboard]
    W --> API[REST API]
```

| Module | Responsibility |
|---|---|
| `rafeeq/intake.py` | Rule-based NLP: weighted bilingual keywords, priority words, date and range parsing (`21/12`, `next week`, `from 2027-01-04 to 2027-01-08`, `يومين`), SAR amounts |
| `rafeeq/llm.py` | Optional Claude enrichment with a strict JSON contract and graceful fallback |
| `rafeeq/workflow.py` | State machine, transitions, audit events |
| `rafeeq/automations.py` | Declarative rules engine + webhook delivery |
| `rafeeq/analytics.py` | SLA compliance, resolution time, per-team performance |
| `rafeeq/db.py` | Plain SQL on SQLite, no ORM, so every query is readable |

### Design decisions

- **Rules first, AI second.** The rules engine is fast, free, testable and explainable (every decision shows its signals). The LLM is an upgrade, never a dependency.
- **Generic words count less.** "Broken" alone doesn't make something an IT ticket: *"desk lamp is broken"* goes to Facilities because specific keywords outweigh generic ones.
- **Saudi context.** Arabic input, SAR amounts, day/month date order, and a work week starting on Sunday.
- **Rules as data.** Automation rules are plain Python dicts that an ops team can read and edit without touching workflow code.

---

## Quick start

```bash
git clone https://github.com/3lwh/rafeeq.git
cd rafeeq
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python seed.py --reset     # ~3 weeks of realistic demo data
python run.py              # http://localhost:5000
```

**Docker:**

```bash
docker build -t rafeeq . && docker run -p 8000:8000 rafeeq   # http://localhost:8000
```

**Optional configuration:**

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Enables Claude classification |
| `RAFEEQ_MODEL` | Claude model to use (default `claude-haiku-5-5`) |
| `RAFEEQ_WEBHOOK_URL` | POST every automation notification to Slack / Teams / n8n |
| `RAFEEQ_DB` | Path to the SQLite database |

## API

```bash
# Parse without saving
curl -X POST localhost:5000/api/parse -H 'content-type: application/json' \
     -d '{"text": "Please reimburse my Careem trips, total SAR 640"}'

# Create a request
curl -X POST localhost:5000/api/requests -H 'content-type: application/json' \
     -d '{"text": "I need access to Jira", "requester": "Sara"}'

# Approve it
curl -X POST localhost:5000/api/requests/1/transition -H 'content-type: application/json' \
     -d '{"status": "approved", "comment": "Go ahead"}'

# Metrics
curl localhost:5000/api/metrics
```

| Method | Endpoint | |
|---|---|---|
| `POST` | `/api/parse` | Classify text without saving |
| `GET` | `/api/requests?status=&category=` | List requests |
| `POST` | `/api/requests` | Create a request from text |
| `POST` | `/api/requests/<id>/transition` | Move through the workflow (`409` on invalid moves) |
| `GET` | `/api/metrics` | Dashboard metrics as JSON |
| `GET` | `/health` | Health check |

## Tests

```bash
pytest -q   # 35 tests: intake parsing (EN/AR), workflow rules, automations, API
```

CI runs the full suite on every push (GitHub Actions).

## Roadmap

- [ ] Sign-in with roles (requester / approver / admin)
- [ ] Multi-step approvals (manager → finance) driven by rules
- [ ] Email and WhatsApp intake channels
- [ ] Arabic UI (RTL) toggle
- [ ] Export dashboard to CSV / Power BI

## How it was built

Rafeeq was built **AI-first**: I designed the product (the problem, features, workflow and automation rules) and directed Claude as a pair programmer to implement, test and iterate on it, reviewing and running every change. It's a practical example of using AI to ship a complete internal tool quickly without giving up tests, structure or explainability.

---

Made by **Ali AlHussain** · [LinkedIn](https://linkedin.com/in/alifalhussain) · [GitHub](https://github.com/3lwh) · MIT License
