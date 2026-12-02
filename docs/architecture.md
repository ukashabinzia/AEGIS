# AEGIS — System Architecture

> **Product:** AEGIS — Autonomous Emergency Grid & Intelligence System  
> **Tagline:** *When Networks Fail, We Don't.*  
> **Google Cloud Project ID:** `aegis-emergency-platform`  
> **Document Status:** Architecture Baseline (Pre-Implementation, 2026-11-29)

---

## 1. Executive Summary

AEGIS is an offline-first, AI-assisted emergency response and disaster coordination platform built to operate both during normal network conditions and during severe infrastructure outages. It is structured around three independent yet cohesive pillars:

1. **PREDICT** — Continuously ingests weather forecasts and official disaster warnings, computes deterministic flood/hazard risk scores, and uses Gemini-backed analysis to generate human-readable advisories. **Predicted risks are strictly separated from confirmed incidents** at the data, API, and UI layers.
2. **CONNECT** — Equips citizens and field responders with an Android app that sends SOS alerts over standard internet when available, automatically detects connectivity loss, and switches to an explicit **store-and-forward peer-to-peer (P2P) relay protocol** over **Wi-Fi Direct** (primary) and **Bluetooth Low Energy (BLE)** (compact fallback). Any peer that regains internet automatically synchronizes buffered reports to the backend.
3. **COORDINATE** — Provides a web-based Emergency Command Centre featuring an interactive OpenStreetMap/Leaflet map, incident density heatmaps, deterministic duplicate clustering, severity prioritization, live rescue team/resource tracking, and **human-in-the-loop AI dispatch recommendations**.

---

## 2. Existing Android Workspace Audit

Before defining new components, the existing Android Studio workspace at `c:\Users\Ukasha\AndroidStudioProjects\AEGIS` was inspected in full. **The existing Android project is preserved in place at the repository root.**

| Property | Current Value | Notes |
| --- | --- | --- |
| **Root Project Name** | `AEGIS` | Single Gradle module `:app` (`settings.gradle.kts`) |
| **Namespace / Application ID** | `com.aegis.emergency` | Clean, aligned with product identity |
| **Android Gradle Plugin (AGP)** | `9.3.3` | Modern AGP 9.x with built-in Kotlin support |
| **Kotlin / Compose Compiler** | `2.2.10` (`org.jetbrains.kotlin.plugin.compose`) | Uses Version Catalog (`gradle/libs.versions.toml`) |
| **Gradle Wrapper** | `9.5.0` | Daemon JVM toolchain pinned to Java 25 (`gradle-daemon-jvm.properties`) |
| **SDK Targets** | `compileSdk = 37`, `targetSdk = 37`, `minSdk = 26` | `minSdk 26` (Android 8.0) supports Wi-Fi Direct, BLE, WorkManager, Notification Channels, and `java.time` natively |
| **Java Compatibility** | `JavaVersion.VERSION_11` | Configured in `app/build.gradle.kts` |
| **UI Stack** | Jetpack Compose BOM `2026.02.01` + Material 3 | Currently contains default `MainActivity.kt` greeting template |
| **Manifest Permissions** | None declared yet | Needs Location, Wi-Fi Direct, BLE, Internet, Foreground Service, and Notification permissions |
| **Backup Configuration** | `android:allowBackup="true"` | Should be restricted before storing sensitive auth/location data |
| **Version Control** | **Not initialized** (no `.git` directory) | Git should be initialized before feature work begins |

### Local Development Environment Audit

| Tool | Local Status | Action Needed |
| --- | --- | --- |
| `git` | Installed (`2.52.0`) | Ready; initialize repo at workspace root |
| `java` | Installed (`21.0.9 LTS`) | Ready (Gradle uses Foojay toolchain for daemon JVM 25) |
| Android SDK | Present (`C:\Users\Ukasha\AppData\Local\Android\Sdk`) | Add `platform-tools` (`adb`) to `PATH` if running CLI commands |
| `python` | **Installed `3.9.13` only** | **Upgrade required:** Install Python 3.11 or 3.12 (Django 5.x & Google ADK require Python 3.10+) |
| `node` / `npm` | **Not installed** | **Install required:** Node.js 20 LTS or 22 LTS for the React + Vite dashboard |
| `docker` / `psql` | **Not installed** | Optional for local Postgres; SQLite can be used during rapid local dev while keeping Postgres-compatible migrations |
| `gcloud` | **Not installed** | Install only when ready to deploy to Google Cloud (after explicit approval) |

---

## 3. Proposed Repository Structure

To preserve the existing Android Studio project at the root without breaking Gradle or IDE indexing, all new subsystems are added as sibling top-level directories:

