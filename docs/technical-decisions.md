# AEGIS — Technical Decisions & Risk Register

> **Document Purpose:** Explains key architectural decisions in plain language, records environment verification results, lists compatible dependency versions, and documents major technical risks with concrete mitigations.

---

## 1. Key Architectural Decisions (ADRs)

### ADR-01: Preserve Existing Android Project at Repository Root
- **Decision:** Keep the existing Android Studio project (`app/`, `gradle/`, `build.gradle.kts`, `settings.gradle.kts`) untouched at the repository root and add `backend/`, `ai-agents/`, `dashboard/`, and `docs/` as sibling top-level folders.
- **Verification:** Git was initialized at the root (`AEGIS/.git`) with a unified `.gitignore`, and the unmodified Android project passed `.\gradlew.bat :app:assembleDebug --no-daemon` (`BUILD SUCCESSFUL`).

### ADR-02: Explicit Store-and-Forward Relay over Wi-Fi Direct (+ BLE Fallback)
- **Decision:** Implement an application-layer Delay-Tolerant Networking (DTN) store-and-forward protocol over Wi-Fi Direct TCP sockets, with BLE GATT as a compact fallback (P1), rather than assuming automatic mesh networking.
- **Why:** Standard Android Wi-Fi Direct forms a 1-to-N star group (Group Owner + Clients) and does not natively route multi-hop packets. Treating every AEGIS phone as a "digital courier" that stores, deduplicates, relays, and uploads when it regains signal is reliable and honest about Android OS constraints.

### ADR-03: Gemini-Independent Deterministic Multi-Agent Core + Reconciliation Engine
- **Decision:**
  - Implement the core intelligence layer as **5 specialized deterministic Python agents** (`DisasterMonitoringAgent`, `IncidentTriageAgent`, `IncidentVerificationAgent`, `ResourceAllocationAgent`, `CoordinationAgent`), a central single-pass **Orchestrator**, and a deterministic **Reconciliation Engine** inside `backend/ai_intelligence/`.
  - Retain the Google ADK / Gemini integration purely as an optional future extension; the core system operates with `GOOGLE_API_KEY` empty or absent and never requires any paid LLM API.
- **Why:** External LLM billing/quota restrictions must never block an emergency response platform or hackathon demo. Deterministic algorithmic agents (Haversine spatial matching, weighted risk/priority scoring, time-series trends, constraint-based greedy ranking, and explicit conflict reconciliation) are fast, 100% reproducible, auditable, and honestly represented as algorithmic agents rather than LLMs.

### ADR-04: Human-in-the-Loop Approval Gate for Rescue Dispatch
- **Decision:** Split dispatch into two database tables and two API states: `rescue_assignment_recommendations` (`PENDING_REVIEW`) and `approved_assignments` (`DISPATCHED`).
- **Why:** Accountability and safety. Only an authenticated human `DISPATCHER` or `ADMIN` can commit rescue units.

### ADR-05: Python 3.12 Virtual Environment Alongside Existing Python 3.9.13
- **Decision:** Keep the machine's existing Python `3.9.13` untouched and install **Python 3.12** side-by-side, creating isolated project virtual environments via `py -3.12 -m venv`. Never install project packages globally.
- **Why:** Both **Django 5.2** (supports Python 3.10–3.14) and **Google ADK (`google-adk`)** (supports Python 3.10–3.13+) are verified compatible with Python `3.12`, whereas Python `3.9.13` is unsupported.

### ADR-06: Android KSP & Room Version Selection for AGP 9.3.3 + Kotlin 2.2.10
- **Decision:** When Android feature implementation begins, use **KSP `2.2.10-2.0.2`** with **Room `2.8.5`** (`androidx.room`), keeping AGP `9.3.3`'s built-in Kotlin support (do **not** add `org.jetbrains.kotlin.android` or `kapt`).
- **Why:** AGP `9.0`–`9.5` includes built-in Kotlin (`2.2.10`) and enforces a built-in runtime constraint mapping `com.google.devtools.ksp` to `2.2.10-2.0.2`. Room `2.8.5` is the latest stable classic `androidx.room` release with full KSP support and zero KMP migration overhead (unlike Room `3.0.3` / `androidx.room3`).

### ADR-07: PostgreSQL Target with SQLite Local Dev Option
- **Decision:** Target PostgreSQL (Cloud SQL) for production/staging using standard Django ORM fields (numeric lat/lon + `geohash_6` B-tree indexes + Haversine distance), allowing SQLite for zero-setup local development.
- **Why:** Neither PostgreSQL nor Docker is installed locally; this avoids environment blockers while remaining 100% PostgreSQL-compatible.

### ADR-08: OpenStreetMap + Leaflet & Gemini Developer API for Hackathon
- **Decision:** Use Leaflet + `leaflet.heat` with OpenStreetMap tiles (zero billing) and configure Google ADK to use the Gemini Developer API (`GEMINI_API_KEY` in `.env` / Secret Manager) with clean abstraction to swap to Vertex AI later.

