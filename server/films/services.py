"""Film domain logic: taking uploads, making versions, edits, staleness and prompts."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError as InvalidURL
from django.core.validators import URLValidator
from django.db import transaction
from django.utils import timezone
from pydantic import ValidationError as PydanticError
from rest_framework.exceptions import NotFound, PermissionDenied, Throttled, ValidationError

from accounts.models import ApiToken, Brand, Membership
from accounts.services import brand_for, brands_for, normalize_remote
from pfa.direction import FORMATS, brief_prompt, brief_style, validate_brief
from pfa.manifest import MAX_DURATION_S, Manifest, max_trim
from pfa.secrets import SecretScanner
from pfa_server import parsers
from rendering.client import start_render

from . import impact
from .models import DocsSection, Feature, Film, RecordRequest, Runner, RunnerJob, Take, Version

EDITABLE_BEAT_KEYS = {"say", "caption", "hidden", "callout", "zoom", "highlight", "chapter", "framing", "trim_end"}
EDITABLE_TOP_KEYS = {"title", "product_name", "palette", "kicker", "subtitle", "headline", "payoff", "cta", "beats", "style", "unbooth"}
STYLE_KEYS = {
    "opening", "pace", "progress", "spotlight", "caption_mode", "social_format",
    "voice", "music", "music_volume", "burn_captions", "show_labels", "zoom", "zoom_strength", "cursor",
    "click_sounds", "key_sounds", "title_card", "end_card", "background", "frame", "quality",
}
STYLE_CHOICES = {
    "opening": {"title", "result"},
    "pace": {"standard", "brisk", "guided"},
    "caption_mode": {"classic", "phrase"},
    "social_format": set(FORMATS),
    "music": {"calm", "upbeat", "focus", "none"},
    "zoom": {"auto", "off"},
    "background": {"brand", "light", "dark"},
    "frame": {"auto", "browser", "window", "none"},
    "quality": {"720p", "1080p"},
}

# Docs films: how many sections one film covers, and how many films one plan lists.
DOCS_SECTIONS_PER_FILM = 6
DOCS_PLAN_LIMIT = 25


def _sha256_file(f) -> str:
    h = hashlib.sha256()
    for chunk in f.chunks():
        h.update(chunk)
    f.seek(0)
    return h.hexdigest()


def _upload_key(brand: Brand) -> str:
    return f"uploads:{brand.id}:{timezone.now():%Y%m%d%H}"


def uploads_left(brand: Brand) -> int:
    try:
        n = cache.get(_upload_key(brand)) or 0
    except Exception:  # cache down: do not block the agent on a count
        n = 0
    return max(0, settings.PFA_UPLOADS_PER_HOUR - int(n))


def _rate_limit(brand: Brand) -> None:
    key = _upload_key(brand)
    n = cache.get_or_set(key, 0, 3700)
    if n >= settings.PFA_UPLOADS_PER_HOUR:
        raise Throttled(detail=f"At most {settings.PFA_UPLOADS_PER_HOUR} uploads per brand per hour.")
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 3700)


def _request_for_take(request, manifest: Manifest, tok: ApiToken | None) -> RecordRequest | None:
    """The Record request a take answers: the one it names, else the prompt token's own."""
    if manifest.request_id:
        req = RecordRequest.objects.filter(brand__in=brands_for(request), public_id=manifest.request_id).first()
        if req:
            return req
    if tok and tok.kind == ApiToken.CAPTURE:
        return RecordRequest.objects.filter(token=tok).order_by("-id").first()
    return None


