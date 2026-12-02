import { AlertTriangle, CheckCircle2, Cpu, ShieldAlert, XCircle } from "lucide-react";
import type { AIOperationalOverviewResponse } from "../../api/types";
import { SeverityBadge } from "../../components/Badges";

interface IntelligenceTabProps {
  overview: AIOperationalOverviewResponse | null;
}

export function IntelligenceTab({ overview }: IntelligenceTabProps) {
  if (!overview) {
    return (
      <div className="glass-panel rounded-2xl p-10 text-center text-xs text-slate-400">
        Loading automated five-agent operational intelligence...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Operational Automation Summary */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Incidents Analyzed Automatically</span>
            <Cpu className="h-4 w-4 text-sky-400" />
          </div>
          <p className="mt-2 text-3xl font-bold text-white">
            {overview.counts.analyzed_records}
          </p>
        </div>

        <div className="glass-panel rounded-2xl border-amber-500/25 p-4">
          <div className="flex items-center justify-between text-xs text-amber-300">
            <span>Escalations for Human Review</span>
            <ShieldAlert className="h-4 w-4 text-amber-400" />
          </div>
          <p className="mt-2 text-3xl font-bold text-amber-300">
            {overview.counts.pending_escalations}
          </p>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Auto-Allocations (Simulation)</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-2 text-3xl font-bold text-emerald-300">
            {overview.counts.auto_allocations}
          </p>
        </div>

        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Agent Execution Failures</span>
            <XCircle className="h-4 w-4 text-red-400" />
          </div>
          <p className="mt-2 text-3xl font-bold text-slate-200">
            {overview.counts.agent_failures}
          </p>
        </div>
      </div>

      {/* Escalations & Auto-Allocations */}
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="glass-panel rounded-2xl p-5">
          <h3 className="border-b border-slate-800 pb-3 text-sm font-bold text-white">
            Escalations Requiring Human Approval ({overview.escalations.length})
          </h3>
          {overview.escalations.length === 0 ? (
            <p className="py-6 text-xs text-emerald-300">No pending escalations.</p>
          ) : (
            <div className="mt-3 space-y-3">
              {overview.escalations.map((esc) => (
                <div
                  key={esc.id}
                  className="glass-card rounded-xl border-amber-500/30 p-3.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <SeverityBadge severity={esc.priority} />
                    <span className="font-mono text-[10px] text-slate-400">
                      {new Date(esc.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-2 font-semibold text-white">{esc.recommendation_text}</p>
                  {esc.escalation_reason && (
                    <p className="mt-1.5 text-amber-200">
                      <strong>Why approval is required:</strong> {esc.escalation_reason}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="glass-panel rounded-2xl p-5">
          <h3 className="border-b border-slate-800 pb-3 text-sm font-bold text-white">
            Recent Automated Agent Decisions ({overview.recent_analyses.length})
          </h3>
          <div className="mt-3 space-y-3">
            {overview.recent_analyses.slice(0, 8).map((rec) => {
              const conflicts = rec.structured_output?.unresolved_conflicts || [];
              return (
                <div key={rec.id} className="glass-card rounded-xl p-3.5 text-xs">
                  <div className="flex items-center justify-between text-slate-400">
                    <span className="font-mono text-[11px] text-sky-300">{rec.model_name}</span>
                    <span>
                      {rec.confidence_score !== null
                        ? `Advisory Conf ${(rec.confidence_score * 100).toFixed(0)}%`
                        : ""}
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-200">{rec.summary_text}</p>
                  {conflicts.length > 0 && (
                    <p className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-amber-300">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {conflicts.length} conflict(s) flagged for human review
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Agent Execution Failures (if any) */}
      {overview.agent_failures.length > 0 && (
        <div className="glass-panel rounded-2xl border-red-500/35 p-5">
          <h3 className="text-sm font-bold text-red-300">Agent Execution Failures</h3>
          <div className="mt-3 space-y-2 text-xs">
            {overview.agent_failures.map((f, idx) => (
              <div key={idx} className="rounded-lg border border-red-500/25 bg-red-500/10 p-2.5">
                <strong>{f.agent_name}:</strong> {f.error}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
