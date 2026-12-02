"""REST API views for /api/v1/ai/ endpoints (Automated 5-agent operational intelligence)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_intelligence.orchestrator import (
    AegisOrchestratorAgent,
    DETERMINISTIC_ENGINE_VERSION,
    ORCHESTRATOR_AGENT_NAME,
)
from core.auth import IsAegisAdmin
from incidents.models import AIAnalysisRecord, Incident, RescueRecommendation, TeamAssignment
from incidents.serializers import (
    AIAnalysisRecordSerializer,
    RescueRecommendationSerializer,
    TeamAssignmentSerializer,
)


class AIStatusView(APIView):
    """GET /api/v1/ai/status/ — reports deterministic multi-agent engine readiness."""

    def get(self, request):
        return Response(
            {
                "configured": True,
                "mode": "deterministic_multi_agent",
                "core_ready": True,
                "requires_external_llm_api": False,
                "automated_on_ingest": True,
                "model": DETERMINISTIC_ENGINE_VERSION,
                "orchestrator": ORCHESTRATOR_AGENT_NAME,
                "reconciliation_engine": "deterministic_reconciliation_engine",
                "agents": [
                    "disaster_monitoring_agent",
                    "incident_triage_agent",
                    "incident_verification_agent",
                    "resource_allocation_agent",
                    "coordination_agent",
                ],
            },
            status=status.HTTP_200_OK,
        )


class AIOperationalOverviewView(APIView):
    """GET /api/v1/ai/overview/ — Admin operational intelligence overview (no manual trigger needed)."""

    permission_classes = [IsAegisAdmin]

    def get(self, request):
        recent_analyses = list(
            AIAnalysisRecord.objects.select_related("incident").order_by("-created_at")[:15]
        )
        escalations = list(
            RescueRecommendation.objects.select_related("incident", "recommended_team")
            .filter(approval_status=RescueRecommendation.ApprovalStatus.PENDING_REVIEW)
            .order_by("-created_at")[:15]
        )
        auto_allocations = list(
            TeamAssignment.objects.select_related("incident", "team")
            .filter(is_auto_assigned=True)
            .order_by("-assigned_at")[:15]
        )

        failures = []
        for a in recent_analyses:
            outputs = (a.structured_output or {}).get("agent_outputs", {})
            for agent_name, out in outputs.items():
                if isinstance(out, dict) and out.get("status") == "FAILED":
                    failures.append(
                        {
                            "analysis_id": str(a.id),
                            "incident_id": str(a.incident_id) if a.incident_id else None,
                            "agent_name": agent_name,
                            "error": out.get("error"),
                            "created_at": a.created_at.isoformat(),
                        }
                    )

        return Response(
            {
                "engine_version": DETERMINISTIC_ENGINE_VERSION,
                "automated_on_ingest": True,
                "counts": {
                    "analyzed_records": AIAnalysisRecord.objects.count(),
                    "pending_escalations": len(escalations),
                    "auto_allocations": len(auto_allocations),
                    "agent_failures": len(failures),
                },
                "recent_analyses": AIAnalysisRecordSerializer(recent_analyses, many=True).data,
                "escalations": RescueRecommendationSerializer(escalations, many=True).data,
                "auto_allocations": TeamAssignmentSerializer(auto_allocations, many=True).data,
                "agent_failures": failures,
            },
            status=status.HTTP_200_OK,
        )


class IncidentAIAnalyzeView(APIView):
    """POST /api/v1/ai/incidents/{incident_id}/analyze/ — Admin re-evaluation endpoint."""

    permission_classes = [IsAegisAdmin]

    def post(self, request, incident_id):
        try:
            incident = Incident.objects.prefetch_related("reports").get(pk=incident_id)
        except Incident.DoesNotExist:
            return Response(
                {
                    "error": {
                        "code": "INCIDENT_NOT_FOUND",
                        "message": f"Incident '{incident_id}' does not exist.",
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        force_raw = (
            request.query_params.get("force")
            or (request.data.get("force") if isinstance(request.data, dict) else False)
        )
        force = str(force_raw).lower() in ("true", "1", "yes")

        orchestrator = AegisOrchestratorAgent()
        result = orchestrator.analyze_incident(incident, force=force)

        http_status = (
            status.HTTP_200_OK
            if result.deduplicated_event
            else status.HTTP_201_CREATED
        )

        return Response(
            {
                "incident_id": str(incident.id),
                "deterministic_severity": incident.severity,
                "deterministic_priority_score": incident.priority_score,
                "incident_status": incident.status,
                "deduplicated_event": result.deduplicated_event,
                "analysis_id": str(result.analysis_record.id),
                "recommendation_id": str(result.recommendation.id)
                if result.recommendation
                else None,
                "analysis": AIAnalysisRecordSerializer(result.analysis_record).data,
                "recommendation": RescueRecommendationSerializer(
                    result.recommendation
                ).data
                if result.recommendation
                else None,
                "reconciliation": result.reconciliation,
                "agent_execution_summary": {
                    name: {
                        "status": out.get("status"),
                        "confidence": out.get("confidence"),
                    }
                    for name, out in result.agent_outputs.items()
                },
            },
            status=http_status,
        )


class IncidentAIAnalysesListView(APIView):
    """GET /api/v1/ai/incidents/{incident_id}/analyses/ — Admin analysis history."""

    permission_classes = [IsAegisAdmin]

    def get(self, request, incident_id):
        if not Incident.objects.filter(pk=incident_id).exists():
            return Response(
                {
                    "error": {
                        "code": "INCIDENT_NOT_FOUND",
                        "message": f"Incident '{incident_id}' does not exist.",
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        analyses = AIAnalysisRecord.objects.filter(incident_id=incident_id).order_by(
            "-created_at"
        )
        return Response(
            {
                "incident_id": str(incident_id),
                "count": analyses.count(),
                "results": AIAnalysisRecordSerializer(analyses, many=True).data,
            },
            status=status.HTTP_200_OK,
        )
