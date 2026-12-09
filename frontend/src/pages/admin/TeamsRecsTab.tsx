import { useState } from "react";
import { CheckCircle2, MapPin, ShieldCheck, Users, XCircle } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  RescueRecommendationItem,
  RescueTeamItem,
  TeamAssignmentItem,
} from "../../api/types";
import { SeverityBadge, TeamAvailabilityBadge } from "../../components/Badges";

interface TeamsRecsTabProps {
  teams: RescueTeamItem[];
  recommendations: RescueRecommendationItem[];
  assignments: TeamAssignmentItem[];
  onRefresh: () => Promise<void>;
}

export function TeamsRecsTab({
  teams,
  recommendations,
  assignments,
  onRefresh,
}: TeamsRecsTabProps) {
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  async function handleApprove(recId: string, assignTeam: boolean) {
    setBusyId(recId);
    setFeedback(null);
    try {
      const res = await aegisApi.approveRecommendation(recId, {
        review_notes: notesById[recId]?.trim() || "Approved via Command Centre.",
        assign_team: assignTeam,
      });
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Approval failed.",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleReject(recId: string) {
    setBusyId(recId);
    setFeedback(null);
    try {
      const res = await aegisApi.rejectRecommendation(recId, {
        review_notes: notesById[recId]?.trim() || "Rejected by administrator.",
      });
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Rejection failed.",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleCompleteAssignment(assignmentId: string) {
    setBusyId(assignmentId);
    setFeedback(null);
    try {
      const res = await aegisApi.completeAssignment(
        assignmentId,
        "Completed by field unit; returned to AVAILABLE."
      );
      setFeedback({ ok: true, text: res.detail });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Completion failed.",
      });
    } finally {
      setBusyId(null);
    }
  }

  const pendingRecs = recommendations.filter((r) => r.approval_status === "PENDING_REVIEW");
  const reviewedRecs = recommendations.filter((r) => r.approval_status !== "PENDING_REVIEW");
  const activeAssignments = assignments.filter(
    (a) => a.status !== "COMPLETED" && a.status !== "CANCELLED"
  );

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      {/* Left: Streamlined Human Approval Queue + Active Assignments */}
      <div className="space-y-4 xl:col-span-7">
        <div className="glass-panel flex items-center justify-between gap-3 rounded-2xl p-4">
          <div className="flex items-center gap-3">
            <ShieldCheck className="h-5 w-5 text-[#D92D3A]" />
            <div>
              <h2 className="text-sm font-bold text-white">
                Pending Human Approvals ({pendingRecs.length})
              </h2>
              <p className="text-xs text-slate-400">
                Consequential dispatch decisions require explicit administrator sign-off.
              </p>
            </div>
          </div>
        </div>

        {feedback && (
          <div
            className={`rounded-xl border px-4 py-3 text-xs ${
              feedback.ok
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                : "border-red-500/40 bg-red-500/10 text-red-200"
            }`}
          >
            {feedback.text}
          </div>
        )}

        {/* Pending Approvals */}
        {pendingRecs.length === 0 ? (
          <div className="glass-panel rounded-2xl p-6 text-center text-xs text-slate-400">
            No pending approvals right now.
          </div>
        ) : (
          <div className="space-y-3">
            {pendingRecs.map((rec) => (
              <div
                key={rec.id}
                className="glass-panel rounded-2xl border-amber-500/30 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={rec.priority} />
                    <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                      Needs Review
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-slate-500">
                    {new Date(rec.created_at).toLocaleString()}
                  </span>
                </div>

                <p className="mt-2.5 text-sm font-semibold text-white">
                  {rec.recommendation_text}
                </p>

                {rec.escalation_reason && (
                  <p className="mt-1.5 text-xs text-amber-200">
                    <strong>Why approval is needed:</strong> {rec.escalation_reason}
                  </p>
                )}

                {rec.recommended_team_name && (
                  <p className="mt-1.5 text-xs text-sky-300">
                    Recommended Unit: <strong>{rec.recommended_team_name}</strong> (
                    {rec.recommended_team_code})
                  </p>
                )}

                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
                  <input
                    type="text"
                    value={notesById[rec.id] || ""}
                    onChange={(e) =>
                      setNotesById((prev) => ({ ...prev, [rec.id]: e.target.value }))
                    }
                    placeholder="Audit note / reason..."
                    className="min-w-[160px] flex-1 rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-slate-100"
                  />
                  {rec.recommended_team ? (
                    <button
                      onClick={() => handleApprove(rec.id, true)}
                      disabled={busyId === rec.id}
                      className="rounded-lg bg-[#23865B] px-3 py-2 text-xs font-bold text-white hover:opacity-90 disabled:opacity-50"
                    >
                      Approve &amp; Assign
                    </button>
                  ) : (
                    <button
                      onClick={() => handleApprove(rec.id, false)}
                      disabled={busyId === rec.id}
                      className="rounded-lg bg-[#23865B] px-3 py-2 text-xs font-bold text-white hover:opacity-90 disabled:opacity-50"
                    >
                      Approve
                    </button>
                  )}
                  <button
                    onClick={() => handleReject(rec.id)}
                    disabled={busyId === rec.id}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#D92D3A]/50 bg-[#D92D3A]/15 px-3 py-2 text-xs font-bold text-red-200 hover:bg-[#D92D3A]/25 disabled:opacity-50"
                  >
                    <XCircle className="h-3.5 w-3.5" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Active Unit Assignments */}
        {activeAssignments.length > 0 && (
          <div className="glass-panel rounded-2xl p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-sky-300">
              Active Unit Deployments ({activeAssignments.length})
            </h3>
            <div className="mt-3 space-y-2.5">
              {activeAssignments.map((a) => (
                <div
                  key={a.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-500/30 bg-sky-500/10 p-3 text-xs"
                >
                  <div>
                    <div className="font-bold text-white">
                      {a.team_code} → {a.incident_type.replace(/_/g, " ")} ({a.status})
                    </div>
                    <div className="text-[11px] text-slate-300">
                      {a.station_name ? `${a.station_name} · ` : ""}Assigned by {a.assigned_by}
                    </div>
                  </div>
                  <button
                    onClick={() => handleCompleteAssignment(a.id)}
                    disabled={busyId === a.id}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#23865B] px-3 py-1.5 font-bold text-white hover:opacity-90 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> Release Unit
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Approval Audit History */}
        {reviewedRecs.length > 0 && (
          <div className="glass-panel rounded-2xl p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Approval Audit History ({reviewedRecs.length})
            </h3>
            <div className="mt-2.5 space-y-2">
              {reviewedRecs.slice(0, 10).map((rec) => (
                <div
                  key={rec.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-navy-950/50 px-3 py-2 text-xs"
                >
                  <div>
                    <span
                      className={`mr-2 font-bold ${
                        rec.approval_status === "APPROVED" ? "text-emerald-300" : "text-red-300"
                      }`}
                    >
                      {rec.approval_status}
                    </span>
                    <span className="text-slate-200">{rec.recommendation_text}</span>
                  </div>
                  <span className="text-[11px] text-slate-400">
                    {rec.reviewed_by}
                    {rec.reviewed_at ? ` · ${new Date(rec.reviewed_at).toLocaleTimeString()}` : ""}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Right: Rescue Units Directory */}
      <div className="space-y-4 xl:col-span-5">
        <div className="glass-panel flex items-center gap-2.5 rounded-2xl p-4">
          <Users className="h-5 w-5 text-emerald-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Response Units ({teams.length})</h2>
            <p className="text-xs text-slate-400">
              Assigned units are locked out of the available pool until released.
            </p>
          </div>
        </div>

        <div className="space-y-3">
          {teams.map((team) => (
            <div key={team.id} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-white">{team.name}</span>
                <TeamAvailabilityBadge status={team.availability_status} />
              </div>
              <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-400">
                <span className="font-mono text-slate-300">{team.team_code}</span>
                <span>{team.category_label || team.team_type.replace(/_/g, " ")}</span>
                {team.station_name && <span className="text-sky-300">{team.station_name}</span>}
                <span>{team.personnel_count} personnel</span>
              </div>
              <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                <MapPin className="h-3.5 w-3.5 text-sky-400" />
                {team.current_latitude.toFixed(4)}, {team.current_longitude.toFixed(4)}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
