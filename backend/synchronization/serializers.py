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


class OfflineMessageEnvelopeSerializer(serializers.Serializer):
    message_id = serializers.UUIDField()
    message_type = serializers.ChoiceField(
        choices=OfflineSyncRecord.MessageType.choices,
        default=OfflineSyncRecord.MessageType.SOS_REPORT,
    )
    sender_device_id = serializers.CharField(min_length=2, max_length=128)
    payload = serializers.DictField()


class SyncBatchRequestSerializer(serializers.Serializer):
    messages = serializers.ListField(
        child=serializers.DictField(),
        min_length=1,
        max_length=200,
    )
