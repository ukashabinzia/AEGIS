import { AlertTriangle, CheckCircle2, Cpu, MapPin, ShieldAlert, Users } from "lucide-react";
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
  const criticalHigh = activeIncidents.filter(
    (i) => i.severity === "CRITICAL" || i.severity === "HIGH"
  );
  const availableTeams = teams.filter((t) => t.availability_status === "AVAILABLE");
  const pendingRecs = recommendations.filter(
    (r) => r.approval_status === "PENDING_REVIEW"
  );

  return (
    <div className="space-y-6">
      {/* KPI Summary Row */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Active Incidents</span>
            <ShieldAlert className="h-4 w-4 text-slate-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-bold text-white">{activeIncidents.length}</span>
            <span className="text-xs text-slate-400">of {incidents.length} total</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl border-red-500/25 p-4">
          <div className="flex items-center justify-between text-xs text-red-300">
            <span>Critical / High Priority</span>
            <AlertTriangle className="h-4 w-4 text-red-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-bold text-red-300">{criticalHigh.length}</span>
            <span className="text-xs text-slate-400">active escalations</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Units Ready</span>
            <Users className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-bold text-emerald-300">{availableTeams.length}</span>
            <span className="text-xs text-slate-400">of {teams.length} units</span>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Pending Human Review</span>
            <Cpu className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-bold text-amber-300">{pendingRecs.length}</span>
            <span className="text-xs text-slate-400">escalated items</span>
          </div>
        </div>
      </div>

      {/* Operational Map + Concise Incident Queue */}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <IncidentMap
            incidents={incidents}
            teams={teams}
            onSelectIncident={onSelectIncident}
            heightClass="h-[440px]"
          />
        </div>

        <div className="glass-panel flex flex-col rounded-2xl p-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Active Incident Queue
            </h2>
            {aiStatus?.core_ready && (
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" /> Auto-Triage Active
              </span>
            )}
          </div>
          <div className="mt-3 flex-1 space-y-2.5 overflow-y-auto pr-1">
            {activeIncidents.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                No active incidents.
              </p>
            ) : (
              activeIncidents.slice(0, 8).map((inc) => (
                <button
                  key={inc.id}
                  onClick={() => onSelectIncident(inc)}
                  className="glass-card w-full rounded-xl p-3 text-left transition hover:border-slate-500/60"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-white">
                      {inc.incident_type.replace(/_/g, " ")}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <SeverityBadge severity={inc.severity} />
                      <span className="font-mono text-[11px] text-slate-400">
                        {inc.priority_score}
                      </span>
                    </div>
                  </div>
                  <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                    <span className="inline-flex items-center gap-1 font-mono">
                      <MapPin className="h-3 w-3 text-red-400" />
                      {inc.latitude.toFixed(4)}, {inc.longitude.toFixed(4)}
                    </span>
                    <span>{new Date(inc.created_at).toLocaleTimeString()}</span>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-[11px]">
                    <StatusBadge status={inc.status} />
                    <span className="text-sky-300">
                      {inc.active_assignment
                        ? inc.active_assignment.team_code
                        : "Unassigned"}
                    </span>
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
