"""Management command to seed local dev accounts and clearly labelled simulation data."""

import os
import secrets
from datetime import timedelta
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.auth import ADMIN_GROUP, CITIZEN_GROUP
from core.models import DisasterWarning
from incidents.models import (
    AIAnalysisRecord,
    Incident,
    IncidentStatusHistory,
    RescueRecommendation,
    TeamAssignment,
)
from incidents.services.deduplication import ingest_incident_report
from responders.models import RescueTeam, Resource


class Command(BaseCommand):
    help = "Seed local auth accounts (admin_ops, citizen_demo) and clearly labelled Islamabad simulation scenarios."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Clear previously seeded simulation records before re-seeding.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        # 1. Ensure RBAC groups & local development accounts exist
        admin_group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
        citizen_group, _ = Group.objects.get_or_create(name=CITIZEN_GROUP)

        admin_user, created_admin = User.objects.get_or_create(
            username="admin_ops",
            defaults={
                "first_name": "Commander",
                "last_name": "Operations",
                "email": "ops@aegis.local",
                "is_staff": True,
            },
        )
        if created_admin:
            admin_pwd = os.environ.get("AEGIS_SEED_ADMIN_PASSWORD") or secrets.token_urlsafe(16)
            admin_user.set_password(admin_pwd)
            admin_user.save()
        admin_user.groups.add(admin_group)

        citizen_user, created_citizen = User.objects.get_or_create(
            username="citizen_demo",
            defaults={
                "first_name": "Ayesha",
                "last_name": "Citizen",
                "email": "citizen@aegis.local",
            },
        )
        if created_citizen:
            citizen_pwd = os.environ.get("AEGIS_SEED_CITIZEN_PASSWORD") or secrets.token_urlsafe(16)
            citizen_user.set_password(citizen_pwd)
            citizen_user.save()
        citizen_user.groups.add(citizen_group)

        if options["reset"]:
            TeamAssignment.objects.filter(is_simulation=True).delete()
            RescueRecommendation.objects.filter(is_demo_data=True).delete()
            AIAnalysisRecord.objects.filter(is_demo_data=True).delete()
            Incident.objects.filter(is_demo_data=True).delete()
            Resource.objects.filter(is_demo_data=True).delete()
            RescueTeam.objects.filter(is_demo_data=True).delete()
            DisasterWarning.objects.filter(is_demo_data=True).delete()
            self.stdout.write(self.style.WARNING("Cleared existing simulation records."))

        now = timezone.now()

        # 2. Seed clearly labelled simulation alerts if none exist
        if not DisasterWarning.objects.filter(is_demo_data=True).exists():
            DisasterWarning.objects.create(
                region_code="PK-ISB",
                record_classification=DisasterWarning.Classification.PREDICTED_RISK,
                hazard_type=DisasterWarning.HazardType.FLASH_FLOOD,
                severity=DisasterWarning.Severity.WARNING,
                source_name="AEGIS Simulation Scenario (Fictional Monsoon Drill)",
                title="Simulated Flash Flood Watch — Nullah Lai Basin",
                description=(
                    "Fictional monsoon training scenario: elevated runoff expected in low-lying "
                    "sectors. Clearly labelled simulation alert; not a live government warning."
                ),
                center_latitude=33.6884,
                center_longitude=73.0355,
                radius_km=12.0,
                effective_from=now - timedelta(hours=1),
                effective_until=now + timedelta(hours=24),
                is_active=True,
                is_demo_data=True,
            )
            DisasterWarning.objects.create(
                region_code="PK-ISB",
                record_classification=DisasterWarning.Classification.PREDICTED_RISK,
                hazard_type=DisasterWarning.HazardType.STORM,
                severity=DisasterWarning.Severity.ADVISORY,
                source_name="AEGIS Simulation Scenario (Weather Drill)",
                title="Simulated High Wind & Road Debris Advisory",
                description=(
                    "Fictional exercise advisory for tree-lined avenues in Sector F-8 and E-7. "
                    "Not an official meteorological broadcast."
                ),
                center_latitude=33.7112,
                center_longitude=73.0389,
                radius_km=8.0,
                effective_from=now - timedelta(minutes=30),
                effective_until=now + timedelta(hours=18),
                is_active=True,
                is_demo_data=True,
            )

        if Incident.objects.filter(is_demo_data=True).exists():
            # Ensure citizen_demo owns at least one seeded incident for citizen portal preview
            first_inc = Incident.objects.filter(is_demo_data=True).first()
            if first_inc and first_inc.created_by is None:
                first_inc.created_by = citizen_user
                first_inc.save(update_fields=["created_by"])
            self.stdout.write(
                self.style.SUCCESS(
                    "Auth accounts & simulation alerts verified (existing incidents preserved)."
                )
            )
            return

        # 3. Simulated Response Units (professional naming, clearly flagged is_demo_data=True)
        team_alpha = RescueTeam.objects.create(
            team_code="SIM-WATER-01",
            name="Swift Water Response Unit 01 (Simulated)",
            team_type=RescueTeam.TeamType.FLOOD_BOAT,
            availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            current_latitude=33.6938,
            current_longitude=73.0126,
            personnel_count=6,
            contact_info="VHF Ch-01 (Sim)",
            region_code="PK-ISB",
            is_demo_data=True,
        )
        team_med = RescueTeam.objects.create(
            team_code="SIM-EMT-02",
            name="Rapid Medical Response Unit 02 (Simulated)",
            team_type=RescueTeam.TeamType.MEDICAL_EMT,
            availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            current_latitude=33.7024,
            current_longitude=73.0531,
            personnel_count=4,
            contact_info="VHF Ch-02 (Sim)",
            region_code="PK-ISB",
            is_demo_data=True,
        )
        team_sar = RescueTeam.objects.create(
            team_code="SIM-SAR-03",
            name="Urban Search & Rescue Unit 03 (Simulated)",
            team_type=RescueTeam.TeamType.SEARCH_AND_RESCUE,
            availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            current_latitude=33.7294,
            current_longitude=73.0432,
            personnel_count=8,
            contact_info="VHF Ch-03 (Sim)",
            region_code="PK-ISB",
            is_demo_data=True,
        )
        team_fire = RescueTeam.objects.create(
            team_code="SIM-FIRE-04",
            name="Hazard & Fire Suppression Unit 04 (Simulated)",
            team_type=RescueTeam.TeamType.FIRE_RESCUE,
            availability_status=RescueTeam.AvailabilityStatus.ON_SCENE,
            current_latitude=33.7138,
            current_longitude=73.0651,
            personnel_count=6,
            contact_info="VHF Ch-04 (Sim)",
            region_code="PK-ISB",
            is_demo_data=True,
        )

        Resource.objects.bulk_create(
            [
                Resource(
                    name="Motorized Rescue Boat",
                    resource_type=Resource.ResourceType.BOAT,
                    quantity=2,
                    rescue_team=team_alpha,
                    region_code="PK-ISB",
                    is_demo_data=True,
                ),
                Resource(
                    name="Advanced Life Support Ambulance",
                    resource_type=Resource.ResourceType.AMBULANCE,
                    quantity=2,
                    rescue_team=team_med,
                    region_code="PK-ISB",
                    is_demo_data=True,
                ),
                Resource(
                    name="Urban Structural Extraction Kit",
                    resource_type=Resource.ResourceType.RESCUE_ROPE,
                    quantity=4,
                    rescue_team=team_sar,
                    region_code="PK-ISB",
                    is_demo_data=True,
                ),
                Resource(
                    name="Field Trauma Kits",
                    resource_type=Resource.ResourceType.MEDICAL_KIT,
                    quantity=8,
                    rescue_team=team_fire,
                    region_code="PK-ISB",
                    is_demo_data=True,
                ),
            ]
        )

        # 4. Seed incidents (triggering automated 5-agent intelligence!)
        ingest_incident_report(
            incident_type=Incident.IncidentType.FLOOD,
            description="Flash flooding near Nullah Lai tributary in Sector G-9/2; ground-floor residents requesting boat evacuation.",
            latitude=33.6884,
            longitude=73.0355,
            reported_urgency=Incident.Severity.CRITICAL,
            source=Incident.Source.OFFLINE,
            reporter_identifier=citizen_user.username,
            created_by=citizen_user,
            reported_at=now - timedelta(minutes=12),
            is_demo_data=True,
        )
        ingest_incident_report(
            incident_type=Incident.IncidentType.MEDICAL,
            description="Elderly resident experiencing acute respiratory distress near Sector F-8/3 with road blocked.",
            latitude=33.7112,
            longitude=73.0389,
            reported_urgency=Incident.Severity.HIGH,
            source=Incident.Source.ONLINE,
            reporter_identifier=citizen_user.username,
            created_by=citizen_user,
            reported_at=now - timedelta(minutes=18),
            is_demo_data=True,
        )
        ingest_incident_report(
            incident_type=Incident.IncidentType.STRUCTURAL_COLLAPSE,
            description="Retaining wall collapse near Bhara Kahu roadside market after heavy rain.",
            latitude=33.7462,
            longitude=73.1785,
            reported_urgency=Incident.Severity.HIGH,
            source=Incident.Source.OFFLINE,
            reporter_identifier="field-citizen-04",
            reported_at=now - timedelta(minutes=25),
            is_demo_data=True,
        )

        resolved_res = ingest_incident_report(
            incident_type=Incident.IncidentType.FIRE,
            description="Minor electrical transformer fire in Sector I-8/4 — contained and cleared.",
            latitude=33.6685,
            longitude=73.0712,
            reported_urgency=Incident.Severity.MEDIUM,
            source=Incident.Source.ONLINE,
            reporter_identifier="field-citizen-05",
            reported_at=now - timedelta(hours=3),
            is_demo_data=True,
            run_auto_agents=False,
        )
        resolved_inc = resolved_res.incident
        resolved_inc.status = Incident.Status.RESOLVED
        resolved_inc.priority_score = 15
        resolved_inc.severity = Incident.Severity.LOW
        resolved_inc.save(update_fields=["status", "priority_score", "severity", "updated_at"])
        IncidentStatusHistory.objects.create(
            incident=resolved_inc,
            previous_status=Incident.Status.REPORTED,
            new_status=Incident.Status.RESOLVED,
            changed_by=admin_user.username,
            reason="Transformer isolated and fire extinguished.",
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded RBAC accounts (admin_ops, citizen_demo), simulation alerts, 4 units, and 4 incidents with automated 5-agent analysis."
            )
        )