@transaction.atomic
def ingest_take(request, manifest_file, footage, poster, brand_hint=None) -> tuple[Film, Take, Version]:
    """Validate an uploaded take, then make (or add to) its film and queue a render.

    The brand is, in order: the manifest's ``brand_id`` (film_start's brandId), the Record request's
    brand, the brand whose repo remotes include the take's git remote, ``brand_hint`` (the machine's
    default brand), the first brand the token can see.
    """
    try:
        raw = parsers.loads(manifest_file.read().decode())  # no NUL, lone surrogate or Infinity reaches the database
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
    last = 0
    for beat in manifest.beats:
        if max(beat.footage_start, beat.footage_end) > MAX_DURATION_S + 1:
            raise ValidationError({"manifest": "Beat is outside the ten-minute take.", "code": "invalid_footage_range"})
        start, end = round(beat.footage_start * manifest.fps), round(beat.footage_end * manifest.fps)
        if start < last or start >= end:
            raise ValidationError({"manifest": "Each beat must contain at least one frame in order within the take.",
                                   "code": "invalid_footage_range"})
        last = end
    # Defence in depth: scan the lines and screen text again on the server.
    scanner = SecretScanner()
    findings = scanner.scan_many(manifest.review_text())
    if findings:
        raise ValidationError(
            {"manifest": "The take contains something that looks like a secret: "
             + ", ".join(sorted({f'{f.kind} in {f.where}' for f in findings})), "code": "secret_found"}
        )
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    req = _request_for_take(request, manifest, tok)
    if manifest.brand_id:
        brand = brand_for(request, manifest.brand_id)
    elif req:
        brand = req.brand
    else:
        brand = brand_for(request, None, manifest.git.remote, default_id=brand_hint)
    if req and req.brand_id != brand.id:
        req = None  # a request for another brand does not apply to this take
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
        # Live metadata follows the published version, even during a review.
        if not film.published_version_id:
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
    _learn_look(brand, manifest)

    # A re-record from a prompt's capture token waits for a person before it replaces what people see,
    # unless the request asked for it to go live (auto-refresh with auto-publish on).
    awaiting = (
        bool(manifest.film_id)
        and take.token_kind == ApiToken.CAPTURE
        and film.published_version_id is not None
        and not (req and req.auto_publish)
    )
    number = Version.objects.filter(take__film=film).count() + 1
    direction = brief_style(req.brief) if req and req.brief else {}
    version = Version.objects.create(take=take, number=number, edits={"style": direction} if direction else {}, awaiting_publish=awaiting, created_by=request.user)
    if req:
        if req.film_id is None:
            req.film = film
        req.state = RecordRequest.DONE
        req.reason = ""
        req.save(update_fields=["film", "state", "reason", "updated_at"])
        RunnerJob.objects.filter(request=req, film__isnull=True).update(film=film)
    start_render(version.id)
    return film, take, version


def _learn_look(brand: Brand, manifest: Manifest) -> None:
    """Remember the product's look the recorder read, so films re-rendered later and takes from a
    terminal (which has no look to read) are cut in it too. Newer values replace older ones."""
    from rendering.brand_look import clean_look

    found = clean_look(manifest.look.model_dump() if manifest.look else None)
    if not found:
        return
    learned = {**(brand.learned_look or {}), **found}
    if learned != brand.learned_look:
        type(brand).objects.filter(pk=brand.pk).update(learned_look=learned)
        brand.learned_look = learned


def validate_style_values(style: dict, field: str = "style") -> None:
    """Reject style values the renderer does not know, with a message an agent can act on."""
    for key, allowed in STYLE_CHOICES.items():
        if key in style and (not isinstance(style[key], str) or style[key] not in allowed):
            raise ValidationError({field: f"style.{key} is one of {', '.join(sorted(allowed))}"})
    for key, lo, hi in (("music_volume", 0.0, 1.0), ("zoom_strength", 0.0, 2.0)):
        if key in style:
            try:
                v = float(style[key])
            except (TypeError, ValueError, OverflowError):  # OverflowError: an integer with hundreds of digits
                raise ValidationError({field: f"style.{key} is a number"})
            if not lo <= v <= hi:
                raise ValidationError({field: f"style.{key} is between {lo} and {hi}"})
    for key in ("progress", "spotlight", "burn_captions", "show_labels", "cursor", "click_sounds", "key_sounds", "title_card", "end_card"):
        if key in style and not isinstance(style[key], bool):
            raise ValidationError({field: f"style.{key} is true or false"})
    if "voice" in style and not (isinstance(style["voice"], str) and 0 < len(style["voice"]) <= 60):
        raise ValidationError({field: "style.voice is a voice id such as en-US-AndrewNeural, or none"})


