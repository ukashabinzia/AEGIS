"""Automated tests for AEGIS Deterministic 5-Agent Core, Orchestration & Reconciliation.

Runs 100% locally with zero external API calls or API keys.
"""

import json
import uuid
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from ai_intelligence.agents.base import AgentOutput, BaseAgent
from ai_intelligence.agents.monitoring_agent import DisasterMonitoringAgent
from ai_intelligence.agents.resource_agent import ResourceAllocationAgent
from ai_intelligence.agents.triage_agent import IncidentTriageAgent
from ai_intelligence.agents.verification_agent import IncidentVerificationAgent
from ai_intelligence.orchestrator import (
    AegisOrchestratorAgent,
    DETERMINISTIC_ENGINE_VERSION,
)
from ai_intelligence.reconciliation import ReconciliationEngine
from core.auth import ADMIN_GROUP
from core.models import DisasterWarning, WeatherObservation
from incidents.models import AIAnalysisRecord, Incident, RescueRecommendation, TeamAssignment
from incidents.services.deduplication import ingest_incident_report
from responders.models import RescueTeam, Resource


class FailingTestAgent(BaseAgent):
    """Simulated crashing agent to verify fault isolation in orchestration."""

    name = "disaster_monitoring_agent"

    def execute(self, context):
        raise RuntimeError("Simulated monitoring agent crash")


