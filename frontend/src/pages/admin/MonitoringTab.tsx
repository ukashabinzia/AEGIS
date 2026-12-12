import { useState } from "react";
import { BellPlus, CloudRain, RefreshCw } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type { PublicAlertItem, WeatherObservationItem } from "../../api/types";

interface MonitoringTabProps {
  weather: WeatherObservationItem[];
  weatherStatus?: string;
  weatherError?: string;
  weatherDegradedMsg?: string;
  alerts: PublicAlertItem[];
  onRefresh: () => Promise<void>;
}

function formatObservationAge(ageMinutes?: number | null): string {
  if (ageMinutes === undefined || ageMinutes === null) return "Unknown age";
  if (ageMinutes < 1) return "Just now";
  if (ageMinutes < 60) return `${ageMinutes}m ago`;
  const hrs = Math.floor(ageMinutes / 60);
  if (hrs < 24) return `${hrs}h ${ageMinutes % 60}m ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ${hrs % 24}h ago`;
}

const WEATHER_STATUS_STYLE: Record<string, string> = {
  LIVE: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  CACHED: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  DEGRADED_CACHED: "border-amber-500/45 bg-amber-500/15 text-amber-300",
  UNAVAILABLE: "border-red-500/45 bg-red-500/15 text-red-300",
};

