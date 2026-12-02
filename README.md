# AEGIS — Autonomous Emergency Grid & Intelligence System

> **When Networks Fail, We Don't.**

AEGIS is an offline-resilient emergency reporting, peer-to-peer relay, multi-agent triage, and disaster coordination platform built for cellular outages and infrastructure disruptions.

---

## Architecture Overview

AEGIS combines three integrated components over a shared `AEGIS-DTN-1.0` store-and-forward protocol:

```text
AEGIS/
├── backend/    # Django 5.2 + DRF API, PostgreSQL/SQLite, 5-agent deterministic triage, signed alerts, offline batch sync
├── frontend/   # React + TypeScript + Vite + Tailwind + Leaflet (Admin Command Centre, Citizen PWA, Public Network Lab)
├── app/        # Native Android Kotlin + Jetpack Compose + Room + WorkManager + Google Nearby Connections
└── docs/       # System architecture, database schema, API contract, and testing documentation
```

### Key Capabilities

- **Offline-First Android App (`app/`)**
  - Persistent local SOS queue in Room SQLite (`aegis_offline_dtn.db`) with UUID deduplication, TTL/hop limits, and bounded retry/backoff policies.
  - Genuine **Google Nearby Connections (`Strategy.P2P_CLUSTER`)** peer discovery, advertising, `RELAY_ACK` verification, and Android Foreground Service (`connectedDevice`) support.
  - Dynamic gateway-first routing: any node with validated internet and a reachable backend uploads directly and halts unnecessary peer forwarding; offline or unreachable nodes fall back to peer relay.
  - Native citizen login/registration backed by DRF Token authentication and Android Keystore AES-256-GCM encrypted token storage.
  - Signed admin-issued alert reception (online + offline Nearby Connections store-and-forward with `ALERT_ENVELOPE` / `ALERT_ACK`).
- **Django Backend & Deterministic Multi-Agent Core (`backend/`)**
  - Five specialized deterministic Python agents (Disaster Monitoring, Triage & Prioritization, Resource Allocation, Reconciliation, and Coordinator) with mandatory human approval for critical or conflicting dispatch decisions.
  - Transactional idempotent `/api/v1/sync/batch/` ingestion, geospatial duplicate clustering, RBAC enforcement (HttpOnly Session + CSRF for Web, DRF Token for Android), Open-Meteo forecast risk ingestion, and HMAC-SHA256 signed emergency alerts.
  - Production-ready configuration for PostgreSQL (`DATABASE_URL`), Gunicorn, WhiteNoise, HTTPS cookie hardening, and container deployment (`backend/Dockerfile`).
- **Web Application (`frontend/`)**
  - **Admin Command Centre (`/admin`):** Authenticated operational map, incident review with full citizen report details, five-agent triage overview, rescue unit assignment lifecycle, weather risk monitoring, and signed alert publishing.
  - **Citizen Emergency Portal (`/citizen`):** Mobile-first PWA with authentication, private report tracking, safety alerts, and IndexedDB offline queueing.
  - **Public Network Lab (`/network-lab`):** Interactive browser-based DTN routing simulator explicitly isolated (`SIMULATION` scope) from live operational incidents and `LIVE_DEVICE` telemetry.

---

## Technology Stack

- **Backend:** Python 3.12, Django 5.2, Django REST Framework, PostgreSQL (`psycopg` + `dj-database-url`), Gunicorn, WhiteNoise
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Leaflet / OpenStreetMap, IndexedDB
- **Android:** Kotlin, Jetpack Compose, Material 3, Room, WorkManager, OkHttp, Google Play Services Nearby Connections & Location

---

## Local Setup Instructions

### 1. Backend (`backend/`)
```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
cd backend
pip install -r requirements.txt
Copy-Item .env.example .env   # Configure local values; never commit .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

### 2. Frontend (`frontend/`)
```powershell
cd frontend
npm install
npm run dev
```
Local entry points:
- Landing Page: `http://localhost:5173/`
- Admin Command Centre: `http://localhost:5173/admin/login`
- Citizen Portal: `http://localhost:5173/citizen/login`
- Public Network Lab (Simulation): `http://localhost:5173/network-lab`

### 3. Android (`app/`)
```powershell
# Build debug APK (optionally pass -PAEGIS_API_BASE_URL=https://your-backend/api/v1)
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug --no-daemon
```
Output APK: `app/build/outputs/apk/debug/app-debug.apk`

---

## Implementation vs. Pending Verification Status

- **Implemented & Verified Locally / Automatically:**
  - Django backend API, 5-agent deterministic intelligence, Web HttpOnly session auth, Mobile DRF token auth, signed alerts, and transactional offline batch sync (25 automated backend tests passing).
  - React frontend (Admin Command Centre, Citizen Portal, Network Lab) with TypeScript typecheck, production Vite build, and 6 Network Lab routing unit tests passing.
  - Native Android app with Room persistence, Nearby Connections SOS relay (tested locally across Android devices and laptop backend), bounded retry/backoff, Foreground Service, Keystore-encrypted auth, and offline alert protocol (Gradle unit tests and debug APK build passing).
- **Awaiting Production Deployment & Additional Physical Verification:**
  - Live cloud deployment (planned for Neon PostgreSQL + Render / static web hosting) has **not** been executed yet.
  - Firebase Cloud Messaging (FCM) server-side push dispatch awaits production Firebase project credentials.
  - Full three-phone bidirectional physical testing (including reverse offline alert relay and lock-screen/OEM battery behavior against a live deployed HTTPS backend) is pending deployment.
  - Signed release APK distribution awaits a private release signing keystore (never committed to this repository).
