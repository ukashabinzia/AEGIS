from rest_framework import serializers
from incidents.models import (
    AIAnalysisRecord,
    Incident,
    IncidentReport,
    IncidentStatusHistory,
    RescueRecommendation,
    TeamAssignment,
)
from responders.services import INCIDENT_TO_TEAM_TYPES


class IncidentReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentReport
        fields = [
            "id",
            "reported_at",
            "reporter_identifier",
            "latitude",
            "longitude",
            "description",
            "reported_urgency",
            "source",
            "created_at",
        ]
        read_only_fields = fields


class IncidentStatusHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentStatusHistory
        fields = [
            "id",
            "previous_status",
            "new_status",
            "changed_by",
            "reason",
            "changed_at",
        ]
        read_only_fields = fields


class AIAnalysisRecordSerializer(serializers.ModelSerializer):
    incident_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = AIAnalysisRecord
        fields = [
            "id",
            "incident_id",
            "analysis_type",
            "agent_name",
            "model_name",
            "confidence_score",
            "summary_text",
            "structured_output",
            "is_demo_data",
            "created_at",
        ]
        read_only_fields = fields


class RescueRecommendationSerializer(serializers.ModelSerializer):
    recommended_team_code = serializers.CharField(
        source="recommended_team.team_code", read_only=True, default=None
    )
    recommended_team_name = serializers.CharField(
        source="recommended_team.name", read_only=True, default=None
    )

    class Meta:
        model = RescueRecommendation
        fields = [
            "id",
            "incident",
            "recommended_team",
            "recommended_team_code",
            "recommended_team_name",
            "recommendation_text",
            "priority",
            "rationale",
            "escalation_reason",
            "approval_status",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "is_demo_data",
            "created_at",
        ]
        read_only_fields = fields


class TeamAssignmentSerializer(serializers.ModelSerializer):
    team_code = serializers.CharField(source="team.team_code", read_only=True)
    team_name = serializers.CharField(source="team.name", read_only=True)
    team_type = serializers.CharField(source="team.team_type", read_only=True)
    team_latitude = serializers.FloatField(source="team.current_latitude", read_only=True)
    team_longitude = serializers.FloatField(source="team.current_longitude", read_only=True)
    station_id = serializers.UUIDField(source="team.station_id", read_only=True, default=None)
    station_name = serializers.SerializerMethodField()
    incident_type = serializers.CharField(source="incident.incident_type", read_only=True)

    def get_station_name(self, obj) -> str:
        if obj.team and obj.team.station:
            return obj.team.station.name
        return ""

    class Meta:
        model = TeamAssignment
        fields = [
            "id",
            "incident",
            "incident_type",
            "team",
            "team_code",
            "team_name",
            "team_type",
            "team_latitude",
            "team_longitude",
            "station_id",
            "station_name",
            "recommendation",
            "assigned_by",
            "is_auto_assigned",
            "is_simulation",
            "status",
            "notes",
            "assigned_at",
            "completed_at",
        ]
        read_only_fields = fields


class IncidentListSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(read_only=True)
    active_assignment = serializers.SerializerMethodField()
    active_assignments = serializers.SerializerMethodField()
    citizen_name = serializers.SerializerMethodField()
    citizen_username = serializers.CharField(
        source="created_by.username", read_only=True, default=""
    )
    created_by_id = serializers.IntegerField(read_only=True, default=None)
    recommended_team_categories = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = [
            "id",
            "incident_type",
            "description",
            "latitude",
            "longitude",
            "severity",
            "priority_score",
            "is_sos",
            "priority_decision_reason",
            "recommended_team_categories",
            "status",
            "is_active",
            "source",
            "reporter_identifier",
            "citizen_name",
            "citizen_username",
            "created_by_id",
            "report_count",
            "is_demo_data",
            "active_assignment",
            "active_assignments",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_recommended_team_categories(self, obj) -> list[str]:
        return sorted(INCIDENT_TO_TEAM_TYPES.get(obj.incident_type, set()))

    def get_citizen_name(self, obj) -> str:
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.username
        return obj.reporter_identifier or "Unauthenticated SOS"

    def get_active_assignment(self, obj):
        assignment = (
            obj.assignments.select_related("team", "team__station", "incident")
            .filter(status__in=TeamAssignment.ACTIVE_STATUSES)
            .first()
        )
        if not assignment:
            return None
        return TeamAssignmentSerializer(assignment).data

    def get_active_assignments(self, obj):
        qs = obj.assignments.select_related("team", "team__station", "incident").filter(
            status__in=TeamAssignment.ACTIVE_STATUSES
        )
        return TeamAssignmentSerializer(qs, many=True).data


class IncidentDetailSerializer(IncidentListSerializer):
    reports = IncidentReportSerializer(many=True, read_only=True)
    status_history = IncidentStatusHistorySerializer(many=True, read_only=True)
    ai_analyses = AIAnalysisRecordSerializer(many=True, read_only=True)
    recommendations = RescueRecommendationSerializer(many=True, read_only=True)
    assignments = TeamAssignmentSerializer(many=True, read_only=True)
    e2e_security = serializers.SerializerMethodField()

    class Meta(IncidentListSerializer.Meta):
        fields = IncidentListSerializer.Meta.fields + [
            "reports",
            "status_history",
            "ai_analyses",
            "recommendations",
            "assignments",
            "e2e_security",
        ]

    def get_e2e_security(self, obj):
        sync_rec = obj.sync_records.order_by("-received_at").first()
        if sync_rec is None:
            return None
        return {
            "protocol_version": sync_rec.protocol_version,
            "is_e2e_encrypted": sync_rec.is_e2e_encrypted,
            "signature_verified": sync_rec.signature_verified,
            "original_device_id": sync_rec.original_device_id or sync_rec.sender_device_id,
            "original_username": sync_rec.original_user.username if sync_rec.original_user else None,
            "relay_chain": sync_rec.relay_chain or [],
        }


class IncidentCreateSerializer(serializers.Serializer):
    incident_type = serializers.ChoiceField(choices=Incident.IncidentType.choices)
    description = serializers.CharField(min_length=3, max_length=2000)
    latitude = serializers.FloatField(min_value=-90.0, max_value=90.0)
    longitude = serializers.FloatField(min_value=-180.0, max_value=180.0)
    reported_urgency = serializers.ChoiceField(
        choices=Incident.Severity.choices, default=Incident.Severity.MEDIUM
    )
    source = serializers.ChoiceField(
        choices=Incident.Source.choices, default=Incident.Source.ONLINE
    )
    reporter_identifier = serializers.CharField(
        max_length=128, required=False, allow_blank=True, default=""
    )
    is_emergency_sos = serializers.BooleanField(required=False, default=False)
    reported_at = serializers.DateTimeField(required=False, allow_null=True)


class IncidentStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Incident.Status.choices)
    severity = serializers.ChoiceField(
        choices=Incident.Severity.choices, required=False, allow_null=True
    )
    reason = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )


class RecommendationApproveSerializer(serializers.Serializer):
    review_notes = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )
    assign_team = serializers.BooleanField(required=False, default=False)


class TeamAssignmentCreateSerializer(serializers.Serializer):
    incident_id = serializers.UUIDField()
    team_id = serializers.UUIDField()
    recommendation_id = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
