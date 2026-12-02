import { Bell, ShieldCheck } from "lucide-react";
import type { PublicAlertItem } from "../../api/types";

interface CitizenAlertsTabProps {
  alerts: PublicAlertItem[];
}

export function CitizenAlertsTab({ alerts }: CitizenAlertsTabProps) {
  return (
    <div className="space-y-4">
      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center gap-2 text-amber-300">
          <Bell className="h-5 w-5" />
          <h2 className="text-sm font-bold text-white">Active Public Safety Alerts</h2>
        </div>

        {alerts.length === 0 ? (
          <p className="mt-3 text-xs text-slate-400">
            No active public safety or weather alerts for your area right now.
          </p>
        ) : (
          <div className="mt-3 space-y-2.5">
            {alerts.map((alert) => (
              <div
                key={alert.id}
                className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="font-bold text-amber-200">{alert.title}</span>
                  <span className="rounded border border-amber-400/40 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-200">
                    {alert.severity}
                  </span>
                </div>
                <p className="mt-1.5 leading-relaxed text-slate-200">{alert.description}</p>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-[10px] text-slate-400">
                  <span>Source: {alert.source_name}</span>
                  <span>
                    Until {new Date(alert.effective_until).toLocaleString()}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center gap-2 text-sky-300">
          <ShieldCheck className="h-5 w-5" />
          <h3 className="text-sm font-bold text-white">Emergency Preparation Guidance</h3>
        </div>
        <ul className="mt-3 space-y-2.5 text-xs leading-relaxed text-slate-200">
          <li className="rounded-xl border border-slate-800 bg-navy-950/70 p-3">
            <strong>Flash Flooding:</strong> Move immediately to higher ground. Never walk or drive
            through fast-moving floodwater.
          </li>
          <li className="rounded-xl border border-slate-800 bg-navy-950/70 p-3">
            <strong>Earthquake:</strong> Drop, Cover, and Hold On away from windows and heavy
            shelves. Evacuate damaged structures after shaking stops.
          </li>
          <li className="rounded-xl border border-slate-800 bg-navy-950/70 p-3">
            <strong>Network Outage:</strong> Submit your report normally. AEGIS queues it locally
            and syncs automatically when connectivity returns.
          </li>
        </ul>
      </div>
    </div>
  );
}
