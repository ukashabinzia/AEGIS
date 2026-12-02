# AEGIS Frontend — Admin Command Centre & Citizen PWA

> **Product:** AEGIS — Autonomous Emergency Grid & Intelligence System (*When Networks Fail, We Don't.*)  
> **Stack:** React 18, TypeScript, Vite, Tailwind CSS, React Router, Leaflet (OpenStreetMap), Lucide Icons, Service Worker + IndexedDB (PWA)

One React codebase delivering **two distinctly designed, independently navigable emergency interfaces** connected to the shared AEGIS Django backend (`http://127.0.0.1:8000/api/v1`):

1. **`/` — Landing Page:** Introduces AEGIS (PREDICT, CONNECT, COORDINATE) with clear entry points to the Desktop Command Centre and Mobile Citizen Portal.
2. **`/admin` — Admin Command Centre (Desktop-First):** Dark-navy operations dashboard with Overview KPIs, Live OpenStreetMap Incident & Team Map, Incident Management & Status History, 5-Agent AI Intelligence & Reconciliation Centre, Rescue Team Management, Human Recommendation Approval Gate, and Monitoring & Alerts.
3. **`/citizen` — Citizen Emergency Portal (Mobile-First PWA):** High-contrast mobile app shell with bottom navigation, prominent SOS workflow with GPS capture & confirmation, structured Incident Reporting, Emergency Information, and **IndexedDB Offline Queue** with automatic idempotent sync via `POST /api/v1/sync/batch/`.

---

## Setup & Local Development (Windows PowerShell)

### 1. Start the Django Backend (Terminal 1)
```powershell
.\backend\.venv\Scripts\Activate.ps1
cd backend
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver 127.0.0.1:8000
```

### 2. Install & Run the React Frontend (Terminal 2)
```powershell
cd frontend
npm.cmd install
Copy-Item .env.example .env   # optional; defaults to http://127.0.0.1:8000/api/v1
npm.cmd run dev
```
*(If PowerShell allows script execution, `npm` works directly; otherwise use `npm.cmd`.)*

Open in your browser:
- Landing Page: `http://127.0.0.1:5173/`
- Admin Command Centre: `http://127.0.0.1:5173/admin`
- Citizen Portal PWA: `http://127.0.0.1:5173/citizen`

### 3. TypeScript Check & Production Build
```powershell
cd frontend
npm.cmd run typecheck
npm.cmd run build
```

---

## Backend API Integration Summary

| Frontend Feature | Backend Endpoint |
| --- | --- |
| Operational health indicator | `GET /api/v1/health/` |
| 5-agent engine status | `GET /api/v1/ai/status/` |
| Incident list, search, map & filters | `GET /api/v1/incidents/` |
| Incident detail, reports & status history | `GET /api/v1/incidents/{id}/` |
| Citizen SOS & incident submission | `POST /api/v1/incidents/` |
| Dispatcher status update | `PATCH /api/v1/incidents/{id}/status/` |
| On-demand 5-agent analysis & reconciliation | `POST /api/v1/ai/incidents/{id}/analyze/` |
| Stored multi-agent analysis history | `GET /api/v1/ai/incidents/{id}/analyses/` |
| Rescue teams & attached resources | `GET /api/v1/teams/` |
| Pending & approved recommendations | `GET /api/v1/recommendations/` |
| Human recommendation approval | `POST /api/v1/recommendations/{id}/approve/` |
| Citizen PWA offline batch sync (UUID idempotent) | `POST /api/v1/sync/batch/` |

### Documented Backend API Gaps (No Fake Data Invented)
- **Weather & Official Warnings REST Feed:** `WeatherObservation` and `DisasterWarning` exist in the backend database and are evaluated by `DisasterMonitoringAgent`, but no standalone `GET /api/v1/predictions/warnings/` or `GET /api/v1/predictions/risk-summary/` endpoint is exposed yet. The Monitoring & Alerts and Citizen Alerts views document this gap honestly instead of fabricating alerts.
- **Image Attachments:** Not yet supported by `POST /api/v1/incidents/`, so image upload is intentionally omitted from the Citizen Report form.

### Browser PWA Offline Limitations
- The Citizen Portal caches the application shell via `public/sw.js` and stores unsent reports locally in IndexedDB (`src/offline/db.ts`) with stable client-generated UUIDv4 message IDs, retrying automatically via `POST /api/v1/sync/batch/` when connectivity returns.
- Standard web browsers **cannot** access raw Wi-Fi Direct or BLE peer-to-peer mesh radios. Multi-hop peer relay is reserved for the native AEGIS Android application (`app/`).