def validate_edits(edits: dict, take: Take) -> dict:
    if not isinstance(edits, dict):
        raise ValidationError({"edits": "must be an object"})
    unknown = set(edits) - EDITABLE_TOP_KEYS
    if unknown:
        raise ValidationError({"edits": f"Unknown keys: {', '.join(sorted(unknown))}"})
    if edits.get("palette", "auto") not in ("auto", "monochrome", "brand"):
        raise ValidationError({"edits": "Choose auto, monochrome or brand for the film palette."})
    if "product_name" in edits and (not isinstance(edits["product_name"], str)
                                    or len(edits["product_name"]) > 80 or not edits["product_name"].isprintable()):
        raise ValidationError({"edits": "Use up to 80 printable characters for the product name."})
    beat_map = {b["id"]: b for b in take.manifest["beats"]}
    beat_ids = set(beat_map)
    payoff = edits.get("payoff")
    if payoff is not None and (not isinstance(payoff, str) or payoff not in beat_ids):
        raise ValidationError({"edits": "Choose a payoff beat from this take or null to reset."})
    beats = edits.get("beats", {})
    if not isinstance(beats, dict):
        raise ValidationError({"edits": "beats must be an object keyed by beat id"})
    for bid, e in beats.items():
        if bid not in beat_ids:
            raise ValidationError({"edits": f"No beat {bid} in this take."})
        if not isinstance(e, dict) or set(e) - EDITABLE_BEAT_KEYS:
            raise ValidationError({"edits": f"beats.{bid} may set {', '.join(sorted(EDITABLE_BEAT_KEYS))}"})
        if "say" in e and (not isinstance(e["say"], str) or not e["say"].strip() or len(e["say"]) > 400):
            raise ValidationError({"edits": f"beats.{bid}.say must be 1-400 characters"})
        for key, limit in (("caption", 400), ("callout", 120), ("chapter", 120)):
            if key in e and (not isinstance(e[key], str) or len(e[key]) > limit):
                raise ValidationError({"edits": f"beats.{bid}.{key} must be text up to {limit} characters"})
        for key in ("highlight", "hidden"):
            if key in e and not isinstance(e[key], bool):
                raise ValidationError({"edits": f"beats.{bid}.{key} must be true or false"})
        box = e.get("framing")
        if box is not None:
            if (not isinstance(box, dict) or set(box) != {"x", "y", "w", "h"}
                    or not all(type(v) in (float, int) and 0 <= v <= 1 for v in box.values())
                    or min(box["w"], box["h"]) < 0.01 or box["x"] + box["w"] > 1.000001
                    or box["y"] + box["h"] > 1.000001):
                raise ValidationError({"edits": f"Choose a focus area inside the frame for {bid}."})
        trim = e.get("trim_end", 0)
        if type(trim) not in (float, int) or not 0 <= trim <= MAX_DURATION_S:
            raise ValidationError({"edits": f"Use seconds to trim the end of {bid}."})
        if trim and trim > max_trim(beat_map[bid], take.manifest.get("fps", 30)):
            raise ValidationError({"edits": f"Keep the last action and at least one frame in {bid}."})
        if "zoom" in e and e["zoom"] not in ("auto", "off"):
            raise ValidationError({"edits": f"beats.{bid}.zoom is auto or off"})
    if all((beats.get(b) or {}).get("hidden") for b in beat_ids):
        raise ValidationError({"edits": "Keep at least one beat visible."})
    style = edits.get("style", {})
    if not isinstance(style, dict):
        raise ValidationError({"edits": "style must be an object"})
    if set(style) - STYLE_KEYS:
        raise ValidationError({"edits": f"Unknown style keys: {', '.join(sorted(set(style) - STYLE_KEYS))}"})
    validate_style_values(style, "edits")
    if "title" in edits and (not isinstance(edits["title"], str) or not edits["title"].strip() or len(edits["title"]) > 120):
        raise ValidationError({"edits": "title must be 1-120 characters"})
    for key, limit in (("kicker", 60), ("subtitle", 160), ("headline", 90)):
        if key in edits and (not isinstance(edits[key], str) or len(edits[key]) > limit):
            raise ValidationError({"edits": f"{key} must be text up to {limit} characters"})
    unbooth = edits.get("unbooth", [])
    if not isinstance(unbooth, list) or any(not isinstance(b, str) or b not in beat_ids for b in unbooth):
        raise ValidationError({"edits": "unbooth must be a list of beat ids"})
    cta = edits.get("cta")
    if cta is not None:
        if not isinstance(cta, dict) or set(cta) != {"label", "url"}:
            raise ValidationError({"edits": "A button needs a label and url."})
        label, url = cta["label"], cta["url"]
        if not isinstance(label, str) or not label.strip() or len(label) > 60:
            raise ValidationError({"edits": "Use a button label of 1–60 characters."})
        try:
            if (not isinstance(url, str) or len(url) > 500 or not url.startswith("https://")
                    or "@" in url.split("/")[2] or "\\" in url or not url.isprintable()):
                raise InvalidURL("Invalid link")
            URLValidator(schemes=["https"])(url)
        except InvalidURL:
            raise ValidationError({"edits": "Use an HTTPS button URL without credentials, up to 500 characters."})
    findings = SecretScanner().scan(json.dumps(edits), "edits")
    if findings:
        raise ValidationError({"edits": "The edits contain something that looks like a secret."})
    return edits


def prepare_edits(film: Film, edits: dict, base_version: int | None) -> tuple[Take, Version | None, dict]:
    if film.deleted_at:
        raise NotFound("Film not found.")
    take = film.latest_take
    if not take:
        raise ValidationError({"detail": "This film has no take yet."})
    latest = Version.objects.filter(take__film=film).order_by("-id").first()
    if latest and latest.status in (Version.QUEUED, Version.RENDERING):
        raise ValidationError({"detail": "The last version is still rendering.", "code": "still_rendering"})
    if base_version is not None and (type(base_version) is not int or not latest or base_version != latest.id):
        raise ValidationError({"detail": "Another cut was created. Reload the film before editing.", "code": "version_changed"})
    base = latest if latest and latest.take_id == take.id else None
    merged = dict(base.edits) if base else {}
    validate_edits(edits, take)
    if edits:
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
    # A patch can hide the last remaining beat of a previous edit.
    validate_edits(merged, take)
    return take, base, merged


