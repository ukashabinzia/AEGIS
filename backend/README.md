# AEGIS Backend — Django REST API & Deterministic Multi-Agent Core

> **Product:** AEGIS — Autonomous Emergency Grid & Intelligence System (*When Networks Fail, We Don't.*)  
> **Stack:** Python 3.12, Django 5.2, Django REST Framework, Pydantic, SQLite (PostgreSQL-compatible schema)

This directory contains the self-contained AEGIS backend implementing emergency incident management, deterministic severity prioritization, Haversine duplicate detection, rescue team/resource tracking, transactional idempotent offline batch synchronization, and a **5-agent deterministic intelligence & reconciliation core** requiring **no external LLM API keys or paid services**.

---

## Five-Agent Deterministic Intelligence & Reconciliation Core

1. **Disaster Monitoring Agent** (`ai_intelligence/agents/monitoring_agent.py`) — Threshold-based weather detection, weighted risk scoring, and time-series trend analysis over stored `WeatherObservation` and `DisasterWarning` rows (never fabricates live data).
2. **Incident Triage Agent** (`ai_intelligence/agents/triage_agent.py`) — Weighted `0–100` priority scoring, rule-based urgency classification, and vulnerability keyword evidence extraction.
3. **Incident Verification Agent** (`ai_intelligence/agents/verification_agent.py`) — Haversine spatial proximity (`150 m` / `30 min` strict + `500 m` / `60 min` review band) flagging possible duplicates without auto-merging original reports.
4. **Resource Allocation Agent** (`ai_intelligence/agents/resource_agent.py`) — Constraint-based filtering (`AVAILABLE` teams only) and greedy ranking by capability, distance/ETA, and equipment readiness (never auto-dispatches).
5. **Coordination Agent** (`ai_intelligence/agents/coordination_agent.py`) + **Reconciliation Engine** (`ai_intelligence/reconciliation.py`) — Detects inter-agent conflicts, evaluates evidence & confidence (`confidence_is_not_proof_of_truth = true`), and creates `PENDING_REVIEW` recommendations requiring explicit human dispatcher approval.

---

## Setup Instructions (Windows PowerShell)

All commands assume you start from the repository root (`AEGIS/`):

### 1. Create and Activate the Python 3.12 Virtual Environment
```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies (Inside `.venv` Only)
```powershell
cd backend
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure Environment Variables
```powershell
Copy-Item .env.example .env
```
Set a random local value for `DJANGO_SECRET_KEY` in `backend/.env` (never commit `.env` to Git). **No Gemini or external API keys are required.**

### 4. Run Database Migrations & Seed Fictional Islamabad Demo Data
```powershell
python manage.py migrate
python manage.py seed_demo_data
```

### 5. Start the Local Development Server
```powershell
python manage.py runserver 127.0.0.1:8000
```

### 6. Run Automated Tests (Zero External API Calls)
```powershell
python manage.py test -v 2
```

---

## API Endpoints (`/api/v1/`)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health/` | Backend health, DB status, and service version |
| `GET` | `/api/v1/ai/status/` | Deterministic 5-agent engine status |
| `POST` | `/api/v1/ai/incidents/{id}/analyze/` | Run 5-agent orchestration & reconciliation (idempotent by event fingerprint; `?force=true` to re-run) |
| `GET` | `/api/v1/ai/incidents/{id}/analyses/` | List stored multi-agent analyses for an incident |
| `POST` | `/api/v1/incidents/` | Create an SOS/incident report (deterministic clustering + prioritization) |
| `GET` | `/api/v1/incidents/` | List incidents (filters: `status`, `severity`, `incident_type`, `is_active`) |
| `GET` | `/api/v1/incidents/{id}/` | Retrieve full incident details, linked reports, status history, analyses, and recommendations |
| `PATCH` | `/api/v1/incidents/{id}/status/` | Update incident status and record immutable status history |
| `GET` / `POST` | `/api/v1/teams/` | List or create rescue teams & resources |
| `GET` | `/api/v1/recommendations/` | List rescue recommendations (`approval_status=PENDING_REVIEW` or `ALL`) |
| `POST` | `/api/v1/recommendations/{id}/approve/` | Record human approval of a recommendation (does **not** auto-dispatch) |
| `POST` | `/api/v1/sync/batch/` | Transactional idempotent offline batch synchronization |
