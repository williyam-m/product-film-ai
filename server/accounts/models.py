"""Workspaces, brands, members and the tokens coding agents use."""

from __future__ import annotations

import hashlib
import secrets
import string
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

ALPHABET = string.ascii_letters + string.digits


def random_id(n: int = 10, alphabet: str = string.ascii_lowercase + string.digits) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def default_colors() -> dict:
    return {"primary": "#fb651e", "accent": "#16140f", "background": "#f5f5ee", "text": "#16140f"}


def default_fonts() -> dict:
    return {"heading": "Source Serif 4", "body": "Inter"}


def embed_key_default() -> str:
    return "pk_" + random_id(24)


def default_style() -> dict:
    # "Film defaults": how every new film of this brand looks and sounds.
    return {
        "voice": "en-US-AndrewNeural",
        "music": "calm",
        "music_volume": 0.16,
        "burn_captions": False,
        "show_labels": False,
        "zoom": "auto",
        "zoom_strength": 1.0,
        "cursor": True,
        "click_sounds": True,
        "key_sounds": True,
        "title_card": True,
        "end_card": True,
        "background": "brand",
        "frame": "auto",  # auto (what was recorded) | browser | window | none
        "quality": "1080p",
        "opening": "title",
        "pace": "standard",
        "progress": False,
        "spotlight": False,
        "caption_mode": "classic",
        "social_format": "4:5",
    }


class Workspace(models.Model):
    name = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name


class Membership(models.Model):
    OWNER, EDITOR, VIEWER = "owner", "editor", "viewer"
    ROLES = [(OWNER, "Owner"), (EDITOR, "Editor"), (VIEWER, "Viewer")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=ROLES, default=OWNER)

    class Meta:
        unique_together = [("user", "workspace")]

    @property
    def can_publish(self) -> bool:
        return self.role in (self.OWNER, self.EDITOR)


class Brand(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="brands")
    name = models.CharField(max_length=120)
    website = models.URLField(blank=True)
    logo = models.FileField(upload_to="brands/", blank=True)
    colors = models.JSONField(default=default_colors)
    fonts = models.JSONField(default=default_fonts)
    locked = models.JSONField(
        default=list, blank=True,
        help_text="Look values set by hand (colors.primary, fonts.heading...). Nothing learned replaces them.",
    )
    learned_look = models.JSONField(
        default=dict, blank=True, help_text="The product's look as the recorder last read it from the live app.",
    )
    style = models.JSONField(default=default_style)
    badge = models.BooleanField(default=True, help_text="'Made with product-film-ai' on the end card.")
    repo_remotes = models.JSONField(default=list, blank=True, help_text="Git remotes that map a repo to this brand.")
    github_secret = models.CharField(max_length=64, default="", blank=True)
    notify_webhook_url = models.URLField(blank=True, help_text="Called when a film is ready (Slack-compatible JSON).")
    post_webhook_url = models.URLField(blank=True, help_text="Receives scheduled posts (Zapier, Make, Buffer, n8n...).")
    AUTO_REFRESH = [("off", "Off"), ("docs", "Films in the docs"), ("all", "Every film")]
    auto_refresh = models.CharField(
        max_length=8, choices=AUTO_REFRESH, default="off",
        help_text="When a film goes out of date, ask a runner to record a new take with its own coding agent.",
    )
    auto_refresh_publish = models.BooleanField(
        default=True, help_text="Auto-refreshed takes replace the published one as soon as they are ready."
    )
    pr_films = models.BooleanField(
        default=False, help_text="Ask a runner for a film of every merged pull request (GitHub webhook)."
    )
    embed_key = models.CharField(
        max_length=32, default=embed_key_default, db_index=True,
        help_text="Public key for the docs embed script (embed.js).",
    )
    read_status = models.CharField(max_length=20, default="idle")
    read_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.github_secret:
            self.github_secret = secrets.token_hex(20)
        super().save(*args, **kwargs)

    @property
    def resolved_style(self) -> dict:
        return {**default_style(), **(self.style or {})}

    def resolved_look(self, take_look: dict | None = None) -> dict:
        """The colours, fonts and design details films are cut in, with where each came from."""
        from rendering.brand_look import resolve

        return resolve(self.colors, self.fonts, self.locked, self.learned_look, take_look)


class ApiToken(models.Model):
    """A bearer token for the API and the MCP server.

    ``personal`` tokens act as their user. ``capture`` tokens are minted for one Record
    prompt: scoped to a brand, they can read what a film needs and upload takes, and a
    re-record they upload waits for a person to publish it.
    """

    PERSONAL, CAPTURE, CI = "personal", "capture", "ci"
    KINDS = [(PERSONAL, "Personal"), (CAPTURE, "Prompt capture"), (CI, "GitHub Action key")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_tokens")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="api_tokens")
    brand = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.CASCADE, related_name="api_tokens")
    kind = models.CharField(max_length=10, choices=KINDS, default=PERSONAL)
    name = models.CharField(max_length=80, default="token")
    client = models.CharField(max_length=40, blank=True)
    prefix = models.CharField(max_length=12, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    # A CI key (the GitHub Action's secret) may only call these API paths.
    CI_PATHS = ("/api/v1/ci/",)

    @classmethod
    def mint(cls, user, workspace, *, kind=PERSONAL, brand=None, name="token", client="", days=90) -> tuple[ApiToken, str]:
        raw = "pfa_" + "".join(secrets.choice(ALPHABET) for _ in range(40))
        tok = cls.objects.create(
            user=user,
            workspace=workspace,
            brand=brand,
            kind=kind,
            name=name[:80],
            client=client[:40],
            prefix=raw[:12],
            key_hash=sha256(raw),
            expires_at=timezone.now() + timedelta(days=days) if days else None,
        )
        return tok, raw

    @property
    def active(self) -> bool:
        if self.revoked_at:
            return False
        return not (self.expires_at and self.expires_at < timezone.now())


class AgentSignupRequest(models.Model):
    """A coding agent signing its person up: a code by email, or an Approve link."""

    PENDING, APPROVED, DENIED, EXPIRED = "pending", "approved", "denied", "expired"

    public_id = models.CharField(max_length=24, unique=True)
    email = models.EmailField()
    name = models.CharField(max_length=120, blank=True)
    client = models.CharField(max_length=40, blank=True)
    code_hash = models.CharField(max_length=64)
    approve_r = models.CharField(max_length=24, unique=True)
    approve_t_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10, default=PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    token_collected = models.BooleanField(default=False)
    existing_account = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    @property
    def expired(self) -> bool:
        return self.expires_at < timezone.now()


class DeviceAuthorization(models.Model):
    """`pfa login`: the CLI shows a code, a signed-in person approves it in the browser."""

    device_code_hash = models.CharField(max_length=64, unique=True)
    user_code = models.CharField(max_length=9, unique=True)
    client = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, default="pending")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    workspace = models.ForeignKey(Workspace, null=True, blank=True, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()


class LoginCode(models.Model):
    """Passwordless web sign-in: a 6-digit code by email."""

    email = models.EmailField(db_index=True)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