@transaction.atomic
def new_version(request, film: Film, edits: dict, *, draft: bool = False, base_version: int | None = None) -> Version:
    film = Film.objects.select_for_update().get(pk=film.pk)
    if not isinstance(draft, bool):
        raise ValidationError({"draft": "must be true or false"})
    take, base, merged = prepare_edits(film, edits, base_version)
    latest = base or film.latest_version
    waiting = draft or bool(base and base.awaiting_publish)
    v = Version.objects.create(take=take, number=(latest.number if latest else 0) + 1, edits=merged,
                               awaiting_publish=waiting, created_by=request.user)
    start_render(v.id)
    return v


@transaction.atomic
def publish_version(film: Film, version: Version, *, review: str | None = None) -> Film:
    if version.status != Version.READY:
        raise ValidationError({"detail": "Only a ready version can be published."})
    film = Film.objects.select_for_update().get(pk=film.pk)
    if review is not None:
        if film.deleted_at is not None:
            raise NotFound("Film not found.")
        current = impact.review(film, version)
        if current["review"] != review:
            raise impact.ReviewChanged()
        if not current["video_available"]:
            raise ValidationError({"detail": "Restore this cut’s video before publishing.", "code": "video_missing"})
    Version.objects.filter(take__film=film, awaiting_publish=True, id__lte=version.id).update(awaiting_publish=False)
    version.awaiting_publish = False
    old = film.published_version
    film.title = impact.publication_title(film, version)
    film.kind = version.take.manifest["kind"]
    if not old or old.take.number < version.take.number:
        film.stale = False
        film.stale_reasons = []
    film.published_version = version
    film.save(update_fields=["published_version", "title", "kind", "stale", "stale_reasons", "updated_at"])
    return film


def mark_still_accurate(film: Film, reason: str, checked_at=None) -> None:
    film.stale = False
    film.stale_reasons = []
    film.stale_checked_at = checked_at or timezone.now()
    film.save(update_fields=["stale", "stale_reasons", "stale_checked_at", "updated_at"])


PROMPT_MODES = ("film", "docs", "missing")


def id_list(value, field: str, limit: int = 100) -> list[str]:
    """Public ids from a request body. Anything but a list of strings is a 400 (it used to be a 500)."""
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValidationError({field: "A list of ids."})
    return value[:limit]


def create_request(request, brand: Brand, *, feature_ids=None, section_ids=None, film: Film | None = None,
                   instructions: str = "", source: str = RecordRequest.PROMPT, pull_request: dict | None = None,
                   auto_publish: bool = False, brief=None) -> RecordRequest:
    """A Record request: what to film, for which brand, and how the take should be published."""
    feature_ids = id_list(feature_ids, "featureIds")
    section_ids = id_list(section_ids, "docsSectionIds")
    req = RecordRequest.objects.create(
        brand=brand, film=film, instructions=(instructions or "")[:2000], created_by=request.user if request else None,
        source=source, pull_request=pull_request or {}, auto_publish=auto_publish, brief=brief or {},
    )
    if feature_ids:
        req.features.set(Feature.objects.filter(brand=brand, public_id__in=feature_ids))
    if section_ids:
        req.docs_sections.set(DocsSection.objects.filter(source__brand=brand, public_id__in=section_ids))
    if film:
        # A re-record keeps every link the film has (the server refuses a take that drops one).
        req.features.add(*film.features.all())
        req.docs_sections.add(*film.docs_sections.all())
    return req


def install_line(raw_token: str | None) -> str:
    base = f"curl -fsSL {settings.PFA_PUBLIC_URL}/install.sh | "
    return base + (f"PFA_TOKEN={raw_token} bash" if raw_token else "bash")


def _targets(req: RecordRequest) -> tuple[str, dict]:
    """What the film shows, in words, and the film_start arguments that name it."""
    what, args = [], {"requestId": req.public_id}
    feats = list(req.features.all())
    secs = list(req.docs_sections.all())
    for f in feats:
        what.append(f'the feature "{f.title}"' + (f" (likely routes: {', '.join(f.routes)})" if f.routes else ""))
    for s in secs:
        what.append(f'the docs section "{s.heading}" on "{s.page_title}" ({s.page_url})')
    if feats:
        args["featureIds"] = [f.public_id for f in feats][:8]
    if secs:
        args["docsSectionIds"] = [s.public_id for s in secs][:24]
    if req.film_id:
        args["filmId"] = req.film.public_id
    pr = req.pull_request or {}
    if pr and not what:
        what.append(f'merged pull request #{pr.get("number")} "{pr.get("title", "")}"')
    return ("; ".join(what) if what else "the most important flow of this product"), args


