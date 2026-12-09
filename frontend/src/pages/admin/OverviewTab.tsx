import { AlertTriangle, CheckCircle2, Cpu, MapPin, ShieldAlert, Siren, Users } from "lucide-react";
import type {
  AIStatusResponse,
  IncidentSummary,
  RescueRecommendationItem,
  RescueTeamItem,
} from "../../api/types";
import { SeverityBadge, StatusBadge } from "../../components/Badges";
import { IncidentMap } from "../../components/IncidentMap";

interface OverviewTabProps {
  incidents: IncidentSummary[];
  teams: RescueTeamItem[];
  recommendations: RescueRecommendationItem[];
  aiStatus: AIStatusResponse | null;
  onSelectIncident: (inc: IncidentSummary) => void;
}

export function OverviewTab({
  incidents,
  teams,
  recommendations,
  aiStatus,
  onSelectIncident,
}: OverviewTabProps) {
  const activeIncidents = incidents.filter((i) => i.is_active);
  const criticalSos = activeIncidents.filter((i) => i.is_sos || i.severity === "CRITICAL");
  const availableTeams = teams.filter((t) => t.availability_status === "AVAILABLE");
  const deployedTeams = teams.filter((t) =>
    ["DEPLOYED", "BUSY", "ASSIGNED", "EN_ROUTE", "ON_SCENE"].includes(t.availability_status)
  );
  const pendingRecs = recommendations.filter(
    (r) => r.approval_status === "PENDING_REVIEW"
  );

  // Pin SOS emergencies at the top of the urgent queue
  const urgentQueue = [...activeIncidents].sort((a, b) => {
    const aSos = a.is_sos ? 1 : 0;
    const bSos = b.is_sos ? 1 : 0;
    return bSos - aSos || b.priority_score - a.priority_score;
  });

  return (
    <div className="space-y-5">
      {/* 5 Compact Operational KPI Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Active Incidents</span>
            <ShieldAlert className="h-4 w-4 text-slate-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-white">{activeIncidents.length}</span>
            <span className="text-[11px] text-slate-400">of {incidents.length}</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl border-[#D92D3A]/45 bg-[#D92D3A]/10 p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-red-300">
            <span>Critical SOS</span>
            <Siren className="h-4 w-4 text-[#D92D3A]" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-red-200">{criticalSos.length}</span>
            <span className="text-[11px] text-red-300/80">urgent queue</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Pending Approvals</span>
            <Cpu className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-amber-300">{pendingRecs.length}</span>
            <span className="text-[11px] text-slate-400">awaiting review</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Deployed Teams</span>
            <AlertTriangle className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-sky-300">{deployedTeams.length}</span>
            <span className="text-[11px] text-slate-400">active units</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Available Teams</span>
            <Users className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-emerald-300">{availableTeams.length}</span>
            <span className="text-[11px] text-slate-400">of {teams.length} ready</span>
          </div>
        </div>
      </div>

      {/* Operational Map + Urgent SOS-First Queue */}
      <div className="grid gap-5 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <IncidentMap
            incidents={incidents}
            teams={teams}
            onSelectIncident={onSelectIncident}
            heightClass="h-[460px]"
          />
        </div>

        <div className="glass-panel flex max-h-[460px] flex-col rounded-2xl p-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Urgent Incident Queue
            </h2>
            {aiStatus?.core_ready && (
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" /> Auto-Triage
              </span>
            )}
          </div>
          <div className="mt-3 flex-1 space-y-2.5 overflow-y-auto pr-1">
            {urgentQueue.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-500">
                No active incidents.
              </p>
            ) : (
              urgentQueue.slice(0, 12).map((inc) => (
                <button
                  key={inc.id}
                  onClick={() => onSelectIncident(inc)}
                  className={`glass-card w-full rounded-xl p-3 text-left transition ${
                    inc.is_sos
                      ? "border-[#D92D3A]/60 bg-[#D92D3A]/10 hover:border-[#D92D3A]"
                      : "hover:border-slate-500/60"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      {inc.is_sos && (
                        <span className="rounded bg-[#D92D3A] px-1.5 py-0.5 text-[10px] font-bold text-white">
                          SOS
                        </span>
                      )}
                      <span className="text-xs font-bold text-white">
                        {inc.incident_type.replace(/_/g, " ")}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <SeverityBadge severity={inc.severity} />
                      <span className="font-mono text-[11px] text-slate-400">
                        {inc.priority_score}
                      </span>
                    </div>
                  </div>
                  <p className="mt-1 line-clamp-1 text-[11px] text-slate-300">
                    {inc.description}
                  </p>
                  <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                    <span className="inline-flex items-center gap-1 font-mono">
                      <MapPin className="h-3 w-3 text-[#D92D3A]" />
                      {inc.latitude.toFixed(4)}, {inc.longitude.toFixed(4)}
                    </span>
                    <StatusBadge status={inc.status} />
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
