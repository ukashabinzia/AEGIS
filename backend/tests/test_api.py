"""Comprehensive automated API, RBAC, Assignment, Sync, and Telemetry tests for AEGIS Backend."""

import uuid
from django.contrib.auth.models import Group, User
from django.test import TestCase
from rest_framework.test import APIClient

from core.auth import ADMIN_GROUP, CITIZEN_GROUP
from core.models import NetworkTelemetryEvent
from incidents.models import (
    Incident,
    IncidentReport,
    IncidentStatusHistory,
    RescueRecommendation,
    TeamAssignment,
)
from incidents.services.prioritization import calculate_incident_priority
from responders.models import RescueTeam
from responders.services import find_available_team_candidates
from synchronization.models import OfflineSyncRecord


class AegisBackendApiTests(TestCase):
    def setUp(self):
        self.admin_group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
        self.citizen_group, _ = Group.objects.get_or_create(name=CITIZEN_GROUP)

        self.admin_user = User.objects.create_user(
            username="admin_tester", password="AdminPassword!123", is_staff=True
        )
        self.admin_user.groups.add(self.admin_group)

        self.citizen_a = User.objects.create_user(
            username="citizen_alice", password="CitizenPassword!123"
        )
        self.citizen_a.groups.add(self.citizen_group)

        self.citizen_b = User.objects.create_user(
            username="citizen_bilal", password="CitizenPassword!123"
        )
        self.citizen_b.groups.add(self.citizen_group)

        self.client = APIClient()
        self.client.force_authenticate(user=self.admin_user)

    def test_health_endpoint(self):
        anon = APIClient()
        response = anon.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["database"], "connected")

    def test_auth_login_role_enforcement_and_citizen_ownership_isolation(self):
        # Unauthenticated cannot read private incidents
        anon = APIClient()
        self.assertEqual(anon.get("/api/v1/incidents/").status_code, 403)

        # Unauthenticated CRITICAL SOS fallback is allowed (life-safety)
        sos_res = anon.post(
            "/api/v1/incidents/",
            {
                "incident_type": "MEDICAL",
                "description": "Emergency SOS without login.",
                "latitude": 33.6844,
                "longitude": 73.0479,
                "reported_urgency": "CRITICAL",
                "is_emergency_sos": True,
            },
            format="json",
        )
        self.assertEqual(sos_res.status_code, 201)

        # Citizen A logs in through citizen endpoint and submits an incident
        c_client = APIClient()
        login_bad = c_client.post(
            "/api/v1/auth/login/",
            {
                "username": "citizen_alice",
                "password": "CitizenPassword!123",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(login_bad.status_code, 403)

        login_ok = c_client.post(
            "/api/v1/auth/login/",
            {
                "username": "citizen_alice",
                "password": "CitizenPassword!123",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(login_ok.status_code, 200)
        self.assertEqual(login_ok.json()["role"], "CITIZEN")

        c_client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FLOOD",
                "description": "Alice private flood report.",
                "latitude": 33.6910,
                "longitude": 73.0210,
                "reported_urgency": "HIGH",
            },
            format="json",
        )

        # Citizen A cannot access admin-only endpoints
        self.assertEqual(c_client.get("/api/v1/teams/").status_code, 403)
        self.assertEqual(c_client.get("/api/v1/recommendations/").status_code, 403)
        self.assertEqual(c_client.get("/api/v1/ai/overview/").status_code, 403)

        # Citizen A sees ONLY her own incident, not the guest SOS
        alice_list = c_client.get("/api/v1/incidents/")
        self.assertEqual(alice_list.status_code, 200)
        self.assertEqual(alice_list.json()["count"], 1)
        self.assertIn("Alice", alice_list.json()["results"][0]["description"])

        # Citizen B sees ZERO incidents (cannot view Alice's private incident)
        b_client = APIClient()
        b_client.force_authenticate(user=self.citizen_b)
        bilal_list = b_client.get("/api/v1/incidents/")
        self.assertEqual(bilal_list.status_code, 200)
        self.assertEqual(bilal_list.json()["count"], 0)

    def test_newly_registered_citizen_login_refresh_persistence_and_logout(self):
        # Scenario G & I: Register -> Logout -> Login -> Survive page refresh -> Logout invalidates session
        browser = APIClient()

        reg_res = browser.post(
            "/api/v1/auth/register/",
            {
                "username": "new_citizen_zara",
                "password": "StrongPassword!2026",
                "full_name": "Zara Citizen",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201)
        self.assertTrue(reg_res.json()["is_authenticated"])
        self.assertTrue(bool(reg_res.json().get("csrf_token")))

        # Logout and log back in with newly registered credentials
        logout1 = browser.post("/api/v1/auth/logout/")
        self.assertEqual(logout1.status_code, 200)
        self.assertFalse(browser.get("/api/v1/auth/me/").json()["is_authenticated"])

        login_res = browser.post(
            "/api/v1/auth/login/",
            {
                "username": "new_citizen_zara",
                "password": "StrongPassword!2026",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.json()["is_authenticated"])
        self.assertEqual(login_res.json()["role"], "CITIZEN")
        self.assertTrue(bool(login_res.json().get("csrf_token")))

        # Simulate page refresh: subsequent GET /auth/me/ and GET /incidents/ preserve session
        me_after_refresh = browser.get("/api/v1/auth/me/")
        self.assertEqual(me_after_refresh.status_code, 200)
        self.assertTrue(me_after_refresh.json()["is_authenticated"])
        self.assertEqual(me_after_refresh.json()["user"]["username"], "new_citizen_zara")
        self.assertEqual(browser.get("/api/v1/incidents/").status_code, 200)

        # Scenario I: Logout invalidates session completely
        logout2 = browser.post("/api/v1/auth/logout/")
        self.assertEqual(logout2.status_code, 200)
        self.assertFalse(browser.get("/api/v1/auth/me/").json()["is_authenticated"])
        self.assertEqual(browser.get("/api/v1/incidents/").status_code, 403)

    def test_valid_incident_creation_and_prioritization(self):
        payload = {
            "incident_type": "FLOOD",
            "description": "Flash flood water entering homes in Sector F-10.",
            "latitude": 33.6938,
            "longitude": 73.0126,
            "reported_urgency": "CRITICAL",
            "source": "ONLINE",
        }
        response = self.client.post("/api/v1/incidents/", payload, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["incident_type"], "FLOOD")
        self.assertEqual(data["report_count"], 1)
        self.assertFalse(data["duplicate_clustered"])
        self.assertGreaterEqual(data["priority_score"], 70)
        # Automated 5-agent analysis ran automatically on ingest!
        self.assertGreaterEqual(len(data["ai_analyses"]), 1)

    def test_invalid_coordinates_rejected(self):
        res1 = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FIRE",
                "description": "Invalid latitude test.",
                "latitude": 120.5,
                "longitude": 73.05,
            },
            format="json",
        )
        self.assertEqual(res1.status_code, 400)
        self.assertIn("latitude", res1.json())

        res2 = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FIRE",
                "description": "Invalid longitude test.",
                "latitude": 33.68,
                "longitude": -210.0,
            },
            format="json",
        )
        self.assertEqual(res2.status_code, 400)
        self.assertIn("longitude", res2.json())

    def test_incident_listing_and_filtering(self):
        self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FLOOD",
                "description": "Flood in G-9",
                "latitude": 33.6884,
                "longitude": 73.0355,
                "reported_urgency": "CRITICAL",
            },
            format="json",
        )
        self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "MEDICAL",
                "description": "Medical emergency in I-8",
                "latitude": 33.6660,
                "longitude": 73.0745,
                "reported_urgency": "LOW",
            },
            format="json",
        )
        self.assertEqual(self.client.get("/api/v1/incidents/").json()["count"], 2)
        res_flood = self.client.get("/api/v1/incidents/?incident_type=FLOOD")
        self.assertEqual(res_flood.json()["count"], 1)

    def test_duplicate_incident_detection_within_150m(self):
        first = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FLOOD",
                "description": "First flood report on Street 10",
                "latitude": 33.68840,
                "longitude": 73.03550,
                "reported_urgency": "HIGH",
            },
            format="json",
        )
        self.assertEqual(first.status_code, 201)
        first_id = first.json()["id"]
        first_score = first.json()["priority_score"]

        second = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FLOOD",
                "description": "Second corroborating flood report nearby",
                "latitude": 33.68890,
                "longitude": 73.03580,
                "reported_urgency": "CRITICAL",
            },
            format="json",
        )
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["duplicate_clustered"])
        self.assertEqual(second.json()["id"], first_id)
        self.assertEqual(second.json()["report_count"], 2)
        self.assertGreater(second.json()["priority_score"], first_score)
        self.assertEqual(Incident.objects.count(), 1)
        self.assertEqual(IncidentReport.objects.count(), 2)

    def test_incident_status_update_uses_authenticated_admin_identity(self):
        created = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "FIRE",
                "description": "Small fire in warehouse",
                "latitude": 33.6685,
                "longitude": 73.0712,
                "reported_urgency": "HIGH",
            },
            format="json",
        ).json()
        incident_id = created["id"]

        patch_res = self.client.patch(
            f"/api/v1/incidents/{incident_id}/status/",
            {"status": "RESOLVED", "reason": "Fire extinguished."},
            format="json",
        )
        self.assertEqual(patch_res.status_code, 200)
        latest_history = IncidentStatusHistory.objects.filter(
            incident_id=incident_id
        ).first()
        # Identity comes strictly from authenticated backend user
        self.assertEqual(latest_history.changed_by, "admin_tester")
        self.assertEqual(latest_history.new_status, "RESOLVED")

    def test_duplicate_offline_message_idempotency(self):
        msg_id = str(uuid.uuid4())
        batch = {
            "messages": [
                {
                    "message_id": msg_id,
                    "message_type": "SOS_REPORT",
                    "sender_device_id": "android-device-01",
                    "payload": {
                        "incident_type": "MEDICAL",
                        "description": "Offline SOS: injured hiker near Trail 3.",
                        "latitude": 33.7420,
                        "longitude": 73.0780,
                        "reported_urgency": "HIGH",
                    },
                }
            ]
        }

        res1 = self.client.post("/api/v1/sync/batch/", batch, format="json")
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res1.json()["summary"]["accepted"], 1)

        res2 = self.client.post("/api/v1/sync/batch/", batch, format="json")
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["summary"]["duplicates"], 1)
        self.assertEqual(Incident.objects.count(), 1)

    def test_batch_sync_mixed_valid_invalid_and_safe_retry(self):
        valid_id = str(uuid.uuid4())
        retryable_id = str(uuid.uuid4())

        res = self.client.post(
            "/api/v1/sync/batch/",
            {
                "messages": [
                    {
                        "message_id": valid_id,
                        "message_type": "SOS_REPORT",
                        "sender_device_id": "relay-phone-a",
                        "payload": {
                            "incident_type": "LANDSLIDE",
                            "description": "Road blocked by landslide.",
                            "latitude": 33.7462,
                            "longitude": 73.1785,
                            "reported_urgency": "HIGH",
                        },
                    },
                    {
                        "message_id": retryable_id,
                        "message_type": "SOS_REPORT",
                        "sender_device_id": "relay-phone-b",
                        "payload": {
                            "incident_type": "FLOOD",
                            "description": "Bad GPS test.",
                            "latitude": 999.0,
                            "longitude": 73.05,
                        },
                    },
                ]
            },
            format="json",
        )
        self.assertEqual(res.json()["summary"]["accepted"], 1)
        self.assertEqual(res.json()["summary"]["failed"], 1)
        self.assertEqual(
            OfflineSyncRecord.objects.get(message_id=retryable_id).processing_status,
            "FAILED",
        )

        retry_res = self.client.post(
            "/api/v1/sync/batch/",
            {
                "messages": [
                    {
                        "message_id": retryable_id,
                        "message_type": "SOS_REPORT",
                        "sender_device_id": "relay-phone-b",
                        "payload": {
                            "incident_type": "FLOOD",
                            "description": "Corrected GPS flood report.",
                            "latitude": 33.6844,
                            "longitude": 73.0479,
                            "reported_urgency": "CRITICAL",
                        },
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(retry_res.json()["summary"]["accepted"], 1)

    def test_team_assignment_lifecycle_and_completion_releases_team(self):
        team_res = self.client.post(
            "/api/v1/teams/",
            {
                "team_code": "TEST-FLOOD-01",
                "name": "Test Flood Boat Unit",
                "team_type": "FLOOD_BOAT",
                "availability_status": "AVAILABLE",
                "current_latitude": 33.6938,
                "current_longitude": 73.0126,
                "personnel_count": 5,
            },
            format="json",
        )
        self.assertEqual(team_res.status_code, 201)
        team = RescueTeam.objects.get(team_code="TEST-FLOOD-01")
        self.assertEqual(len(find_available_team_candidates(33.6884, 73.0355, "FLOOD")), 1)

        incident = Incident.objects.create(
            incident_type=Incident.IncidentType.FLOOD,
            description="Test flood incident",
            latitude=33.6884,
            longitude=73.0355,
            severity=Incident.Severity.CRITICAL,
            priority_score=85,
        )
        rec = RescueRecommendation.objects.create(
            incident=incident,
            recommended_team=team,
            recommendation_text="Assign Test Flood Boat Unit",
            priority=Incident.Severity.CRITICAL,
            rationale="Nearest available flood boat team.",
        )

        # Approval without assign_team does NOT dispatch
        approve_res = self.client.post(
            f"/api/v1/recommendations/{rec.id}/approve/",
            {"review_notes": "Approved for staging."},
            format="json",
        )
        self.assertEqual(approve_res.status_code, 200)
        rec.refresh_from_db()
        team.refresh_from_db()
        self.assertEqual(rec.reviewed_by, "admin_tester")
        self.assertEqual(team.availability_status, RescueTeam.AvailabilityStatus.AVAILABLE)

        # Explicit assignment marks team ASSIGNED and removes from available pool
        assign_res = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(incident.id), "team_id": str(team.id)},
            format="json",
        )
        self.assertEqual(assign_res.status_code, 201)
        assignment_id = assign_res.json()["id"]
        team.refresh_from_db()
        self.assertEqual(team.availability_status, RescueTeam.AvailabilityStatus.ASSIGNED)
        self.assertEqual(len(find_available_team_candidates(33.6884, 73.0355, "FLOOD")), 0)

        # Completing assignment resolves incident and releases team back to AVAILABLE
        complete_res = self.client.post(
            f"/api/v1/assignments/{assignment_id}/complete/",
            {"notes": "Evacuation completed safely."},
            format="json",
        )
        self.assertEqual(complete_res.status_code, 200)
        team.refresh_from_db()
        incident.refresh_from_db()
        self.assertEqual(team.availability_status, RescueTeam.AvailabilityStatus.AVAILABLE)
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertEqual(
            TeamAssignment.objects.get(pk=assignment_id).status,
            TeamAssignment.AssignmentStatus.COMPLETED,
        )

    def test_public_network_telemetry_separates_simulation_and_live_device(self):
        anon = APIClient()
        res_proto = anon.get("/api/v1/network/protocol/")
        self.assertEqual(res_proto.status_code, 200)
        self.assertEqual(res_proto.json()["protocol_version"], "AEGIS-DTN-1.0")

        anon.post(
            "/api/v1/network/telemetry/",
            {
                "event_scope": "SIMULATION",
                "device_id": "sim-node-a",
                "event_type": "SOS_CREATED",
                "detail": "Network Lab test event",
            },
            format="json",
        )
        anon.post(
            "/api/v1/network/telemetry/",
            {
                "event_scope": "LIVE_DEVICE",
                "device_id": "android-pixel-01",
                "event_type": "PEER_RELAY_ACK",
                "detail": "Nearby Connections relay ack",
            },
            format="json",
        )

        sim_only = anon.get("/api/v1/network/telemetry/?event_scope=SIMULATION").json()
        live_only = anon.get("/api/v1/network/telemetry/?event_scope=LIVE_DEVICE").json()
        self.assertEqual(sim_only["count"], 1)
        self.assertEqual(live_only["count"], 1)
        self.assertEqual(NetworkTelemetryEvent.objects.count(), 2)
        # Telemetry must NEVER create operational incidents
        self.assertEqual(Incident.objects.count(), 0)

    def test_deterministic_priority_scoring_rules(self):
        active_high = calculate_incident_priority(
            incident_type="STRUCTURAL_COLLAPSE",
            reported_urgency="CRITICAL",
            report_count=3,
            is_active=True,
        )
        self.assertEqual(active_high.severity, "CRITICAL")
        self.assertEqual(active_high.score, 90)

    def test_mobile_token_auth_sync_identity_and_logout_revocation(self):
        mobile = APIClient()
        reg_res = mobile.post(
            "/api/v1/auth/mobile/register/",
            {
                "username": "mobile_citizen_01",
                "password": "StrongPassword!2026",
                "full_name": "Bilal Khan",
                "email": "bilal@example.com",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201)
        token = reg_res.json()["token"]
        self.assertTrue(len(token) >= 20)

        mobile.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        me_res = mobile.get("/api/v1/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertTrue(me_res.json()["is_authenticated"])
        self.assertEqual(me_res.json()["role"], "CITIZEN")

        # Citizen token cannot access admin-only endpoints
        self.assertEqual(mobile.get("/api/v1/teams/").status_code, 403)

        # Authenticated /sync/batch/ binds citizen identity to incident
        msg_id = str(uuid.uuid4())
        sync_res = mobile.post(
            "/api/v1/sync/batch/",
            {
                "messages": [
                    {
                        "message_id": msg_id,
                        "message_type": "SOS_REPORT",
                        "sender_device_id": "android-phone-a",
                        "payload": {
                            "incident_type": "FLOOD",
                            "description": "Water entering ground floor, family trapped.",
                            "latitude": 33.6844,
                            "longitude": 73.0479,
                            "reported_urgency": "CRITICAL",
                        },
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(sync_res.status_code, 200)
        inc_id = sync_res.json()["results"][0]["incident_id"]
        detail = self.client.get(f"/api/v1/incidents/{inc_id}/").json()
        self.assertEqual(detail["citizen_name"], "Bilal Khan")
        self.assertEqual(detail["citizen_username"], "mobile_citizen_01")

        # Logout revokes token server-side
        out_res = mobile.post("/api/v1/auth/mobile/logout/", {}, format="json")
        self.assertEqual(out_res.status_code, 200)
        self.assertIn(mobile.get("/api/v1/auth/me/").status_code, (401, 403))

    def test_admin_signed_alert_publication_verification_and_receipts(self):
        # Admin publishes signed INTERNAL_ALERT
        pub_res = self.client.post(
            "/api/v1/monitoring/alerts/",
            {
                "title": "Flash Flood Warning — Sector F-8",
                "hazard_type": "FLASH_FLOOD",
                "severity": "EMERGENCY",
                "affected_area": "Sector F-8 Nullah Corridor",
                "description": "Evacuate low-lying basements immediately.",
            },
            format="json",
        )
        self.assertEqual(pub_res.status_code, 201)
        alert = pub_res.json()
        self.assertEqual(alert["record_classification"], "INTERNAL_ALERT")
        self.assertEqual(len(alert["signature_hmac"]), 64)
        self.assertTrue(len(alert["signature_ecdsa"]) > 40)

        # Public key endpoint returns X.509 SPKI public key (never private key)
        anon = APIClient()
        pk_res = anon.get("/api/v1/monitoring/alerts/public-key/")
        self.assertEqual(pk_res.status_code, 200)
        self.assertEqual(pk_res.json()["algorithm"], "SHA256withECDSA")
        self.assertTrue(len(pk_res.json()["public_key_spki_b64"]) > 60)

        # Verify valid vs tampered ECDSA signature
        ok_ecdsa = anon.post(
            "/api/v1/monitoring/alerts/verify/",
            {"alert_id": alert["id"], "signature_ecdsa": alert["signature_ecdsa"]},
            format="json",
        )
        self.assertTrue(ok_ecdsa.json()["verified"])
        bad_ecdsa = anon.post(
            "/api/v1/monitoring/alerts/verify/",
            {"alert_id": alert["id"], "signature_ecdsa": "AAAA"},
            format="json",
        )
        self.assertFalse(bad_ecdsa.json()["verified"])

        # Verify valid vs tampered HMAC signature
        ok_verify = anon.post(
            "/api/v1/monitoring/alerts/verify/",
            {"alert_id": alert["id"], "signature_hmac": alert["signature_hmac"]},
            format="json",
        )
        self.assertTrue(ok_verify.json()["verified"])
        bad_verify = anon.post(
            "/api/v1/monitoring/alerts/verify/",
            {"alert_id": alert["id"], "signature_hmac": "0" * 64},
            format="json",
        )
        self.assertFalse(bad_verify.json()["verified"])

        # Record offline peer receipt and confirm delivery summary updates
        rx_res = anon.post(
            f"/api/v1/monitoring/alerts/{alert['id']}/receipt/",
            {
                "device_id": "android-phone-a",
                "via_peer_device_id": "android-phone-b",
                "event_type": "ALERT_PEER_RECEIVED",
                "hop_count": 1,
                "detail": "Received offline via Nearby Connections.",
            },
            format="json",
        )
        self.assertEqual(rx_res.status_code, 201)
        listed = anon.get("/api/v1/monitoring/alerts/").json()["results"]
        self.assertEqual(listed[0]["delivery_summary"]["peer_received"], 1)

    def test_cors_preflight_allows_configured_origin_and_blocks_unknown(self):
        from django.test import override_settings

        allowed = "https://aegis-frontend.onrender.com"
        unknown = "https://untrusted.example.com"
        anon = APIClient()

        with override_settings(CORS_ALLOWED_ORIGINS=[allowed]):
            ok_opt = anon.options(
                "/api/v1/auth/login/",
                HTTP_ORIGIN=allowed,
                HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-csrftoken",
            )
            self.assertEqual(ok_opt.status_code, 200)
            self.assertEqual(ok_opt["Access-Control-Allow-Origin"], allowed)
            self.assertEqual(ok_opt["Access-Control-Allow-Credentials"], "true")

            bad_opt = anon.options(
                "/api/v1/auth/login/",
                HTTP_ORIGIN=unknown,
                HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-csrftoken",
            )
            self.assertNotIn("Access-Control-Allow-Origin", bad_opt)

    def test_emergency_station_crud_validation_safe_delete_and_rbac(self):
        # Unauthenticated / Citizen blocked
        anon = APIClient()
        self.assertIn(anon.get("/api/v1/stations/").status_code, (401, 403))

        # Invalid coordinates rejected
        bad_res = self.client.post(
            "/api/v1/stations/",
            {
                "name": "Invalid Station",
                "station_type": "FIRE",
                "address": "Sector G-9",
                "latitude": 120.0,
                "longitude": 73.0,
            },
            format="json",
        )
        self.assertEqual(bad_res.status_code, 400)

        # Admin creates valid station
        create_res = self.client.post(
            "/api/v1/stations/",
            {
                "name": "Central Rescue Station",
                "station_type": "RESCUE",
                "address": "Main Boulevard, Sector G-9",
                "latitude": 33.6911,
                "longitude": 73.0355,
                "contact_number": "1122",
                "available_resources": "2 rescue boats, 1 ambulance",
                "capacity": 12,
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        station_id = create_res.json()["id"]
        self.assertTrue(create_res.json()["is_active"])

        # Edit and toggle active/inactive
        patch_res = self.client.patch(
            f"/api/v1/stations/{station_id}/",
            {"capacity": 16, "station_type": "MEDICAL"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["capacity"], 16)

        toggle_res = self.client.post(f"/api/v1/stations/{station_id}/toggle/", {}, format="json")
        self.assertEqual(toggle_res.status_code, 200)
        self.assertFalse(toggle_res.json()["is_active"])
        self.assertEqual(toggle_res.json()["operational_status"], "INACTIVE")

        # Safe delete blocked when a rescue team references the station
        from responders.models import EmergencyStation
        st_obj = EmergencyStation.objects.get(pk=station_id)
        team = RescueTeam.objects.create(
            team_code="LINKED-01",
            name="Linked Team",
            team_type=RescueTeam.TeamType.MEDICAL_EMT,
            current_latitude=33.6911,
            current_longitude=73.0355,
            station=st_obj,
        )
        del_blocked = self.client.delete(f"/api/v1/stations/{station_id}/")
        self.assertEqual(del_blocked.status_code, 409)

        # Unlink team -> safe delete succeeds
        team.station = None
        team.save()
        del_ok = self.client.delete(f"/api/v1/stations/{station_id}/")
        self.assertEqual(del_ok.status_code, 200)

    def test_superuser_admin_user_management_privilege_guards_password_hashing_and_audit(self):
        from django.contrib.auth.models import User
        from core.models import AdminAuditLog

        # Regular staff admin (non-superuser) must be forbidden (403)
        self.assertFalse(self.admin_user.is_superuser)
        self.assertEqual(self.client.get("/api/v1/admin/users/").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/users/",
                {
                    "username": "unauthorized_admin",
                    "email": "no@example.com",
                    "password": "StrongPassword!2026",
                },
                format="json",
            ).status_code,
            403,
        )

        # Authenticate as superuser
        su = User.objects.create_superuser(
            username="root_commander",
            email="root@aegis.local",
            password="RootSuperPassword!2026",
        )
        su_client = APIClient()
        su_client.force_authenticate(user=su)

        # Create a new Admin account
        create_res = su_client.post(
            "/api/v1/admin/users/",
            {
                "username": "ops_dispatcher_2",
                "full_name": "Sara Commander",
                "email": "sara@aegis.local",
                "password": "K9#vQm7!xP2@zL8w",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        body = create_res.json()
        self.assertEqual(body["username"], "ops_dispatcher_2")
        self.assertTrue(body["is_staff"])
        self.assertFalse(body["is_superuser"])
        # Never return password or hash in API response
        self.assertNotIn("password", body)

        created_user = User.objects.get(username="ops_dispatcher_2")
        self.assertTrue(created_user.password.startswith("pbkdf2_sha256$"))
        self.assertTrue(created_user.check_password("K9#vQm7!xP2@zL8w"))

        # Prevent accidental deactivation of the last active superuser
        su_deact = su_client.post(f"/api/v1/admin/users/{su.id}/toggle-active/", {}, format="json")
        self.assertEqual(su_deact.status_code, 400)

        # Reset password & verify old password fails while new password succeeds
        reset_res = su_client.post(
            f"/api/v1/admin/users/{created_user.id}/reset-password/",
            {"new_password": "R4$tBn9!yW6@mH3q"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, 200)

        login_client = APIClient()
        old_login = login_client.post(
            "/api/v1/auth/login/",
            {"username": "ops_dispatcher_2", "password": "K9#vQm7!xP2@zL8w", "expected_role": "ADMIN"},
            format="json",
        )
        self.assertEqual(old_login.status_code, 401)
        new_login = login_client.post(
            "/api/v1/auth/login/",
            {"username": "ops_dispatcher_2", "password": "R4$tBn9!yW6@mH3q", "expected_role": "ADMIN"},
            format="json",
        )
        self.assertEqual(new_login.status_code, 200)

        # Verify audit trail recorded creation and password reset
        actions = list(AdminAuditLog.objects.values_list("action", flat=True))
        self.assertIn("ADMIN_CREATED", actions)
        self.assertIn("PASSWORD_RESET", actions)

    def test_multi_team_station_independent_availability_inactive_guard_and_multi_deploy(self):
        # 1. Create one active station
        st_res = self.client.post(
            "/api/v1/stations/",
            {
                "name": "Central Emergency Station",
                "station_type": "RESCUE",
                "address": "Sector G-9 Islamabad",
                "latitude": 33.6911,
                "longitude": 73.0355,
            },
            format="json",
        )
        self.assertEqual(st_res.status_code, 201)
        station_id = st_res.json()["id"]

        # 2. Add 4 teams to the SAME station (multiple categories + multiple teams of same category)
        t1 = self.client.post(
            "/api/v1/teams/",
            {"team_code": "AMB-01", "name": "Ambulance 1", "team_type": "MEDICAL_EMT", "station": station_id},
            format="json",
        )
        t2 = self.client.post(
            "/api/v1/teams/",
            {"team_code": "AMB-02", "name": "Ambulance 2", "team_type": "MEDICAL_EMT", "station": station_id},
            format="json",
        )
        t3 = self.client.post(
            "/api/v1/teams/",
            {"team_code": "FIRE-01", "name": "Fire Engine 1", "team_type": "FIRE_RESCUE", "station": station_id},
            format="json",
        )
        t4 = self.client.post(
            "/api/v1/teams/",
            {"team_code": "DIS-01", "name": "Disaster Unit 1", "team_type": "DISASTER_RESPONSE", "station": station_id},
            format="json",
        )
        self.assertEqual([t1.status_code, t2.status_code, t3.status_code, t4.status_code], [201, 201, 201, 201])
        t1_id, t2_id, t3_id, t4_id = t1.json()["id"], t2.json()["id"], t3.json()["id"], t4.json()["id"]

        # Station counters reflect all 4 teams available
        st_detail = self.client.get(f"/api/v1/stations/{station_id}/").json()
        self.assertEqual(st_detail["total_teams"], 4)
        self.assertEqual(st_detail["available_teams"], 4)
        self.assertEqual(st_detail["deployed_teams"], 0)

        # 3. Deploy t1 and t3 (multi-team deployment) to one fire incident
        inc = Incident.objects.create(
            incident_type=Incident.IncidentType.FIRE,
            description="Warehouse fire with injuries",
            latitude=33.692,
            longitude=73.036,
            severity=Incident.Severity.CRITICAL,
            priority_score=90,
        )
        a1 = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(inc.id), "team_id": t1_id, "notes": "Medical support"},
            format="json",
        )
        self.assertEqual(a1.status_code, 201)
        self.assertEqual(a1.json()["station_name"], "Central Emergency Station")

        # Deploying t1 again while unavailable must fail (400)
        dup = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(inc.id), "team_id": t1_id},
            format="json",
        )
        self.assertEqual(dup.status_code, 400)

        # Independent availability: t2, t3, t4 remain AVAILABLE at the same station
        st_mid = self.client.get(f"/api/v1/stations/{station_id}/").json()
        self.assertEqual(st_mid["available_teams"], 3)
        self.assertEqual(st_mid["deployed_teams"], 1)

        # Deploy second team (t3) to the SAME incident
        a2 = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(inc.id), "team_id": t3_id, "notes": "Primary fire suppression"},
            format="json",
        )
        self.assertEqual(a2.status_code, 201)
        inc_detail = self.client.get(f"/api/v1/incidents/{inc.id}/").json()
        self.assertEqual(len(inc_detail["active_assignments"]), 2)

        # 4. Deactivating station prevents deploying remaining available team t2
        self.client.post(f"/api/v1/stations/{station_id}/toggle/", {}, format="json")
        blocked = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(inc.id), "team_id": t2_id},
            format="json",
        )
        self.assertEqual(blocked.status_code, 400)
        # Candidate lookup also excludes inactive station teams
        self.assertEqual(len(find_available_team_candidates(33.692, 73.036, "MEDICAL")), 0)

        # 5. Releasing t1 keeps incident IN_PROGRESS because t3 is still deployed
        rel1 = self.client.post(f"/api/v1/assignments/{a1.json()['id']}/complete/", {}, format="json")
        self.assertEqual(rel1.status_code, 200)
        inc.refresh_from_db()
        self.assertEqual(inc.status, Incident.Status.IN_PROGRESS)
        self.assertEqual(RescueTeam.objects.get(pk=t1_id).availability_status, RescueTeam.AvailabilityStatus.AVAILABLE)

        # 6. Safe delete blocked on team with assignment history (409), allowed on unused t4 (200)
        self.assertEqual(self.client.delete(f"/api/v1/teams/{t1_id}/").status_code, 409)
        self.assertEqual(self.client.delete(f"/api/v1/teams/{t4_id}/").status_code, 200)

        # 7. Releasing last active team (t3) resolves the incident
        rel2 = self.client.post(f"/api/v1/assignments/{a2.json()['id']}/complete/", {}, format="json")
        self.assertEqual(rel2.status_code, 200)
        inc.refresh_from_db()
        self.assertEqual(inc.status, Incident.Status.RESOLVED)

        # 8. Unauthenticated / non-admin cannot assign teams
        anon = APIClient()
        self.assertIn(
            anon.post("/api/v1/assignments/", {"incident_id": str(inc.id), "team_id": t1_id}, format="json").status_code,
            (401, 403),
        )

        # 9. Regression: standalone team (station=None) serializes cleanly and select_for_update uses of=("self",)
        qs = RescueTeam.objects.select_for_update(of=("self",)).select_related("station")
        self.assertEqual(qs.query.select_for_update_of, ("self",))
        standalone = RescueTeam.objects.create(
            team_code="MOBILE-01",
            name="Mobile Unit 1",
            team_type=RescueTeam.TeamType.GENERAL_RESPONSE,
            current_latitude=33.69,
            current_longitude=73.03,
            station=None,
        )
        inc2 = Incident.objects.create(
            incident_type=Incident.IncidentType.OTHER,
            description="Standalone unit dispatch check",
            latitude=33.69,
            longitude=73.03,
            severity=Incident.Severity.HIGH,
            priority_score=70,
        )
        res_standalone = self.client.post(
            "/api/v1/assignments/",
            {"incident_id": str(inc2.id), "team_id": str(standalone.id)},
            format="json",
        )
        self.assertEqual(res_standalone.status_code, 201)
        self.assertEqual(res_standalone.json()["station_name"], "")
        self.assertIsNone(res_standalone.json()["station_id"])
