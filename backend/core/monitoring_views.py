"""Monitoring (Open-Meteo weather, Admin-Issued Signed Alerts, Receipts) & Network Telemetry views."""

from datetime import timedelta
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.auth import IsAegisAdmin
from core.models import (
    AlertDeliveryReceipt,
    DisasterWarning,
    NetworkTelemetryEvent,
    WeatherObservation,
)
from core.weather_service import (
    OPEN_METEO_ATTRIBUTION,
    refresh_open_meteo_observation,
)


class WeatherObservationSerializer(serializers.ModelSerializer):
    classification = serializers.SerializerMethodField()

    class Meta:
        model = WeatherObservation
        fields = [
            "id",
            "region_code",
            "source_provider",
            "latitude",
            "longitude",
            "observed_at",
            "rainfall_mm_1h",
            "rainfall_mm_24h",
            "wind_speed_kmh",
            "temperature_c",
            "deterministic_flood_risk_score",
            "deterministic_risk_level",
            "classification",
            "is_demo_data",
            "fetched_at",
        ]

    def get_classification(self, obj) -> str:
        return "FORECAST_RISK"


class AlertDeliveryReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertDeliveryReceipt
        fields = [
            "id",
            "alert",
            "device_id",
            "via_peer_device_id",
            "event_type",
            "hop_count",
            "detail",
            "created_at",
        ]
        read_only_fields = ["id", "alert", "created_at"]


class DisasterWarningSerializer(serializers.ModelSerializer):
    issued_by_username = serializers.CharField(
        source="issued_by.username", read_only=True, default=""
    )
    delivery_summary = serializers.SerializerMethodField()

    class Meta:
        model = DisasterWarning
        fields = [
            "id",
            "region_code",
            "affected_area",
            "record_classification",
            "publication_status",
            "hazard_type",
            "severity",
            "source_name",
            "issued_by_username",
            "title",
            "description",
            "center_latitude",
            "center_longitude",
            "radius_km",
            "effective_from",
            "effective_until",
            "ttl_hops",
            "signature_hmac",
            "signature_ecdsa",
            "is_active",
            "is_demo_data",
            "delivery_summary",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "signature_hmac",
            "signature_ecdsa",
            "issued_by_username",
            "delivery_summary",
            "created_at",
        ]

    def get_delivery_summary(self, obj) -> dict:
        receipts = obj.delivery_receipts.all()
        return {
            "server_received": sum(
                1 for r in receipts if r.event_type == AlertDeliveryReceipt.EventType.ALERT_RECEIVED_SERVER
            ),
            "peer_received": sum(
                1 for r in receipts if r.event_type == AlertDeliveryReceipt.EventType.ALERT_PEER_RECEIVED
            ),
            "peer_acked": sum(
                1 for r in receipts if r.event_type == AlertDeliveryReceipt.EventType.ALERT_ACK_RECEIVED
            ),
            "forwarded": sum(
                1 for r in receipts if r.event_type == AlertDeliveryReceipt.EventType.ALERT_FORWARDED
            ),
        }


