"""Rescue team and resource models."""

import uuid
from django.core.validators import MinValueValidator
from django.db import models
from core.geo import LATITUDE_VALIDATORS, LONGITUDE_VALIDATORS


class EmergencyStation(models.Model):
    """Registered real-world emergency station (Rescue, Fire, Medical, Police, Other)."""

    class StationType(models.TextChoices):
        RESCUE = "RESCUE", "Rescue"
        FIRE = "FIRE", "Fire"
        MEDICAL = "MEDICAL", "Medical"
        POLICE = "POLICE", "Police"
        OTHER = "OTHER", "Other"

    class OperationalStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    station_type = models.CharField(
        max_length=24, choices=StationType.choices, default=StationType.RESCUE, db_index=True
    )
    address = models.TextField()
    latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    contact_number = models.CharField(max_length=64, blank=True, default="")
    available_resources = models.TextField(blank=True, default="")
    capacity = models.PositiveIntegerField(default=10, validators=[MinValueValidator(0)])
    operational_status = models.CharField(
        max_length=24,
        choices=OperationalStatus.choices,
        default=OperationalStatus.ACTIVE,
        db_index=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "name"]
        indexes = [
            models.Index(fields=["is_active", "station_type"]),
            models.Index(fields=["latitude", "longitude"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.station_type} - {self.operational_status})"


class RescueTeam(models.Model):
    """Emergency rescue unit belonging to an EmergencyStation with independent availability."""

    class TeamType(models.TextChoices):
        MEDICAL_EMT = "MEDICAL_EMT", "Ambulance / Medical"
        FIRE_RESCUE = "FIRE_RESCUE", "Fire & Rescue"
        SEARCH_AND_RESCUE = "SEARCH_AND_RESCUE", "Search & Rescue"
        DISASTER_RESPONSE = "DISASTER_RESPONSE", "Disaster Response"
        FLOOD_BOAT = "FLOOD_BOAT", "Flood Rescue"
        EVACUATION = "EVACUATION", "Security / Evacuation"
        GENERAL_RESPONSE = "GENERAL_RESPONSE", "General Emergency Response"

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        DEPLOYED = "DEPLOYED", "Deployed"
        BUSY = "BUSY", "Busy"
        ASSIGNED = "ASSIGNED", "Assigned"
        EN_ROUTE = "EN_ROUTE", "En Route"
        ON_SCENE = "ON_SCENE", "On Scene"
        OFF_DUTY = "OFF_DUTY", "Off Duty"
        UNAVAILABLE = "UNAVAILABLE", "Offline / Unavailable"

    DEPLOYED_STATUSES = {
        AvailabilityStatus.DEPLOYED,
        AvailabilityStatus.BUSY,
        AvailabilityStatus.ASSIGNED,
        AvailabilityStatus.EN_ROUTE,
        AvailabilityStatus.ON_SCENE,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team_code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    team_type = models.CharField(max_length=32, choices=TeamType.choices)
    availability_status = models.CharField(
        max_length=24,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.AVAILABLE,
        db_index=True,
    )
    current_latitude = models.FloatField(validators=LATITUDE_VALIDATORS)
    current_longitude = models.FloatField(validators=LONGITUDE_VALIDATORS)
    personnel_count = models.PositiveSmallIntegerField(
        default=4, validators=[MinValueValidator(1)]
    )
    contact_info = models.CharField(max_length=120, blank=True, default="")
    station = models.ForeignKey(
        EmergencyStation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="teams",
    )
    region_code = models.CharField(max_length=64, default="PK-ISB", db_index=True)
    is_demo_data = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["team_code"]
        indexes = [
            models.Index(fields=["availability_status", "team_type"]),
            models.Index(fields=["current_latitude", "current_longitude"]),
        ]

    def __str__(self) -> str:
        return f"{self.team_code} - {self.name} ({self.availability_status})"


class Resource(models.Model):
    """Equipment and supply inventory optionally attached to a rescue team."""

    class ResourceType(models.TextChoices):
        BOAT = "BOAT", "Rescue Boat"
        AMBULANCE = "AMBULANCE", "Ambulance"
        MEDICAL_KIT = "MEDICAL_KIT", "Trauma Medical Kit"
        GENERATOR = "GENERATOR", "Portable Generator"
        SATELLITE_PHONE = "SATELLITE_PHONE", "Satellite Phone"
        RESCUE_ROPE = "RESCUE_ROPE", "Rescue Rope & Harness"
        FOOD_WATER_PACK = "FOOD_WATER_PACK", "Food & Water Pack"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    resource_type = models.CharField(max_length=32, choices=ResourceType.choices)
    quantity = models.PositiveIntegerField(default=1)
    rescue_team = models.ForeignKey(
        RescueTeam,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resources",
    )
    region_code = models.CharField(max_length=64, default="PK-ISB", db_index=True)
    is_demo_data = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["resource_type", "name"]
        indexes = [models.Index(fields=["resource_type", "region_code"])]

    def __str__(self) -> str:
        return f"{self.name} x{self.quantity}"
