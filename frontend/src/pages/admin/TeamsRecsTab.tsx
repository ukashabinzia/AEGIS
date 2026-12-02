import { useState } from "react";
import { CheckCircle2, MapPin, ShieldCheck, Users } from "lucide-react";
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

  const activeAssignments = assignments.filter(
    (a) => a.status !== "COMPLETED" && a.status !== "CANCELLED"
  );

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      {/* Left: Human Approval Queue + Active Assignments */}
      <div className="space-y-4 xl:col-span-7">
        <div className="glass-panel flex items-center gap-3 rounded-2xl p-4">
          <ShieldCheck className="h-5 w-5 text-amber-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Human Approval &amp; Assignment Queue</h2>
            <p className="text-xs text-slate-400">
              All approvals are recorded under your authenticated operator account.
            </p>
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

        {activeAssignments.length > 0 && (
          <div className="glass-panel rounded-2xl p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-sky-300">
              Active Unit Assignments ({activeAssignments.length})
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
                      Assigned by {a.assigned_by} {a.is_simulation ? "· Simulation" : ""}
                    </div>
                  </div>
                  <button
                    onClick={() => handleCompleteAssignment(a.id)}
                    disabled={busyId === a.id}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> Complete &amp; Release Unit
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-3">
          {recommendations.map((rec) => {
            const isPending = rec.approval_status === "PENDING_REVIEW";
            return (
              <div key={rec.id} className="glass-panel rounded-2xl p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={rec.priority} />
                    <span
                      className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                        isPending
                          ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                          : "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                      }`}
                    >
                      {rec.approval_status.replace(/_/g, " ")}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-slate-500">
                    {new Date(rec.created_at).toLocaleString()}
                  </span>
                </div>

                <p className="mt-2.5 text-sm font-medium text-white">
                  {rec.recommendation_text}
                </p>
                {rec.escalation_reason && (
                  <p className="mt-1.5 text-xs text-amber-200">
                    <strong>Escalation:</strong> {rec.escalation_reason}
                  </p>
                )}
                {rec.recommended_team_name && (
                  <p className="mt-1.5 text-xs text-sky-300">
                    Candidate Unit: <strong>{rec.recommended_team_name}</strong> (
                    {rec.recommended_team_code})
                  </p>
                )}

                {isPending ? (
                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
                    <input
                      type="text"
                      value={notesById[rec.id] || ""}
                      onChange={(e) =>
                        setNotesById((prev) => ({ ...prev, [rec.id]: e.target.value }))
                      }
                      placeholder="Review notes..."
                      className="min-w-[160px] flex-1 rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-slate-100"
                    />
                    <button
                      onClick={() => handleApprove(rec.id, false)}
                      disabled={busyId === rec.id}
                      className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs font-bold text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                    >
                      Approve Only
                    </button>
                    {rec.recommended_team && (
                      <button
                        onClick={() => handleApprove(rec.id, true)}
                        disabled={busyId === rec.id}
                        className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        Approve &amp; Assign Unit
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="mt-2.5 border-t border-slate-800 pt-2 text-[11px] text-emerald-300">
                    Approved by <strong>{rec.reviewed_by}</strong>
                    {rec.reviewed_at ? ` · ${new Date(rec.reviewed_at).toLocaleString()}` : ""}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Right: Rescue Units Directory */}
      <div className="space-y-4 xl:col-span-5">
        <div className="glass-panel flex items-center gap-2.5 rounded-2xl p-4">
          <Users className="h-5 w-5 text-emerald-400" />
          <div>
            <h2 className="text-sm font-bold text-white">Response Units ({teams.length})</h2>
            <p className="text-xs text-slate-400">
              Assigned units are locked out of the available pool until completion.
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
                <span>{team.team_type.replace(/_/g, " ")}</span>
                <span>{team.personnel_count} personnel</span>
              </div>
              <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                <MapPin className="h-3.5 w-3.5 text-sky-400" />
                {team.current_latitude.toFixed(4)}, {team.current_longitude.toFixed(4)}
              </div>
              {team.resources.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-800 pt-2">
                  {team.resources.map((res) => (
                    <span
                      key={res.id}
                      className="rounded border border-slate-700 bg-navy-950 px-2 py-0.5 text-[11px] text-slate-300"
                    >
                      {res.name} ×{res.quantity}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
