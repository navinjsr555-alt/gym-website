from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import Attendance
from apps.members.models import Member, MembershipPlan


class CoreERPIntegrationTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.admin = User.objects.create_user(username="admin_t", password="pw", role=User.Role.ADMIN)
        self.staff = User.objects.create_user(username="staff_t", password="pw", role=User.Role.STAFF)
        self.plan = MembershipPlan.objects.create(name="Monthly", duration_days=30, price=Decimal("1000.00"))
        self.m1 = Member.objects.create(
            full_name="Test Active",
            phone="9876543210",
            plan=self.plan,
            start_date=self.today,
            expiry_date=self.today + timedelta(days=20),
        )
        self.m2 = Member.objects.create(
            full_name="Test Expiring",
            phone="9876543211",
            plan=self.plan,
            start_date=self.today - timedelta(days=26),
            expiry_date=self.today + timedelta(days=4),
        )
        self.m3 = Member.objects.create(
            full_name="Test Expired",
            phone="9876543212",
            plan=self.plan,
            start_date=self.today - timedelta(days=40),
            expiry_date=self.today - timedelta(days=10),
        )

    def test_unique_member_id_and_status_computation(self):
        self.assertTrue(self.m1.member_id.startswith(f"GYM-{self.today.year}-"))
        self.assertNotEqual(self.m1.member_id, self.m2.member_id)
        self.assertEqual(self.m1.status, Member.Status.ACTIVE)
        self.assertEqual(self.m2.status, Member.Status.EXPIRING_SOON)
        self.assertEqual(self.m3.status, Member.Status.EXPIRED)

    def test_attendance_qr_checkin_flags_expired_member(self):
        self.client.force_login(self.staff)
        res = self.client.post(reverse("attendance:desk"), {"identifier": f"GYMERP:{self.m3.member_id}"})
        self.assertEqual(res.status_code, 200)
        log = Attendance.objects.get(member=self.m3)
        self.assertTrue(log.was_expired)
        self.assertEqual(log.method, Attendance.Method.QR)
        self.assertContains(res, "EXPIRED")

        # Second scan auto-checks out
        self.client.post(reverse("attendance:desk"), {"identifier": self.m3.phone})
        log.refresh_from_db()
        self.assertIsNotNone(log.check_out_at)

    @override_settings(AUTOMATION_API_KEY="secret-n8n-token")
    def test_automation_summary_api_requires_key(self):
        res_unauth = self.client.get(reverse("dashboard:api_summary"))
        self.assertEqual(res_unauth.status_code, 401)

        res_ok = self.client.get(
            reverse("dashboard:api_summary"),
            HTTP_X_API_KEY="secret-n8n-token",
        )
        self.assertEqual(res_ok.status_code, 200)
        data = res_ok.json()
        self.assertEqual(data["active_members"], 2)
        self.assertEqual(data["expiring_soon"], 1)
        self.assertEqual(data["expired_members"], 1)

    def test_member_csv_and_xlsx_exports(self):
        self.client.force_login(self.staff)
        csv_res = self.client.get(reverse("members:export_csv"))
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res["Content-Type"])
        self.assertIn(self.m1.member_id.encode(), csv_res.content)

        xlsx_res = self.client.get(reverse("members:export_xlsx"))
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertIn("spreadsheetml", xlsx_res["Content-Type"])