```text
AEGIS/
├── app/                          # [EXISTING] Android Kotlin + Compose application
│   └── src/main/java/com/aegis/emergency/
│       ├── data/                 # Room DB, Retrofit API, repositories, sync engine
│       ├── p2p/                  # Connectivity monitor, Wi-Fi Direct & BLE store-and-forward
│       ├── domain/               # Models, envelope codec, deterministic validators
│       └── ui/                   # Compose screens (SOS, Map/Alerts, Mesh Status, Responder)
├── gradle/                       # [EXISTING] Gradle wrapper & libs.versions.toml
├── build.gradle.kts              # [EXISTING] Root Gradle config
├── settings.gradle.kts           # [EXISTING] Gradle settings (:app)
├── backend/                      # [NEW] Django + DRF REST API, deterministic risk & triage engine
│   ├── config/                   # Django settings (base/dev/prod), URLs, WSGI/ASGI
│   ├── apps/
│   │   ├── accounts/             # Users, roles, JWT auth, RBAC permissions
│   │   ├── incidents/            # Incidents, reports, locations, status history, deduplication
│   │   ├── sync/                 # Offline message ingestion, idempotency, batch ACKs
│   │   ├── dispatch/             # Rescue teams, availability, resources, approved assignments
│   │   ├── predictions/          # Weather observations, disaster warnings, deterministic risk calc
│   │   └── intelligence/         # Bridge to ai-agents, AI analysis & recommendation storage
│   ├── requirements.txt
│   └── Dockerfile
├── ai-agents/                    # [NEW] Standalone Python package using Google ADK + Gemini
│   ├── aegis_agents/
│   │   ├── orchestrator.py       # Root coordinator agent
│   │   ├── risk_analyst.py       # Predict pillar advisory agent
│   │   ├── triage_agent.py       # Incident report analysis & clustering reviewer
│   │   ├── dispatch_advisor.py   # Rescue assignment recommendation agent (read-only advisory)
│   │   ├── tools/                # Strictly typed read-only backend query tools
│   │   └── schemas/              # Pydantic output contracts
│   └── pyproject.toml
├── dashboard/                    # [NEW] React + TypeScript + Vite + Tailwind + Leaflet
│   ├── src/
│   │   ├── api/                  # Typed REST client for Django backend
│   │   ├── components/           # Map, Heatmap layer, Incident Queue, AI Recommendation Panel
│   │   ├── pages/                # Command Map, Risk Forecast, Dispatch Center, Teams/Resources
│   │   └── store/                # Auth & polling/refresh state
│   ├── package.json
│   └── vite.config.ts
├── docs/                         # [NEW] Architecture, DB Schema, API Contract, Plan, ADRs
└── README.md                     # [NEW] Project overview
```

---

## 4. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Field["Field Layer (CONNECT Pillar)"]
        A1["Citizen Android App\n(Offline-First, Room DB)"]
        A2["Relay / Responder Android App\n(Wi-Fi Direct + BLE Relay)"]
        A1 <-->|"Wi-Fi Direct TCP / BLE\nStore-and-Forward Envelopes"| A2
    end

    subgraph External["External Data Sources (PREDICT Pillar)"]
        W1["Weather Forecast API\n(Open-Meteo / OWM)"]
        W2["Official Disaster Warnings\n(CAP / Gov Alerts)"]
    end

    subgraph Cloud["Google Cloud Platform (aegis-emergency-platform)"]
        CS["Cloud Scheduler\n(Periodic Risk Poll)"]
        API["Django + DRF Backend\n(Cloud Run)\nDeterministic Logic + Auth/RBAC"]
        DB[("PostgreSQL\n(Cloud SQL)")]
        SM["Secret Manager\n(API Keys & Secrets)"]
        ADK["AI Agent Layer\n(Google ADK + Gemini)\nAdvisory Only"]

        CS -->|"POST /internal/ingest-weather"| API
        API <--> DB
        API -.->|"Read Secrets"| SM
        API <-->|"Structured Context & Tools"| ADK
    end

    subgraph Command["Command Centre (COORDINATE Pillar)"]
        WEB["React + TypeScript + Leaflet\nEmergency Command Dashboard"]
        OP["Human Dispatcher / Commander\n(Mandatory Approval Gate)"]
        WEB <--> OP
    end

    A1 -->|"HTTPS REST (when online)"| API
    A2 -->|"HTTPS Batch Sync (when online)"| API
    W1 --> API
    W2 --> API
    WEB <-->|"HTTPS REST + JWT"| API
