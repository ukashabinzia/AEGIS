import { CheckCircle2, Clock, Info, RefreshCw, Trash2, XCircle } from "lucide-react";
import type { OfflineReportRecord } from "../../offline/db";
import type { SyncRunSummary } from "../../offline/syncManager";

interface CitizenQueueTabProps {
  records: OfflineReportRecord[];
  isOnline: boolean;
  syncing: boolean;
  lastSync: SyncRunSummary | null;
  onSyncNow: () => Promise<void>;
  onClearSynced: () => Promise<void>;
}

export function CitizenQueueTab({
  records,
  isOnline,
  syncing,
  lastSync,
  onSyncNow,
  onClearSynced,
}: CitizenQueueTabProps) {
  const pendingCount = records.filter(
    (r) => r.sync_status === "PENDING" || r.sync_status === "FAILED"
  ).length;
  const syncedCount = records.filter(
    (r) => r.sync_status === "SYNCED" || r.sync_status === "DUPLICATE_ACKED"
  ).length;

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-slate-800 bg-navy-900 p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-white">Offline Sync Queue</h2>
            <p className="text-xs text-slate-400">
              {pendingCount} pending · {syncedCount} synced (IndexedDB)
            </p>
          </div>
          <div className="flex items-center gap-2">
            {syncedCount > 0 && (
              <button
                onClick={onClearSynced}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-slate-300"
              >
                <Trash2 className="h-3.5 w-3.5" /> Clear
              </button>
            )}
            <button
              onClick={onSyncNow}
              disabled={syncing || pendingCount === 0 || !isOnline}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-bold text-white disabled:opacity-40"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing..." : "Sync Now"}
            </button>
          </div>
        </div>

        {lastSync && (
          <div className="mt-3 rounded-xl border border-slate-700 bg-navy-950/80 p-3 text-xs text-slate-200">
            {lastSync.error ? (
              <span className="text-red-300">Sync error: {lastSync.error}</span>
            ) : (
              <span>
                Last sync: {lastSync.synced} accepted, {lastSync.duplicates} duplicate ACKed,{" "}
                {lastSync.failed} failed.
              </span>
            )}
          </div>
        )}

        <div className="mt-4 space-y-2.5">
          {records.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">
              No offline reports stored on this device.
            </p>
          ) : (
            records.map((rec) => (
              <div
                key={rec.message_id}
                className="rounded-xl border border-slate-800 bg-navy-950/75 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-white">
                    {rec.incident_type.replace(/_/g, " ")} ({rec.reported_urgency})
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold">
                    {rec.sync_status === "SYNCED" ||
                    rec.sync_status === "DUPLICATE_ACKED" ? (
                      <span className="inline-flex items-center gap-1 text-emerald-300">
                        <CheckCircle2 className="h-3.5 w-3.5" /> {rec.sync_status}
                      </span>
                    ) : rec.sync_status === "FAILED" ? (
                      <span className="inline-flex items-center gap-1 text-red-300">
                        <XCircle className="h-3.5 w-3.5" /> FAILED
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-amber-300">
                        <Clock className="h-3.5 w-3.5" /> PENDING SYNC
                      </span>
                    )}
                  </span>
                </div>
                <p className="mt-1 text-slate-300">{rec.description}</p>
                <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-slate-500">
                  <span>Msg {rec.message_id.slice(0, 8)}…</span>
                  <span>
                    {rec.latitude.toFixed(4)}, {rec.longitude.toFixed(4)}
                  </span>
                </div>
                {rec.last_error && (
                  <p className="mt-1 text-[11px] text-red-300">{rec.last_error}</p>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Honest Browser PWA Limitation Notice */}
      <div className="flex items-start gap-2.5 rounded-2xl border border-slate-800 bg-navy-900/70 p-4 text-[11px] leading-relaxed text-slate-400">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <p>
          <strong>Browser PWA Offline Scope:</strong> This web app caches the app shell and stores
          unsent reports in IndexedDB with stable UUIDs for idempotent HTTPS batch sync when
          internet returns. Browser PWAs cannot access raw Wi-Fi Direct or BLE peer-to-peer mesh
          radios; multi-hop peer relay is reserved for the native AEGIS Android application.
        </p>
      </div>
    </div>
  );
}
