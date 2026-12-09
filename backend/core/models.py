"""Core models for PREDICT pillar, Admin Alerts, Push Tokens, and Network Telemetry."""

import hashlib
import hmac
import uuid
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from core.geo import LATITUDE_VALIDATORS, LONGITUDE_VALIDATORS


class WeatherObservation(models.Model):
    """Weather measurements & deterministic hazard scores (never a confirmed incident)."""

    class RiskLevel(models.TextChoices):
        LOW = "LOW", "Low"
        MODERATE = "MODERATE", "Moderate"
        HIGH = "HIGH", "High"
        EXTREME = "EXTREME", "Extreme"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    region_code = models.CharField(max_length=64, db_index=True)
    source_provider = models.CharField(max_length=48)
    latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    observed_at = models.DateTimeField()
    rainfall_mm_1h = models.FloatField(default=0.0, validators=[MinValueValidator(0.0)])
    rainfall_mm_24h = models.FloatField(default=0.0, validators=[MinValueValidator(0.0)])
    wind_speed_kmh = models.FloatField(default=0.0, validators=[MinValueValidator(0.0)])
    temperature_c = models.FloatField(null=True, blank=True)
    deterministic_flood_risk_score = models.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(100)]
    )
    deterministic_risk_level = models.CharField(
        max_length=16, choices=RiskLevel.choices, default=RiskLevel.LOW
    )
    raw_payload = models.JSONField(default=dict, blank=True)
    is_demo_data = models.BooleanField(default=False)
    fetched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-observed_at"]
        indexes = [models.Index(fields=["region_code", "-observed_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["region_code", "source_provider", "observed_at"],
                name="uniq_weather_region_provider_time",
            )
        ]

    def __str__(self) -> str:
        return f"{self.region_code} ({self.deterministic_risk_level}) @ {self.observed_at}"


class DisasterWarning(models.Model):
    """Admin-issued alerts & official warnings — strictly separated from confirmed incidents."""

    class Classification(models.TextChoices):
        INTERNAL_ALERT = "INTERNAL_ALERT", "Internal AEGIS Alert"
        PREDICTED_RISK = "PREDICTED_RISK", "Forecast-Based Warning"
        OFFICIAL_WARNING = "OFFICIAL_WARNING", "Verified Official Government Alert"

    class PublicationStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    class HazardType(models.TextChoices):
        FLASH_FLOOD = "FLASH_FLOOD", "Flood / Flash Flood Warning"
        RIVER_FLOOD = "RIVER_FLOOD", "River Flood Warning"
        HEAVY_RAINFALL = "HEAVY_RAINFALL", "Heavy Rainfall Warning"
        LANDSLIDE = "LANDSLIDE", "Landslide Warning"
        FIRE = "FIRE", "Fire Warning"
        STORM = "STORM", "Severe Weather Warning"
        EARTHQUAKE_AFTERSHOCK = "EARTHQUAKE_AFTERSHOCK", "Earthquake / Aftershock"
        HEATWAVE = "HEATWAVE", "Heatwave Advisory"
        EVACUATION = "EVACUATION", "Evacuation Instruction"
        PUBLIC_SAFETY = "PUBLIC_SAFETY", "Public Safety Announcement"

    class Severity(models.TextChoices):
        ADVISORY = "ADVISORY", "Advisory"
        WATCH = "WATCH", "Watch"
        WARNING = "WARNING", "Warning"
        EMERGENCY = "EMERGENCY", "Emergency"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    external_alert_id = models.CharField(max_length=128, unique=True, null=True, blank=True)
    region_code = models.CharField(max_length=64, db_index=True)
    affected_area = models.CharField(max_length=200, blank=True, default="")
    record_classification = models.CharField(
        max_length=24,
        choices=Classification.choices,
        default=Classification.INTERNAL_ALERT,
    )
    publication_status = models.CharField(
        max_length=16,
        choices=PublicationStatus.choices,
        default=PublicationStatus.PUBLISHED,
        db_index=True,
    )
    hazard_type = models.CharField(max_length=40, choices=HazardType.choices)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    source_name = models.CharField(max_length=120, blank=True, default="AEGIS Internal Operations")
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_alerts",
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    center_latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    center_longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    radius_km = models.FloatField(default=10.0, validators=[MinValueValidator(0.1)])
    effective_from = models.DateTimeField()
    effective_until = models.DateTimeField()
    ttl_hops = models.PositiveSmallIntegerField(default=5)
    signature_hmac = models.CharField(max_length=128, blank=True, default="")
    signature_ecdsa = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    is_demo_data = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["is_active", "region_code", "effective_until"])]

    def compute_hmac_signature(self) -> str:
        """Compute canonical HMAC-SHA256 signature so offline relays cannot forge admin alerts."""
        canonical = "|".join(
            [
                str(self.id),
                self.record_classification,
                self.hazard_type,
                self.severity,
                self.title.strip(),
                self.description.strip(),
                self.region_code.strip(),
                self.effective_until.isoformat(),
            ]
        )
        key = str(getattr(settings, "AEGIS_ALERT_SIGNING_KEY", settings.SECRET_KEY)).encode("utf-8")
        return hmac.new(key, canonical.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_hmac_signature(self, candidate: str) -> bool:
        if not candidate or not self.signature_hmac:
            return False
        return hmac.compare_digest(self.signature_hmac, candidate)

    def canonical_alert_payload(self) -> str:
        from core.alert_crypto import build_canonical_alert_payload

        return build_canonical_alert_payload(
            alert_id=str(self.id),
            record_classification=self.record_classification,
            hazard_type=self.hazard_type,
            severity=self.severity,
            title=self.title,
            description=self.description,
            affected_area=self.affected_area or self.region_code,
            region_code=self.region_code,
            source_name=self.source_name,
            effective_until_iso=self.effective_until.isoformat(),
            ttl_hops=self.ttl_hops,
        )

    def compute_ecdsa_signature(self) -> str:
        from core.alert_crypto import sign_alert_payload

        return sign_alert_payload(self.canonical_alert_payload())

    def verify_ecdsa_signature(self, candidate_b64: str) -> bool:
        from core.alert_crypto import verify_alert_signature

        return verify_alert_signature(self.canonical_alert_payload(), candidate_b64)

    def save(self, *args, **kwargs):
        if not self.signature_hmac:
            self.signature_hmac = self.compute_hmac_signature()
        if not self.signature_ecdsa:
            self.signature_ecdsa = self.compute_ecdsa_signature()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"[{self.record_classification}] {self.title} ({self.region_code})"


class AlertDeliveryReceipt(models.Model):
    """Audit trail of server delivery attempts, device receipts, and offline peer relays."""

    class EventType(models.TextChoices):
        ALERT_PUBLISHED = "ALERT_PUBLISHED", "Alert Published"
        ALERT_RECEIVED_SERVER = "ALERT_RECEIVED_SERVER", "Received from Server"
        ALERT_STORED_LOCAL = "ALERT_STORED_LOCAL", "Stored Locally"
        ALERT_PEER_RECEIVED = "ALERT_PEER_RECEIVED", "Received via Nearby Peer"
        ALERT_ACK_RECEIVED = "ALERT_ACK_RECEIVED", "Peer ACK Received"
        ALERT_FORWARDED = "ALERT_FORWARDED", "Forwarded to Peer"
        ALERT_EXPIRED = "ALERT_EXPIRED", "Alert Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        DisasterWarning, on_delete=models.CASCADE, related_name="delivery_receipts"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alert_receipts",
    )
    device_id = models.CharField(max_length=128, db_index=True)
    via_peer_device_id = models.CharField(max_length=128, blank=True, default="")
    event_type = models.CharField(max_length=32, choices=EventType.choices, db_index=True)
    hop_count = models.PositiveSmallIntegerField(default=0)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["alert", "-created_at"])]


