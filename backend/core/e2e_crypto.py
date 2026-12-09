"""End-to-End Hybrid Encryption (RSA-3072-OAEP-SHA256 + AES-256-GCM) and
Citizen Device Identity Verification (ECDSA P-256 / SHA256withECDSA) for AEGIS.

Key separation:
- Alert Signing Key: ECDSA P-256 (core.alert_crypto) — signs admin alerts AND signs
  the backend's RSA-3072 encryption public key bundle so Android verifies it against
  its BuildConfig-pinned ECDSA public key (preventing blind replacement-key trust).
- Backend Encryption Key: RSA-3072 (this module) — decrypts AES-256 session keys
  wrapped offline by citizen Android devices.
- Citizen Device Signing Keys: ECDSA P-256 (generated inside Android Keystore,
  non-exportable private key, SPKI public key registered per authenticated user).
"""

import base64
import hashlib
import os
import tempfile
from functools import lru_cache
from pathlib import Path

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

from core.alert_crypto import normalize_utc_epoch_seconds, sign_alert_payload

E2E_PROTOCOL_VERSION = "AEGIS-E2E-2.0"


class BackendCryptoConfigError(RuntimeError):
    """Raised when required production RSA-3072 encryption key configuration is missing or invalid."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_key_fingerprint(spki_b64: str) -> str:
    """Short deterministic 16-hex SHA-256 fingerprint of a Base64 SPKI public key."""
    return hashlib.sha256(spki_b64.strip().encode("utf-8")).hexdigest()[:16]


def _dev_rsa_pem_path() -> Path:
    return Path(tempfile.gettempdir()) / "aegis_backend_rsa3072_dev.pem"


def _parse_rsa_pem(pem_env: str, env_name: str) -> rsa.RSAPrivateKey:
    raw = pem_env.strip().replace("\\n", "\n")
    try:
        raw_bytes = raw.encode("utf-8") if raw.startswith("-----BEGIN") else base64.b64decode(raw)
        key = serialization.load_pem_private_key(raw_bytes, password=None)
    except Exception as exc:
        raise BackendCryptoConfigError(
            f"{env_name} is malformed or cannot be parsed as a PEM/Base64 RSA private key."
        ) from exc
    if not isinstance(key, rsa.RSAPrivateKey):
        raise BackendCryptoConfigError(f"{env_name} must be an RSA private key.")
    if key.key_size < 2048:
        raise BackendCryptoConfigError(f"{env_name} key size must be at least 2048 bits (3072 recommended).")
    return key


@lru_cache(maxsize=4)
def _load_backend_rsa_private_key(pem_env: str, is_debug: bool) -> rsa.RSAPrivateKey:
    if pem_env.strip():
        return _parse_rsa_pem(pem_env, "AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM")

    # Production fail-closed guard: NEVER silently generate an ephemeral /tmp RSA key in production
    if not is_debug:
        raise BackendCryptoConfigError(
            "AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM must be configured in production (DEBUG=False). "
            "Refusing to generate an ephemeral key that would invalidate offline queued SOS messages."
        )

    # Local dev / test fallback ONLY (DEBUG=True)
    pem_path = _dev_rsa_pem_path()
    if pem_path.exists():
        try:
            loaded = serialization.load_pem_private_key(pem_path.read_bytes(), password=None)
            if isinstance(loaded, rsa.RSAPrivateKey):
                return loaded
        except Exception:
            pass

    generated = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    try:
        pem_bytes = generated.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pem_path.write_bytes(pem_bytes)
    except Exception:
        pass
    return generated


def _rsa_key_id_for_key(key: rsa.RSAPrivateKey) -> str:
    spki_der = key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    spki_b64 = base64.b64encode(spki_der).decode("ascii")
    return f"rsa3072-{compute_key_fingerprint(spki_b64)}"


def get_backend_rsa_private_key() -> rsa.RSAPrivateKey:
    pem_env = os.environ.get("AEGIS_BACKEND_RSA_PRIVATE_KEY_PEM", "")
    return _load_backend_rsa_private_key(pem_env, bool(getattr(settings, "DEBUG", False)))


def get_backend_rsa_decryption_keyring() -> dict[str, rsa.RSAPrivateKey]:
    """Return active + optional previous RSA private keys indexed by rsa_key_id for zero-downtime rotation."""
    active_key = get_backend_rsa_private_key()
    keyring: dict[str, rsa.RSAPrivateKey] = {_rsa_key_id_for_key(active_key): active_key}
    prev_pem = os.environ.get("AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM", "").strip()
    if prev_pem:
        prev_key = _parse_rsa_pem(prev_pem, "AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM")
        keyring[_rsa_key_id_for_key(prev_key)] = prev_key
    return keyring


def get_backend_rsa_public_key_spki_b64() -> str:
    """Return Base64 X.509 SPKI DER public key for Android RSA/ECB/OAEPWithSHA-256AndMGF1Padding."""
    pub = get_backend_rsa_private_key().public_key()
    spki_der = pub.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(spki_der).decode("ascii")


def get_backend_rsa_key_id() -> str:
    return f"rsa3072-{compute_key_fingerprint(get_backend_rsa_public_key_spki_b64())}"


def build_signed_rsa_key_bundle() -> dict:
    """Return the backend RSA-3072 public key signed by the backend ECDSA P-256 signing key.

    Android verifies `bundle_signature_ecdsa` against its BuildConfig-pinned ECDSA public key
    before trusting `rsa_public_key_spki_b64`.
    """
    rsa_spki = get_backend_rsa_public_key_spki_b64()
    rsa_key_id = get_backend_rsa_key_id()
    canonical = f"AEGIS-RSA-KEY-BUNDLE-V1|{rsa_key_id}|{rsa_spki}"
    sig_ecdsa = sign_alert_payload(canonical)
    return {
        "rsa_key_id": rsa_key_id,
        "rsa_algorithm": "RSA-3072-OAEP-SHA256",
        "aes_algorithm": "AES-256-GCM",
        "rsa_public_key_spki_b64": rsa_spki,
        "bundle_canonical_version": "AEGIS-RSA-KEY-BUNDLE-V1",
        "bundle_signature_ecdsa": sig_ecdsa,
    }


def rsa_oaep_encrypt_aes_key(aes_key: bytes, public_key_spki_b64: str) -> str:
    """Encrypt a 32-byte AES-256 key with RSA-OAEP-SHA256 (MGF1-SHA256)."""
    pub_der = base64.b64decode(public_key_spki_b64, validate=True)
    pub = serialization.load_der_public_key(pub_der)
    if not isinstance(pub, rsa.RSAPublicKey):
        raise ValueError("Invalid RSA public key.")
    wrapped = pub.encrypt(
        aes_key,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )
    return base64.b64encode(wrapped).decode("ascii")


def rsa_oaep_decrypt_aes_key(wrapped_key_b64: str, rsa_key_id: str | None = None) -> bytes:
    """Recover the 32-byte AES-256 session key using the matching backend RSA-3072 private key.

    Supports zero-downtime key rotation via AEGIS_BACKEND_RSA_PREVIOUS_PRIVATE_KEY_PEM so
    queued offline SOS messages encrypted under the previous key remain decryptable.
    """
    wrapped = base64.b64decode(wrapped_key_b64, validate=True)
    keyring = get_backend_rsa_decryption_keyring()
    if rsa_key_id:
        key = keyring.get(rsa_key_id.strip())
        if key is None:
            raise ValueError(f"Unknown or retired rsa_key_id: {rsa_key_id}")
        keys_to_try = [key]
    else:
        keys_to_try = list(keyring.values())

    last_err: Exception | None = None
    for priv in keys_to_try:
        try:
            return priv.decrypt(
                wrapped,
                padding.OAEP(
                    mgf=padding.MGF1(algorithm=hashes.SHA256()),
                    algorithm=hashes.SHA256(),
                    label=None,
                ),
            )
        except Exception as exc:
            last_err = exc
    raise ValueError("RSA-OAEP decryption failed.") from last_err


def aes_256_gcm_encrypt(plaintext: bytes, aes_key: bytes, aad: bytes = b"") -> tuple[str, str]:
    """Encrypt plaintext with AES-256-GCM (12-byte random IV, 128-bit auth tag)."""
    if len(aes_key) != 32:
        raise ValueError("AES-256 key must be exactly 32 bytes.")
    iv = os.urandom(12)
    ciphertext = AESGCM(aes_key).encrypt(iv, plaintext, aad or None)
    return (
        base64.b64encode(iv).decode("ascii"),
        base64.b64encode(ciphertext).decode("ascii"),
    )


def aes_256_gcm_decrypt(
    ciphertext_b64: str,
    iv_b64: str,
    aes_key: bytes,
    aad: bytes = b"",
) -> bytes:
    """Decrypt and authenticate AES-256-GCM ciphertext."""
    iv = base64.b64decode(iv_b64, validate=True)
    ciphertext = base64.b64decode(ciphertext_b64, validate=True)
    if len(iv) != 12 or len(aes_key) != 32:
        raise InvalidTag("Invalid AES-GCM key or IV length.")
    return AESGCM(aes_key).decrypt(iv, ciphertext, aad or None)


def build_canonical_citizen_envelope(
    *,
    protocol_version: str,
    message_id: str,
    original_user_id: int | str,
    original_device_id: str,
    incident_id: str,
    message_type: str,
    incident_category: str,
    original_payload_hash: str,
    created_at: str,
    expires_at: str,
) -> str:
    """Canonical immutable string signed by the originating citizen's Android Keystore ECDSA key."""
    return "|".join(
        [
            str(protocol_version).strip(),
            str(message_id).strip().lower(),
            str(original_user_id).strip(),
            str(original_device_id).strip(),
            str(incident_id).strip().lower(),
            str(message_type).strip().upper(),
            str(incident_category).strip().upper(),
            str(original_payload_hash).strip().lower(),
            normalize_utc_epoch_seconds(str(created_at)),
            normalize_utc_epoch_seconds(str(expires_at)),
        ]
    )


