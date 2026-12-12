/** Typed API calls mapped strictly to verified AEGIS Django `/api/v1/` endpoints. */

import { apiRequest } from "./client";
import type {
  AIAnalysisRecordItem,
  AIOperationalOverviewResponse,
  AIStatusResponse,
  AdminAccountItem,
  AdminAuditLogItem,
  AnalyzeIncidentResponse,
  AuthStateResponse,
  EmergencyStationItem,
  HealthResponse,
  IncidentCreatePayload,
  IncidentDetail,
  IncidentStatus,
  IncidentSummary,
  NetworkTelemetryItem,
  PaginatedResponse,
  PublicAlertItem,
  RescueRecommendationItem,
  RescueTeamItem,
  Severity,
  StationOperationalStatus,
  StationType,
  SyncBatchResponse,
  TeamAssignmentItem,
  UserRole,
  WeatherObservationItem,
} from "./types";

export const aegisApi = {
  getHealth: () => apiRequest<HealthResponse>("/health/"),

  // Authentication (HttpOnly Session Cookie + CSRF)
  getAuthMe: () => apiRequest<AuthStateResponse>("/auth/me/"),
  login: (payload: {
    username: string;
    password: string;
    expected_role?: UserRole;
  }) =>
    apiRequest<AuthStateResponse>("/auth/login/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  registerCitizen: (payload: {
    username: string;
    password: string;
    full_name?: string;
    email?: string;
  }) =>
    apiRequest<AuthStateResponse>("/auth/register/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logout: () => apiRequest<{ detail: string }>("/auth/logout/", { method: "POST" }),

  // AI Intelligence
  getAIStatus: () => apiRequest<AIStatusResponse>("/ai/status/"),
  getAIOverview: () => apiRequest<AIOperationalOverviewResponse>("/ai/overview/"),
  analyzeIncident: (id: string, force = false) =>
    apiRequest<AnalyzeIncidentResponse>(
      `/ai/incidents/${id}/analyze/${force ? "?force=true" : ""}`,
      { method: "POST", body: JSON.stringify({ force }) }
    ),
  listIncidentAnalyses: (id: string) =>
    apiRequest<{
      incident_id: string;
      count: number;
      results: AIAnalysisRecordItem[];
    }>(`/ai/incidents/${id}/analyses/`),

  // Incidents (ownership-filtered for citizens on backend)
  listIncidents: (params?: {
    status?: string;
    severity?: string;
    incident_type?: string;
    is_active?: string;
  }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set("status", params.status);
    if (params?.severity) query.set("severity", params.severity);
    if (params?.incident_type) query.set("incident_type", params.incident_type);
    if (params?.is_active) query.set("is_active", params.is_active);
    const qs = query.toString();
    return apiRequest<PaginatedResponse<IncidentSummary>>(
      `/incidents/${qs ? `?${qs}` : ""}`
    );
  },
  getIncidentDetail: (id: string) =>
    apiRequest<IncidentDetail>(`/incidents/${id}/`),
  createIncident: (payload: IncidentCreatePayload) =>
    apiRequest<IncidentDetail>("/incidents/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateIncidentStatus: (
    id: string,
    payload: { status: IncidentStatus; severity?: Severity; reason: string }
  ) =>
    apiRequest<IncidentDetail>(`/incidents/${id}/status/`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Teams, Recommendations & Assignments (Admin)
  listTeams: (params?: { availability_status?: string; team_type?: string; station_id?: string }) => {
    const query = new URLSearchParams();
    if (params?.availability_status)
      query.set("availability_status", params.availability_status);
    if (params?.team_type) query.set("team_type", params.team_type);
    if (params?.station_id) query.set("station_id", params.station_id);
    const qs = query.toString();
    return apiRequest<PaginatedResponse<RescueTeamItem>>(
      `/teams/${qs ? `?${qs}` : ""}`
    );
  },
  createTeam: (payload: {
    team_code: string;
    name: string;
    team_type: string;
    availability_status?: string;
    personnel_count?: number;
    contact_info?: string;
    station: string;
    current_latitude?: number;
    current_longitude?: number;
  }) =>
    apiRequest<RescueTeamItem>("/teams/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTeam: (
    id: string,
    payload: Partial<{
      team_code: string;
      name: string;
      team_type: string;
      availability_status: string;
      personnel_count: number;
      contact_info: string;
      station: string;
    }>
  ) =>
    apiRequest<RescueTeamItem>(`/teams/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTeam: (id: string) =>
    apiRequest<{ detail: string }>(`/teams/${id}/`, {
      method: "DELETE",
    }),
  listRecommendations: (approvalStatus = "ALL") =>
    apiRequest<PaginatedResponse<RescueRecommendationItem>>(
      `/recommendations/?approval_status=${encodeURIComponent(approvalStatus)}`
    ),
  approveRecommendation: (
    id: string,
    payload: { review_notes: string; assign_team?: boolean }
  ) =>
    apiRequest<{
      detail: string;
      recommendation: RescueRecommendationItem;
      assignment: TeamAssignmentItem | null;
    }>(`/recommendations/${id}/approve/`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rejectRecommendation: (
    id: string,
    payload: { review_notes: string; reject_incident?: boolean }
  ) =>
    apiRequest<{
      detail: string;
      recommendation: RescueRecommendationItem;
      incident_status?: IncidentStatus;
    }>(`/recommendations/${id}/reject/`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAssignments: () =>
    apiRequest<{ count: number; results: TeamAssignmentItem[] }>("/assignments/"),
  createAssignment: (payload: {
    incident_id: string;
    team_id: string;
    notes?: string;
  }) =>
    apiRequest<TeamAssignmentItem>("/assignments/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  completeAssignment: (id: string, notes = "") =>
    apiRequest<{ detail: string; assignment: TeamAssignmentItem }>(
      `/assignments/${id}/complete/`,
      { method: "POST", body: JSON.stringify({ notes }) }
    ),

  // Monitoring: Open-Meteo Weather & Public Safety Alerts
  getWeather: () =>
    apiRequest<{
      attribution: string;
      classification: string;
      provider_status?: "LIVE" | "CACHED" | "DEGRADED_CACHED" | "UNAVAILABLE" | string;
      provider_error?: string;
      degraded_message?: string;
      observation_age_minutes?: number | null;
      count: number;
      results: WeatherObservationItem[];
    }>("/monitoring/weather/"),
  refreshWeather: () =>
    apiRequest<{
      status: string;
      provider_status?: string;
      provider_error?: string;
      attribution: string;
      observation: WeatherObservationItem;
    }>("/monitoring/weather/refresh/", { method: "POST" }),
  getAlerts: () =>
    apiRequest<{ count: number; results: PublicAlertItem[] }>("/monitoring/alerts/"),
  createAlert: (payload: {
    title: string;
    hazard_type: string;
    severity: string;
    record_classification?: string;
    affected_area?: string;
    effective_until?: string;
    source_name: string;
    description: string;
    region_code?: string;
  }) =>
    apiRequest<PublicAlertItem>("/monitoring/alerts/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Offline Batch Sync
  syncBatch: (
    messages: Array<{
      message_id: string;
      message_type: "SOS_REPORT";
      sender_device_id: string;
      payload: IncidentCreatePayload & { reported_at?: string };
    }>
  ) =>
    apiRequest<SyncBatchResponse>("/sync/batch/", {
      method: "POST",
      body: JSON.stringify({ messages }),
    }),

  // Emergency Station Management (Admin)
  listStations: () =>
    apiRequest<PaginatedResponse<EmergencyStationItem>>("/stations/"),
  createStation: (payload: {
    name: string;
    station_type: StationType;
    address: string;
    latitude: number;
    longitude: number;
    contact_number?: string;
    available_resources?: string;
    capacity?: number;
    operational_status?: StationOperationalStatus;
    is_active?: boolean;
  }) =>
    apiRequest<EmergencyStationItem>("/stations/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateStation: (
    id: string,
    payload: Partial<{
      name: string;
      station_type: StationType;
      address: string;
      latitude: number;
      longitude: number;
      contact_number: string;
      available_resources: string;
      capacity: number;
      operational_status: StationOperationalStatus;
      is_active: boolean;
    }>
  ) =>
    apiRequest<EmergencyStationItem>(`/stations/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  toggleStationActive: (id: string) =>
    apiRequest<EmergencyStationItem>(`/stations/${id}/toggle/`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  deleteStation: (id: string) =>
    apiRequest<{ detail: string }>(`/stations/${id}/`, {
      method: "DELETE",
    }),

  // Superuser-Only Admin User Management
  listAdminUsers: () =>
    apiRequest<{
      count: number;
      results: AdminAccountItem[];
      audit_logs: AdminAuditLogItem[];
    }>("/admin/users/"),
  createAdminUser: (payload: {
    username: string;
    email: string;
    full_name?: string;
    password: string;
  }) =>
    apiRequest<AdminAccountItem>("/admin/users/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  toggleAdminUserActive: (userId: number) =>
    apiRequest<AdminAccountItem>(`/admin/users/${userId}/toggle-active/`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  resetAdminUserPassword: (userId: number, newPassword: string) =>
    apiRequest<{ detail: string }>(`/admin/users/${userId}/reset-password/`, {
      method: "POST",
      body: JSON.stringify({ new_password: newPassword }),
    }),

  // Public Network Lab & Live Device Telemetry
  listNetworkTelemetry: (scope?: "SIMULATION" | "LIVE_DEVICE") =>
    apiRequest<{ count: number; results: NetworkTelemetryItem[] }>(
      `/network/telemetry/${scope ? `?event_scope=${scope}` : ""}`
    ),
  postNetworkTelemetry: (payload: {
    event_scope: "SIMULATION" | "LIVE_DEVICE";
    device_id: string;
    peer_device_id?: string;
    message_id?: string;
    event_type: string;
    hop_count?: number;
    ttl_hops?: number;
    internet_online?: boolean;
    detail?: string;
  }) =>
    apiRequest<NetworkTelemetryItem>("/network/telemetry/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
