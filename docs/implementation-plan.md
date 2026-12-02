# AEGIS — Hackathon Implementation Plan

> **Start Date:** November 29, 2026 (Day 0 — Architecture & Environment Prep Complete)  
> **Target Deadline:** December 4, 2026 (5-Day Sprint)  
> **Strategy:** Vertical-slice delivery with a lean, high-reliability MVP. Deterministic backend functions handle risk scoring, duplicate detection, and responder availability; the MVP AI layer starts with **one Orchestrator + one Incident Triage Agent**, expanding to additional agents only if time permits.

---

## 1. Environment Preparation Status (Completed / Action Required)

| Item | Status | Details |
| --- | --- | --- |
| **Git Repository** | **Initialized** | `git init` completed at workspace root (`AEGIS/.git`); `.gitignore` updated for Android, Gradle, Python, Node.js, IDE, `.env`, and cloud credential/service-account JSON files. No remote created or pushed. |
| **Android Debug Build** | **Verified (`BUILD SUCCESSFUL`)** | `.\gradlew.bat :app:assembleDebug --no-daemon` succeeded (36/36 tasks, AGP `9.3.3`, Kotlin `2.2.10`, Gradle `9.5.0`, `compileSdk 37`, `minSdk 26`). Configuration cache stored. |
| **Python 3.12 Environment** | **Developer Action Required** | Machine currently has Python `3.9.13` only. Install **Python 3.12** alongside it (do not uninstall 3.9) and use a project `.venv` (no global installs). Verified compatible with Django `5.2` and `google-adk`. |
| **Node.js LTS + npm** | **Developer Action Required** | Not installed. Install **Node.js 22 LTS** (or 20 LTS) supported by Vite before scaffolding `dashboard/`. |

---

## 2. Scope Prioritization (P0 / P1 / P2)

### P0 — Demo-Critical MVP (Must Ship by Dec 3)
- **Backend Core (`backend/` — Python 3.12 `.venv`, Django 5.2 + DRF):**
  - All core relational models & migrations (Users/Roles, Incidents/Reports/Locations/StatusHistory, OfflineSyncRecords, Teams/Availability/Resources, WeatherObservations/Warnings, AIAnalysisRecords, Recommendations, ApprovedAssignments).
  - Seed script with realistic demo regions, rescue teams, resources, and dispatcher/responder accounts.
  - JWT auth + RBAC + device-bound anonymous citizen SOS endpoint.
  - **Deterministic Backend Functions (Core Logic):**
    - **Risk Scoring:** Open-Meteo weather ingestion + deterministic rainfall/flood hazard scoring (`LOW`/`MODERATE`/`HIGH`/`EXTREME`), strictly tagged `PREDICTED_RISK`.
    - **Duplicate Detection & Clustering:** Exact `message_id` idempotency + 150 m / 30 min spatio-temporal clustering into a single `Incident` with corroborating `IncidentReport` rows and deterministic priority score.
    - **Responder Availability & Candidate Matching:** Deterministic team availability lookup, Haversine distance/ETA calculation, and capability matching for rescue assignment candidates.
  - Human-approved dispatch transaction (`POST /recommendations/{id}/approve` and `POST /assignments`).
- **Gemini-Independent Multi-Agent Core (`backend/ai_intelligence/` — Completed):**
  - **5 Specialized Deterministic Agents:** `DisasterMonitoringAgent`, `IncidentTriageAgent`, `IncidentVerificationAgent`, `ResourceAllocationAgent`, `CoordinationAgent`.
  - **Orchestrator & Reconciliation Engine:** Single-pass fault-isolated DAG, event-fingerprint idempotency, cross-agent conflict detection, confidence evaluation (`confidence_is_not_proof_of_truth = true`), and `PENDING_REVIEW` recommendation generation with zero LLM API key dependency.
  - Optional Google ADK / Gemini modules retained for future extension without blocking core execution.
- **Android App (`app/` — Preserved Kotlin + Compose Project):**
  - Jetpack Compose UI: Citizen SOS Screen (GPS + category + severity + people count + description), Offline Queue & Relay Status Screen, Alerts/Warnings Screen.
  - Room `2.8.5` + KSP `2.2.10-2.0.2` (`local_outbox_messages`, `relay_cache_messages`, `seen_message_index`, `cached_warnings`).
  - Connectivity Monitor (`ONLINE` vs `OFFLINE_P2P`) + `WorkManager` batch sync with `SERVER_ACK`.
  - **Wi-Fi Direct Store-and-Forward Relay** (peer discovery + Group Owner TCP socket + envelope exchange + `RELAY_ACK` + hop-limit loop prevention).
- **Web Command Dashboard (`dashboard/` — React + TypeScript + Vite + Tailwind + Leaflet):**
  - Interactive OpenStreetMap/Leaflet map with separate toggles for **Confirmed Incidents**, **Incident Density Heatmap**, **Predicted Risk / Warnings**, and **Rescue Teams**.
  - Prioritized Incident Queue with corroborating report count.
  - Incident Detail Drawer showing Triage Agent summary, ranked recommendations, and **Human Approve / Reject** dispatch buttons.