```

### Core Architectural Principles

1. **Deterministic Core, AI Advisory Layer:** All safety-critical rules — message deduplication, geospatial clustering, severity base scores, rainfall flood thresholds, team availability checks, and dispatch state transitions — live in deterministic Python/Django code. Gemini/ADK agents enrich, summarize, and recommend, but **never directly mutate operational state**.
2. **Human-in-the-Loop Dispatch:** AI agents write `RescueAssignmentRecommendation` records with status `PENDING_REVIEW`. Only an authenticated human user with the `DISPATCHER` or `COMMANDER` role can approve, modify, or reject a recommendation to create an `ApprovedAssignment`.
3. **Strict Separation of Predictions vs. Confirmed Incidents:** Weather observations and disaster warnings feed a separate `PredictedRisk` / `DisasterWarning` pipeline and map layer. They never automatically create `Incident` rows.
4. **Modular Boundaries:** Android, Backend, AI Agents, and Dashboard communicate exclusively through versioned JSON contracts (`docs/api-contract.md`), allowing parallel development and independent testing.

---

## 5. Offline Communication & Synchronization Design (CONNECT)

> **Why explicit store-and-forward is required:** Android Wi-Fi Direct (`WifiP2pManager`) is a **point-to-point / star topology** (one Group Owner and connected Clients), **not** an automatic multi-hop mesh protocol. Devices cannot route IP packets across arbitrary peers out of the box. AEGIS therefore implements an explicit **Delay-Tolerant Networking (DTN) Store-and-Forward** protocol at the application layer.

### 5.1 Connectivity State Machine

Each Android device runs a `ConnectivityMonitor` using `ConnectivityManager.NetworkCallback` combined with a lightweight backend health check (`/api/v1/health`):

- **`ONLINE`**: Direct HTTPS submission to Django API. Any pending Room outbox and relay cache items are drained immediately via `WorkManager`.
- **`DEGRADED / OFFLINE`**: Internet unreachable or backend timeout. New SOS alerts are saved to Room (`sync_status = PENDING_LOCAL`) and handed to the `P2pRelayService` (running as a foreground service with a persistent notification).

### 5.2 Transport Hierarchy

1. **Primary Offline Transport — Wi-Fi Direct (`WifiP2pManager`)**:
   - Uses DNS-SD / Wi-Fi P2P service discovery (`WifiP2pDnsSdServiceInfo`) to advertise an AEGIS node identifier and count of pending messages without revealing sensitive SOS contents in the broadcast.
   - Upon discovering a peer, forms a temporary P2P group; the Group Owner opens a local TCP socket (e.g., port `8988`) with TLS or pre-shared/ephemeral session encryption.
   - Exchanges compact message inventory, transfers missing envelopes, verifies SHA-256 integrity, and returns `RELAY_ACK`.
2. **Fallback Offline Transport — Bluetooth Low Energy (BLE)**:
   - Used when Wi-Fi Direct is unavailable, blocked by OEM power policies, or when only ultra-short beacons are possible.
   - Advertises a compact AEGIS service UUID; connects via GATT to exchange minified SOS envelopes (strictly capped to essential fields: `message_id`, `lat`, `lon`, `category`, `severity`, `timestamp`, `ttl`).

### 5.3 Message Envelope Specification

Every offline-capable report is serialized into an immutable envelope:

```json
{
  "message_id": "01937c8a-4b2e-7a10-9c31-6f2a8b1d4e01",
  "origin_device_hash": "sha256:9f86d081...",
  "message_type": "SOS_REPORT",
  "created_at_utc": "2026-12-03T14:22:10Z",
  "expires_at_utc": "2026-12-06T14:22:10Z",
  "ttl_hops": 5,
  "hop_count": 1,
  "hop_trace": ["node_a1b2"],
  "payload_sha256": "e3b0c442...",
  "payload": {
    "reporter_user_id": "usr_optional_or_anon",
    "category": "FLOOD_TRAPPED",
    "self_reported_severity": "CRITICAL",
    "latitude": 33.6844,
    "longitude": 73.0479,
    "accuracy_meters": 12.5,
    "people_affected": 4,
    "description": "Water rising on ground floor, 2 children present."
  }
}
```

### 5.4 Reliability, Loop Prevention, Retries & Expiry

| Mechanism | Design |
| --- | --- |
| **Unique Message ID** | Client generates a **UUIDv7** (time-ordered, globally unique) before saving locally. |
| **Deduplication** | Local Room table `seen_messages(message_id PRIMARY KEY)` drops already-seen envelopes in O(1). Backend enforces `UNIQUE(message_id)` on `offline_message_sync_records`. |
| **Loop & Flood Control** | Each relay increments `hop_count`, appends its anonymized `node_hash` to `hop_trace`, and refuses to forward if `hop_count >= ttl_hops` or if the peer's hash is already in `hop_trace`. |
| **Two-Tier Acknowledgements** | `RELAY_ACK`: peer confirmed durable Room write (updates local status to `RELAYED_TO_PEER`, does **not** delete from outbox). `SERVER_ACK`: central backend confirmed persistence (updates status to `SYNCED_TO_SERVER`, halts further forwarding, and stores a lightweight ACK tombstone to silence neighboring relays). |
| **Retry Handling** | `WorkManager` uses exponential backoff (`30s -> 1m -> 2m -> 5m -> 15m` with jitter) when `NetworkType.CONNECTED` is met. P2P scans use adaptive duty cycling (e.g., active 15s / sleep 45s) to preserve battery. |
| **Expiry** | Envelopes past `expires_at_utc` (default 72 hours) are pruned from P2P forwarding queues, though the originating device keeps a local history log. |
| **Clock Skew Handling** | Devices may have drifted clocks offline. Backend stores both `client_created_at` and authoritative `server_received_at`, clamping extreme future timestamps. |

---

## 6. Multi-Agent Intelligence & Reconciliation Architecture (Gemini-Independent Core)

AEGIS implements a **Gemini-independent, deterministic multi-agent core** inside `backend/ai_intelligence/`. The entire core workflow operates with **zero paid LLM API keys** (`GOOGLE_API_KEY` may be empty or absent), using transparent, testable algorithms and validated Pydantic data contracts (`AgentOutput`). The existing Google ADK / Gemini integration is retained purely as an optional future extension.

```mermaid
flowchart TB
    Req["POST /api/v1/ai/incidents/{id}/analyze/"]
    Orch["AEGIS Multi-Agent Orchestrator\n(Single-Pass DAG + Event-Fingerprint Idempotency)"]

    subgraph Specialists["Specialized Deterministic Agents (Fault-Isolated)"]
        M["Disaster Monitoring Agent\n(Thresholds, Weighted Risk, Trend)"]
        T["Incident Triage Agent\n(Weighted 0..100, Rule Classification)"]
        V["Incident Verification Agent\n(Haversine, Time Window, Clustering)"]
        R["Resource Allocation Agent\n(Constraint Filter, Greedy Ranking)"]
    end

    Rec["Deterministic Reconciliation Engine\n(Conflict Detection, Evidence & Confidence, Missing Info)"]
    Coord["Coordination Agent\n(Consolidated Advisory + Agent Attribution)"]
    DB["AIAnalysisRecord + PENDING_REVIEW RescueRecommendation"]
    Gate["Human Dispatcher Approval\n(Mandatory — No Auto-Dispatch)"]

    Req --> Orch
    Orch --> M & T & V & R
    M & T & V & R --> Rec
    Rec --> Coord
    Coord --> DB
    DB --> Gate
