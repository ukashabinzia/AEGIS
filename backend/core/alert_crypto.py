"""Asymmetric ECDSA (P-256 / SHA256withECDSA) signing & verification for AEGIS Emergency Alerts.

- The private key remains strictly on the backend (loaded from AEGIS_ALERT_PRIVATE_KEY_PEM
  in production, or deterministically derived from AEGIS_ALERT_SIGNING_KEY for local dev/tests).
- Only the X.509 SPKI public key is exposed to Android clients for offline cryptographic verification.
"""

import base64
import hashlib
import os
from datetime import datetime, timezone
from functools import lru_cache

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings


def normalize_utc_epoch_seconds(iso_timestamp: str) -> str:
    """Normalize ISO-8601 timestamps ('Z' or '+00:00', with or without micros) to UTC epoch seconds."""
    raw = str(iso_timestamp).strip()
    if not raw:
        return ""
    if raw.isdigit():
        return raw
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return str(int(parsed.astimezone(timezone.utc).timestamp()))
    except ValueError:
        return raw


def build_canonical_alert_payload(
    *,
    alert_id: str,
    record_classification: str,
    hazard_type: str,
    severity: str,
    title: str,
    description: str,
    affected_area: str,
    region_code: str,
    source_name: str,
    effective_until_iso: str,
    ttl_hops: int,
) -> str:
    """Canonical delimiter-joined payload signed by backend and verified identically on Android."""
    return "|".join(
        [
            str(alert_id).strip(),
            str(record_classification).strip(),
            str(hazard_type).strip(),
            str(severity).strip(),
            str(title).strip(),
            str(description).strip(),
            str(affected_area).strip(),
            str(region_code).strip(),
            str(source_name).strip(),
            normalize_utc_epoch_seconds(effective_until_iso),
            str(int(ttl_hops)),
        ]
    )


@lru_cache(maxsize=4)
def _load_private_key(pem_env: str, fallback_seed: str) -> ec.EllipticCurvePrivateKey:
    if pem_env.strip():
        raw = pem_env.strip().replace("\\n", "\n")
        if not raw.startswith("-----BEGIN"):
            raw_bytes = base64.b64decode(raw)
        else:
            raw_bytes = raw.encode("utf-8")
        key = serialization.load_pem_private_key(raw_bytes, password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError("AEGIS_ALERT_PRIVATE_KEY_PEM must be an ECDSA P-256 private key.")
        return key

    # Deterministic P-256 key derivation from server-only secret for local dev / automated tests
    digest = hashlib.sha256(f"aegis-ecdsa-p256-v1:{fallback_seed}".encode("utf-8")).digest()
    private_value = int.from_bytes(digest, "big")
    # Ensure value is within [1, n-1] for SECP256R1
    order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    private_value = (private_value % (order - 1)) + 1
    return ec.derive_private_key(private_value, ec.SECP256R1())


def get_signing_private_key() -> ec.EllipticCurvePrivateKey:
    pem_env = os.environ.get("AEGIS_ALERT_PRIVATE_KEY_PEM", "")
    fallback_seed = str(getattr(settings, "AEGIS_ALERT_SIGNING_KEY", settings.SECRET_KEY))
    return _load_private_key(pem_env, fallback_seed)


def get_public_key_spki_b64() -> str:
    """Return Base64-encoded X.509 SPKI DER public key for Android KeyFactory.getInstance('EC')."""
    pub = get_signing_private_key().public_key()
    spki_der = pub.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(spki_der).decode("ascii")


def sign_alert_payload(canonical_payload: str) -> str:
    """Sign canonical UTF-8 alert payload using ECDSA P-256 + SHA-256 (ASN.1 DER Base64)."""
    sig_der = get_signing_private_key().sign(
        canonical_payload.encode("utf-8"),
        ec.ECDSA(hashes.SHA256()),
    )
    return base64.b64encode(sig_der).decode("ascii")


def verify_alert_signature(
    canonical_payload: str,
    signature_b64: str,
    public_key_spki_b64: str | None = None,
) -> bool:
    """Cryptographically verify an ASN.1 DER Base64 ECDSA P-256 signature."""
    if not signature_b64:
        return False
    try:
        sig_der = base64.b64decode(signature_b64, validate=True)
        if public_key_spki_b64:
            pub_der = base64.b64decode(public_key_spki_b64, validate=True)
            pub = serialization.load_der_public_key(pub_der)
        else:
            pub = get_signing_private_key().public_key()
        if not isinstance(pub, ec.EllipticCurvePublicKey):
            return False
        pub.verify(sig_der, canonical_payload.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False