class NetworkTelemetrySerializer(serializers.ModelSerializer):
    class Meta:
        model = NetworkTelemetryEvent
        fields = [
            "id",
            "event_scope",
            "device_id",
            "peer_device_id",
            "message_id",
            "event_type",
            "hop_count",
            "ttl_hops",
            "internet_online",
            "detail",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class WeatherMonitoringView(APIView):
    """GET /api/v1/monitoring/weather/ — returns cached or freshly fetched Open-Meteo observations."""

    def get(self, request):
        provider_status = "CACHED"
        degraded_message = ""
        latest = WeatherObservation.objects.order_by("-fetched_at").first()
        is_stale = (
            latest is None
            or (timezone.now() - latest.fetched_at) >= timedelta(minutes=30)
        )
        if is_stale and request.query_params.get("skip_auto_refresh") != "1":
            try:
                _, mode = refresh_open_meteo_observation()
                provider_status = "LIVE" if mode == "fetched_live" else "CACHED"
            except Exception:
                provider_status = "DEGRADED_CACHED" if latest is not None else "UNAVAILABLE"
                degraded_message = (
                    "Weather provider (Open-Meteo) is temporarily unreachable. "
                    + (
                        "Showing last cached observation."
                        if latest is not None
                        else "No weather data is currently available."
                    )
                )

        obs = WeatherObservation.objects.order_by("-observed_at")[:12]
        return Response(
            {
                "attribution": OPEN_METEO_ATTRIBUTION,
                "classification": "FORECAST_RISK",
                "provider_status": provider_status,
                "degraded_message": degraded_message,
                "count": len(obs),
                "results": WeatherObservationSerializer(obs, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class WeatherRefreshView(APIView):
    """POST /api/v1/monitoring/weather/refresh/ — Admin-triggered Open-Meteo ingestion."""

    permission_classes = [IsAegisAdmin]

    def post(self, request):
        try:
            obs, mode = refresh_open_meteo_observation()
        except Exception:
            return Response(
                {
                    "detail": (
                        "Open-Meteo weather service is currently unreachable. "
                        "Existing stored observations remain available."
                    )
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {
                "status": mode,
                "attribution": OPEN_METEO_ATTRIBUTION,
                "observation": WeatherObservationSerializer(obs).data,
            },
            status=status.HTTP_200_OK,
        )


class PublicAlertsView(APIView):
    """GET /api/v1/monitoring/alerts/ (active published alerts) & POST (Admin publish signed alert)."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAegisAdmin()]
        return []

    def get(self, request):
        now = timezone.now()
        alerts = (
            DisasterWarning.objects.prefetch_related("delivery_receipts")
            .filter(
                is_active=True,
                publication_status=DisasterWarning.PublicationStatus.PUBLISHED,
                effective_until__gte=now,
            )
            .order_by("-created_at")[:30]
        )
        return Response(
            {
                "count": len(alerts),
                "results": DisasterWarningSerializer(alerts, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        now = timezone.now()
        data = dict(request.data)
        data.setdefault("region_code", "PK-ISB")
        data.setdefault("affected_area", data.get("region_code", "PK-ISB"))
        # Default to INTERNAL_ALERT — never mislabel an internal alert as an official government alert
        data.setdefault("record_classification", DisasterWarning.Classification.INTERNAL_ALERT)
        data.setdefault("publication_status", DisasterWarning.PublicationStatus.PUBLISHED)
        data.setdefault("center_latitude", 33.6844)
        data.setdefault("center_longitude", 73.0479)
        data.setdefault("radius_km", 15.0)
        data.setdefault("ttl_hops", 5)
        data.setdefault("effective_from", now.isoformat())
        data.setdefault("effective_until", (now + timedelta(hours=12)).isoformat())
        data.setdefault(
            "source_name",
            f"AEGIS Operations ({request.user.username})",
        )

        serializer = DisasterWarningSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        alert = serializer.save(is_active=True, issued_by=request.user)
        # Recompute canonical HMAC and asymmetric ECDSA P-256 signatures with persisted UUID
        alert.signature_hmac = alert.compute_hmac_signature()
        alert.signature_ecdsa = alert.compute_ecdsa_signature()
        alert.save(update_fields=["signature_hmac", "signature_ecdsa"])

        AlertDeliveryReceipt.objects.create(
            alert=alert,
            user=request.user,
            device_id=f"admin-web:{request.user.username}",
            event_type=AlertDeliveryReceipt.EventType.ALERT_PUBLISHED,
            hop_count=0,
            detail=f"Published {alert.record_classification} alert for {alert.affected_area or alert.region_code}.",
        )
        return Response(
            DisasterWarningSerializer(alert).data,
            status=status.HTTP_201_CREATED,
        )


class AlertReceiptView(APIView):
    """POST /api/v1/monitoring/alerts/<uuid:alert_id>/receipt/ — record device or peer-relay receipt."""

    def post(self, request, alert_id):
        alert = get_object_or_404(DisasterWarning, id=alert_id)
        serializer = AlertDeliveryReceiptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receipt = serializer.save(
            alert=alert,
            user=request.user if request.user and request.user.is_authenticated else None,
        )
        return Response(
            AlertDeliveryReceiptSerializer(receipt).data,
            status=status.HTTP_201_CREATED,
        )


class AlertPublicKeyView(APIView):
    """GET /api/v1/monitoring/alerts/public-key/ — returns ECDSA P-256 SPKI public key for offline verification."""

    def get(self, request):
        from core.alert_crypto import get_public_key_spki_b64

        return Response(
            {
                "algorithm": "SHA256withECDSA",
                "curve": "P-256",
                "public_key_spki_b64": get_public_key_spki_b64(),
            },
            status=status.HTTP_200_OK,
        )


class AlertVerifyView(APIView):
    """POST /api/v1/monitoring/alerts/verify/ — verify ECDSA/HMAC authenticity & active status of offline alert."""

    def post(self, request):
        alert_id = str(request.data.get("alert_id", "")).strip()
        signature_ecdsa = str(request.data.get("signature_ecdsa", "")).strip()
        signature_hmac = str(request.data.get("signature_hmac", "")).strip()
        if not alert_id or (not signature_ecdsa and not signature_hmac):
            return Response(
                {"verified": False, "detail": "alert_id and signature_ecdsa (or signature_hmac) are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        alert = DisasterWarning.objects.filter(id=alert_id).first()
        if not alert:
            return Response(
                {"verified": False, "status": "UNKNOWN_ALERT"},
                status=status.HTTP_200_OK,
            )
        valid_sig = (
            alert.verify_ecdsa_signature(signature_ecdsa)
            if signature_ecdsa
            else alert.verify_hmac_signature(signature_hmac)
        )
        is_expired = alert.effective_until < timezone.now() or not alert.is_active
        return Response(
            {
                "verified": valid_sig,
                "active": valid_sig and not is_expired,
                "expired": is_expired,
                "record_classification": alert.record_classification,
                "publication_status": alert.publication_status,
            },
            status=status.HTTP_200_OK,
        )


class NetworkTelemetryView(APIView):
    """Public Network Lab & Live Device telemetry stream (strictly separated by event_scope)."""

    def get(self, request):
        scope = request.query_params.get("event_scope")
        qs = NetworkTelemetryEvent.objects.all()
        if scope in (
            NetworkTelemetryEvent.EventScope.SIMULATION,
            NetworkTelemetryEvent.EventScope.LIVE_DEVICE,
        ):
            qs = qs.filter(event_scope=scope)
        items = qs[:100]
        return Response(
            {
                "count": len(items),
                "results": NetworkTelemetrySerializer(items, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = NetworkTelemetrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = serializer.save()
        return Response(
            NetworkTelemetrySerializer(event).data,
            status=status.HTTP_201_CREATED,
        )


class NetworkProtocolSpecView(APIView):
    """GET /api/v1/network/protocol/ — shared protocol schema for Network Lab & Android Nearby."""

    def get(self, request):
        return Response(
            {
                "protocol_version": "AEGIS-DTN-1.0",
                "android_transport": "Google Nearby Connections (Strategy.P2P_CLUSTER)",
                "frame_types": ["ENVELOPE", "RELAY_ACK", "ALERT_ENVELOPE", "ALERT_ACK"],
                "envelope_fields": [
                    "message_id",
                    "origin_device_id",
                    "message_type",
                    "priority",
                    "created_at_utc",
                    "expires_at_utc",
                    "hop_count",
                    "ttl_hops",
                    "hop_trace",
                    "payload",
                ],
                "event_scopes": ["SIMULATION", "LIVE_DEVICE"],
                "sync_endpoint": "/api/v1/sync/batch/",
            },
            status=status.HTTP_200_OK,
        )
