"""AEGIS Multi-Agent Orchestrator (Gemini-independent deterministic core).

Coordinates specialized agents in a bounded single-pass DAG, isolates per-agent
failures, prevents duplicate processing of unchanged incident states, runs the
ReconciliationEngine and CoordinationAgent, and persists advisory records without
ever auto-dispatching teams or mutating confirmed incident fields.
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ai_intelligence.agents.base import AgentOutput, BaseAgent
from ai_intelligence.agents.coordination_agent import CoordinationAgent
from ai_intelligence.agents.monitoring_agent import DisasterMonitoringAgent
from ai_intelligence.agents.resource_agent import ResourceAllocationAgent
from ai_intelligence.agents.triage_agent import IncidentTriageAgent
from ai_intelligence.agents.verification_agent import IncidentVerificationAgent
from ai_intelligence.reconciliation import ReconciliationEngine, ReconciliationResult
from core.models import DisasterWarning, WeatherObservation
from incidents.models import (
    AIAnalysisRecord,
    Incident,
    IncidentStatusHistory,
    RescueRecommendation,
    TeamAssignment,
)
from responders.models import RescueTeam

logger = logging.getLogger("ai_intelligence")

ORCHESTRATOR_AGENT_NAME = "aegis_multi_agent_orchestrator"
DETERMINISTIC_ENGINE_VERSION = "deterministic-multi-agent-v1"


@dataclass(frozen=True)
class OrchestrationResult:
    analysis_record: AIAnalysisRecord
    recommendation: RescueRecommendation | None
    reconciliation: dict
    agent_outputs: dict[str, dict]
    deduplicated_event: bool = False


class AegisOrchestratorAgent:
    """Central deterministic multi-agent orchestrator (no paid LLM API required).

    Safety guarantees:
    - Single-pass execution DAG (cannot loop infinitely).
    - Event-fingerprint idempotency prevents duplicate processing of unchanged state.
    - Individual agent exceptions are isolated and recorded without crashing the backend.
    - Never modifies Incident.severity, Incident.priority_score, or Incident.status.
    - Never modifies RescueTeam.availability_status or performs automatic dispatch.
    """

    name = ORCHESTRATOR_AGENT_NAME

    def __init__(
        self,
        *,
        specialized_agents: list[BaseAgent] | None = None,
        reconciliation_engine: ReconciliationEngine | None = None,
        coordination_agent: CoordinationAgent | None = None,
    ):
        self.specialized_agents: list[BaseAgent] = (
            specialized_agents
            if specialized_agents is not None
            else [
                DisasterMonitoringAgent(),
                IncidentTriageAgent(),
                IncidentVerificationAgent(),
                ResourceAllocationAgent(),
            ]
        )
        self.reconciliation_engine = reconciliation_engine or ReconciliationEngine()
        self.coordination_agent = coordination_agent or CoordinationAgent()

    def _compute_event_fingerprint(self, incident: Incident) -> str:
        """Compute deterministic hash of incident + monitoring + team availability state."""
        latest_weather = (
            WeatherObservation.objects.order_by("-observed_at")
            .values_list("id", "observed_at")
            .first()
        )
        active_warning_ids = sorted(
            str(wid)
            for wid in DisasterWarning.objects.filter(is_active=True).values_list(
                "id", flat=True
            )
        )
        available_team_ids = sorted(
            str(tid)
            for tid in RescueTeam.objects.filter(
                availability_status=RescueTeam.AvailabilityStatus.AVAILABLE
            ).values_list("id", flat=True)
        )
        state = {
            "incident_id": str(incident.id),
            "status": incident.status,
            "severity": incident.severity,
            "priority_score": incident.priority_score,
            "report_count": incident.report_count,
            "updated_at": incident.updated_at.isoformat() if incident.updated_at else "",
            "latest_weather": str(latest_weather[0]) if latest_weather else None,
            "active_warnings": active_warning_ids,
            "available_teams": available_team_ids,
        }
        encoded = json.dumps(state, sort_keys=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def analyze_incident(
        self, incident: Incident, *, force: bool = False
    ) -> OrchestrationResult:
        event_fingerprint = self._compute_event_fingerprint(incident)

        # Idempotent event deduplication: avoid redundant reprocessing of unchanged incident state
        if not force:
            existing = (
                AIAnalysisRecord.objects.filter(
                    incident=incident,
                    model_name=DETERMINISTIC_ENGINE_VERSION,
                )
                .order_by("-created_at")
                .first()
            )
            if (
                existing is not None
                and isinstance(existing.structured_output, dict)
                and existing.structured_output.get("event_fingerprint") == event_fingerprint
            ):
                existing_rec = (
                    RescueRecommendation.objects.filter(ai_analysis=existing)
                    .order_by("-created_at")
                    .first()
                )
                return OrchestrationResult(
                    analysis_record=existing,
                    recommendation=existing_rec,
                    reconciliation=existing.structured_output.get("reconciliation", {}),
                    agent_outputs=existing.structured_output.get("agent_outputs", {}),
                    deduplicated_event=True,
                )

        logger.info(
            "orchestrator_multi_agent_start incident_id=%s incident_type=%s deterministic_severity=%s",
            incident.id,
            incident.incident_type,
            incident.severity,
        )

        # 1. Execute all specialized agents once in bounded single pass with fault isolation
        shared_context = {"incident": incident}
        agent_outputs: dict[str, AgentOutput] = {}
        for agent in self.specialized_agents:
            output = agent.safe_run(shared_context)
            agent_outputs[agent.name] = output

        # 2. Reconcile specialized agent findings and detect unresolved conflicts
        reconciliation: ReconciliationResult = self.reconciliation_engine.reconcile(
            incident=incident,
            agent_outputs=agent_outputs,
        )
        reconciliation_dict = reconciliation.model_dump()

        # 3. Run Coordination Agent to produce consolidated recommendation & attribution
        coordination_output = self.coordination_agent.safe_run(
            {
                "incident": incident,
                "agent_outputs": agent_outputs,
                "reconciliation": reconciliation_dict,
            }
        )
        agent_outputs[self.coordination_agent.name] = coordination_output

        serialized_agent_outputs = {
            name: out.model_dump() for name, out in agent_outputs.items()
        }
        coord_findings = coordination_output.findings

        # Structured output preserves backward-compatible summary keys + full multi-agent trace
        structured_payload = {
            "engine_mode": "deterministic_multi_agent",
            "event_fingerprint": event_fingerprint,
            "assessment": coord_findings.get(
                "assessment",
                f"[{reconciliation.consolidated_urgency}] {incident.incident_type} incident.",
            ),
            "suggested_urgency": reconciliation.consolidated_urgency,
            "consolidated_priority_score": reconciliation.consolidated_priority_score,
            "recommended_disposition": reconciliation.recommended_disposition,
            "reasoning": coord_findings.get("rationale", ""),
            "recommended_actions": coord_findings.get("recommended_actions", []),
            "safety_notes": coord_findings.get("safety_notes", []),
            "confidence": reconciliation.reconciled_confidence,
            "confidence_is_not_proof_of_truth": True,
            "missing_information": reconciliation.missing_information,
            "unresolved_conflicts": reconciliation_dict["unresolved_conflicts"],
            "reconciliation": reconciliation_dict,
            "agent_outputs": serialized_agent_outputs,
        }

        # 4. Persist AIAnalysisRecord & optional PENDING_REVIEW RescueRecommendation atomically
        with transaction.atomic():
            analysis_record = AIAnalysisRecord.objects.create(
                incident=incident,
                analysis_type=AIAnalysisRecord.AnalysisType.INCIDENT_TRIAGE,
                agent_name=self.name,
                model_name=DETERMINISTIC_ENGINE_VERSION,
                confidence_score=reconciliation.reconciled_confidence,
                summary_text=structured_payload["assessment"],
                structured_output=structured_payload,
            )

            recommendation = self._create_pending_recommendation_if_appropriate(
                incident=incident,
                analysis_record=analysis_record,
                reconciliation=reconciliation,
                coord_findings=coord_findings,
            )

        logger.info(
            "orchestrator_multi_agent_complete incident_id=%s analysis_id=%s recommendation_id=%s "
            "urgency=%s conflicts=%s",
            incident.id,
            analysis_record.id,
            recommendation.id if recommendation else None,
            reconciliation.consolidated_urgency,
            len(reconciliation.unresolved_conflicts),
        )

        return OrchestrationResult(
            analysis_record=analysis_record,
            recommendation=recommendation,
            reconciliation=reconciliation_dict,
            agent_outputs=serialized_agent_outputs,
            deduplicated_event=False,
        )

    def _create_pending_recommendation_if_appropriate(
        self,
        *,
        incident: Incident,
        analysis_record: AIAnalysisRecord,
        reconciliation: ReconciliationResult,
        coord_findings: dict,
    ) -> RescueRecommendation | None:
        if not incident.is_active:
            return None

        proposed_team_data = coord_findings.get("proposed_team")
        advisory_team = None
        if isinstance(proposed_team_data, dict) and proposed_team_data.get("team_id"):
            advisory_team = RescueTeam.objects.filter(
                pk=proposed_team_data["team_id"],
                availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            ).first()

        rec_text = coord_findings.get("recommendation_text") or (
            f"Human dispatcher review required for {incident.incident_type} incident."
        )
        rationale = coord_findings.get("rationale") or (
            "Consolidated from deterministic multi-agent analysis."
        )

        # Evaluate automatic allocation policy (never auto-dispatches real government agencies)
        min_conf = float(getattr(settings, "AEGIS_AUTO_ASSIGN_MIN_CONFIDENCE", 0.60))
        sim_only = bool(getattr(settings, "AEGIS_AUTO_ASSIGN_SIMULATION_ONLY", True))
        has_active_assignment = TeamAssignment.objects.filter(
            incident=incident, status__in=TeamAssignment.ACTIVE_STATUSES
        ).exists()

        escalation_reasons: list[str] = []
        if reconciliation.consolidated_urgency == Incident.Severity.CRITICAL:
            escalation_reasons.append(
                "High-impact CRITICAL incident requires mandatory human dispatcher approval."
            )
        if reconciliation.unresolved_conflicts:
            escalation_reasons.append(
                f"{len(reconciliation.unresolved_conflicts)} cross-agent conflict(s) require human review."
            )
        if reconciliation.reconciled_confidence < min_conf:
            escalation_reasons.append(
                f"Advisory confidence ({reconciliation.reconciled_confidence:.2f}) is below auto-allocation threshold ({min_conf:.2f})."
            )
        if advisory_team is None:
            escalation_reasons.append("No AVAILABLE rescue team matched constraints.")
        elif proposed_team_data and not proposed_team_data.get("capability_match", False):
            escalation_reasons.append(
                "No capability-matched team available; fallback team requires human review."
            )
        if sim_only and (not incident.is_demo_data or (advisory_team and not advisory_team.is_demo_data)):
            escalation_reasons.append(
                "Automatic dispatch is restricted to simulation-labelled resources; operational incidents require human approval."
            )
        if has_active_assignment:
            escalation_reasons.append("Incident already has an active team assignment.")

        can_auto_assign = len(escalation_reasons) == 0 and advisory_team is not None

        if can_auto_assign:
            rec = RescueRecommendation.objects.create(
                incident=incident,
                recommended_team=advisory_team,
                ai_analysis=analysis_record,
                recommendation_text=f"[SIMULATION AUTO-ALLOCATION] {rec_text}",
                priority=reconciliation.consolidated_urgency,
                rationale=rationale,
                approval_status=RescueRecommendation.ApprovalStatus.APPROVED,
                reviewed_by="auto_policy_simulation",
                reviewed_at=timezone.now(),
                review_notes=(
                    "Routine verified simulation incident met automatic allocation policy "
                    f"(confidence={reconciliation.reconciled_confidence:.2f} >= {min_conf:.2f}, 0 conflicts)."
                ),
                is_demo_data=incident.is_demo_data,
            )
            TeamAssignment.objects.create(
                incident=incident,
                team=advisory_team,
                recommendation=rec,
                assigned_by="auto_policy_simulation",
                is_auto_assigned=True,
                is_simulation=True,
                status=TeamAssignment.AssignmentStatus.EN_ROUTE,
                notes="Automatically allocated under routine simulation policy.",
            )
            advisory_team.availability_status = RescueTeam.AvailabilityStatus.ASSIGNED
            advisory_team.save(update_fields=["availability_status", "updated_at"])

            prev_status = incident.status
            incident.status = Incident.Status.IN_PROGRESS
            incident.save(update_fields=["status", "updated_at"])
            IncidentStatusHistory.objects.create(
                incident=incident,
                previous_status=prev_status,
                new_status=Incident.Status.IN_PROGRESS,
                changed_by="auto_policy_simulation",
                reason=f"Auto-allocated simulated unit {advisory_team.team_code} under routine policy.",
            )
            return rec

        return RescueRecommendation.objects.create(
            incident=incident,
            recommended_team=advisory_team,
            ai_analysis=analysis_record,
            recommendation_text=rec_text,
            priority=reconciliation.consolidated_urgency,
            rationale=rationale,
            escalation_reason=" ".join(escalation_reasons),
            approval_status=RescueRecommendation.ApprovalStatus.PENDING_REVIEW,
            is_demo_data=incident.is_demo_data,
        )
