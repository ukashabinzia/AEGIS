from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from core.auth import ADMIN_GROUP, IsAegisAdmin, get_user_role
from incidents.models import (
    Incident,
    IncidentStatusHistory,
    RescueRecommendation,
    TeamAssignment,
)
from incidents.serializers import (
    IncidentCreateSerializer,
    IncidentDetailSerializer,
    IncidentListSerializer,
    IncidentStatusUpdateSerializer,
    RecommendationApproveSerializer,
    RescueRecommendationSerializer,
    TeamAssignmentCreateSerializer,
    TeamAssignmentSerializer,
)
from incidents.services.deduplication import ingest_incident_report
from incidents.services.prioritization import calculate_incident_priority
from responders.models import RescueTeam


class IncidentListCreateView(generics.ListCreateAPIView):
    """GET /api/v1/incidents/ (RBAC + citizen ownership filtered) and POST /api/v1/incidents/."""

    serializer_class = IncidentListSerializer

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            raise PermissionDenied(
                "Authentication is required to view incident records."
            )

        role = get_user_role(user)
        queryset = Incident.objects.prefetch_related("assignments__team").all()

        # Backend-enforced citizen ownership isolation
        if role != ADMIN_GROUP:
            queryset = queryset.filter(
                Q(created_by=user) | Q(reporter_identifier=user.username)
            )

        status_param = self.request.query_params.get("status")
        severity_param = self.request.query_params.get("severity")
        type_param = self.request.query_params.get("incident_type")
        is_active_param = self.request.query_params.get("is_active")

        if status_param:
            queryset = queryset.filter(status=status_param.upper())
        if severity_param:
            queryset = queryset.filter(severity=severity_param.upper())
        if type_param:
            queryset = queryset.filter(incident_type=type_param.upper())
        if is_active_param is not None:
            if is_active_param.lower() in ("true", "1", "yes"):
                queryset = queryset.filter(status__in=Incident.ACTIVE_STATUSES)
            elif is_active_param.lower() in ("false", "0", "no"):
                queryset = queryset.exclude(status__in=Incident.ACTIVE_STATUSES)
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = IncidentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = request.user if (request.user and request.user.is_authenticated) else None
        is_emergency_sos = bool(data.get("is_emergency_sos")) or (
            data["reported_urgency"] == Incident.Severity.CRITICAL
        )

        # Allow emergency SOS fallback without login so life-safety SOS is never blocked
        if user is None and not is_emergency_sos:
            return Response(
                {
                    "detail": (
                        "Please sign in to submit a standard incident report. "
                        "Critical Emergency SOS alerts remain available without login."
                    )
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        reporter_id = (
            user.username
            if user is not None
            else (data.get("reporter_identifier") or "emergency-sos-guest")
        )

        result = ingest_incident_report(
            incident_type=data["incident_type"],
            description=data["description"],
            latitude=data["latitude"],
            longitude=data["longitude"],
            reported_urgency=data["reported_urgency"],
            source=data["source"],
            reporter_identifier=reporter_id,
            created_by=user,
            reported_at=data.get("reported_at"),
            is_sos=is_emergency_sos,
        )

        detail_data = IncidentDetailSerializer(result.incident).data
        detail_data["duplicate_clustered"] = result.is_duplicate_clustered
        detail_data["matched_distance_meters"] = result.matched_distance_meters
        detail_data["created_report_id"] = str(result.report.id)

        http_status = (
            status.HTTP_200_OK
            if result.is_duplicate_clustered
            else status.HTTP_201_CREATED
        )
        return Response(detail_data, status=http_status)


class IncidentDetailView(generics.RetrieveAPIView):
    """GET /api/v1/incidents/{id}/ (enforces admin or citizen ownership)."""

    serializer_class = IncidentDetailSerializer

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            raise PermissionDenied("Authentication is required to view incident details.")
        qs = Incident.objects.prefetch_related(
            "reports",
            "status_history",
            "ai_analyses",
            "recommendations__recommended_team",
            "assignments__team",
        )
        if get_user_role(user) != ADMIN_GROUP:
            qs = qs.filter(Q(created_by=user) | Q(reporter_identifier=user.username))
        return qs


class IncidentStatusUpdateView(APIView):
    """PATCH /api/v1/incidents/{id}/status/ — Admin only, identity from authenticated user."""

    permission_classes = [IsAegisAdmin]

    @transaction.atomic
    def patch(self, request, pk):
        incident = get_object_or_404(Incident, pk=pk)
        serializer = IncidentStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data["status"]
        override_severity = serializer.validated_data.get("severity")
        changed_by = request.user.username
        reason = serializer.validated_data.get("reason", "").strip()

        if override_severity and override_severity != incident.severity and not reason:
            return Response(
                {"detail": "A written reason is required to override incident severity/priority."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        previous_status = incident.status
        previous_severity = incident.severity
        incident.status = new_status

        if override_severity and override_severity != previous_severity:
            incident.severity = override_severity
            severity_score_map = {
                Incident.Severity.CRITICAL: 95,
                Incident.Severity.HIGH: 75,
                Incident.Severity.MEDIUM: 50,
                Incident.Severity.LOW: 25,
            }
            incident.priority_score = severity_score_map.get(override_severity, incident.priority_score)
            incident.priority_decision_reason = (
                f"Admin override by {changed_by}: {previous_severity} -> {override_severity}. Reason: {reason}"
            )
            audit_reason = f"[Severity {previous_severity} -> {override_severity}] {reason}"
        else:
            priority = calculate_incident_priority(
                incident_type=incident.incident_type,
                reported_urgency=incident.severity,
                report_count=incident.report_count,
                is_active=incident.is_active,
                is_sos=incident.is_sos,
            )
            incident.severity = priority.severity
            incident.priority_score = priority.score
            incident.priority_decision_reason = priority.decision_reason
            audit_reason = reason

        incident.save(
            update_fields=[
                "status",
                "severity",
                "priority_score",
                "priority_decision_reason",
                "updated_at",
            ]
        )

        IncidentStatusHistory.objects.create(
            incident=incident,
            previous_status=previous_status,
            new_status=new_status,
            changed_by=changed_by,
            reason=audit_reason,
        )

        return Response(IncidentDetailSerializer(incident).data, status=status.HTTP_200_OK)


class RecommendationListView(generics.ListAPIView):
    """GET /api/v1/recommendations/ — Admin only."""

    permission_classes = [IsAegisAdmin]
    serializer_class = RescueRecommendationSerializer

    def get_queryset(self):
        queryset = RescueRecommendation.objects.select_related(
            "incident", "recommended_team"
        ).all()
        approval_status = self.request.query_params.get(
            "approval_status", RescueRecommendation.ApprovalStatus.PENDING_REVIEW
        )
        if approval_status.upper() != "ALL":
            queryset = queryset.filter(approval_status=approval_status.upper())
        return queryset


class RecommendationApproveView(APIView):
    """POST /api/v1/recommendations/{id}/approve/ — Admin only; identity from authenticated user."""

    permission_classes = [IsAegisAdmin]

    @transaction.atomic
    def post(self, request, pk):
        recommendation = get_object_or_404(
            RescueRecommendation.objects.select_related("incident", "recommended_team"),
            pk=pk,
        )
        if recommendation.approval_status == RescueRecommendation.ApprovalStatus.APPROVED:
            return Response(
                {
                    "detail": "Recommendation has already been approved.",
                    "recommendation": RescueRecommendationSerializer(recommendation).data,
                },
                status=status.HTTP_200_OK,
            )

        serializer = RecommendationApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        recommendation.approval_status = RescueRecommendation.ApprovalStatus.APPROVED
        recommendation.reviewed_by = request.user.username
        recommendation.review_notes = serializer.validated_data.get("review_notes", "")
        recommendation.reviewed_at = timezone.now()
        recommendation.save(
            update_fields=[
                "approval_status",
                "reviewed_by",
                "review_notes",
                "reviewed_at",
            ]
        )

        assignment_data = None
        if (
            serializer.validated_data.get("assign_team")
            and recommendation.recommended_team is not None
            and recommendation.recommended_team.availability_status
            == RescueTeam.AvailabilityStatus.AVAILABLE
        ):
            team = recommendation.recommended_team
            incident = recommendation.incident
            assignment = TeamAssignment.objects.create(
                incident=incident,
                team=team,
                recommendation=recommendation,
                assigned_by=request.user.username,
                is_auto_assigned=False,
                is_simulation=team.is_demo_data or incident.is_demo_data,
                status=TeamAssignment.AssignmentStatus.EN_ROUTE,
                notes=recommendation.review_notes,
            )
            team.availability_status = RescueTeam.AvailabilityStatus.ASSIGNED
            team.save(update_fields=["availability_status", "updated_at"])

            prev_status = incident.status
            incident.status = Incident.Status.IN_PROGRESS
            incident.save(update_fields=["status", "updated_at"])
            IncidentStatusHistory.objects.create(
                incident=incident,
                previous_status=prev_status,
                new_status=Incident.Status.IN_PROGRESS,
                changed_by=request.user.username,
                reason=f"Assigned team {team.team_code} upon recommendation approval.",
            )
            assignment_data = TeamAssignmentSerializer(assignment).data

        return Response(
            {
                "detail": (
                    "Recommendation approved and team assigned."
                    if assignment_data
                    else "Human approval recorded. Actual team dispatch remains a separate operational step."
                ),
                "recommendation": RescueRecommendationSerializer(recommendation).data,
                "assignment": assignment_data,
            },
            status=status.HTTP_200_OK,
        )


class RecommendationRejectView(APIView):
    """POST /api/v1/recommendations/{id}/reject/ — Admin only; records audit history."""

    permission_classes = [IsAegisAdmin]

    @transaction.atomic
    def post(self, request, pk):
        recommendation = get_object_or_404(
            RescueRecommendation.objects.select_related("incident", "recommended_team"),
            pk=pk,
        )
        if recommendation.approval_status == RescueRecommendation.ApprovalStatus.REJECTED:
            return Response(
                {
                    "detail": "Recommendation has already been rejected.",
                    "recommendation": RescueRecommendationSerializer(recommendation).data,
                },
                status=status.HTTP_200_OK,
            )
        review_notes = str(request.data.get("review_notes", "")).strip()[:1000]
        reject_incident = bool(request.data.get("reject_incident", True))
        recommendation.approval_status = RescueRecommendation.ApprovalStatus.REJECTED
        recommendation.reviewed_by = request.user.username
        recommendation.review_notes = review_notes or "Rejected by administrator."
        recommendation.reviewed_at = timezone.now()
        recommendation.save(
            update_fields=["approval_status", "reviewed_by", "review_notes", "reviewed_at"]
        )

        incident = recommendation.incident
        prev_status = incident.status
        if reject_incident and incident.is_active:
            incident.status = Incident.Status.REJECTED
            incident.save(update_fields=["status", "updated_at"])

        IncidentStatusHistory.objects.create(
            incident=incident,
            previous_status=prev_status,
            new_status=incident.status,
            changed_by=request.user.username,
            reason=f"Rejected by {request.user.username}: {recommendation.review_notes}",
        )
        return Response(
            {
                "detail": "Incident recommendation rejected and removed from active operational queue.",
                "recommendation": RescueRecommendationSerializer(recommendation).data,
                "incident_status": incident.status,
            },
            status=status.HTTP_200_OK,
        )


class TeamAssignmentListCreateView(APIView):
    """GET/POST /api/v1/assignments/ — Admin operational team assignment lifecycle."""

    permission_classes = [IsAegisAdmin]

    def get(self, request):
        assignments = TeamAssignment.objects.select_related("incident", "team").all()[:50]
        return Response(
            {
                "count": len(assignments),
                "results": TeamAssignmentSerializer(assignments, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request):
        serializer = TeamAssignmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        incident = get_object_or_404(Incident, pk=data["incident_id"])
        # Lock ONLY the RescueTeam row (`of=("self",)`): PostgreSQL forbids `FOR UPDATE`
        # on the nullable side of a LEFT OUTER JOIN (`select_related("station")`).
        team = get_object_or_404(
            RescueTeam.objects.select_for_update(of=("self",)).select_related("station"),
            pk=data["team_id"],
        )
        if team.station is not None and not team.station.is_active:
            return Response(
                {
                    "detail": (
                        f"Station '{team.station.name}' is INACTIVE. "
                        f"Team {team.team_code} cannot be deployed from an inactive station."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if team.availability_status != RescueTeam.AvailabilityStatus.AVAILABLE:
            return Response(
                {
                    "detail": (
                        f"Team {team.team_code} is currently {team.availability_status} "
                        "and cannot be assigned until it becomes AVAILABLE."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if TeamAssignment.objects.filter(
            incident=incident,
            team=team,
            status__in=TeamAssignment.ACTIVE_STATUSES,
        ).exists():
            return Response(
                {"detail": f"Team {team.team_code} is already actively deployed to this incident."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        rec = None
        if data.get("recommendation_id"):
            rec = RescueRecommendation.objects.filter(pk=data["recommendation_id"]).first()

        assignment = TeamAssignment.objects.create(
            incident=incident,
            team=team,
            recommendation=rec,
            assigned_by=request.user.username,
            is_auto_assigned=False,
            is_simulation=team.is_demo_data or incident.is_demo_data,
            status=TeamAssignment.AssignmentStatus.EN_ROUTE,
            notes=data.get("notes", ""),
        )
        team.availability_status = RescueTeam.AvailabilityStatus.ASSIGNED
        team.save(update_fields=["availability_status", "updated_at"])

        prev_status = incident.status
        incident.status = Incident.Status.IN_PROGRESS
        incident.save(update_fields=["status", "updated_at"])
        IncidentStatusHistory.objects.create(
            incident=incident,
            previous_status=prev_status,
            new_status=Incident.Status.IN_PROGRESS,
            changed_by=request.user.username,
            reason=f"Assigned team {team.team_code} by {request.user.username}.",
        )

        return Response(
            TeamAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


class TeamAssignmentCompleteView(APIView):
    """POST /api/v1/assignments/{id}/complete/ — Marks incident resolved & releases team."""

    permission_classes = [IsAegisAdmin]

    @transaction.atomic
    def post(self, request, pk):
        assignment = get_object_or_404(
            TeamAssignment.objects.select_related("incident", "team"),
            pk=pk,
        )
        if assignment.status == TeamAssignment.AssignmentStatus.COMPLETED:
            return Response(
                {
                    "detail": "Assignment is already completed.",
                    "assignment": TeamAssignmentSerializer(assignment).data,
                },
                status=status.HTTP_200_OK,
            )

        notes = str(request.data.get("notes", "")).strip()
        assignment.status = TeamAssignment.AssignmentStatus.COMPLETED
        assignment.completed_at = timezone.now()
        if notes:
            assignment.notes = notes
        assignment.save(update_fields=["status", "completed_at", "notes"])

        # Release ONLY this team back to AVAILABLE; resolve incident if no other active teams remain
        team = assignment.team
        team.availability_status = RescueTeam.AvailabilityStatus.AVAILABLE
        team.save(update_fields=["availability_status", "updated_at"])

        incident = assignment.incident
        remaining_active = TeamAssignment.objects.filter(
            incident=incident,
            status__in=TeamAssignment.ACTIVE_STATUSES,
        ).exclude(pk=assignment.pk).count()

        prev_status = incident.status
        if remaining_active == 0:
            incident.status = Incident.Status.RESOLVED
            priority = calculate_incident_priority(
                incident_type=incident.incident_type,
                reported_urgency=incident.severity,
                report_count=incident.report_count,
                is_active=False,
            )
            incident.severity = priority.severity
            incident.priority_score = priority.score
            incident.save(update_fields=["status", "severity", "priority_score", "updated_at"])

            IncidentStatusHistory.objects.create(
                incident=incident,
                previous_status=prev_status,
                new_status=Incident.Status.RESOLVED,
                changed_by=request.user.username,
                reason=notes or f"Assignment completed by {team.team_code}; team returned to AVAILABLE.",
            )
            detail_msg = f"Assignment completed. Incident resolved and {team.team_code} is now AVAILABLE."
        else:
            IncidentStatusHistory.objects.create(
                incident=incident,
                previous_status=prev_status,
                new_status=prev_status,
                changed_by=request.user.username,
                reason=notes or f"Released {team.team_code} back to AVAILABLE ({remaining_active} other team(s) still deployed).",
            )
            detail_msg = (
                f"Released {team.team_code} back to AVAILABLE. "
                f"{remaining_active} other team(s) remain deployed on this incident."
            )

        return Response(
            {
                "detail": detail_msg,
                "assignment": TeamAssignmentSerializer(assignment).data,
            },
            status=status.HTTP_200_OK,
        )
