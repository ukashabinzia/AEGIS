import { useState } from "react";
import { Building2, Edit3, MapPin, Plus, Power, Trash2 } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  EmergencyStationItem,
  IncidentSummary,
  RescueTeamItem,
  StationOperationalStatus,
  StationType,
} from "../../api/types";
import { IncidentMap } from "../../components/IncidentMap";

interface StationsTabProps {
  stations: EmergencyStationItem[];
  incidents: IncidentSummary[];
  teams: RescueTeamItem[];
  onRefresh: () => Promise<void>;
}

const STATION_TYPES: StationType[] = ["RESCUE", "FIRE", "MEDICAL", "POLICE", "OTHER"];
const OP_STATUSES: StationOperationalStatus[] = ["ACTIVE", "INACTIVE", "MAINTENANCE"];

export function StationsTab({ stations, incidents, teams, onRefresh }: StationsTabProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [stationType, setStationType] = useState<StationType>("RESCUE");
  const [address, setAddress] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [contactNumber, setContactNumber] = useState("");
  const [availableResources, setAvailableResources] = useState("");
  const [capacity, setCapacity] = useState("10");
  const [opStatus, setOpStatus] = useState<StationOperationalStatus>("ACTIVE");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  function resetForm() {
    setEditingId(null);
    setName("");
    setStationType("RESCUE");
    setAddress("");
    setLatitude("");
    setLongitude("");
    setContactNumber("");
    setAvailableResources("");
    setCapacity("10");
    setOpStatus("ACTIVE");
  }

  function startEdit(s: EmergencyStationItem) {
    setEditingId(s.id);
    setName(s.name);
    setStationType(s.station_type);
    setAddress(s.address);
    setLatitude(String(s.latitude));
    setLongitude(String(s.longitude));
    setContactNumber(s.contact_number);
    setAvailableResources(s.available_resources);
    setCapacity(String(s.capacity));
    setOpStatus(s.operational_status);
    setFeedback(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const lat = Number(latitude);
    const lon = Number(longitude);
    if (Number.isNaN(lat) || Number.isNaN(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
      setFeedback({ ok: false, text: "Enter valid coordinates (or click the map to pick)." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const payload = {
        name: name.trim(),
        station_type: stationType,
        address: address.trim(),
        latitude: lat,
        longitude: lon,
        contact_number: contactNumber.trim(),
        available_resources: availableResources.trim(),
        capacity: Math.max(0, Number(capacity) || 0),
        operational_status: opStatus,
        is_active: opStatus === "ACTIVE",
      };
      if (editingId) {
        await aegisApi.updateStation(editingId, payload);
        setFeedback({ ok: true, text: `Updated station "${payload.name}".` });
      } else {
        await aegisApi.createStation(payload);
        setFeedback({ ok: true, text: `Registered station "${payload.name}".` });
      }
      resetForm();
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save station.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(s: EmergencyStationItem) {
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await aegisApi.toggleStationActive(s.id);
      setFeedback({
        ok: true,
        text: `Station "${updated.name}" is now ${updated.is_active ? "ACTIVE" : "INACTIVE"}.`,
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to toggle station status.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(s: EmergencyStationItem) {
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.deleteStation(s.id);
      setFeedback({ ok: true, text: `Deleted station "${s.name}".` });
      if (editingId === s.id) resetForm();
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Cannot delete station; deactivate instead.",
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-12">
        {/* Left: Registered Stations List */}
        <div className="glass-panel rounded-2xl p-5 xl:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-bold text-white">
                Registered Emergency Stations ({stations.length})
              </h2>
            </div>
            <span className="text-[11px] text-slate-400">
              Active: {stations.filter((s) => s.is_active).length} · Inactive:{" "}
              {stations.filter((s) => !s.is_active).length}
            </span>
          </div>

          {stations.length === 0 ? (
            <p className="py-10 text-center text-xs text-slate-400">
              No emergency stations registered yet. Add a real station using the form or click the
              map to capture coordinates.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {stations.map((s) => (
                <div
                  key={s.id}
                  className={`rounded-xl border p-4 text-xs ${
                    s.is_active
                      ? "border-emerald-500/30 bg-navy-950/70"
                      : "border-slate-700/70 bg-navy-950/40 opacity-75"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-white">{s.name}</span>
                        <span className="rounded border border-sky-500/40 bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-bold text-sky-300">
                          {s.station_type}
                        </span>
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${
                            s.is_active
                              ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                              : "border-slate-600 bg-slate-800 text-slate-400"
                          }`}
                        >
                          {s.operational_status}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-300">{s.address}</p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => startEdit(s)}
                        className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:border-sky-500"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => handleToggle(s)}
                        disabled={saving}
                        title={s.is_active ? "Deactivate station" : "Activate station"}
                        className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-amber-300 hover:border-amber-400"
                      >
                        <Power className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => handleDelete(s)}
                        disabled={saving}
                        title="Delete station (blocked if teams reference it)"
                        className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-red-400 hover:border-red-500"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3 text-emerald-400" />
                      {s.latitude.toFixed(5)}, {s.longitude.toFixed(5)}
                    </span>
                    {s.contact_number && <span>Contact: {s.contact_number}</span>}
                    <span>Capacity: {s.capacity}</span>
                    <span>Linked Units: {s.linked_team_count}</span>
                  </div>
                  {s.available_resources && (
                    <p className="mt-1.5 text-[11px] text-slate-300">
                      Resources: {s.available_resources}
                    </p>
                  )}
                  <div className="mt-1.5 text-[10px] text-slate-500">
                    Updated {new Date(s.updated_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Add / Edit Station Form */}
        <form onSubmit={handleSubmit} className="glass-panel space-y-3 rounded-2xl p-5 xl:col-span-5">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-bold text-white">
              <Plus className="h-4 w-4 text-emerald-400" />
              {editingId ? "Edit Emergency Station" : "Register Emergency Station"}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="text-xs text-slate-400 hover:text-white"
              >
                Cancel Edit
              </button>
            )}
          </div>

          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Station name (e.g. Rescue 1122 Sector G-9)"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={stationType}
              onChange={(e) => setStationType(e.target.value as StationType)}
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            >
              {STATION_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
            <select
              value={opStatus}
              onChange={(e) => setOpStatus(e.target.value as StationOperationalStatus)}
              className="rounded-xl border border-slate-700 bg-navy-950 px-2.5 py-2 text-xs text-white"
            >
              {OP_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>
          <input
            type="text"
            required
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            placeholder="Street address / sector"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              type="number"
              step="any"
              required
              value={latitude}
              onChange={(e) => setLatitude(e.target.value)}
              placeholder="Latitude (click map below)"
              className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
            />
            <input
              type="number"
              step="any"
              required
              value={longitude}
              onChange={(e) => setLongitude(e.target.value)}
              placeholder="Longitude (click map below)"
              className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={contactNumber}
              onChange={(e) => setContactNumber(e.target.value)}
              placeholder="Contact phone / radio"
              className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
            />
            <input
              type="number"
              min={0}
              value={capacity}
              onChange={(e) => setCapacity(e.target.value)}
              placeholder="Personnel / capacity"
              className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
            />
          </div>
          <textarea
            rows={2}
            value={availableResources}
            onChange={(e) => setAvailableResources(e.target.value)}
            placeholder="Available resources (e.g. 2 ambulances, 1 rescue boat, trauma kits)"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 p-3 text-xs text-white"
          />

          {feedback && (
            <div
              className={`rounded-xl border px-3 py-2 text-xs ${
                feedback.ok
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                  : "border-red-500/40 bg-red-500/10 text-red-200"
              }`}
            >
              {feedback.text}
            </div>
          )}

          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-xl bg-emerald-600 py-2.5 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {saving ? "Saving..." : editingId ? "Update Station" : "Register Station"}
          </button>
        </form>
      </div>

      {/* Interactive Map Picker & Live Station Layer */}
      <div className="glass-panel rounded-2xl p-4">
        <p className="mb-3 text-xs text-slate-300">
          <strong>Map Coordinate Picker:</strong> Click anywhere on the map below to populate the
          station&apos;s Latitude and Longitude. Active stations appear in emerald; inactive
          stations appear muted.
        </p>
        <IncidentMap
          incidents={incidents}
          teams={teams}
          stations={stations}
          onPickCoordinates={(lat, lon) => {
            setLatitude(lat.toFixed(6));
            setLongitude(lon.toFixed(6));
          }}
          heightClass="h-[380px]"
        />
      </div>
    </div>
  );
}
