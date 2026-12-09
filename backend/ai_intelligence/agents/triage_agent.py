"""B. Incident Triage Agent — weighted scoring, rule-based urgency classification, and evidence."""

from typing import Any
from django.utils import timezone
from ai_intelligence.agents.base import AgentOutput, BaseAgent
from incidents.models import Incident
from incidents.services.prioritization import calculate_incident_priority

# Rule-based vulnerability & hazard escalation indicators found in citizen reports
VULNERABILITY_KEYWORDS: dict[str, int] = {
    "trapped": 10,
    "children": 8,
    "elderly": 7,
    "injured": 8,
    "unconscious": 10,
    "bleeding": 8,
    "respiratory": 7,
    "rising": 6,
    "evacuation": 6,
    "collapse": 8,
    "blocked": 5,
    "fire": 6,
}


class IncidentTriageAgent(BaseAgent):
    """Deterministic incident triage using weighted scoring and rule-based classification."""

    name = "incident_triage_agent"

    def execute(self, context: dict[str, Any]) -> AgentOutput:
        incident: Incident = context["incident"]
        reports = list(incident.reports.order_by("-reported_at")[:20])

        # Reuse existing deterministic prioritization engine (preserving SOS floor)
        base_priority = calculate_incident_priority(
            incident_type=incident.incident_type,
            reported_urgency=incident.severity,
            report_count=incident.report_count,
            is_active=incident.is_active,
            is_sos=incident.is_sos,
        )

        # Inspect citizen report text for deterministic vulnerability/hazard indicators
        combined_text = " ".join(
            [incident.description] + [r.description for r in reports]
        ).lower()
        matched_indicators = sorted(
            kw for kw in VULNERABILITY_KEYWORDS if kw in combined_text
        )
        indicator_bonus = min(
            15, sum(VULNERABILITY_KEYWORDS[kw] for kw in matched_indicators)
        )

        adjusted_score = base_priority.score
        if incident.is_active:
            adjusted_score = min(100, base_priority.score + indicator_bonus)
            if incident.is_sos:
                adjusted_score = max(90, adjusted_score)

        if incident.is_sos and incident.is_active:
            # Never silently downgrade an active SOS emergency below CRITICAL
            suggested_urgency = Incident.Severity.CRITICAL
        elif adjusted_score >= 80:
            suggested_urgency = Incident.Severity.CRITICAL
        elif adjusted_score >= 60:
            suggested_urgency = Incident.Severity.HIGH
        elif adjusted_score >= 35:
            suggested_urgency = Incident.Severity.MEDIUM
        else:
            suggested_urgency = Incident.Severity.LOW

        evidence = [
            f"Confirmed incident metadata: type={incident.incident_type}, status={incident.status}, "
            f"deterministic_score={incident.priority_score}, linked_reports={incident.report_count}.",
            f"Rule-based prioritization breakdown: {base_priority.breakdown}.",
        ]
        if matched_indicators:
            evidence.append(
                f"Citizen report text indicators matched (+{indicator_bonus} pts): {', '.join(matched_indicators)}."
            )

        missing_info: list[str] = []
        if incident.report_count < 2:
            missing_info.append(
                "Only 1 citizen report linked; independent field corroboration is pending."
            )
        if not any(ch.isdigit() for ch in combined_text):
            missing_info.append(
                "Exact affected population count is not explicitly specified in report descriptions."
            )
        if incident.status == Incident.Status.REPORTED:
            missing_info.append("Incident has not yet been field-verified by a responder.")

        confidence = 0.55
        if incident.report_count >= 2:
            confidence += 0.2
        if incident.status in (Incident.Status.VERIFIED, Incident.Status.IN_PROGRESS):
            confidence += 0.15
        if matched_indicators:
            confidence += 0.05

        return AgentOutput(
            agent_name=self.name,
            status="SUCCESS",
            executed_at=timezone.now().isoformat(),
            confidence=round(min(0.95, confidence), 2),
            findings={
                "incident_type": incident.incident_type,
                "is_active": incident.is_active,
                "base_deterministic_score": base_priority.score,
                "triage_priority_score": adjusted_score,
                "suggested_urgency": suggested_urgency,
                "report_count": incident.report_count,
                "matched_indicators": matched_indicators,
                "score_breakdown": {
                    **base_priority.breakdown,
                    "vulnerability_indicator_bonus": indicator_bonus if incident.is_active else 0,
                },
            },
            evidence=evidence,
            missing_information=missing_info,
        )
