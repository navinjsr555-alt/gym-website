import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.dashboard.media_urls import stored_file_url
from apps.members.models import Member, MembershipPlan


def generate_receipt_number() -> str:
    today = timezone.localdate()
    suffix = uuid.uuid4().hex[:6].upper()
    return f"RCP-{today:%Y%m%d}-{suffix}"


class Payment(models.Model):
    class Method(models.TextChoices):
        UPI_QR = "UPI_QR", "UPI / QR"
        CASH = "CASH", "Cash"
        CARD = "CARD", "Card"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"

    class PaymentType(models.TextChoices):
        NEW = "NEW", "New Membership"
        RENEWAL = "RENEWAL", "Renewal"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Verification"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    receipt_number = models.CharField(max_length=32, unique=True, blank=True, db_index=True)
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="payments")
    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    plan_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Base membership plan fee portion",
    )
    admission_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="One-time admission fee (applied only for new admissions, 0 for renewals)",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.UPI_QR, db_index=True)
    payment_type = models.CharField(max_length=16, choices=PaymentType.choices, default=PaymentType.RENEWAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)

    utr_reference = models.CharField(
        max_length=80,
        blank=True,
        db_index=True,
        help_text="UPI / QR transaction reference or UTR number",
    )
    screenshot = models.ImageField(upload_to="payment_screenshots/%Y/%m/", blank=True, null=True)

    requested_start_date = models.DateField(null=True, blank=True)
    applied_start_date = models.DateField(null=True, blank=True)
    applied_expiry_date = models.DateField(null=True, blank=True)

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_payments",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    paid_at = models.DateTimeField(default=timezone.now, db_index=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def screenshot_url(self) -> str:
        return stored_file_url(self.screenshot)

    class Meta:
        ordering = ["-paid_at", "-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["member", "-paid_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_gt_0"),
            models.UniqueConstraint(
                fields=["utr_reference"],
                condition=~Q(utr_reference="") & ~Q(status="REJECTED"),
                name="unique_active_utr_reference",
            ),
        ]

    @property
    def expected_total(self):
        return (self.plan_amount or 0) + (self.admission_fee or 0)

    @property
    def is_partial_amount(self) -> bool:
        expected = self.expected_total
        return expected > 0 and self.amount != expected

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = generate_receipt_number()
        if self.utr_reference:
            self.utr_reference = self.utr_reference.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.receipt_number} — {self.member.member_id} ({self.get_status_display()})"