def prompt_text(req: RecordRequest, raw_token: str | None, mode: str = "film", unattended: bool = False) -> str:
    """The prompt a coding agent follows. Works for MCP tools and for the `pfa call` shell route alike."""
    import json as _json

    target, args = _targets(req)
    if unattended:
        # A runner already installed the tools and signed them in for this job: no install line, no token in the text.
        setup = (
            "1. The product-film-ai tools are ready on this machine and signed in for this job. Use the film_* MCP tools "
            "(server \"product-film-ai\") if you have them; otherwise run the same tools from your shell: `pfa tools` "
            "lists them and `pfa call <tool> '<json args>'` calls one (the recording stays open between calls).\n"
        )
    else:
        setup = (
            "1. Set up once, if the film_* tools (MCP server \"product-film-ai\") are not available:\n"
            f"   {install_line(raw_token)}\n"
            "   Then reload your MCP servers, or drive the same tools from your shell in this session:\n"
            "   `pfa tools` lists them and `pfa call <tool> '<json args>'` calls one (the recording stays open between calls;\n"
            "   pictures are saved to files you can open).\n"
        )
    check = (
        "2. Call film_guide, then film_check. "
        + ("Nobody is at this computer: never wait for an answer. If film_check reports a STOP row, call "
           "film_status(state=\"blocked\", reason=\"needs_ok_on_check\") with what you found, and stop.\n"
           if unattended else "Tell me what it found and wait for my OK before you start anything it marks check or stop.\n")
    )
    if mode == "docs":
        body = (
            "Use product-film-ai to make narrated films for our docs.\n\n" + setup + check
            + "3. Call film_docs. It lists the films to record, each with the exact film_start arguments "
              "(title, docsSectionIds, and filmId for a re-take)."
            + ("" if unattended else " Show me the list and record the ones I pick.")
            + "\n4. Start ONE throwaway demo instance of the app and keep it running; reset its data before each film. "
              "For each film: film_start (with the arguments film_docs gave, plus requestId), one film_beat per narrated line "
              "with docsSection on the first beat that shows each section, film_review, film_upload, film_finish.\n"
              "5. Then call film_embed_docs and offer to put the embeds into the docs in this repo (show me the diff).\n"
        )
    elif mode == "missing":
        body = (
            "Use product-film-ai to record films of the features that have none yet.\n\n" + setup + check
            + "3. Call film_features with without=\"film\"."
            + ("" if unattended else " Show me the list and record the ones I pick.")
            + "\n4. For each one: start a throwaway demo instance (once), film_start with that feature's id in featureIds "
              "and requestId, one film_beat per narrated line, film_review, film_upload, film_finish.\n"
        )
    else:
        body = (
            f"Use product-film-ai to record a narrated product film of {target}.\n\n" + setup + check
            + "3. Start a throwaway demo instance of the app: a second copy on a free port with made-up data "
              "(never the running dev server). Then film_start with these arguments (plus kind, title and the app's URL):\n"
              f"   {_json.dumps(args)}\n"
              "   One film_beat per narrated line, then film_review, film_upload with its confirmation code, and film_finish.\n"
        )
    pr = req.pull_request or {}
    if pr:
        sha = pr.get("mergeCommit", "")
        body += (
            f"\nThis film is of merged pull request #{pr.get('number')} \"{pr.get('title', '')}\" ({pr.get('url', '')}), "
            f"merge commit {sha}. Read the change before anything else: `git fetch --quiet origin` if needed, then "
            f"`git show --stat --first-parent {sha}` and `git show --first-parent {sha}`. Film the change in use. "
            "If it has nothing a user can see (refactor, tests, CI, infrastructure, internal docs), record nothing: call "
            "film_status(state=\"blocked\", reason=\"nothing_to_show\", note=\"<why>\", requestId=\"" + req.public_id + "\") and stop.\n"
        )
    if req.source == RecordRequest.AUTO and req.film_id:
        body += (
            f"\nThis film may be out of date. First call film_changes(filmId=\"{req.film.public_id}\"). If nothing the film "
            "shows or says is different, call film_still_accurate with a one-line reason and stop. Otherwise record a new "
            "take with the filmId above.\n"
        )
    if unattended:
        body += "\nYou are running unattended on a runner machine. Keep going without asking; stop only when blocked.\n"
    body += f"\nRequest id: {req.public_id} (pass requestId to film_start and film_status)."
    body += brief_prompt(req.brief)
    if req.instructions.strip():
        body += f"\n\nNotes from the team: {req.instructions.strip()}"
    return body


def issue_prompt(req: RecordRequest, *, own_login: bool = False, mode: str = "film", unattended: bool = False,
                 user=None) -> dict:
    """Mint the request's capture token (unless the person records with their own login) and write the prompt."""
    from accounts.services import mint_capture_token

    raw = None
    # Local mode needs no token, so the prompt carries none.
    if not own_login and not settings.PFA_LOCAL_MODE:
        tok, raw = mint_capture_token(user or req.created_by, req.brand.workspace, req.brand)
        req.token = tok
        req.save(update_fields=["token", "updated_at"])
    return {
        "prompt": prompt_text(req, raw, mode, unattended),
        "requestId": req.public_id,
        "token": raw,
        "install": install_line(raw),
    }


