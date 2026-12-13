import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Building2,
  CloudRain,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Map as MapIcon,
  RefreshCw,
  Shield,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  AIStatusResponse,
  AuthUserProfile,
  EmergencyStationItem,
  HealthResponse,
  IncidentDetail,
  IncidentSummary,
  PublicAlertItem,
  RescueRecommendationItem,
  RescueTeamItem,
  WeatherObservationItem,
} from "../../api/types";
import { IncidentMap } from "../../components/IncidentMap";
import { AdminUsersTab } from "./AdminUsersTab";
import { IncidentsTab } from "./IncidentsTab";
import { MonitoringTab } from "./MonitoringTab";
import { OverviewTab } from "./OverviewTab";
import { StationsTab } from "./StationsTab";

type AdminTab =
  | "overview"
  | "map"
  | "incidents"
  | "stations"
  | "monitoring"
  | "admins";

const BASE_NAV_ITEMS: Array<{ id: AdminTab; label: string; icon: typeof LayoutDashboard }> = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "map", label: "Operational Map", icon: MapIcon },
  { id: "incidents", label: "Incidents & Approvals", icon: ListChecks },
  { id: "stations", label: "Stations & Units", icon: Building2 },
  { id: "monitoring", label: "Weather & Alerts", icon: CloudRain },
];

