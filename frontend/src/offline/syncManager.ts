/** Idempotent offline report synchronization manager for AEGIS Citizen PWA. */

import { aegisApi } from "../api/aegisApi";
import {
  listOfflineReports,
  saveOfflineReport,
  type OfflineReportRecord,
} from "./db";

export interface SyncRunSummary {
  attempted: number;
  synced: number;
  duplicates: number;
  failed: number;
  error: string | null;
}

export async function syncPendingOfflineReports(): Promise<SyncRunSummary> {
  const all = await listOfflineReports();
  const pending = all.filter(
    (r) => r.sync_status === "PENDING" || r.sync_status === "FAILED"
  );

  if (pending.length === 0) {
    return { attempted: 0, synced: 0, duplicates: 0, failed: 0, error: null };
  }

  try {
    const response = await aegisApi.syncBatch(
      pending.map((item) => ({
        message_id: item.message_id,
        message_type: "SOS_REPORT" as const,
        sender_device_id: item.sender_device_id,
        payload: {
          incident_type: item.incident_type,
          description: item.description,
          latitude: item.latitude,
          longitude: item.longitude,
          reported_urgency: item.reported_urgency,
          reporter_identifier: item.reporter_identifier,
          reported_at: item.reported_at,
        },
      }))
    );

    const byId = new Map<string, OfflineReportRecord>(
      pending.map((item) => [item.message_id, item])
    );

    let synced = 0;
    let duplicates = 0;
    let failed = 0;

    for (const res of response.results) {
      const original = byId.get(res.message_id);
      if (!original) continue;

      if (res.processing_status === "ACCEPTED") {
        synced += 1;
        await saveOfflineReport({
          ...original,
          sync_status: "SYNCED",
          linked_incident_id: res.incident_id,
          last_error: null,
          updated_at: new Date().toISOString(),
        });
      } else if (res.processing_status === "DUPLICATE") {
        duplicates += 1;
        await saveOfflineReport({
          ...original,
          sync_status: "DUPLICATE_ACKED",
          linked_incident_id: res.incident_id,
          last_error: null,
          updated_at: new Date().toISOString(),
        });
      } else {
        failed += 1;
        await saveOfflineReport({
          ...original,
          sync_status: "FAILED",
          retry_count: original.retry_count + 1,
          last_error: res.errors ? JSON.stringify(res.errors) : "Validation failed",
          updated_at: new Date().toISOString(),
        });
      }
    }

    return {
      attempted: pending.length,
      synced,
      duplicates,
      failed,
      error: null,
    };
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Synchronization failed due to network error.";
    return {
      attempted: pending.length,
      synced: 0,
      duplicates: 0,
      failed: pending.length,
      error: message,
    };
  }
}
