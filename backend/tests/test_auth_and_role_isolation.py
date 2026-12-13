"""Regression tests for Admin/Citizen authentication, session lifecycle, role isolation,
Partitioned cross-site cookies, and Android mobile token compatibility."""

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient


class AdminAuthAndRoleIsolationTests(TestCase):
    def setUp(self):
        self.admin_group, _ = Group.objects.get_or_create(name="ADMIN")
        self.citizen_group, _ = Group.objects.get_or_create(name="CITIZEN")

        self.superuser = User.objects.create_superuser(
            username="super_dispatcher",
            email="super@example.com",
            password="StrongSuperPassword123!",
        )
        self.admin_user = User.objects.create_user(
            username="ops_admin",
            email="ops@example.com",
            password="StrongAdminPassword123!",
            is_staff=True,
        )
        self.admin_user.groups.add(self.admin_group)

        self.citizen_user = User.objects.create_user(
            username="field_citizen",
            email="citizen@example.com",
            password="StrongCitizenPassword123!",
        )
        self.citizen_user.groups.add(self.citizen_group)

    def test_valid_admin_login_persists_session_and_restores_on_auth_me(self):
        client = APIClient()
        login_res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "ops_admin",
                "password": "StrongAdminPassword123!",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.data["is_authenticated"])
        self.assertEqual(login_res.data["role"], "ADMIN")
        self.assertIn("sessionid", login_res.cookies)

        # Simulate page refresh / direct navigation calling /auth/me/
        me_res = client.get("/api/v1/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertTrue(me_res.data["is_authenticated"])
        self.assertEqual(me_res.data["role"], "ADMIN")
        self.assertEqual(me_res.data["user"]["username"], "ops_admin")
        self.assertNotIn("password", me_res.data["user"])

        # Logout invalidates session
        logout_res = client.post("/api/v1/auth/logout/")
        self.assertEqual(logout_res.status_code, 200)

        after_logout = client.get("/api/v1/auth/me/")
        self.assertEqual(after_logout.status_code, 200)
        self.assertFalse(after_logout.data["is_authenticated"])
        self.assertIsNone(after_logout.data["role"])
        self.assertIsNone(after_logout.data["user"])

    def test_superuser_login_recognized_as_admin_with_superuser_flag(self):
        client = APIClient()
        res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "super_dispatcher",
                "password": "StrongSuperPassword123!",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["role"], "ADMIN")
        self.assertTrue(res.data["user"]["is_superuser"])

        users_res = client.get("/api/v1/admin/users/")
        self.assertEqual(users_res.status_code, 200)

    def test_invalid_credentials_rejected_and_session_not_created(self):
        client = APIClient()
        res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "ops_admin",
                "password": "WrongPassword999!",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 401)
        me_res = client.get("/api/v1/auth/me/")
        self.assertFalse(me_res.data["is_authenticated"])

    def test_citizen_denied_admin_portal_login_and_admin_endpoints(self):
        client = APIClient()
        # 1. Citizen cannot log in through Admin portal (expected_role=ADMIN)
        admin_attempt = client.post(
            "/api/v1/auth/login/",
            {
                "username": "field_citizen",
                "password": "StrongCitizenPassword123!",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(admin_attempt.status_code, 403)
        self.assertFalse(client.get("/api/v1/auth/me/").data["is_authenticated"])

        # 2. Even when legitimately signed in as CITIZEN, all admin-only APIs return 403
        cit_login = client.post(
            "/api/v1/auth/login/",
            {
                "username": "field_citizen",
                "password": "StrongCitizenPassword123!",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(cit_login.status_code, 200)
        self.assertEqual(cit_login.data["role"], "CITIZEN")

        for protected_path in [
            "/api/v1/stations/",
            "/api/v1/teams/",
            "/api/v1/recommendations/",
            "/api/v1/assignments/",
            "/api/v1/admin/users/",
        ]:
            resp = client.get(protected_path)
            self.assertEqual(
                resp.status_code,
                403,
                f"Expected HTTP 403 for citizen accessing {protected_path}, got {resp.status_code}",
            )

        wx_refresh = client.post("/api/v1/monitoring/weather/refresh/")
        self.assertEqual(wx_refresh.status_code, 403)

    def test_admin_cannot_accidentally_enter_citizen_portal_role(self):
        client = APIClient()
        res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "ops_admin",
                "password": "StrongAdminPassword123!",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 403)

    def test_admin_login_cleanly_replaces_existing_citizen_session(self):
        client = APIClient()
        client.post(
            "/api/v1/auth/login/",
            {
                "username": "field_citizen",
                "password": "StrongCitizenPassword123!",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(client.get("/api/v1/auth/me/").data["role"], "CITIZEN")

        # Now sign in as admin in the same browser session
        admin_res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "ops_admin",
                "password": "StrongAdminPassword123!",
                "expected_role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(admin_res.status_code, 200)
        me_res = client.get("/api/v1/auth/me/")
        self.assertTrue(me_res.data["is_authenticated"])
        self.assertEqual(me_res.data["role"], "ADMIN")
        self.assertEqual(me_res.data["user"]["username"], "ops_admin")

    def test_android_mobile_token_auth_remains_functional(self):
        client = APIClient()
        res = client.post(
            "/api/v1/auth/mobile/login/",
            {
                "username": "field_citizen",
                "password": "StrongCitizenPassword123!",
                "expected_role": "CITIZEN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        token = res.data["token"]
        self.assertTrue(token)

        token_client = APIClient()
        token_client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        me_res = token_client.get("/api/v1/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertTrue(me_res.data["is_authenticated"])
        self.assertEqual(me_res.data["role"], "CITIZEN")

    @override_settings(
        DEBUG=False,
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="None",
        CSRF_COOKIE_SAMESITE="None",
        ALLOWED_HOSTS=["testserver", "localhost"],
    )
    def test_partitioned_cookie_attribute_set_for_cross_site_production_cookies(self):
        client = APIClient()
        res = client.post(
            "/api/v1/auth/login/",
            {
                "username": "ops_admin",
                "password": "StrongAdminPassword123!",
                "expected_role": "ADMIN",
            },
            format="json",
            secure=True,
        )
        self.assertEqual(res.status_code, 200)
        session_header = res.cookies["sessionid"].OutputString()
        self.assertIn("HttpOnly", session_header)
        self.assertIn("Secure", session_header)
        self.assertIn("SameSite=None", session_header)
        self.assertIn("Partitioned", session_header)
