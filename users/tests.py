import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, RequestFactory

from rest_framework.exceptions import AuthenticationFailed
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from projects.models import Skill

from .models import Profile, ProfileSkill, GoogleProfile
from .utils import is_profile_complete
from .permissions import IsProfileComplete
from .services import (
    generate_password_reset_token,
    get_or_create_google_user,
)
from .tokens import issue_tokens
from projects.models import Project

User = get_user_model()


class UsersAPITest(TestCase):
    def test_users_api_returns_success(self):
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "message": "API is working!",
                "status": "success",
            },
        )


class UserRegistrationTests(TestCase):
    def test_register_user_with_at_symbol_username(self):
        payload = {
            "username": "@ninacoder",
            "email": "nina@example.com",
            "password": "strongPassword123",
        }
        response = self.client.post("/api/users/register/", payload, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertEqual(data["user"]["username"], "ninacoder")
        self.assertEqual(data["user"]["email"], "nina@example.com")
        self.assertIsNone(data["user"]["profile_public_id"])
        user = User.objects.get(email="nina@example.com")
        self.assertFalse(Profile.objects.filter(user=user).exists())

    def test_register_user_invalid_only_at_username(self):
        payload = {
            "username": "@",
            "email": "atonly@example.com",
            "password": "strongPassword123",
        }
        response = self.client.post("/api/users/register/", payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_login_with_email_and_password(self):
        self.client.post(
            "/api/users/register/",
            {
                "username": "loginuser",
                "email": "login@example.com",
                "password": "strongPassword123",
            },
            content_type="application/json",
        )
        response = self.client.post(
            "/api/users/login/",
            {"email": "LOGIN@EXAMPLE.COM", "password": "strongPassword123"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertIsNone(data["user"]["profile_public_id"])
        self.assertEqual(data["user"]["username"], "loginuser")

    def test_login_with_username_only_rejected(self):
        User.objects.create_user(
            username="loginuser2",
            email="login2@example.com",
            password="strongPassword123",
        )
        response = self.client.post(
            "/api/users/login/",
            {"username": "loginuser2", "password": "strongPassword123"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_logout_deletes_token(self):
        user = User.objects.create_user(
            username="logoutuser",
            email="logout@example.com",
            password="strongPassword123",
        )
        login = self.client.post(
            "/api/users/login/",
            {"email": user.email, "password": "strongPassword123"},
            content_type="application/json",
        ).json()

        response = self.client.post(
            "/api/users/logout/",
            {"refresh": login["refresh"]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        replay = self.client.post(
            "/api/users/token/refresh/",
            {"refresh": login["refresh"]},
            content_type="application/json",
        )
        self.assertEqual(replay.status_code, 401)


class GoogleAuthTests(TestCase):
    def setUp(self):
        self.endpoint = "/api/users/google/"

    @patch("users.services.verify_id_token")
    def test_signup_new_user_via_id_token(self, mock_verify):
        mock_verify.return_value = {
            "email": "alex.doe@example.com",
            "email_verified": True,
            "name": "Alex Doe",
            "sub": "google-uid-1001",
            "picture": "https://example.com/avatar.jpg",
        }

        response = self.client.post(self.endpoint, {"id_token": "valid_mock_token"}, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertTrue(data["is_new_user"])
        self.assertEqual(data["user"]["email"], "alex.doe@example.com")
        self.assertTrue(re.fullmatch(r"user_[0-9a-f]{8}", data["user"]["username"]))

        user = User.objects.get(email="alex.doe@example.com")
        self.assertFalse(user.has_usable_password())

        profile = GoogleProfile.objects.get(user=user)
        self.assertEqual(profile.google_id, "google-uid-1001")
        self.assertEqual(profile.picture, "https://example.com/avatar.jpg")

    @patch("users.services.verify_id_token")
    def test_login_existing_user_via_id_token(self, mock_verify):
        user = User.objects.create_user(
            username="existinguser",
            email="existing@example.com",
            password="securePassword123",
        )

        mock_verify.return_value = {
            "email": "existing@example.com",
            "email_verified": True,
            "sub": "google-uid-1002",
        }

        response = self.client.post(self.endpoint, {"id_token": "valid_mock_token"}, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["is_new_user"])
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertEqual(data["user"]["email"], "existing@example.com")
        self.assertEqual(data["user"]["username"], "existinguser")

    @patch("users.services.verify_access_token")
    def test_auth_via_access_token(self, mock_verify):
        mock_verify.return_value = {
            "email": "access.user@example.com",
            "email_verified": True,
            "name": "Access User",
            "sub": "google-uid-1003",
        }

        response = self.client.post(
            self.endpoint,
            {"access_token": "mock_access_token"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_new_user"])
        self.assertEqual(data["user"]["email"], "access.user@example.com")

    @patch("users.services.exchange_auth_code")
    def test_auth_via_authorization_code(self, mock_exchange):
        mock_exchange.return_value = {
            "email": "code.user@example.com",
            "email_verified": True,
            "name": "Code User",
            "sub": "google-uid-1004",
        }

        response = self.client.post(
            self.endpoint,
            {"code": "auth_code_sample", "redirect_uri": "http://localhost:5173/auth/callback"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_new_user"])
        self.assertEqual(data["user"]["email"], "code.user@example.com")

    def test_missing_credentials_fails(self):
        response = self.client.post(self.endpoint, {}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    @patch("users.services.verify_id_token")
    def test_unverified_email_fails(self, mock_verify):
        mock_verify.return_value = {
            "email": "unverified@example.com",
            "email_verified": False,
            "sub": "google-uid-1005",
        }

        response = self.client.post(self.endpoint, {"id_token": "token"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    @patch("users.services.verify_id_token")
    def test_invalid_token_fails(self, mock_verify):
        mock_verify.side_effect = AuthenticationFailed("Invalid Google ID token.")

        response = self.client.post(self.endpoint, {"id_token": "bad_token"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    @patch("users.services.verify_id_token")
    def test_inactive_user_fails(self, mock_verify):
        User.objects.create_user(
            username="disableduser",
            email="disabled@example.com",
            password="password123",
            is_active=False,
        )

        mock_verify.return_value = {
            "email": "disabled@example.com",
            "email_verified": True,
            "sub": "google-uid-1006",
        }

        response = self.client.post(self.endpoint, {"id_token": "valid_token"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_google_login_redirect_url_generation(self):
        response = self.client.get("/api/users/google/login/?format=json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("auth_url", response.json())
        self.assertIn("accounts.google.com", response.json()["auth_url"])

    @patch("users.views.authenticate_google")
    def test_google_callback_success(self, mock_auth):
        user = User.objects.create_user(
            username="callbackuser",
            email="callback@example.com",
            password="password123",
        )
        token = Token.objects.create(user=user)
        mock_auth.return_value = (user, False)

        response = self.client.get("/api/users/google/callback/?code=mock_code")
        self.assertEqual(response.status_code, 302)
        self.assertIn("google_code=", response.url)
        self.assertNotIn(token.key, response.url)

    def test_google_callback_error(self):
        response = self.client.get("/api/users/google/callback/?error=access_denied")
        self.assertEqual(response.status_code, 302)
        self.assertIn("error=access_denied", response.url)


class PartnerExploreTests(TestCase):
    def setUp(self):
        self.skill_python = ProfileSkill.objects.create(name="Python")
        self.skill_react = ProfileSkill.objects.create(name="React")
        self.skill_django = ProfileSkill.objects.create(name="Django")

        # User 1: Python mentor and collaborator
        self.user1 = User.objects.create_user(
            username="user_mentor",
            email="mentor@example.com",
            password="password123",
        )
        self.profile1 = Profile.objects.create(
            user=self.user1,
            name="John Mentor",
            job_title="Senior Python Architect",
            bio="Passionate about backend architectures and mentoring.",
            open_to_collaboration=True,
            open_to_mentoring=True,
            contact_links={"email": "john@example.com", "github": "https://github.com/johnmentor", "linkedin": ""},
        )
        self.profile1.skills.set([self.skill_python, self.skill_django])

        # User 2: React frontend collaborator, not a mentor
        self.user2 = User.objects.create_user(
            username="user_dev",
            email="dev@example.com",
            password="password123",
        )
        self.profile2 = Profile.objects.create(
            user=self.user2,
            name="Sara Developer",
            job_title="Frontend React Specialist",
            bio="Building responsive interfaces.",
            open_to_collaboration=True,
            open_to_mentoring=False,
        )
        self.profile2.skills.set([self.skill_react])

        # User 3: Inactive user
        self.user_inactive = User.objects.create_user(
            username="inactive_user",
            email="inactive@example.com",
            password="password123",
            is_active=False,
        )
        self.profile_inactive = Profile.objects.create(
            user=self.user_inactive,
            name="Inactive Person",
            job_title="Developer",
        )

    def test_explore_list_returns_active_users(self):
        response = self.client.get("/api/users/explore/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        usernames = [item["username"] for item in data]
        self.assertIn("user_mentor", usernames)
        self.assertIn("user_dev", usernames)
        self.assertNotIn("inactive_user", usernames)

    def test_explore_filter_by_skill_name(self):
        response = self.client.get("/api/users/explore/?skill=Python")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["username"], "user_mentor")

    def test_explore_filter_collaboration(self):
        self.profile2.open_to_collaboration = False
        self.profile2.save()

        response = self.client.get("/api/users/explore/?collaboration=true")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["username"], "user_mentor")

    def test_explore_filter_mentoring(self):
        response = self.client.get("/api/users/explore/?mentoring=true")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["username"], "user_mentor")

    def test_explore_search_filter(self):
        response = self.client.get("/api/users/explore/?search=Senior")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["username"], "user_mentor")

    def test_explore_search_by_username_with_at(self):
        response = self.client.get("/api/users/explore/?search=@user_dev")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreaterEqual(len(data), 1)
        self.assertEqual(data[0]["username"], "user_dev")

    def test_explore_discover_alias(self):
        response = self.client.get("/api/users/discover/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)

    def test_explore_privacy_no_private_email_or_contact_links_exposed(self):
        response = self.client.get("/api/users/explore/")
        self.assertEqual(response.status_code, 200)
        for user_data in response.json():
            self.assertNotIn("email", user_data)
            self.assertNotIn("contact_links", user_data)
            self.assertIn("public_id", user_data)
            self.assertIn("username", user_data)


class PublicProfileDetailTests(TestCase):
    def setUp(self):
        self.skill = ProfileSkill.objects.create(name="Go")
        self.user = User.objects.create_user(
            username="public_test_user",
            email="secret@example.com",
            password="password123",
        )
        self.profile = Profile.objects.create(
            user=self.user,
            name="Public Person",
            job_title="Cloud Engineer",
            bio="Building high-performance cloud applications.",
            contact_links={"github": "https://github.com/publicperson", "email": "", "linkedin": ""},
        )
        self.profile.skills.set([self.skill])

    def test_public_profile_detail_success(self):
        response = self.client.get(f"/api/users/{self.profile.public_id}/profile/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "public_test_user")
        self.assertEqual(data["name"], "Public Person")
        self.assertEqual(data["job_title"], "Cloud Engineer")
        self.assertEqual(data["skills"], ["Go"])
        self.assertNotIn("email", data)
        self.assertNotIn("contact_links", data)

    def test_user_detail_endpoint_success(self):
        response = self.client.get(f"/api/users/{self.profile.public_id}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "public_test_user")
        self.assertEqual(data["name"], "Public Person")

    def test_public_profile_inactive_user_404(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.get(f"/api/users/{self.profile.public_id}/profile/")
        self.assertEqual(response.status_code, 404)

    def test_public_profile_nonexistent_user_404(self):
        response = self.client.get("/api/users/00000000-0000-0000-0000-000000000000/profile/")
        self.assertEqual(response.status_code, 404)


class MyProfileManageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="myprofile_user",
            email="myprofile@example.com",
            password="securePassword123",
        )
        self.token = Token.objects.create(user=self.user)
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Token {self.token.key}"}

    def test_get_own_profile_before_creation_returns_404(self):
        response = self.client.get("/api/users/profile/", **self.auth_headers)
        self.assertEqual(response.status_code, 404)

    def test_get_own_profile_unauthenticated_fails(self):
        response = self.client.get("/api/users/profile/")
        self.assertEqual(response.status_code, 401)

    def test_create_profile_success_and_duplicate_conflict(self):
        payload = {
            "name": "My Profile Name",
            "job_title": "Backend Engineer",
            "bio": "Building APIs.",
            "skills": ["Python", "Django"],
            "contact_links": {
                "email": "reachme@example.com",
                "linkedin": "https://www.linkedin.com/in/myprofile/",
                "github": "https://github.com/myprofile",
            },
            "open_to_collaboration": True,
            "open_to_mentoring": False,
        }
        response = self.client.post(
            "/api/users/me/profile/",
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["email"], "myprofile@example.com")
        self.assertEqual(data["profile"]["name"], "My Profile Name")
        self.assertEqual(data["profile"]["skills"], ["Python", "Django"])
        self.assertEqual(data["profile"]["contact_links"]["github"], "https://github.com/myprofile")

        # Duplicate creation returns 409
        dup_res = self.client.post(
            "/api/users/me/profile/",
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(dup_res.status_code, 409)

    def test_create_profile_rejects_unknown_contact_links(self):
        payload = {
            "name": "My Profile Name",
            "job_title": "Backend Engineer",
            "skills": ["Python"],
            "contact_links": {
                "telegram": "@myhandle",
            },
        }
        response = self.client.post(
            "/api/users/me/profile/",
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)

    def test_create_profile_requires_name_job_title_and_skills(self):
        response = self.client.post(
            "/api/users/me/profile/",
            {"bio": "Missing required fields"},
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)

    def test_get_and_patch_own_profile_fields(self):
        skill = ProfileSkill.objects.create(name="Python")
        profile = Profile.objects.create(
            user=self.user,
            name="Initial Name",
            job_title="Developer",
        )
        profile.skills.add(skill)

        get_res = self.client.get("/api/users/profile/", **self.auth_headers)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["skills"], ["Python"])

        payload = {
            "name": "Updated Name",
            "job_title": "Full-Stack Web Dev",
            "bio": "Extensive experience in Django REST framework.",
            "skills": ["Kubernetes", "Docker"],
            "contact_links": {"github": "https://github.com/myprofile"},
            "open_to_collaboration": True,
            "open_to_mentoring": True,
            "add_mentoring_skills": ["Python"],
        }
        response = self.client.patch(
            "/api/users/profile/",
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["name"], "Updated Name")
        self.assertEqual(data["job_title"], "Full-Stack Web Dev")
        self.assertEqual(data["skills"], ["Kubernetes", "Docker"])
        self.assertTrue(data["open_to_collaboration"])
        self.assertTrue(data["open_to_mentoring"])

    def test_account_email_is_read_only_on_profile_update(self):
        skill = ProfileSkill.objects.create(name="Python")
        profile = Profile.objects.create(
            user=self.user,
            name="Initial Name",
            job_title="Developer",
        )
        profile.skills.add(skill)

        response = self.client.patch(
            "/api/users/profile/",
            {"email": "hacked@example.com", "name": "New Name"},
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "myprofile@example.com")


class CurrentUserAndCompletionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="current_test_user",
            email="current@example.com",
            password="password123",
        )
        self.token = Token.objects.create(user=self.user)
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Token {self.token.key}"}

    def test_current_user_me_get_without_profile(self):
        response = self.client.get("/api/users/me/", **self.auth_headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "current_test_user")
        self.assertEqual(data["email"], "current@example.com")
        self.assertIsNone(data["profile_public_id"])
        self.assertIsNone(data["profile"])

    def test_current_user_me_patch_without_profile_returns_404(self):
        response = self.client.patch(
            "/api/users/me/",
            {"bio": "No profile yet"},
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_current_user_me_get_and_patch_with_profile(self):
        skill = ProfileSkill.objects.create(name="Python")
        profile = Profile.objects.create(
            user=self.user,
            name="Modern Dev",
            job_title="Backend Developer",
        )
        profile.skills.add(skill)

        get_res = self.client.get("/api/users/me/", **self.auth_headers)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["profile"]["skills"], ["Python"])

        patch_res = self.client.patch(
            "/api/users/me/",
            {"bio": "Working with React and Django.", "username": "@modern_dev"},
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "modern_dev")

    def test_profile_completion_unauthenticated_401(self):
        response = self.client.get("/api/users/profile/completion/")
        self.assertEqual(response.status_code, 401)

    def test_profile_completion_calculation(self):
        # Without profile: 1/4 = 25%
        response = self.client.get("/api/users/profile/completion/", **self.auth_headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["completion_percentage"], 25)
        self.assertFalse(data["is_complete"])
        self.assertEqual(data["missing_fields"], ["name", "job_title", "skills"])

        # Add profile with name and job_title (3/4 = 75%)
        profile = Profile.objects.create(
            user=self.user,
            name="My Full Name",
            job_title="Software Engineer",
        )
        response = self.client.get("/api/users/profile/completion/", **self.auth_headers)
        self.assertEqual(response.json()["completion_percentage"], 75)
        self.assertFalse(response.json()["is_complete"])

        # Add skill (4/4 = 100%)
        skill = ProfileSkill.objects.create(name="FastAPI")
        profile.skills.add(skill)
        response = self.client.get("/api/users/profile/completion/", **self.auth_headers)
        data = response.json()
        self.assertEqual(data["completion_percentage"], 100)
        self.assertTrue(data["is_complete"])
        self.assertEqual(data["missing_fields"], [])

    def test_project_creation_requires_complete_profile(self):
        project_payload = {
            "title": "Test Project",
            "goal": "Build something great",
            "description": "Details",
            "capacity": 3,
            "project_type": "startup",
            "skills": ["Python"],
        }
        res_without_profile = self.client.post(
            "/api/projects/",
            project_payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(res_without_profile.status_code, 403)

        skill = ProfileSkill.objects.create(name="Python")
        profile = Profile.objects.create(
            user=self.user,
            name="Complete User",
            job_title="Engineer",
        )
        profile.skills.add(skill)

        res_with_profile = self.client.post(
            "/api/projects/",
            project_payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(res_with_profile.status_code, 201)


class PasswordResetRequestTests(TestCase):
    def setUp(self):
        self.endpoint = "/api/users/password-reset/"
        self.user = User.objects.create_user(
            username="resetuser",
            email="reset.user@example.com",
            password="originalPassword123",
        )

    def test_request_reset_valid_active_user(self):
        response = self.client.post(
            self.endpoint,
            {"email": "reset.user@example.com"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")

        # Verify email was dispatched to outbox
        self.assertEqual(len(mail.outbox), 1)
        email_msg = mail.outbox[0]
        self.assertEqual(email_msg.to, ["reset.user@example.com"])
        self.assertIn("بازیابی رمز عبور", email_msg.subject)
        self.assertIn("uid=", email_msg.body)
        self.assertIn("token=", email_msg.body)

    def test_request_reset_case_insensitive_email(self):
        response = self.client.post(
            self.endpoint,
            {"email": "RESET.USER@EXAMPLE.COM"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["reset.user@example.com"])

    def test_request_reset_nonexistent_email_does_not_leak_enumeration(self):
        response = self.client.post(
            self.endpoint,
            {"email": "nonexistent@example.com"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(len(mail.outbox), 0)

    def test_request_reset_inactive_user(self):
        self.user.is_active = False
        self.user.save()

        response = self.client.post(
            self.endpoint,
            {"email": "reset.user@example.com"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_request_reset_invalid_email_format(self):
        response = self.client.post(
            self.endpoint,
            {"email": "not-a-valid-email"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json())

    def test_request_reset_custom_redirect_url(self):
        custom_url = "https://myapp.com/auth/new-password"
        response = self.client.post(
            self.endpoint,
            {
                "email": "reset.user@example.com",
                "redirect_url": custom_url,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(custom_url, mail.outbox[0].body)


class PasswordResetValidateTests(TestCase):
    def setUp(self):
        self.endpoint = "/api/users/password-reset/validate/"
        self.user = User.objects.create_user(
            username="validatetest",
            email="validate@example.com",
            password="securePassword123",
        )
        self.uid, self.token = generate_password_reset_token(self.user)

    def test_validate_token_success_post(self):
        response = self.client.post(
            self.endpoint,
            {"uid": self.uid, "token": self.token},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["valid"])
        self.assertEqual(data["username"], "validatetest")

    def test_validate_token_success_get(self):
        response = self.client.get(
            f"{self.endpoint}?uid={self.uid}&token={self.token}",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["valid"])

    def test_validate_token_invalid_token(self):
        response = self.client.post(
            self.endpoint,
            {"uid": self.uid, "token": "invalid-tampered-token"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["valid"])

    def test_validate_token_invalid_uid(self):
        response = self.client.post(
            self.endpoint,
            {"uid": "invalid-uid-b64", "token": self.token},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["valid"])

    def test_validate_token_inactive_user(self):
        self.user.is_active = False
        self.user.save()

        response = self.client.post(
            self.endpoint,
            {"uid": self.uid, "token": self.token},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["valid"])


class PasswordResetConfirmTests(TestCase):
    def setUp(self):
        self.endpoint = "/api/users/password-reset/confirm/"
        self.user = User.objects.create_user(
            username="confirmuser",
            email="confirm@example.com",
            password="initialPassword123",
        )
        # Legacy token kept to verify that a password reset revokes it.
        Token.objects.create(user=self.user)
        self.uid, self.reset_token = generate_password_reset_token(self.user)

    def test_confirm_password_reset_success(self):
        payload = {
            "uid": self.uid,
            "token": self.reset_token,
            "new_password": "brandNewPassword999",
            "confirm_password": "brandNewPassword999",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertIn("access", data)
        self.assertIn("refresh", data)

        # Check DB that password was updated
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("brandNewPassword999"))
        self.assertFalse(self.user.check_password("initialPassword123"))

        # Verify the legacy token was revoked
        self.assertFalse(Token.objects.filter(user=self.user).exists())

        # Token cannot be reused a second time (one-time usage!)
        second_attempt = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(second_attempt.status_code, 400)

    def test_confirm_password_reset_mismatched_passwords(self):
        payload = {
            "uid": self.uid,
            "token": self.reset_token,
            "new_password": "passwordA123",
            "confirm_password": "passwordB123",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirm_password", response.json())

    def test_confirm_password_reset_short_password(self):
        payload = {
            "uid": self.uid,
            "token": self.reset_token,
            "new_password": "short",
            "confirm_password": "short",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_confirm_password_reset_invalid_or_expired_token(self):
        payload = {
            "uid": self.uid,
            "token": "expired-or-tampered-token",
            "new_password": "validNewPassword123",
            "confirm_password": "validNewPassword123",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.endpoint = "/api/users/password-change/"
        self.user = User.objects.create_user(
            username="changepassworduser",
            email="change@example.com",
            password="currentPassword123",
        )
        self.token = Token.objects.create(user=self.user)
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Token {self.token.key}"}

    def test_change_password_authenticated_success(self):
        payload = {
            "old_password": "currentPassword123",
            "new_password": "updatedPassword456",
            "confirm_password": "updatedPassword456",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("updatedPassword456"))

    def test_change_password_wrong_old_password(self):
        payload = {
            "old_password": "wrongPassword123",
            "new_password": "updatedPassword456",
            "confirm_password": "updatedPassword456",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.json())

    def test_change_password_mismatched_confirmation(self):
        payload = {
            "old_password": "currentPassword123",
            "new_password": "updatedPassword456",
            "confirm_password": "differentPassword789",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
            **self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirm_password", response.json())

    def test_change_password_unauthenticated_fails(self):
        payload = {
            "old_password": "currentPassword123",
            "new_password": "updatedPassword456",
            "confirm_password": "updatedPassword456",
        }
        response = self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)

class GoogleAuthAndProfileViewerTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.skill = ProfileSkill.objects.create(name="Python")

    def test_google_login_generates_random_unique_username(self):
        profile_data = {
            "email": "testuser@gmail.com",
            "email_verified": True,
            "sub": "google-123456",
            "name": "Ali Rezaei",
            "picture": "https://example.com/photo.jpg",
        }
        user, is_new = get_or_create_google_user(profile_data)

        self.assertTrue(is_new)
        self.assertTrue(re.fullmatch(r"user_[0-9a-f]{8}", user.username))
        self.assertNotEqual(user.username, "ali_rezaei")
        self.assertEqual(user.email, "testuser@gmail.com")
        self.assertEqual(user.google_profile.initial_username, user.username)
        self.assertFalse(Profile.objects.filter(user=user).exists())

    def test_google_user_is_viewer_mode_initially(self):
        profile_data = {
            "email": "google_new@gmail.com",
            "email_verified": True,
            "sub": "google-99999",
            "name": "Sarah Rad",
        }
        user, _ = get_or_create_google_user(profile_data)
        self.assertFalse(Profile.objects.filter(user=user).exists())

        completion_res = self.client.get(
            "/api/users/profile/completion/",
            HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)[0]}",
        )
        self.assertEqual(completion_res.status_code, 200)
        self.assertFalse(completion_res.json()["is_complete"])
        self.assertNotIn("username", completion_res.json()["missing_fields"])

        profile = Profile.objects.create(
            user=user,
            name="Sarah Rad",
            job_title="Software Developer",
        )
        profile.skills.add(self.skill)
        self.assertTrue(is_profile_complete(profile))

    def test_google_user_exits_viewer_mode_when_profile_complete(self):
        profile_data = {
            "email": "sarah.dev@gmail.com",
            "email_verified": True,
            "sub": "google-88888",
            "name": "Sarah Rad",
        }
        user, _ = get_or_create_google_user(profile_data)
        profile = Profile.objects.create(
            user=user,
            name="Sarah Rad",
            job_title="Software Developer",
        )
        profile.skills.add(self.skill)

        self.assertTrue(is_profile_complete(profile))

        user.username = "sarah_rad"
        user.save()
        profile.refresh_from_db()

    def test_is_profile_complete_permission_viewer_access(self):
        profile_data = {
            "email": "viewer_user@gmail.com",
            "email_verified": True,
            "sub": "google-77777",
            "name": "Viewer Only",
        }
        user, _ = get_or_create_google_user(profile_data)
        permission = IsProfileComplete()

        get_request = self.factory.get("/api/projects/")
        get_request.user = user
        self.assertTrue(permission.has_permission(get_request, None))

        post_request = self.factory.post("/api/projects/")
        post_request.user = user
        self.assertFalse(permission.has_permission(post_request, None))

        profile = Profile.objects.create(
            user=user,
            name="Viewer Only",
            job_title="Developer",
        )
        profile.skills.add(self.skill)

        user.username = "viewer_custom"
        user.save()

        self.assertTrue(permission.has_permission(post_request, None))
