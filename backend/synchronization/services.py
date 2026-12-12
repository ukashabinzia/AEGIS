"""Transactional offline batch synchronization, E2E decryption, and idempotency service."""

import json
import uuid
from cryptography.exceptions import InvalidTag
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.e2e_crypto import (
    BackendCryptoConfigError,
    E2E_PROTOCOL_VERSION,
    aes_256_gcm_decrypt,
    build_canonical_citizen_envelope,
    build_canonical_relay_hop,
    rsa_oaep_decrypt_aes_key,
    sha256_hex,
    verify_ecdsa_p256_signature,
)
from core.models import RegisteredDevice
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
    """Persist a failed sync record if message_id is a valid UUID, enabling safe audit/retry."""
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


def _verify_relay_chain(message_id: str, relay_hops: list[dict]) -> list[dict]:
    """Verify optional per-hop relay ECDSA signatures without altering the original envelope."""
    verified_hops: list[dict] = []
    for hop in relay_hops:
        relay_dev_id = hop["relay_device_id"]
        sig = (hop.get("relay_signature_ecdsa") or "").strip()
        hop_sig_ok = False
        relay_username = None
        relay_dev = RegisteredDevice.objects.select_related("user").filter(
            device_id=relay_dev_id, is_active=True
        ).first()
        if relay_dev is not None:
            relay_username = relay_dev.user.username
            if sig:
                canonical_hop = build_canonical_relay_hop(
                    message_id=message_id,
                    relay_device_id=relay_dev_id,
                    previous_hop=hop.get("previous_hop", ""),
                    hop_number=hop["hop_number"],
                    received_at=hop["received_at"],
                    forwarded_at=hop["forwarded_at"],
                )
                hop_sig_ok = verify_ecdsa_p256_signature(
                    canonical_hop, sig, relay_dev.public_key_spki_b64
                )
        verified_hops.append(
            {
                "relay_device_id": relay_dev_id,
                "relay_username": relay_username,
                "previous_hop": hop.get("previous_hop", ""),
                "hop_number": hop["hop_number"],
                "received_at": hop["received_at"],
                "forwarded_at": hop["forwarded_at"],
                "relay_signature_verified": hop_sig_ok,
            }
        )
    return verified_hops


