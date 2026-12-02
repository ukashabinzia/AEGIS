"""Transactional offline batch synchronization and idempotency service."""

import uuid
from django.db import transaction
from django.utils import timezone
from incidents.models import Incident
from incidents.services.deduplication import ingest_incident_report
from synchronization.models import OfflineSyncRecord
from synchronization.serializers import (
    OfflineMessageEnvelopeSerializer,
    OfflineSosPayloadSerializer,
)


def _record_failed_attempt(
    raw_message: dict,
    message_id_uuid: uuid.UUID | None,
    errors: dict,
    summary_msg: str,
) -> dict:
    """Persist a failed sync record if message_id is a valid UUID, enabling safe retry."""
    if message_id_uuid is not None:
        OfflineSyncRecord.objects.update_or_create(
            message_id=message_id_uuid,
            defaults={
                "message_type": str(
                    raw_message.get("message_type", OfflineSyncRecord.MessageType.SOS_REPORT)
                )[:32],
                "sender_device_id": str(raw_message.get("sender_device_id", "unknown"))[:128],
                "payload": raw_message.get("payload")
                if isinstance(raw_message.get("payload"), dict)
                else {},
                "processing_status": OfflineSyncRecord.ProcessingStatus.FAILED,
                "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.REJECTED,
                "acknowledgement_message": summary_msg,
            },
        )
    return {
        "message_id": str(raw_message.get("message_id", "")),
        "processing_status": OfflineSyncRecord.ProcessingStatus.FAILED,
        "acknowledged": False,
        "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.REJECTED,
        "incident_id": None,
        "duplicate_clustered": False,
        "errors": errors,
    }


def process_single_offline_message(raw_message: dict, authenticated_user=None) -> dict:
    """Validate and process one offline envelope idempotently inside its own transaction."""
    parsed_uuid: uuid.UUID | None = None
    raw_id = raw_message.get("message_id")
    if raw_id:
        try:
            parsed_uuid = uuid.UUID(str(raw_id))
        except (ValueError, TypeError):
            parsed_uuid = None

    envelope_serializer = OfflineMessageEnvelopeSerializer(data=raw_message)
    if not envelope_serializer.is_valid():
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=parsed_uuid,
            errors=envelope_serializer.errors,
            summary_msg="Invalid offline message envelope.",
        )

    envelope = envelope_serializer.validated_data
    msg_id = envelope["message_id"]
    msg_type = envelope["message_type"]
    sender_device_id = envelope["sender_device_id"]
    payload = envelope["payload"]

    with transaction.atomic():
        existing = OfflineSyncRecord.objects.select_for_update().filter(
            message_id=msg_id
        ).first()

        # Idempotency: already-accepted message is acknowledged without creating duplicates
        if (
            existing is not None
            and existing.processing_status == OfflineSyncRecord.ProcessingStatus.ACCEPTED
        ):
            return {
                "message_id": str(msg_id),
                "processing_status": OfflineSyncRecord.ProcessingStatus.DUPLICATE,
                "acknowledged": True,
                "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.ACKED,
                "incident_id": str(existing.incident_id) if existing.incident_id else None,
                "duplicate_clustered": False,
                "errors": None,
            }

        if msg_type != OfflineSyncRecord.MessageType.SOS_REPORT:
            return _record_failed_attempt(
                raw_message=raw_message,
                message_id_uuid=msg_id,
                errors={"message_type": ["Only SOS_REPORT is supported in this prototype."]},
                summary_msg="Unsupported offline message type.",
            )

        payload_serializer = OfflineSosPayloadSerializer(data=payload)
        if not payload_serializer.is_valid():
            return _record_failed_attempt(
                raw_message=raw_message,
                message_id_uuid=msg_id,
                errors={"payload": payload_serializer.errors},
                summary_msg="Invalid SOS report payload.",
            )

        valid_payload = payload_serializer.validated_data
        # Bind citizen identity authoritatively from the authenticated user when available
        # (if relayed by a gateway on behalf of an offline peer, preserve origin identifier alongside gateway user).
        raw_reporter = (valid_payload.get("reporter_identifier") or "").strip()
        if authenticated_user is not None:
            auth_display = authenticated_user.get_full_name() or authenticated_user.username
            if not raw_reporter or raw_reporter == sender_device_id:
                resolved_reporter = f"{auth_display} ({authenticated_user.username})"
            else:
                resolved_reporter = f"{raw_reporter} [via {authenticated_user.username}]"
        else:
            resolved_reporter = raw_reporter or sender_device_id

        ingestion = ingest_incident_report(
            incident_type=valid_payload["incident_type"],
            description=valid_payload["description"],
            latitude=valid_payload["latitude"],
            longitude=valid_payload["longitude"],
            reported_urgency=valid_payload["reported_urgency"],
            source=Incident.Source.OFFLINE,
            reporter_identifier=resolved_reporter[:128],
            created_by=authenticated_user,
            reported_at=valid_payload.get("reported_at"),
        )

        # Create or update (supports retrying a previously FAILED message_id safely)
        OfflineSyncRecord.objects.update_or_create(
            message_id=msg_id,
            defaults={
                "message_type": msg_type,
                "sender_device_id": sender_device_id,
                "payload": payload,
                "incident": ingestion.incident,
                "incident_report": ingestion.report,
                "processing_status": OfflineSyncRecord.ProcessingStatus.ACCEPTED,
                "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.ACKED,
                "acknowledgement_message": "Processed and linked to incident.",
            },
        )

        return {
            "message_id": str(msg_id),
            "processing_status": OfflineSyncRecord.ProcessingStatus.ACCEPTED,
            "acknowledged": True,
            "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.ACKED,
            "incident_id": str(ingestion.incident.id),
            "duplicate_clustered": ingestion.is_duplicate_clustered,
            "errors": None,
        }


def process_sync_batch(raw_messages: list[dict], authenticated_user=None) -> dict:
    """Process a batch of offline messages and return per-message results and counts."""
    results = [
        process_single_offline_message(msg, authenticated_user=authenticated_user)
        for msg in raw_messages
    ]
    accepted = sum(
        1
        for r in results
        if r["processing_status"] == OfflineSyncRecord.ProcessingStatus.ACCEPTED
    )
    duplicates = sum(
        1
        for r in results
        if r["processing_status"] == OfflineSyncRecord.ProcessingStatus.DUPLICATE
    )
    failed = sum(
        1
        for r in results
        if r["processing_status"] == OfflineSyncRecord.ProcessingStatus.FAILED
    )
    return {
        "server_time_utc": timezone.now().isoformat(),
        "summary": {
            "total": len(results),
            "accepted": accepted,
            "duplicates": duplicates,
            "failed": failed,
        },
        "results": results,
    }
