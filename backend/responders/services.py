"""Deterministic responder availability and nearest-team lookup service."""

from dataclasses import dataclass
from django.db.models import Q
from core.geo import haversine_distance_meters
from responders.models import RescueTeam

# Preferred team types per incident type for deterministic ranking
INCIDENT_TO_TEAM_TYPES: dict[str, set[str]] = {
    "FLOOD": {
        RescueTeam.TeamType.FLOOD_BOAT,
        RescueTeam.TeamType.EVACUATION,
        RescueTeam.TeamType.DISASTER_RESPONSE,
    },
    "MEDICAL": {
        RescueTeam.TeamType.MEDICAL_EMT,
        RescueTeam.TeamType.GENERAL_RESPONSE,
    },
    "FIRE": {
        RescueTeam.TeamType.FIRE_RESCUE,
        RescueTeam.TeamType.MEDICAL_EMT,
    },
    "EARTHQUAKE": {
        RescueTeam.TeamType.SEARCH_AND_RESCUE,
        RescueTeam.TeamType.DISASTER_RESPONSE,
        RescueTeam.TeamType.MEDICAL_EMT,
    },
    "STRUCTURAL_COLLAPSE": {
        RescueTeam.TeamType.SEARCH_AND_RESCUE,
        RescueTeam.TeamType.DISASTER_RESPONSE,
    },
    "LANDSLIDE": {
        RescueTeam.TeamType.SEARCH_AND_RESCUE,
        RescueTeam.TeamType.DISASTER_RESPONSE,
        RescueTeam.TeamType.EVACUATION,
    },
    "OTHER": {
        RescueTeam.TeamType.GENERAL_RESPONSE,
        RescueTeam.TeamType.DISASTER_RESPONSE,
    },
}


@dataclass(frozen=True)
class TeamCandidate:
    team: RescueTeam
    distance_km: float
    estimated_eta_minutes: int
    capability_match: bool


def find_available_team_candidates(
    latitude: float,
    longitude: float,
    incident_type: str,
    limit: int = 5,
    avg_speed_kmh: float = 35.0,
) -> list[TeamCandidate]:
    """Return available rescue teams from active stations ranked by capability match and distance."""
    preferred_types = INCIDENT_TO_TEAM_TYPES.get(incident_type, set())
    available_teams = RescueTeam.objects.select_related("station").filter(
        availability_status=RescueTeam.AvailabilityStatus.AVAILABLE
    ).filter(Q(station__isnull=True) | Q(station__is_active=True))

    candidates: list[TeamCandidate] = []
    for team in available_teams:
        dist_m = haversine_distance_meters(
            latitude, longitude, team.current_latitude, team.current_longitude
        )
        dist_km = round(dist_m / 1000.0, 2)
        eta_min = max(1, int(round((dist_km / avg_speed_kmh) * 60.0)))
        candidates.append(
            TeamCandidate(
                team=team,
                distance_km=dist_km,
                estimated_eta_minutes=eta_min,
                capability_match=team.team_type in preferred_types,
            )
        )

    candidates.sort(key=lambda c: (not c.capability_match, c.distance_km))
    return candidates[:limit]
