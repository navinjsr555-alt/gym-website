from decimal import Decimal

from django.conf import settings
from django.db import models


class GymSettings(models.Model):
    """Singleton configuration row editable by Admin (overrides .env defaults)."""

    gym_name = models.CharField(max_length=120, default="Akash Fitness")
    tagline = models.CharField(max_length=160, default="Gym & Supplement Store", blank=True)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    upi_id = models.CharField(max_length=120, blank=True, help_text="e.g. yourname@okicici")
    upi_name = models.CharField(max_length=120, blank=True, help_text="Payee name shown on UPI apps")
    upi_qr_image = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        help_text="Upload your real UPI payment QR code image (PNG/JPG).",
    )
    admission_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("1000.00"),
        help_text="One-time admission fee added to new admissions (renewals never pay this).",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Gym Settings"
        verbose_name_plural = "Gym Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "GymSettings":
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "gym_name": getattr(settings, "GYM_NAME", "Akash Fitness"),
                "tagline": getattr(settings, "GYM_TAGLINE", "Gym & Supplement Store"),
                "phone": getattr(settings, "GYM_PHONE", ""),
                "email": getattr(settings, "GYM_EMAIL", ""),
                "address": getattr(settings, "GYM_ADDRESS", ""),
                "upi_id": getattr(settings, "GYM_UPI_ID", ""),
                "upi_name": getattr(settings, "GYM_UPI_NAME", ""),
                "admission_fee": Decimal(str(getattr(settings, "ADMISSION_FEE", "1000.00"))),
            },
        )
        return obj

    def __str__(self) -> str:
        return f"{self.gym_name} Settings"
