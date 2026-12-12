"""Film domain logic: taking uploads, making versions, edits, staleness and prompts."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from pydantic import ValidationError as PydanticError
from rest_framework.exceptions import NotFound, PermissionDenied, Throttled, ValidationError

from accounts.models import ApiToken, Brand
from pfa.manifest import MAX_DURATION_S, Manifest
from pfa.secrets import SecretScanner
from rendering.client import start_render

from .models import DocsSection, Feature, Film, RecordRequest, Take, Version

EDITABLE_BEAT_KEYS = {"say", "caption", "hidden", "callout", "zoom", "highlight", "chapter"}
EDITABLE_TOP_KEYS = {"title", "kicker", "subtitle", "beats", "style", "unbooth"}
STYLE_KEYS = {
    "voice", "music", "music_volume", "burn_captions", "zoom", "zoom_strength", "cursor",
    "click_sounds", "key_sounds", "title_card", "end_card", "background", "quality",
}


def _sha256_file(f) -> str:
    h = hashlib.sha256()
    for chunk in f.chunks():
        h.update(chunk)
    f.seek(0)
    return h.hexdigest()


def _rate_limit(brand: Brand) -> None:
    key = f"uploads:{brand.id}:{timezone.now():%Y%m%d%H}"
    n = cache.get_or_set(key, 0, 3700)
    if n >= settings.PFA_UPLOADS_PER_HOUR:
        raise Throttled(detail=f"At most {settings.PFA_UPLOADS_PER_HOUR} uploads per brand per hour.")
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 3700)


@transaction.atomic
def ingest_take(request, brand: Brand, manifest_file, footage, poster) -> tuple[Film, Take, Version]:
    """Validate an uploaded take, then make (or add to) its film and queue a render."""
    try:
        raw = json.loads(manifest_file.read().decode())
        manifest = Manifest.model_validate(raw)
    except (ValueError, UnicodeDecodeError, PydanticError) as exc:
        raise ValidationError({"manifest": f"Not a valid take manifest: {str(exc)[:600]}"})
    if not manifest.confirmation_code or manifest.confirmation_code != manifest.compute_confirmation_code():
        raise ValidationError(
            {"manifest": "The confirmation code does not match this manifest. Run film_review again.", "code": "bad_confirmation"}
        )
    if footage.size > settings.PFA_MAX_FOOTAGE_BYTES:
        raise ValidationError({"footage": "The footage is too large."})
    if manifest.footage_sha256 and _sha256_file(footage) != manifest.footage_sha256:
        raise ValidationError({"footage": "The footage does not match the reviewed take."})
    if manifest.footage_duration > MAX_DURATION_S + 1:
        raise ValidationError({"manifest": "A take is at most 10 minutes."})
    # Defence in depth: scan the lines and screen text again on the server.
    scanner = SecretScanner()
    items = []
    for b in manifest.beats:
        items += [(f"{b.id} narration", b.say + "\n" + (b.caption or "")), (f"{b.id} screen", b.screen_text)]
    findings = scanner.scan_many(items)
    if findings:
        raise ValidationError(
            {"manifest": "The take contains something that looks like a secret: "
             + ", ".join(sorted({f'{f.kind} in {f.where}' for f in findings})), "code": "secret_found"}
        )
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    _rate_limit(brand)

    features = list(Feature.objects.filter(brand=brand, public_id__in=manifest.feature_ids))
    sections = list(DocsSection.objects.filter(source__brand=brand, public_id__in=manifest.docs_section_ids))

    if manifest.film_id:
        film = Film.objects.select_for_update().filter(brand=brand, public_id=manifest.film_id, deleted_at__isnull=True).first()
        if not film:
            raise NotFound(f"No film {manifest.film_id} in this brand.")
        if film.latest_version and film.latest_version.status in (Version.QUEUED, Version.RENDERING):
            raise ValidationError(
                {"detail": "This film is still rendering its last take. Record it again once that finishes.", "code": "still_rendering"}
            )
        # A re-record keeps every link the film has.
        missing_f = set(film.features.values_list("public_id", flat=True)) - set(manifest.feature_ids)
        missing_s = set(film.docs_sections.values_list("public_id", flat=True)) - set(manifest.docs_section_ids)
        if missing_f or missing_s:
            raise ValidationError(
                {"detail": "A re-record must keep every feature and docs section the film is linked to: "
                 + ", ".join(sorted(missing_f | missing_s)), "code": "links_dropped"}
            )
        film.title = manifest.title
        film.kind = manifest.kind
    else:
        film = Film.objects.create(brand=brand, title=manifest.title, kind=manifest.kind, created_by=request.user)
    if manifest.watch_paths:
        film.watch_paths = manifest.watch_paths
    film.save()
    if features:
        film.features.add(*features)
    if sections:
        film.docs_sections.add(*sections)

    number = (film.takes.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    take = Take(
        film=film,
        number=number,
        manifest=manifest.model_dump(mode="json"),
        confirmation_code=manifest.confirmation_code,
        footage_seconds=manifest.footage_duration,
        git_commit=(manifest.git.commit or "")[:40],
        uploaded_by=request.user,
        token_kind=tok.kind if tok else ApiToken.PERSONAL,
    )
    take.footage.save("footage.mp4", footage, save=False)
    take.poster.save("poster.jpg", poster, save=False)
    take.save()

    # A re-record from a prompt's capture token waits for a person before it replaces what people see.
    awaiting = bool(manifest.film_id) and take.token_kind == ApiToken.CAPTURE and film.published_version_id is not None
    version = Version.objects.create(take=take, number=1, edits={}, awaiting_publish=awaiting, created_by=request.user)
    if tok:
        RecordRequest.objects.filter(token=tok, film__isnull=True).update(film=film, state=RecordRequest.DONE)
    start_render(version.id)
    return film, take, version


def validate_edits(edits: dict, take: Take) -> dict:
    if not isinstance(edits, dict):
        raise ValidationError({"edits": "must be an object"})
    unknown = set(edits) - EDITABLE_TOP_KEYS
    if unknown:
        raise ValidationError({"edits": f"Unknown keys: {', '.join(sorted(unknown))}"})
    beat_ids = {b["id"] for b in take.manifest["beats"]}
    beats = edits.get("beats") or {}
    if not isinstance(beats, dict):
        raise ValidationError({"edits": "beats must be an object keyed by beat id"})
    for bid, e in beats.items():
        if bid not in beat_ids:
            raise ValidationError({"edits": f"No beat {bid} in this take."})
        if not isinstance(e, dict) or set(e) - EDITABLE_BEAT_KEYS:
            raise ValidationError({"edits": f"beats.{bid} may set {', '.join(sorted(EDITABLE_BEAT_KEYS))}"})
        if "say" in e and (not isinstance(e["say"], str) or not e["say"].strip() or len(e["say"]) > 400):
            raise ValidationError({"edits": f"beats.{bid}.say must be 1-400 characters"})
        if "zoom" in e and e["zoom"] not in ("auto", "off"):
            raise ValidationError({"edits": f"beats.{bid}.zoom is auto or off"})
    if all((beats.get(b) or {}).get("hidden") for b in beat_ids):
        raise ValidationError({"edits": "Keep at least one beat visible."})
    style = edits.get("style") or {}
    if set(style) - STYLE_KEYS:
        raise ValidationError({"edits": f"Unknown style keys: {', '.join(sorted(set(style) - STYLE_KEYS))}"})
    if "title" in edits and (not str(edits["title"]).strip() or len(str(edits["title"])) > 120):
        raise ValidationError({"edits": "title must be 1-120 characters"})
    findings = SecretScanner().scan(json.dumps(edits), "edits")
    if findings:
        raise ValidationError({"edits": "The edits contain something that looks like a secret."})
    return edits


def new_version(request, film: Film, edits: dict | None = None, take: Take | None = None) -> Version:
    take = take or film.latest_take
    if not take:
        raise ValidationError({"detail": "This film has no take yet."})
    latest = Version.objects.filter(take__film=film).order_by("-id").first()
    if latest and latest.status in (Version.QUEUED, Version.RENDERING):
        raise ValidationError({"detail": "The last version is still rendering.", "code": "still_rendering"})
    base = Version.objects.filter(take=take).order_by("-id").first()
    merged = dict(base.edits) if base else {}
    if edits:
        validate_edits(edits, take)
        for k, v in edits.items():
            if k == "beats":
                beats = dict(merged.get("beats") or {})
                for bid, e in v.items():
                    beats[bid] = {**(beats.get(bid) or {}), **e}
                merged["beats"] = beats
            elif k == "style":
                merged["style"] = {**(merged.get("style") or {}), **v}
            else:
                merged[k] = v
    number = (Version.objects.filter(take__film=film).count()) + 1
    with transaction.atomic():
        v = Version.objects.create(take=take, number=number, edits=merged, created_by=request.user)
        start_render(v.id)
    return v


def publish_version(film: Film, version: Version) -> None:
    if version.status != Version.READY:
        raise ValidationError({"detail": "Only a ready version can be published."})
    version.awaiting_publish = False
    version.save(update_fields=["awaiting_publish"])
    film.published_version = version
    film.stale = False
    film.stale_reasons = []
    film.save(update_fields=["published_version", "stale", "stale_reasons", "updated_at"])


def mark_still_accurate(film: Film, reason: str, checked_at=None) -> None:
    film.stale = False
    film.stale_reasons = []
    film.stale_checked_at = checked_at or timezone.now()
    film.save(update_fields=["stale", "stale_reasons", "stale_checked_at", "updated_at"])


def record_prompt(request, brand: Brand, *, feature_ids=None, section_ids=None, film: Film | None = None,
                  instructions: str = "", own_login: bool = False) -> dict:
    """The prompt a person pastes into their coding agent. It carries a scoped capture token."""
    from accounts.services import mint_capture_token

    token_line = ""
    raw = None
    req = RecordRequest.objects.create(brand=brand, film=film, instructions=instructions[:2000], created_by=request.user)
    if feature_ids:
        req.features.set(Feature.objects.filter(brand=brand, public_id__in=feature_ids))
    if section_ids:
        req.docs_sections.set(DocsSection.objects.filter(source__brand=brand, public_id__in=section_ids))
    if not own_login:
        tok, raw = mint_capture_token(request.user, brand.workspace, brand)
        req.token = tok
        req.save(update_fields=["token"])
        token_line = f"PFA_TOKEN={raw} "
    what = []
    for f in req.features.all():
        what.append(f'the feature "{f.title}" (featureIds: ["{f.public_id}"])')
    for s in req.docs_sections.all():
        what.append(f'the docs section "{s.heading}" on {s.page_title} (docsSectionIds: ["{s.public_id}"])')
    if film:
        what.append(f'a new take of the film "{film.title}" (filmId: "{film.public_id}")')
    target = "; ".join(what) if what else "the most important flow of this product"
    install = f"{token_line}PFA_API_URL={settings.PFA_PUBLIC_URL} pfa install"
    prompt = (
        f"Use product-film-ai to record a narrated product film of {target}.\n\n"
        f"1. If the `film_guide` tool is not available, install it once: `pipx install product-film-ai` "
        f"(or `pip install product-film-ai[agent]`), then run `{install}` and reload your MCP servers.\n"
        f"2. Call film_guide, then film_check, and tell me what it found before you start anything.\n"
        f"3. Start a throwaway demo instance of the app, record it with film_start / film_beat, "
        f"then film_review, film_upload and film_finish.\n"
        f"Request id: {req.public_id}."
        + (f"\n\nNotes from the team: {instructions.strip()}" if instructions.strip() else "")
    )
    return {"prompt": prompt, "requestId": req.public_id, "token": raw, "install": install}


def comments_for_agent(film: Film, include_resolved: bool = False):
    from .models import Comment

    qs = Comment.objects.filter(film=film, parent__isnull=True, sent_to_agent=True)
    if not include_resolved:
        qs = qs.filter(resolved=False)
    return qs.select_related("author").prefetch_related("replies")


def detect_stale_from_push(brand: Brand, commits: list[dict]) -> list[Film]:
    """Mark films whose watched paths a push touched."""
    touched: list[tuple[str, dict]] = []
    for c in commits:
        for p in (c.get("added") or []) + (c.get("modified") or []) + (c.get("removed") or []):
            touched.append((p, c))
    flagged = []
    for film in Film.objects.filter(brand=brand, deleted_at__isnull=True).exclude(watch_paths=[]):
        reasons = list(film.stale_reasons or [])
        hit = False
        for path, c in touched:
            if any(path == w or path.startswith(w.rstrip("/") + "/") for w in film.watch_paths):
                entry = {"type": "code", "commit": c.get("id", "")[:40], "message": (c.get("message") or "")[:200], "path": path,
                         "at": c.get("timestamp") or timezone.now().isoformat()}
                if entry not in reasons:
                    reasons.append(entry)
                hit = True
        if hit:
            film.stale = True
            film.stale_reasons = reasons[-50:]
            film.save(update_fields=["stale", "stale_reasons", "updated_at"])
            flagged.append(film)
    return flagged


def secret_token(n: int = 16) -> str:
    return secrets.token_hex(n)


def trash(film: Film) -> None:
    film.deleted_at = timezone.now()
    film.save(update_fields=["deleted_at"])


def purge_cutoff():
    return timezone.now() - timedelta(days=30)


def require_brand_access(request, film: Film) -> None:
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if tok and tok.brand_id and tok.brand_id != film.brand_id:
        raise PermissionDenied("This token is for another brand.")
