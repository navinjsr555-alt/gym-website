from django.core.management.base import BaseCommand

from apps.members.models import Member
from apps.members.services import generate_unique_username, provision_member_user


class Command(BaseCommand):
    help = (
        "Safely create and link accounts_user records for existing members_member rows "
        "where user_id IS NULL. Never modifies existing admin, staff, or linked member accounts."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview which members would receive accounts without writing to the database.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        unlinked = list(Member.objects.filter(user__isnull=True).order_by("id"))

        if not unlinked:
            self.stdout.write(self.style.SUCCESS("All members already have linked login accounts."))
            return

        self.stdout.write(f"Found {len(unlinked)} member(s) without a linked accounts_user:")
        created_count = 0

        for member in unlinked:
            if dry_run:
                planned_username = generate_unique_username(member)
                self.stdout.write(
                    f"  [DRY-RUN] {member.member_id} | {member.full_name} -> username: {planned_username}"
                )
                continue

            user, temp_password, created = provision_member_user(member)
            if created:
                created_count += 1
                self.stdout.write(
                    f"  [CREATED] {member.member_id} | {member.full_name} | "
                    f"username={user.username} | temp_password={temp_password}"
                )
            else:
                self.stdout.write(
                    f"  [SKIPPED] {member.member_id} | already linked to {user.username}"
                )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run complete — no database changes were made."))
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Backfill complete: created and linked {created_count} member login account(s). "
                    "Save the temporary passwords above securely — they are not stored in plaintext."
                )
            )
