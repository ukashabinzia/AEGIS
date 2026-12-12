import type { IncidentStatus, Severity, TeamAvailability } from "../api/types";

const SEVERITY_STYLES: Record<Severity, string> = {
  CRITICAL: "bg-red-500/15 text-red-300 border-red-500/40",
  HIGH: "bg-orange-500/15 text-orange-300 border-orange-500/40",
  MEDIUM: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  LOW: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
};

const STATUS_STYLES: Record<IncidentStatus, string> = {
  REPORTED: "bg-sky-500/15 text-sky-300 border-sky-500/35",
  VERIFIED: "bg-indigo-500/15 text-indigo-300 border-indigo-500/35",
  DISPATCH_PENDING: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  IN_PROGRESS: "bg-orange-500/15 text-orange-300 border-orange-500/35",
  RESOLVED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  FALSE_ALARM: "bg-slate-500/15 text-slate-300 border-slate-500/35",
  REJECTED: "bg-red-500/15 text-red-300 border-red-500/35",
};

const TEAM_AVAIL_STYLES: Record<TeamAvailability, string> = {
  AVAILABLE: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  DEPLOYED: "bg-sky-500/15 text-sky-300 border-sky-500/40",
  BUSY: "bg-orange-500/15 text-orange-300 border-orange-500/40",
  ASSIGNED: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  EN_ROUTE: "bg-sky-500/15 text-sky-300 border-sky-500/40",
  ON_SCENE: "bg-orange-500/15 text-orange-300 border-orange-500/40",
  OFF_DUTY: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  UNAVAILABLE: "bg-red-500/15 text-red-300 border-red-500/35",
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold tracking-wide ${SEVERITY_STYLES[severity]}`}
    >
      {severity}
    </span>
  );
}

export function StatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function TeamAvailabilityBadge({ status }: { status: TeamAvailability }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold ${TEAM_AVAIL_STYLES[status]}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function DemoBadge() {
  return (
    <span className="inline-flex items-center rounded border border-slate-600/50 bg-slate-700/30 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
      HISTORICAL
    </span>
  );
}
