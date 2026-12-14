from __future__ import annotations

from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import ApiToken, Brand, Membership, sha256


class BearerTokenAuthentication(authentication.BaseAuthentication):
    """``Authorization: Bearer pfa_...``. Sets ``request.auth`` to the :class:`ApiToken`."""

    keyword = "Bearer"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode(errors="ignore")
        if not header.startswith(self.keyword + " "):
            return None
        raw = header[len(self.keyword) + 1 :].strip()
        if not raw.startswith("pfa_"):
            raise exceptions.AuthenticationFailed("Malformed token.")
        try:
            tok = ApiToken.objects.select_related("user", "workspace", "brand").get(key_hash=sha256(raw))
        except ApiToken.DoesNotExist:
            raise exceptions.AuthenticationFailed("Unknown token.")
        if not tok.active:
            raise exceptions.AuthenticationFailed("This token has expired or was revoked.")
        if not tok.user.is_active:
            raise exceptions.AuthenticationFailed("This account is disabled.")
        if not Membership.objects.filter(user_id=tok.user_id, workspace_id=tok.workspace_id).exists():
            # Someone removed from a workspace loses it everywhere, tokens and running agents included.
            raise exceptions.AuthenticationFailed("This token's account is no longer a member of its workspace.")
        if tok.kind == ApiToken.CI and not request.path.startswith(ApiToken.CI_PATHS):
            raise exceptions.PermissionDenied("A GitHub Action key can only queue pull-request films.")
        now = timezone.now()
        if not tok.last_used_at or (now - tok.last_used_at).total_seconds() > 60:
            ApiToken.objects.filter(pk=tok.pk).update(last_used_at=now)
        return tok.user, tok

    def authenticate_header(self, request):
        return self.keyword


LOCAL_EMAIL = "local@localhost"


def local_owner():
    """The person a local-mode request acts as: the first owner, else a fresh local account."""
    from django.contrib.auth import get_user_model

    from .services import get_or_create_account

    m = Membership.objects.filter(role=Membership.OWNER, user__is_active=True).select_related("user").order_by("id").first()
    if m:
        return m.user
    user, ws, created = get_or_create_account(LOCAL_EMAIL, "")
    if created:
        ws.name = "Local workspace"
        ws.save(update_fields=["name"])
        Brand.objects.filter(workspace=ws).update(name="My product")
    return get_user_model().objects.get(pk=user.pk)


def _cross_site(request) -> bool:
    """A browser request sent from another website (the CSRF case local mode must refuse)."""
    from urllib.parse import urlparse

    from django.conf import settings

    origin = request.headers.get("Origin")
    if not origin:
        return False  # the CLI, the MCP server and same-origin GETs send none
    trusted = {o.rstrip("/") for o in settings.CSRF_TRUSTED_ORIGINS}
    host = urlparse(origin).netloc
    return origin.rstrip("/") not in trusted and host != request.get_host()


class LocalModeAuthentication(authentication.BaseAuthentication):
    """Open-source, single-machine use: no token, no sign-in. On unless ``PFA_LOCAL_MODE=false``.

    Runs after the token and session checks, so a token or a signed-in person still wins.
    """

    def authenticate(self, request):
        from django.conf import settings

        if not getattr(settings, "PFA_LOCAL_MODE", False):
            return None
        if request.method not in ("GET", "HEAD", "OPTIONS") and _cross_site(request):
            raise exceptions.PermissionDenied("Cross-site request refused.")
        return local_owner(), None
