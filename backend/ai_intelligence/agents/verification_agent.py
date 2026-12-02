"""C. Incident Verification Agent — Haversine spatial clustering and duplicate review flagging."""

from datetime import timedelta
from typing import Any
from django.conf import settings
from django.utils import timezone
from ai_intelligence.agents.base import AgentOutput, BaseAgent
from core.geo import haversine_distance_meters
from incidents.models import Incident
from incidents.services.deduplication import are_incident_types_compatible


class IncidentVerificationAgent(BaseAgent):
    """Detects possible duplicate/related incidents without auto-merging original reports."""

    name = "incident_verification_agent"

    def execute(self, context: dict[str, Any]) -> AgentOutput:
        incident: Incident = context["incident"]
        strict_radius_m = float(getattr(settings, "AEGIS_DUPLICATE_RADIUS_METERS", 150.0))
        strict_window_min = int(getattr(settings, "AEGIS_DUPLICATE_WINDOW_MINUTES", 30))

        # Broader review band to flag uncertain related clusters for human review
        review_radius_m = max(strict_radius_m * 3.0, 500.0)
        review_window_min = max(strict_window_min * 2, 60)

        window_start = incident.created_at - timedelta(minutes=review_window_min)
        window_end = incident.created_at + timedelta(minutes=review_window_min)

        other_active = Incident.objects.filter(
            status__in=Incident.ACTIVE_STATUSES,
            created_at__gte=window_start,
            created_at__lte=window_end,
        ).exclude(pk=incident.pk)

        likely_duplicates: list[dict[str, Any]] = []
        uncertain_related: list[dict[str, Any]] = []

        for other in other_active:
            if not are_incident_types_compatible(incident.incident_type, other.incident_type):
                continue
            dist_m = round(
                haversine_distance_meters(
                    incident.latitude, incident.longitude, other.latitude, other.longitude
                ),
                2,
            )
            time_diff_min = round(
                abs((incident.created_at - other.created_at).total_seconds()) / 60.0, 1
            )
            match_info = {
                "other_incident_id": str(other.id),
                "other_incident_type": other.incident_type,
                "distance_meters": dist_m,
                "time_difference_minutes": time_diff_min,
            }
            if dist_m <= strict_radius_m and time_diff_min <= strict_window_min:
                likely_duplicates.append(match_info)
            elif dist_m <= review_radius_m:
                uncertain_related.append(match_info)

        # Compute spatial spread across reports already linked to this incident
        linked_reports = list(incident.reports.all())
        max_spread_m = 0.0
        for rep in linked_reports:
            d = haversine_distance_meters(
                incident.latitude, incident.longitude, rep.latitude, rep.longitude
            )
            if d > max_spread_m:
                max_spread_m = d

        if likely_duplicates:
            verification_status = "POSSIBLE_DUPLICATE_FLAGGED"
        elif uncertain_related:
            verification_status = "UNCERTAIN_CLUSTER_FOR_REVIEW"
        elif incident.report_count >= 2:
            verification_status = "CORROBORATED_MULTI_REPORT"
        else:
            verification_status = "UNVERIFIED_SINGLE_REPORT"

        evidence = [
            f"Evaluated spatial/temporal proximity (strict={strict_radius_m}m/{strict_window_min}min, "
            f"review={review_radius_m}m/{review_window_min}min) across active incidents.",
            f"Linked reports={len(linked_reports)}, internal spatial spread={round(max_spread_m, 2)}m.",
        ]
        if likely_duplicates:
            evidence.append(
                f"Flagged {len(likely_duplicates)} high-likelihood duplicate incident(s) for human review (not auto-merged)."
            )
        if uncertain_related:
            evidence.append(
                f"Flagged {len(uncertain_related)} uncertain nearby incident(s) within {review_radius_m}m for human review."
            )

        missing_info: list[str] = []
        if verification_status == "UNVERIFIED_SINGLE_REPORT":
            missing_info.append("No second independent report corroborates this incident yet.")

        confidence = 0.85 if len(linked_reports) >= 2 else 0.65
        if likely_duplicates or uncertain_related:
            confidence = min(confidence, 0.6)

        return AgentOutput(
            agent_name=self.name,
            status="SUCCESS",
            executed_at=timezone.now().isoformat(),
            confidence=round(confidence, 2),
            findings={
                "verification_status": verification_status,
                "linked_report_count": len(linked_reports),
                "internal_report_spread_meters": round(max_spread_m, 2),
                "possible_duplicates": likely_duplicates,
                "uncertain_related_incidents": uncertain_related,
                "auto_merged": False,
            },
            evidence=evidence,
            missing_information=missing_info,
        )
