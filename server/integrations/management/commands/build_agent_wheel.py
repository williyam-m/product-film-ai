"""``python manage.py build_agent_wheel``: build the `pfa` agent wheel that install.sh hands out."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from pfa_server import agent_dist


class Command(BaseCommand):
    help = "Build the pfa agent wheel (from ../agent) that /install.sh installs on coding agents' machines."

    def handle(self, *args, **opts):
        try:
            path = agent_dist.build()
        except agent_dist.BuildError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Built {path}")
        self.stdout.write(f"install.sh now installs: {agent_dist.package_spec()}")
