from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.db.models import Case, CharField, Q, Value, When
from django.utils import timezone
from django.utils.text import slugify


class MembershipPlan(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    duration_days = models.PositiveIntegerField(help_text="Number of days granted by this plan")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_order", "price", "name"]
        constraints = [
            models.CheckConstraint(condition=Q(duration_days__gt=0), name="plan_duration_gt_0"),
            models.CheckConstraint(condition=Q(price__gte=0), name="plan_price_gte_0"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.duration_days} days)"


class MemberQuerySet(models.QuerySet):
    def with_status(self, today=None, expiring_days=None):
        today = today or timezone.localdate()
        expiring_days = expiring_days if expiring_days is not None else getattr(settings, "EXPIRING_SOON_DAYS", 7)
        soon_cutoff = today + timedelta(days=expiring_days)
        return self.annotate(
            computed_status=Case(
                When(is_suspended=True, then=Value(Member.Status.SUSPENDED)),
                When(expiry_date__isnull=True, then=Value(Member.Status.EXPIRED)),
                When(expiry_date__lt=today, then=Value(Member.Status.EXPIRED)),
                When(expiry_date__lte=soon_cutoff, then=Value(Member.Status.EXPIRING_SOON)),
                default=Value(Member.Status.ACTIVE),
                output_field=CharField(),
            )
        )

    def active(self, today=None):
        today = today or timezone.localdate()
        return self.filter(is_suspended=False, expiry_date__gte=today)

    def expiring_soon(self, today=None, days=None):
        today = today or timezone.localdate()
        days = days if days is not None else getattr(settings, "EXPIRING_SOON_DAYS", 7)
        return self.filter(
            is_suspended=False,
            expiry_date__gte=today,
            expiry_date__lte=today + timedelta(days=days),
        )

    def expired(self, today=None):
        today = today or timezone.localdate()
        return self.filter(is_suspended=False).filter(
            Q(expiry_date__isnull=True) | Q(expiry_date__lt=today)
        )


class MemberSequence(models.Model):
    """Year-scoped sequence counter for collision-free member_id generation."""

    year = models.PositiveIntegerField(unique=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.year}: {self.last_number}"


def generate_next_member_id(year: int | None = None) -> str:
    year = year or timezone.localdate().year
    with transaction.atomic():
        seq, _ = MemberSequence.objects.select_for_update().get_or_create(year=year)
        # Ensure we stay ahead of any manually imported member IDs for the same year
        prefix = f"GYM-{year}-"
        if seq.last_number == 0:
            latest = (
                Member.objects.filter(member_id__startswith=prefix)
                .order_by("-member_id")
                .values_list("member_id", flat=True)
                .first()
            )
            if latest:
                try:
                    seq.last_number = int(latest.rsplit("-", 1)[-1])
                except ValueError:
                    pass
        seq.last_number += 1
        seq.save(update_fields=["last_number"])
        return f"{prefix}{seq.last_number:04d}"


class Member(models.Model):
    class Gender(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        EXPIRING_SOON = "expiring_soon", "Expiring Soon"
        EXPIRED = "expired", "Expired"
        SUSPENDED = "suspended", "Suspended"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="member_profile",
    )
    member_id = models.CharField(max_length=24, unique=True, blank=True, db_index=True)
    full_name = models.CharField(max_length=150, db_index=True)
    email = models.EmailField(blank=True, db_index=True)
    phone = models.CharField(max_length=20, db_index=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=Gender.choices, blank=True)
    address = models.TextField(blank=True)

    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)

    join_date = models.DateField(default=timezone.localdate, db_index=True)
    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="members",
    )
    start_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    is_suspended = models.BooleanField(default=False, db_index=True)
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = MemberQuerySet.as_manager()

    class Meta:
        ordering = ["-join_date", "-created_at"]
        indexes = [
            models.Index(fields=["is_suspended", "expiry_date"]),
            models.Index(fields=["phone", "member_id"]),
        ]

    @property
    def status(self) -> str:
        if hasattr(self, "computed_status"):
            return self.computed_status
        if self.is_suspended:
            return self.Status.SUSPENDED
        today = timezone.localdate()
        if not self.expiry_date or self.expiry_date < today:
            return self.Status.EXPIRED
        expiring_days = getattr(settings, "EXPIRING_SOON_DAYS", 7)
        if self.expiry_date <= today + timedelta(days=expiring_days):
            return self.Status.EXPIRING_SOON
        return self.Status.ACTIVE

    @property
    def status_label(self) -> str:
        return dict(self.Status.choices).get(self.status, self.status)

    @property
    def days_remaining(self) -> int | None:
        if not self.expiry_date:
            return None
        return (self.expiry_date - timezone.localdate()).days

    @property
    def is_expired(self) -> bool:
        return self.status == self.Status.EXPIRED

    def save(self, *args, **kwargs):
        if not self.member_id:
            year = self.join_date.year if self.join_date else timezone.localdate().year
            self.member_id = generate_next_member_id(year)
        if self.plan and self.start_date and not self.expiry_date:
            self.expiry_date = self.start_date + timedelta(days=self.plan.duration_days)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.member_id} — {self.full_name}"
