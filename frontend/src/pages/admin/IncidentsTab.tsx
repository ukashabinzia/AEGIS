import { useState } from "react";
import { CheckCircle2, MapPin, Search } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  IncidentDetail,
  IncidentStatus,
  IncidentSummary,
  IncidentType,
  RescueTeamItem,
  Severity,
} from "../../api/types";
import { SeverityBadge, StatusBadge } from "../../components/Badges";

interface IncidentsTabProps {
  incidents: IncidentSummary[];
  teams: RescueTeamItem[];
  selectedDetail: IncidentDetail | null;
  loadingDetail: boolean;
  onSelectIncident: (inc: IncidentSummary) => void;
  onRefresh: () => Promise<void>;
}

const ALL_STATUSES: IncidentStatus[] = [
  "REPORTED",
  "VERIFIED",
  "DISPATCH_PENDING",
  "IN_PROGRESS",
  "RESOLVED",
  "FALSE_ALARM",
];

const ALL_SEVERITIES: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];

const ALL_TYPES: IncidentType[] = [
  "FLOOD",
  "EARTHQUAKE",
  "FIRE",
  "MEDICAL",
  "STRUCTURAL_COLLAPSE",
  "LANDSLIDE",
  "OTHER",
];

export function IncidentsTab({
  incidents,
  teams,
  selectedDetail,
  loadingDetail,
  onSelectIncident,
  onRefresh,
}: IncidentsTabProps) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");

  const [newStatus, setNewStatus] = useState<IncidentStatus>("VERIFIED");
  const [reason, setReason] = useState("");
  const [assignTeamId, setAssignTeamId] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  // Only AVAILABLE teams belonging to ACTIVE stations (or standalone active teams)
  const availableTeams = teams.filter(
    (t) => t.availability_status === "AVAILABLE" && t.station_is_active !== false
  );

  const COMPATIBLE_CATEGORIES: Record<string, string[]> = {
    MEDICAL: ["MEDICAL_EMT", "GENERAL_RESPONSE"],
    FIRE: ["FIRE_RESCUE", "MEDICAL_EMT"],
    FLOOD: ["FLOOD_BOAT", "EVACUATION", "DISASTER_RESPONSE"],
    EARTHQUAKE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE", "MEDICAL_EMT"],
    STRUCTURAL_COLLAPSE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE"],
    LANDSLIDE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE", "EVACUATION"],
    OTHER: ["GENERAL_RESPONSE", "DISASTER_RESPONSE"],
  };

  const preferredCategories = selectedDetail
    ? COMPATIBLE_CATEGORIES[selectedDetail.incident_type] || []
    : [];

  // Group available teams by parent station, prioritizing category-compatible teams first
  const teamsByStation = availableTeams.reduce<Record<string, RescueTeamItem[]>>((acc, t) => {
    const key = t.station_name || "Unassigned / Mobile Units";
    if (!acc[key]) acc[key] = [];
    acc[key].push(t);
    return acc;
  }, {});
  Object.values(teamsByStation).forEach((list) =>
    list.sort((a, b) => {
      const aMatch = preferredCategories.includes(a.team_type) ? 0 : 1;
      const bMatch = preferredCategories.includes(b.team_type) ? 0 : 1;
      return aMatch - bMatch || a.team_code.localeCompare(b.team_code);
    })
  );

  const selectedTeamObj = availableTeams.find((t) => t.id === assignTeamId) || null;
  const selectedTeamMismatch =
    selectedDetail &&
    selectedTeamObj &&
    preferredCategories.length > 0 &&
    !preferredCategories.includes(selectedTeamObj.team_type);

  const filtered = incidents.filter((inc) => {
    if (statusFilter && inc.status !== statusFilter) return false;
    if (severityFilter && inc.severity !== severityFilter) return false;
    if (typeFilter && inc.incident_type !== typeFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        inc.description.toLowerCase().includes(q) ||
        inc.incident_type.toLowerCase().includes(q) ||
        inc.id.toLowerCase().includes(q)
      );
    }
    return true;
  });

  async function handleStatusSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDetail) return;
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.updateIncidentStatus(selectedDetail.id, {
        status: newStatus,
        reason: reason.trim() || `Updated status to ${newStatus}.`,
      });
      setReason("");
      setFeedback({ ok: true, text: `Status updated to ${newStatus}.` });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to update status.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleManualAssign() {
    if (!selectedDetail || !assignTeamId) return;
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.createAssignment({
        incident_id: selectedDetail.id,
        team_id: assignTeamId,
        notes: "Assigned from Incident Detail panel.",
      });
      setAssignTeamId("");
      setFeedback({ ok: true, text: "Rescue unit assigned and marked EN ROUTE." });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to assign unit.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleCompleteAssignment(assignmentId: string) {
    setSaving(true);
    setFeedback(null);
    try {
      const res = await aegisApi.completeAssignment(
        assignmentId,
        "Incident resolved and unit released back to AVAILABLE."
      );
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to complete assignment.",
      });
    } finally {
      setSaving(false);
    }
  }

  const latestAnalysis = selectedDetail?.ai_analyses?.[0] || null;

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      {/* Left: Concise Incident List */}
      <div className="space-y-4 xl:col-span-6">
        <div className="glass-panel grid gap-3 rounded-2xl p-4 sm:grid-cols-3">
          <div className="relative sm:col-span-3">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search incidents..."
              className="w-full rounded-xl border border-slate-700 bg-navy-950 py-2 pl-9 pr-3 text-xs text-slate-100 placeholder:text-slate-500"
            />
          </div>
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-slate-200"
          >
            <option value="">All Priorities</option>
            {ALL_SEVERITIES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-slate-200"
          >
            <option value="">All Statuses</option>
            {ALL_STATUSES.map((s) => (
              <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
            ))}
          </select>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-slate-200"
          >
            <option value="">All Types</option>
            {ALL_TYPES.map((t) => (
              <option key={t} value={t}>{t.replace(/_/g, " ")}</option>
            ))}
          </select>
        </div>

        <div className="space-y-2.5">
          {filtered.length === 0 ? (
            <div className="glass-panel rounded-2xl p-8 text-center text-xs text-slate-500">
              No incidents match the current filters.
            </div>
          ) : (
            filtered.map((inc) => {
              const selected = selectedDetail?.id === inc.id;
              return (
                <button
                  key={inc.id}
                  onClick={() => onSelectIncident(inc)}
                  className={`glass-card w-full rounded-xl p-3.5 text-left transition ${
                    selected ? "border-sky-400/70 bg-sky-500/10" : "hover:border-slate-500/60"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-bold text-white">
                      {inc.incident_type.replace(/_/g, " ")}
                    </span>
                    <div className="flex items-center gap-2">
                      <SeverityBadge severity={inc.severity} />
                      <span className="font-mono text-xs text-slate-300">
                        {inc.priority_score}
                      </span>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                    <span className="inline-flex items-center gap-1 font-mono text-[11px]">
                      <MapPin className="h-3.5 w-3.5 text-red-400" />
                      {inc.latitude.toFixed(4)}, {inc.longitude.toFixed(4)}
                    </span>
                    <span>{new Date(inc.created_at).toLocaleString()}</span>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-xs">
                    <StatusBadge status={inc.status} />
                    <span className="text-xs font-medium text-sky-300">
                      {inc.active_assignment
                        ? `Assigned: ${inc.active_assignment.team_code}`
                        : "Unassigned"}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Right: Complete Opened Incident Detail */}
      <div className="glass-panel rounded-2xl p-5 xl:col-span-6">
        {loadingDetail ? (
          <p className="py-12 text-center text-xs text-slate-400">Loading incident details...</p>
        ) : !selectedDetail ? (
          <p className="py-12 text-center text-xs text-slate-500">
            Select an incident to view full reports, verification, automated intelligence,
            assignments, and status history.
          </p>
        ) : (
          <div className="space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <SeverityBadge severity={selectedDetail.severity} />
                  <StatusBadge status={selectedDetail.status} />
                </div>
                <h3 className="mt-2 text-lg font-bold text-white">
                  {selectedDetail.incident_type.replace(/_/g, " ")}
                </h3>
                <p className="font-mono text-[11px] text-slate-500">{selectedDetail.id}</p>
              </div>
              <div className="text-right text-xs text-slate-400">
                <div>Priority Score: <strong className="text-white">{selectedDetail.priority_score}/100</strong></div>
                <div>{selectedDetail.report_count} corroborating report(s)</div>
              </div>
            </div>

            {/* Prominent Citizen Identity & Full Complaint Message */}
            <div className="rounded-xl border border-slate-700/80 bg-navy-950/75 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-bold text-white">
                  Reported by: {selectedDetail.citizen_name || selectedDetail.reporter_identifier || "Citizen"}
                  {selectedDetail.citizen_username ? ` (@${selectedDetail.citizen_username})` : ""}
                </span>
                <span className="font-mono text-[11px] text-slate-400">
                  {selectedDetail.source} · {new Date(selectedDetail.created_at).toLocaleString()}
                </span>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-slate-100">
                {selectedDetail.description}
              </p>
              <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11px] text-slate-400">
                <span>GPS: {selectedDetail.latitude.toFixed(5)}, {selectedDetail.longitude.toFixed(5)}</span>
                {selectedDetail.reporter_identifier && (
                  <span>ID: {selectedDetail.reporter_identifier}</span>
                )}
              </div>
            </div>

            {/* Active Deployed Units (Supports Multi-Team Deployment per Incident) */}
            {(() => {
              const deployedList =
                selectedDetail.active_assignments && selectedDetail.active_assignments.length > 0
                  ? selectedDetail.active_assignments
                  : selectedDetail.active_assignment
                  ? [selectedDetail.active_assignment]
                  : [];

              return (
                <div className="space-y-2.5">
                  {deployedList.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-sky-300">
                        Deployed Teams ({deployedList.length})
                      </div>
                      {deployedList.map((asn) => (
                        <div
                          key={asn.id}
                          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-500/35 bg-sky-500/10 p-3.5 text-xs"
                        >
                          <div>
                            <span className="font-bold text-sky-200">
                              {asn.team_name} ({asn.team_code}) ·{" "}
                              {asn.team_type.replace(/_/g, " ")}
                            </span>
                            <p className="mt-0.5 text-slate-300">
                              {asn.station_name ? `Station: ${asn.station_name} · ` : ""}
                              Status: {asn.status} · Assigned by {asn.assigned_by}
                            </p>
                          </div>
                          <button
                            onClick={() => handleCompleteAssignment(asn.id)}
                            disabled={saving}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {deployedList.length > 1 ? "Release Unit" : "Complete & Resolve"}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}

                  {selectedDetail.is_active && (
                    <div className="space-y-2 rounded-xl border border-slate-800 bg-navy-950/60 p-3 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={assignTeamId}
                          onChange={(e) => setAssignTeamId(e.target.value)}
                          className="min-w-[200px] flex-1 rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-slate-100"
                        >
                          <option value="">
                            {deployedList.length > 0
                              ? "Deploy additional available team (grouped by station)..."
                              : "Select available team (grouped by station)..."}
                          </option>
                          {Object.entries(teamsByStation).map(([stationLabel, stationTeams]) => (
                            <optgroup key={stationLabel} label={stationLabel}>
                              {stationTeams.map((t) => {
                                const isMatch = preferredCategories.includes(t.team_type);
                                return (
                                  <option key={t.id} value={t.id}>
                                    {isMatch ? "★ " : ""}
                                    {t.team_code} — {t.name} (
                                    {t.category_label || t.team_type.replace(/_/g, " ")})
                                  </option>
                                );
                              })}
                            </optgroup>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={handleManualAssign}
                          disabled={!assignTeamId || saving}
                          className="rounded-lg bg-sky-600 px-3.5 py-2 font-bold text-white hover:bg-sky-500 disabled:opacity-40"
                        >
                          {deployedList.length > 0 ? "Deploy Additional Team" : "Deploy Team"}
                        </button>
                      </div>
                      {selectedTeamMismatch && (
                        <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-200">
                          Compatibility notice: <strong>{selectedTeamObj?.name}</strong> (
                          {selectedTeamObj?.category_label || selectedTeamObj?.team_type}) is not a
                          primary category match for{" "}
                          <strong>{selectedDetail.incident_type.replace(/_/g, " ")}</strong>. You
                          may still deploy if operationally needed.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              );
            })()}

            {/* Latest Automated 5-Agent Assessment */}
            {latestAnalysis && (
              <div className="rounded-xl border border-slate-800 bg-navy-950/60 p-3.5 text-xs">
                <div className="flex items-center justify-between text-slate-400">
                  <span className="font-semibold uppercase tracking-wider text-sky-300">
                    Automated Intelligence Summary
                  </span>
                  {latestAnalysis.confidence_score !== null && (
                    <span className="font-mono">
                      Advisory Conf {(latestAnalysis.confidence_score * 100).toFixed(0)}%
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-slate-200">{latestAnalysis.summary_text}</p>
              </div>
            )}

            {/* Status Update (Identity locked to authenticated backend admin) */}
            <form
              onSubmit={handleStatusSubmit}
              className="space-y-2.5 rounded-xl border border-slate-800 bg-navy-950/50 p-3.5"
            >
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Update Operational Status
              </h4>
              <div className="flex flex-wrap gap-2">
                <select
                  value={newStatus}
                  onChange={(e) => setNewStatus(e.target.value as IncidentStatus)}
                  className="rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
                >
                  {ALL_STATUSES.map((s) => (
                    <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
                  ))}
                </select>
                <input
                  type="text"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Reason / operational notes..."
                  className="min-w-[160px] flex-1 rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
                />
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-slate-100 px-3.5 py-2 text-xs font-bold text-navy-950 hover:bg-white disabled:opacity-50"
                >
                  Update
                </button>
              </div>
            </form>

            {feedback && (
              <p className={`text-xs ${feedback.ok ? "text-emerald-300" : "text-red-300"}`}>
                {feedback.text}
              </p>
            )}

            {/* Linked Reports & Audit History */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Citizen Reports ({selectedDetail.reports.length})
                </h4>
                <div className="mt-2 space-y-2">
                  {selectedDetail.reports.map((r) => (
                    <div
                      key={r.id}
                      className="rounded-lg border border-slate-800 bg-navy-950/60 p-2.5 text-xs"
                    >
                      <div className="text-[10px] text-slate-500">
                        {r.reporter_identifier || "Guest"} · {r.source} ·{" "}
                        {new Date(r.reported_at).toLocaleTimeString()}
                      </div>
                      <p className="mt-1 text-slate-200">{r.description}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Status History ({selectedDetail.status_history.length})
                </h4>
                <div className="mt-2 space-y-1.5">
                  {selectedDetail.status_history.map((h) => (
                    <div
                      key={h.id}
                      className="rounded-lg border border-slate-800/80 bg-navy-950/40 p-2 text-xs"
                    >
                      <div className="font-semibold text-slate-200">
                        {h.previous_status ? `${h.previous_status} → ` : ""}
                        {h.new_status}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {h.changed_by} · {new Date(h.changed_at).toLocaleTimeString()}
                      </div>
                      {h.reason && <p className="mt-0.5 text-[11px] text-slate-300">{h.reason}</p>}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