```

### Specialized Agent Responsibilities & Algorithms

1. **Disaster Monitoring Agent (`agents/monitoring_agent.py`)** — Processes existing `WeatherObservation` and active `DisasterWarning` rows (never fabricates live data). Uses threshold-based rainfall/wind detection, weighted risk scoring (`0..100`), and time-series trend analysis (`RISING`/`STABLE`/`FALLING`). Strictly labels outputs as `PREDICTED_RISK` or `OFFICIAL_WARNING`.
2. **Incident Triage Agent (`agents/triage_agent.py`)** — Reuses deterministic `calculate_incident_priority` plus vulnerability/hazard indicator weighting to produce a `0..100` triage score, rule-based urgency (`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`), structured evidence, and missing-information gaps.
3. **Incident Verification Agent (`agents/verification_agent.py`)** — Reuses `haversine_distance_meters`, `are_incident_types_compatible`, and configured `150 m` / `30 min` thresholds plus a broader `500 m` / `60 min` review band to flag `POSSIBLE_DUPLICATE_FLAGGED` or `UNCERTAIN_CLUSTER_FOR_REVIEW` cases. Never auto-merges or deletes original reports.
4. **Resource Allocation Agent (`agents/resource_agent.py`)** — Filters strictly to `availability_status = AVAILABLE`, computes Haversine distance & ETA, and applies a greedy composite utility ranking (capability match + proximity + personnel/equipment readiness). Never auto-dispatches or modifies team availability.
5. **Coordination Agent (`agents/coordination_agent.py`)** — Synthesizes reconciled outputs into a human-readable recommendation, action checklist, safety notes, and explicit per-agent attribution.

### Orchestration, Communication & Reconciliation

- **Structured Communication:** Agents exchange validated `AgentOutput` Pydantic objects (`agent_name`, `status`, `executed_at`, `confidence`, `findings`, `evidence`, `missing_information`, `error`) — never arbitrary free text.
- **Fault Isolation & Loop Prevention:** `BaseAgent.safe_run()` catches per-agent exceptions so one failure never crashes the backend. The orchestrator executes a single-pass DAG (zero risk of infinite loops) and uses a SHA-256 `event_fingerprint` for idempotent event deduplication.
- **Reconciliation Engine (`reconciliation.py`):** Compares all specialized agent outputs, detects explicit conflicts (`TRIAGE_VS_VERIFICATION_DUPLICATE`, `TRIAGE_VS_MONITORING_MISMATCH`, `URGENCY_VS_NO_AVAILABLE_TEAMS`, `CAPABILITY_MISMATCH_ONLY_FALLBACK_TEAMS`, `AGENT_EXECUTION_FAILURE`, `UNCORROBORATED_CRITICAL_REPORT`), penalizes confidence for failures/conflicts/missing data (explicitly marking `confidence_is_not_proof_of_truth = true`), and preserves unresolved conflicts for human dispatcher review.
- **Human Approval Gate:** Recommendations are always saved as `PENDING_REVIEW`. Confirmed `Incident.severity`, `Incident.priority_score`, `Incident.status`, and `RescueTeam.availability_status` are never overwritten automatically.

---

## 7. Security, Privacy & Role-Based Access Control (RBAC)

Emergency data contains sensitive PII (exact home GPS coordinates, medical vulnerabilities, family counts). AEGIS enforces defense-in-depth:

- **Authentication:** Short-lived JWT access tokens + refresh tokens (`djangorestframework-simplejwt`). Citizens can optionally submit an emergency SOS with a lightweight device-bound anonymous token if they cannot sign in during a crisis, while responders and dispatchers must authenticate with verified accounts.
- **Role-Based Access Control (RBAC):**
  - `CITIZEN`: Submit SOS, view own reports, view public disaster warnings & safety advisories. Cannot view other citizens' exact GPS coordinates.
  - `RESPONDER`: All citizen permissions + view assigned incidents, update field incident status, relay peer messages, update own team availability.
  - `DISPATCHER`: View all incidents, heatmaps, AI recommendations, rescue teams/resources; **approve/reject/reassign rescue dispatches**.
  - `ADMIN`: Manage users, roles, teams, resources, and system configuration.
- **Data Protection:**
  - TLS 1.2+ for all client-backend traffic.
  - Android `allowBackup="false"` (or strict exclusion rules for Room DB and EncryptedSharedPreferences).
  - P2P broadcasts never expose reporter names or free-text descriptions in discovery metadata; payloads are encrypted in transit over the P2P socket.
  - Secrets (`GEMINI_API_KEY`, `DJANGO_SECRET_KEY`, DB credentials) are loaded exclusively from environment variables / Google Secret Manager — never committed to Git.

---

## 8. Google Cloud Deployment Architecture

> **Billing & Deployment Guardrail:** No Google Cloud APIs will be enabled and no billable resources will be provisioned without explicit user approval. Local development uses SQLite/local Postgres and local processes at zero cloud cost.

When approved for deployment under project `aegis-emergency-platform`:

| Component | GCP Service | Cost & Operational Rationale |
| --- | --- | --- |
| **Backend API + AI Orchestrator** | **Cloud Run** (single container initially) | Scales to zero when idle; generous free tier; avoids microservice networking overhead during the hackathon. Can split `ai-agents` into a second Cloud Run service later. |
| **Relational Database** | **Cloud SQL for PostgreSQL** (`db-f1-micro` / Enterprise minimal) | Managed Postgres with automated backups; only provision right before demo/deployment to minimize cost. |
| **Web Command Dashboard** | **Firebase Hosting** or **Cloud Run / GCS Static** | Serves the built Vite React SPA over HTTPS with negligible cost. |
| **Periodic Weather Polling** | **Cloud Scheduler** | Free tier covers up to 3 jobs; calls an OIDC-authenticated Django endpoint every 15–30 minutes. |
| **Secrets** | **Secret Manager** | Stores `GEMINI_API_KEY`, `DJANGO_SECRET_KEY`, `DATABASE_URL` and injects them into Cloud Run. |
| **Gemini Access** | **Gemini Developer API** (via `google-genai` / ADK) | Fastest hackathon setup with API key in Secret Manager; clean swap to **Vertex AI** (IAM-based, enterprise SLA) via a single environment config flag later. |
