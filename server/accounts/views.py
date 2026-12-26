"""Sign-up, sign-in and token endpoints.

Coding agents can sign their person up without a browser (``/agent/sign-up`` then
``/agent/verify`` with the emailed code, or by polling while the person clicks Approve),
and a machine signs in with a device code (``pfa login``).
"""

from __future__ import annotations

import secrets
import socket
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.core.mail import send_mail
from django.db import transaction
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from .models import AgentSignupRequest, ApiToken, Brand, DeviceAuthorization, Membership, random_id, sha256
from .serializers import BrandSerializer, MembershipSerializer, TokenSerializer, WorkspaceSerializer
from .services import (
    _brand_pk,
    brands_for,
    check_login_code,
    get_or_create_account,
    is_disposable,
    membership,
    remove_member,
    require_publisher,
    send_login_code,
    set_member_role,
    six_digit_code,
    workspace_for,
)

User = get_user_model()


class SignupThrottle(ScopedRateThrottle):
    scope = "signup"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class VerifyThrottle(SignupThrottle):
    scope = "verify"


def _is_capture(request) -> bool:
    """A Record prompt's token: it acts as its person, but only to record films for one brand."""
    return isinstance(request.auth, ApiToken) and request.auth.kind == ApiToken.CAPTURE


class EmailIn(serializers.Serializer):
    email = serializers.EmailField(max_length=254)  # the column's size; a valid address can be longer (320)
    name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    client = serializers.CharField(required=False, allow_blank=True, max_length=40)
    approval = serializers.ChoiceField(choices=["code", "link", "inbox"], required=False)


def _setup_payload(raw_token: str, ws, brand) -> dict:
    return {
        "config": {"token": raw_token, "apiBaseUrl": settings.PFA_PUBLIC_URL, "webBaseUrl": settings.PFA_WEB_URL,
                   "brandId": str(brand.id) if brand else None},
        "configPath": "~/.pfa/config.json",
        "mcp": {
            "claude": "claude mcp add product-film-ai --scope user -- pfa serve",
            "generic": {"command": "pfa", "args": ["serve"]},
        },
        "next": "Reload your MCP servers, then call film_guide.",
    }


# ---------------------------------------------------------------------------- agent sign-up
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([SignupThrottle])
def agent_sign_up(request):
    data = EmailIn(data=request.data)
    data.is_valid(raise_exception=True)
    email = data.validated_data["email"].lower()
    if is_disposable(email):
        return Response({"detail": "Throwaway inboxes are refused.", "code": "disposable_email"}, status=400)
    code = six_digit_code()
    r, t = random_id(16), secrets.token_urlsafe(24)
    req = AgentSignupRequest.objects.create(
        public_id="asr_" + random_id(16),
        email=email,
        name=data.validated_data.get("name", ""),
        client=data.validated_data.get("client", ""),
        code_hash=sha256(code),
        approve_r=r,
        approve_t_hash=sha256(t),
        existing_account=User.objects.filter(email__iexact=email).exists(),
        expires_at=timezone.now() + timedelta(minutes=60),
    )
    approve_url = f"{settings.PFA_WEB_URL}/agent/approve?r={r}&t={t}"
    who = req.client or "A coding agent"
    send_mail(
        "Your product-film-ai sign-up code",
        f"{who} asked to sign you up for product-film-ai.\n\n"
        f"Approve: {approve_url}\n\nOr tell your agent this code:\n\n{code}\n\n"
        "Both work for 60 minutes. If this was not you, ignore this email or open the link and choose Deny.",
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=True,
    )
    return Response(
        {
            "status": "code_sent",
            "requestId": req.public_id,
            "statusUrl": f"{settings.PFA_PUBLIC_URL}/api/v1/agent/sign-up/{req.public_id}",
            "expiresInSeconds": 3600,
            "tell": "Check your inbox for 'Your product-film-ai sign-up code': click Approve, or read me the code.",
        },
        status=201,
    )