class DevicePushToken(models.Model):
    """Associates an Android FCM push token securely with an authenticated user account."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="push_tokens",
    )
    device_id = models.CharField(max_length=128, db_index=True)
    fcm_token = models.TextField()
    platform = models.CharField(max_length=24, default="ANDROID")
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "device_id"],
                name="uniq_push_token_user_device",
            )
        ]


class NetworkTelemetryEvent(models.Model):
    """Separated telemetry stream for Network Lab SIMULATION vs real LIVE_DEVICE events."""

    class EventScope(models.TextChoices):
        SIMULATION = "SIMULATION", "Simulation"
        LIVE_DEVICE = "LIVE_DEVICE", "Live Android Device"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_scope = models.CharField(
        max_length=16, choices=EventScope.choices, default=EventScope.SIMULATION, db_index=True
    )
    device_id = models.CharField(max_length=128, db_index=True)
    peer_device_id = models.CharField(max_length=128, blank=True, default="")
    message_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    event_type = models.CharField(max_length=48, db_index=True)
    hop_count = models.PositiveSmallIntegerField(default=0)
    ttl_hops = models.PositiveSmallIntegerField(default=5)
    internet_online = models.BooleanField(default=False)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["event_scope", "-created_at"])]

    def __str__(self) -> str:
        return f"[{self.event_scope}] {self.device_id} {self.event_type}"


class AdminAuditLog(models.Model):
    """Immutable audit log for superuser admin account lifecycle actions (never stores passwords)."""

    class Action(models.TextChoices):
        ADMIN_CREATED = "ADMIN_CREATED", "Admin Created"
        ADMIN_ACTIVATED = "ADMIN_ACTIVATED", "Admin Activated"
        ADMIN_DEACTIVATED = "ADMIN_DEACTIVATED", "Admin Deactivated"
        PASSWORD_RESET = "PASSWORD_RESET", "Password Reset"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="performed_admin_audits",
    )
    actor_username = models.CharField(max_length=150)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_admin_audits",
    )
    target_username = models.CharField(max_length=150)
    action = models.CharField(max_length=32, choices=Action.choices, db_index=True)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["action", "-created_at"])]


class RegisteredDevice(models.Model):
    """Device-bound ECDSA P-256 public signing key registered to an authenticated AEGIS user.

    The private key never leaves the citizen's Android Keystore. The backend uses this
    registry to cryptographically verify original sender identity across multi-hop P2P relays.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device_id = models.CharField(max_length=128, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="registered_devices",
    )
    public_key_spki_b64 = models.TextField()
    key_fingerprint = models.CharField(max_length=64, db_index=True)
    device_label = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["device_id", "is_active"]),
        ]

    def __str__(self) -> str:
        state = "ACTIVE" if self.is_active else "REVOKED"
        return f"{self.device_id} ({self.user.username}) [{state}]"