class AegisMultiAgentCoreTests(TestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
        self.admin_user = User.objects.create_user(
            username="ai_admin_tester", password="AdminPassword!123", is_staff=True
        )
        self.admin_user.groups.add(admin_group)
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin_user)

        self.flood_team = RescueTeam.objects.create(
            team_code="MA-FLOOD-01",
            name="Multi-Agent Flood Boat Unit",
            team_type=RescueTeam.TeamType.FLOOD_BOAT,
            availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            current_latitude=33.6938,
            current_longitude=73.0126,
            personnel_count=6,
        )
        Resource.objects.create(
            name="Motorized Boat",
            resource_type=Resource.ResourceType.BOAT,
            quantity=2,
            rescue_team=self.flood_team,
        )
        self.busy_team = RescueTeam.objects.create(
            team_code="MA-EMT-BUSY",
            name="Busy Medical Unit",
            team_type=RescueTeam.TeamType.MEDICAL_EMT,
            availability_status=RescueTeam.AvailabilityStatus.ON_SCENE,
            current_latitude=33.6900,
            current_longitude=73.0300,
            personnel_count=4,
        )

        ingestion = ingest_incident_report(
            incident_type=Incident.IncidentType.FLOOD,
            description="Water rising fast in Sector G-9; 2 children trapped on ground floor.",
            latitude=33.6884,
            longitude=73.0355,
            reported_urgency=Incident.Severity.HIGH,
            source=Incident.Source.OFFLINE,
            reporter_identifier="citizen-ma-01",
            run_auto_agents=False,
        )
        self.incident = ingestion.incident

    def test_ai_status_reports_core_ready_without_external_api(self):
        res = self.client.get("/api/v1/ai/status/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["configured"])
        self.assertTrue(data["core_ready"])
        self.assertFalse(data["requires_external_llm_api"])
        self.assertEqual(data["mode"], "deterministic_multi_agent")
        self.assertEqual(data["model"], DETERMINISTIC_ENGINE_VERSION)
        self.assertEqual(len(data["agents"]), 5)
        self.assertNotIn("api_key", json.dumps(data).lower())

    def test_disaster_monitoring_agent_empty_and_with_trend_and_warning(self):
        agent = DisasterMonitoringAgent()
        empty_out = agent.safe_run({"incident": self.incident})
        self.assertEqual(empty_out.status, "DEGRADED")
        self.assertFalse(empty_out.findings["data_available"])
        self.assertTrue(len(empty_out.missing_information) >= 1)

        now = timezone.now()
        WeatherObservation.objects.create(
            region_code="PK-ISB",
            source_provider="OPEN_METEO",
            latitude=33.6884,
            longitude=73.0355,
            observed_at=now - timedelta(hours=1),
            rainfall_mm_1h=12.0,
            rainfall_mm_24h=45.0,
            wind_speed_kmh=25.0,
            deterministic_flood_risk_score=40,
            deterministic_risk_level=WeatherObservation.RiskLevel.MODERATE,
        )
        WeatherObservation.objects.create(
            region_code="PK-ISB",
            source_provider="OPEN_METEO",
            latitude=33.6884,
            longitude=73.0355,
            observed_at=now,
            rainfall_mm_1h=38.0,
            rainfall_mm_24h=110.0,
            wind_speed_kmh=65.0,
            deterministic_flood_risk_score=78,
            deterministic_risk_level=WeatherObservation.RiskLevel.HIGH,
        )
        DisasterWarning.objects.create(
            region_code="PK-ISB",
            record_classification=DisasterWarning.Classification.OFFICIAL_WARNING,
            hazard_type=DisasterWarning.HazardType.FLASH_FLOOD,
            severity=DisasterWarning.Severity.WARNING,
            title="Flash Flood Warning for Islamabad Nullahs",
            description="Heavy monsoon rainfall expected.",
            center_latitude=33.6884,
            center_longitude=73.0355,
            radius_km=15.0,
            effective_from=now - timedelta(hours=1),
            effective_until=now + timedelta(hours=6),
            is_active=True,
        )

        populated_out = agent.safe_run({"incident": self.incident})
        self.assertEqual(populated_out.status, "SUCCESS")
        self.assertTrue(populated_out.findings["data_available"])
        self.assertEqual(populated_out.findings["trend"], "RISING")
        self.assertEqual(populated_out.findings["record_classification"], "OFFICIAL_WARNING")
        self.assertIn("HIGH_1H_RAINFALL", populated_out.findings["threshold_triggers"])
        self.assertIn("HEAVY_24H_ACCUMULATION", populated_out.findings["threshold_triggers"])
        self.assertGreaterEqual(populated_out.findings["risk_score"], 75)

    def test_incident_triage_agent_scoring_and_indicators(self):
        agent = IncidentTriageAgent()
        out = agent.safe_run({"incident": self.incident})
        self.assertEqual(out.status, "SUCCESS")
        self.assertIn("trapped", out.findings["matched_indicators"])
        self.assertIn("children", out.findings["matched_indicators"])
        self.assertGreaterEqual(out.findings["triage_priority_score"], 70)
        self.assertIn(out.findings["suggested_urgency"], ("HIGH", "CRITICAL"))
        self.assertTrue(len(out.evidence) >= 2)

    def test_incident_verification_agent_flags_duplicate_without_merging(self):
        nearby_dup = Incident.objects.create(
            incident_type=Incident.IncidentType.FLOOD,
            description="Separate unmerged flood incident 80m away.",
            latitude=33.6890,
            longitude=73.0358,
            severity=Incident.Severity.HIGH,
            priority_score=70,
            status=Incident.Status.REPORTED,
        )
        agent = IncidentVerificationAgent()
        out = agent.safe_run({"incident": self.incident})
        self.assertEqual(out.status, "SUCCESS")
        self.assertEqual(out.findings["verification_status"], "POSSIBLE_DUPLICATE_FLAGGED")
        self.assertFalse(out.findings["auto_merged"])
        self.assertEqual(
            out.findings["possible_duplicates"][0]["other_incident_id"], str(nearby_dup.id)
        )
        self.assertEqual(Incident.objects.count(), 2)

    def test_resource_allocation_agent_filters_available_and_ranks_without_dispatch(self):
        agent = ResourceAllocationAgent()
        out = agent.safe_run({"incident": self.incident})
        self.assertEqual(out.status, "SUCCESS")
        self.assertEqual(out.findings["available_team_count"], 1)
        self.assertEqual(out.findings["capability_matched_count"], 1)
        self.assertEqual(out.findings["recommended_team_id"], str(self.flood_team.id))
        self.assertFalse(out.findings["auto_dispatched"])
        returned_ids = [c["team_id"] for c in out.findings["ranked_candidates"]]
        self.assertNotIn(str(self.busy_team.id), returned_ids)
        self.flood_team.refresh_from_db()
        self.assertEqual(
            self.flood_team.availability_status, RescueTeam.AvailabilityStatus.AVAILABLE
        )

    def test_reconciliation_detects_conflicting_agent_outputs(self):
        engine = ReconciliationEngine()
        now_iso = timezone.now().isoformat()
        agent_outputs = {
            "disaster_monitoring_agent": AgentOutput(
                agent_name="disaster_monitoring_agent",
                status="SUCCESS",
                executed_at=now_iso,
                confidence=0.8,
                findings={
                    "data_available": True,
                    "risk_level": "LOW",
                    "active_warning_count": 0,
                },
                evidence=["Monitoring shows low rainfall."],
            ),
            "incident_triage_agent": AgentOutput(
                agent_name="incident_triage_agent",
                status="SUCCESS",
                executed_at=now_iso,
                confidence=0.9,
                findings={
                    "triage_priority_score": 88,
                    "suggested_urgency": "CRITICAL",
                },
                evidence=["Triage scored 88 CRITICAL."],
            ),
            "incident_verification_agent": AgentOutput(
                agent_name="incident_verification_agent",
                status="SUCCESS",
                executed_at=now_iso,
                confidence=0.6,
                findings={"verification_status": "POSSIBLE_DUPLICATE_FLAGGED"},
                evidence=["Possible duplicate 60m away."],
            ),
            "resource_allocation_agent": AgentOutput(
                agent_name="resource_allocation_agent",
                status="DEGRADED",
                executed_at=now_iso,
                confidence=0.4,
                findings={"available_team_count": 0, "capability_matched_count": 0},
                evidence=["Zero teams available."],
            ),
        }

        rec = engine.reconcile(incident=self.incident, agent_outputs=agent_outputs)
        conflict_codes = {c.conflict_code for c in rec.unresolved_conflicts}
        self.assertTrue(rec.confidence_is_not_proof_of_truth)
        self.assertIn("TRIAGE_VS_MONITORING_MISMATCH", conflict_codes)
        self.assertIn("TRIAGE_VS_VERIFICATION_DUPLICATE", conflict_codes)
        self.assertIn("URGENCY_VS_NO_AVAILABLE_TEAMS", conflict_codes)
        self.assertEqual(rec.recommended_disposition, "VERIFY_DUPLICATE_BEFORE_DISPATCH")

    def test_orchestrator_isolates_single_agent_failure(self):
        orchestrator = AegisOrchestratorAgent(
            specialized_agents=[
                FailingTestAgent(),
                IncidentTriageAgent(),
                IncidentVerificationAgent(),
                ResourceAllocationAgent(),
            ]
        )
        result = orchestrator.analyze_incident(self.incident)
        self.assertEqual(
            result.agent_outputs["disaster_monitoring_agent"]["status"], "FAILED"
        )
        self.assertEqual(
            result.agent_outputs["incident_triage_agent"]["status"], "SUCCESS"
        )
        conflict_codes = {
            c["conflict_code"] for c in result.reconciliation["unresolved_conflicts"]
        }
        self.assertIn("AGENT_EXECUTION_FAILURE", conflict_codes)
        self.assertIsNotNone(result.analysis_record.id)
        self.assertIsNotNone(result.recommendation)

    def test_end_to_end_analyze_api_idempotency_and_safety(self):
        orig_severity = self.incident.severity
        orig_score = self.incident.priority_score
        orig_status = self.incident.status

        res1 = self.client.post(f"/api/v1/ai/incidents/{self.incident.id}/analyze/")
        self.assertEqual(res1.status_code, 201)
        data1 = res1.json()
        self.assertFalse(data1["deduplicated_event"])
        self.assertEqual(data1["analysis"]["model_name"], DETERMINISTIC_ENGINE_VERSION)
        self.assertIsNotNone(data1["recommendation_id"])
        self.assertEqual(
            data1["recommendation"]["approval_status"],
            RescueRecommendation.ApprovalStatus.PENDING_REVIEW,
        )
        self.assertEqual(len(data1["agent_execution_summary"]), 5)

        res2 = self.client.post(f"/api/v1/ai/incidents/{self.incident.id}/analyze/")
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json()["deduplicated_event"])
        self.assertEqual(res2.json()["analysis_id"], data1["analysis_id"])
        self.assertEqual(AIAnalysisRecord.objects.count(), 1)
        self.assertEqual(RescueRecommendation.objects.count(), 1)

        list_res = self.client.get(f"/api/v1/ai/incidents/{self.incident.id}/analyses/")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["count"], 1)

        self.incident.refresh_from_db()
        self.assertEqual(self.incident.severity, orig_severity)
        self.assertEqual(self.incident.priority_score, orig_score)
        self.assertEqual(self.incident.status, orig_status)
        self.flood_team.refresh_from_db()
        self.assertEqual(
            self.flood_team.availability_status, RescueTeam.AvailabilityStatus.AVAILABLE
        )

    def test_analyze_invalid_incident_id_returns_404(self):
        res = self.client.post(f"/api/v1/ai/incidents/{uuid.uuid4()}/analyze/")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()["error"]["code"], "INCIDENT_NOT_FOUND")

    def test_auto_allocation_policy_for_routine_simulation_vs_critical_escalation(self):
        # Routine, corroborated simulation incident with available simulation team -> auto-allocates
        sim_team = RescueTeam.objects.create(
            team_code="SIM-AUTO-MED",
            name="Simulated Auto EMT",
            team_type=RescueTeam.TeamType.MEDICAL_EMT,
            availability_status=RescueTeam.AvailabilityStatus.AVAILABLE,
            current_latitude=33.7000,
            current_longitude=73.0500,
            personnel_count=4,
            is_demo_data=True,
        )
        # First report creates routine incident; second corroborating report raises verification confidence >= 0.60
        ingest_incident_report(
            incident_type=Incident.IncidentType.MEDICAL,
            description="Minor ankle sprain reported by 2 hikers at Trail 5.",
            latitude=33.7010,
            longitude=73.0510,
            reported_urgency=Incident.Severity.MEDIUM,
            is_demo_data=True,
            run_auto_agents=True,
        )
        res = ingest_incident_report(
            incident_type=Incident.IncidentType.MEDICAL,
            description="Second hiker confirms minor ankle sprain at Trail 5 entrance.",
            latitude=33.7011,
            longitude=73.0511,
            reported_urgency=Incident.Severity.MEDIUM,
            is_demo_data=True,
            run_auto_agents=True,
        )
        sim_team.refresh_from_db()
        res.incident.refresh_from_db()
        self.assertEqual(sim_team.availability_status, RescueTeam.AvailabilityStatus.ASSIGNED)
        self.assertEqual(res.incident.status, Incident.Status.IN_PROGRESS)
        self.assertTrue(
            TeamAssignment.objects.filter(
                incident=res.incident, team=sim_team, is_auto_assigned=True, is_simulation=True
            ).exists()
        )

        # Operational overview endpoint returns recent automated decisions
        overview = self.client.get("/api/v1/ai/overview/")
        self.assertEqual(overview.status_code, 200)
        self.assertGreaterEqual(overview.json()["counts"]["auto_allocations"], 1)
