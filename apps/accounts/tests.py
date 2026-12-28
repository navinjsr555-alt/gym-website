from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.members.models import Member

from .models import User


class LoginAndSessionTests(TestCase):
    def setUp(self):
        self.member_user = User.objects.create_user(
            username="gym20260001",
            email="member@example.com",
            password="MemberPassword123!",
            role=User.Role.MEMBER,
        )
        self.member = Member.objects.create(
            user=self.member_user,
            member_id="GYM-2026-0001",
            full_name="Member One",
            email=self.member_user.email,
            phone="9876543210",
        )

    def post_login(self, identifier, password="MemberPassword123!"):
        return self.client.post(
            reverse("accounts:login"),
            {"username": identifier, "password": password},
        )

    def test_member_can_sign_in_with_case_and_whitespace_normalized_identifiers(self):
        for identifier in (
            self.member_user.username,
            "  GYM20260001  ",
            "  MEMBER@EXAMPLE.COM  ",
            "  gym-2026-0001  ",
            "  gym-2026-0001  ".upper(),
        ):
            with self.subTest(identifier=identifier):
                self.client.logout()
                response = self.post_login(identifier)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(int(self.client.session["_auth_user_id"]), self.member_user.pk)
                self.assertEqual(response.url, reverse("dashboard:home"))

    def test_staff_and_admin_can_sign_in_with_case_insensitive_username(self):
        for role, username in ((User.Role.STAFF, "reception"), (User.Role.ADMIN, "owner")):
            user = User.objects.create_user(
                username=username,
                password="StaffPassword123!",
                role=role,
            )
            with self.subTest(role=role):
                self.client.logout()
                response = self.post_login(f"  {username.upper()}  ", "StaffPassword123!")
                self.assertEqual(response.status_code, 302)
                self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_inactive_and_invalid_role_accounts_cannot_sign_in_with_clear_feedback(self):
        inactive = User.objects.create_user(
            username="inactive_member",
            password="MemberPassword123!",
            role=User.Role.MEMBER,
            is_active=False,
        )
        inactive_response = self.post_login(inactive.username)
        self.assertEqual(inactive_response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(inactive_response, "Sign-in failed.")

        invalid_role = User.objects.create_user(
            username="invalid_role",
            password="MemberPassword123!",
            role=User.Role.MEMBER,
        )
        User.objects.filter(pk=invalid_role.pk).update(role="UNRECOGNIZED")
        self.client.logout()
        self.assertEqual(self.post_login(invalid_role.username).status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_member_id_does_not_authenticate_a_non_member_linked_account(self):
        staff = User.objects.create_user(
            username="staff_link",
            password="StaffPassword123!",
            role=User.Role.STAFF,
        )
        Member.objects.create(
            user=staff,
            member_id="GYM-2026-0002",
            full_name="Staff Linked Record",
            phone="9876543211",
        )

        response = self.post_login("GYM-2026-0002", "StaffPassword123!")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_existing_session_redirects_to_role_aware_dashboard(self):
        self.client.force_login(self.member_user)
        response = self.client.get(reverse("accounts:login"))
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)

        dashboard = self.client.get(reverse("dashboard:home"))
        self.assertContains(dashboard, "Member Portal")

    def test_sidebar_logout_is_visible_post_only_and_csrf_protected(self):
        self.client.force_login(self.member_user)
        dashboard = self.client.get(reverse("dashboard:home"))
        self.assertContains(dashboard, 'action="/accounts/logout/"')
        self.assertContains(dashboard, 'method="post"')
        self.assertContains(dashboard, 'name="csrfmiddlewaretoken"')
        self.assertContains(dashboard, "Sign out")

        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)


class PasswordResetEmailTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Akash Fitness <no-reply@example.com>",
    )
    def test_password_reset_uses_configured_mail_backend_without_dev_only_copy(self):
        User.objects.create_user(
            username="reset_member",
            email="reset@example.com",
            password="MemberPassword123!",
            role=User.Role.MEMBER,
        )

        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "RESET@example.com"},
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, "Akash Fitness <no-reply@example.com>")

        done_response = self.client.get(reverse("accounts:password_reset_done"))
        self.assertNotContains(done_response, "local dev mode")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        DEBUG=False,
    )
    def test_smtp_confirmation_does_not_show_console_or_unconfigured_copy(self):
        response = self.client.get(reverse("accounts:password_reset_done"))
        self.assertContains(response, "Check your inbox and spam folder")
        self.assertNotContains(response, "server console")
        self.assertNotContains(response, "Email delivery is not configured")
