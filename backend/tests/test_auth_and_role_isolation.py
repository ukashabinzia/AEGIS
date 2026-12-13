"""Regression tests for Admin/Citizen authentication, session lifecycle, role isolation,
Partitioned cross-site cookies, and Android mobile token compatibility."""

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from core.auth import CITIZEN_APP_UNAUTHORIZED_MSG, DUPLICATE_EMAIL_MSG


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
        self.assertEqual(session_header.lower().count("partitioned"), 1)

    def test_android_mobile_login_rejects_admin_and_superuser_without_issuing_token(self):
        client = APIClient()

        # ADMIN rejected even when expected_role is omitted
        admin_res = client.post(
            "/api/v1/auth/mobile/login/",
            {"username": "ops_admin", "password": "StrongAdminPassword123!"},
            format="json",
        )
        self.assertEqual(admin_res.status_code, 403)
        self.assertEqual(admin_res.data["detail"], CITIZEN_APP_UNAUTHORIZED_MSG)
        self.assertNotIn("token", admin_res.data)
        self.assertFalse(Token.objects.filter(user=self.admin_user).exists())

        # SUPERUSER rejected without issuing a token
        super_res = client.post(
            "/api/v1/auth/mobile/login/",
            {"username": "super_dispatcher", "password": "StrongSuperPassword123!"},
            format="json",
        )
        self.assertEqual(super_res.status_code, 403)
        self.assertEqual(super_res.data["detail"], CITIZEN_APP_UNAUTHORIZED_MSG)
        self.assertNotIn("token", super_res.data)
        self.assertFalse(Token.objects.filter(user=self.superuser).exists())

        # Invalid credentials still return 401
        bad_res = client.post(
            "/api/v1/auth/mobile/login/",
            {"username": "field_citizen", "password": "WrongPassword999!"},
            format="json",
        )
        self.assertEqual(bad_res.status_code, 401)

    def test_existing_admin_token_blocked_from_citizen_only_device_endpoints(self):
        admin_token, _ = Token.objects.get_or_create(user=self.admin_user)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {admin_token.key}")

        push_res = client.post(
            "/api/v1/devices/push-token/",
            {"device_id": "android-admin-test", "fcm_token": "fake-token-123"},
            format="json",
        )
        self.assertEqual(push_res.status_code, 403)

        dev_res = client.post(
            "/api/v1/auth/devices/register/",
            {"device_id": "android-admin-test", "public_key_spki_b64": "invalid"},
            format="json",
        )
        self.assertEqual(dev_res.status_code, 403)

    def test_case_insensitive_normalized_email_uniqueness_across_mobile_web_and_admin(self):
        client = APIClient()

        # 1. First mobile registration succeeds with mixed-case + whitespace email
        r1 = client.post(
            "/api/v1/auth/mobile/register/",
            {
                "username": "cit_unique_1",
                "password": "StrongPassword123!",
                "full_name": "Citizen One",
                "email": "  User1@Example.com  ",
            },
            format="json",
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.data["user"]["email"], "user1@example.com")

        # 2. Identical lowercase email via mobile rejected
        r2 = client.post(
            "/api/v1/auth/mobile/register/",
            {
                "username": "cit_unique_2",
                "password": "StrongPassword123!",
                "email": "user1@example.com",
            },
            format="json",
        )
        self.assertEqual(r2.status_code, 400)
        self.assertEqual(r2.data["detail"], DUPLICATE_EMAIL_MSG)

        # 3. Uppercase variant via mobile rejected
        r3 = client.post(
            "/api/v1/auth/mobile/register/",
            {
                "username": "cit_unique_3",
                "password": "StrongPassword123!",
                "email": "USER1@EXAMPLE.COM",
            },
            format="json",
        )
        self.assertEqual(r3.status_code, 400)
        self.assertEqual(r3.data["detail"], DUPLICATE_EMAIL_MSG)

        # 4. Mixed-case variant via web registration rejected
        r4 = client.post(
            "/api/v1/auth/register/",
            {
                "username": "cit_unique_4",
                "password": "StrongPassword123!",
                "email": "User1@Example.COM",
            },
            format="json",
        )
        self.assertEqual(r4.status_code, 400)
        self.assertEqual(r4.data["detail"], DUPLICATE_EMAIL_MSG)

        # 5. Superuser creating an admin with the same email is also rejected
        super_client = APIClient()
        super_client.force_authenticate(user=self.superuser)
        r5 = super_client.post(
            "/api/v1/admin/users/",
            {
                "username": "dup_email_admin",
                "password": "StrongAdminPassword123!",
                "email": "USER1@example.com",
            },
            format="json",
        )
        self.assertEqual(r5.status_code, 400)
        self.assertEqual(r5.data["detail"], DUPLICATE_EMAIL_MSG)

        # 6. Optional empty email still allows multiple registrations without email
        r6 = client.post(
            "/api/v1/auth/mobile/register/",
            {"username": "cit_no_email_1", "password": "StrongPassword123!", "email": ""},
            format="json",
        )
        r7 = client.post(
            "/api/v1/auth/mobile/register/",
            {"username": "cit_no_email_2", "password": "StrongPassword123!", "email": "   "},
            format="json",
        )
        self.assertEqual(r6.status_code, 201)
        self.assertEqual(r7.status_code, 201)