def _process_e2e_encrypted_message(
    *,
    raw_message: dict,
    msg_id: uuid.UUID,
    sender_device_id: str,
    e2e: dict,
) -> dict:
    """Decrypt RSA-3072+AES-256-GCM payload and cryptographically verify original citizen sender."""
    if str(e2e["message_id"]) != str(msg_id):
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Envelope message_id mismatch."]},
            summary_msg="Message ID mismatch between outer and signed E2E envelope.",
        )

    # 1. Expiry check (fail-closed)
    if e2e["expires_at"] < timezone.now():
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Message has expired."]},
            summary_msg="Expired E2E message rejected.",
        )

    # 2. Verify registered device identity, active status, and account binding
    orig_device_id = e2e["original_device_id"]
    orig_user_id = int(e2e["original_user_id"])
    device = RegisteredDevice.objects.select_related("user").filter(
        device_id=orig_device_id
    ).first()
    if device is None:
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Unregistered originating device."]},
            summary_msg="Rejected message from unregistered device.",
        )
    if not device.is_active or device.revoked_at is not None:
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Originating device has been revoked."]},
            summary_msg="Rejected message from revoked device.",
        )
    if device.user_id != orig_user_id:
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Original user_id does not match registered device owner."]},
            summary_msg="Sender impersonation rejected (device/account mismatch).",
        )

    # 3. Verify original sender ECDSA P-256 signature over canonical immutable envelope
    canonical_env = build_canonical_citizen_envelope(
        protocol_version=e2e["protocol_version"],
        message_id=str(e2e["message_id"]),
        original_user_id=orig_user_id,
        original_device_id=orig_device_id,
        incident_id=str(e2e["incident_id"]),
        message_type=e2e["message_type"],
        incident_category=e2e["incident_category"],
        original_payload_hash=e2e["original_payload_hash"],
        created_at=e2e["created_at"].isoformat(),
        expires_at=e2e["expires_at"].isoformat(),
    )
    if not verify_ecdsa_p256_signature(
        canonical_env, e2e["sender_signature_ecdsa"], device.public_key_spki_b64
    ):
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Invalid original sender ECDSA P-256 signature."]},
            summary_msg="Tampered or forged original envelope rejected.",
        )

    # 4. Decrypt AES-256 session key via matching backend RSA-3072 private key (supports rotation)
    try:
        aes_key = rsa_oaep_decrypt_aes_key(
            e2e["wrapped_aes_key_rsa_oaep"],
            rsa_key_id=e2e.get("rsa_key_id"),
        )
        aad = f"{str(msg_id).lower()}|{orig_device_id}".encode("utf-8")
        plaintext_bytes = aes_256_gcm_decrypt(
            ciphertext_b64=e2e["encrypted_payload_b64"],
            iv_b64=e2e["aes_iv_b64"],
            aes_key=aes_key,
            aad=aad,
        )
    except (InvalidTag, ValueError, TypeError, BackendCryptoConfigError):
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["End-to-end decryption or authentication tag verification failed."]},
            summary_msg="Tampered ciphertext or invalid RSA key wrap rejected.",
        )

    # 5. Verify decrypted payload SHA-256 hash matches signed original_payload_hash
    actual_hash = sha256_hex(plaintext_bytes)
    if actual_hash.lower() != e2e["original_payload_hash"].strip().lower():
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Decrypted payload hash does not match signed original_payload_hash."]},
            summary_msg="Payload integrity hash mismatch rejected.",
        )

    try:
        decrypted_payload = json.loads(plaintext_bytes.decode("utf-8"))
    except Exception:
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"payload": ["Decrypted payload is not valid JSON."]},
            summary_msg="Malformed decrypted JSON payload.",
        )

    payload_serializer = OfflineSosPayloadSerializer(data=decrypted_payload)
    if not payload_serializer.is_valid():
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"payload": payload_serializer.errors},
            summary_msg="Decrypted SOS payload failed schema validation.",
        )

    valid_payload = payload_serializer.validated_data
    # Ensure signed incident_category matches decrypted payload incident_type
    if valid_payload["incident_type"] != e2e["incident_category"]:
        return _record_failed_attempt(
            raw_message=raw_message,
            message_id_uuid=msg_id,
            errors={"security": ["Signed incident_category does not match encrypted payload."]},
            summary_msg="Category mismatch between signed header and decrypted payload.",
        )

    verified_relay_chain = _verify_relay_chain(str(msg_id), e2e.get("relay_hops", []))
    orig_user = device.user
    orig_display = orig_user.get_full_name() or orig_user.username
    is_sos = e2e["message_type"] == OfflineSyncRecord.MessageType.SOS_REPORT

    ingestion = ingest_incident_report(
        incident_type=valid_payload["incident_type"],
        description=valid_payload["description"],
        latitude=valid_payload["latitude"],
        longitude=valid_payload["longitude"],
        reported_urgency=Incident.Severity.CRITICAL if is_sos else valid_payload["reported_urgency"],
        source=Incident.Source.OFFLINE,
        reporter_identifier=f"{orig_display} ({orig_user.username})"[:128],
        created_by=orig_user,
        reported_at=valid_payload.get("reported_at") or e2e["created_at"],
        is_sos=is_sos,
    )

    OfflineSyncRecord.objects.update_or_create(
        message_id=msg_id,
        defaults={
            "protocol_version": e2e.get("protocol_version", E2E_PROTOCOL_VERSION),
            "message_type": e2e["message_type"],
            "sender_device_id": sender_device_id,
            "original_device_id": orig_device_id,
            "original_user": orig_user,
            "is_e2e_encrypted": True,
            "signature_verified": True,
            "relay_chain": verified_relay_chain,
            "payload": {
                "incident_type": valid_payload["incident_type"],
                "original_payload_hash": actual_hash,
                "rsa_key_id": e2e["rsa_key_id"],
                "relay_hop_count": len(verified_relay_chain),
            },
            "incident": ingestion.incident,
            "incident_report": ingestion.report,
            "processing_status": OfflineSyncRecord.ProcessingStatus.ACCEPTED,
            "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.ACKED,
            "acknowledgement_message": "E2E decrypted, sender signature verified, and linked to incident.",
        },
    )

    return {
        "message_id": str(msg_id),
        "processing_status": OfflineSyncRecord.ProcessingStatus.ACCEPTED,
        "acknowledged": True,
        "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.ACKED,
        "incident_id": str(ingestion.incident.id),
        "duplicate_clustered": ingestion.is_duplicate_clustered,
        "e2e_verified": True,
        "original_username": orig_user.username,
        "errors": None,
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
    payload = envelope.get("payload") or {}
    e2e = envelope.get("encrypted_envelope")

    with transaction.atomic():
        # Atomic lock/claim on message_id prevents concurrent sync workers from creating duplicate incidents
        try:
            with transaction.atomic():
                existing, created = OfflineSyncRecord.objects.get_or_create(
                    message_id=msg_id,
                    defaults={
                        "message_type": msg_type,
                        "sender_device_id": sender_device_id,
                        "payload": {},
                        "processing_status": OfflineSyncRecord.ProcessingStatus.FAILED,
                        "acknowledgement_status": OfflineSyncRecord.AcknowledgementStatus.REJECTED,
                        "acknowledgement_message": "Claimed for transactional processing.",
                    },
                )
        except IntegrityError:
            created = False
            existing = OfflineSyncRecord.objects.filter(message_id=msg_id).first()

        if existing is not None:
            existing = OfflineSyncRecord.objects.select_for_update().get(pk=existing.pk)

        # Idempotency / Replay protection: already-accepted message is acknowledged without duplicates
        if (
            not created
            and existing is not None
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

        # End-to-End Encrypted & Signed AEGIS-E2E-2.0 envelope path
        if e2e is not None:
            return _process_e2e_encrypted_message(
                raw_message=raw_message,
                msg_id=msg_id,
                sender_device_id=sender_device_id,
                e2e=e2e,
            )

        # Legacy AEGIS-DTN-1.0 path (backward compatibility)
        if msg_type not in (
            OfflineSyncRecord.MessageType.SOS_REPORT,
            OfflineSyncRecord.MessageType.INCIDENT_REPORT,
        ):
            return _record_failed_attempt(
                raw_message=raw_message,
                message_id_uuid=msg_id,
                errors={"message_type": ["Only SOS_REPORT and INCIDENT_REPORT are supported."]},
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
        raw_reporter = (valid_payload.get("reporter_identifier") or "").strip()
        if authenticated_user is not None:
            auth_display = authenticated_user.get_full_name() or authenticated_user.username
            if not raw_reporter or raw_reporter == sender_device_id:
                resolved_reporter = f"{auth_display} ({authenticated_user.username})"
            else:
                resolved_reporter = f"{raw_reporter} [via {authenticated_user.username}]"
        else:
            resolved_reporter = raw_reporter or sender_device_id

        is_sos = bool(valid_payload.get("is_sos")) or (
            msg_type == OfflineSyncRecord.MessageType.SOS_REPORT
            and valid_payload["reported_urgency"] == Incident.Severity.CRITICAL
        )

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
            is_sos=is_sos,
        )

        OfflineSyncRecord.objects.update_or_create(
            message_id=msg_id,
            defaults={
                "protocol_version": "AEGIS-DTN-1.0",
                "message_type": msg_type,
                "sender_device_id": sender_device_id,
                "original_device_id": sender_device_id,
                "original_user": authenticated_user,
                "is_e2e_encrypted": False,
                "signature_verified": False,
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
