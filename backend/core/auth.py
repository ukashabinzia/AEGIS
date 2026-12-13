"""Role-based authentication for Web (HttpOnly Session + CSRF) and Android (DRF Token)."""

import hashlib
import threading
from contextlib import contextmanager

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import Group, User
from django.db import connection, transaction
from django.db.models.functions import Lower, Trim
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from core.alert_crypto import get_public_key_spki_b64
from core.e2e_crypto import (
    BackendCryptoConfigError,
    build_signed_rsa_key_bundle,
    compute_key_fingerprint,
    validate_ecdsa_p256_public_key_spki,
)
from core.models import DevicePushToken, RegisteredDevice

ADMIN_GROUP = "ADMIN"
CITIZEN_GROUP = "CITIZEN"
CITIZEN_APP_UNAUTHORIZED_MSG = (
    "This account is not authorized to use the Citizen App. Please use the Admin Portal."
)
DUPLICATE_EMAIL_MSG = "An account with this email address is already registered."

_SQLITE_EMAIL_REG_LOCK = threading.Lock()


def normalize_email(raw_email: str | None) -> str:
    """Consistently normalize email addresses (strip whitespace and lowercase)."""
    return str(raw_email or "").strip().lower()


def email_already_registered(normalized_email: str) -> bool:
    """Case-insensitive, whitespace-trimmed duplicate email check across all User accounts."""
    if not normalized_email:
        return False
    return (
        User.objects.annotate(norm_email=Lower(Trim("email")))
        .filter(norm_email=normalized_email)
        .exists()
    )


@contextmanager
def email_registration_lock(normalized_email: str):
    """Serialize concurrent registration attempts for the same normalized email.

    Uses PostgreSQL transaction-scoped advisory locks in production (Neon) and a
    process-wide lock on SQLite for local development/tests.
    """
    if not normalized_email:
        yield
        return
    if connection.vendor == "postgresql":
        lock_key = int.from_bytes(
            hashlib.sha256(f"aegis_email:{normalized_email}".encode("utf-8")).digest()[:8],
            byteorder="big",
            signed=True,
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])
        yield
    else:
        with _SQLITE_EMAIL_REG_LOCK:
            yield


def get_user_role(user) -> str | None:
    """Resolve authoritative AEGIS role from Django user/group membership."""
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser or user.is_staff or user.groups.filter(name=ADMIN_GROUP).exists():
        return ADMIN_GROUP
    return CITIZEN_GROUP


def serialize_user_profile(user) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.get_full_name() or user.username,
        "email": user.email,
        "role": get_user_role(user),
        "is_superuser": bool(user.is_superuser),
        "is_authenticated": True,
    }


class IsAegisSuperuser(permissions.BasePermission):
    """Restricts admin account provisioning and privilege management strictly to superusers."""

    message = "Superuser authorization is required for administrator account management."

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and request.user.is_superuser
        )


class IsAegisAdmin(permissions.BasePermission):
    """Backend-enforced permission restricting operational endpoints to authenticated ADMIN users."""

    message = "Administrator authentication is required for this endpoint."

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and get_user_role(request.user) == ADMIN_GROUP
        )


class IsAegisCitizen(permissions.BasePermission):
    """Restricts citizen-only mobile endpoints strictly to authenticated CITIZEN accounts."""

    message = CITIZEN_APP_UNAUTHORIZED_MSG

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and not request.user.is_staff
            and not request.user.is_superuser
            and get_user_role(request.user) == CITIZEN_GROUP
        )


class IsAegisAuthenticated(permissions.BasePermission):
    """Requires any authenticated AEGIS user (ADMIN or CITIZEN)."""

    message = "Authentication is required to access this resource."

    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated)


class AuthMeView(APIView):
    """GET /api/v1/auth/me/ — returns authenticated profile (works for Web Session & Mobile Token)."""

    @method_decorator(never_cache)
    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        csrf_token = get_token(request)
        if not request.user or not request.user.is_authenticated:
            return Response(
                {
                    "is_authenticated": False,
                    "role": None,
                    "user": None,
                    "csrf_token": csrf_token,
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "is_authenticated": True,
                "role": get_user_role(request.user),
                "user": serialize_user_profile(request.user),
                "csrf_token": csrf_token,
            },
            status=status.HTTP_200_OK,
        )