def record_prompt(request, brand: Brand, *, feature_ids=None, section_ids=None, film: Film | None = None,
                  instructions: str = "", own_login: bool = False, mode: str = "film", brief=None) -> dict:
    """The prompt a person pastes into their coding agent. It carries a capture token scoped to the brand."""
    if mode not in PROMPT_MODES:
        raise ValidationError({"mode": ", ".join(PROMPT_MODES)})
    try:
        direction = validate_brief({} if brief is None else brief)
    except ValueError as exc:
        raise ValidationError({"brief": str(exc), "code": "invalid_brief"})
    if film and film.brand_id != brand.id:
        raise ValidationError({"film": "Choose the brand this film belongs to."})
    req = create_request(request, brand, feature_ids=feature_ids, section_ids=section_ids, film=film,
                         instructions=instructions, brief=direction)
    return issue_prompt(req, own_login=own_login, mode=mode, user=request.user)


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
            changed = sorted({p for p, _ in touched if any(p == w or p.startswith(w.rstrip("/") + "/") for w in film.watch_paths)})
            maybe_auto_refresh(film, "a push changed " + ", ".join(changed[:5]))
    return flagged


# ---------------------------------------------------------------------------- runners: films from anywhere
def runner_for(workspace, runner_id: str | None = None, repo_remote: str | None = None) -> Runner | None:
    """The runner to record on: the named one, else one that has the repo (online first)."""
    qs = Runner.objects.filter(workspace=workspace, enabled=True)
    if runner_id:
        return qs.filter(public_id=runner_id).first()
    runners = list(qs)
    if repo_remote:
        norm = normalize_remote(repo_remote)
        has_repo = [r for r in runners if norm in {normalize_remote(x) for x in (r.remotes or []) if x}]
        # A runner whose checkouts have no remote reports [""]: it may still have the repo.
        unknown = [r for r in runners if not any(r.remotes or [])]
        runners = has_repo or unknown
    online = [r for r in runners if r.online]
    pool = online or runners
    return max(pool, key=lambda r: r.last_seen) if pool else None


def repo_on_runner(runner: Runner, repo_remote: str | None) -> str:
    """The runner's local checkout of ``repo_remote`` (its first repo when unknown)."""
    repos = list(runner.repos or [])
    if repo_remote:
        norm = normalize_remote(repo_remote)
        for path, remote in zip(repos, runner.remotes or [], strict=False):  # an older runner may report fewer remotes
            if remote and normalize_remote(remote) == norm:
                return path
    return repos[0] if repos else ""


def queue_job(req: RecordRequest, runner: Runner, agent: str | None = None, repo: str = "") -> RunnerJob:
    if agent is not None and not (isinstance(agent, str) and len(agent) <= 20):
        raise ValidationError({"agent": "The coding agent's name, e.g. claude."})
    agent = agent or (runner.agents[0] if runner.agents else "claude")
    if runner.agents and agent not in runner.agents and agent != "custom":
        raise ValidationError({"agent": f"{runner.name} has {', '.join(runner.agents)}, not {agent}."})
    return RunnerJob.objects.create(runner=runner, request=req, agent=agent, repo=(repo or "")[:300],
                                    film=req.film, step="Waiting for the runner")


def maybe_auto_refresh(film: Film, why: str) -> RunnerJob | None:
    """Auto-refresh: when a published film goes out of date, a runner records a new take with its own agent."""
    brand = film.brand
    mode = brand.auto_refresh
    if mode == "off" or film.deleted_at or not film.published_version_id:
        return None
    if mode == "docs" and not film.docs_sections.exists():
        return None
    if RunnerJob.objects.filter(request__film=film, status__in=RunnerJob.OPEN).exists():
        return None  # one refresh at a time
    take = film.latest_take
    remote = ((take.manifest or {}).get("git") or {}).get("remote") if take else None
    runner = runner_for(brand.workspace, repo_remote=remote)
    if not runner:
        return None
    req = create_request(None, brand, film=film, instructions=f"Auto-refresh: {why}"[:2000], source=RecordRequest.AUTO,
                         auto_publish=brand.auto_refresh_publish)
    req.created_by = film.created_by
    req.save(update_fields=["created_by"])
    return queue_job(req, runner, repo=repo_on_runner(runner, remote))


def canonical_repo(repo: str) -> str:
    """One spelling per repo, so the webhook (clone URL) and the Action (host/owner/name) agree.

    ``https://github.com/acme/app.git``, ``git@github.com:acme/app`` and ``acme/app`` all become
    ``github.com/acme/app`` (a bare ``owner/name`` is taken to be on GitHub).
    """
    norm = normalize_remote(repo)
    if norm and "." not in norm.split("/", 1)[0]:
        norm = "github.com/" + norm
    return norm[:200]


