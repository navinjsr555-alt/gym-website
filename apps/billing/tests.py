from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.members.models import Member, MembershipPlan

from .models import Payment
from .services import approve_payment, compute_payment_amounts, record_verified_payment, reject_payment


class BillingRenewalTransactionTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.admin = User.objects.create_user(
            username="owner", password="password123", role=User.Role.ADMIN
        )
        self.staff = User.objects.create_user(
            username="desk", password="password123", role=User.Role.STAFF
        )
        self.member_user_a = User.objects.create_user(
            username="m_a", password="password123", role=User.Role.MEMBER
        )
        self.member_user_b = User.objects.create_user(
            username="m_b", password="password123", role=User.Role.MEMBER
        )
        self.plan_30 = MembershipPlan.objects.create(
            name="Monthly", duration_days=30, price=Decimal("1000.00")
        )
        self.plan_90 = MembershipPlan.objects.create(
            name="Quarterly", duration_days=90, price=Decimal("4800.00")
        )
        self.expired_member = Member.objects.create(
            user=self.member_user_a,
            full_name="Expired Alice",
            phone="9990001111",
            plan=self.plan_30,
            start_date=self.today - timedelta(days=40),
            expiry_date=self.today - timedelta(days=10),
        )
        self.active_member = Member.objects.create(
            user=self.member_user_b,
            full_name="Active Bob",
            phone="9990002222",
            plan=self.plan_30,
            start_date=self.today - timedelta(days=15),
            expiry_date=self.today + timedelta(days=15),
        )

    def test_approve_expired_member_starts_from_today(self):
        payment = Payment.objects.create(
            member=self.expired_member,
            plan=self.plan_30,
            amount=self.plan_30.price,
            method=Payment.Method.UPI_QR,
            payment_type=Payment.PaymentType.RENEWAL,
            utr_reference="UTR111111111111",
        )
        approved = approve_payment(payment.pk, reviewer=self.admin)
        self.expired_member.refresh_from_db()

        self.assertEqual(approved.status, Payment.Status.APPROVED)
        self.assertEqual(approved.verified_by, self.admin)
        self.assertIsNotNone(approved.verified_at)
        self.assertEqual(self.expired_member.expiry_date, self.today + timedelta(days=30))
        self.assertEqual(approved.applied_expiry_date, self.today + timedelta(days=30))

    def test_approve_active_member_extends_from_existing_expiry(self):
        old_expiry = self.active_member.expiry_date
        payment = Payment.objects.create(
            member=self.active_member,
            plan=self.plan_90,
            amount=self.plan_90.price,
            method=Payment.Method.UPI_QR,
            payment_type=Payment.PaymentType.RENEWAL,
            utr_reference="UTR222222222222",
        )
        approve_payment(payment.pk, reviewer=self.admin)
        self.active_member.refresh_from_db()

        self.assertEqual(self.active_member.plan, self.plan_90)
        self.assertEqual(self.active_member.expiry_date, old_expiry + timedelta(days=90))

    def test_double_approval_is_prevented(self):
        payment = Payment.objects.create(
            member=self.active_member,
            plan=self.plan_30,
            amount=self.plan_30.price,
            method=Payment.Method.UPI_QR,
            utr_reference="UTR333333333333",
        )
        approve_payment(payment.pk, reviewer=self.admin)
        first_expiry = Member.objects.get(pk=self.active_member.pk).expiry_date

        with self.assertRaises(ValidationError):
            approve_payment(payment.pk, reviewer=self.admin)

        self.active_member.refresh_from_db()
        self.assertEqual(self.active_member.expiry_date, first_expiry)

    def test_reject_payment_does_not_extend_expiry(self):
        old_expiry = self.expired_member.expiry_date
        payment = Payment.objects.create(
            member=self.expired_member,
            plan=self.plan_30,
            amount=self.plan_30.price,
            method=Payment.Method.UPI_QR,
            utr_reference="UTR444444444444",
        )
        rejected = reject_payment(payment.pk, reviewer=self.admin, reason="UTR not found")
        self.expired_member.refresh_from_db()

        self.assertEqual(rejected.status, Payment.Status.REJECTED)
        self.assertEqual(self.expired_member.expiry_date, old_expiry)

    def test_duplicate_active_utr_rejected_by_db_constraint(self):
        Payment.objects.create(
            member=self.active_member,
            plan=self.plan_30,
            amount=self.plan_30.price,
            method=Payment.Method.UPI_QR,
            utr_reference="UTR555555555555",
        )
        with self.assertRaises(IntegrityError):
            Payment.objects.create(
                member=self.expired_member,
                plan=self.plan_30,
                amount=self.plan_30.price,
                method=Payment.Method.UPI_QR,
                utr_reference="utr555555555555",
            )

    def test_rbac_on_approval_queue_and_receipt(self):
        payment = Payment.objects.create(
            member=self.expired_member,
            plan=self.plan_30,
            amount=self.plan_30.price,
            method=Payment.Method.UPI_QR,
            utr_reference="UTR666666666666",
        )
        # Staff cannot approve
        self.client.force_login(self.staff)
        res = self.client.get(reverse("billing:approval_queue"))
        self.assertEqual(res.status_code, 302)

        # Member B cannot view Member A's receipt
        self.client.force_login(self.member_user_b)
        res = self.client.get(reverse("billing:receipt", args=[payment.pk]))
        self.assertEqual(res.status_code, 302)

        # Member A can view own receipt
        self.client.force_login(self.member_user_a)
        res = self.client.get(reverse("billing:receipt", args=[payment.pk]))
        self.assertEqual(res.status_code, 200)

    def test_new_admission_charges_monthly_plus_admission_fee_renewal_charges_plan_only(self):
        # New admission: Monthly ₹1,000 + Admission Fee ₹1,000 = ₹2,000
        plan_amt, adm_fee, total = compute_payment_amounts(
            plan=self.plan_30, payment_type=Payment.PaymentType.NEW
        )
        self.assertEqual(plan_amt, Decimal("1000.00"))
        self.assertEqual(adm_fee, Decimal("1000.00"))
        self.assertEqual(total, Decimal("2000.00"))

        new_pay = record_verified_payment(
            member=self.expired_member,
            plan=self.plan_30,
            method=Payment.Method.CASH,
            payment_type=Payment.PaymentType.NEW,
            reviewer=self.admin,
        )
        self.assertEqual(new_pay.plan_amount, Decimal("1000.00"))
        self.assertEqual(new_pay.admission_fee, Decimal("1000.00"))
        self.assertEqual(new_pay.amount, Decimal("2000.00"))

        # Receipt renders itemized breakdown
        self.client.force_login(self.admin)
        receipt = self.client.get(reverse("billing:receipt", args=[new_pay.pk]))
        self.assertContains(receipt, "One-Time Admission Fee")
        self.assertContains(receipt, "2,000.00")

        # Renewal: strictly Monthly ₹1,000 (₹0 admission fee)
        ren_pay = record_verified_payment(
            member=self.active_member,
            plan=self.plan_30,
            method=Payment.Method.UPI_QR,
            payment_type=Payment.PaymentType.RENEWAL,
            reviewer=self.admin,
            utr_reference="UTR777777777777",
        )
        self.assertEqual(ren_pay.plan_amount, Decimal("1000.00"))
        self.assertEqual(ren_pay.admission_fee, Decimal("0.00"))
        self.assertEqual(ren_pay.amount, Decimal("1000.00"))

    def test_qr_endpoint_404_when_unconfigured_and_login_hides_demo_creds(self):
        from apps.dashboard.models import GymSettings

        cfg = GymSettings.get_solo()
        cfg.upi_id = ""
        cfg.upi_qr_image = None
        cfg.save()

        self.client.force_login(self.member_user_a)
        res = self.client.get(reverse("billing:upi_qr"))
        self.assertEqual(res.status_code, 404)

        renew_res = self.client.get(reverse("billing:renew"))
        self.assertContains(renew_res, "Payment QR Not Configured Yet")

        self.client.logout()
        login_res = self.client.get(reverse("accounts:login"))
        self.assertNotContains(login_res, "admin12345")
        self.assertNotContains(login_res, "staff12345")
        self.assertNotContains(login_res, "member12345")

        # Staff cannot access Gym Settings
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("dashboard:settings")).status_code, 302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:settings")).status_code, 200)

        # When UPI ID is configured, payment page renders static QR with dynamic UPI fallback
        cfg.upi_id = "mohanpurjc@okicici"
        cfg.upi_name = "Navin JSR"
        cfg.save()
        self.client.force_login(self.member_user_a)
        configured_res = self.client.get(reverse("billing:renew"))
        self.assertContains(configured_res, "/static/images/akash_fitness_qr.jpg")
        self.assertContains(configured_res, "mohanpurjc@okicici")
        self.assertContains(configured_res, reverse("billing:upi_qr"))

    def test_manual_qr_submission_stays_pending_until_admin_approves(self):
        new_user = User.objects.create_user(
            username="new_joiner", password="password123", role=User.Role.MEMBER
        )
        new_member = Member.objects.create(
            user=new_user,
            full_name="New Joiner",
            phone="9990003333",
            plan=self.plan_30,
            start_date=None,
            expiry_date=None,
        )

        # 1. Member sees New Admission ₹2,000 (₹1,000 + ₹1,000) & NOT auto-activated notice
        self.client.force_login(new_user)
        get_res = self.client.get(reverse("billing:renew"))
        self.assertContains(get_res, "Not Auto-Activated")
        self.assertContains(get_res, "2,000")

        # 2. Submit UTR -> stays PENDING & membership remains inactive (expiry_date=None)
        post_res = self.client.post(
            reverse("billing:renew"),
            {"plan": self.plan_30.pk, "amount": "2000.00", "utr_reference": "UTR888888888888", "notes": "Paid via GPay"},
            follow=True,
        )
        self.assertEqual(post_res.status_code, 200)
        self.assertContains(post_res, "Pending Verification")
        self.assertContains(post_res, "Membership Not Activated Yet")

        new_member.refresh_from_db()
        self.assertIsNone(new_member.expiry_date)

        payment = Payment.objects.get(utr_reference="UTR888888888888")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.payment_type, Payment.PaymentType.NEW)
        self.assertEqual(payment.plan_amount, Decimal("1000.00"))
        self.assertEqual(payment.admission_fee, Decimal("1000.00"))
        self.assertEqual(payment.amount, Decimal("2000.00"))
        self.assertIsNone(payment.verified_by)
        self.assertIsNone(payment.verified_at)

        # Member portal also highlights Pending Verification
        portal_res = self.client.get(reverse("dashboard:home"))
        self.assertContains(portal_res, "Pending Verification")

        # 3. Admin approves -> activates for 30 days & logs verified_by + verified_at
        self.client.force_login(self.admin)
        approve_res = self.client.post(reverse("billing:approve", args=[payment.pk]), follow=True)
        self.assertEqual(approve_res.status_code, 200)
        self.assertContains(approve_res, "Approved / Reviewed At")
        self.assertContains(approve_res, self.admin.username)

        new_member.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.APPROVED)
        self.assertEqual(payment.verified_by, self.admin)
        self.assertIsNotNone(payment.verified_at)
        self.assertEqual(new_member.expiry_date, self.today + timedelta(days=30))

        # 4. Subsequent renewal charges ₹1,000 only & does not extend until approved
        old_expiry = new_member.expiry_date
        self.client.force_login(new_user)
        self.client.post(
            reverse("billing:renew"),
            {"plan": self.plan_30.pk, "amount": "1000.00", "utr_reference": "UTR999999999999"},
            follow=True,
        )
        new_member.refresh_from_db()
        ren_pay = Payment.objects.get(utr_reference="UTR999999999999")
        self.assertEqual(ren_pay.status, Payment.Status.PENDING)
        self.assertEqual(ren_pay.payment_type, Payment.PaymentType.RENEWAL)
        self.assertEqual(ren_pay.admission_fee, Decimal("0.00"))
        self.assertEqual(ren_pay.amount, Decimal("1000.00"))
        self.assertEqual(new_member.expiry_date, old_expiry)

        self.client.force_login(self.admin)
        self.client.post(reverse("billing:approve", args=[ren_pay.pk]))
        new_member.refresh_from_db()
        self.assertEqual(new_member.expiry_date, old_expiry + timedelta(days=30))

    def test_partial_test_amount_one_rupee_saved_and_rendered_on_receipt(self):
        test_user = User.objects.create_user(
            username="one_rupee_user", password="password123", role=User.Role.MEMBER
        )
        test_member = Member.objects.create(
            user=test_user,
            full_name="Test One Rupee",
            phone="9990004444",
            plan=self.plan_30,
            start_date=None,
            expiry_date=None,
        )

        # Member submits ₹1 test payment on a New Admission (standard fee ₹2,000)
        self.client.force_login(test_user)
        renew_get = self.client.get(reverse("billing:renew"))
        self.assertContains(renew_get, 'id="id_qr_amount"')
        self.assertContains(renew_get, 'value="2000.00"')

        res = self.client.post(
            reverse("billing:renew"),
            {"plan": self.plan_30.pk, "amount": "1.00", "utr_reference": "UTRONERUPEE1", "notes": "Live ₹1 test"},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        test_member.refresh_from_db()
        self.assertIsNone(test_member.expiry_date)

        p = Payment.objects.get(utr_reference="UTRONERUPEE1")
        self.assertEqual(p.amount, Decimal("1.00"))
        self.assertEqual(p.status, Payment.Status.PENDING)
        self.assertTrue(p.is_partial_amount)

        # Receipt renders exact ₹1.00 (NOT ₹2,000.00 as paid total)
        receipt = self.client.get(reverse("billing:receipt", args=[p.pk]))
        self.assertContains(receipt, "₹1.00")
        self.assertContains(receipt, "Amount Submitted (Pending Verification)")
        self.assertContains(receipt, "Custom / partial payment submitted")

        # Staff recording ₹1 UPI/QR payment also preserves ₹1.00 and stays PENDING
        self.client.force_login(self.staff)
        self.client.post(
            reverse("billing:list"),
            {
                "member": self.active_member.pk,
                "payment_type": Payment.PaymentType.RENEWAL,
                "plan": self.plan_30.pk,
                "admission_fee": "0.00",
                "amount": "1.00",
                "method": Payment.Method.UPI_QR,
                "utr_reference": "UTRSTAFFONE1",
            },
        )
        p2 = Payment.objects.get(utr_reference="UTRSTAFFONE1")
        self.assertEqual(p2.amount, Decimal("1.00"))
        self.assertEqual(p2.status, Payment.Status.PENDING)

        # Admin approval keeps ₹1.00 recorded and activates membership
        self.client.force_login(self.admin)
        self.client.post(reverse("billing:approve", args=[p.pk]))
        p.refresh_from_db()
        test_member.refresh_from_db()
        self.assertEqual(p.amount, Decimal("1.00"))
        self.assertEqual(p.status, Payment.Status.APPROVED)
        self.assertEqual(test_member.expiry_date, self.today + timedelta(days=30))
        approved_receipt = self.client.get(reverse("billing:receipt", args=[p.pk]))
        self.assertContains(approved_receipt, "₹1.00")
        self.assertContains(approved_receipt, "Total Paid")

    def test_approve_payment_without_plan_succeeds_safely(self):
        old_expiry = self.active_member.expiry_date
        payment = Payment.objects.create(
            member=self.active_member,
            plan=None,
            amount=Decimal("500.00"),
            method=Payment.Method.UPI_QR,
            payment_type=Payment.PaymentType.OTHER,
            utr_reference="UTRNOPLAN001",
        )
        approved = approve_payment(payment.pk, reviewer=self.admin)
        self.active_member.refresh_from_db()
        self.assertEqual(approved.status, Payment.Status.APPROVED)
        self.assertEqual(approved.verified_by, self.admin)
        self.assertIsNotNone(approved.verified_at)
        self.assertEqual(self.active_member.expiry_date, old_expiry)
