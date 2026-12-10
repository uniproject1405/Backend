from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

User = get_user_model()


class AuthTokenTests(APITestCase):
    password = "strongPassword123"

    def setUp(self):
        self.user = User.objects.create_user(
            username="tokenuser",
            email="token@example.com",
            password=self.password,
        )
        self.login_url = "/api/users/login/"
        self.refresh_url = "/api/users/token/refresh/"
        self.logout_url = "/api/users/logout/"

    def login(self):
        return self.client.post(
            self.login_url,
            {"email": self.user.email, "password": self.password},
            format="json",
        )

    def test_login_returns_token_pair_and_user(self):
        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["user"]["email"], self.user.email)

    def test_access_token_authenticates(self):
        data = self.login().data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")

        response = self.client.get("/api/users/me/")

        self.assertEqual(response.status_code, 200)

    def test_refresh_rotates_and_rejects_old_token(self):
        data = self.login().data
        old_refresh = data["refresh"]

        response = self.client.post(
            self.refresh_url,
            {"refresh": old_refresh},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotEqual(response.data["refresh"], old_refresh)

        replay = self.client.post(
            self.refresh_url,
            {"refresh": old_refresh},
            format="json",
        )
        self.assertEqual(replay.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        data = self.login().data

        response = self.client.post(
            self.logout_url,
            {"refresh": data["refresh"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        replay = self.client.post(
            self.refresh_url,
            {"refresh": data["refresh"]},
            format="json",
        )
        self.assertEqual(replay.status_code, 401)

    def test_password_change_revokes_old_refresh_tokens(self):
        data = self.login().data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")

        response = self.client.post(
            "/api/users/password-change/",
            {
                "old_password": self.password,
                "new_password": "newStrongPass456",
                "confirm_password": "newStrongPass456",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        replay = self.client.post(
            self.refresh_url,
            {"refresh": data["refresh"]},
            format="json",
        )
        self.assertEqual(replay.status_code, 401)

    def test_invalid_refresh_token_is_rejected(self):
        response = self.client.post(
            self.refresh_url,
            {"refresh": "not-a-real-token"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_access_token_cannot_be_used_as_refresh_token(self):
        access = self.login().data["access"]

        response = self.client.post(
            self.refresh_url,
            {"refresh": access},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_refresh_ignores_stale_authorization_header(self):
        data = self.login().data
        # A client may still send an expired access token while refreshing.
        self.client.credentials(HTTP_AUTHORIZATION="Bearer expired-access-token")

        response = self.client.post(
            self.refresh_url,
            {"refresh": data["refresh"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def test_refresh_rejected_for_inactive_user(self):
        data = self.login().data

        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            self.refresh_url,
            {"refresh": data["refresh"]},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_logout_requires_refresh_token(self):
        response = self.client.post(self.logout_url, {}, format="json")
        self.assertEqual(response.status_code, 400)