def feature_for_pr(brand: Brand, pr: dict) -> tuple[Feature, bool]:
    """The feature a merged pull request stands for, found by its URL. Returns (feature, created).

    Without a URL the PR is named by repo and number. An empty reference never matches: manual features
    have none, and matching on "" filed pull requests under someone's unrelated feature (or made a 500).
    """
    number = pr.get("number")
    repo = canonical_repo(pr.get("repo") or "")
    ref = str(pr.get("url") or "")[:200] or (f"https://{repo}/pull/{number}"[:200] if repo and number else "")
    found = Feature.objects.filter(brand=brand, external_ref=ref).order_by("id").first() if ref else None
    if found:
        return found, False
    return Feature.objects.create(
        brand=brand, external_ref=ref, title=(str(pr.get("title") or "") or f"Pull request #{number}")[:160],
        description=str(pr.get("body") or "")[:4000], source=Feature.GITHUB,
    ), True


def queue_pr_film(brand: Brand, pr: dict, *, user=None, runner_id: str | None = None, agent: str | None = None) -> tuple[RunnerJob, bool]:
    """A film of a merged pull request, recorded on a runner. Returns (job, created)."""
    pr = {**pr, "repo": canonical_repo(pr.get("repo") or "")}
    number = pr.get("number")
    existing = (
        RunnerJob.objects.filter(request__brand=brand, request__source=RecordRequest.GITHUB,
                                 request__pull_request__number=number, request__pull_request__repo=pr.get("repo", ""))
        .select_related("runner").order_by("-id").first()
    )
    if existing and existing.status not in (RunnerJob.FAILED, RunnerJob.CANCELLED):
        return existing, False
    runner = runner_for(brand.workspace, runner_id, pr.get("repo"))
    if not runner:
        raise ValidationError({"runner": "No runner with this repo is registered. Start `pfa runner` in a checkout of it.",
                               "code": "no_runner"})
    with transaction.atomic():
        feature, _ = feature_for_pr(brand, pr)
        req = create_request(None, brand, feature_ids=[feature.public_id], source=RecordRequest.GITHUB, pull_request=pr)
        req.created_by = user
        req.save(update_fields=["created_by"])
        return queue_job(req, runner, agent, repo=repo_on_runner(runner, pr.get("repo"))), True


def job_user(job: RunnerJob, fallback):
    """Who a runner job's capture token acts as.

    The person who asked for the film, while they can still publish in the brand's workspace; else
    the runner's own login (auto-refresh and webhook jobs may name nobody, or someone who has left).
    """
    user = job.request.created_by
    if user and Membership.objects.filter(user=user, workspace_id=job.request.brand.workspace_id,
                                          role__in=(Membership.OWNER, Membership.EDITOR)).exists():
        return user
    return fallback


def claim_next_job(runner: Runner, brands=None) -> RunnerJob | None:
    """The runner's oldest queued job (of ``brands`` only, when its login is scoped to some)."""
    with transaction.atomic():
        qs = RunnerJob.objects.select_for_update().select_related("request__brand").filter(runner=runner, status=RunnerJob.QUEUED)
        if brands is not None:
            qs = qs.filter(request__brand__in=brands)
        job = qs.order_by("created_at").first()
        if not job:
            return None
        job.status = RunnerJob.RUNNING
        job.started_at = timezone.now()
        job.step = "Starting the coding agent"
        job.save(update_fields=["status", "started_at", "step", "updated_at"])
    return job


def end_job_token(job: RunnerJob) -> None:
    """A runner job's capture token lives only as long as the job: revoke it once the job ends.

    The runner reports with its own login, so this only cuts off the coding agent (and anything it
    left running in the background) with the job's token.
    """
    tok_id = RecordRequest.objects.filter(pk=job.request_id).values_list("token_id", flat=True).first()
    if tok_id:
        ApiToken.objects.filter(pk=tok_id, kind=ApiToken.CAPTURE, revoked_at__isnull=True).update(revoked_at=timezone.now())


def finish_job(job: RunnerJob, ok: bool, error: str = "") -> RunnerJob:
    """Settle a job the runner reports done: succeeded (a take uploaded), skipped (nothing to film), or failed."""
    req = RecordRequest.objects.select_related("film").get(pk=job.request_id)
    since = job.started_at or job.created_at
    uploaded = bool(job.film_id) and Take.objects.filter(film_id=job.film_id, created_at__gte=since).exists()
    job.finished_at = timezone.now()
    if uploaded:
        job.status, job.step = RunnerJob.SUCCEEDED, "Take uploaded"
    elif req.state == RecordRequest.BLOCKED and req.reason == "nothing_to_show":
        job.status, job.step = RunnerJob.SKIPPED, "Nothing a user can see: no film"
        job.error = req.note
    elif req.source == RecordRequest.AUTO and req.film and not req.film.stale:
        job.status, job.step = RunnerJob.SKIPPED, "Still accurate: no new take"
    elif ok:
        job.status, job.step = RunnerJob.FAILED, "Finished without a take"
        job.error = ("The agent finished without uploading a take." + (f" It said: {req.note}" if req.note else ""))[:4000]
    else:
        job.status, job.step = RunnerJob.FAILED, "Failed"
        job.error = (error or req.note or "The coding agent failed.")[:4000]
    job.save()
    end_job_token(job)
    return job


