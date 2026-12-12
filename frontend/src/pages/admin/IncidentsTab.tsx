import { useEffect, useState } from "react";
import { CheckCircle2, Lock, MapPin, Search, ShieldCheck, Siren, X, XCircle } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  IncidentDetail,
  IncidentStatus,
  IncidentSummary,
  IncidentType,
  RescueRecommendationItem,
  RescueTeamItem,
  Severity,
} from "../../api/types";
import { SeverityBadge, StatusBadge } from "../../components/Badges";

interface IncidentsTabProps {
  incidents: IncidentSummary[];
  teams: RescueTeamItem[];
  recommendations?: RescueRecommendationItem[];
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
  "REJECTED",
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

const COMPATIBLE_CATEGORIES: Record<string, string[]> = {
  MEDICAL: ["MEDICAL_EMT", "GENERAL_RESPONSE"],
  FIRE: ["FIRE_RESCUE", "MEDICAL_EMT"],
  FLOOD: ["FLOOD_BOAT", "EVACUATION", "DISASTER_RESPONSE"],
  EARTHQUAKE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE", "MEDICAL_EMT"],
  STRUCTURAL_COLLAPSE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE"],
  LANDSLIDE: ["SEARCH_AND_RESCUE", "DISASTER_RESPONSE", "EVACUATION"],
  OTHER: ["GENERAL_RESPONSE", "DISASTER_RESPONSE"],
};

export function IncidentsTab({
  incidents,
  teams,
  recommendations = [],
  selectedDetail,
  loadingDetail,
  onSelectIncident,
  onRefresh,
}: IncidentsTabProps) {
  const [search, setSearch] = useState("");
  const [sosOnly, setSosOnly] = useState(false);
  const [pendingApprovalOnly, setPendingApprovalOnly] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const [newStatus, setNewStatus] = useState<IncidentStatus>("VERIFIED");
  const [overrideSeverity, setOverrideSeverity] = useState<Severity | "">("");
  const [reason, setReason] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const [assignTeamId, setAssignTeamId] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const pendingIncidentIds = new Set(
    recommendations
      .filter((r) => r.approval_status === "PENDING_REVIEW")
      .map((r) => r.incident)
  );

  useEffect(() => {
    if (selectedDetail) {
      setNewStatus(selectedDetail.status);
      setOverrideSeverity("");
      setFeedback(null);
    }
  }, [selectedDetail?.id, selectedDetail?.status]);

  const availableTeams = teams.filter(
    (t) => t.availability_status === "AVAILABLE" && t.station_is_active !== false
  );

  const preferredCategories = selectedDetail
    ? selectedDetail.recommended_team_categories && selectedDetail.recommended_team_categories.length > 0
      ? selectedDetail.recommended_team_categories
      : COMPATIBLE_CATEGORIES[selectedDetail.incident_type] || []
    : [];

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

  const filtered = incidents
    .filter((inc) => {
      if (sosOnly && !inc.is_sos) return false;
      if (pendingApprovalOnly && !pendingIncidentIds.has(inc.id)) return false;
      if (statusFilter && inc.status !== statusFilter) return false;
      if (!statusFilter && inc.status === "REJECTED") return false;
      if (severityFilter && inc.severity !== severityFilter) return false;
      if (typeFilter && inc.incident_type !== typeFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return (
          inc.description.toLowerCase().includes(q) ||
          inc.incident_type.toLowerCase().includes(q) ||
          (inc.citizen_name || "").toLowerCase().includes(q) ||
          inc.id.toLowerCase().includes(q)
        );
      }
      return true;
    })
    .sort((a, b) => {
      const aSos = a.is_sos ? 1 : 0;
      const bSos = b.is_sos ? 1 : 0;
      return bSos - aSos || b.priority_score - a.priority_score;
    });

  function handleSelectRow(inc: IncidentSummary) {
    onSelectIncident(inc);
    setMobileDrawerOpen(true);
  }

  async function handleStatusSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDetail) return;
    if (overrideSeverity && overrideSeverity !== selectedDetail.severity && !reason.trim()) {
      setFeedback({ ok: false, text: "A written reason is required to override severity." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.updateIncidentStatus(selectedDetail.id, {
        status: newStatus,
        severity: overrideSeverity || undefined,
        reason: reason.trim() || `Updated status to ${newStatus}.`,
      });
      setReason("");
      setOverrideSeverity("");
      setFeedback({ ok: true, text: `Incident updated (${newStatus}).` });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to update incident.",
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
        notes: "Assigned from Incident Master-Detail panel.",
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

  async function handleApproveRec(recId: string, assignTeam: boolean) {
    setSaving(true);
    setFeedback(null);
    try {
      const res = await aegisApi.approveRecommendation(recId, {
        review_notes: approvalNote.trim() || "Approved from Incidents & Approvals.",
        assign_team: assignTeam,
      });
      setApprovalNote("");
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Approval failed.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleRejectRec(recId: string) {
    const note = approvalNote.trim() || "Rejected by administrator.";
    if (!window.confirm("Reject this incident and remove it from the active operational map?")) {
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const res = await aegisApi.rejectRecommendation(recId, {
        review_notes: note,
        reject_incident: true,
      });
      setApprovalNote("");
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Rejection failed.",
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
        "Unit completed response and released back to AVAILABLE."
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

  const detailContent = loadingDetail ? (
    <p className="py-16 text-center text-xs text-slate-400">Loading incident details...</p>
  ) : !selectedDetail ? (
    <p className="py-16 text-center text-xs text-slate-500">
      Select an incident from the list to inspect citizen details, E2E cryptographic provenance,
      AI triage recommendations, and team assignments.
    </p>
  ) : (
    <div className="space-y-4">
      {/* Detail Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-3.5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            {selectedDetail.is_sos && (
              <span className="inline-flex items-center gap-1 rounded-md bg-[#D92D3A] px-2 py-0.5 text-[11px] font-bold text-white">
                <Siren className="h-3 w-3" /> CRITICAL SOS
              </span>
            )}
            <SeverityBadge severity={selectedDetail.severity} />
            <StatusBadge status={selectedDetail.status} />
          </div>
          <h3 className="mt-2 text-lg font-bold text-white">
            {selectedDetail.incident_type.replace(/_/g, " ")}
          </h3>
          <p className="font-mono text-[11px] text-slate-500">{selectedDetail.id}</p>
        </div>
        <div className="text-right text-xs text-slate-400">
          <div>
            Priority Score: <strong className="text-white">{selectedDetail.priority_score}/100</strong>
          </div>
          <div>{selectedDetail.report_count} report(s)</div>
        </div>
      </div>

      {/* Citizen Identity & Original Message */}
      <div className="rounded-xl border border-slate-700/80 bg-navy-950/75 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-bold text-white">
            Citizen: {selectedDetail.citizen_name || selectedDetail.reporter_identifier || "Unknown"}
            {selectedDetail.citizen_username ? ` (@${selectedDetail.citizen_username})` : ""}
          </span>
          <span className="font-mono text-[11px] text-slate-400">
            {selectedDetail.source} · {new Date(selectedDetail.created_at).toLocaleString()}
          </span>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-slate-100">{selectedDetail.description}</p>
        <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11px] text-slate-400">
          <span>
            GPS: {selectedDetail.latitude.toFixed(5)}, {selectedDetail.longitude.toFixed(5)}
          </span>
          {selectedDetail.priority_decision_reason && (
            <span className="text-slate-300">{selectedDetail.priority_decision_reason}</span>
          )}
        </div>
      </div>

      {/* E2E Security & Relay Provenance (when delivered via offline E2E sync) */}
      {selectedDetail.e2e_security && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-bold text-emerald-300">
              {selectedDetail.e2e_security.is_e2e_encrypted ? (
                <Lock className="h-3.5 w-3.5" />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" />
              )}
              {selectedDetail.e2e_security.is_e2e_encrypted
                ? "E2E Encrypted (RSA-3072 + AES-256-GCM) · Original Sender Verified"
                : `Synced Offline (${selectedDetail.e2e_security.protocol_version})`}
            </span>
            <span className="font-mono text-[11px] text-emerald-200/80">
              Device: {selectedDetail.e2e_security.original_device_id}
            </span>
          </div>
          {selectedDetail.e2e_security.relay_chain.length > 0 && (
            <div className="mt-2 text-[11px] text-slate-200">
              Relay Hops ({selectedDetail.e2e_security.relay_chain.length}):{" "}
              {selectedDetail.e2e_security.relay_chain
                .map(
                  (h) =>
                    `#${h.hop_number} ${h.relay_device_id}${
                      h.relay_signature_verified ? " (signed)" : ""
                    }`
                )
                .join(" → ")}
            </div>
          )}
        </div>
      )}

      {/* Recommended Responder Categories */}
      {preferredCategories.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Recommended Resources:
          </span>
          {preferredCategories.map((cat) => (
            <span
              key={cat}
              className="rounded-full border border-sky-500/35 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-sky-200"
            >
              {cat.replace(/_/g, " ")}
            </span>
          ))}
        </div>
      )}

      {/* Active Deployed Units & Multi-Team Assignment */}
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
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-500/35 bg-sky-500/10 p-3 text-xs"
                  >
                    <div>
                      <span className="font-bold text-sky-200">
                        {asn.team_name} ({asn.team_code}) · {asn.team_type.replace(/_/g, " ")}
                      </span>
                      <p className="mt-0.5 text-slate-300">
                        {asn.station_name ? `Station: ${asn.station_name} · ` : ""}
                        Status: {asn.status} · Assigned by {asn.assigned_by}
                      </p>
                    </div>
                    <button
                      onClick={() => handleCompleteAssignment(asn.id)}
                      disabled={saving}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#23865B] px-3 py-1.5 font-bold text-white hover:opacity-90 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Release Unit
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
                        ? "Deploy additional team (grouped by station)..."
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
                    className="rounded-lg bg-[#D92D3A] px-3.5 py-2 font-bold text-white hover:bg-[#b91c28] disabled:opacity-40"
                  >
                    {deployedList.length > 0 ? "Deploy Additional" : "Deploy Team"}
                  </button>
                </div>
                {selectedTeamMismatch && (
                  <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-200">
                    Compatibility notice: <strong>{selectedTeamObj?.name}</strong> is not a primary
                    category match for <strong>{selectedDetail.incident_type.replace(/_/g, " ")}</strong>.
                  </p>
                )}
              </div>
            )}
          </div>
        );
      })()}

      {/* Consolidated Human Approval Actions (inside selected incident detail) */}
      {(() => {
        const pendingRecs = (selectedDetail.recommendations || []).filter(
          (r) => r.approval_status === "PENDING_REVIEW"
        );
        if (pendingRecs.length === 0) return null;
        return (
          <div className="space-y-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-bold uppercase tracking-wider text-amber-300">
                Pending Human Approval ({pendingRecs.length})
              </span>
              <span className="text-[10px] text-amber-200/80">Mandatory dispatcher sign-off</span>
            </div>
            {pendingRecs.map((rec) => (
              <div key={rec.id} className="space-y-2 rounded-lg border border-amber-500/25 bg-navy-950/70 p-3">
                <p className="font-semibold text-white">{rec.recommendation_text}</p>
                {rec.escalation_reason && (
                  <p className="text-[11px] text-amber-200">
                    <strong>Reason:</strong> {rec.escalation_reason}
                  </p>
                )}
                {rec.recommended_team_name && (
                  <p className="text-[11px] text-sky-300">
                    Recommended Unit: <strong>{rec.recommended_team_name}</strong> ({rec.recommended_team_code})
                  </p>
                )}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <input
                    type="text"
                    value={approvalNote}
                    onChange={(e) => setApprovalNote(e.target.value)}
                    placeholder="Approval / rejection reason..."
                    className="min-w-[150px] flex-1 rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-1.5 text-xs text-slate-100"
                  />
                  {rec.recommended_team ? (
                    <button
                      type="button"
                      onClick={() => handleApproveRec(rec.id, true)}
                      disabled={saving}
                      className="rounded-lg bg-[#23865B] px-3 py-1.5 font-bold text-white hover:opacity-90 disabled:opacity-50"
                    >
                      Approve &amp; Assign
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleApproveRec(rec.id, false)}
                      disabled={saving}
                      className="rounded-lg bg-[#23865B] px-3 py-1.5 font-bold text-white hover:opacity-90 disabled:opacity-50"
                    >
                      Approve
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleRejectRec(rec.id)}
                    disabled={saving}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#D92D3A]/60 bg-[#D92D3A]/20 px-3 py-1.5 font-bold text-red-200 hover:bg-[#D92D3A]/35 disabled:opacity-50"
                  >
                    <XCircle className="h-3.5 w-3.5" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        );
      })()}

      {/* AI Triage Summary */}
      {latestAnalysis && (
        <div className="rounded-xl border border-slate-800 bg-navy-950/60 p-3.5 text-xs">
          <div className="flex items-center justify-between text-slate-400">
            <span className="font-semibold uppercase tracking-wider text-sky-300">
              AI Triage &amp; Coordination Summary
            </span>
            {latestAnalysis.confidence_score !== null && (
              <span className="font-mono">
                Conf {(latestAnalysis.confidence_score * 100).toFixed(0)}%
              </span>
            )}
          </div>
          <p className="mt-1.5 text-slate-200">{latestAnalysis.summary_text}</p>
        </div>
      )}

      {/* Status & Audited Severity Override */}
      <form
        onSubmit={handleStatusSubmit}
        className="space-y-2.5 rounded-xl border border-slate-800 bg-navy-950/50 p-3.5"
      >
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Update Status / Audited Priority Override
        </h4>
        <div className="flex flex-wrap gap-2">
          <select
            value={newStatus}
            onChange={(e) => setNewStatus(e.target.value as IncidentStatus)}
            className="rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
          >
            {ALL_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s.replace(/_/g, " ")}
              </option>
            ))}
          </select>
          <select
            value={overrideSeverity}
            onChange={(e) => setOverrideSeverity(e.target.value as Severity | "")}
            className="rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
          >
            <option value="">Keep Severity ({selectedDetail.severity})</option>
            {ALL_SEVERITIES.map((s) => (
              <option key={s} value={s}>
                Override → {s}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Audit reason (required for severity change)..."
            className="min-w-[160px] flex-1 rounded-lg border border-slate-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
          />
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-slate-100 px-3.5 py-2 text-xs font-bold text-navy-950 hover:bg-white disabled:opacity-50"
          >
            Save
          </button>
        </div>
      </form>

      {feedback && (
        <p className={`text-xs font-medium ${feedback.ok ? "text-emerald-300" : "text-red-300"}`}>
          {feedback.text}
        </p>
      )}

      {/* Linked Reports & Audit History */}
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Linked Reports ({selectedDetail.reports.length})
          </h4>
          <div className="mt-2 space-y-2">
            {selectedDetail.reports.map((r) => (
              <div
                key={r.id}
                className="rounded-lg border border-slate-800 bg-navy-950/60 p-2.5 text-xs"
              >
                <div className="text-[10px] text-slate-500">
                  {r.reporter_identifier || "Citizen"} · {r.source} ·{" "}
                  {new Date(r.reported_at).toLocaleTimeString()}
                </div>
                <p className="mt-1 text-slate-200">{r.description}</p>
              </div>
            ))}
          </div>
        </div>

        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Audit History ({selectedDetail.status_history.length})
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
  );

  return (
    <>
      {/* True Fixed-Viewport Master-Detail Split (Details NEVER append at the bottom of the page) */}
      <div className="grid gap-5 lg:h-[calc(100vh-10.5rem)] lg:grid-cols-[400px_1fr]">
        {/* LEFT PANEL: Filters + Independently Scrollable Incident List */}
        <div className="flex min-h-0 flex-col gap-3">
          <div className="glass-panel shrink-0 space-y-2.5 rounded-2xl p-3.5">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search citizen, type, description..."
                className="w-full rounded-xl border border-slate-700 bg-navy-950 py-2 pl-9 pr-3 text-xs text-slate-100 placeholder:text-slate-500"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200"
              >
                <option value="">All Priority</option>
                {ALL_SEVERITIES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200"
              >
                <option value="">All Status</option>
                {ALL_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200"
              >
                <option value="">All Types</option>
                {ALL_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setSosOnly(!sosOnly)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-semibold transition ${
                    sosOnly
                      ? "border-[#D92D3A] bg-[#D92D3A]/20 text-red-200"
                      : "border-slate-700 text-slate-300 hover:border-slate-500"
                  }`}
                >
                  <Siren className="h-3 w-3 text-[#D92D3A]" />
                  SOS
                </button>
                <button
                  type="button"
                  onClick={() => setPendingApprovalOnly(!pendingApprovalOnly)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-semibold transition ${
                    pendingApprovalOnly
                      ? "border-amber-400 bg-amber-500/20 text-amber-200"
                      : "border-slate-700 text-slate-300 hover:border-slate-500"
                  }`}
                >
                  Approvals ({pendingIncidentIds.size})
                </button>
              </div>
              <span className="text-slate-400">{filtered.length} shown</span>
            </div>
          </div>

          <div className="flex-1 space-y-2 overflow-y-auto pr-1">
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
                    onClick={() => handleSelectRow(inc)}
                    className={`glass-card w-full rounded-xl p-3 text-left transition ${
                      selected
                        ? "border-[#D92D3A] bg-[#D92D3A]/15 ring-1 ring-[#D92D3A]/50"
                        : inc.is_sos
                        ? "border-[#D92D3A]/45 hover:border-[#D92D3A]"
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
                        <span className="font-mono text-[11px] text-slate-300">
                          {inc.priority_score}
                        </span>
                      </div>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] text-slate-300">
                      {inc.description}
                    </p>
                    <div className="mt-2 flex items-center justify-between text-[11px]">
                      <StatusBadge status={inc.status} />
                      <span className="inline-flex items-center gap-1 font-mono text-[10px] text-slate-400">
                        <MapPin className="h-3 w-3 text-[#D92D3A]" />
                        {inc.active_assignment
                          ? inc.active_assignment.team_code
                          : "Unassigned"}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* RIGHT PANEL (Desktop): Fixed Independently Scrollable Selected Incident Detail */}
        <div className="glass-panel hidden min-h-0 overflow-y-auto rounded-2xl p-5 lg:block">
          {detailContent}
        </div>
      </div>

      {/* MOBILE / SMALL-SCREEN DETAIL DRAWER */}
      {mobileDrawerOpen && selectedDetail && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm lg:hidden">
          <div className="flex h-full w-full max-w-xl flex-col bg-navy-950 p-4 shadow-2xl">
            <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-2.5">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Incident Details
              </span>
              <button
                onClick={() => setMobileDrawerOpen(false)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-200"
              >
                <X className="h-3.5 w-3.5" /> Close
              </button>
            </div>
            <div className="flex-1 overflow-y-auto pr-1">{detailContent}</div>
          </div>
        </div>
      )}
    </>
  );
}