export function AdminPage() {
  const navigate = useNavigate();
  const [authUser, setAuthUser] = useState<AuthUserProfile | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [activeTab, setActiveTab] = useState<AdminTab>("overview");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [teams, setTeams] = useState<RescueTeamItem[]>([]);
  const [stations, setStations] = useState<EmergencyStationItem[]>([]);
  const [recommendations, setRecommendations] = useState<RescueRecommendationItem[]>([]);
  const [weather, setWeather] = useState<WeatherObservationItem[]>([]);
  const [weatherStatus, setWeatherStatus] = useState<string>("CACHED");
  const [weatherError, setWeatherError] = useState<string>("");
  const [weatherDegradedMsg, setWeatherDegradedMsg] = useState<string>("");
  const [alerts, setAlerts] = useState<PublicAlertItem[]>([]);

  const [selectedDetail, setSelectedDetail] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadIncidentDetail = useCallback(async (id: string) => {
    setLoadingDetail(true);
    try {
      setSelectedDetail(await aegisApi.getIncidentDetail(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incident details.");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, ai, incRes, teamRes, stationRes, recRes, wxRes, alRes] =
        await Promise.all([
          aegisApi.getHealth(),
          aegisApi.getAIStatus(),
          aegisApi.listIncidents(),
          aegisApi.listTeams(),
          aegisApi.listStations(),
          aegisApi.listRecommendations("ALL"),
          aegisApi.getWeather(),
          aegisApi.getAlerts(),
        ]);
      setHealth(h);
      setAiStatus(ai);
      setIncidents(incRes.results);
      setTeams(teamRes.results);
      setStations(stationRes.results);
      setRecommendations(recRes.results);
      setWeather(wxRes.results);
      setWeatherStatus(wxRes.provider_status || "CACHED");
      setWeatherError(wxRes.provider_error || "");
      setWeatherDegradedMsg(wxRes.degraded_message || "");
      setAlerts(alRes.results);

      const targetId = selectedDetail?.id || incRes.results[0]?.id;
      if (targetId) await loadIncidentDetail(targetId);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load operational data."
      );
    } finally {
      setLoading(false);
    }
  }, [loadIncidentDetail, selectedDetail?.id]);

  useEffect(() => {
    let mounted = true;
    aegisApi
      .getAuthMe()
      .then((res) => {
        if (!mounted) return;
        if (!res.is_authenticated || !res.user) {
          navigate("/admin/login", { replace: true });
          return;
        }
        if (res.role !== "ADMIN") {
          navigate("/admin/login", {
            replace: true,
            state: {
              accessDenied:
                "Access denied: administrator privileges are required to open the Command Centre.",
            },
          });
          return;
        }
        setAuthUser(res.user);
        setAuthChecked(true);
        refreshAll();
      })
      .catch(() => {
        if (mounted) navigate("/admin/login", { replace: true });
      });
    return () => {
      mounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleLogout() {
    try {
      await aegisApi.logout();
    } catch {}
    navigate("/admin/login", { replace: true });
  }

  async function handleSelectIncident(inc: IncidentSummary) {
    await loadIncidentDetail(inc.id);
    if (activeTab === "overview" || activeTab === "map") setActiveTab("incidents");
  }

  const pendingRecCount = recommendations.filter(
    (r) => r.approval_status === "PENDING_REVIEW"
  ).length;

  const navItems = authUser?.is_superuser
    ? [...BASE_NAV_ITEMS, { id: "admins" as AdminTab, label: "Admin Users", icon: Shield }]
    : BASE_NAV_ITEMS;

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-400">
        Verifying administrator session...
      </div>
    );
  }

  return (
    <div className="flex min-h-screen text-slate-100">
      {/* Desktop Sidebar (Admin Command Centre Only) */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/70 bg-navy-950/80 backdrop-blur-xl lg:flex">
        <div className="border-b border-slate-800/80 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#D92D3A]/40 bg-[#D92D3A]/15 text-[#D92D3A]">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wider text-white">AEGIS</div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">
                Admin Command Centre
              </div>
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-xs font-semibold transition ${
                  active
                    ? "bg-[#D92D3A]/15 text-red-300 ring-1 ring-[#D92D3A]/40"
                    : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.id === "incidents" && pendingRecCount > 0 && (
                  <span className="rounded-full bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                    {pendingRecCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="space-y-2 border-t border-slate-800/80 p-4 text-xs">
          <button
            onClick={handleLogout}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-800 px-3 py-2 font-semibold text-slate-400 hover:border-red-500/40 hover:text-red-300"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col overflow-x-hidden">
        <header className="flex flex-wrap items-center justify-between gap-2.5 border-b border-slate-800/70 bg-navy-950/65 px-3.5 py-3 backdrop-blur-xl sm:px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            <h1 className="truncate text-sm font-bold text-white sm:text-base">
              {navItems.find((n) => n.id === activeTab)?.label}
            </h1>
            <span
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                health?.status === "ok"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-red-500/30 bg-red-500/10 text-red-300"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health?.status === "ok" ? "bg-emerald-400" : "bg-red-400"
                }`}
              />
              {health?.status === "ok" ? "Operational" : "Offline"}
            </span>
          </div>

          <div className="flex w-full flex-wrap items-center justify-between gap-2 sm:w-auto sm:justify-end">
            {authUser && (
              <span className="hidden items-center gap-1.5 rounded-xl border border-slate-700/80 bg-navy-900/80 px-3 py-1.5 text-xs text-slate-200 sm:inline-flex">
                <UserCheck className="h-3.5 w-3.5 text-sky-400" />
                {authUser.full_name}
                <span className="font-mono text-[10px] text-slate-400">
                  (@{authUser.username})
                </span>
              </span>
            )}
            <select
              aria-label="Admin Navigation"
              value={activeTab}
              onChange={(e) => setActiveTab(e.target.value as AdminTab)}
              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100 sm:flex-none lg:hidden"
            >
              {navItems.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
            <div className="flex items-center gap-2">
              <button
                onClick={refreshAll}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-navy-900/80 px-2.5 py-1.5 text-xs font-semibold text-slate-200 hover:border-slate-500 disabled:opacity-50 sm:px-3"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                <span className="hidden xs:inline sm:inline">Refresh</span>
              </button>
              <button
                onClick={handleLogout}
                title="Sign Out"
                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-navy-900/80 px-2.5 py-1.5 text-xs font-semibold text-slate-300 hover:border-red-500/40 hover:text-red-300 lg:hidden"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </header>

        <main className="flex-1 overflow-x-hidden p-3.5 sm:p-6">
          {error && (
            <div className="mb-5 rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-200">
              {error}
            </div>
          )}

          {activeTab === "overview" && (
            <OverviewTab
              incidents={incidents}
              teams={teams}
              recommendations={recommendations}
              aiStatus={aiStatus}
              onSelectIncident={handleSelectIncident}
            />
          )}

          {activeTab === "map" && (
            <IncidentMap
              incidents={incidents}
              teams={teams}
              stations={stations}
              selectedIncidentId={selectedDetail?.id}
              onSelectIncident={handleSelectIncident}
              heightClass="h-[380px] sm:h-[560px]"
            />
          )}

          {activeTab === "incidents" && (
            <IncidentsTab
              incidents={incidents}
              teams={teams}
              recommendations={recommendations}
              selectedDetail={selectedDetail}
              loadingDetail={loadingDetail}
              onSelectIncident={(inc) => loadIncidentDetail(inc.id)}
              onRefresh={refreshAll}
            />
          )}

          {activeTab === "stations" && (
            <StationsTab
              stations={stations}
              incidents={incidents}
              teams={teams}
              onRefresh={refreshAll}
            />
          )}

          {activeTab === "monitoring" && (
            <MonitoringTab
              weather={weather}
              weatherStatus={weatherStatus}
              weatherError={weatherError}
              weatherDegradedMsg={weatherDegradedMsg}
              alerts={alerts}
              onRefresh={refreshAll}
            />
          )}

          {activeTab === "admins" && authUser?.is_superuser && <AdminUsersTab />}
        </main>
      </div>
    </div>
  );
}
