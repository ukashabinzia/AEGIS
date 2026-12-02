"""Rescue team and resource models."""

import uuid
from django.core.validators import MinValueValidator
from django.db import models
from core.geo import LATITUDE_VALIDATORS, LONGITUDE_VALIDATORS


class RescueTeam(models.Model):
    """Emergency rescue unit with live availability and coordinates."""

    class TeamType(models.TextChoices):
        FLOOD_BOAT = "FLOOD_BOAT", "Flood Boat Unit"
        MEDICAL_EMT = "MEDICAL_EMT", "Medical / EMT"
        FIRE_RESCUE = "FIRE_RESCUE", "Fire & Rescue"
        SEARCH_AND_RESCUE = "SEARCH_AND_RESCUE", "Search & Rescue"
        EVACUATION = "EVACUATION", "Evacuation Unit"

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        ASSIGNED = "ASSIGNED", "Assigned"
        EN_ROUTE = "EN_ROUTE", "En Route"
        ON_SCENE = "ON_SCENE", "On Scene"
        OFF_DUTY = "OFF_DUTY", "Off Duty"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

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
