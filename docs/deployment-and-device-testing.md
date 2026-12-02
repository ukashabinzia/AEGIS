# AEGIS — Three-Device Android Testing & Deployment Readiness Guide

> **Protocol:** `AEGIS-DTN-1.0` | **Android Transport:** Google Nearby Connections (`Strategy.P2P_CLUSTER`)  
> **Status:** Local verification & APK build ready (not yet deployed to production)

---

## 1. Firebase Realtime Database Evaluation (Architecture Decision)

We evaluated introducing Firebase Realtime Database for live presence and telemetry, and **intentionally kept Django as the single authoritative backend** with a dedicated `NetworkTelemetryEvent` endpoint (`GET/POST /api/v1/network/telemetry/`) instead of adding Firebase:
- **Single Source of Truth:** Avoids maintaining two competing state stores for incidents and team assignments.
- **Zero External Credentials / Lock-in:** Requires no `google-services.json`, Firebase billing project, or separate Firebase security rules to operate locally or during hackathon judging.
- **Strict Scope Isolation:** `NetworkTelemetryEvent.event_scope` (`SIMULATION` vs `LIVE_DEVICE`) is enforced at the Django database layer so simulated Network Lab events can never pollute operational incidents.
- **Offline Radio Integrity:** Google Nearby Connections (`play-services-nearby`) handles true offline device-to-device transport on Android; Firebase cannot replace offline radio communication.

---

## 2. Three-Physical-Device Android Testing Checklist

> **Note:** Android Emulators do not have physical Bluetooth/Wi-Fi Direct radios. The following checklist must be executed on **three physical Android phones** (Android 8.0 / API 26+) running `app/build/outputs/apk/debug/app-debug.apk`.

### Prerequisites
1. Start the Django backend bound to your local LAN IP (e.g., `python manage.py runserver 0.0.0.0:8000`) and ensure `DJANGO_ALLOWED_HOSTS` includes your PC's LAN IP.
2. Install `app-debug.apk` on **Phone A** (Citizen), **Phone B** (Relay), and **Phone C** (Gateway).
3. On all three phones, open **Nearby Mesh** tab → set **Backend API URL** to `http://<PC_LAN_IP>:8000/api/v1` → tap **Save Backend URL**.
4. Grant **GPS, Bluetooth, and Nearby Wi-Fi** runtime permissions on all three phones; ensure Bluetooth and Wi-Fi radios are turned ON (even if Wi-Fi has no internet).

### Test Execution Steps
1. **Disconnect Phone A & Phone B from Internet:** Turn off Mobile Data on Phone A and Phone B (keep Bluetooth & Wi-Fi radios ON for Nearby Connections). Keep **Phone C** connected to the LAN Wi-Fi reaching Django.
2. **Start P2P Radio:** Tap **Start P2P Radio** on Phone A, Phone B, and Phone C. Verify peers transition from `DISCOVERED` to `CONNECTED`.
3. **Trigger Offline SOS on Phone A:** Switch to **Emergency** tab on Phone A, enter a test message, and tap **SOS**. Verify status shows `QUEUED_LOCAL` in the **Queue** tab.
4. **Verify Hop 1 (Phone A → Phone B):** Confirm Phone A's queue item updates to `RELAYED_TO_PEER` upon receiving `RELAY_ACK`, and Phone B's **Queue** tab displays the relayed message with `Hops 1/5`.
5. **Verify Hop 2 & Gateway Sync (Phone B → Phone C → Django):** Move Phone B into range of Phone C. Confirm Phone C receives the envelope (`Hops 2/5`), detects active internet, and uploads it via `POST /api/v1/sync/batch/` (`SYNCED_SERVER`).
6. **Verify in Admin Command Centre & Network Lab:**
   - Open `http://127.0.0.1:5173/admin` → confirm the synced incident appears with automatic 5-agent analysis.
   - Open `http://127.0.0.1:5173/network-lab` → switch Event Timeline to **`LIVE_DEVICE`** → confirm `GATEWAY_BATCH_SYNC` telemetry appears separately from `SIMULATION` events.
7. **Verify Duplicate Suppression:** Re-trigger sync on Phone A after restoring its internet; confirm `/api/v1/sync/batch/` returns `DUPLICATE` and does **not** create a second incident.

---

## 3. Local Development Accounts (Seeded by `manage.py seed_demo_data`)

| Role | Login URL | Username | Password (Local Dev Only) |
| --- | --- | --- | --- |
| **Admin** | `http://127.0.0.1:5173/admin/login` | `admin_ops` | Set via `AEGIS_SEED_ADMIN_PASSWORD` (or `manage.py createsuperuser`) |
| **Citizen** | `http://127.0.0.1:5173/citizen/login` | `citizen_demo` | Set via `AEGIS_SEED_CITIZEN_PASSWORD` (or register via Citizen Portal) |
| **Public Network Lab** | `http://127.0.0.1:5173/network-lab` | *(No login required)* | — |

---

## 4. Production Deployment Readiness Checklist (When Approved)
- Switch Django `DATABASES` to PostgreSQL (Cloud SQL) and set `DJANGO_DEBUG=False`, `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`.
- Replace local dev account passwords and configure production `DJANGO_ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS`.
- Build static frontend (`cd frontend && npm.cmd run build`) with production `VITE_API_BASE_URL` and host `frontend/dist/` over HTTPS (required for browser Geolocation & PWA Service Worker installation in production).
