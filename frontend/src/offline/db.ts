/** IndexedDB offline report queue for AEGIS Citizen PWA.
 *
 * Uses stable client-generated UUIDv4 message IDs compatible with POST /api/v1/sync/batch/.
 * Browser PWA Limitation: Stores reports locally for later HTTPS synchronization when
 * connectivity returns. Does NOT provide Wi-Fi Direct or BLE radio mesh (native Android only).
 */

import type { IncidentType, Severity } from "../api/types";

const DB_NAME = "aegis_citizen_offline_db";
const DB_VERSION = 1;
const STORE_NAME = "offline_reports";

export interface OfflineReportRecord {
  message_id: string;
  sender_device_id: string;
  incident_type: IncidentType;
  description: string;
  latitude: number;
  longitude: number;
  reported_urgency: Severity;
  reporter_identifier: string;
  reported_at: string;
  sync_status: "PENDING" | "SYNCED" | "DUPLICATE_ACKED" | "FAILED";
  linked_incident_id: string | null;
  last_error: string | null;
  retry_count: number;
  updated_at: string;
}

export function generateUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function getOrCreateDeviceId(): string {
  const key = "aegis_citizen_device_id";
  const existing = localStorage.getItem(key);
  if (existing) return existing;
  const created = `pwa-${generateUuid().slice(0, 12)}`;
  localStorage.setItem(key, created);
  return created;
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "message_id" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function saveOfflineReport(
  record: OfflineReportRecord
): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put(record);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export async function listOfflineReports(): Promise<OfflineReportRecord[]> {
  const db = await openDb();
  const records = await new Promise<OfflineReportRecord[]>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result as OfflineReportRecord[]);
    req.onerror = () => reject(req.error);
  });
  db.close();
  return records.sort((a, b) => b.reported_at.localeCompare(a.reported_at));
}

export async function clearSyncedOfflineReports(): Promise<void> {
  const records = await listOfflineReports();
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const store = tx.objectStore(STORE_NAME);
    for (const r of records) {
      if (r.sync_status === "SYNCED" || r.sync_status === "DUPLICATE_ACKED") {
        store.delete(r.message_id);
      }
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}
