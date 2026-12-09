"""Deterministic duplicate incident detection and report ingestion service."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from core.geo import haversine_distance_meters
from incidents.models import Incident, IncidentReport, IncidentStatusHistory
from incidents.services.prioritization import calculate_incident_priority

# Compatible incident type groups (exact match always compatible; related hazards can cluster)
COMPATIBLE_TYPE_GROUPS: list[set[str]] = [
    {Incident.IncidentType.EARTHQUAKE, Incident.IncidentType.STRUCTURAL_COLLAPSE},
    {Incident.IncidentType.FLOOD, Incident.IncidentType.LANDSLIDE},
]

SEVERITY_RANK = {
    Incident.Severity.LOW: 1,
    Incident.Severity.MEDIUM: 2,
    Incident.Severity.HIGH: 3,
    Incident.Severity.CRITICAL: 4,
}


def are_incident_types_compatible(type_a: str, type_b: str) -> bool:
    """Return True if two incident types should be eligible for duplicate clustering."""
    if type_a == type_b:
        return True
    for group in COMPATIBLE_TYPE_GROUPS:
        if type_a in group and type_b in group:
            return True
    return False


def find_matching_active_incident(
    *,
    incident_type: str,
    latitude: float,
    longitude: float,
    reported_at: datetime,
    radius_meters: float | None = None,
    window_minutes: int | None = None,
) -> tuple[Incident | None, float | None]:
    """Find the closest active incident within configured spatial and temporal thresholds."""
    max_radius = (
        radius_meters
        if radius_meters is not None
        else getattr(settings, "AEGIS_DUPLICATE_RADIUS_METERS", 150.0)
    )
    max_window = (
        window_minutes
        if window_minutes is not None
        else getattr(settings, "AEGIS_DUPLICATE_WINDOW_MINUTES", 30)
    )

    window_start = reported_at - timedelta(minutes=max_window)
    window_end = reported_at + timedelta(minutes=max_window)

    candidates = Incident.objects.filter(
        status__in=Incident.ACTIVE_STATUSES,
        created_at__gte=window_start,
        created_at__lte=window_end,
    )

    closest_incident: Incident | None = None
    closest_distance: float | None = None

    for candidate in candidates:
        if not are_incident_types_compatible(candidate.incident_type, incident_type):
            continue
        distance_m = haversine_distance_meters(
            latitude, longitude, candidate.latitude, candidate.longitude
        )
        if distance_m <= max_radius:
            if closest_distance is None or distance_m < closest_distance:
                closest_incident = candidate
                closest_distance = distance_m

    return closest_incident, closest_distance


@dataclass(frozen=True)
class IngestionResult:
    incident: Incident
    report: IncidentReport
    is_duplicate_clustered: bool
    matched_distance_meters: float | None


@transaction.atomic
def ingest_incident_report(
    *,
    incident_type: str,
    description: str,
    latitude: float,
    longitude: float,
    reported_urgency: str = Incident.Severity.MEDIUM,
    source: str = Incident.Source.ONLINE,
    reporter_identifier: str = "",
    created_by=None,
    reported_at: datetime | None = None,
    is_sos: bool = False,
    is_demo_data: bool = False,
    run_auto_agents: bool = True,
) -> IngestionResult:
    """Ingest a new SOS report, clustering into an existing active incident if matched,
    and automatically running the 5-agent intelligence pipeline safely.
    """
    effective_time = reported_at or timezone.now()

    matched_incident, matched_distance = find_matching_active_incident(
        incident_type=incident_type,
        latitude=latitude,
        longitude=longitude,
        reported_at=effective_time,
    )

    if matched_incident is not None:
        report = IncidentReport.objects.create(
            incident=matched_incident,
            reported_at=effective_time,
            reporter_identifier=reporter_identifier,
            latitude=latitude,
            longitude=longitude,
            description=description,
            reported_urgency=reported_urgency,
            source=source,
        )
        matched_incident.report_count += 1
        effective_is_sos = bool(matched_incident.is_sos or is_sos)
        matched_incident.is_sos = effective_is_sos

        highest_urgency = reported_urgency
        if SEVERITY_RANK.get(matched_incident.severity, 0) > SEVERITY_RANK.get(
            highest_urgency, 0
        ):
            highest_urgency = matched_incident.severity

        priority = calculate_incident_priority(
            incident_type=matched_incident.incident_type,
            reported_urgency=highest_urgency,
            report_count=matched_incident.report_count,
            is_active=matched_incident.is_active,
            is_sos=effective_is_sos,
        )
        matched_incident.severity = priority.severity
        matched_incident.priority_score = priority.score
        matched_incident.priority_decision_reason = priority.decision_reason
        matched_incident.save(
            update_fields=[
                "report_count",
                "is_sos",
                "severity",
                "priority_score",
                "priority_decision_reason",
                "updated_at",
            ]
        )

        result = IngestionResult(
            incident=matched_incident,
            report=report,
            is_duplicate_clustered=True,
            matched_distance_meters=round(matched_distance, 2)
            if matched_distance is not None
            else None,
        )
    else:
        priority = calculate_incident_priority(
            incident_type=incident_type,
            reported_urgency=reported_urgency,
            report_count=1,
            is_active=True,
            is_sos=is_sos,
        )
        incident = Incident.objects.create(
            incident_type=incident_type,
            description=description,
            latitude=latitude,
            longitude=longitude,
            severity=priority.severity,
            priority_score=priority.score,
            priority_decision_reason=priority.decision_reason,
            status=Incident.Status.REPORTED,
            source=source,
            reporter_identifier=reporter_identifier,
            created_by=created_by if (created_by and created_by.is_authenticated) else None,
            report_count=1,
            is_sos=is_sos,
            is_demo_data=is_demo_data,
        )
        report = IncidentReport.objects.create(
            incident=incident,
            reported_at=effective_time,
            reporter_identifier=reporter_identifier,
            latitude=latitude,
            longitude=longitude,
            description=description,
            reported_urgency=reported_urgency,
            source=source,
        )
        IncidentStatusHistory.objects.create(
            incident=incident,
            previous_status=None,
            new_status=Incident.Status.REPORTED,
            changed_by=reporter_identifier or "system",
            reason="Initial incident report created.",
        )
        result = IngestionResult(
            incident=incident,
            report=report,
            is_duplicate_clustered=False,
            matched_distance_meters=None,
        )

    if run_auto_agents:
        try:
            from ai_intelligence.orchestrator import AegisOrchestratorAgent

            AegisOrchestratorAgent().analyze_incident(result.incident)
            result.incident.refresh_from_db()
        except Exception:
            # Never allow intelligence pipeline errors to block emergency SOS ingestion
            pass

    return result
