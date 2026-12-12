/** Exact TypeScript contracts matching AEGIS Django DRF `/api/v1/` responses. */

export type IncidentType =
  | "FLOOD"
  | "EARTHQUAKE"
  | "FIRE"
  | "MEDICAL"
  | "STRUCTURAL_COLLAPSE"
  | "LANDSLIDE"
  | "OTHER";

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export type IncidentStatus =
  | "REPORTED"
  | "VERIFIED"
  | "DISPATCH_PENDING"
  | "IN_PROGRESS"
  | "RESOLVED"
  | "FALSE_ALARM"
  | "REJECTED";

export type TeamAvailability =
  | "AVAILABLE"
  | "DEPLOYED"
  | "BUSY"
  | "ASSIGNED"
  | "EN_ROUTE"
  | "ON_SCENE"
  | "OFF_DUTY"
  | "UNAVAILABLE";

export type TeamCategory =
  | "MEDICAL_EMT"
  | "FIRE_RESCUE"
  | "SEARCH_AND_RESCUE"
  | "DISASTER_RESPONSE"
  | "FLOOD_BOAT"
  | "EVACUATION"
  | "GENERAL_RESPONSE";

export type UserRole = "ADMIN" | "CITIZEN";

export interface AuthUserProfile {
  id: number;
  username: string;
  full_name: string;
  email: string;
  role: UserRole;
  is_superuser?: boolean;
  is_authenticated: boolean;
}

export type StationType = "RESCUE" | "FIRE" | "MEDICAL" | "POLICE" | "OTHER";
export type StationOperationalStatus = "ACTIVE" | "INACTIVE" | "MAINTENANCE";

export interface EmergencyStationItem {
  id: string;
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
  linked_team_count: number;
  total_teams: number;
  available_teams: number;
  deployed_teams: number;
  teams: RescueTeamItem[];
  created_at: string;
  updated_at: string;
}

export interface AdminAccountItem {
  id: number;
  username: string;
  full_name: string;
  email: string;
  is_active: boolean;
  is_staff: boolean;
  is_superuser: boolean;
  date_joined: string;
  last_login: string | null;
}

export interface AdminAuditLogItem {
  id: string;
  actor_username: string;
  target_username: string;
  action: "ADMIN_CREATED" | "ADMIN_ACTIVATED" | "ADMIN_DEACTIVATED" | "PASSWORD_RESET";
  detail: string;
  created_at: string;
}

export interface AuthStateResponse {
  is_authenticated: boolean;
  role: UserRole | null;
  user: AuthUserProfile | null;
}

export interface TeamAssignmentItem {
  id: string;
  incident: string;
  incident_type: IncidentType;
  team: string;
  team_code: string;
  team_name: string;
  team_type: string;
  team_latitude: number;
  team_longitude: number;
  station_id?: string | null;
  station_name?: string;
  recommendation: string | null;
  assigned_by: string;
  is_auto_assigned: boolean;
  is_simulation: boolean;
  status: "ASSIGNED" | "EN_ROUTE" | "ON_SCENE" | "COMPLETED" | "CANCELLED";
  notes: string;
  assigned_at: string;
  completed_at: string | null;
}

export interface WeatherObservationItem {
  id: string;
  region_code: string;
  source_provider: string;
  latitude: number;
  longitude: number;
  observed_at: string;
  observation_age_minutes?: number;
  rainfall_mm_1h: number;
  rainfall_mm_24h: number;
  wind_speed_kmh: number;
  temperature_c: number | null;
  field_availability?: {
    rainfall_1h: boolean;
    rainfall_24h: boolean;
    wind_speed_kmh: boolean;
    temperature_c: boolean;
  };
  deterministic_flood_risk_score: number;
  deterministic_risk_level: "LOW" | "MODERATE" | "HIGH" | "EXTREME";
  classification: string;
  is_demo_data: boolean;
  fetched_at: string;
}

