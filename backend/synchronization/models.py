"""Offline message synchronization and idempotency ledger models."""

import uuid
from django.conf import settings
from django.db import models
from incidents.models import Incident, IncidentReport


class OfflineSyncRecord(models.Model):
    """Authoritative record of offline messages processed by the backend."""

    class MessageType(models.TextChoices):
        SOS_REPORT = "SOS_REPORT", "SOS Report"
        INCIDENT_REPORT = "INCIDENT_REPORT", "Ordinary Incident Report"
        STATUS_UPDATE = "STATUS_UPDATE", "Status Update"

    class ProcessingStatus(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        DUPLICATE = "DUPLICATE", "Duplicate Ignored"
        FAILED = "FAILED", "Failed Validation"

    class AcknowledgementStatus(models.TextChoices):
        ACKED = "ACKED", "Acknowledged"
        REJECTED = "REJECTED", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message_id = models.UUIDField(unique=True, db_index=True)
    protocol_version = models.CharField(max_length=32, blank=True, default="AEGIS-DTN-1.0")
    message_type = models.CharField(
        max_length=32, choices=MessageType.choices, default=MessageType.SOS_REPORT
    )
    sender_device_id = models.CharField(max_length=128, db_index=True)
    original_device_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    original_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="e2e_sync_records",
    )
    is_e2e_encrypted = models.BooleanField(default=False)
    signature_verified = models.BooleanField(default=False)
    relay_chain = models.JSONField(default=list, blank=True)
    payload = models.JSONField(default=dict)
    incident = models.ForeignKey(
        Incident,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sync_records",
    )
    incident_report = models.ForeignKey(
        IncidentReport,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sync_records",
    )
    processing_status = models.CharField(
        max_length=24, choices=ProcessingStatus.choices, db_index=True
    )
    acknowledgement_status = models.CharField(
        max_length=24, choices=AcknowledgementStatus.choices
    )
    acknowledgement_message = models.TextField(blank=True, default="")
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-received_at"]
        indexes = [
            models.Index(fields=["sender_device_id", "-received_at"]),
            models.Index(fields=["processing_status", "-received_at"]),
        ]

    def __str__(self) -> str:
        return f"Sync {self.message_id} [{self.processing_status}]"
