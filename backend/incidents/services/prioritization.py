"""Deterministic, rule-based emergency prioritization service (no AI dependency)."""

from dataclasses import dataclass
from incidents.models import Incident

# Configurable base weights by incident type (0..50)
INCIDENT_TYPE_BASE_WEIGHTS: dict[str, int] = {
    Incident.IncidentType.STRUCTURAL_COLLAPSE: 45,
    Incident.IncidentType.EARTHQUAKE: 42,
    Incident.IncidentType.FLOOD: 38,
    Incident.IncidentType.FIRE: 38,
    Incident.IncidentType.MEDICAL: 35,
    Incident.IncidentType.LANDSLIDE: 35,
    Incident.IncidentType.OTHER: 20,
}

# Configurable urgency modifier by citizen/responder reported urgency (0..35)
URGENCY_WEIGHTS: dict[str, int] = {
    Incident.Severity.CRITICAL: 35,
    Incident.Severity.HIGH: 25,
    Incident.Severity.MEDIUM: 15,
    Incident.Severity.LOW: 5,
}

# Corroboration bonus: +5 per additional report, capped at +20
REPORT_BONUS_PER_EXTRA_REPORT = 5
REPORT_BONUS_CAP = 20

# Inactive incidents (RESOLVED / FALSE_ALARM) have their score scaled down
INACTIVE_SCORE_MULTIPLIER = 0.25


@dataclass(frozen=True)
class PriorityResult:
    severity: str
    score: int
    breakdown: dict[str, int | bool | str]
    decision_reason: str = ""


def calculate_incident_priority(
    incident_type: str,
    reported_urgency: str = Incident.Severity.MEDIUM,
    report_count: int = 1,
    is_active: bool = True,
    is_sos: bool = False,
) -> PriorityResult:
    """Compute a transparent deterministic severity level and numerical score (0..100).

    SOS Policy (authoritative backend rule):
    - An active SOS emergency ALWAYS receives CRITICAL severity and a minimum priority
      score of 90, regardless of generic medium defaults or incident category.
    - Ordinary incident reports (is_sos=False) are scored cleanly by type, urgency, and corroboration.
    """
    base_weight = INCIDENT_TYPE_BASE_WEIGHTS.get(incident_type, 20)
    urgency_weight = URGENCY_WEIGHTS.get(reported_urgency, 15)
    extra_reports = max(0, int(report_count) - 1)
    corroboration_bonus = min(
        REPORT_BONUS_CAP, extra_reports * REPORT_BONUS_PER_EXTRA_REPORT
    )

    raw_score = base_weight + urgency_weight + corroboration_bonus
    if is_sos and is_active:
        raw_score = max(90, raw_score)
    if not is_active:
        raw_score = int(round(raw_score * INACTIVE_SCORE_MULTIPLIER))

    final_score = max(0, min(100, raw_score))

    if is_sos and is_active:
        severity = Incident.Severity.CRITICAL
        reason = (
            f"SOS Emergency Floor applied: active SOS ({incident_type}) enforced as CRITICAL "
            f"(score {final_score}/100)."
        )
    elif final_score >= 80:
        severity = Incident.Severity.CRITICAL
        reason = f"Rule-based classification: CRITICAL (score {final_score}/100)."
    elif final_score >= 60:
        severity = Incident.Severity.HIGH
        reason = f"Rule-based classification: HIGH (score {final_score}/100)."
    elif final_score >= 35:
        severity = Incident.Severity.MEDIUM
        reason = f"Rule-based classification: MEDIUM (score {final_score}/100)."
    else:
        severity = Incident.Severity.LOW
        reason = f"Rule-based classification: LOW (score {final_score}/100)."

    return PriorityResult(
        severity=severity,
        score=final_score,
        breakdown={
            "base_type_weight": base_weight,
            "urgency_weight": urgency_weight,
            "corroboration_bonus": corroboration_bonus,
            "is_active": is_active,
            "is_sos": is_sos,
        },
        decision_reason=reason,
    )