export interface PublicAlertItem {
  id: string;
  region_code: string;
  affected_area?: string;
  record_classification: "INTERNAL_ALERT" | "PREDICTED_RISK" | "OFFICIAL_WARNING";
  publication_status?: string;
  hazard_type: string;
  severity: "ADVISORY" | "WATCH" | "WARNING" | "EMERGENCY";
  source_name: string;
  issued_by_username?: string;
  title: string;
  description: string;
  center_latitude: number;
  center_longitude: number;
  radius_km: number;
  effective_from: string;
  effective_until: string;
  ttl_hops?: number;
  signature_hmac?: string;
  is_active: boolean;
  is_demo_data: boolean;
  delivery_summary?: {
    server_received: number;
    peer_received: number;
    peer_acked: number;
    forwarded: number;
  };
  created_at: string;
}

export interface NetworkTelemetryItem {
  id: string;
  event_scope: "SIMULATION" | "LIVE_DEVICE";
  device_id: string;
  peer_device_id: string;
  message_id: string;
  event_type: string;
  hop_count: number;
  ttl_hops: number;
  internet_online: boolean;
  detail: string;
  created_at: string;
}

export interface AIOperationalOverviewResponse {
  engine_version: string;
  automated_on_ingest: boolean;
  counts: {
    analyzed_records: number;
    pending_escalations: number;
    auto_allocations: number;
    agent_failures: number;
  };
  recent_analyses: AIAnalysisRecordItem[];
  escalations: RescueRecommendationItem[];
  auto_allocations: TeamAssignmentItem[];
  agent_failures: Array<{
    analysis_id: string;
    incident_id: string | null;
    agent_name: string;
    error: string | null;
    created_at: string;
  }>;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  database: string;
  server_time_utc: string;
}

export interface IncidentSummary {
  id: string;
  incident_type: IncidentType;
  description: string;
  latitude: number;
  longitude: number;
  severity: Severity;
  priority_score: number;
  is_sos?: boolean;
  priority_decision_reason?: string;
  recommended_team_categories?: string[];
  status: IncidentStatus;
  is_active: boolean;
  source: "ONLINE" | "OFFLINE";
  reporter_identifier: string;
  citizen_name?: string;
  citizen_username?: string;
  created_by_id?: number | null;
  report_count: number;
  is_demo_data: boolean;
  active_assignment: TeamAssignmentItem | null;
  active_assignments?: TeamAssignmentItem[];
  created_at: string;
  updated_at: string;
}

export interface IncidentReportItem {
  id: string;
  reported_at: string;
  reporter_identifier: string;
  latitude: number;
  longitude: number;
  description: string;
  reported_urgency: Severity;
  source: "ONLINE" | "OFFLINE";
  created_at: string;
}

export interface IncidentStatusHistoryItem {
  id: string;
  previous_status: IncidentStatus | null;
  new_status: IncidentStatus;
  changed_by: string;
  reason: string;
  changed_at: string;
}

export interface AgentOutputRecord {
  agent_name: string;
  agent_type?: string;
  status: "SUCCESS" | "DEGRADED" | "FAILED";
  executed_at: string;
  confidence: number;
  findings: Record<string, unknown>;
  evidence: string[];
  missing_information: string[];
  error: string | null;
}

export interface ReconciliationConflict {
  conflict_code: string;
  severity: string;
  involved_agents: string[];
  description: string;
  resolution_status: string;
}

export interface ReconciliationResult {
  consolidated_urgency: Severity;
  consolidated_priority_score: number;
  recommended_disposition: string;
  reconciled_confidence: number;
  confidence_is_not_proof_of_truth: boolean;
  unresolved_conflicts: ReconciliationConflict[];
  missing_information: string[];
  supporting_evidence: string[];
  rules_applied: string[];
}

