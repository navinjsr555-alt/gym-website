from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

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

        identifier = str(username).strip()
        if not identifier:
            return None

        user = None
        member_identifier = False

        # Prefer an exact username match, then permit a unique case-insensitive match.
        try:
            user = UserModel._default_manager.get_by_natural_key(identifier)
        except UserModel.DoesNotExist:
            pass
        if user is None:
            username_matches = list(UserModel._default_manager.filter(username__iexact=identifier)[:2])
            if len(username_matches) == 1:
                user = username_matches[0]

        # Email is accepted only when it identifies one account.
        if user is None and "@" in identifier:
            matches = list(UserModel._default_manager.filter(email__iexact=identifier)[:2])
            if len(matches) == 1:
                user = matches[0]

        # A Member ID may sign in only to its linked member-role account.
        if user is None:
            from apps.members.models import Member

            member = (
                Member.objects.select_related("user")
                .filter(user__isnull=False)
                .filter(member_id__iexact=identifier)
                .first()
            )
            if member is not None:
                user = member.user
                member_identifier = True

        if user is None:
            # Mitigate timing differences for non-existent users
            UserModel().set_password(password)
            return None

        valid_role = user.is_superuser or user.role in UserModel.Role.values
        valid_member_link = not member_identifier or user.is_member_role
        if (
            valid_role
            and valid_member_link
            and user.check_password(password)
            and self.user_can_authenticate(user)
        ):
            return user
        return None
