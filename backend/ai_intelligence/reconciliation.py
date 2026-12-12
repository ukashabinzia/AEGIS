"""Deterministic Agent Reconciliation Engine.

Collects structured outputs from all specialized agents, detects inter-agent conflicts,
evaluates evidence & confidence (without treating confidence as proof of truth),
identifies missing information, and produces one consolidated result with explicit
unresolved conflicts for human dispatcher review.
"""

from typing import Any
from pydantic import BaseModel, Field
from ai_intelligence.agents.base import AgentOutput
from incidents.models import Incident

WEATHER_LINKED_TYPES = {
    Incident.IncidentType.FLOOD,
    Incident.IncidentType.LANDSLIDE,
}

URGENCY_RANK = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


class ReconciliationConflict(BaseModel):
    conflict_code: str
    severity: str
    involved_agents: list[str]
    description: str
    resolution_status: str = "UNRESOLVED_FOR_HUMAN_REVIEW"


class ReconciliationResult(BaseModel):
    consolidated_urgency: str
    consolidated_priority_score: int = Field(..., ge=0, le=100)
    recommended_disposition: str
    reconciled_confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_is_not_proof_of_truth: bool = True
    unresolved_conflicts: list[ReconciliationConflict] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    rules_applied: list[str] = Field(default_factory=list)


