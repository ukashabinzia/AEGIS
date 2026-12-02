# AEGIS — Backend API Contract

> **Base URL (Local Dev):** `http://localhost:8000/api/v1`  
> **Base URL (Cloud Run, future):** `https://<service-url>/api/v1`  
> **Format:** JSON (`Content-Type: application/json`), UTF-8, ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`).

---

## 1. Conventions, Auth & Error Handling

### Authentication
- **JWT Bearer Auth:** `Authorization: Bearer <access_token>` (via `djangorestframework-simplejwt`).
- **Emergency Citizen Mode:** Citizens can submit an SOS with a lightweight device-bound anonymous token obtained via `POST /auth/device-register` so they are never blocked by a login wall during a disaster.
- **Role Enforcement:** Every endpoint documents its minimum required role(s): `PUBLIC`, `CITIZEN`, `RESPONDER`, `DISPATCHER`, `ADMIN`, or `INTERNAL_SCHEDULER` (OIDC token from Cloud Scheduler).

### Standard Error Envelope
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Latitude must be between -90 and 90.",
    "details": { "latitude": ["Ensure this value is less than or equal to 90."] },
    "request_id": "req_01937c8a..."
  }
}
```

### Pagination
List endpoints return:
```json
{
  "count": 42,
  "next": "/api/v1/incidents?page=2",
  "previous": null,
  "results": []
}
```

---

## 2. Health & Auth Endpoints

| Method | Endpoint | Roles | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | `PUBLIC` | Lightweight liveness & DB connectivity check (also used by Android `ConnectivityMonitor`). |
| `POST` | `/auth/register` | `PUBLIC` | Register a citizen account (defaults to `CITIZEN` role). |
| `POST` | `/auth/device-register` | `PUBLIC` | Issue a scoped anonymous citizen JWT bound to `device_identifier_hash` for immediate offline-capable SOS use. |
| `POST` | `/auth/login` | `PUBLIC` | Authenticate with email + password; returns `access`, `refresh`, and user `roles`. |
| `POST` | `/auth/refresh` | `PUBLIC` | Refresh expired access token. |
| `GET` | `/auth/me` | Authenticated | Return current user profile, roles, and assigned rescue team (if `RESPONDER`). |

---

## 3. SOS Submission & Offline Synchronization (CONNECT Pillar)

### `POST /sos/reports`
Direct online submission of a single SOS alert from a citizen or responder.
- **Roles:** `CITIZEN`, `RESPONDER`, `DISPATCHER`, `ADMIN`
- **Request Body:**
```json
{
  "message_id": "01937c8a-4b2e-7a10-9c31-6f2a8b1d4e01",
  "category": "FLOOD",
  "self_reported_severity": "CRITICAL",
  "latitude": 33.6844,
  "longitude": 73.0479,
  "accuracy_meters": 10.0,
  "people_affected": 4,
  "description": "Water rising on ground floor, 2 children trapped.",
  "client_created_at": "2026-12-03T14:22:10Z"
}
```
- **Response (`201 Created` or `200 OK` if duplicate `message_id`):**
```json
{
  "ack_status": "SERVER_ACK",
  "message_id": "01937c8a-4b2e-7a10-9c31-6f2a8b1d4e01",
  "processing_status": "ACCEPTED_NEW",
  "incident_id": "7f3a...",
  "incident_code": "INC-20261203-0042",
  "clustered_with_existing": false,
  "server_received_at": "2026-12-03T14:22:12Z"
}
```

### `POST /sync/messages`
Batch upload of locally buffered and peer-relayed offline envelopes when any device regains internet.
- **Roles:** `CITIZEN`, `RESPONDER`, `DISPATCHER`, `ADMIN`
- **Request Body:**
```json
{
  "carrier_device_hash": "sha256:aa11bb22...",
  "messages": [
    {
      "message_id": "01937c8a-4b2e-7a10-9c31-6f2a8b1d4e01",
      "origin_device_hash": "sha256:9f86d081...",
      "message_type": "SOS_REPORT",
      "created_at_utc": "2026-12-03T14:22:10Z",
      "expires_at_utc": "2026-12-06T14:22:10Z",
      "ttl_hops": 5,
      "hop_count": 2,
      "hop_trace": ["node_a1b2", "node_c3d4"],
      "payload_sha256": "e3b0c442...",
      "payload": {
        "category": "FLOOD",
        "self_reported_severity": "CRITICAL",
        "latitude": 33.6844,
        "longitude": 73.0479,
        "accuracy_meters": 15.0,
        "people_affected": 4,
        "description": "Trapped by floodwater near bridge."
      }
    }
  ]
}
```
- **Response (`200 OK`):** Per-message `SERVER_ACK` array so the carrier device can update its Room DB and propagate ACK tombstones:
```json
{
  "server_time_utc": "2026-12-03T14:35:00Z",
  "results": [
    {
      "message_id": "01937c8a-4b2e-7a10-9c31-6f2a8b1d4e01",
      "ack_status": "SERVER_ACK",
      "processing_status": "ACCEPTED_NEW",
      "incident_id": "7f3a..."
    }
  ]
}
```

### `GET /sync/my-reports`
Allows a citizen/responder to view sync status and current incident status of their own submitted reports.
- **Roles:** `CITIZEN`, `RESPONDER`

---

