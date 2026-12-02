# AEGIS — Database Schema Design

> **Target RDBMS:** PostgreSQL 15+ (Cloud SQL in production; SQLite-compatible via Django ORM for local development)  
> **Local Android Storage:** Room (SQLite) for offline outbox, relay cache, and ACK tracking (covered in Section 4)

---

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    USERS ||--o{ USER_ROLES : "has"
    ROLES ||--o{ USER_ROLES : "assigned_to"
    USERS ||--o{ INCIDENT_REPORTS : "submits"
    USERS ||--o{ INCIDENT_STATUS_HISTORY : "changes"
    USERS ||--o{ APPROVED_ASSIGNMENTS : "approves"

    INCIDENT_LOCATIONS ||--|| INCIDENTS : "locates"
    INCIDENTS ||--o{ INCIDENT_REPORTS : "corroborated_by"
    INCIDENTS ||--o{ INCIDENT_STATUS_HISTORY : "tracks"
    INCIDENTS ||--o{ AI_ANALYSIS_RECORDS : "analyzed_by"
    INCIDENTS ||--o{ RESCUE_ASSIGNMENT_RECOMMENDATIONS : "has_recommendations"
    INCIDENTS ||--o{ APPROVED_ASSIGNMENTS : "dispatched_for"

    OFFLINE_MESSAGE_SYNC_RECORDS ||--o| INCIDENT_REPORTS : "materializes"

    RESCUE_TEAMS ||--|| TEAM_AVAILABILITY : "current_state"
    RESCUE_TEAMS ||--o{ RESOURCES : "equipped_with"
    RESCUE_TEAMS ||--o{ RESCUE_ASSIGNMENT_RECOMMENDATIONS : "candidate_in"
    RESCUE_TEAMS ||--o{ APPROVED_ASSIGNMENTS : "assigned_to"

    RESCUE_ASSIGNMENT_RECOMMENDATIONS ||--o| APPROVED_ASSIGNMENTS : "approved_as"

    WEATHER_OBSERVATIONS ||--o{ AI_ANALYSIS_RECORDS : "informs"
    DISASTER_WARNINGS ||--o{ AI_ANALYSIS_RECORDS : "informs"
```

> **Key Integrity Principle:** `weather_observations` and `disaster_warnings` (PREDICT pillar) are structurally separate from `incidents` and `incident_reports` (CONNECT/COORDINATE pillars). A predicted risk never automatically inserts into `incidents`.

---

## 2. Core Relational Tables (Backend PostgreSQL)

All primary keys use `UUID` (UUIDv4 or UUIDv7) to support distributed offline generation and prevent enumerable IDs. All timestamps are stored as `TIMESTAMPTZ` (UTC).

### 2.1 Identity & Access Control

#### `users`
Stores citizens, responders, dispatchers, and administrators.
- `id` (`UUID`, PK)
- `email` (`VARCHAR(255)`, `UNIQUE`, nullable for anonymous/device-bound citizen SOS accounts)
- `phone_number` (`VARCHAR(32)`, nullable, indexed)
- `password_hash` (`VARCHAR(255)`, nullable for anonymous device accounts)
- `full_name` (`VARCHAR(150)`, not null)
- `device_identifier_hash` (`VARCHAR(64)`, nullable, indexed — SHA-256 of installation ID for offline attribution)
- `is_active` (`BOOLEAN`, default `true`)
- `created_at` (`TIMESTAMPTZ`, default `now()`)
- `updated_at` (`TIMESTAMPTZ`, default `now()`)
- **Validation:** Either `email`, `phone_number`, or `device_identifier_hash` must be non-null (`CHECK` constraint).

#### `roles`
Lookup table for RBAC roles.
- `id` (`SMALLSERIAL`, PK)
- `code` (`VARCHAR(32)`, `UNIQUE`, not null — enum: `CITIZEN`, `RESPONDER`, `DISPATCHER`, `ADMIN`)
- `description` (`VARCHAR(255)`)

#### `user_roles`
Many-to-many assignment between users and roles.
- `id` (`UUID`, PK)
- `user_id` (`UUID`, FK → `users.id` `ON DELETE CASCADE`, not null)
- `role_id` (`SMALLINT`, FK → `roles.id` `ON DELETE RESTRICT`, not null)
- `assigned_by_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable)
- `assigned_at` (`TIMESTAMPTZ`, default `now()`)
- **Unique Constraint:** `UNIQUE(user_id, role_id)`
- **Index:** `(user_id)`, `(role_id)`

---

### 2.2 Incidents, Reports & Geospatial Clustering

#### `incident_locations`
Stores normalized geospatial coordinates for an incident centroid (updated as corroborating reports arrive).
- `id` (`UUID`, PK)
- `latitude` (`DECIMAL(9,6)`, not null)
- `longitude` (`DECIMAL(9,6)`, not null)
- `accuracy_meters` (`REAL`, nullable)
- `address_text` (`VARCHAR(300)`, nullable — reverse-geocoded or user-entered landmark)
- `region_code` (`VARCHAR(64)`, not null, indexed — e.g. `PK-ISB-01` for regional filtering & weather joins)
- `geohash_6` (`VARCHAR(12)`, not null, indexed — fast B-tree prefix lookup for duplicate proximity clustering without requiring PostGIS)
- **Validation:** `latitude BETWEEN -90 AND 90`, `longitude BETWEEN -180 AND 180`, `accuracy_meters IS NULL OR accuracy_meters >= 0`.
- **Indexes:** `(region_code)`, `(geohash_6)`, `(latitude, longitude)`.

#### `incidents`
Represents a **deduplicated, real-world emergency event** tracked by the Command Centre.
- `id` (`UUID`, PK)
- `incident_code` (`VARCHAR(24)`, `UNIQUE`, not null — human-friendly e.g. `INC-20261203-0042`)
- `location_id` (`UUID`, FK → `incident_locations.id` `ON DELETE RESTRICT`, `UNIQUE`, not null)
- `category` (`VARCHAR(40)`, not null — `FLOOD`, `EARTHQUAKE`, `FIRE`, `MEDICAL`, `STRUCTURAL_COLLAPSE`, `LANDSLIDE`, `OTHER`)
- `status` (`VARCHAR(32)`, not null, default `REPORTED` — `REPORTED`, `VERIFIED`, `DISPATCH_PENDING`, `DISPATCHED`, `IN_PROGRESS`, `RESOLVED`, `FALSE_ALARM`, `MERGED`)
- `severity_level` (`VARCHAR(16)`, not null — `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`)
- `deterministic_priority_score` (`SMALLINT`, not null — `0..100`, computed deterministically from severity, report count, people affected, and age)
- `report_count` (`INTEGER`, not null, default `1`)
- `estimated_people_affected` (`INTEGER`, not null, default `1`)
- `summary_title` (`VARCHAR(200)`, not null)
- `merged_into_incident_id` (`UUID`, FK → `incidents.id` `ON DELETE SET NULL`, nullable — if an operator manually merges two incidents)
- `first_reported_at` (`TIMESTAMPTZ`, not null)
- `last_reported_at` (`TIMESTAMPTZ`, not null)
- `created_at` (`TIMESTAMPTZ`, default `now()`)
- `updated_at` (`TIMESTAMPTZ`, default `now()`)
- **Validation:** `deterministic_priority_score BETWEEN 0 AND 100`, `report_count >= 1`, `estimated_people_affected >= 0`.
- **Indexes:** `(status, deterministic_priority_score DESC)`, `(category, status)`, `(last_reported_at DESC)`.

#### `incident_reports`
Individual raw SOS submissions from citizens or responders (multiple reports can map to one `incident` as corroborating evidence).
- `id` (`UUID`, PK)
- `incident_id` (`UUID`, FK → `incidents.id` `ON DELETE CASCADE`, not null, indexed)
- `reporter_user_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable)
- `sync_record_id` (`UUID`, FK → `offline_message_sync_records.id` `ON DELETE SET NULL`, `UNIQUE`, nullable)
- `source_channel` (`VARCHAR(24)`, not null — `ONLINE_DIRECT`, `WIFI_DIRECT_RELAY`, `BLE_RELAY`, `COMMAND_MANUAL`)
- `category` (`VARCHAR(40)`, not null)
- `self_reported_severity` (`VARCHAR(16)`, not null)
- `latitude` (`DECIMAL(9,6)`, not null)
- `longitude` (`DECIMAL(9,6)`, not null)
- `accuracy_meters` (`REAL`, nullable)
- `people_affected` (`INTEGER`, default `1`)
- `description` (`TEXT`, not null, default `''`)
- `client_created_at` (`TIMESTAMPTZ`, not null)
- `server_received_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Validation:** `latitude BETWEEN -90 AND 90`, `longitude BETWEEN -180 AND 180`, `people_affected >= 0`.
- **Indexes:** `(incident_id, server_received_at DESC)`, `(reporter_user_id)`.

#### `incident_status_history`
Immutable audit trail of every status or severity change on an incident.
- `id` (`UUID`, PK)
- `incident_id` (`UUID`, FK → `incidents.id` `ON DELETE CASCADE`, not null)
- `previous_status` (`VARCHAR(32)`, nullable)
- `new_status` (`VARCHAR(32)`, not null)
- `changed_by_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable)
- `reason` (`TEXT`, default `''`)
- `changed_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Indexes:** `(incident_id, changed_at DESC)`.

---

### 2.3 Offline Message Synchronization

#### `offline_message_sync_records`
Authoritative idempotency ledger and relay telemetry for all P2P / offline-originated envelopes.
- `id` (`UUID`, PK)
- `message_id` (`UUID`, `UNIQUE`, not null — client-generated UUIDv7; enforces idempotent ingestion)
- `origin_device_hash` (`VARCHAR(64)`, not null, indexed)
- `uploaded_by_user_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable — the peer/carrier device that had internet)
- `message_type` (`VARCHAR(32)`, not null — `SOS_REPORT`, `STATUS_UPDATE`, `PEER_HEARTBEAT`)
- `hop_count` (`SMALLINT`, not null, default `0`)
- `ttl_hops` (`SMALLINT`, not null, default `5`)
- `hop_trace` (`JSONB`, not null, default `[]`)
- `payload_sha256` (`VARCHAR(64)`, not null)
- `raw_payload` (`JSONB`, not null)
- `client_created_at` (`TIMESTAMPTZ`, not null)
- `expires_at` (`TIMESTAMPTZ`, not null)
- `server_received_at` (`TIMESTAMPTZ`, default `now()`, not null)
- `processing_status` (`VARCHAR(24)`, not null — `ACCEPTED_NEW`, `DUPLICATE_IGNORED`, `EXPIRED_LOGGED`, `REJECTED_INVALID`)
- **Validation:** `hop_count >= 0`, `ttl_hops >= 1`, `hop_count <= ttl_hops + 1`.
- **Unique Constraint:** `UNIQUE(message_id)`.
- **Indexes:** `(origin_device_hash, server_received_at DESC)`, `(processing_status)`.

---

### 2.4 Rescue Teams, Availability & Resources

#### `rescue_teams`
Registered emergency response units.
- `id` (`UUID`, PK)
- `team_code` (`VARCHAR(24)`, `UNIQUE`, not null — e.g. `RESCUE-ALPHA-01`)
- `name` (`VARCHAR(120)`, not null)
- `team_type` (`VARCHAR(32)`, not null — `FLOOD_BOAT`, `MEDICAL_EMT`, `FIRE_RESCUE`, `SEARCH_AND_RESCUE`, `EVACUATION`)
- `base_region_code` (`VARCHAR(64)`, not null, indexed)
- `lead_user_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable)
- `personnel_count` (`SMALLINT`, not null, default `4`)
- `contact_radio_channel` (`VARCHAR(64)`, default `''`)
- `is_active` (`BOOLEAN`, default `true`)
- `created_at` (`TIMESTAMPTZ`, default `now()`)
- **Validation:** `personnel_count >= 1`.

#### `team_availability`
Live operational status and current GPS position of each rescue team (1-to-1 with `rescue_teams`).
- `team_id` (`UUID`, PK, FK → `rescue_teams.id` `ON DELETE CASCADE`)
- `status` (`VARCHAR(24)`, not null, default `AVAILABLE` — `AVAILABLE`, `ASSIGNED`, `EN_ROUTE`, `ON_SCENE`, `OFF_DUTY`, `UNAVAILABLE`)
- `current_latitude` (`DECIMAL(9,6)`, not null)
- `current_longitude` (`DECIMAL(9,6)`, not null)
- `active_incident_id` (`UUID`, FK → `incidents.id` `ON DELETE SET NULL`, nullable)
- `last_heartbeat_at` (`TIMESTAMPTZ`, default `now()`, not null)
- `updated_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Validation:** `current_latitude BETWEEN -90 AND 90`, `current_longitude BETWEEN -180 AND 180`.
- **Indexes:** `(status)`, `(current_latitude, current_longitude)`.

#### `resources`
Trackable rescue equipment and supplies (either assigned to a team or held at a depot).
- `id` (`UUID`, PK)
- `name` (`VARCHAR(120)`, not null)
- `resource_type` (`VARCHAR(32)`, not null — `BOAT`, `AMBULANCE`, `MEDICAL_KIT`, `GENERATOR`, `SATELLITE_PHONE`, `RESCUE_ROPE`, `FOOD_WATER_PACK`)
- `assigned_team_id` (`UUID`, FK → `rescue_teams.id` `ON DELETE SET NULL`, nullable, indexed)
- `region_code` (`VARCHAR(64)`, not null, indexed)
- `quantity_total` (`INTEGER`, not null, default `1`)
- `quantity_available` (`INTEGER`, not null, default `1`)
- `status` (`VARCHAR(24)`, not null, default `READY` — `READY`, `DEPLOYED`, `MAINTENANCE`, `DEPLETED`)
- `updated_at` (`TIMESTAMPTZ`, default `now()`)
- **Validation:** `quantity_total >= 0`, `quantity_available >= 0`, `quantity_available <= quantity_total`.

---

### 2.5 Weather & Disaster Predictions (PREDICT Pillar)

#### `weather_observations`
Periodic weather measurements and short-term forecasts per monitored region.
- `id` (`UUID`, PK)
- `region_code` (`VARCHAR(64)`, not null)
- `source_provider` (`VARCHAR(48)`, not null — e.g. `OPEN_METEO`)
- `latitude` (`DECIMAL(9,6)`, not null)
- `longitude` (`DECIMAL(9,6)`, not null)
- `observed_at` (`TIMESTAMPTZ`, not null)
- `rainfall_mm_1h` (`REAL`, default `0`)
- `rainfall_mm_24h` (`REAL`, default `0`)
- `wind_speed_kmh` (`REAL`, default `0`)
- `temperature_c` (`REAL`, nullable)
- `humidity_pct` (`SMALLINT`, nullable)
- `deterministic_flood_risk_score` (`SMALLINT`, not null — `0..100`, rule-based calculation)
- `deterministic_risk_level` (`VARCHAR(16)`, not null — `LOW`, `MODERATE`, `HIGH`, `EXTREME`)
- `raw_payload` (`JSONB`, not null)
- `fetched_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Validation:** `rainfall_mm_1h >= 0`, `rainfall_mm_24h >= 0`, `deterministic_flood_risk_score BETWEEN 0 AND 100`.
- **Unique Constraint:** `UNIQUE(region_code, source_provider, observed_at)`.
- **Indexes:** `(region_code, observed_at DESC)`.

#### `disaster_warnings`
Official government/meteorological advisories and deterministic AEGIS early warnings (distinct from `incidents`).
- `id` (`UUID`, PK)
- `external_alert_id` (`VARCHAR(128)`, nullable, `UNIQUE`)
- `region_code` (`VARCHAR(64)`, not null, indexed)
- `record_classification` (`VARCHAR(24)`, not null, default `PREDICTED_RISK` — enforced constant `PREDICTED_RISK` or `OFFICIAL_WARNING`)
- `hazard_type` (`VARCHAR(40)`, not null — `FLASH_FLOOD`, `RIVER_FLOOD`, `CYCLONE`, `HEATWAVE`, `LANDSLIDE`, `EARTHQUAKE_AFTERSHOCK`)
- `severity` (`VARCHAR(16)`, not null — `ADVISORY`, `WATCH`, `WARNING`, `EMERGENCY`)
- `title` (`VARCHAR(200)`, not null)
- `description` (`TEXT`, not null)
- `center_latitude` (`DECIMAL(9,6)`, not null)
- `center_longitude` (`DECIMAL(9,6)`, not null)
- `radius_km` (`REAL`, not null, default `15.0`)
- `effective_from` (`TIMESTAMPTZ`, not null)
- `effective_until` (`TIMESTAMPTZ`, not null)
- `is_active` (`BOOLEAN`, default `true`)
- `created_at` (`TIMESTAMPTZ`, default `now()`)
- **Validation:** `effective_until > effective_from`, `radius_km > 0`.
- **Indexes:** `(is_active, region_code, effective_until)`.

---

### 2.6 AI Analysis & Human-Approved Dispatch

#### `ai_analysis_records`
Immutable log of every Gemini/ADK agent run for auditability, debugging, and explainability.
- `id` (`UUID`, PK)
- `analysis_type` (`VARCHAR(32)`, not null — `RISK_ASSESSMENT`, `INCIDENT_TRIAGE`, `DISPATCH_ADVISORY`)
- `agent_name` (`VARCHAR(64)`, not null — e.g. `risk_analyst`, `triage_agent`, `dispatch_advisor`)
- `model_name` (`VARCHAR(64)`, not null — e.g. `gemini-2.5-flash`)
- `incident_id` (`UUID`, FK → `incidents.id` `ON DELETE CASCADE`, nullable)
- `region_code` (`VARCHAR(64)`, nullable)
- `input_snapshot` (`JSONB`, not null — deterministic facts passed to the agent)
- `structured_output` (`JSONB`, not null — validated Pydantic output)
- `summary_text` (`TEXT`, not null)
- `confidence_score` (`REAL`, nullable — `0.0..1.0`)
- `latency_ms` (`INTEGER`, nullable)
- `created_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Validation:** `confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)`.
- **Indexes:** `(incident_id, created_at DESC)`, `(analysis_type, region_code, created_at DESC)`.

#### `rescue_assignment_recommendations`
AI-proposed team assignments awaiting human review. **Never triggers dispatch on its own.**
- `id` (`UUID`, PK)
- `incident_id` (`UUID`, FK → `incidents.id` `ON DELETE CASCADE`, not null)
- `ai_analysis_id` (`UUID`, FK → `ai_analysis_records.id` `ON DELETE SET NULL`, nullable)
- `recommended_team_id` (`UUID`, FK → `rescue_teams.id` `ON DELETE RESTRICT`, not null)
- `rank_order` (`SMALLINT`, not null, default `1` — `1` = top recommendation)
- `estimated_distance_km` (`REAL`, not null)
- `estimated_eta_minutes` (`INTEGER`, not null)
- `confidence_score` (`REAL`, not null)
- `rationale` (`TEXT`, not null)
- `status` (`VARCHAR(24)`, not null, default `PENDING_REVIEW` — `PENDING_REVIEW`, `APPROVED`, `REJECTED`, `EXPIRED`, `SUPERSEDED`)
- `reviewed_by_id` (`UUID`, FK → `users.id` `ON DELETE SET NULL`, nullable)
- `reviewed_at` (`TIMESTAMPTZ`, nullable)
- `review_notes` (`TEXT`, default `''`)
- `created_at` (`TIMESTAMPTZ`, default `now()`, not null)
- **Validation:** `rank_order >= 1`, `estimated_distance_km >= 0`, `estimated_eta_minutes >= 0`, `confidence_score BETWEEN 0.0 AND 1.0`.
- **Indexes:** `(incident_id, status, rank_order)`, `(recommended_team_id, status)`.

#### `approved_assignments`
Official human-approved rescue dispatches.
- `id` (`UUID`, PK)
- `incident_id` (`UUID`, FK → `incidents.id` `ON DELETE RESTRICT`, not null)
- `team_id` (`UUID`, FK → `rescue_teams.id` `ON DELETE RESTRICT`, not null)
- `recommendation_id` (`UUID`, FK → `rescue_assignment_recommendations.id` `ON DELETE SET NULL`, `UNIQUE`, nullable — null if manually dispatched without AI)
- `approved_by_id` (`UUID`, FK → `users.id` `ON DELETE RESTRICT`, not null — **must be a human user with `DISPATCHER` or `ADMIN` role**)
- `dispatch_status` (`VARCHAR(24)`, not null, default `DISPATCHED` — `DISPATCHED`, `ACKNOWLEDGED`, `EN_ROUTE`, `ON_SCENE`, `COMPLETED`, `CANCELLED`)
- `dispatch_notes` (`TEXT`, default `''`)
- `approved_at` (`TIMESTAMPTZ`, default `now()`, not null)
- `completed_at` (`TIMESTAMPTZ`, nullable)
- **Partial Unique Index (PostgreSQL):** Prevent assigning the same team to two active assignments simultaneously: `UNIQUE(team_id) WHERE dispatch_status IN ('DISPATCHED', 'ACKNOWLEDGED', 'EN_ROUTE', 'ON_SCENE')`.
- **Indexes:** `(incident_id, dispatch_status)`, `(team_id, dispatch_status)`.

---

## 3. Deterministic Deduplication & Clustering Rules

When a new `incident_report` arrives (online or via offline sync):
1. **Exact Duplicate Check:** If `message_id` already exists in `offline_message_sync_records`, return `DUPLICATE_IGNORED` with `SERVER_ACK` immediately.
2. **Spatio-Temporal Clustering:** Search active `incidents` (`status NOT IN ('RESOLVED', 'FALSE_ALARM', 'MERGED')`) matching the same `category` within `geohash_6` (and neighboring cells) where Haversine distance ≤ **150 meters** and `last_reported_at` is within **30 minutes**.
3. **Attach or Create:**
   - If a match exists: attach `incident_report` to the existing `incident`, increment `report_count`, update `estimated_people_affected` (conservative aggregation), and recompute `deterministic_priority_score`.
   - Otherwise: create a new `incident_location` and `incident`.

---

## 4. Android Local Room Database Schema (Offline-First)

The Android app maintains four focused Room tables in `com.aegis.emergency.data.local`:

1. `local_outbox_messages`: Citizen/responder's own created SOS envelopes (`message_id` PK, `payload_json`, `payload_sha256`, `sync_status` [`PENDING_LOCAL`, `RELAYED_TO_PEER`, `SYNCED_TO_SERVER`, `EXPIRED`], `retry_count`, `next_retry_at`, `created_at`, `expires_at`).
2. `relay_cache_messages`: Envelopes received from nearby peers via Wi-Fi Direct/BLE awaiting upload or further relay (`message_id` PK, `origin_device_hash`, `hop_count`, `ttl_hops`, `hop_trace_json`, `envelope_json`, `sync_status`, `received_at`, `expires_at`).
3. `seen_message_index`: Lightweight deduplication & ACK tombstone table (`message_id` PK, `server_acked` BOOLEAN, `first_seen_at`, `expires_at`).
4. `cached_warnings`: Last-fetched official warnings & predicted risk advisories so citizens can read safety guidance offline.
