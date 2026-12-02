import { useState } from "react";
import { AlertTriangle, CheckCircle2, MapPin, Send } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type { IncidentType, Severity } from "../../api/types";
import {
  generateUuid,
  getOrCreateDeviceId,
  saveOfflineReport,
} from "../../offline/db";

interface CitizenReportTabProps {
  isOnline: boolean;
  coords: { lat: number; lon: number } | null;
  reporterUsername: string | null;
  onRequestLocation: () => void;
  onSubmitted: () => Promise<void>;
}

const INCIDENT_TYPES: Array<{ value: IncidentType; label: string }> = [
  { value: "FLOOD", label: "Flood / Rising Water" },
  { value: "MEDICAL", label: "Medical Emergency" },
  { value: "FIRE", label: "Fire" },
  { value: "EARTHQUAKE", label: "Earthquake" },
  { value: "STRUCTURAL_COLLAPSE", label: "Structural Collapse" },
  { value: "LANDSLIDE", label: "Landslide" },
  { value: "OTHER", label: "Other Emergency" },
];

export function CitizenReportTab({
  isOnline,
  coords,
  reporterUsername,
  onRequestLocation,
  onSubmitted,
}: CitizenReportTabProps) {
  const [incidentType, setIncidentType] = useState<IncidentType>("FLOOD");
  const [urgency, setUrgency] = useState<Severity>("HIGH");
  const [description, setDescription] = useState("");
  const [latInput, setLatInput] = useState(coords ? coords.lat.toFixed(6) : "33.684400");
  const [lonInput, setLonInput] = useState(coords ? coords.lon.toFixed(6) : "73.047900");
  const [submitting, setSubmitting] = useState(false);
  const [resultMsg, setResultMsg] = useState<{
    mode: "online" | "offline" | "error";
    text: string;
  } | null>(null);

  function useCurrentGps() {
    onRequestLocation();
    if (coords) {
      setLatInput(coords.lat.toFixed(6));
      setLonInput(coords.lon.toFixed(6));
    }
  }

  async function queueLocally(lat: number, lon: number, reason: string) {
    const msgId = generateUuid();
    await saveOfflineReport({
      message_id: msgId,
      sender_device_id: getOrCreateDeviceId(),
      incident_type: incidentType,
      description: description.trim(),
      latitude: lat,
      longitude: lon,
      reported_urgency: urgency,
      reporter_identifier: reporterUsername || getOrCreateDeviceId(),
      reported_at: new Date().toISOString(),
      sync_status: "PENDING",
      linked_incident_id: null,
      last_error: null,
      retry_count: 0,
      updated_at: new Date().toISOString(),
    });
    setDescription("");
    setResultMsg({
      mode: "offline",
      text: `Queued for offline delivery (${reason}). Saved locally in IndexedDB (ID ${msgId.slice(0, 8)}…) — will synchronize automatically when connectivity returns.`,
    });
    await onSubmitted();
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setResultMsg(null);

    const lat = Number(latInput);
    const lon = Number(lonInput);
    if (description.trim().length < 5) {
      setResultMsg({
        mode: "error",
        text: "Please describe the emergency (at least 5 characters).",
      });
      return;
    }
    if (Number.isNaN(lat) || lat < -90 || lat > 90) {
      setResultMsg({ mode: "error", text: "Latitude must be between -90 and 90." });
      return;
    }
    if (Number.isNaN(lon) || lon < -180 || lon > 180) {
      setResultMsg({ mode: "error", text: "Longitude must be between -180 and 180." });
      return;
    }

    setSubmitting(true);
    try {
      if (!isOnline) {
        await queueLocally(lat, lon, "device offline");
        return;
      }

      const res = await aegisApi.createIncident({
        incident_type: incidentType,
        description: description.trim(),
        latitude: lat,
        longitude: lon,
        reported_urgency: urgency,
        source: "ONLINE",
        reporter_identifier: reporterUsername || getOrCreateDeviceId(),
        is_emergency_sos: urgency === "CRITICAL",
      });
      setDescription("");
      setResultMsg({
        mode: "online",
        text: res.duplicate_clustered
          ? `Submitted to server and linked to an active nearby report (Ref ${res.id.slice(0, 8)}…). Emergency dispatchers will review it.`
          : `Submitted to server (Ref ${res.id.slice(0, 8)}…). Your report is now in review; submitting a report does not automatically dispatch a rescue team.`,
      });
      await onSubmitted();
    } catch {
      await queueLocally(lat, lon, "server temporarily unreachable");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="glass-panel rounded-2xl p-4">
        <h2 className="text-base font-bold text-white">Emergency Report</h2>
        <p className="mt-1 text-xs text-slate-400">
          AEGIS automatically delivers online when connected or queues locally when offline.
        </p>

        <div className="mt-4 space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-slate-300">
              Incident Type
            </label>
            <select
              value={incidentType}
              onChange={(e) => setIncidentType(e.target.value as IncidentType)}
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950 px-3.5 py-3 text-sm text-white"
            >
              {INCIDENT_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300">
              Urgency Level
            </label>
            <div className="mt-1.5 grid grid-cols-4 gap-2">
              {(["LOW", "MEDIUM", "HIGH", "CRITICAL"] as Severity[]).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  onClick={() => setUrgency(lvl)}
                  className={`rounded-xl border py-2.5 text-xs font-bold transition ${
                    urgency === lvl
                      ? lvl === "CRITICAL"
                        ? "border-red-500 bg-red-600 text-white"
                        : "border-sky-400 bg-sky-600 text-white"
                      : "border-slate-700 bg-navy-950 text-slate-300"
                  }`}
                >
                  {lvl}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300">
              What is happening?
            </label>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe hazards, people affected, and nearby landmarks..."
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950 p-3 text-sm text-white placeholder:text-slate-500"
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-slate-300">Location (GPS)</label>
              <button
                type="button"
                onClick={useCurrentGps}
                className="inline-flex items-center gap-1 text-xs font-semibold text-sky-400"
              >
                <MapPin className="h-3.5 w-3.5" /> Capture GPS
              </button>
            </div>
            <div className="mt-1 grid grid-cols-2 gap-2">
              <input
                type="number"
                step="any"
                value={latInput}
                onChange={(e) => setLatInput(e.target.value)}
                placeholder="Latitude"
                className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2.5 font-mono text-xs text-white"
              />
              <input
                type="number"
                step="any"
                value={lonInput}
                onChange={(e) => setLonInput(e.target.value)}
                placeholder="Longitude"
                className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2.5 font-mono text-xs text-white"
              />
            </div>
          </div>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-red-600 py-3.5 text-sm font-bold text-white transition hover:bg-red-500 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          {submitting ? "Delivering..." : "Submit Emergency Report"}
        </button>
      </div>

      {resultMsg && (
        <div
          className={`flex items-start gap-2.5 rounded-2xl border p-4 text-xs leading-relaxed ${
            resultMsg.mode === "online"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
              : resultMsg.mode === "offline"
              ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
              : "border-red-500/40 bg-red-500/10 text-red-200"
          }`}
        >
          {resultMsg.mode === "error" ? (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          ) : (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          )}
          <p>{resultMsg.text}</p>
        </div>
      )}
    </form>
  );
}