export interface AIAnalysisRecordItem {
  id: string;
  analysis_type: string;
  agent_name: string;
  model_name: string;
  confidence_score: number | null;
  summary_text: string;
  structured_output: {
    engine_mode?: string;
    assessment?: string;
    suggested_urgency?: Severity;
    consolidated_priority_score?: number;
    recommended_disposition?: string;
    reasoning?: string;
    recommended_actions?: string[];
    safety_notes?: string[];
    confidence?: number;
    confidence_is_not_proof_of_truth?: boolean;
    missing_information?: string[];
    unresolved_conflicts?: ReconciliationConflict[];
    reconciliation?: ReconciliationResult;
    agent_outputs?: Record<string, AgentOutputRecord>;
  };
  is_demo_data: boolean;
  created_at: string;
}

export interface RescueRecommendationItem {
  id: string;
  incident: string;
  recommended_team: string | null;
  recommended_team_code: string | null;
  recommended_team_name: string | null;
  recommendation_text: string;
  priority: Severity;
  rationale: string;
  escalation_reason?: string;
  approval_status: "PENDING_REVIEW" | "APPROVED" | "REJECTED";
  reviewed_by: string;
  reviewed_at: string | null;
  review_notes: string;
  is_demo_data: boolean;
  created_at: string;
}

export interface IncidentE2ESecurityInfo {
  protocol_version: string;
  is_e2e_encrypted: boolean;
  signature_verified: boolean;
  original_device_id: string;
  original_username: string | null;
  relay_chain: Array<{
    relay_device_id: string;
    relay_username: string | null;
    previous_hop: string;
    hop_number: number;
    received_at: string;
    forwarded_at: string;
    relay_signature_verified: boolean;
  }>;
}

export interface IncidentDetail extends IncidentSummary {
  reports: IncidentReportItem[];
  status_history: IncidentStatusHistoryItem[];
  ai_analyses: AIAnalysisRecordItem[];
  recommendations: RescueRecommendationItem[];
  assignments?: TeamAssignmentItem[];
  e2e_security?: IncidentE2ESecurityInfo | null;
  duplicate_clustered?: boolean;
  matched_distance_meters?: number | null;
  created_report_id?: string;
}

export interface ResourceItem {
  id: string;
  name: string;
  resource_type: string;
  quantity: number;
  region_code: string;
  is_demo_data: boolean;
  updated_at: string;
}

export interface RescueTeamItem {
  id: string;
  team_code: string;
  name: string;
  team_type: string;
  category_label?: string;
  availability_status: TeamAvailability;
  current_latitude: number;
  current_longitude: number;
  personnel_count: number;
  contact_info: string;
  station?: string | null;
  station_name?: string;
  station_is_active?: boolean;
  region_code: string;
  is_demo_data: boolean;
  resources: ResourceItem[];
  created_at: string;
  updated_at: string;
}

export interface AIStatusResponse {
  configured: boolean;
  mode: string;
  core_ready: boolean;
  requires_external_llm_api: boolean;
  model: string;
  orchestrator: string;
  reconciliation_engine: string;
  agents: string[];
}

export interface AnalyzeIncidentResponse {
  incident_id: string;
  deterministic_severity: Severity;
  deterministic_priority_score: number;
  incident_status: IncidentStatus;
  deduplicated_event: boolean;
  analysis_id: string;
  recommendation_id: string | null;
  analysis: AIAnalysisRecordItem;
  recommendation: RescueRecommendationItem | null;
  reconciliation: ReconciliationResult;
  agent_execution_summary: Record<string, { status: string; confidence: number }>;
}

export interface IncidentCreatePayload {
  incident_type: IncidentType;
  description: string;
  latitude: number;
  longitude: number;
  reported_urgency: Severity;
  source?: "ONLINE" | "OFFLINE";
  reporter_identifier?: string;
  is_emergency_sos?: boolean;
}

export interface SyncBatchResponse {
  server_time_utc: string;
  summary: {
    total: number;
    accepted: number;
    duplicates: number;
    failed: number;
  };
  results: Array<{
    message_id: string;
    processing_status: "ACCEPTED" | "DUPLICATE" | "FAILED";
    acknowledged: boolean;
    acknowledgement_status: "ACKED" | "REJECTED";
    incident_id: string | null;
    duplicate_clustered: boolean;
    errors: Record<string, unknown> | null;
  }>;
}