export function MonitoringTab({
  weather,
  weatherStatus = "CACHED",
  weatherError = "",
  weatherDegradedMsg = "",
  alerts,
  onRefresh,
}: MonitoringTabProps) {
  const [refreshingWeather, setRefreshingWeather] = useState(false);
  const [weatherMsg, setWeatherMsg] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [hazardType, setHazardType] = useState("FLASH_FLOOD");
  const [severity, setSeverity] = useState("WARNING");
  const [classification, setClassification] = useState("INTERNAL_ALERT");
  const [affectedArea, setAffectedArea] = useState("Islamabad / Rawalpindi Sector");
  const [expiryHours, setExpiryHours] = useState("12");
  const [sourceName, setSourceName] = useState("AEGIS Internal Operations");
  const [description, setDescription] = useState("");
  const [creatingAlert, setCreatingAlert] = useState(false);

  async function handleRefreshWeather() {
    setRefreshingWeather(true);
    setWeatherMsg(null);
    try {
      const res = await aegisApi.refreshWeather();
      setWeatherMsg(
        `Weather updated (${res.status}) from ${res.attribution} — Risk Level: ${res.observation.deterministic_risk_level}.`
      );
      await onRefresh();
    } catch (err) {
      setWeatherMsg(
        err instanceof Error ? err.message : "Unable to refresh Open-Meteo weather."
      );
    } finally {
      setRefreshingWeather(false);
    }
  }

  async function handleCreateAlert(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim() || !description.trim()) return;
    setCreatingAlert(true);
    try {
      const hrs = Math.max(1, Number(expiryHours) || 12);
      const effectiveUntil = new Date(Date.now() + hrs * 3600 * 1000).toISOString();
      await aegisApi.createAlert({
        title: title.trim(),
        hazard_type: hazardType,
        severity,
        record_classification: classification,
        affected_area: affectedArea.trim() || "Regional",
        effective_until: effectiveUntil,
        source_name: sourceName.trim() || "AEGIS Internal Operations",
        description: description.trim(),
      });
      setTitle("");
      setDescription("");
      await onRefresh();
    } finally {
      setCreatingAlert(false);
    }
  }

  const latest = weather[0] || null;

  return (
    <div className="space-y-6">
      {/* Live Open-Meteo Weather Monitoring */}
      <div className="glass-panel rounded-2xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-2.5">
            <CloudRain className="h-5 w-5 text-sky-400" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-white">
                  Weather Forecast &amp; Hazard Risk
                </h2>
                <span
                  className={`rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
                    WEATHER_STATUS_STYLE[weatherStatus] || WEATHER_STATUS_STYLE.CACHED
                  }`}
                >
                  {weatherStatus.replace(/_/g, " ")}
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Primary: Open-Meteo · Fallback: MET Norway · Forecast-based risk only.
              </p>
            </div>
          </div>
          <button
            onClick={handleRefreshWeather}
            disabled={refreshingWeather}
            className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshingWeather ? "animate-spin" : ""}`} />
            {refreshingWeather ? "Fetching..." : "Refresh Weather"}
          </button>
        </div>

        {weatherMsg && <p className="mt-3 text-xs text-sky-300">{weatherMsg}</p>}
        {weatherStatus === "LIVE" && weatherError && (
          <p className="mt-3 text-xs text-emerald-300">
            Active fallback notice: {weatherError}
          </p>
        )}
        {(weatherStatus === "UNAVAILABLE" || weatherStatus === "DEGRADED_CACHED") && (
          <div className="mt-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            <strong>Weather Provider Degraded ({weatherStatus.replace(/_/g, " ")}):</strong>{" "}
            {weatherDegradedMsg ||
              "Live weather providers are temporarily unreachable. Unavailable readings are never shown as zero."}
            {weatherError && (
              <div className="mt-1 font-mono text-[11px] text-amber-300/90">
                Diagnostics: {weatherError}
              </div>
            )}
          </div>
        )}

        {latest ? (
          (() => {
            const avail = latest.field_availability;
            const r1Text =
              avail && !avail.rainfall_1h ? "Unavailable" : `${latest.rainfall_mm_1h} mm`;
            const r24Text =
              avail && !avail.rainfall_24h ? "Unavailable" : `${latest.rainfall_mm_24h} mm`;
            const windText =
              avail && !avail.wind_speed_kmh ? "Unavailable" : `${latest.wind_speed_kmh} km/h`;
            const tempText =
              (avail && !avail.temperature_c) || latest.temperature_c === null
                ? "Unavailable"
                : `${latest.temperature_c}°C`;
            const isStale = weatherStatus === "DEGRADED_CACHED";

            return (
              <div className="mt-4 grid gap-3 sm:grid-cols-4">
                <div className={`glass-card rounded-xl p-3.5 ${isStale ? "border-amber-500/35" : ""}`}>
                  <span className="text-[11px] text-slate-400">Forecast Risk Level</span>
                  <p className="mt-1 font-mono text-xl font-bold text-amber-300">
                    {latest.deterministic_risk_level} ({latest.deterministic_flood_risk_score})
                  </p>
                </div>
                <div className={`glass-card rounded-xl p-3.5 ${isStale ? "border-amber-500/35" : ""}`}>
                  <span className="text-[11px] text-slate-400">Rainfall (1h / 24h)</span>
                  <p className="mt-1 font-mono text-base font-bold text-white">
                    {r1Text} / {r24Text}
                  </p>
                </div>
                <div className={`glass-card rounded-xl p-3.5 ${isStale ? "border-amber-500/35" : ""}`}>
                  <span className="text-[11px] text-slate-400">Wind / Temp</span>
                  <p className="mt-1 font-mono text-base font-bold text-white">
                    {windText} · {tempText}
                  </p>
                </div>
                <div className={`glass-card rounded-xl p-3.5 ${isStale ? "border-amber-500/35" : ""}`}>
                  <span className="text-[11px] text-slate-400">Provider &amp; Observation Age</span>
                  <p className="mt-1 text-xs font-semibold text-sky-300">{latest.source_provider}</p>
                  <p className="font-mono text-[10px] text-slate-300">
                    {formatObservationAge(latest.observation_age_minutes)}
                    {isStale ? " (stale cache)" : ""}
                  </p>
                  <p className="font-mono text-[10px] text-slate-500">
                    {new Date(latest.observed_at).toLocaleString()}
                  </p>
                </div>
              </div>
            );
          })()
        ) : (
          <p className="mt-4 text-xs text-slate-400">
            Weather data is currently unavailable. Click &ldquo;Refresh Weather&rdquo; to retry
            Open-Meteo and MET Norway for Islamabad (PK-ISB).
          </p>
        )}
      </div>

      {/* Public Safety Alerts + Manual Internal Alert Creation */}
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="glass-panel rounded-2xl p-5 xl:col-span-7">
          <h3 className="border-b border-slate-800 pb-3 text-sm font-bold text-white">
            Active Public Safety Alerts ({alerts.length})
          </h3>
          <div className="mt-3 space-y-2.5">
            {alerts.length === 0 ? (
              <p className="py-6 text-xs text-slate-500">No active alerts published.</p>
            ) : (
              alerts.map((a) => (
                <div key={a.id} className="glass-card rounded-xl border-amber-500/30 p-3.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-amber-200">{a.title}</span>
                    <span className="rounded border border-amber-400/40 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-200">
                      {a.severity}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-200">{a.description}</p>
                  <div className="mt-2 flex flex-wrap justify-between gap-2 text-[10px] text-slate-400">
                    <span>{a.record_classification} · Area: {a.affected_area || a.region_code}</span>
                    <span>Source: {a.source_name}</span>
                    <span>Expires {new Date(a.effective_until).toLocaleString()}</span>
                  </div>
                  {a.delivery_summary && (
                    <div className="mt-1.5 flex flex-wrap gap-2 font-mono text-[10px] text-sky-300">
                      <span>Server Rx: {a.delivery_summary.server_received}</span>
                      <span>Peer Rx: {a.delivery_summary.peer_received}</span>
                      <span>Peer ACK: {a.delivery_summary.peer_acked}</span>
                      <span>Relayed: {a.delivery_summary.forwarded}</span>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>

        <form
          onSubmit={handleCreateAlert}
          className="glass-panel space-y-3 rounded-2xl p-5 xl:col-span-5"
        >
          <div className="flex items-center gap-2 text-sm font-bold text-white">
            <BellPlus className="h-4 w-4 text-amber-400" /> Publish Operational Alert
          </div>
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Alert title"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={hazardType}
              onChange={(e) => setHazardType(e.target.value)}
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            >
              <option value="FLASH_FLOOD">Flood / Flash Flood</option>
              <option value="HEAVY_RAINFALL">Heavy Rainfall</option>
              <option value="LANDSLIDE">Landslide</option>
              <option value="FIRE">Fire Warning</option>
              <option value="STORM">Severe Weather</option>
              <option value="EVACUATION">Evacuation Instruction</option>
              <option value="PUBLIC_SAFETY">Public Safety</option>
            </select>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            >
              <option value="ADVISORY">Advisory</option>
              <option value="WATCH">Watch</option>
              <option value="WARNING">Warning</option>
              <option value="EMERGENCY">Emergency</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={classification}
              onChange={(e) => setClassification(e.target.value)}
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            >
              <option value="INTERNAL_ALERT">Internal AEGIS Alert</option>
              <option value="PREDICTED_RISK">Forecast-Based Warning</option>
              <option value="OFFICIAL_WARNING">Verified Official Alert</option>
            </select>
            <input
              type="number"
              min={1}
              max={168}
              value={expiryHours}
              onChange={(e) => setExpiryHours(e.target.value)}
              placeholder="Expiry (hours)"
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            />
          </div>
          <input
            type="text"
            required
            value={affectedArea}
            onChange={(e) => setAffectedArea(e.target.value)}
            placeholder="Affected geographic area"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <input
            type="text"
            required
            value={sourceName}
            onChange={(e) => setSourceName(e.target.value)}
            placeholder="Source attribution"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <textarea
            rows={3}
            required
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Concise public safety guidance..."
            className="w-full rounded-xl border border-slate-700 bg-navy-950 p-3 text-xs text-white"
          />
          <button
            type="submit"
            disabled={creatingAlert}
            className="w-full rounded-xl bg-amber-500 py-2.5 text-xs font-bold text-navy-950 hover:bg-amber-400 disabled:opacity-50"
          >
            {creatingAlert ? "Publishing..." : "Publish Attributed Alert"}
          </button>
        </form>
      </div>
    </div>
  );
}
