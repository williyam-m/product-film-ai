"""``python manage.py bootstrap --email you@company.com``: a user, workspace, brand and a token.

For self-hosting and local development: prints a personal token for ``pfa install --token``.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from accounts.models import ApiToken, Brand
from accounts.services import get_or_create_account


class Command(BaseCommand):
    help = "Create (or reuse) an account and print a fresh API token for it."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--brand", default="")
        parser.add_argument("--website", default="")
        parser.add_argument("--superuser", action="store_true")
        parser.add_argument("--quiet", action="store_true", help="Print only the token.")

    def handle(self, *args, email, name, brand, website, superuser, quiet, **opts):
        user, ws, created = get_or_create_account(email, name)
        if superuser and not user.is_superuser:
            user.is_staff = user.is_superuser = True
            user.save()
        b = Brand.objects.filter(workspace=ws).order_by("id").first()
        if brand:
            b.name = brand
        if website:
            b.website = website
        b.save()
        _, raw = ApiToken.mint(user, ws, name="bootstrap", client="cli")
        if quiet:
            self.stdout.write(raw)
            return
        self.stdout.write(f"{'Created' if created else 'Found'} {email} · workspace '{ws.name}' · brand '{b.name}' (id {b.id})")
        self.stdout.write(f"Token (shown once): {raw}")
        self.stdout.write(f"Next: pfa install --token {raw}")
