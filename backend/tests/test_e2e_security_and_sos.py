"""Automated security, E2E encryption, device identity, relay-chain, and SOS priority tests."""

import base64
import json
import os
import uuid
from datetime import timedelta

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from django.contrib.auth.models import Group, User
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core.alert_crypto import get_public_key_spki_b64, verify_alert_signature
from core.auth import ADMIN_GROUP, CITIZEN_GROUP
from core.e2e_crypto import (
    E2E_PROTOCOL_VERSION,
    _load_backend_rsa_private_key,
    aes_256_gcm_encrypt,
    build_canonical_citizen_envelope,
    build_canonical_relay_hop,
    get_backend_rsa_key_id,
    get_backend_rsa_public_key_spki_b64,
    rsa_oaep_encrypt_aes_key,
    sha256_hex,
)
from incidents.models import Incident, IncidentStatusHistory
from synchronization.models import OfflineSyncRecord


def _gen_ecdsa_p256_keypair():
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_der = priv.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv, base64.b64encode(pub_der).decode("ascii")


def _sign_ecdsa(priv, canonical: str) -> str:
    sig = priv.sign(canonical.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
    return base64.b64encode(sig).decode("ascii")


class E2ESecurityAndSosPriorityTests(APITestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._orig_rsa_env = os.environ.get("AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM")
        cls._orig_prev_rsa_env = os.environ.get("AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM")
        cls._test_rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        cls._test_rsa_pem = cls._test_rsa_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")
        os.environ["AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM"] = cls._test_rsa_pem
        os.environ.pop("AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM", None)
        _load_backend_rsa_private_key.cache_clear()

    @classmethod
    def tearDownClass(cls):
        if cls._orig_rsa_env is None:
            os.environ.pop("AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM", None)
        else:
            os.environ["AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM"] = cls._orig_rsa_env
        if cls._orig_prev_rsa_env is None:
            os.environ.pop("AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM", None)
        else:
            os.environ["AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM"] = cls._orig_prev_rsa_env
        _load_backend_rsa_private_key.cache_clear()
        super().tearDownClass()

    def setUp(self):
        citizen_group, _ = Group.objects.get_or_create(name=CITIZEN_GROUP)
        admin_group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)

        self.ukasha = User.objects.create_user(
            username="ukasha_citizen",
            password="StrongPassword123!",
            first_name="Ukasha",
            last_name="Zia",
        )
        self.ukasha.groups.add(citizen_group)
        self.ukasha_token, _ = Token.objects.get_or_create(user=self.ukasha)

        self.relay_b = User.objects.create_user(
            username="relay_b_citizen",
            password="StrongPassword123!",
            first_name="Relay",
            last_name="Bravo",
        )
        self.relay_b.groups.add(citizen_group)
        self.relay_b_token, _ = Token.objects.get_or_create(user=self.relay_b)

        self.relay_c = User.objects.create_user(
            username="relay_c_gateway",
            password="StrongPassword123!",
            first_name="Relay",
            last_name="Charlie",
        )
        self.relay_c.groups.add(citizen_group)
        self.relay_c_token, _ = Token.objects.get_or_create(user=self.relay_c)

        self.admin = User.objects.create_user(
            username="aegis_admin_e2e",
            password="AdminPassword123!",
            is_staff=True,
        )
        self.admin.groups.add(admin_group)
        self.admin_token, _ = Token.objects.get_or_create(user=self.admin)

        self.ukasha_priv, self.ukasha_pub = _gen_ecdsa_p256_keypair()
        self.relay_b_priv, self.relay_b_pub = _gen_ecdsa_p256_keypair()
        self.ukasha_device_id = "android-ukasha-001"
        self.relay_b_device_id = "android-relayb-002"
        self.relay_c_device_id = "android-relayc-003"

        # Register Ukasha's & Relay B's device public keys through authenticated sessions
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.ukasha_token.key}")
        r1 = self.client.post(
            "/api/v1/auth/devices/register/",
            {
                "device_id": self.ukasha_device_id,
                "public_key_spki_b64": self.ukasha_pub,
                "device_label": "Ukasha Pixel",
            },
            format="json",
        )
        self.assertEqual(r1.status_code, 201)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.relay_b_token.key}")
        r2 = self.client.post(
            "/api/v1/auth/devices/register/",
            {
                "device_id": self.relay_b_device_id,
                "public_key_spki_b64": self.relay_b_pub,
                "device_label": "Relay B Phone",
            },
            format="json",
        )
        self.assertEqual(r2.status_code, 201)

    def _build_e2e_message(
        self,
        *,
        sender_user=None,
        sender_device_id=None,
        sender_priv=None,
        message_type="SOS_REPORT",
        incident_type="MEDICAL",
        description="Severe chest injury on 3rd floor, trapped behind debris.",
        reported_urgency="CRITICAL",
        expires_delta_hours=24,
        relay_hops=None,
    ) -> dict:
        user = sender_user or self.ukasha
        dev_id = sender_device_id or self.ukasha_device_id
        priv = sender_priv or self.ukasha_priv
        msg_id = str(uuid.uuid4())
        inc_id = str(uuid.uuid4())
        now = timezone.now()
        created_iso = now.isoformat()
        expires_iso = (now + timedelta(hours=expires_delta_hours)).isoformat()

        plaintext_obj = {
            "incident_type": incident_type,
            "description": description,
            "latitude": 33.6844,
            "longitude": 73.0479,
            "reported_urgency": reported_urgency,
            "reported_at": created_iso,
            "is_sos": message_type == "SOS_REPORT",
        }
        plaintext_bytes = json.dumps(plaintext_obj, separators=(",", ":")).encode("utf-8")
        payload_hash = sha256_hex(plaintext_bytes)

        aes_key = os.urandom(32)
        aad = f"{msg_id.lower()}|{dev_id}".encode("utf-8")
        iv_b64, ct_b64 = aes_256_gcm_encrypt(plaintext_bytes, aes_key, aad=aad)
        rsa_pub = get_backend_rsa_public_key_spki_b64()
        rsa_key_id = get_backend_rsa_key_id()
        wrapped_aes = rsa_oaep_encrypt_aes_key(aes_key, rsa_pub)

        canonical = build_canonical_citizen_envelope(
            protocol_version=E2E_PROTOCOL_VERSION,
            message_id=msg_id,
            original_user_id=user.id,
            original_device_id=dev_id,
            incident_id=inc_id,
            message_type=message_type,
            incident_category=incident_type,
            original_payload_hash=payload_hash,
            created_at=created_iso,
            expires_at=expires_iso,
        )
        sig = _sign_ecdsa(priv, canonical)

        return {
            "message_id": msg_id,
            "message_type": message_type,
            "sender_device_id": self.relay_c_device_id,
            "encrypted_envelope": {
                "protocol_version": E2E_PROTOCOL_VERSION,
                "message_id": msg_id,
                "original_user_id": user.id,
                "original_device_id": dev_id,
                "incident_id": inc_id,
                "message_type": message_type,
                "incident_category": incident_type,
                "original_payload_hash": payload_hash,
                "created_at": created_iso,
                "expires_at": expires_iso,
                "rsa_key_id": rsa_key_id,
                "wrapped_aes_key_rsa_oaep": wrapped_aes,
                "aes_iv_b64": iv_b64,
                "encrypted_payload_b64": ct_b64,
                "sender_signature_ecdsa": sig,
                "relay_hops": relay_hops or [],
            },
        }

    def test_crypto_keys_endpoint_returns_verified_signed_rsa_bundle(self):
        resp = self.client.get("/api/v1/crypto/keys/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["alert_public_key_spki_b64"], get_public_key_spki_b64())
        canonical = f"AEGIS-RSA-KEY-BUNDLE-V1|{data['rsa_key_id']}|{data['rsa_public_key_spki_b64']}"
        self.assertTrue(
            verify_alert_signature(
                canonical, data["bundle_signature_ecdsa"], data["alert_public_key_spki_b64"]
            )
        )

    def test_multi_hop_e2e_sos_preserves_original_sender_and_ciphertext_confidentiality(self):
        msg = self._build_e2e_message(
            incident_type="MEDICAL",
            description="Ukasha trapped with severe bleeding.",
        )
        # Ciphertext must NOT contain plaintext string (intermediate relays cannot read it)
        wire_str = json.dumps(msg)
        self.assertNotIn("severe bleeding", wire_str)
        self.assertNotIn("Ukasha trapped", wire_str)

        # Relay B appends its own signed relay metadata without touching original envelope
        now_iso = timezone.now().isoformat()
        hop_canonical = build_canonical_relay_hop(
            message_id=msg["message_id"],
            relay_device_id=self.relay_b_device_id,
            previous_hop=self.ukasha_device_id,
            hop_number=1,
            received_at=now_iso,
            forwarded_at=now_iso,
        )
        msg["encrypted_envelope"]["relay_hops"] = [
            {
                "relay_device_id": self.relay_b_device_id,
                "previous_hop": self.ukasha_device_id,
                "hop_number": 1,
                "received_at": now_iso,
                "forwarded_at": now_iso,
                "relay_signature_ecdsa": _sign_ecdsa(self.relay_b_priv, hop_canonical),
            }
        ]

        # Relay C (gateway) uploads using Relay C's auth token
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.relay_c_token.key}")
        resp = self.client.post("/api/v1/sync/batch/", {"messages": [msg]}, format="json")
        self.assertEqual(resp.status_code, 200)
        res = resp.json()["results"][0]
        self.assertEqual(res["processing_status"], "ACCEPTED")
        self.assertTrue(res["e2e_verified"])
        self.assertEqual(res["original_username"], self.ukasha.username)

        inc = Incident.objects.get(pk=res["incident_id"])
        # Original sender MUST be Ukasha, NOT Relay C!
        self.assertEqual(inc.created_by_id, self.ukasha.id)
        self.assertTrue(inc.is_sos)
        self.assertEqual(inc.severity, Incident.Severity.CRITICAL)
        self.assertGreaterEqual(inc.priority_score, 90)

        sync_rec = OfflineSyncRecord.objects.get(message_id=msg["message_id"])
        self.assertTrue(sync_rec.is_e2e_encrypted)
        self.assertTrue(sync_rec.signature_verified)
        self.assertEqual(sync_rec.original_user_id, self.ukasha.id)
        self.assertTrue(sync_rec.relay_chain[0]["relay_signature_verified"])

        # Replay of identical message_id returns DUPLICATE and does NOT create a second incident
        replay = self.client.post("/api/v1/sync/batch/", {"messages": [msg]}, format="json")
        self.assertEqual(replay.json()["results"][0]["processing_status"], "DUPLICATE")
        self.assertEqual(Incident.objects.filter(pk=inc.id).count(), 1)

    def test_impersonation_tampering_unregistered_revoked_and_expired_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.relay_c_token.key}")

        # 1. Relay replaces Ukasha's original_user_id with Relay B's user_id -> REJECTED
        impersonated = self._build_e2e_message()
        impersonated["encrypted_envelope"]["original_user_id"] = self.relay_b.id
        r = self.client.post("/api/v1/sync/batch/", {"messages": [impersonated]}, format="json")
        self.assertEqual(r.json()["results"][0]["processing_status"], "FAILED")

        # 2. Tampering with encrypted payload ciphertext -> REJECTED
        tampered_ct = self._build_e2e_message()
        raw_ct = bytearray(base64.b64decode(tampered_ct["encrypted_envelope"]["encrypted_payload_b64"]))
        raw_ct[0] ^= 0xFF
        tampered_ct["encrypted_envelope"]["encrypted_payload_b64"] = base64.b64encode(bytes(raw_ct)).decode("ascii")
        r = self.client.post("/api/v1/sync/batch/", {"messages": [tampered_ct]}, format="json")
        self.assertEqual(r.json()["results"][0]["processing_status"], "FAILED")

        # 3. Unregistered device cannot submit E2E message -> REJECTED
        rogue_priv, _ = _gen_ecdsa_p256_keypair()
        unreg = self._build_e2e_message(
            sender_device_id="android-rogue-999",
            sender_priv=rogue_priv,
        )
        r = self.client.post("/api/v1/sync/batch/", {"messages": [unreg]}, format="json")
        self.assertEqual(r.json()["results"][0]["processing_status"], "FAILED")

        # 4. Expired E2E message -> REJECTED
        expired = self._build_e2e_message(expires_delta_hours=-2)
        r = self.client.post("/api/v1/sync/batch/", {"messages": [expired]}, format="json")
        self.assertEqual(r.json()["results"][0]["processing_status"], "FAILED")

        # 5. Revoked device -> REJECTED
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.ukasha_token.key}")
        rev = self.client.post(
            f"/api/v1/auth/devices/{self.ukasha_device_id}/revoke/",
            {"reason": "Phone lost"},
            format="json",
        )
        self.assertEqual(rev.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.relay_c_token.key}")
        after_revoke = self._build_e2e_message()
        r = self.client.post("/api/v1/sync/batch/", {"messages": [after_revoke]}, format="json")
        self.assertEqual(r.json()["results"][0]["processing_status"], "FAILED")

    def test_sos_always_critical_while_normal_report_uses_rule_based_priority_and_admin_override_audited(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.ukasha_token.key}")

        # SOS with OTHER category MUST STILL be CRITICAL (>= 90), never downgraded to MEDIUM
        sos_resp = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "OTHER",
                "description": "Immediate life threat, need urgent extraction.",
                "latitude": 33.6844,
                "longitude": 73.0479,
                "reported_urgency": "MEDIUM",
                "is_emergency_sos": True,
            },
            format="json",
        )
        self.assertEqual(sos_resp.status_code, 201)
        sos_data = sos_resp.json()
        self.assertTrue(sos_data["is_sos"])
        self.assertEqual(sos_data["severity"], "CRITICAL")
        self.assertGreaterEqual(sos_data["priority_score"], 90)

        # Normal ordinary report MUST NOT be treated as Critical SOS
        normal_resp = self.client.post(
            "/api/v1/incidents/",
            {
                "incident_type": "OTHER",
                "description": "Broken streetlight on service road.",
                "latitude": 33.7100,
                "longitude": 73.0900,
                "reported_urgency": "LOW",
                "is_emergency_sos": False,
            },
            format="json",
        )
        self.assertEqual(normal_resp.status_code, 201)
        normal_data = normal_resp.json()
        self.assertFalse(normal_data["is_sos"])
        self.assertNotEqual(normal_data["severity"], "CRITICAL")

        # Admin severity override requires reason and records audit trail
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.admin_token.key}")
        bad_override = self.client.patch(
            f"/api/v1/incidents/{sos_data['id']}/status/",
            {"status": "VERIFIED", "severity": "HIGH", "reason": ""},
            format="json",
        )
        self.assertEqual(bad_override.status_code, 400)

        good_override = self.client.patch(
            f"/api/v1/incidents/{sos_data['id']}/status/",
            {
                "status": "VERIFIED",
                "severity": "HIGH",
                "reason": "Field officer confirmed caller is now safe.",
            },
            format="json",
        )
        self.assertEqual(good_override.status_code, 200)
        self.assertEqual(good_override.json()["severity"], "HIGH")
        hist = IncidentStatusHistory.objects.filter(incident_id=sos_data["id"]).first()
        self.assertIn("CRITICAL -> HIGH", hist.reason)
        self.assertEqual(hist.changed_by, self.admin.username)

        # Rejecting a pending recommendation transitions incident to REJECTED (inactive, preserved in DB)
        from incidents.models import RescueRecommendation
        rec = RescueRecommendation.objects.filter(incident_id=normal_data["id"]).first()
        self.assertIsNotNone(rec)
        rej = self.client.post(
            f"/api/v1/recommendations/{rec.id}/reject/",
            {"review_notes": "Duplicate / invalid field report.", "reject_incident": True},
            format="json",
        )
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["incident_status"], "REJECTED")
        inc_after = Incident.objects.get(pk=normal_data["id"])
        self.assertEqual(inc_after.status, Incident.Status.REJECTED)
        self.assertFalse(inc_after.is_active)

        # Weather endpoint returns explicit provider_status
        wx = self.client.get("/api/v1/monitoring/weather/?skip_auto_refresh=1")
        self.assertEqual(wx.status_code, 200)
        self.assertIn("provider_status", wx.json())
