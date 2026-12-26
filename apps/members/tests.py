from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .models import Member, MembershipPlan
from .services import generate_unique_username, provision_member_user


class MemberAutoAccountAndAuthTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin",
            email="admin@akashfitness.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@akashfitness.local",
            password="StaffPassword123!",
            role=User.Role.STAFF,
            is_staff=True,
        )
        self.plan = MembershipPlan.objects.create(
            name="Monthly Plan", duration_days=30, price=1000
        )

    def test_member_create_auto_provisions_user_and_displays_credentials_once(self):
        self.client.force_login(self.staff)
        res = self.client.post(
            reverse("members:create"),
            {
                "full_name": "Rohan Verma",
                "phone": "9876543210",
                "email": "rohan.verma@example.com",
                "join_date": "2026-12-26",
                "plan": self.plan.pk,
                "start_date": "2026-12-26",
                "portal_password": "",
            },
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        member = Member.objects.select_related("user").get(email="rohan.verma@example.com")
        self.assertIsNotNone(member.user)
        user = member.user
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        # Credentials card rendered ONCE on redirect after creation
        self.assertContains(res, "Member Portal Login Credentials Created")
        self.assertContains(res, user.username)
        creds = res.context["new_credentials"]
        self.assertIsNotNone(creds)
        temp_pw = creds["temp_password"]
        self.assertTrue(user.check_password(temp_pw))

        # Refreshing detail page does NOT show the temporary password again
        res_refresh = self.client.get(reverse("members:detail", args=[member.pk]))
        self.assertNotContains(res_refresh, "Member Portal Login Credentials Created")
        self.assertNotContains(res_refresh, temp_pw)

        # Member can log in via username, email (case-insensitive), AND Member ID
        for identifier in (user.username, "ROHAN.VERMA@EXAMPLE.COM", member.member_id, member.member_id.lower()):
            self.client.logout()
            login_res = self.client.post(
                reverse("accounts:login"),
                {"username": identifier, "password": temp_pw},
                follow=False,
            )
            self.assertEqual(login_res.status_code, 302, f"Login failed for {identifier}")
            self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_existing_admin_and_staff_logins_preserved(self):
        for username, pw in (("admin", "AdminPassword123!"), ("staff", "StaffPassword123!")):
            self.client.logout()
            res = self.client.post(
                reverse("accounts:login"),
                {"username": username, "password": pw},
                follow=False,
            )
            self.assertEqual(res.status_code, 302)

    def test_member_create_accepts_custom_password_and_rejects_short(self):
        self.client.force_login(self.staff)
        bad_res = self.client.post(
            reverse("members:create"),
            {
                "full_name": "Short Pw User",
                "phone": "9876543211",
                "join_date": "2026-12-26",
                "portal_password": "123",
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertContains(bad_res, "at least 8 characters")
        self.assertEqual(Member.objects.count(), 0)

        self.client.post(
            reverse("members:create"),
            {
                "full_name": "Custom Pw User",
                "phone": "9876543212",
                "join_date": "2026-12-26",
                "portal_password": "MyCustomPassword9!",
            },
        )
        member = Member.objects.select_related("user").get(full_name="Custom Pw User")
        self.assertTrue(member.user.check_password("MyCustomPassword9!"))

    def test_username_collision_falls_back_cleanly(self):
        m = Member.objects.create(full_name="Alice Test", phone="9998887776")
        taken_username = m.member_id.lower().replace("-", "")
        User.objects.create_user(username=taken_username, password="SomePassword123!")

        alt = generate_unique_username(m)
        self.assertNotEqual(alt, taken_username)
        self.assertTrue(alt.startswith(taken_username))

        user, pw, created = provision_member_user(m)
        self.assertTrue(created)
        self.assertEqual(user.username, alt)
        self.assertTrue(user.check_password(pw))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_backfill_member_users_command_and_existing_users_untouched(self):
        m1 = Member.objects.create(full_name="Unlinked One", phone="9111111111", email="one@example.com")
        m2 = Member.objects.create(full_name="Unlinked Two", phone="9222222222")
        linked_user = User.objects.create_user(
            username="already_linked", password="ExistingPassword123!", role=User.Role.MEMBER
        )
        m3 = Member.objects.create(full_name="Already Linked", phone="9333333333", user=linked_user)

        # Dry run makes no changes
        out_dry = StringIO()
        call_command("backfill_member_users", "--dry-run", stdout=out_dry)
        self.assertIn("[DRY-RUN]", out_dry.getvalue())
        m1.refresh_from_db()
        self.assertIsNone(m1.user)

        # Real run links only m1 and m2
        out = StringIO()
        call_command("backfill_member_users", stdout=out)
        self.assertIn("[CREATED]", out.getvalue())

        m1.refresh_from_db()
        m2.refresh_from_db()
        m3.refresh_from_db()
        self.assertIsNotNone(m1.user)
        self.assertIsNotNone(m2.user)
        self.assertEqual(m3.user, linked_user)
        self.assertTrue(m3.user.check_password("ExistingPassword123!"))
        self.assertTrue(User.objects.get(pk=self.admin.pk).check_password("AdminPassword123!"))
        self.assertTrue(User.objects.get(pk=self.staff.pk).check_password("StaffPassword123!"))

        # Re-running is an idempotent no-op
        out2 = StringIO()
        call_command("backfill_member_users", stdout=out2)
        self.assertIn("All members already have linked login accounts", out2.getvalue())

    def test_store_inventory_new_and_csrf_settings_intact(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("store:product_create")).status_code, 200)
        self.assertIsInstance(settings.CSRF_TRUSTED_ORIGINS, list)