### P1 — High-Value Additions (Only If Time Permits on Day 4)
- **Additional AI Agents:** Dedicated **Risk Analyst Agent** (natural-language weather briefings) and standalone **Dispatch Advisor Agent** (multi-incident resource optimization).
- **BLE Compact Fallback Relay** on Android for ultra-short SOS packets when Wi-Fi Direct is unavailable.
- **Responder Mode** in Android app (view assigned incident + update status `EN_ROUTE` / `ON_SCENE` / `COMPLETED`).
- **Cloud Run Deployment** (only after explicit user approval).

### P2 — Post-Hackathon / Production Hardening
- PostGIS spatial queries & polygon geofencing for official CAP disaster warnings.
- End-to-end payload encryption with rotating public keys for P2P hops.
- Vertex AI migration, automated CI/CD, and multi-region Cloud SQL failover.

---

## 3. Day-by-Day Execution Schedule

### Day 0 (Nov 29 — Today): Architecture & Environment Prep
- [x] Inspect existing Android project and local toolchain.
- [x] Author architecture, schema, API contract, technical decisions, implementation plan, and README.
- [x] Initialize Git repository and harden `.gitignore`.
- [x] Verify Android debug build (`.\gradlew.bat :app:assembleDebug --no-daemon` passed).
- [x] Verify KSP `2.2.10-2.0.2` + Room `2.8.5` compatibility and Python `3.12` compatibility.
- [ ] **Developer Action:** Install Python 3.12 (side-by-side) and Node.js 22 LTS, then approve starting Day 1 backend implementation.

### Day 1 (Nov 30): Backend Foundation & Deterministic Core
- Create `backend/.venv` using `py -3.12 -m venv backend/.venv` and install Django 5.2 + DRF + SimpleJWT.
- Implement all relational models, migrations, RBAC permissions, and seed data command.
- Implement deterministic backend functions:
  - `POST /sos/reports` and `POST /sync/messages` (idempotency + 150 m/30 min clustering + priority score).
  - Open-Meteo ingestion + deterministic flood risk scoring.
  - Deterministic responder availability & nearest-team candidate matcher.
- Verify with automated Django unit tests.

### Day 2 (Dec 1): MVP AI Agents (Orchestrator + Triage) + Android Offline Core
- Scaffold `ai-agents/` with **1 Orchestrator + 1 Incident Triage Agent** using Google ADK + Gemini and read-only tools.
- Wire `POST /incidents/{id}/analyze`, `POST /recommendations/{id}/approve`, and `POST /recommendations/{id}/reject`.
- Add Room `2.8.5` (via KSP `2.2.10-2.0.2`), WorkManager, Retrofit, Location, and Navigation Compose to `:app`.
- Implement Room tables, envelope codec (UUIDv7 + SHA-256), `ConnectivityMonitor`, `WorkManager` sync, and Citizen SOS Compose UI.

### Day 3 (Dec 2): Wi-Fi Direct Store-and-Forward + Command Dashboard MVP
- Implement Android `WifiDirectRelayManager` (DNS-SD discovery, P2P group connection, TCP socket envelope transfer, `RELAY_ACK`, hop trace & expiry checks) + Relay Status UI.
- Test Phone A (offline) → Phone B (Wi-Fi Direct relay) → Backend sync when Phone B reconnects.
- Scaffold `dashboard/` (React + TypeScript + Vite + Tailwind + Leaflet + `leaflet.heat`).
- Build Command Map (Incidents + Heatmap + Predicted Risk layer + Teams), Prioritized Incident Queue, and Human Approve Dispatch panel.

### Day 4 (Dec 3): Integration, Hardening & Optional P1 Stretch
- End-to-end integration testing across Android, Backend, AI Agents, and Dashboard.
- If P0 is 100% stable, selectively add P1 items (additional AI agents, BLE fallback, or Responder Mode).
- Security & privacy sweep (verify no hardcoded keys, `allowBackup` rules, RBAC enforcement).
- Optional Cloud Run deployment only if explicitly approved.

### Day 5 (Dec 4 — Hackathon Deadline): Demo Rehearsal & Final Polish
- Run full dry-run of the 4-minute live demo script and record a backup video of the two-phone Wi-Fi Direct relay.
- Final README & presentation polish.

---

## 4. Target Hackathon Demo Script (End-to-End Story)

1. **PREDICT:** Command Dashboard displays live Open-Meteo rainfall data and deterministic flood risk score (`HIGH`) clearly badged as **`PREDICTED RISK`**.
2. **CONNECT (Offline):** Citizen Phone A (no internet) submits a critical flood SOS with GPS coordinates. It saves to Room (`PENDING_LOCAL`) and relays over **Wi-Fi Direct** to nearby Responder Phone B (`RELAYED_TO_PEER`).
3. **SYNC & DEDUPLICATE:** Phone B regains internet and `WorkManager` uploads the buffered envelope (`hop_count = 1`) alongside a second nearby report. The backend deduplicates by `message_id`, clusters both reports into one `Incident` (`report_count = 2`), and returns `SERVER_ACK`.
4. **COORDINATE (AI + Human-in-the-Loop):** The incident appears on the Leaflet Command Map and heatmap. The Dispatcher clicks **Analyze**, reviews the **Orchestrator + Incident Triage Agent** summary and ranked deterministic rescue team recommendations, then clicks **Approve Dispatch** — atomically updating team status to `ASSIGNED` and incident status to `DISPATCHED`.
