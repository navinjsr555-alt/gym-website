from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

UserModel = get_user_model()


class MemberIdentifierAuthBackend(ModelBackend):
    """
    Allow sign-in using:
    1. Exact username (standard Django behavior — preserves admin, staff, and member logins)
    2. Unique email address (case-insensitive)
    3. Gym Member ID (e.g. GYM-2026-0001, case-insensitive) linked to an accounts_user
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if username is None or password is None:
            return None

        identifier = username.strip()
        if not identifier:
            return None

        user = None
        # 1. Exact username lookup (fast primary path)
        try:
            user = UserModel._default_manager.get_by_natural_key(identifier)
        except UserModel.DoesNotExist:
            pass

        # 2. Case-insensitive email lookup (only when unambiguous)
        if user is None and "@" in identifier:
            matches = list(UserModel._default_manager.filter(email__iexact=identifier)[:2])
            if len(matches) == 1:
                user = matches[0]

        # 3. Case-insensitive Member ID lookup (e.g. GYM-2026-0001 or gym20260001)
        if user is None:
            from apps.members.models import Member

            compact = identifier.replace("-", "").replace(" ", "").lower()
            member = (
                Member.objects.select_related("user")
                .filter(user__isnull=False)
                .filter(Q(member_id__iexact=identifier))
                .first()
            )
            if member is not None:
                user = member.user
            elif compact != identifier.lower():
                user = UserModel._default_manager.filter(username__iexact=compact).first()
            else:
                user = UserModel._default_manager.filter(username__iexact=identifier).first()

        if user is None:
            # Mitigate timing differences for non-existent users
            UserModel().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
