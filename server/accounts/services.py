"""Account helpers shared by views, tasks and management commands."""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from .models import ApiToken, Brand, LoginCode, Membership, Workspace, sha256

User = get_user_model()

DISPOSABLE_DOMAINS = {
    "mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com",
    "trashmail.com", "sharklasers.com", "getnada.com", "dispostable.com", "maildrop.cc",
}


def six_digit_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def is_disposable(email: str) -> bool:
    return email.rsplit("@", 1)[-1].lower() in DISPOSABLE_DOMAINS


@transaction.atomic
def get_or_create_account(email: str, name: str = "", *, workspace: bool = True) -> tuple[User, Workspace | None, bool]:
    """The user for ``email`` and their first workspace, creating both if needed.

    ``workspace=False`` (an invite) creates only the person, so the workspace they are invited to is
    their first: they sign in to the team's films, not to an empty workspace of their own.
    """
    email = email.strip().lower()
    user = User.objects.filter(email__iexact=email).first()
    created = False
    if not user:
        user = User.objects.create_user(username=email[:150], email=email, first_name=name[:150])
        user.set_unusable_password()
        user.save()
        created = True
    m = Membership.objects.filter(user=user).select_related("workspace").order_by("id").first()
    if m:
        return user, m.workspace, created
    if not workspace:
        return user, None, created
    company = email.split("@")[-1].split(".")[0].capitalize()
    ws = Workspace.objects.create(name=f"{name or company}'s workspace" if name else company)
    Membership.objects.create(user=user, workspace=ws, role=Membership.OWNER)
    Brand.objects.create(workspace=ws, name=company)
    return user, ws, created


def membership(user, workspace) -> Membership:
    m = Membership.objects.filter(user=user, workspace=workspace).first()
    if not m:
        raise NotFound("Not found.")
    return m


def _keep_an_owner(member: Membership) -> None:
    """Refuse to take the last owner's role away: nobody could invite people or change roles after."""
    owners = (Membership.objects.select_for_update()
              .filter(workspace_id=member.workspace_id, role=Membership.OWNER).values_list("pk", flat=True))
    if not [pk for pk in owners if pk != member.pk]:
        raise ValidationError({"detail": "A workspace keeps at least one owner: make someone else an owner first.",
                               "code": "last_owner"})


@transaction.atomic
def set_member_role(member: Membership, role) -> Membership:
    if not isinstance(role, str) or role not in dict(Membership.ROLES):
        raise ValidationError({"role": "owner, editor or viewer"})
    if member.role == Membership.OWNER and role != Membership.OWNER:
        _keep_an_owner(member)
    member.role = role
    member.save(update_fields=["role"])
    return member


@transaction.atomic
def remove_member(member: Membership) -> None:
    """Take someone out of a workspace, with every token they had in it.

    Their tokens already stop working without a membership; revoking them as well means an old laptop
    or GitHub Action key does not come back to life if the person is invited again.
    """
    if member.role == Membership.OWNER:
        _keep_an_owner(member)
    ApiToken.objects.filter(user_id=member.user_id, workspace_id=member.workspace_id, revoked_at__isnull=True).update(
        revoked_at=timezone.now())
    member.delete()


def workspace_for(request) -> Workspace:
    """The workspace a request acts in: the token's, or the user's first."""
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if tok:
        return tok.workspace
    wid = request.headers.get("X-Workspace", "")
    qs = Membership.objects.filter(user=request.user).select_related("workspace")
    if wid.isascii() and wid.isdigit() and len(wid) <= 18:  # anything else is ignored, never a 500
        m = qs.filter(workspace_id=int(wid)).first()
        if m:
            return m.workspace
    m = qs.order_by("id").first()
    if not m:
        _, ws, _ = get_or_create_account(request.user.email or f"{request.user.username}@localhost")
        return ws
    return m.workspace


def brands_for(request):
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    qs = Brand.objects.filter(workspace=workspace_for(request))
    if tok and tok.brand_id:
        qs = qs.filter(pk=tok.brand_id)
    return qs


