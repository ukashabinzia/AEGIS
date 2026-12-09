from rest_framework import serializers
from incidents.models import Incident
from synchronization.models import OfflineSyncRecord


class OfflineSosPayloadSerializer(serializers.Serializer):
    incident_type = serializers.ChoiceField(choices=Incident.IncidentType.choices)
    description = serializers.CharField(min_length=3, max_length=2000)
    latitude = serializers.FloatField(min_value=-90.0, max_value=90.0)
    longitude = serializers.FloatField(min_value=-180.0, max_value=180.0)
    reported_urgency = serializers.ChoiceField(
        choices=Incident.Severity.choices, default=Incident.Severity.MEDIUM
    )
    reporter_identifier = serializers.CharField(
        max_length=128, required=False, allow_blank=True, default=""
    )
    reported_at = serializers.DateTimeField(required=False, allow_null=True)
    is_sos = serializers.BooleanField(required=False, default=False)


class RelayHopSerializer(serializers.Serializer):
    relay_device_id = serializers.CharField(min_length=2, max_length=128)
    previous_hop = serializers.CharField(max_length=128, allow_blank=True, default="")
    hop_number = serializers.IntegerField(min_value=1, max_value=20)
    received_at = serializers.CharField(max_length=64)
    forwarded_at = serializers.CharField(max_length=64)
    relay_signature_ecdsa = serializers.CharField(required=False, allow_blank=True, default="")


class E2EEncryptedEnvelopeSerializer(serializers.Serializer):
    protocol_version = serializers.CharField(max_length=32, default="AEGIS-E2E-2.0")
    message_id = serializers.UUIDField()
    original_user_id = serializers.IntegerField(min_value=1)
    original_device_id = serializers.CharField(min_length=4, max_length=128)
    incident_id = serializers.UUIDField()
    message_type = serializers.ChoiceField(
        choices=[
            OfflineSyncRecord.MessageType.SOS_REPORT,
            OfflineSyncRecord.MessageType.INCIDENT_REPORT,
        ]
    )
    incident_category = serializers.ChoiceField(choices=Incident.IncidentType.choices)
    original_payload_hash = serializers.CharField(min_length=64, max_length=64)
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    rsa_key_id = serializers.CharField(max_length=64)
    wrapped_aes_key_rsa_oaep = serializers.CharField(min_length=32)
    aes_iv_b64 = serializers.CharField(min_length=12, max_length=64)
    encrypted_payload_b64 = serializers.CharField(min_length=16)
    sender_signature_ecdsa = serializers.CharField(min_length=32)
    relay_hops = RelayHopSerializer(many=True, required=False, default=list)


class OfflineMessageEnvelopeSerializer(serializers.Serializer):
    message_id = serializers.UUIDField()
    message_type = serializers.ChoiceField(
        choices=OfflineSyncRecord.MessageType.choices,
        default=OfflineSyncRecord.MessageType.SOS_REPORT,
    )
    sender_device_id = serializers.CharField(min_length=2, max_length=128)
    payload = serializers.DictField(required=False, default=dict)
    encrypted_envelope = E2EEncryptedEnvelopeSerializer(required=False, allow_null=True)


class SyncBatchRequestSerializer(serializers.Serializer):
    messages = serializers.ListField(
        child=serializers.DictField(),
        min_length=1,
        max_length=200,
    )