## 4. Incidents, Map & Heatmap Endpoints (COORDINATE Pillar)

| Method | Endpoint | Roles | Description |
| --- | --- | --- | --- |
| `GET` | `/incidents` | `DISPATCHER`, `ADMIN`, `RESPONDER` (scoped to assigned) | Filterable list (`status`, `severity`, `category`, `region_code`, `ordering=-deterministic_priority_score`). |
| `GET` | `/incidents/{id}` | `DISPATCHER`, `ADMIN`, `RESPONDER` (assigned) | Full incident detail: location, corroborating `incident_reports`, `status_history`, latest `ai_analysis`, recommendations, and active `approved_assignments`. |
| `PATCH` | `/incidents/{id}/status` | `RESPONDER` (assigned), `DISPATCHER`, `ADMIN` | Transition incident status (`VERIFIED`, `IN_PROGRESS`, `RESOLVED`, `FALSE_ALARM`) with mandatory `reason`; appends to `incident_status_history`. |
| `POST` | `/incidents/{id}/merge` | `DISPATCHER`, `ADMIN` | Manually merge a duplicate incident into `target_incident_id`. |
| `GET` | `/map/incidents` | `DISPATCHER`, `ADMIN` | Lightweight GeoJSON-like array of active incidents for Leaflet markers. |
| `GET` | `/map/heatmap` | `DISPATCHER`, `ADMIN` | Weighted `[lat, lon, intensity]` points for `leaflet.heat` incident density visualization. |

---

## 5. Rescue Teams, Availability & Resources

| Method | Endpoint | Roles | Description |
| --- | --- | --- | --- |
| `GET` | `/teams` | `DISPATCHER`, `ADMIN`, `RESPONDER` | List rescue teams with live `team_availability` and equipped `resources`. |
| `PATCH` | `/teams/{id}/availability` | `RESPONDER` (own team), `DISPATCHER`, `ADMIN` | Update team status (`AVAILABLE`, `EN_ROUTE`, `ON_SCENE`, `OFF_DUTY`) and current GPS coordinates. |
| `GET` | `/resources` | `DISPATCHER`, `ADMIN`, `RESPONDER` | List resources filterable by `region_code`, `resource_type`, and `status`. |
| `PATCH` | `/resources/{id}` | `DISPATCHER`, `ADMIN` | Update available quantity or deployment status. |

---

## 6. Weather, Risk Forecasts & Official Warnings (PREDICT Pillar)

> All endpoints in this group return `record_classification: "PREDICTED_RISK"` or `"OFFICIAL_WARNING"` so clients never confuse them with confirmed `incidents`.

| Method | Endpoint | Roles | Description |
| --- | --- | --- | --- |
| `GET` | `/predictions/risk-summary` | `PUBLIC` / Authenticated | Latest weather observations, deterministic flood/hazard risk scores, and AI risk briefings per region. |
| `GET` | `/predictions/warnings` | `PUBLIC` / Authenticated | Active official disaster warnings and early advisories (also cached offline by Android). |
| `POST` | `/predictions/warnings` | `DISPATCHER`, `ADMIN` | Manually publish an official disaster warning for a region. |
| `POST` | `/internal/predictions/ingest` | `ADMIN`, `INTERNAL_SCHEDULER` | Triggers weather API ingestion, deterministic risk calculation, and optional Risk Analyst AI briefing. |

---

## 7. AI Analysis & Human-Approved Dispatch Endpoints

### `POST /incidents/{id}/analyze`
Triggers the Incident Triage Agent and Dispatch Advisor Agent for a specific incident (returns cached recent analysis unless `force=true`).
- **Roles:** `DISPATCHER`, `ADMIN`
- **Response (`200 OK`):** Latest `ai_analysis_records` + newly created `rescue_assignment_recommendations` (all with `status = PENDING_REVIEW`).

### `GET /incidents/{id}/recommendations`
Lists AI rescue dispatch recommendations for an incident, ordered by `rank_order`.
- **Roles:** `DISPATCHER`, `ADMIN`

### `POST /recommendations/{id}/approve`
**Human Approval Gate.** Converts a `PENDING_REVIEW` recommendation into an official `ApprovedAssignment`, marks the recommendation `APPROVED`, sets the rescue team's availability to `ASSIGNED`, and transitions the incident to `DISPATCHED` inside a single database transaction.
- **Roles:** `DISPATCHER`, `ADMIN` (AI agents cannot call this endpoint)
- **Request Body:**
```json
{
  "dispatch_notes": "Confirmed road access via Sector F-10. Proceed with flood boat."
}
```

### `POST /recommendations/{id}/reject`
Marks a recommendation `REJECTED` with operator `review_notes`.
- **Roles:** `DISPATCHER`, `ADMIN`

### `POST /assignments`
Allows a `DISPATCHER` or `ADMIN` to create a manual `ApprovedAssignment` directly (even if AI is unavailable or overridden).
- **Roles:** `DISPATCHER`, `ADMIN`

### `PATCH /assignments/{id}/status`
Updates field dispatch progress (`ACKNOWLEDGED` → `EN_ROUTE` → `ON_SCENE` → `COMPLETED` / `CANCELLED`) and frees the team back to `AVAILABLE` upon completion.
- **Roles:** `RESPONDER` (assigned team), `DISPATCHER`, `ADMIN`
