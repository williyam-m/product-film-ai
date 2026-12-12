"""``python manage.py bootstrap --email you@company.com``: a user, workspace, brand and a token.

For self-hosting and local development. Prints a personal API token for ``pfa install --token``
and a one-time code to sign in to the web app (so a fresh install needs no mail server).
"""

from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand

from accounts.models import ApiToken, Brand
from accounts.services import get_or_create_account, send_login_code


class Command(BaseCommand):
    help = "Create (or reuse) an account and print a fresh API token and a web sign-in code for it."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--brand", default="", help="Rename the workspace's first brand.")
        parser.add_argument("--website", default="", help="The brand's website (its logo, colours and fonts are read from it).")
        parser.add_argument("--superuser", action="store_true", help="Also let this account into /admin/.")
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
        if website:
            from integrations.queue import enqueue
            from integrations.tasks import read_brand

            enqueue(read_brand, b.id)
        _, raw = ApiToken.mint(user, ws, name="bootstrap", client="cli")
        if quiet:
            self.stdout.write(raw)
            return
        code = send_login_code(user.email)
        self.stdout.write(f"{'Created' if created else 'Found'} {user.email} · workspace '{ws.name}' · brand '{b.name}' (id {b.id})")
        self.stdout.write(f"API token (shown once): {raw}")
        self.stdout.write(f"Web app: {settings.PFA_WEB_URL}/login · sign in as {user.email} with code {code} (valid 15 minutes)")
        self.stdout.write(f"Connect a coding agent: curl -fsSL {settings.PFA_PUBLIC_URL}/install.sh | PFA_TOKEN={raw} bash")
