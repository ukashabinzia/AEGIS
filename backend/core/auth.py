"""Role-based authentication for Web (HttpOnly Session + CSRF) and Android (DRF Token)."""

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import Group, User
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import DevicePushToken

ADMIN_GROUP = "ADMIN"
CITIZEN_GROUP = "CITIZEN"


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
        email = str(request.data.get("email", "")).strip()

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
        if User.objects.filter(username=username).exists():
            return Response(
                {"detail": "That username is already registered."},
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
        if expected_role and expected_role != actual_role:
            return Response(
                {
                    "detail": (
                        f"Account '{username}' does not have {expected_role} access."
                    )
                },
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
        email = str(request.data.get("email", "")).strip()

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
        if User.objects.filter(username=username).exists():
            return Response(
                {"detail": "That username is already registered."},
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
    """POST /api/v1/devices/push-token/ — links an Android FCM token to the authenticated user."""

    permission_classes = [IsAegisAuthenticated]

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
