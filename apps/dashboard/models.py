from decimal import Decimal

from django.conf import settings
from django.db import models

from .media_urls import image_url_with_fallback
from .validators import validate_safe_media_url, validate_youtube_url, youtube_embed_url


class GymProfile(models.Model):
    """Singleton public-facing gym story and contact information."""

    gym_name = models.CharField(max_length=120, default="Akash Fitness")
    tagline = models.CharField(max_length=180, blank=True)
    headline = models.CharField(max_length=180, default="Train with purpose.")
    intro_text = models.TextField(blank=True)
    hero_image = models.ImageField(upload_to="website/profile/", blank=True, null=True)
    owner_name = models.CharField(max_length=120, blank=True)
    owner_title = models.CharField(max_length=120, default="Gym Owner", blank=True)
    owner_bio = models.TextField(blank=True)
    owner_photo = models.ImageField(upload_to="website/owner/", blank=True, null=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_address = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Website Profile"
        verbose_name_plural = "Website Profile"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "GymProfile":
        defaults = {
            "gym_name": getattr(settings, "GYM_NAME", "Akash Fitness"),
            "tagline": getattr(settings, "GYM_TAGLINE", "Gym & Supplement Store"),
            "contact_phone": getattr(settings, "GYM_PHONE", ""),
            "contact_email": getattr(settings, "GYM_EMAIL", ""),
            "contact_address": getattr(settings, "GYM_ADDRESS", ""),
        }
        legacy_settings = GymSettings.objects.filter(pk=1).first()
        if legacy_settings:
            defaults.update(
                gym_name=legacy_settings.gym_name,
                tagline=legacy_settings.tagline,
                contact_phone=legacy_settings.phone,
                contact_email=legacy_settings.email,
                contact_address=legacy_settings.address,
            )
        profile, _ = cls.objects.get_or_create(pk=1, defaults=defaults)
        return profile

    @property
    def hero_image_url(self) -> str:
        return image_url_with_fallback(self.hero_image)

    @property
    def owner_photo_url(self) -> str:
        return image_url_with_fallback(self.owner_photo)

    def __str__(self) -> str:
        return f"{self.gym_name} Website Profile"


class GymGalleryPhoto(models.Model):
    image = models.ImageField(upload_to="website/gallery/", blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, validators=[validate_safe_media_url])
    alt_text = models.CharField(max_length=180, blank=True)
    caption = models.CharField(max_length=180, blank=True)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "pk"]
        verbose_name = "Gym Gallery Photo"

    @property
    def display_image_url(self) -> str:
        return image_url_with_fallback(self.image, self.image_url)

    def __str__(self) -> str:
        return self.caption or self.alt_text or f"Gallery photo {self.pk or ''}".strip()


class GymEquipment(models.Model):
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=80, blank=True)
    description = models.CharField(max_length=300, blank=True)
    image = models.ImageField(upload_to="website/equipment/", blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, validators=[validate_safe_media_url])
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Gym Equipment"

    @property
    def display_image_url(self) -> str:
        return image_url_with_fallback(self.image, self.image_url)

    def __str__(self) -> str:
        return self.name


class GymTrainer(models.Model):
    name = models.CharField(max_length=120)
    title = models.CharField(max_length=120, default="Personal Trainer")
    bio = models.TextField(blank=True)
    photo = models.ImageField(upload_to="website/trainers/", blank=True, null=True)
    photo_url = models.CharField(max_length=500, blank=True, validators=[validate_safe_media_url])
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Personal Trainer"

    @property
    def display_photo_url(self) -> str:
        return image_url_with_fallback(self.photo, self.photo_url, "images/trainer-placeholder.svg")

    def __str__(self) -> str:
        return self.name


class GymTrainingVideo(models.Model):
    title = models.CharField(max_length=160)
    description = models.CharField(max_length=300, blank=True)
    youtube_url = models.CharField(max_length=500, validators=[validate_youtube_url])
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["sort_order", "title"]
        verbose_name = "Gym Training Video"

    @property
    def embed_url(self) -> str:
        return youtube_embed_url(self.youtube_url)

    def __str__(self) -> str:
        return self.title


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

    @property
    def safe_upi_qr_image_url(self) -> str:
        return image_url_with_fallback(self.upi_qr_image, fallback="images/akash_fitness_qr.jpg")
