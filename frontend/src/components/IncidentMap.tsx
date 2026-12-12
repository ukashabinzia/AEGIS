import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Play, Square } from "lucide-react";
import type {
  EmergencyStationItem,
  IncidentSummary,
  RescueTeamItem,
  Severity,
} from "../api/types";

interface IncidentMapProps {
  incidents: IncidentSummary[];
  teams?: RescueTeamItem[];
  stations?: EmergencyStationItem[];
  selectedIncidentId?: string | null;
  onSelectIncident?: (incident: IncidentSummary) => void;
  onPickCoordinates?: (lat: number, lon: number) => void;
  heightClass?: string;
}

const ISLAMABAD_CENTER: [number, number] = [33.6938, 73.0479];

const SEVERITY_COLORS: Record<Severity, string> = {
  CRITICAL: "#ef4444",
  HIGH: "#f97316",
  MEDIUM: "#f59e0b",
  LOW: "#10b981",
};

function hasValidCoords(lat: unknown, lon: unknown): boolean {
  return (
    typeof lat === "number" &&
    typeof lon === "number" &&
    !Number.isNaN(lat) &&
    !Number.isNaN(lon) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180
  );
}

export function IncidentMap({
  incidents,
  teams = [],
  stations = [],
  selectedIncidentId,
  onSelectIncident,
  onPickCoordinates,
  heightClass = "h-[460px]",
}: IncidentMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  const [showResolved, setShowResolved] = useState(false);
  const [simMovement, setSimMovement] = useState(false);
  const [simProgress, setSimProgress] = useState(0);

  const visibleIncidents = incidents.filter(
    (i) =>
      hasValidCoords(i.latitude, i.longitude) &&
      i.status !== "REJECTED" &&
      i.status !== "FALSE_ALARM" &&
      (showResolved || i.is_active)
  );
  const activeAssignedCount = visibleIncidents.filter((i) => i.active_assignment).length;

  useEffect(() => {
    if (!simMovement) {
      setSimProgress(0);
      return;
    }
    const timer = window.setInterval(() => {
      setSimProgress((p) => (p >= 1 ? 0.1 : Number((p + 0.1).toFixed(2))));
    }, 1200);
    return () => window.clearInterval(timer);
  }, [simMovement]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: ISLAMABAD_CENTER,
      zoom: 12,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    if (onPickCoordinates) {
      map.on("click", (e: L.LeafletMouseEvent) => {
        onPickCoordinates(e.latlng.lat, e.latlng.lng);
      });
    }

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const bounds: L.LatLngExpression[] = [];

    for (const incident of visibleIncidents) {
      const color = incident.is_active
        ? SEVERITY_COLORS[incident.severity]
        : "#64748b";
      const isSelected = incident.id === selectedIncidentId;

      const marker = L.circleMarker([incident.latitude, incident.longitude], {
        radius: isSelected ? 12 : incident.severity === "CRITICAL" ? 10 : 8,
        color: isSelected ? "#ffffff" : color,
        weight: isSelected ? 3 : 2,
        fillColor: color,
        fillOpacity: incident.is_active ? 0.82 : 0.45,
      });

      marker.bindTooltip(
        `${incident.incident_type} · ${incident.severity}${
          incident.active_assignment
            ? ` · Assigned: ${incident.active_assignment.team_code}`
            : ""
        }`,
        { direction: "top" }
      );
      marker.on("click", () => onSelectIncident?.(incident));
      marker.addTo(group);
      bounds.push([incident.latitude, incident.longitude]);

      // Draw assignment route polyline from assigned team to incident
      const asn = incident.active_assignment;
      if (
        asn &&
        hasValidCoords(asn.team_latitude, asn.team_longitude)
      ) {
        const line = L.polyline(
          [
            [asn.team_latitude, asn.team_longitude],
            [incident.latitude, incident.longitude],
          ],
          {
            color: "#38bdf8",
            weight: 3,
            dashArray: "6 6",
            opacity: 0.85,
          }
        );
        line.bindTooltip(
          `Route: ${asn.team_code} → ${incident.incident_type} (${asn.status})`,
          { sticky: true }
        );
        line.addTo(group);

        // Clearly labelled simulated movement indicator along assignment vector
        if (simMovement) {
          const curLat =
            asn.team_latitude + (incident.latitude - asn.team_latitude) * simProgress;
          const curLon =
            asn.team_longitude + (incident.longitude - asn.team_longitude) * simProgress;
          const movingMarker = L.circleMarker([curLat, curLon], {
            radius: 6,
            color: "#ffffff",
            weight: 2,
            fillColor: "#38bdf8",
            fillOpacity: 1,
          });
          movingMarker.bindTooltip(
            `[SIMULATED MOVEMENT] ${asn.team_code} (${Math.round(simProgress * 100)}%)`,
            { direction: "top" }
          );
          movingMarker.addTo(group);
        }
      }
    }

    for (const team of teams) {
      if (!hasValidCoords(team.current_latitude, team.current_longitude)) continue;
      const isAvail = team.availability_status === "AVAILABLE";
      const isAssigned =
        team.availability_status === "ASSIGNED" ||
        team.availability_status === "EN_ROUTE";

      const teamMarker = L.circleMarker(
        [team.current_latitude, team.current_longitude],
        {
          radius: isAssigned ? 7 : 6,
          color: isAssigned ? "#38bdf8" : "#94a3b8",
          weight: 2,
          fillColor: isAvail ? "#10b981" : isAssigned ? "#0ea5e9" : "#475569",
          fillOpacity: 0.9,
        }
      );
      teamMarker.bindTooltip(
        `${team.team_code} · ${team.availability_status.replace(/_/g, " ")}`,
        { direction: "top" }
      );
      teamMarker.addTo(group);
    }

    for (const station of stations) {
      if (!hasValidCoords(station.latitude, station.longitude)) continue;
      const stationMarker = L.circleMarker([station.latitude, station.longitude], {
        radius: 9,
        color: station.is_active ? "#34d399" : "#64748b",
        weight: 2.5,
        dashArray: station.is_active ? undefined : "4 4",
        fillColor: station.is_active ? "#059669" : "#334155",
        fillOpacity: station.is_active ? 0.9 : 0.45,
      });
      stationMarker.bindTooltip(
        `${station.name} (${station.station_type}) · ${
          station.is_active ? station.operational_status : "INACTIVE — Not Assignable"
        }`,
        { direction: "top" }
      );
      stationMarker.addTo(group);
      bounds.push([station.latitude, station.longitude]);
    }

    if (selectedIncidentId) {
      const sel = visibleIncidents.find((i) => i.id === selectedIncidentId);
      if (sel) map.panTo([sel.latitude, sel.longitude], { animate: true });
    } else if (bounds.length > 0 && !simMovement) {
      map.fitBounds(L.latLngBounds(bounds).pad(0.22), { maxZoom: 14 });
    }
  }, [visibleIncidents, teams, stations, selectedIncidentId, onSelectIncident, simMovement, simProgress]);

  return (
    <div className="glass-panel relative overflow-hidden rounded-2xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3 text-slate-300">
          <span className="font-semibold text-white">
            Operational Map ({visibleIncidents.length} shown · {activeAssignedCount} routed)
          </span>
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-slate-400">
            <input
              type="checkbox"
              checked={showResolved}
              onChange={(e) => setShowResolved(e.target.checked)}
              className="rounded border-slate-600 bg-navy-950"
            />
            Show Resolved
          </label>
        </div>

        <button
          type="button"
          onClick={() => setSimMovement((v) => !v)}
          disabled={activeAssignedCount === 0}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition disabled:opacity-40 ${
            simMovement
              ? "border-sky-400 bg-sky-500/20 text-sky-200"
              : "border-slate-700 bg-navy-950 text-slate-300 hover:border-slate-500"
          }`}
        >
          {simMovement ? <Square className="h-3 w-3" /> : <Play className="h-3 w-3" />}
          {simMovement ? "Stop Simulated Movement" : "Simulated Movement Mode"}
        </button>
      </div>

      <div ref={containerRef} className={`w-full ${heightClass}`} />

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 bg-navy-950/90 px-4 py-2 text-[11px] text-slate-400">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Critical
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-orange-500" /> High
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Available Unit
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" /> Assigned / Route
          </span>
        </div>
        {simMovement && (
          <span className="font-semibold text-sky-300">
            SIMULATION MODE: Visual route movement only (not live GPS tracking)
          </span>
        )}
      </div>
    </div>
  );
}
