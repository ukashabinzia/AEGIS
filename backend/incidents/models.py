"""Incident management, status history, AI analysis, and recommendation models."""

import uuid
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from core.geo import LATITUDE_VALIDATORS, LONGITUDE_VALIDATORS
from responders.models import RescueTeam


class Incident(models.Model):
    """Deduplicated emergency event tracked by AEGIS."""

    class IncidentType(models.TextChoices):
        FLOOD = "FLOOD", "Flood"
        EARTHQUAKE = "EARTHQUAKE", "Earthquake"
        FIRE = "FIRE", "Fire"
        MEDICAL = "MEDICAL", "Medical Emergency"
        STRUCTURAL_COLLAPSE = "STRUCTURAL_COLLAPSE", "Structural Collapse"
        LANDSLIDE = "LANDSLIDE", "Landslide"
        OTHER = "OTHER", "Other"

    class Severity(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        REPORTED = "REPORTED", "Reported"
        VERIFIED = "VERIFIED", "Verified"
        DISPATCH_PENDING = "DISPATCH_PENDING", "Dispatch Pending"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"
        FALSE_ALARM = "FALSE_ALARM", "False Alarm"
        REJECTED = "REJECTED", "Rejected"

    class Source(models.TextChoices):
        ONLINE = "ONLINE", "Online Direct"
        OFFLINE = "OFFLINE", "Offline Synced"

    ACTIVE_STATUSES = {
        Status.REPORTED,
        Status.VERIFIED,
        Status.DISPATCH_PENDING,
        Status.IN_PROGRESS,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident_type = models.CharField(
        max_length=32, choices=IncidentType.choices, db_index=True
    )
    description = models.TextField()
    latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    severity = models.CharField(
        max_length=16, choices=Severity.choices, default=Severity.MEDIUM, db_index=True
    )
    priority_score = models.PositiveSmallIntegerField(
        default=50, validators=[MaxValueValidator(100)], db_index=True
    )
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.REPORTED, db_index=True
    )
    source = models.CharField(
        max_length=16, choices=Source.choices, default=Source.ONLINE
    )
    reporter_identifier = models.CharField(max_length=128, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_incidents",
    )
    report_count = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    is_sos = models.BooleanField(default=False, db_index=True)
    priority_decision_reason = models.TextField(blank=True, default="")
    is_demo_data = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_sos", "-priority_score", "-created_at"]
        indexes = [
            models.Index(fields=["status", "-priority_score"]),
            models.Index(fields=["is_sos", "status", "-priority_score"]),
            models.Index(fields=["incident_type", "status"]),
            models.Index(fields=["latitude", "longitude"]),
        ]

    @property
    def is_active(self) -> bool:
        return self.status in self.ACTIVE_STATUSES

    def __str__(self) -> str:
        return f"{self.incident_type} [{self.severity}/{self.priority_score}] ({self.status})"


class IncidentReport(models.Model):
    """Individual citizen or responder report linked to a deduplicated Incident."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="reports"
    )
    reported_at = models.DateTimeField(db_index=True)
    reporter_identifier = models.CharField(max_length=128, blank=True, default="")
    latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    description = models.TextField()
    reported_urgency = models.CharField(
        max_length=16, choices=Incident.Severity.choices, default=Incident.Severity.MEDIUM
    )
    source = models.CharField(
        max_length=16, choices=Incident.Source.choices, default=Incident.Source.ONLINE
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reported_at"]
        indexes = [models.Index(fields=["incident", "-reported_at"])]

    def __str__(self) -> str:
        return f"Report {self.id} -> Incident {self.incident_id}"


class IncidentStatusHistory(models.Model):
    """Immutable audit log of status changes on an incident."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="status_history"
    )
    previous_status = models.CharField(
        max_length=24, choices=Incident.Status.choices, null=True, blank=True
    )
    new_status = models.CharField(max_length=24, choices=Incident.Status.choices)
    changed_by = models.CharField(max_length=128, default="system")
    reason = models.TextField(blank=True, default="")
    changed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-changed_at"]
        indexes = [models.Index(fields=["incident", "-changed_at"])]

    def __str__(self) -> str:
        return f"{self.incident_id}: {self.previous_status} -> {self.new_status}"


class AIAnalysisRecord(models.Model):
    """Advisory AI analysis stored separately from confirmed incident data."""

    class AnalysisType(models.TextChoices):
        INCIDENT_TRIAGE = "INCIDENT_TRIAGE", "Incident Triage"
        RISK_ASSESSMENT = "RISK_ASSESSMENT", "Risk Assessment"
        DISPATCH_ADVISORY = "DISPATCH_ADVISORY", "Dispatch Advisory"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident,
        on_delete=models.CASCADE,
        related_name="ai_analyses",
        null=True,
        blank=True,
    )
    analysis_type = models.CharField(
        max_length=32, choices=AnalysisType.choices, default=AnalysisType.INCIDENT_TRIAGE
    )
    agent_name = models.CharField(max_length=64)
    model_name = models.CharField(max_length=128, blank=True, default="")
    confidence_score = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    summary_text = models.TextField()
    structured_output = models.JSONField(default=dict, blank=True)
    is_demo_data = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.analysis_type} by {self.agent_name}"


class RescueRecommendation(models.Model):
    """Advisory rescue recommendation requiring explicit human approval (no auto-dispatch)."""

    class ApprovalStatus(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="recommendations"
    )
    recommended_team = models.ForeignKey(
        RescueTeam,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recommendations",
    )
    ai_analysis = models.ForeignKey(
        AIAnalysisRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recommendations",
    )
    recommendation_text = models.TextField()
    priority = models.CharField(
        max_length=16, choices=Incident.Severity.choices, default=Incident.Severity.HIGH
    )
    rationale = models.TextField()
    approval_status = models.CharField(
        max_length=24,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING_REVIEW,
        db_index=True,
    )
    reviewed_by = models.CharField(max_length=128, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default="")
    escalation_reason = models.TextField(blank=True, default="")
    is_demo_data = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["approval_status", "-created_at"])]

    def __str__(self) -> str:
        return f"Recommendation {self.id} [{self.approval_status}]"


class TeamAssignment(models.Model):
    """Tracks active and completed rescue-team assignments for operational map & lifecycle."""

    class AssignmentStatus(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Assigned"
        EN_ROUTE = "EN_ROUTE", "En Route"
        ON_SCENE = "ON_SCENE", "On Scene"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    ACTIVE_STATUSES = {
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.EN_ROUTE,
        AssignmentStatus.ON_SCENE,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="assignments"
    )
    team = models.ForeignKey(
        RescueTeam, on_delete=models.CASCADE, related_name="assignments"
    )
    recommendation = models.ForeignKey(
        RescueRecommendation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignments",
    )
    assigned_by = models.CharField(max_length=128)
    is_auto_assigned = models.BooleanField(default=False)
    is_simulation = models.BooleanField(default=False)
    status = models.CharField(
        max_length=24,
        choices=AssignmentStatus.choices,
        default=AssignmentStatus.EN_ROUTE,
        db_index=True,
    )
    notes = models.TextField(blank=True, default="")
    assigned_at = models.DateTimeField(auto_now_add=True, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-assigned_at"]
        indexes = [models.Index(fields=["status", "-assigned_at"])]

    def __str__(self) -> str:
        return f"{self.team.team_code} -> {self.incident_id} ({self.status})"
