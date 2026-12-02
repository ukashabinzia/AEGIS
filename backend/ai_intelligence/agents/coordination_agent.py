"""E. Coordination Agent — synthesizes reconciled agent outputs into a human-review recommendation."""

from typing import Any
from django.utils import timezone
from ai_intelligence.agents.base import AgentOutput, BaseAgent
from incidents.models import Incident


class CoordinationAgent(BaseAgent):
    """Combines reconciled outputs from specialized agents into one actionable recommendation."""

    name = "coordination_agent"

    def execute(self, context: dict[str, Any]) -> AgentOutput:
        incident: Incident = context["incident"]
        agent_outputs: dict[str, AgentOutput] = context["agent_outputs"]
        reconciliation: dict[str, Any] = context["reconciliation"]

        urgency = reconciliation["consolidated_urgency"]
        disposition = reconciliation["recommended_disposition"]
        conflicts = reconciliation["unresolved_conflicts"]
        missing_info = reconciliation["missing_information"]

        resource_out = agent_outputs.get("resource_allocation_agent")
        ranked_teams = (
            resource_out.findings.get("ranked_candidates", [])
            if resource_out and resource_out.status != "FAILED"
            else []
        )
        top_team = ranked_teams[0] if ranked_teams else None

        recommended_actions: list[str] = []
        if disposition == "VERIFY_DUPLICATE_BEFORE_DISPATCH":
            recommended_actions.append(
                "Review flagged duplicate/nearby incident(s) before approving a new team dispatch."
            )
        if top_team:
            recommended_actions.append(
                f"Review proposed assignment of {top_team['name']} ({top_team['team_code']}, "
                f"{top_team['distance_km']} km, ETA ~{top_team['estimated_eta_minutes']} min) for human approval."
            )
        else:
            recommended_actions.append(
                "Escalate to regional dispatcher: no AVAILABLE rescue team currently matches this incident."
            )

        if incident.status == Incident.Status.REPORTED:
            recommended_actions.append(
                "Confirm on-site conditions via responder check-in or additional citizen reports."
            )

        safety_notes = [
            "All recommendations are advisory and require explicit human dispatcher approval.",
            "Confidence scores reflect evidence completeness, not proof of ground truth.",
        ]
        if incident.incident_type == Incident.IncidentType.FLOOD:
            safety_notes.append(
                "Avoid sending standard vehicles into fast-moving or unmeasured floodwater."
            )

        summary_parts = [
            f"[{urgency}] {incident.incident_type} incident (disposition: {disposition})."
        ]
        if top_team:
            summary_parts.append(
                f"Top available candidate: {top_team['team_code']} ({top_team['distance_km']} km)."
            )
        if conflicts:
            summary_parts.append(
                f"{len(conflicts)} unresolved conflict(s) flagged for human review."
            )

        contributing_agents = {
            name: {
                "status": out.status,
                "confidence": out.confidence,
                "evidence_count": len(out.evidence),
            }
            for name, out in agent_outputs.items()
        }

        rationale = " ".join(reconciliation["supporting_evidence"][:4]) or (
            "Consolidated from deterministic multi-agent analysis."
        )

        return AgentOutput(
            agent_name=self.name,
            status="SUCCESS",
            executed_at=timezone.now().isoformat(),
            confidence=reconciliation["reconciled_confidence"],
            findings={
                "assessment": " ".join(summary_parts),
                "suggested_urgency": urgency,
                "consolidated_priority_score": reconciliation["consolidated_priority_score"],
                "recommended_disposition": disposition,
                "recommendation_text": "; ".join(recommended_actions[:3]),
                "rationale": rationale,
                "recommended_actions": recommended_actions,
                "proposed_team": top_team,
                "safety_notes": safety_notes,
                "contributing_agents": contributing_agents,
                "unresolved_conflicts": conflicts,
                "human_approval_required": True,
            },
            evidence=[
                f"Synthesized outputs from {len(agent_outputs)} specialized agent(s) via ReconciliationEngine."
            ],
            missing_information=missing_info,
        )