---

## 2. Environment Verification & Required Dependencies

### 2.1 Verified Machine Toolchain Status

| Tool | Current Status | Requirement & Action |
| --- | --- | --- |
| **Git** | Installed (`2.52.0`) & **Repo Initialized** | Complete (`AEGIS/.git` + hardened `.gitignore`). |
| **Java / Android Build** | Java `21.0.9 LTS`, Gradle `9.5.0` (Daemon JVM 25), AGP `9.3.3`, Kotlin `2.2.10` | **Verified:** `.\gradlew.bat :app:assembleDebug --no-daemon` passed (`BUILD SUCCESSFUL`). |
| **Python** | `3.9.13` only (Insufficient) | **Action Required:** Install **Python 3.12** side-by-side (do not remove 3.9). Use `py -3.12 -m venv`. |
| **Node.js + npm** | **Not installed** | **Action Required:** Install **Node.js 22 LTS** (or 20 LTS) supported by Vite. |
| **gcloud / Docker / psql** | Not installed | Not required yet; keep dev local until deployment approval. |

### 2.2 Planned Package Dependencies (To Be Installed Only After Approval)

- **Android (`gradle/libs.versions.toml` + `app/build.gradle.kts`):**
  - `com.google.devtools.ksp` `2.2.10-2.0.2` (matches AGP 9.3.3 / Kotlin 2.2.10 constraint)
  - `androidx.room:room-runtime`, `room-ktx`, `room-compiler` (`2.8.5` via `ksp`)
  - `androidx.work:work-runtime-ktx` (reliable background sync with backoff)
  - Retrofit + OkHttp + Kotlinx Serialization (REST API client)
  - `androidx.navigation:navigation-compose`
  - Location services (`play-services-location` or `LocationManager`)
- **Backend (`backend/.venv`, Python 3.12):**
  - `Django~=5.2`, `djangorestframework`, `djangorestframework-simplejwt`, `django-cors-headers`, `psycopg[binary]`, `httpx`, `pydantic`, `gunicorn`, `whitenoise`
- **AI Agents (`ai-agents/`, Python 3.12):**
  - `google-adk`, `google-genai`, `pydantic`
- **Dashboard (`dashboard/`, Node.js 22 LTS):**
  - `react`, `react-dom`, `typescript`, `vite`, `tailwindcss`, `leaflet`, `react-leaflet`, `leaflet.heat`, `@types/leaflet`, `lucide-react`

---

## 3. Major Technical Risks & Mitigations

| # | Risk | Severity | Impact | Concrete Mitigation |
| --- | --- | --- | --- | --- |
| **R1** | **Python 3.12 & Node.js LTS not yet installed** | High | Blocks Django 5.2, Google ADK, and React/Vite setup. | Install Python 3.12 side-by-side and Node.js 22 LTS via `winget` or official installers before Day 1 coding. |
| **R2** | **AGP 9.3.3 + Kotlin 2.2.10 + KSP Constraint** | Medium | Using a mismatched KSP version or adding `kapt`/`kotlin-android` causes Gradle sync errors. | Pin `com.google.devtools.ksp` to `2.2.10-2.0.2`, pair with Room `2.8.5`, avoid `kapt`, and keep AGP 9's built-in Kotlin plugin. |
| **R3** | **Android Wi-Fi Direct OEM Quirks & Emulator Limits** | High | Emulators do not support Wi-Fi Direct/BLE radio hardware; Android 13–15+ requires `NEARBY_WIFI_DEVICES` + `ACCESS_FINE_LOCATION`. | Test on two physical Android devices early (Day 3) and abstract transport behind a `PeerTransport` interface with a simulated relay fallback for automated tests/emulators. |
| **R4** | **5-Day Hackathon Deadline (Dec 4, 2026)** | High | Scope creep across 4 subsystems risks an incomplete demo. | Reduced MVP AI scope to 1 Orchestrator + 1 Incident Triage Agent; deterministic backend handles risk scoring, deduplication, and team availability. |
| **R5** | **AI Latency or Unavailability** | Medium | Slow Gemini calls could stall dispatch workflows. | Enforce short timeouts, validate recommended `team_id` against live DB availability, require human approval, and keep deterministic fallback recommendations. |
| **R6** | **Offline Clock Skew & Duplicate Flooding** | Medium | Offline phones may drift in time; relay loops drain battery. | UUIDv7 + `seen_message_index` + `ttl_hops` + `hop_trace`; store authoritative `server_received_at` alongside `client_created_at`. |
| **R7** | **Sensitive Location & Secret Exposure** | Medium | Leaking GPS data or API keys. | Hardened `.gitignore` in place; restrict `android:allowBackup` before storing sensitive data; mask exact citizen coordinates on non-dispatcher endpoints. |
| **R8** | **Unintended Google Cloud Billing** | Low | Provisioning Cloud SQL/APIs too early burns credits. | Keep all dev local; require explicit approval before running any `gcloud` provisioning commands. |