def _brand_pk(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        pk = int(str(value).strip())
    except ValueError:
        return None
    return pk if 0 < pk < 2**63 else None  # out of range is no brand (it used to overflow the database driver)


def brand_for(request, brand_id=None, repo_remote: str | None = None, default_id=None) -> Brand:
    """The brand a request acts for: explicit id > the repo's remote > ``default_id`` > the first."""
    qs = brands_for(request)
    if brand_id:
        b = qs.filter(pk=_brand_pk(brand_id)).first() if _brand_pk(brand_id) else None
        if not b:
            raise NotFound("Brand not found.")
        return b
    if repo_remote:
        b = brand_for_remote(qs, repo_remote)
        if b:
            return b
    if default_id and _brand_pk(default_id):
        b = qs.filter(pk=_brand_pk(default_id)).first()
        if b:
            return b
    b = qs.order_by("id").first()
    if not b:
        raise NotFound("No brand in this workspace.")
    return b


def normalize_remote(url: str) -> str:
    """``git@github.com:acme/app.git``, ``https://github.com/acme/app`` -> ``github.com/acme/app``."""
    if not isinstance(url, str):  # a repoRemote from a JSON body can be anything
        return ""
    u = url.strip().lower()
    for prefix in ("ssh://", "https://", "http://", "git://"):
        if u.startswith(prefix):
            u = u[len(prefix):]
    if "@" in u.split("/", 1)[0]:
        u = u.split("@", 1)[1]
    u = u.replace(":", "/").removesuffix(".git").rstrip("/")
    return u


def brand_for_remote(qs, repo_remote: str) -> Brand | None:
    norm = normalize_remote(repo_remote)
    if not norm:
        return None
    for b in qs:
        if norm in [normalize_remote(r) for r in (b.repo_remotes or [])]:
            return b
    return None


def require_publisher(request, *, allow_capture: bool = False) -> None:
    """Owners and editors only. Viewers watch and comment; they do not change what people see.

    ``allow_capture`` lets a Record prompt's capture token through (to upload a take, or to say a film
    is still accurate). The role check still applies to the person the token acts for.
    """
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if tok and tok.kind == ApiToken.CAPTURE and not allow_capture:
        raise PermissionDenied("A prompt's capture token cannot do this. Use your own login (pfa login).")
    m = membership(request.user, workspace_for(request))
    if not m.can_publish:
        raise PermissionDenied("Your role cannot publish films (owner or editor needed).")


def send_login_code(email: str) -> str:
    code = six_digit_code()
    LoginCode.objects.create(email=email.lower(), code_hash=sha256(code), expires_at=timezone.now() + timedelta(minutes=15))
    send_mail(
        "Your product-film-ai sign-in code",
        f"Your sign-in code is:\n\n{code}\n\nIt works for 15 minutes. If you did not ask for it, ignore this email.",
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=True,
    )
    return code


def check_login_code(email: str, code: str) -> bool:
    # Only the latest code can be used. An earlier code stays retired after a successful login.
    codes = LoginCode.objects.filter(email=email.lower())
    lc = codes.order_by("-id").first()
    if not lc or lc.used or lc.attempts >= 5 or lc.expires_at <= timezone.now():
        return False
    # Recheck eligibility in the write so simultaneous requests cannot redeem a code twice
    # or lose an attempt. A new code issued during verification also invalidates this one.
    current = codes.filter(pk=lc.pk, used=False, attempts__lt=5, expires_at__gt=timezone.now()).filter(
        pk=codes.order_by("-id").values("pk")[:1]
    )
    if not secrets.compare_digest(lc.code_hash, sha256(code.strip())):
        current.update(attempts=F("attempts") + 1)
        return False
    return current.update(used=True) == 1


def mint_capture_token(user, workspace, brand, client="prompt") -> tuple[ApiToken, str]:
    return ApiToken.mint(user, workspace, kind=ApiToken.CAPTURE, brand=brand, name="Record prompt", client=client, days=14)
