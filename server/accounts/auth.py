from __future__ import annotations

from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import ApiToken, Membership, sha256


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
