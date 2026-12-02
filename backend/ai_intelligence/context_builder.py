"""Controlled read-only backend context builder for incident triage analysis."""

from django.utils import timezone
from core.models import DisasterWarning, WeatherObservation
from incidents.models import Incident
from responders.services import find_available_team_candidates


def build_incident_triage_context(incident: Incident) -> dict:
    """Collect structured, source-attributed backend data for the Orchestrator & Triage Agent."""
    reports = list(incident.reports.order_by("-reported_at")[:20])

    # Include recent weather observations and active official warnings if available
    recent_weather = list(WeatherObservation.objects.order_by("-observed_at")[:5])
    active_warnings = list(
        DisasterWarning.objects.filter(
            is_active=True, effective_until__gte=timezone.now()
        ).order_by("-created_at")[:5]
    )

    # Read-only deterministic lookup of nearby available teams (advisory context only)
    team_candidates = find_available_team_candidates(
        latitude=incident.latitude,
        longitude=incident.longitude,
        incident_type=incident.incident_type,
        limit=3,
    )

    return {
        "confirmed_incident_metadata": {
            "incident_id": str(incident.id),
            "incident_type": incident.incident_type,
            "current_status": incident.status,
            "is_active": incident.is_active,
            "source": incident.source,
            "latitude": incident.latitude,
            "longitude": incident.longitude,
            "deterministic_severity": incident.severity,
            "deterministic_priority_score": incident.priority_score,
            "linked_report_count": incident.report_count,
            "created_at": incident.created_at.isoformat(),
            "primary_description": incident.description,
        },
        "citizen_reports": [
            {
                "report_id": str(r.id),
                "reported_at": r.reported_at.isoformat(),
                "reported_urgency": r.reported_urgency,
                "source": r.source,
                "description": r.description,
                "latitude": r.latitude,
                "longitude": r.longitude,
            }
            for r in reports
        ],
        "weather_observations": [
            {
                "region_code": w.region_code,
                "source_provider": w.source_provider,
                "observed_at": w.observed_at.isoformat(),
                "rainfall_mm_1h": w.rainfall_mm_1h,
                "rainfall_mm_24h": w.rainfall_mm_24h,
                "wind_speed_kmh": w.wind_speed_kmh,
                "deterministic_risk_level": w.deterministic_risk_level,
                "deterministic_flood_risk_score": w.deterministic_flood_risk_score,
            }
            for w in recent_weather
        ],
        "official_warnings": [
            {
                "classification": dw.record_classification,
                "region_code": dw.region_code,
                "hazard_type": dw.hazard_type,
                "severity": dw.severity,
                "title": dw.title,
                "description": dw.description,
                "effective_until": dw.effective_until.isoformat(),
            }
            for dw in active_warnings
        ],
        "available_rescue_teams_nearby": [
            {
                "team_id": str(c.team.id),
                "team_code": c.team.team_code,
                "name": c.team.name,
                "team_type": c.team.team_type,
                "distance_km": c.distance_km,
                "estimated_eta_minutes": c.estimated_eta_minutes,
                "capability_match": c.capability_match,
            }
            for c in team_candidates
        ],
    }