class ReconciliationEngine:
    """Applies deterministic cross-agent reconciliation rules."""

    def reconcile(
        self,
        *,
        incident: Incident,
        agent_outputs: dict[str, AgentOutput],
    ) -> ReconciliationResult:
        monitoring = agent_outputs.get("disaster_monitoring_agent")
        triage = agent_outputs.get("incident_triage_agent")
        verification = agent_outputs.get("incident_verification_agent")
        resources = agent_outputs.get("resource_allocation_agent")

        conflicts: list[ReconciliationConflict] = []
        rules_applied: list[str] = []
        supporting_evidence: list[str] = []
        missing_info_seen: set[str] = set()
        missing_information: list[str] = []

        # Collect evidence, missing information, and agent failures
        failed_agents: list[str] = []
        for name, out in agent_outputs.items():
            if out.status == "FAILED":
                failed_agents.append(name)
            for ev in out.evidence:
                supporting_evidence.append(f"[{name}] {ev}")
            for gap in out.missing_information:
                if gap not in missing_info_seen:
                    missing_info_seen.add(gap)
                    missing_information.append(gap)

        if failed_agents:
            conflicts.append(
                ReconciliationConflict(
                    conflict_code="AGENT_EXECUTION_FAILURE",
                    severity="MEDIUM",
                    involved_agents=failed_agents,
                    description=(
                        f"Specialized agent(s) failed ({', '.join(failed_agents)}); "
                        "reconciliation proceeded with partial evidence and reduced confidence."
                    ),
                )
            )
            rules_applied.append("PARTIAL_EVIDENCE_FALLBACK")

        # Baseline priority & urgency (falls back safely to confirmed incident deterministic fields if triage failed)
        if triage and triage.status != "FAILED":
            score = int(triage.findings.get("triage_priority_score", incident.priority_score))
            urgency = str(triage.findings.get("suggested_urgency", incident.severity))
            rules_applied.append("BASELINE_FROM_TRIAGE_AGENT")
        else:
            score = int(incident.priority_score)
            urgency = str(incident.severity)
            rules_applied.append("FALLBACK_TO_INCIDENT_DETERMINISTIC_SCORE")

        # Rule 1: Compare Triage vs. Disaster Monitoring (official warnings / weather risk)
        if monitoring and monitoring.status != "FAILED":
            mon_warnings = int(monitoring.findings.get("active_warning_count", 0))
            mon_risk_level = str(monitoring.findings.get("risk_level", "UNKNOWN"))
            mon_data_avail = bool(monitoring.findings.get("data_available", False))

            if incident.incident_type in WEATHER_LINKED_TYPES and mon_warnings > 0 and incident.is_active:
                score = min(100, score + 5)
                rules_applied.append("OFFICIAL_WARNING_CORROBORATION_BOOST")
            elif (
                incident.incident_type in WEATHER_LINKED_TYPES
                and not incident.is_sos
                and URGENCY_RANK.get(urgency, 0) >= 3
                and mon_data_avail
                and mon_risk_level == "LOW"
            ):
                conflicts.append(
                    ReconciliationConflict(
                        conflict_code="TRIAGE_VS_MONITORING_MISMATCH",
                        severity="MEDIUM",
                        involved_agents=[
                            "incident_triage_agent",
                            "disaster_monitoring_agent",
                        ],
                        description=(
                            f"Triage classified {incident.incident_type} as {urgency}, "
                            "while Disaster Monitoring indicates LOW weather risk with no active warning."
                        ),
                    )
                )
                rules_applied.append("FLAG_WEATHER_MISMATCH_FOR_REVIEW")

        # Rule 2: Compare Triage vs. Verification (possible duplicate / unverified report)
        possible_dup = False
        uncertain_cluster = False
        if verification and verification.status != "FAILED":
            v_status = verification.findings.get("verification_status")
            possible_dup = v_status == "POSSIBLE_DUPLICATE_FLAGGED"
            uncertain_cluster = v_status == "UNCERTAIN_CLUSTER_FOR_REVIEW"

            if (possible_dup or uncertain_cluster) and URGENCY_RANK.get(urgency, 0) >= 3:
                conflicts.append(
                    ReconciliationConflict(
                        conflict_code="TRIAGE_VS_VERIFICATION_DUPLICATE",
                        severity="HIGH",
                        involved_agents=[
                            "incident_triage_agent",
                            "incident_verification_agent",
                        ],
                        description=(
                            f"Triage assessed {urgency} urgency, but Verification flagged "
                            f"{v_status}. Dispatcher should check for duplicate reports before dispatching multiple units."
                        ),
                    )
                )
                rules_applied.append("HOLD_FOR_DUPLICATE_VERIFICATION")
            elif v_status == "UNVERIFIED_SINGLE_REPORT" and urgency == "CRITICAL":
                # Authenticated citizen SOS is NOT a cross-agent contradiction; note corroboration gap only
                if incident.is_sos and incident.created_by_id is not None:
                    note = "Single authenticated citizen SOS; field confirmation pending alongside dispatch review."
                    if note not in missing_info_seen:
                        missing_info_seen.add(note)
                        missing_information.append(note)
                    rules_applied.append("AUTHENTICATED_SOS_SINGLE_REPORT_ACCEPTED")
                else:
                    conflicts.append(
                        ReconciliationConflict(
                            conflict_code="UNCORROBORATED_CRITICAL_REPORT",
                            severity="MEDIUM",
                            involved_agents=[
                                "incident_triage_agent",
                                "incident_verification_agent",
                            ],
                            description=(
                                "Critical urgency is based on a single uncorroborated report; "
                                "field verification is advised alongside staging."
                            ),
                        )
                    )
                    rules_applied.append("FLAG_SINGLE_REPORT_CRITICAL")

        # Rule 3: Compare Urgency vs. Resource Availability
        avail_count = 0
        matched_count = 0
        if resources and resources.status != "FAILED":
            avail_count = int(resources.findings.get("available_team_count", 0))
            matched_count = int(resources.findings.get("capability_matched_count", 0))
            if URGENCY_RANK.get(urgency, 0) >= 3 and incident.is_active:
                if avail_count == 0:
                    conflicts.append(
                        ReconciliationConflict(
                            conflict_code="URGENCY_VS_NO_AVAILABLE_TEAMS",
                            severity="HIGH",
                            involved_agents=[
                                "incident_triage_agent",
                                "resource_allocation_agent",
                            ],
                            description=(
                                f"Incident requires {urgency} attention, but zero rescue teams are currently AVAILABLE."
                            ),
                        )
                    )
                    rules_applied.append("ESCALATE_ZERO_AVAILABILITY")
                elif matched_count == 0:
                    conflicts.append(
                        ReconciliationConflict(
                            conflict_code="CAPABILITY_MISMATCH_ONLY_FALLBACK_TEAMS",
                            severity="MEDIUM",
                            involved_agents=[
                                "incident_triage_agent",
                                "resource_allocation_agent",
                            ],
                            description=(
                                f"Available rescue teams exist ({avail_count}), but none directly match "
                                f"preferred capability for {incident.incident_type}."
                            ),
                        )
                    )
                    rules_applied.append("FLAG_CAPABILITY_MISMATCH")

        # Recompute final urgency label from reconciled score
        if score >= 80:
            consolidated_urgency = Incident.Severity.CRITICAL
        elif score >= 60:
            consolidated_urgency = Incident.Severity.HIGH
        elif score >= 35:
            consolidated_urgency = Incident.Severity.MEDIUM
        else:
            consolidated_urgency = Incident.Severity.LOW

        # Determine disposition deterministically
        if not incident.is_active:
            disposition = "MONITOR"
        elif possible_dup:
            disposition = "VERIFY_DUPLICATE_BEFORE_DISPATCH"
        elif URGENCY_RANK.get(consolidated_urgency, 0) >= 3 and avail_count == 0:
            disposition = "ESCALATE_RESOURCE_SHORTAGE"
        elif URGENCY_RANK.get(consolidated_urgency, 0) >= 3:
            disposition = "PRIORITIZE_FOR_DISPATCH_REVIEW"
        else:
            disposition = "STAGE_AND_VERIFY"

        # Compute reconciled confidence (penalize failures, conflicts, and missing data)
        active_confidences = [
            out.confidence for out in agent_outputs.values() if out.status != "FAILED"
        ]
        avg_conf = (
            sum(active_confidences) / len(active_confidences)
            if active_confidences
            else 0.2
        )
        penalty = (
            0.12 * len(failed_agents)
            + 0.06 * len(conflicts)
            + 0.02 * min(5, len(missing_information))
        )
        reconciled_confidence = round(max(0.1, min(0.95, avg_conf - penalty)), 2)

        return ReconciliationResult(
            consolidated_urgency=consolidated_urgency,
            consolidated_priority_score=score,
            recommended_disposition=disposition,
            reconciled_confidence=reconciled_confidence,
            confidence_is_not_proof_of_truth=True,
            unresolved_conflicts=conflicts,
            missing_information=missing_information,
            supporting_evidence=supporting_evidence,
            rules_applied=rules_applied,
        )