class AuthLoginView(APIView):
    """POST /api/v1/auth/login/ — establishes HttpOnly session cookie with role check."""

    @method_decorator(never_cache)
    @method_decorator(ensure_csrf_cookie)
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        expected_role = str(request.data.get("expected_role", "")).strip().upper()

        if not username or not password:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        actual_role = get_user_role(user)
        if expected_role and expected_role != actual_role:
            return Response(
                {
                    "detail": (
                        f"Account '{username}' does not have {expected_role} access. "
                        f"Please sign in through the {actual_role.lower()} portal."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)
        return Response(
            {
                "is_authenticated": True,
                "role": actual_role,
                "user": serialize_user_profile(user),
                "csrf_token": get_token(request),
            },
            status=status.HTTP_200_OK,
        )


class AuthRegisterCitizenView(APIView):
    """POST /api/v1/auth/register/ — creates a CITIZEN account and starts an HttpOnly session."""

    @method_decorator(never_cache)
    @method_decorator(ensure_csrf_cookie)
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        full_name = str(request.data.get("full_name", "")).strip()
        email = normalize_email(request.data.get("email", ""))

        if len(username) < 3:
            return Response(
                {"detail": "Username must be at least 3 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(password) < 8:
            return Response(
                {"detail": "Password must be at least 8 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            with email_registration_lock(email):
                if User.objects.filter(username=username).exists():
                    return Response(
                        {"detail": "That username is already registered."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if email and email_already_registered(email):
                    return Response(
                        {"detail": DUPLICATE_EMAIL_MSG},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                name_parts = full_name.split(" ", 1) if full_name else [username]
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    email=email,
                    first_name=name_parts[0][:150],
                    last_name=name_parts[1][:150] if len(name_parts) > 1 else "",
                )
                citizen_group, _ = Group.objects.get_or_create(name=CITIZEN_GROUP)
                user.groups.add(citizen_group)

        login(request, user)

        return Response(
            {
                "is_authenticated": True,
                "role": CITIZEN_GROUP,
                "user": serialize_user_profile(user),
                "csrf_token": get_token(request),
            },
            status=status.HTTP_201_CREATED,
        )


class AuthLogoutView(APIView):
    """POST /api/v1/auth/logout/ — ends Web session and revokes any DRF mobile token."""

    @method_decorator(never_cache)
    def post(self, request):
        if request.user and request.user.is_authenticated:
            Token.objects.filter(user=request.user).delete()
        logout(request)
        return Response({"detail": "Signed out cleanly."}, status=status.HTTP_200_OK)


class MobileTokenLoginView(APIView):
    """POST /api/v1/auth/mobile/login/ — DRF token auth for native Android app."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @method_decorator(never_cache)
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        expected_role = str(request.data.get("expected_role", "")).strip().upper()

        if not username or not password:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        actual_role = get_user_role(user)
        # Strict server-side rule: Android Citizen App is strictly CITIZEN-only.
        # ADMIN and SUPERUSER accounts must never receive a mobile Citizen token.
        if (
            actual_role != CITIZEN_GROUP
            or user.is_staff
            or user.is_superuser
            or (expected_role and expected_role != CITIZEN_GROUP)
        ):
            return Response(
                {"detail": CITIZEN_APP_UNAUTHORIZED_MSG},
                status=status.HTTP_403_FORBIDDEN,
            )

        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "is_authenticated": True,
                "role": actual_role,
                "user": serialize_user_profile(user),
            },
            status=status.HTTP_200_OK,
        )


class MobileTokenRegisterCitizenView(APIView):
    """POST /api/v1/auth/mobile/register/ — registers CITIZEN and issues a DRF token."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @method_decorator(never_cache)
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        full_name = str(request.data.get("full_name", "")).strip()
        email = normalize_email(request.data.get("email", ""))

        if len(username) < 3:
            return Response(
                {"detail": "Username must be at least 3 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(password) < 8:
            return Response(
                {"detail": "Password must be at least 8 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            with email_registration_lock(email):
                if User.objects.filter(username=username).exists():
                    return Response(
                        {"detail": "That username is already registered."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if email and email_already_registered(email):
                    return Response(
                        {"detail": DUPLICATE_EMAIL_MSG},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                name_parts = full_name.split(" ", 1) if full_name else [username]
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    email=email,
                    first_name=name_parts[0][:150],
                    last_name=name_parts[1][:150] if len(name_parts) > 1 else "",
                )
                citizen_group, _ = Group.objects.get_or_create(name=CITIZEN_GROUP)
                user.groups.add(citizen_group)
                token, _ = Token.objects.get_or_create(user=user)

        return Response(
            {
                "token": token.key,
                "is_authenticated": True,
                "role": CITIZEN_GROUP,
                "user": serialize_user_profile(user),
            },
            status=status.HTTP_201_CREATED,
        )


class MobileTokenLogoutView(APIView):
    """POST /api/v1/auth/mobile/logout/ — revokes the caller's DRF token server-side."""

    permission_classes = [IsAegisAuthenticated]

    @method_decorator(never_cache)
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({"detail": "Mobile session token revoked."}, status=status.HTTP_200_OK)


class DevicePushTokenView(APIView):
    """POST /api/v1/devices/push-token/ — links an Android FCM token to the authenticated citizen."""

    permission_classes = [IsAegisCitizen]

    def post(self, request):
        device_id = str(request.data.get("device_id", "")).strip()
        fcm_token = str(request.data.get("fcm_token", "")).strip()
        if not device_id or not fcm_token:
            return Response(
                {"detail": "device_id and fcm_token are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        obj, _ = DevicePushToken.objects.update_or_create(
            user=request.user,
            device_id=device_id[:128],
            defaults={"fcm_token": fcm_token, "is_active": True},
        )
        return Response(
            {"id": str(obj.id), "device_id": obj.device_id, "status": "REGISTERED"},
            status=status.HTTP_200_OK,
        )


class DeviceIdentityRegisterView(APIView):
    """POST /api/v1/auth/devices/register/ — bind a device's Android Keystore ECDSA P-256 public key
    to the authenticated citizen account. Never trusts client-supplied user_id."""

    permission_classes = [IsAegisCitizen]

    def post(self, request):
        device_id = str(request.data.get("device_id", "")).strip()
        pub_key = str(request.data.get("public_key_spki_b64", "")).strip()
        device_label = str(request.data.get("device_label", "")).strip()[:120]

        if not device_id or len(device_id) < 4 or len(device_id) > 128:
            return Response(
                {"detail": "device_id must be between 4 and 128 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not validate_ecdsa_p256_public_key_spki(pub_key):
            return Response(
                {"detail": "public_key_spki_b64 must be a valid Base64 X.509 SPKI ECDSA P-256 public key."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        existing = RegisteredDevice.objects.filter(device_id=device_id).first()
        if existing is not None and existing.user_id != request.user.id:
            return Response(
                {"detail": "This device_id is already registered to another account."},
                status=status.HTTP_403_FORBIDDEN,
            )

        fp = compute_key_fingerprint(pub_key)
        device, created = RegisteredDevice.objects.update_or_create(
            device_id=device_id,
            defaults={
                "user": request.user,
                "public_key_spki_b64": pub_key,
                "key_fingerprint": fp,
                "device_label": device_label,
                "is_active": True,
                "revoked_at": None,
                "revocation_reason": "",
            },
        )
        return Response(
            {
                "id": str(device.id),
                "device_id": device.device_id,
                "user_id": device.user_id,
                "username": request.user.username,
                "key_fingerprint": device.key_fingerprint,
                "is_active": device.is_active,
                "created": created,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class DeviceIdentityListView(APIView):
    """GET /api/v1/auth/devices/ — list registered signing devices for the authenticated user."""

    permission_classes = [IsAegisAuthenticated]

    def get(self, request):
        devices = RegisteredDevice.objects.filter(user=request.user).order_by("-updated_at")
        return Response(
            {
                "count": devices.count(),
                "results": [
                    {
                        "id": str(d.id),
                        "device_id": d.device_id,
                        "device_label": d.device_label,
                        "key_fingerprint": d.key_fingerprint,
                        "is_active": d.is_active,
                        "revoked_at": d.revoked_at.isoformat() if d.revoked_at else None,
                        "revocation_reason": d.revocation_reason,
                        "created_at": d.created_at.isoformat(),
                    }
                    for d in devices
                ],
            },
            status=status.HTTP_200_OK,
        )


class DeviceIdentityRevokeView(APIView):
    """POST /api/v1/auth/devices/<device_id>/revoke/ — revoke a device signing key."""

    permission_classes = [IsAegisAuthenticated]

    def post(self, request, device_id: str):
        device = RegisteredDevice.objects.filter(device_id=device_id).first()
        if device is None:
            return Response({"detail": "Registered device not found."}, status=status.HTTP_404_NOT_FOUND)
        if device.user_id != request.user.id and get_user_role(request.user) != ADMIN_GROUP:
            return Response(
                {"detail": "You are not authorized to revoke this device."},
                status=status.HTTP_403_FORBIDDEN,
            )
        reason = str(request.data.get("reason", "")).strip()[:200] or "Revoked by account holder"
        device.is_active = False
        device.revoked_at = timezone.now()
        device.revocation_reason = reason
        device.save(update_fields=["is_active", "revoked_at", "revocation_reason", "updated_at"])
        return Response(
            {
                "device_id": device.device_id,
                "is_active": False,
                "revoked_at": device.revoked_at.isoformat(),
                "revocation_reason": device.revocation_reason,
            },
            status=status.HTTP_200_OK,
        )


class CryptoPublicKeysView(APIView):
    """GET /api/v1/crypto/keys/ — distributes backend ECDSA alert verification key and
    ECDSA-signed RSA-3072 encryption public key bundle (never exposes private keys)."""

    @method_decorator(never_cache)
    def get(self, request):
        try:
            bundle = build_signed_rsa_key_bundle()
        except BackendCryptoConfigError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {
                "alert_signing_algorithm": "SHA256withECDSA",
                "alert_signing_curve": "P-256",
                "alert_public_key_spki_b64": get_public_key_spki_b64(),
                **bundle,
            },
            status=status.HTTP_200_OK,
        )