def _complete_signup(req: AgentSignupRequest) -> dict:
    user, ws, _ = get_or_create_account(req.email, req.name)
    brand = Brand.objects.filter(workspace=ws).order_by("id").first()
    _, raw = ApiToken.mint(user, ws, name=f"{req.client or 'agent'} sign-up", client=req.client)
    req.status = AgentSignupRequest.APPROVED
    req.token_collected = True
    req.save(update_fields=["status", "token_collected"])
    return {"status": "signed_up", "token": raw, "setup": _setup_payload(raw, ws, brand)}


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([VerifyThrottle])
def agent_verify(request):
    email = str(request.data.get("email", "")).lower().strip()
    code = str(request.data.get("code", "")).strip()
    with transaction.atomic():
        req = (
            AgentSignupRequest.objects.select_for_update()
            .filter(email=email, status=AgentSignupRequest.PENDING)
            .order_by("-id")
            .first()
        )
        if not req or req.expired or req.attempts >= 5:
            return Response({"detail": "Invalid or expired code.", "code": "invalid_code"}, status=400)
        if not secrets.compare_digest(req.code_hash, sha256(code)):
            req.attempts += 1
            req.save(update_fields=["attempts"])
            return Response({"detail": "Invalid or expired code.", "code": "invalid_code"}, status=400)
        return Response(_complete_signup(req))


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def agent_sign_up_status(request, public_id: str):
    req = get_object_or_404(AgentSignupRequest, public_id=public_id)
    if req.status == AgentSignupRequest.PENDING and req.expired:
        req.status = AgentSignupRequest.EXPIRED
        req.save(update_fields=["status"])
    if req.status == AgentSignupRequest.APPROVED and not req.token_collected:
        with transaction.atomic():
            req = AgentSignupRequest.objects.select_for_update().get(pk=req.pk)
            if not req.token_collected:
                out = _complete_signup(req)
                out["status"] = "approved"
                return Response(out)
    if req.status == AgentSignupRequest.APPROVED:
        return Response({"status": "approved", "token": None})
    return Response({"status": req.status})


