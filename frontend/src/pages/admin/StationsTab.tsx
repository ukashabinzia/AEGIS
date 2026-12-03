import { useState } from "react";
import {
  Building2,
  ChevronDown,
  ChevronRight,
  Edit3,
  MapPin,
  Plus,
  Power,
  Trash2,
  Users,
} from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type {
  EmergencyStationItem,
  IncidentSummary,
  RescueTeamItem,
  StationOperationalStatus,
  StationType,
  TeamAvailability,
  TeamCategory,
} from "../../api/types";
import { TeamAvailabilityBadge } from "../../components/Badges";
import { IncidentMap } from "../../components/IncidentMap";

interface StationsTabProps {
  stations: EmergencyStationItem[];
  incidents: IncidentSummary[];
  teams: RescueTeamItem[];
  onRefresh: () => Promise<void>;
}

const STATION_TYPES: StationType[] = ["RESCUE", "FIRE", "MEDICAL", "POLICE", "OTHER"];
const OP_STATUSES: StationOperationalStatus[] = ["ACTIVE", "INACTIVE", "MAINTENANCE"];

const TEAM_CATEGORIES: Array<{ value: TeamCategory; label: string }> = [
  { value: "MEDICAL_EMT", label: "Ambulance / Medical" },
  { value: "FIRE_RESCUE", label: "Fire & Rescue" },
  { value: "SEARCH_AND_RESCUE", label: "Search & Rescue" },
  { value: "DISASTER_RESPONSE", label: "Disaster Response" },
  { value: "FLOOD_BOAT", label: "Flood Rescue" },
  { value: "EVACUATION", label: "Security / Evacuation" },
  { value: "GENERAL_RESPONSE", label: "General Emergency Response" },
];

const TEAM_STATUSES: Array<{ value: TeamAvailability; label: string }> = [
  { value: "AVAILABLE", label: "Available" },
  { value: "DEPLOYED", label: "Deployed" },
  { value: "BUSY", label: "Busy" },
  { value: "OFF_DUTY", label: "Off Duty" },
  { value: "UNAVAILABLE", label: "Offline / Unavailable" },
];

