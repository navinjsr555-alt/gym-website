import re
import secrets

from django.db import transaction

from apps.accounts.models import User

from .models import Member

# Readable alphabet excluding visually ambiguous characters (0/O, 1/l/I)
_TEMP_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"


def generate_temp_password(length: int = 12) -> str:
    """Generate a cryptographically secure, easy-to-read temporary password."""
    return "".join(secrets.choice(_TEMP_PASSWORD_ALPHABET) for _ in range(length))


def _sanitize_username(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_.-]+", "", raw.strip().lower())
    return cleaned[:130] or "member"


def generate_unique_username(member: Member) -> str:
    """
    Derive a unique username for a member:
    1. Prefer compact lowercase member_id (e.g. gym20260001).
    2. Fallback cleanly with numeric suffix (-2, -3, ...) if already taken.
    """
    base_source = member.member_id.replace("-", "") if member.member_id else (member.email.split("@")[0] if member.email else "member")
    base = _sanitize_username(base_source)
    candidate = base
    counter = 2
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base[:130]}_{counter}"
        counter += 1
    return candidate


def provision_member_user(
    member: Member,
    *,
    raw_password: str | None = None,
) -> tuple[User, str | None, bool]:
    """
    Ensure a Member has a linked accounts_user record inside a database transaction.

    Returns (user, temporary_password_or_None, created_bool).
    Never overwrites or modifies an already-linked user account (e.g. existing admin/staff/member).
    """
    with transaction.atomic():
        locked = Member.objects.select_for_update().filter(pk=member.pk).first()
        if locked is None:
            raise ValueError(f"Member pk={member.pk} does not exist.")
        if locked.user_id is not None:
            existing = User.objects.get(pk=locked.user_id)
            return existing, None, False

        username = generate_unique_username(locked)
        temp_password = raw_password.strip() if raw_password and raw_password.strip() else generate_temp_password()

        parts = (locked.full_name or "").strip().split()
        first_name = parts[0][:150] if parts else ""
        last_name = " ".join(parts[1:])[:150] if len(parts) > 1 else ""

        user = User.objects.create_user(
            username=username,
            email=(locked.email or "").strip(),
            password=temp_password,
            first_name=first_name,
            last_name=last_name,
            phone=(locked.phone or "").strip(),
            role=User.Role.MEMBER,
            is_active=True,
            is_staff=False,
            is_superuser=False,
        )
        locked.user = user
        locked.save(update_fields=["user", "updated_at"])
        member.user = user
        return user, temp_password, True
