import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  CloudOff,
  FilePlus2,
  Home,
  LogOut,
  MapPin,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type { AuthUserProfile, IncidentSummary, PublicAlertItem } from "../../api/types";
import { SeverityBadge, StatusBadge } from "../../components/Badges";
import {
  clearSyncedOfflineReports,
  generateUuid,
  getOrCreateDeviceId,
  listOfflineReports,
  saveOfflineReport,
  type OfflineReportRecord,
} from "../../offline/db";
import { syncPendingOfflineReports, type SyncRunSummary } from "../../offline/syncManager";
import { CitizenAlertsTab } from "./CitizenAlertsTab";
import { CitizenQueueTab } from "./CitizenQueueTab";
import { CitizenReportTab } from "./CitizenReportTab";

type CitizenTab = "home" | "report" | "alerts" | "queue";

export function CitizenPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const emergencyGuestMode = searchParams.get("sos") === "emergency";

  const [authChecked, setAuthChecked] = useState(false);
  const [user, setUser] = useState<AuthUserProfile | null>(null);
  const [activeTab, setActiveTab] = useState<CitizenTab>("home");
  const [isOnline, setIsOnline] = useState<boolean>(
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const [coords, setCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [geoStatus, setGeoStatus] = useState<string>("Tap to capture GPS");
  const [myIncidents, setMyIncidents] = useState<IncidentSummary[]>([]);
  const [alerts, setAlerts] = useState<PublicAlertItem[]>([]);
  const [offlineRecords, setOfflineRecords] = useState<OfflineReportRecord[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState<SyncRunSummary | null>(null);

  const [sosOpen, setSosOpen] = useState(false);
  const [sosNote, setSosNote] = useState("Immediate emergency assistance requested via SOS.");
  const [sosSending, setSosSending] = useState(false);
  const [sosFeedback, setSosFeedback] = useState<string | null>(null);

  const loadLocalQueue = useCallback(async () => {
    try {
      setOfflineRecords(await listOfflineReports());
    } catch {}
  }, []);

  const loadCitizenData = useCallback(async (authenticatedUser: AuthUserProfile | null) => {
    if (!navigator.onLine) return;
    try {
      const alertRes = await aegisApi.getAlerts();
      setAlerts(alertRes.results);
    } catch {}

    if (authenticatedUser) {
      try {
        // Backend strictly filters to this citizen's own incidents
        const incRes = await aegisApi.listIncidents();
        setMyIncidents(incRes.results);
      } catch {}
    }
  }, []);

  const triggerSync = useCallback(async () => {
    setSyncing(true);
    try {
      const summary = await syncPendingOfflineReports();
      setLastSync(summary);
      await loadLocalQueue();
      await loadCitizenData(user);
    } finally {
      setSyncing(false);
    }
  }, [loadCitizenData, loadLocalQueue, user]);

  useEffect(() => {
    let active = true;
    aegisApi
      .getAuthMe()
      .then((res) => {
        if (!active) return;
        if (res.is_authenticated && res.user) {
          setUser(res.user);
          loadCitizenData(res.user);
        } else if (!emergencyGuestMode) {
          navigate("/citizen/login", { replace: true });
          return;
        } else {
          loadCitizenData(null);
        }
        setAuthChecked(true);
      })
      .catch(() => {
        if (!active) return;
        // Offline resilience: still allow citizen offline SOS if backend is unreachable
        setAuthChecked(true);
      });

    loadLocalQueue();

    return () => {
      active = false;
    };
  }, [emergencyGuestMode, loadCitizenData, loadLocalQueue, navigate]);

  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true);
      triggerSync();
    };
    const handleOffline = () => setIsOnline(false);

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [triggerSync]);

  function requestLocation() {
    if (!("geolocation" in navigator)) {
      setGeoStatus("GPS unsupported; manual coordinates available");
      return;
    }
    setGeoStatus("Locating...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        setGeoStatus(`${pos.coords.latitude.toFixed(4)}, ${pos.coords.longitude.toFixed(4)}`);
      },
      () => setGeoStatus("Permission denied; fallback ready"),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  function handleSosPress() {
    setSosFeedback(null);
    requestLocation();
    setSosOpen(true);
  }

  async function confirmSosSend() {
    setSosSending(true);
    setSosFeedback(null);
    const lat = coords?.lat ?? 33.6844;
    const lon = coords?.lon ?? 73.0479;
    const deviceId = getOrCreateDeviceId();

    try {
      if (!isOnline) throw new Error("offline");
      const res = await aegisApi.createIncident({
        incident_type: "OTHER",
        description: sosNote.trim() || "Emergency SOS triggered from Citizen Portal.",
        latitude: lat,
        longitude: lon,
        reported_urgency: "CRITICAL",
        source: "ONLINE",
        reporter_identifier: user?.username || deviceId,
        is_emergency_sos: true,
      });
      setSosOpen(false);
      setSosFeedback(
        `Submitted to server (Ref ${res.id.slice(0, 8)}…). Dispatchers have been alerted; rescue dispatch requires human review.`
      );
      await loadCitizenData(user);
    } catch {
      const msgId = generateUuid();
      await saveOfflineReport({
        message_id: msgId,
        sender_device_id: deviceId,
        incident_type: "OTHER",
        description: sosNote.trim() || "Emergency SOS triggered offline from Citizen Portal.",
        latitude: lat,
        longitude: lon,
        reported_urgency: "CRITICAL",
        reporter_identifier: user?.username || deviceId,
        reported_at: new Date().toISOString(),
        sync_status: "PENDING",
        linked_incident_id: null,
        last_error: null,
        retry_count: 0,
        updated_at: new Date().toISOString(),
      });
      setSosOpen(false);
      setSosFeedback(
        `Queued for offline delivery (ID ${msgId.slice(0, 8)}…). Stored locally and will sync automatically when connectivity returns.`
      );
      await loadLocalQueue();
    } finally {
      setSosSending(false);
    }
  }

  async function handleLogout() {
    try {
      await aegisApi.logout();
    } catch {}
    navigate("/citizen/login", { replace: true });
  }

  const pendingCount = offlineRecords.filter(
    (r) => r.sync_status === "PENDING" || r.sync_status === "FAILED"
  ).length;

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-400">
        Loading Citizen Portal...
      </div>
    );
  }

  return (
    <div className="min-h-screen text-slate-100">
      <div className="mx-auto flex min-h-screen max-w-md flex-col border-x border-slate-800/70 bg-navy-950/90 shadow-2xl">
        {/* Header */}
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-800/80 bg-navy-900/85 px-4 py-3.5 backdrop-blur-xl">
          <Link to="/" className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-red-600 text-white">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-extrabold tracking-wide text-white">AEGIS Citizen</div>
              <div className="text-[10px] text-slate-400">
                {user ? `Signed in as ${user.full_name}` : "Emergency SOS Mode"}
              </div>
            </div>
          </Link>

          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-bold ${
                isOnline
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                  : "border-amber-500/40 bg-amber-500/15 text-amber-300"
              }`}
            >
              {isOnline ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {isOnline ? "Online" : "Offline"}
            </span>
            {user && (
              <button
                onClick={handleLogout}
                title="Sign Out"
                className="rounded-lg border border-slate-700 p-1.5 text-slate-400 hover:text-white"
              >
                <LogOut className="h-4 w-4" />
              </button>
            )}
          </div>
        </header>

        {/* Scrollable Body */}
        <main className="flex-1 px-4 pb-24 pt-4">
          {activeTab === "home" && (
            <div className="space-y-4">
              {/* Prominent Active Alerts Section near Top */}
              {alerts.length > 0 && (
                <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-3.5">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-amber-200">
                      <Bell className="h-3.5 w-3.5" /> Active Safety Alerts ({alerts.length})
                    </span>
                    <button
                      onClick={() => setActiveTab("alerts")}
                      className="text-[11px] font-semibold text-amber-300 underline"
                    >
                      View All
                    </button>
                  </div>
                  <p className="mt-1.5 text-xs font-bold text-white">{alerts[0].title}</p>
                  <p className="mt-0.5 line-clamp-2 text-[11px] text-amber-100/90">
                    {alerts[0].description}
                  </p>
                  <p className="mt-1 text-[10px] text-slate-400">
                    Source: {alerts[0].source_name}
                  </p>
                </div>
              )}

              {/* Prominent SOS Action */}
              <div className="glass-panel rounded-3xl border-red-500/30 p-6 text-center">
                <p className="text-[11px] font-semibold uppercase tracking-widest text-red-300">
                  Emergency Assistance
                </p>
                <button
                  onClick={handleSosPress}
                  className="mx-auto mt-3.5 flex h-36 w-36 flex-col items-center justify-center rounded-full border-4 border-red-400/70 bg-red-600 text-white shadow-lg shadow-red-950/60 transition active:scale-95 hover:bg-red-500"
                >
                  <AlertTriangle className="h-9 w-9" />
                  <span className="mt-1 text-2xl font-black tracking-wider">SOS</span>
                  <span className="text-[10px] font-semibold uppercase tracking-wide text-red-100">
                    Tap for Help
                  </span>
                </button>
                <p className="mt-3.5 text-xs text-slate-300">
                  Captures GPS and confirms before delivery. Queues locally if offline.
                </p>
              </div>

              {sosFeedback && (
                <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-3.5 text-xs text-emerald-200">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                  <p>{sosFeedback}</p>
                </div>
              )}

              {/* Location + Sync Status Strip */}
              <div className="grid grid-cols-2 gap-3">
                <button
                  onClick={requestLocation}
                  className="glass-card rounded-2xl p-3 text-left"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-300">
                    <MapPin className="h-3.5 w-3.5" /> Location
                  </div>
                  <p className="mt-1 truncate text-[11px] text-slate-300">{geoStatus}</p>
                </button>

                <button
                  onClick={() => setActiveTab("queue")}
                  className="glass-card rounded-2xl p-3 text-left"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                    <CloudOff className="h-3.5 w-3.5" /> Sync Status
                  </div>
                  <p className="mt-1 text-[11px] text-slate-300">
                    {pendingCount === 0
                      ? "All reports synced"
                      : `${pendingCount} queued offline`}
                  </p>
                </button>
              </div>

              {/* My Recent Incidents (Citizen-Owned ONLY) */}
              <div className="glass-panel rounded-2xl p-4">
                <div className="flex items-center justify-between">
                  <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                    My Recent Incidents
                  </h2>
                  <button
                    onClick={() => setActiveTab("report")}
                    className="text-xs font-semibold text-red-400"
                  >
                    + New Report
                  </button>
                </div>
                <div className="mt-3 space-y-2.5">
                  {!user ? (
                    <p className="py-3 text-center text-xs text-slate-400">
                      <Link to="/citizen/login" className="text-sky-300 underline">
                        Sign in
                      </Link>{" "}
                      to view the status of your private submitted reports.
                    </p>
                  ) : myIncidents.length === 0 ? (
                    <p className="py-3 text-center text-xs text-slate-500">
                      You have not submitted any emergency reports yet.
                    </p>
                  ) : (
                    myIncidents.slice(0, 5).map((inc) => (
                      <div
                        key={inc.id}
                        className="rounded-xl border border-slate-800 bg-navy-950/75 p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <SeverityBadge severity={inc.severity} />
                            <span className="font-bold text-white">
                              {inc.incident_type.replace(/_/g, " ")}
                            </span>
                          </div>
                          <StatusBadge status={inc.status} />
                        </div>
                        <p className="mt-1.5 line-clamp-2 text-slate-300">{inc.description}</p>
                        <p className="mt-1 text-[10px] text-slate-500">
                          {new Date(inc.created_at).toLocaleString()}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {activeTab === "report" && (
            <CitizenReportTab
              isOnline={isOnline}
              coords={coords}
              reporterUsername={user?.username || null}
              onRequestLocation={requestLocation}
              onSubmitted={async () => {
                await loadLocalQueue();
                await loadCitizenData(user);
              }}
            />
          )}

          {activeTab === "alerts" && <CitizenAlertsTab alerts={alerts} />}

          {activeTab === "queue" && (
            <CitizenQueueTab
              records={offlineRecords}
              isOnline={isOnline}
              syncing={syncing}
              lastSync={lastSync}
              onSyncNow={triggerSync}
              onClearSynced={async () => {
                await clearSyncedOfflineReports();
                await loadLocalQueue();
              }}
            />
          )}
        </main>

        {/* Bottom Mobile Navigation */}
        <nav className="fixed bottom-0 left-1/2 z-20 grid w-full max-w-md -translate-x-1/2 grid-cols-4 border-t border-slate-800/80 bg-navy-900/95 backdrop-blur-xl">
          {(
            [
              { id: "home", label: "Home", icon: Home },
              { id: "report", label: "Report", icon: FilePlus2 },
              { id: "alerts", label: "Alerts", icon: Bell },
              { id: "queue", label: "Sync", icon: CloudOff },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`relative flex flex-col items-center justify-center py-3 text-[11px] font-semibold transition ${
                  active ? "text-red-400" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="h-5 w-5" />
                <span className="mt-0.5">{tab.label}</span>
                {tab.id === "queue" && pendingCount > 0 && (
                  <span className="absolute right-4 top-2 rounded-full bg-amber-500 px-1.5 text-[10px] font-bold text-navy-950">
                    {pendingCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* SOS Confirmation Modal */}
      {sosOpen && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 p-4 sm:items-center">
          <div className="glass-panel w-full max-w-md rounded-2xl border-red-500/40 p-5">
            <h3 className="text-lg font-bold text-white">Confirm Emergency SOS</h3>
            <p className="mt-1 text-xs text-slate-300">
              Location:{" "}
              <span className="font-mono text-sky-300">
                {coords
                  ? `${coords.lat.toFixed(5)}, ${coords.lon.toFixed(5)}`
                  : "33.68440, 73.04790"}
              </span>
            </p>
            <textarea
              rows={3}
              value={sosNote}
              onChange={(e) => setSosNote(e.target.value)}
              className="mt-3 w-full rounded-xl border border-slate-700 bg-navy-950 p-3 text-sm text-white"
            />
            <div className="mt-4 grid grid-cols-2 gap-3">
              <button
                onClick={() => setSosOpen(false)}
                disabled={sosSending}
                className="rounded-xl border border-slate-700 bg-navy-950 py-3 text-sm font-semibold text-slate-200"
              >
                Cancel
              </button>
              <button
                onClick={confirmSosSend}
                disabled={sosSending}
                className="rounded-xl bg-red-600 py-3 text-sm font-bold text-white hover:bg-red-500 disabled:opacity-50"
              >
                {sosSending ? "Delivering..." : "Confirm & Send SOS"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
