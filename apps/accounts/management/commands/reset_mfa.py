"""Removes a user's authenticator, for someone who lost both their phone and recovery codes."""

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.services import disable_mfa


class Command(BaseCommand):
    help = "Removes two-step sign-in from an account. The user sets it up again at the next sign-in."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User.objects.filter(email=email).first()
        if not user:
            raise CommandError(f"No user with the email {email}.")
        disable_mfa(user)
        self.stdout.write(f"Two-step sign-in was removed from {email}.")
