"""D. Resource Allocation Agent — constraint filtering and greedy ranking (no auto-dispatch)."""

from typing import Any
from django.utils import timezone
from ai_intelligence.agents.base import AgentOutput, BaseAgent
from incidents.models import Incident
from responders.services import find_available_team_candidates


class ResourceAllocationAgent(BaseAgent):
    """Finds and ranks available rescue teams using Haversine distance & constraint filtering."""

    name = "resource_allocation_agent"

    def execute(self, context: dict[str, Any]) -> AgentOutput:
        incident: Incident = context["incident"]
        candidates = find_available_team_candidates(
            latitude=incident.latitude,
            longitude=incident.longitude,
            incident_type=incident.incident_type,
            limit=5,
        )

        ranked_teams: list[dict[str, Any]] = []
        evidence: list[str] = []
        missing_info: list[str] = []

        for idx, cand in enumerate(candidates, start=1):
            team = cand.team
            attached_resources = list(team.resources.all())
            resource_count = sum(r.quantity for r in attached_resources)

            # Greedy composite utility score (0..100): capability + proximity + equipment readiness
            capability_pts = 50.0 if cand.capability_match else 20.0
            proximity_pts = max(0.0, 35.0 - min(35.0, cand.distance_km * 2.5))
            readiness_pts = min(15.0, team.personnel_count * 1.5 + resource_count * 0.5)
            rank_score = round(min(100.0, capability_pts + proximity_pts + readiness_pts), 1)

            ranked_teams.append(
                {
                    "rank": idx,
                    "team_id": str(team.id),
                    "team_code": team.team_code,
                    "name": team.name,
                    "team_type": team.team_type,
                    "availability_status": team.availability_status,
                    "distance_km": cand.distance_km,
                    "estimated_eta_minutes": cand.estimated_eta_minutes,
                    "capability_match": cand.capability_match,
                    "personnel_count": team.personnel_count,
                    "resource_units": resource_count,
                    "greedy_rank_score": rank_score,
                }
            )

        # Re-sort by greedy_rank_score descending and renumber ranks cleanly
        ranked_teams.sort(key=lambda t: (-t["greedy_rank_score"], t["distance_km"]))
        for idx, item in enumerate(ranked_teams, start=1):
            item["rank"] = idx

        matched_available = [t for t in ranked_teams if t["capability_match"]]

        if ranked_teams:
            top = ranked_teams[0]
            evidence.append(
                f"Identified {len(ranked_teams)} AVAILABLE rescue team(s) ({len(matched_available)} capability-matched). "
                f"Top candidate: {top['team_code']} ({top['team_type']}, {top['distance_km']}km, ETA ~{top['estimated_eta_minutes']}min)."
            )
        else:
            missing_info.append(
                "No rescue teams currently have availability_status=AVAILABLE."
            )
            evidence.append("Zero AVAILABLE rescue teams found for constraint-based allocation.")

        if ranked_teams and not matched_available:
            missing_info.append(
                f"No AVAILABLE team directly matches preferred capability for {incident.incident_type}."
            )

        confidence = 0.85 if matched_available else (0.55 if ranked_teams else 0.4)

        return AgentOutput(
            agent_name=self.name,
            status="SUCCESS" if ranked_teams else "DEGRADED",
            executed_at=timezone.now().isoformat(),
            confidence=confidence,
            findings={
                "available_team_count": len(ranked_teams),
                "capability_matched_count": len(matched_available),
                "ranked_candidates": ranked_teams,
                "recommended_team_id": ranked_teams[0]["team_id"] if ranked_teams else None,
                "auto_dispatched": False,
            },
            evidence=evidence,
            missing_information=missing_info,
        )
