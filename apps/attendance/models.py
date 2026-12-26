from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.members.models import Member


class Attendance(models.Model):
    class Method(models.TextChoices):
        MEMBER_ID = "MEMBER_ID", "Member ID"
        PHONE = "PHONE", "Phone Lookup"
        QR = "QR", "QR Scan"
        MANUAL = "MANUAL", "Manual"

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="attendances")
    check_in_at = models.DateTimeField(default=timezone.now, db_index=True)
    check_out_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=16, choices=Method.choices, default=Method.MEMBER_ID)
    was_expired = models.BooleanField(default=False, help_text="True if member was expired/suspended at check-in")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_attendances",
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-check_in_at"]
        indexes = [
            models.Index(fields=["member", "-check_in_at"]),
            models.Index(fields=["check_in_at", "check_out_at"]),
        ]

    @property
    def duration_minutes(self) -> int | None:
        if not self.check_out_at:
            return None
        delta = self.check_out_at - self.check_in_at
        return max(0, int(delta.total_seconds() // 60))

    @property
    def is_checked_in(self) -> bool:
        return self.check_out_at is None

    def __str__(self) -> str:
        return f"{self.member.member_id} @ {self.check_in_at:%Y-%m-%d %H:%M}"