def expire_jobs() -> int:
    """Queued jobs nobody picked up, and running jobs whose runner went quiet."""
    now = timezone.now()
    n = RunnerJob.objects.filter(status=RunnerJob.QUEUED, created_at__lt=now - timedelta(minutes=RunnerJob.PICKUP_MINUTES)).update(
        status=RunnerJob.FAILED, step="Not picked up", finished_at=now,
        error=f"No runner picked it up within {RunnerJob.PICKUP_MINUTES} minutes. Is `pfa runner` running?",
    )
    for job in RunnerJob.objects.filter(status=RunnerJob.RUNNING).select_related("runner"):
        if (now - job.runner.last_seen).total_seconds() > 600:
            job.status, job.step, job.finished_at = RunnerJob.FAILED, "Runner offline", now
            job.error = "The runner stopped checking in while recording."
            job.save()
            end_job_token(job)
            n += 1
    return n


# ---------------------------------------------------------------------------- docs films
def section_shows_action(s: DocsSection) -> bool:
    return s.shows_action if s.shows_action_override is None else s.shows_action_override


def section_state(s: DocsSection) -> tuple[str, list[Film]]:
    """covered | in_progress | docs_changed | unfinished | no_video, and the section's live films."""
    films = [f for f in s.films.all() if f.deleted_at is None]
    if not films:
        return "no_video", films
    rendering = False
    published_after = False
    published_before = False
    for f in films:
        lv = f.latest_version
        if lv and lv.status in (Version.QUEUED, Version.RENDERING):
            rendering = True
        pv = f.published_version
        if pv:
            if (pv.finished_at or pv.created_at) >= s.changed_at:
                published_after = True
            else:
                published_before = True
    if published_after:
        return "covered", films
    if rendering:
        return "in_progress", films
    if published_before:
        return "docs_changed", films
    return "unfinished", films


def docs_plan(brand: Brand, source_id: str | None = None) -> dict:
    """The docs films to record: re-takes of films whose docs changed, then new films page by page."""
    from .models import DocsSource

    srcs = DocsSource.objects.filter(brand=brand)
    if source_id:
        srcs = srcs.filter(public_id=source_id)
    sections = (DocsSection.objects.filter(source__in=srcs, removed=False)
                .select_related("source").prefetch_related("films").order_by("source_id", "page_index", "page_url", "order"))
    counts = {"covered": 0, "in_progress": 0, "docs_changed": 0, "unfinished": 0, "no_video": 0}
    retake_films: dict[int, dict] = {}
    pages: dict[str, list[DocsSection]] = {}
    action_total = 0
    for s in sections:
        if not section_shows_action(s):
            continue
        action_total += 1
        state, films = section_state(s)
        counts[state] += 1
        if state == "docs_changed":
            for f in films:
                if f.published_version_id and f.id not in retake_films:
                    retake_films[f.id] = {
                        "kind": "retake",
                        "title": f.title,
                        "reason": f'Docs section "{s.heading}" changed after the film was made.',
                        "start": {"title": f.title, "filmId": f.public_id,
                                  "docsSectionIds": list(f.docs_sections.values_list("public_id", flat=True))[:24]},
                        "sections": [s.heading],
                    }
        elif state in ("no_video", "unfinished"):
            pages.setdefault(s.page_url, []).append(s)
    plan: list[dict] = list(retake_films.values())
    for url, secs in pages.items():
        chunks = [secs[i:i + DOCS_SECTIONS_PER_FILM] for i in range(0, len(secs), DOCS_SECTIONS_PER_FILM)]
        for k, chunk in enumerate(chunks, 1):
            base = chunk[0].page_title or chunk[0].heading
            title = (f"{base} ({k} of {len(chunks)})" if len(chunks) > 1 else base)[:120]
            plan.append({
                "kind": "new",
                "title": title,
                "page": url,
                "sections": [c.heading for c in chunk],
                "start": {"title": title, "docsSectionIds": [c.public_id for c in chunk]},
            })
    more = max(0, len(plan) - DOCS_PLAN_LIMIT)
    return {"sources": srcs, "toRecord": plan[:DOCS_PLAN_LIMIT], "more": more, "counts": counts,
            "sectionsShowingAction": action_total}


def section_start(film: Film, section_id: str) -> float:
    """Where a docs section's first beat starts in the film's published version (0 when unknown)."""
    v = film.published_version
    if not v or not v.timeline:
        return 0.0
    for seg in v.timeline.get("segments", []):
        if seg.get("docs_section") == section_id:
            return float(seg["out_start"])
    return 0.0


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
