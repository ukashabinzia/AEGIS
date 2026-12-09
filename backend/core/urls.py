from django.urls import path
from core.admin_users_views import (
    AdminUserListCreateView,
    AdminUserResetPasswordView,
    AdminUserToggleActiveView,
)
from core.auth import (
    AuthLoginView,
    AuthLogoutView,
    AuthMeView,
    AuthRegisterCitizenView,
    CryptoPublicKeysView,
    DeviceIdentityListView,
    DeviceIdentityRegisterView,
    DeviceIdentityRevokeView,
    DevicePushTokenView,
    MobileTokenLoginView,
    MobileTokenLogoutView,
    MobileTokenRegisterCitizenView,
)
from core.monitoring_views import (
    AlertPublicKeyView,
    AlertReceiptView,
    AlertVerifyView,
    NetworkProtocolSpecView,
    NetworkTelemetryView,
    PublicAlertsView,
    WeatherMonitoringView,
    WeatherRefreshView,
)
from core.views import health_check

urlpatterns = [
    path("health/", health_check, name="health-check"),
    # Web Authentication (HttpOnly Session + CSRF)
    path("auth/me/", AuthMeView.as_view(), name="auth-me"),
    path("auth/login/", AuthLoginView.as_view(), name="auth-login"),
    path("auth/register/", AuthRegisterCitizenView.as_view(), name="auth-register"),
    path("auth/logout/", AuthLogoutView.as_view(), name="auth-logout"),
    # Native Android Authentication (DRF Token) & Push Registration
    path("auth/mobile/login/", MobileTokenLoginView.as_view(), name="auth-mobile-login"),
    path("auth/mobile/register/", MobileTokenRegisterCitizenView.as_view(), name="auth-mobile-register"),
    path("auth/mobile/logout/", MobileTokenLogoutView.as_view(), name="auth-mobile-logout"),
    path("devices/push-token/", DevicePushTokenView.as_view(), name="device-push-token"),
    # Device Cryptographic Identity & E2E Public Key Distribution
    path("auth/devices/register/", DeviceIdentityRegisterView.as_view(), name="auth-devices-register"),
    path("auth/devices/", DeviceIdentityListView.as_view(), name="auth-devices-list"),
    path("auth/devices/<str:device_id>/revoke/", DeviceIdentityRevokeView.as_view(), name="auth-devices-revoke"),
    path("crypto/keys/", CryptoPublicKeysView.as_view(), name="crypto-public-keys"),
    # Monitoring & Admin-Issued Signed Alerts (PREDICT pillar)
    path("monitoring/weather/", WeatherMonitoringView.as_view(), name="monitoring-weather"),
    path("monitoring/weather/refresh/", WeatherRefreshView.as_view(), name="monitoring-weather-refresh"),
    path("monitoring/alerts/", PublicAlertsView.as_view(), name="monitoring-alerts"),
    path("monitoring/alerts/public-key/", AlertPublicKeyView.as_view(), name="monitoring-alerts-public-key"),
    path("monitoring/alerts/verify/", AlertVerifyView.as_view(), name="monitoring-alerts-verify"),
    path("monitoring/alerts/<uuid:alert_id>/receipt/", AlertReceiptView.as_view(), name="monitoring-alerts-receipt"),
    # Superuser-Only Admin User Management & Audit Trail
    path("admin/users/", AdminUserListCreateView.as_view(), name="admin-users-list-create"),
    path(
        "admin/users/<int:user_id>/toggle-active/",
        AdminUserToggleActiveView.as_view(),
        name="admin-users-toggle-active",
    ),
    path(
        "admin/users/<int:user_id>/reset-password/",
        AdminUserResetPasswordView.as_view(),
        name="admin-users-reset-password",
    ),
    # Network Lab & Live Device Telemetry (strictly separated scopes)
    path("network/protocol/", NetworkProtocolSpecView.as_view(), name="network-protocol"),
    path("network/telemetry/", NetworkTelemetryView.as_view(), name="network-telemetry"),
]