export function StationsTab({ stations, incidents, teams, onRefresh }: StationsTabProps) {
  // Station form state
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

  // Expanded stations + inline team form state
  const [expandedStationIds, setExpandedStationIds] = useState<Record<string, boolean>>({});
  const [teamFormStationId, setTeamFormStationId] = useState<string | null>(null);
  const [editingTeamId, setEditingTeamId] = useState<string | null>(null);
  const [teamCode, setTeamCode] = useState("");
  const [teamName, setTeamName] = useState("");
  const [teamCategory, setTeamCategory] = useState<TeamCategory>("MEDICAL_EMT");
  const [teamStatus, setTeamStatus] = useState<TeamAvailability>("AVAILABLE");
  const [teamPersonnel, setTeamPersonnel] = useState("4");

  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  function resetStationForm() {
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

  function resetTeamForm() {
    setTeamFormStationId(null);
    setEditingTeamId(null);
    setTeamCode("");
    setTeamName("");
    setTeamCategory("MEDICAL_EMT");
    setTeamStatus("AVAILABLE");
    setTeamPersonnel("4");
  }

  function startEditStation(s: EmergencyStationItem) {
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

  function openAddTeam(stationId: string) {
    setExpandedStationIds((prev) => ({ ...prev, [stationId]: true }));
    setTeamFormStationId(stationId);
    setEditingTeamId(null);
    setTeamCode("");
    setTeamName("");
    setTeamCategory("MEDICAL_EMT");
    setTeamStatus("AVAILABLE");
    setTeamPersonnel("4");
    setFeedback(null);
  }

  function openEditTeam(stationId: string, t: RescueTeamItem) {
    setExpandedStationIds((prev) => ({ ...prev, [stationId]: true }));
    setTeamFormStationId(stationId);
    setEditingTeamId(t.id);
    setTeamCode(t.team_code);
    setTeamName(t.name);
    setTeamCategory((t.team_type as TeamCategory) || "GENERAL_RESPONSE");
    setTeamStatus(t.availability_status);
    setTeamPersonnel(String(t.personnel_count));
    setFeedback(null);
  }

  async function handleStationSubmit(e: React.FormEvent) {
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
        const created = await aegisApi.createStation(payload);
        setExpandedStationIds((prev) => ({ ...prev, [created.id]: true }));
        setFeedback({ ok: true, text: `Registered station "${payload.name}". You can now add multiple rescue teams under it.` });
      }
      resetStationForm();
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

  async function handleTeamSubmit(e: React.FormEvent, stationId: string) {
    e.preventDefault();
    if (!teamCode.trim() || !teamName.trim()) return;
    setSaving(true);
    setFeedback(null);
    try {
      if (editingTeamId) {
        await aegisApi.updateTeam(editingTeamId, {
          team_code: teamCode.trim().toUpperCase(),
          name: teamName.trim(),
          team_type: teamCategory,
          availability_status: teamStatus,
          personnel_count: Math.max(1, Number(teamPersonnel) || 4),
          station: stationId,
        });
        setFeedback({ ok: true, text: `Updated team "${teamName.trim()}".` });
      } else {
        await aegisApi.createTeam({
          team_code: teamCode.trim().toUpperCase(),
          name: teamName.trim(),
          team_type: teamCategory,
          availability_status: teamStatus,
          personnel_count: Math.max(1, Number(teamPersonnel) || 4),
          station: stationId,
        });
        setFeedback({ ok: true, text: `Added team "${teamName.trim()}" to station.` });
      }
      resetTeamForm();
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save rescue team.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleQuickTeamStatus(team: RescueTeamItem, nextStatus: TeamAvailability) {
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.updateTeam(team.id, { availability_status: nextStatus });
      setFeedback({ ok: true, text: `Team ${team.team_code} status set to ${nextStatus}.` });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to update team status.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteTeam(team: RescueTeamItem) {
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.deleteTeam(team.id);
      setFeedback({ ok: true, text: `Removed team ${team.team_code}.` });
      await onRefresh();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Cannot remove team with assignment history.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleStation(s: EmergencyStationItem) {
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

  async function handleDeleteStation(s: EmergencyStationItem) {
    setSaving(true);
    setFeedback(null);
    try {
      await aegisApi.deleteStation(s.id);
      setFeedback({ ok: true, text: `Deleted station "${s.name}".` });
      if (editingId === s.id) resetStationForm();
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

      <div className="grid gap-6 xl:grid-cols-12">
        {/* Left: Stations + Expandable Multi-Team Roster */}
        <div className="glass-panel rounded-2xl p-5 xl:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-bold text-white">
                Emergency Stations &amp; Multi-Team Rosters ({stations.length})
              </h2>
            </div>
            <span className="text-[11px] text-slate-400">
              Active: {stations.filter((s) => s.is_active).length} · Inactive:{" "}
              {stations.filter((s) => !s.is_active).length}
            </span>
          </div>

          {stations.length === 0 ? (
            <p className="py-10 text-center text-xs text-slate-400">
              No emergency stations registered yet. Register a real station on the right, then add
              multiple rescue teams (Ambulance, Fire &amp; Rescue, Search &amp; Rescue, Flood, etc.)
              under it.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {stations.map((s) => {
                const expanded = !!expandedStationIds[s.id];
                const stationTeams = s.teams || [];
                return (
                  <div
                    key={s.id}
                    className={`rounded-xl border p-4 text-xs ${
                      s.is_active
                        ? "border-emerald-500/30 bg-navy-950/75"
                        : "border-slate-700/70 bg-navy-950/40 opacity-80"
                    }`}
                  >
                    {/* Station Card Summary */}
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedStationIds((prev) => ({ ...prev, [s.id]: !prev[s.id] }))
                        }
                        className="flex flex-1 items-start gap-2 text-left"
                      >
                        {expanded ? (
                          <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                        ) : (
                          <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                        )}
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-bold text-white">{s.name}</span>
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
                          <p className="mt-0.5 text-slate-300">{s.address}</p>
                        </div>
                      </button>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openAddTeam(s.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/15 px-2.5 py-1 text-[11px] font-semibold text-sky-200 hover:bg-sky-500/25"
                        >
                          <Plus className="h-3 w-3" /> Add Team
                        </button>
                        <button
                          type="button"
                          onClick={() => startEditStation(s)}
                          title="Edit station"
                          className="rounded-lg border border-slate-700 px-2 py-1 text-slate-200 hover:border-sky-500"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleToggleStation(s)}
                          disabled={saving}
                          title={s.is_active ? "Deactivate station" : "Activate station"}
                          className="rounded-lg border border-slate-700 px-2 py-1 text-amber-300 hover:border-amber-400"
                        >
                          <Power className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteStation(s)}
                          disabled={saving}
                          title="Delete station"
                          className="rounded-lg border border-slate-700 px-2 py-1 text-red-400 hover:border-red-500"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    {/* Station Team Counters */}
                    <div className="mt-2.5 flex flex-wrap items-center gap-3 font-mono text-[10px] text-slate-400">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3 w-3 text-emerald-400" />
                        {s.latitude.toFixed(4)}, {s.longitude.toFixed(4)}
                      </span>
                      <span className="rounded bg-slate-800/80 px-2 py-0.5 text-slate-200">
                        Total Teams: <strong>{s.total_teams}</strong>
                      </span>
                      <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
                        Available: <strong>{s.available_teams}</strong>
                      </span>
                      <span className="rounded bg-sky-500/15 px-2 py-0.5 text-sky-300">
                        Deployed: <strong>{s.deployed_teams}</strong>
                      </span>
                    </div>

                    {/* Expanded Multi-Team Roster */}
                    {expanded && (
                      <div className="mt-3 space-y-2.5 border-t border-slate-800 pt-3">
                        <div className="flex items-center justify-between text-[11px] font-semibold text-slate-300">
                          <span className="inline-flex items-center gap-1.5">
                            <Users className="h-3.5 w-3.5 text-sky-400" />
                            Teams stationed at {s.name} ({stationTeams.length})
                          </span>
                          {!s.is_active && (
                            <span className="text-[10px] text-amber-300">
                              Station inactive — teams blocked from new deployments
                            </span>
                          )}
                        </div>

                        {stationTeams.length === 0 ? (
                          <p className="text-[11px] text-slate-500">
                            No teams assigned to this station yet. Click &ldquo;Add Team&rdquo; to
                            add Ambulance, Fire &amp; Rescue, Search &amp; Rescue, or other units.
                          </p>
                        ) : (
                          <div className="space-y-2">
                            {stationTeams.map((t) => (
                              <div
                                key={t.id}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-navy-900/80 px-3 py-2"
                              >
                                <div>
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="font-mono font-bold text-white">
                                      {t.team_code}
                                    </span>
                                    <span className="text-slate-200">{t.name}</span>
                                    <span className="rounded border border-indigo-500/40 bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-200">
                                      {t.category_label || t.team_type.replace(/_/g, " ")}
                                    </span>
                                  </div>
                                  <div className="mt-1 flex items-center gap-2 text-[10px] text-slate-400">
                                    <TeamAvailabilityBadge status={t.availability_status} />
                                    <span>{t.personnel_count} personnel</span>
                                  </div>
                                </div>

                                <div className="flex items-center gap-1.5">
                                  <select
                                    value={t.availability_status}
                                    onChange={(e) =>
                                      handleQuickTeamStatus(t, e.target.value as TeamAvailability)
                                    }
                                    disabled={saving}
                                    className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1 text-[10px] text-slate-200"
                                  >
                                    {TEAM_STATUSES.map((st) => (
                                      <option key={st.value} value={st.value}>
                                        {st.label}
                                      </option>
                                    ))}
                                  </select>
                                  <button
                                    type="button"
                                    onClick={() => openEditTeam(s.id, t)}
                                    className="rounded border border-slate-700 p-1 text-slate-300 hover:border-sky-500"
                                  >
                                    <Edit3 className="h-3 w-3" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteTeam(t)}
                                    className="rounded border border-slate-700 p-1 text-red-400 hover:border-red-500"
                                  >
                                    <Trash2 className="h-3 w-3" />
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}

                        {/* Inline Add / Edit Team Form */}
                        {teamFormStationId === s.id && (
                          <form
                            onSubmit={(e) => handleTeamSubmit(e, s.id)}
                            className="space-y-2 rounded-xl border border-sky-500/35 bg-sky-500/5 p-3"
                          >
                            <div className="flex items-center justify-between text-[11px] font-bold text-sky-200">
                              <span>
                                {editingTeamId ? "Edit Rescue Team" : `Add Team to ${s.name}`}
                              </span>
                              <button
                                type="button"
                                onClick={resetTeamForm}
                                className="text-[10px] text-slate-400 hover:text-white"
                              >
                                Cancel
                              </button>
                            </div>
                            <div className="grid gap-2 sm:grid-cols-2">
                              <input
                                type="text"
                                required
                                value={teamCode}
                                onChange={(e) => setTeamCode(e.target.value)}
                                placeholder="Unique Code (e.g. AMB-01)"
                                className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-white"
                              />
                              <input
                                type="text"
                                required
                                value={teamName}
                                onChange={(e) => setTeamName(e.target.value)}
                                placeholder="Team Name (e.g. Ambulance Unit 1)"
                                className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-white"
                              />
                            </div>
                            <div className="grid gap-2 sm:grid-cols-3">
                              <select
                                value={teamCategory}
                                onChange={(e) => setTeamCategory(e.target.value as TeamCategory)}
                                className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1.5 text-xs text-white"
                              >
                                {TEAM_CATEGORIES.map((c) => (
                                  <option key={c.value} value={c.value}>
                                    {c.label}
                                  </option>
                                ))}
                              </select>
                              <select
                                value={teamStatus}
                                onChange={(e) => setTeamStatus(e.target.value as TeamAvailability)}
                                className="rounded-lg border border-slate-700 bg-navy-950 px-2 py-1.5 text-xs text-white"
                              >
                                {TEAM_STATUSES.map((st) => (
                                  <option key={st.value} value={st.value}>
                                    {st.label}
                                  </option>
                                ))}
                              </select>
                              <input
                                type="number"
                                min={1}
                                value={teamPersonnel}
                                onChange={(e) => setTeamPersonnel(e.target.value)}
                                placeholder="Personnel"
                                className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-white"
                              />
                            </div>
                            <button
                              type="submit"
                              disabled={saving}
                              className="w-full rounded-lg bg-sky-600 py-1.5 text-xs font-bold text-white hover:bg-sky-500 disabled:opacity-50"
                            >
                              {saving ? "Saving..." : editingTeamId ? "Save Team Changes" : "Add Team to Station"}
                            </button>
                          </form>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Add / Edit Station Form */}
        <form
          onSubmit={handleStationSubmit}
          className="glass-panel space-y-3 rounded-2xl p-5 xl:col-span-5"
        >
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-bold text-white">
              <Plus className="h-4 w-4 text-emerald-400" />
              {editingId ? "Edit Emergency Station" : "Register Emergency Station"}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetStationForm}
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
            placeholder="Station name (e.g. Central Emergency Station)"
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
              placeholder="Station capacity"
              className="rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
            />
          </div>
          <textarea
            rows={2}
            value={availableResources}
            onChange={(e) => setAvailableResources(e.target.value)}
            placeholder="Station facilities / shared equipment"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 p-3 text-xs text-white"
          />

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
          <strong>Map Coordinate Picker:</strong> Click anywhere on the map below to populate
          Latitude and Longitude. Active stations appear in emerald; inactive stations appear muted.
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