def build_canonical_relay_hop(
    *,
    message_id: str,
    relay_device_id: str,
    previous_hop: str,
    hop_number: int,
    received_at: str,
    forwarded_at: str,
) -> str:
    """Canonical string signed by an intermediate relay device's registered ECDSA key."""
    return "|".join(
        [
            str(message_id).strip().lower(),
            str(relay_device_id).strip(),
            str(previous_hop).strip(),
            str(int(hop_number)),
            normalize_utc_epoch_seconds(str(received_at)),
            normalize_utc_epoch_seconds(str(forwarded_at)),
        ]
    )


def verify_ecdsa_p256_signature(
    canonical_payload: str,
    signature_b64: str,
    public_key_spki_b64: str,
) -> bool:
    """Cryptographically verify a citizen/relay device ASN.1 DER Base64 ECDSA P-256 signature."""
    if not signature_b64 or not public_key_spki_b64:
        return False
    try:
        sig_der = base64.b64decode(signature_b64.strip(), validate=True)
        pub_der = base64.b64decode(public_key_spki_b64.strip(), validate=True)
        pub = serialization.load_der_public_key(pub_der)
        if not isinstance(pub, ec.EllipticCurvePublicKey):
            return False
        pub.verify(sig_der, canonical_payload.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def validate_ecdsa_p256_public_key_spki(public_key_spki_b64: str) -> bool:
    """Validate that a submitted SPKI public key is a valid ECDSA P-256 (SECP256R1) public key."""
    if not public_key_spki_b64:
        return False
    try:
        pub_der = base64.b64decode(public_key_spki_b64.strip(), validate=True)
        pub = serialization.load_der_public_key(pub_der)
        return isinstance(pub, ec.EllipticCurvePublicKey) and isinstance(pub.curve, ec.SECP256R1)
    except Exception:
        return False
