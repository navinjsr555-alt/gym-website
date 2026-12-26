from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin / Owner"
        STAFF = "STAFF", "Reception / Staff"
        MEMBER = "MEMBER", "Member"

    role = models.CharField(
        max_length=16,
        choices=Role.choices,
        default=Role.MEMBER,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField("email address", blank=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["role", "is_active"]),
        ]

    @property
    def is_admin_role(self) -> bool:
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def is_staff_role(self) -> bool:
        return self.is_admin_role or self.role == self.Role.STAFF

    @property
    def is_member_role(self) -> bool:
        return self.role == self.Role.MEMBER and not self.is_superuser

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role != self.Role.ADMIN:
            self.role = self.Role.ADMIN
        if self.role in {self.Role.ADMIN, self.Role.STAFF}:
            self.is_staff = True
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        display = self.get_full_name() or self.username
        return f"{display} ({self.get_role_display()})"