@api_view(["GET", "POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([VerifyThrottle])
def agent_approve(request):
    src = request.data if request.method == "POST" else request.query_params
    r, t = str(src.get("r", "")), str(src.get("t", ""))
    req = AgentSignupRequest.objects.filter(approve_r=r).first()
    if not req or not secrets.compare_digest(req.approve_t_hash, sha256(t)):
        raise NotFound("Unknown or expired link.")
    if request.method == "GET":
        return Response({"email": req.email, "client": req.client, "status": "expired" if req.expired else req.status})
    if req.expired or req.status != AgentSignupRequest.PENDING:
        return Response({"status": "expired" if req.expired else req.status}, status=409)
    decision = request.data.get("decision")
    if decision not in ("approve", "deny"):
        raise ValidationError({"decision": "approve or deny"})
    req.status = AgentSignupRequest.APPROVED if decision == "approve" else AgentSignupRequest.DENIED
    req.save(update_fields=["status"])
    return Response({"status": req.status})


# ---------------------------------------------------------------------------- device login (pfa login)
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([SignupThrottle])
def device_start(request):
    device_code = secrets.token_urlsafe(32)
    alphabet = "BCDFGHJKLMNPQRSTVWXZ"
    user_code = "".join(secrets.choice(alphabet) for _ in range(4)) + "-" + "".join(secrets.choice(alphabet) for _ in range(4))
    DeviceAuthorization.objects.create(
        device_code_hash=sha256(device_code),
        user_code=user_code,
        client=str(request.data.get("client", ""))[:40],
        expires_at=timezone.now() + timedelta(minutes=15),
    )
    return Response(
        {
            "deviceCode": device_code,
            "userCode": user_code,
            "verificationUrl": f"{settings.PFA_WEB_URL}/device?code={user_code}",
            "interval": 2,
            "expiresIn": 900,
        },
        status=201,
    )


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def device_poll(request):
    dev = DeviceAuthorization.objects.filter(device_code_hash=sha256(str(request.data.get("deviceCode", "")))).first()
    if not dev:
        raise NotFound("Unknown device code.")
    if dev.status == "pending" and dev.expires_at < timezone.now():
        dev.status = "expired"
        dev.save(update_fields=["status"])
    if dev.status != "approved":
        return Response({"status": dev.status})
    with transaction.atomic():
        dev = DeviceAuthorization.objects.select_for_update().get(pk=dev.pk)
        if dev.status != "approved":
            return Response({"status": dev.status})
        _, raw = ApiToken.mint(dev.user, dev.workspace, name="pfa login", client=dev.client or "cli")
        dev.status = "collected"
        dev.save(update_fields=["status"])
    brand = Brand.objects.filter(workspace=dev.workspace).order_by("id").first()
    return Response({"status": "approved", "token": raw, "setup": _setup_payload(raw, dev.workspace, brand)})


@api_view(["POST"])
def device_approve(request):
    if isinstance(request.auth, ApiToken):
        # Approving a sign-in mints a personal token for the whole workspace: a person decides that in the
        # browser. A token (above all a prompt's capture token) must never be able to mint a wider one.
        raise PermissionDenied("Approve sign-ins in the web app, signed in as yourself.")
    code = str(request.data.get("userCode", "")).upper().strip()
    dev = DeviceAuthorization.objects.filter(user_code=code, status="pending", expires_at__gt=timezone.now()).first()
    if not dev:
        raise NotFound("Unknown or expired code.")
    dev.status = "approved" if request.data.get("decision", "approve") == "approve" else "denied"
    dev.user = request.user
    dev.workspace = workspace_for(request)
    dev.save(update_fields=["status", "user", "workspace"])
    return Response({"status": dev.status})


# ---------------------------------------------------------------------------- web sign-in
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def csrf(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([SignupThrottle])
def login_request(request):
    data = EmailIn(data=request.data)
    data.is_valid(raise_exception=True)
    email = data.validated_data["email"].lower()
    if is_disposable(email):
        return Response({"detail": "Throwaway inboxes are refused.", "code": "disposable_email"}, status=400)
    code = send_login_code(email)
    out = {"status": "code_sent"}
    if settings.DEBUG and settings.PFA_LOOPBACK_ONLY:
        out["devCode"] = code  # local development only: no mail server needed
    return Response(out)


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([VerifyThrottle])
def login_verify(request):
    email = str(request.data.get("email", "")).lower().strip()
    if not check_login_code(email, str(request.data.get("code", ""))):
        return Response({"detail": "Invalid or expired code.", "code": "invalid_code"}, status=400)
    user, _, _ = get_or_create_account(email, str(request.data.get("name", "")))
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response(_me(request, user))


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response(status=204)


def _me(request, user) -> dict:
    request.user = user
    ws = workspace_for(request)
    m = Membership.objects.filter(user=user, workspace=ws).first()
    return {
        "id": user.id,
        "email": user.email,
        "name": user.first_name,
        "workspace": WorkspaceSerializer(ws).data,
        "role": m.role if m else None,
        "workspaces": [{**WorkspaceSerializer(x.workspace).data, "role": x.role}
                       for x in Membership.objects.filter(user=user).select_related("workspace").order_by("id")],
    }


@api_view(["GET"])
def me(request):
    out = _me(request, request.user)
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    out["token"] = {"kind": tok.kind, "brand": tok.brand_id, "expires_at": tok.expires_at} if tok else None
    out["brands"] = BrandSerializer(brands_for(request), many=True).data
    out["publicUrl"] = settings.PFA_PUBLIC_URL
    out["webUrl"] = settings.PFA_WEB_URL
    out["localMode"] = bool(settings.PFA_LOCAL_MODE)
    # This label belongs to the local UI only. Keep it out of team sessions, agent
    # credentials, brand metadata and published film identities.
    if settings.PFA_LOCAL_MODE and tok is None:
        out["deviceName"] = socket.gethostname().removesuffix(".local").strip() or "Local workspace"
    return Response(out)


# ---------------------------------------------------------------------------- tokens
@api_view(["GET", "POST"])
def tokens(request):
    if _is_capture(request):
        raise PermissionDenied("A prompt's capture token cannot list or mint tokens.")
    ws = workspace_for(request)
    if request.method == "POST":
        brand_id = request.data.get("brand")
        brand = None
        if brand_id not in (None, ""):
            brand = brands_for(request).filter(pk=_brand_pk(brand_id)).first() if _brand_pk(brand_id) else None
            if not brand:
                raise ValidationError({"brand": "No such brand in this workspace."})
        kind = ApiToken.CAPTURE if request.data.get("kind") == "capture" else ApiToken.PERSONAL
        if kind == ApiToken.CAPTURE:
            require_publisher(request)  # a capture token uploads films, which viewers cannot
            if not brand:
                # Without a brand it would record for every brand in the workspace.
                raise ValidationError({"brand": "A prompt's token is for one brand: pass its id."})
        t, raw = ApiToken.mint(request.user, ws, kind=kind, brand=brand, name=str(request.data.get("name", "token"))[:80],
                               client=str(request.data.get("client", ""))[:40])
        return Response({**TokenSerializer(t).data, "token": raw}, status=201)
    qs = ApiToken.objects.filter(workspace=ws, user=request.user, revoked_at__isnull=True).order_by("-id")
    return Response(TokenSerializer(qs, many=True).data)


@api_view(["DELETE"])
def token_revoke(request, pk: int):
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if tok and tok.kind == ApiToken.CAPTURE:
        # A prompt's token acts as its person but must not lock them out of their own logins.
        raise PermissionDenied("A capture token cannot revoke tokens.")
    t = ApiToken.objects.filter(pk=pk, user=request.user).first()
    if not t:
        # A GitHub Action key belongs to the team's repo, not to the person who made it: any owner or
        # editor of its workspace can revoke it (Settings lists them all).
        t = ApiToken.objects.filter(pk=pk, kind=ApiToken.CI, workspace=workspace_for(request)).first()
        if not t:
            raise NotFound("Not found.")
        require_publisher(request)
    t.revoked_at = timezone.now()
    t.save(update_fields=["revoked_at"])
    return Response(status=204)


# ---------------------------------------------------------------------------- brands & members
def _lock_hand_set(data: dict, brand: Brand | None) -> None:
    """A colour or font someone changes by hand is theirs: lock it so nothing learned replaces it.

    A request that sends ``locked`` itself says exactly what is locked (the Brand page's "use the
    product's" sends it without the key), and a value sent unchanged locks nothing.
    """
    if "locked" in data:
        return
    locked = set(brand.locked or []) if brand else set()
    before = locked.copy()
    for section in ("colors", "fonts"):
        old = (getattr(brand, section, None) or {}) if brand else {}
        for k, v in (data.get(section) or {}).items():
            if old.get(k) != v:
                locked.add(f"{section}.{k}")
    if locked != before:
        data["locked"] = sorted(locked)


@api_view(["GET", "POST"])
def brands(request):
    if request.method == "POST":
        require_publisher(request)
        s = BrandSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        _lock_hand_set(s.validated_data, None)
        brand = s.save(workspace=workspace_for(request))
        if brand.website:
            from integrations.queue import enqueue
            from integrations.tasks import read_brand

            enqueue(read_brand, brand.id)
        return Response(BrandSerializer(brand).data, status=201)
    return Response(BrandSerializer(brands_for(request).order_by("id"), many=True).data)


@api_view(["GET", "PATCH", "DELETE"])
def brand_detail(request, pk: int):
    brand = get_object_or_404(brands_for(request), pk=pk)
    if request.method == "GET":
        data = BrandSerializer(brand).data
        # The webhook secret lets its holder forge pushes and merged pull requests (which start runner
        # jobs), so only owners and editors, with their own login, see it.
        if not _is_capture(request) and membership(request.user, brand.workspace).can_publish:
            data["github_webhook_secret"] = brand.github_secret
        return Response(data)
    require_publisher(request)
    if request.method == "DELETE":
        if brands_for(request).count() <= 1:
            raise ValidationError("A workspace keeps at least one brand.")
        brand.delete()
        return Response(status=204)
    s = BrandSerializer(brand, data=request.data, partial=True)
    s.is_valid(raise_exception=True)
    if "style" in s.validated_data:
        s.validated_data["style"] = {**brand.resolved_style, **s.validated_data["style"]}
    _lock_hand_set(s.validated_data, brand)
    old_site = brand.website
    brand = s.save()
    if request.FILES.get("logo"):
        brand.logo = request.FILES["logo"]
        brand.save(update_fields=["logo"])
    if brand.website and brand.website != old_site:
        from integrations.queue import enqueue
        from integrations.tasks import read_brand

        enqueue(read_brand, brand.id)
    return Response(BrandSerializer(brand).data)


@api_view(["POST"])
def brand_read(request, pk: int):
    """Read the logo, colours and fonts from the brand's website again."""
    brand = get_object_or_404(brands_for(request), pk=pk)
    require_publisher(request)  # it rewrites the brand's look
    if not brand.website:
        raise ValidationError({"website": "Set the brand's website first."})
    brand.read_status = "queued"
    brand.save(update_fields=["read_status"])
    from integrations.queue import enqueue
    from integrations.tasks import read_brand

    enqueue(read_brand, brand.id)
    return Response({"status": "queued"}, status=status.HTTP_202_ACCEPTED)


def _team_member(request) -> Membership:
    """The caller's own membership, for the team endpoints. Tokens other than a person's own are refused."""
    if _is_capture(request):
        # A prompt's token acts as its person: as an owner it could otherwise invite anyone, as anything.
        raise PermissionDenied("A prompt's capture token cannot see or change the team.")
    return membership(request.user, workspace_for(request))


@api_view(["GET", "POST"])
def members(request):
    me_m = _team_member(request)
    ws = me_m.workspace
    if request.method == "POST":
        if me_m.role != Membership.OWNER:
            raise PermissionDenied("Only owners invite people.")
        try:
            email = serializers.EmailField(max_length=254).run_validation(request.data.get("email")).lower()
        except ValidationError as exc:
            raise ValidationError({"email": exc.detail}) from None
        role = request.data.get("role", Membership.EDITOR)
        if not isinstance(role, str) or role not in dict(Membership.ROLES):
            raise ValidationError({"role": "owner, editor or viewer"})
        with transaction.atomic():
            # Someone new gets no workspace of their own: the one they are invited to is the one they sign in to.
            user, _, _ = get_or_create_account(email, workspace=False)
            m, created = Membership.objects.get_or_create(user=user, workspace=ws, defaults={"role": role})
        if not created:
            # Inviting again must not quietly change a role (or demote the last owner): that is a role change.
            return Response({"detail": f"{email} is already in this workspace ({m.role}). Change their role in the team list.",
                             "code": "already_member"}, status=409)
        send_mail(
            "You were added to a product-film-ai workspace",
            f"{request.user.email} added you to {ws.name} as {m.get_role_display().lower()}. "
            f"Sign in at {settings.PFA_WEB_URL}/login with this email.",
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=True,
        )
        return Response(MembershipSerializer(m).data, status=201)
    return Response(MembershipSerializer(Membership.objects.filter(workspace=ws).select_related("user").order_by("id"),
                                         many=True).data)


@api_view(["PATCH", "DELETE"])
def member_detail(request, pk: int):
    """PATCH {role}: owners change someone's role. DELETE: owners remove someone, or anyone leaves."""
    me_m = _team_member(request)
    m = get_object_or_404(Membership.objects.select_related("user"), pk=pk, workspace=me_m.workspace)
    leaving = request.method == "DELETE" and m.pk == me_m.pk
    if not leaving and me_m.role != Membership.OWNER:
        raise PermissionDenied("Only owners change roles or remove people.")
    if request.method == "DELETE":
        remove_member(m)
        return Response(status=204)
    set_member_role(m, request.data.get("role"))
    return Response(MembershipSerializer(m).data)
