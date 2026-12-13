"""Superuser-only Admin User Management & Audit Trail APIs (never exposes passwords or hashes)."""

from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from core.auth import (
    ADMIN_GROUP,
    DUPLICATE_EMAIL_MSG,
    IsAegisSuperuser,
    email_already_registered,
    email_registration_lock,
    normalize_email,
)
from core.models import AdminAuditLog


def _serialize_admin_account(user: User) -> dict:
    """Explicitly allow-listed fields — NEVER returns password or password hash."""
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.get_full_name() or user.username,
        "email": user.email,
        "is_active": user.is_active,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "date_joined": user.date_joined.isoformat(),
        "last_login": user.last_login.isoformat() if user.last_login else None,
    }


def _serialize_audit_log(log: AdminAuditLog) -> dict:
    return {
        "id": str(log.id),
        "actor_username": log.actor_username,
        "target_username": log.target_username,
        "action": log.action,
        "detail": log.detail,
        "created_at": log.created_at.isoformat(),
    }


class AdminUserListCreateView(APIView):
    """GET/POST /api/v1/admin/users/ — Superuser-only admin listing & account creation."""

    permission_classes = [IsAegisSuperuser]

    @method_decorator(never_cache)
    def get(self, request):
        admins = (
            User.objects.filter(
                Q(is_superuser=True) | Q(is_staff=True) | Q(groups__name=ADMIN_GROUP)
            )
            .distinct()
            .order_by("-is_superuser", "-is_active", "username")
        )
        logs = AdminAuditLog.objects.all()[:30]
        return Response(
            {
                "count": admins.count(),
                "results": [_serialize_admin_account(u) for u in admins],
                "audit_logs": [_serialize_audit_log(l) for l in logs],
            },
            status=status.HTTP_200_OK,
        )

    @method_decorator(never_cache)
    @transaction.atomic
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        email = normalize_email(request.data.get("email", ""))
        full_name = str(request.data.get("full_name", "")).strip()
        password = str(request.data.get("password", ""))

        if len(username) < 3:
            return Response(
                {"detail": "Username must be at least 3 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not password:
            return Response(
                {"detail": "An initial password is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with email_registration_lock(email):
            if User.objects.filter(username=username).exists():
                return Response(
                    {"detail": "Unable to create account with the specified username."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if email and email_already_registered(email):
                return Response(
                    {"detail": DUPLICATE_EMAIL_MSG},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            name_parts = full_name.split(" ", 1) if full_name else [username]
            candidate = User(
                username=username,
                email=email,
                first_name=name_parts[0][:150],
                last_name=name_parts[1][:150] if len(name_parts) > 1 else "",
                is_staff=True,
                is_superuser=False,  # Standard Admin by default; prevents accidental superuser sprawl
                is_active=True,
            )
            try:
                validate_password(password, user=candidate)
            except DjangoValidationError as exc:
                return Response(
                    {"detail": " ".join(exc.messages)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            candidate.set_password(password)
            candidate.save()
            admin_group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
            candidate.groups.add(admin_group)

        AdminAuditLog.objects.create(
            actor=request.user,
            actor_username=request.user.username,
            target_user=candidate,
            target_username=candidate.username,
            action=AdminAuditLog.Action.ADMIN_CREATED,
            detail=f"Created administrator account '{candidate.username}' (staff/ADMIN).",
        )
        return Response(_serialize_admin_account(candidate), status=status.HTTP_201_CREATED)


class AdminUserToggleActiveView(APIView):
    """POST /api/v1/admin/users/<int:user_id>/toggle-active/ — Superuser-only activation toggle."""

    permission_classes = [IsAegisSuperuser]

    @method_decorator(never_cache)
    @transaction.atomic
    def post(self, request, user_id: int):
        target = get_object_or_404(User, pk=user_id)
        if not (target.is_superuser or target.is_staff or target.groups.filter(name=ADMIN_GROUP).exists()):
            return Response(
                {"detail": "Target account is not an administrator."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if target.is_active and target.is_superuser:
            active_superusers = User.objects.filter(is_superuser=True, is_active=True).count()
            if active_superusers <= 1:
                return Response(
                    {"detail": "Cannot deactivate the last active superuser account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        if not target.is_active:
            Token.objects.filter(user=target).delete()

        action = (
            AdminAuditLog.Action.ADMIN_ACTIVATED
            if target.is_active
            else AdminAuditLog.Action.ADMIN_DEACTIVATED
        )
        AdminAuditLog.objects.create(
            actor=request.user,
            actor_username=request.user.username,
            target_user=target,
            target_username=target.username,
            action=action,
            detail=f"Set account '{target.username}' active={target.is_active}.",
        )
        return Response(_serialize_admin_account(target), status=status.HTTP_200_OK)


class AdminUserResetPasswordView(APIView):
    """POST /api/v1/admin/users/<int:user_id>/reset-password/ — Superuser-only secure password reset."""

    permission_classes = [IsAegisSuperuser]

    @method_decorator(never_cache)
    @transaction.atomic
    def post(self, request, user_id: int):
        target = get_object_or_404(User, pk=user_id)
        if not (target.is_superuser or target.is_staff or target.groups.filter(name=ADMIN_GROUP).exists()):
            return Response(
                {"detail": "Target account is not an administrator."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        new_password = str(request.data.get("new_password", ""))
        if not new_password:
            return Response(
                {"detail": "A new password is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(new_password, user=target)
        except DjangoValidationError as exc:
            return Response(
                {"detail": " ".join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target.set_password(new_password)
        target.save(update_fields=["password"])
        Token.objects.filter(user=target).delete()

        AdminAuditLog.objects.create(
            actor=request.user,
            actor_username=request.user.username,
            target_user=target,
            target_username=target.username,
            action=AdminAuditLog.Action.PASSWORD_RESET,
            detail=f"Reset password and revoked active API tokens for '{target.username}'.",
        )
        return Response(
            {"detail": f"Password updated for '{target.username}'."},
            status=status.HTTP_200_OK,
        )
