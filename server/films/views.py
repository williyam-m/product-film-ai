"""The films API: what the MCP tools, the CLI and the web app call."""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import ApiToken
from accounts.services import brand_for, brands_for, require_publisher, workspace_for
from integrations import docs_crawler
from pfa.secrets import SecretScanner
from pfa_server.parsers import CheckedFormParser, CheckedMultiPartParser, ObjectJSONParser

from . import services
from .models import (
    AgentWatch,
    Comment,
    DocsSection,
    DocsSource,
    Feature,
    Film,
    Post,
    RecordRequest,
    Runner,
    RunnerJob,
    Take,
    Version,
    ViewEvent,
    VoiceTake,
)
from .serializers import (
    EMBED_FORMATS,
    CommentSerializer,
    DocsSourceSerializer,
    FeatureSerializer,
    FilmDetailSerializer,
    FilmListSerializer,
    PostSerializer,
    RecordRequestSerializer,
    RunnerJobSerializer,
    RunnerSerializer,
    VersionSerializer,
    embed_html,
    embed_snippet,
)


def _films(request, include_deleted: bool = False):
    qs = Film.objects.filter(brand__in=brands_for(request)).select_related("brand", "published_version")
    return qs if include_deleted else qs.filter(deleted_at__isnull=True)


def _film(request, film_id: str, include_deleted: bool = False) -> Film:
    f = _films(request, include_deleted).filter(Q(public_id=film_id) | Q(slug=film_id)).first()
    if not f:
        raise NotFound("Film not found.")
    return f


def _int(v, default: int, lo: int, hi: int) -> int:
    try:
        return min(max(int(v), lo), hi)
    except (TypeError, ValueError):
        return default


def _when(value) -> datetime | None:
    """An ISO 8601 timestamp as an aware datetime (no offset means UTC), or None."""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        dt = (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):  # OverflowError: 9999-12-31T23:59-01:00 is past the last instant
        return None
    # Year 1 at +01:00 is 1 BC in UTC, which PostgreSQL refuses; no change to a film is that old or that far off.
    return dt if 1970 <= dt.year <= 9000 else None


def _float_or_none(value, field: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError({field: "a number"}) from None
    # A form field can say "inf" or "nan": stored, it made the film's comments unreadable (JSON has no inf).
    if not math.isfinite(v):
        raise ValidationError({field: "a finite number"})
    return v


def _is_capture(request) -> bool:
    return isinstance(request.auth, ApiToken) and request.auth.kind == ApiToken.CAPTURE


def _deny_capture(request, why: str = "Use your own login (pfa login), not a prompt's token.") -> None:
    """A Record prompt's capture token records films for one brand; anything else needs a person's own login."""
    if _is_capture(request):
        raise PermissionDenied(why)


# ------------------------------------------------------------------------------ context for agents
@api_view(["GET"])
def agent_context(request):
    """What a coding agent needs before recording: brand, look, plan counts, voice budget."""
    brand = brand_for(request, request.query_params.get("brandId"), request.query_params.get("repoRemote"))
    films = Film.objects.filter(brand=brand, deleted_at__isnull=True)
    return Response({
        "brand": {"id": brand.id, "name": brand.name, "website": brand.website, "colors": brand.colors,
                  "look": brand.resolved_look(), "style": brand.resolved_style},
        "films": films.count(),
        "stale": films.filter(stale=True).count(),
        "featuresWithoutFilm": Feature.objects.filter(brand=brand, films__isnull=True).count(),
        "token": {"kind": request.auth.kind if isinstance(request.auth, ApiToken) else "session"},
        "limits": {"uploadsPerHour": settings.PFA_UPLOADS_PER_HOUR, "uploadsLeftThisHour": services.uploads_left(brand),
                   "maxBeats": 40, "maxSeconds": 600},
        "web": settings.PFA_WEB_URL,
    })


# ------------------------------------------------------------------------------ features
@api_view(["GET", "POST"])
def features(request):
    if request.method == "POST":
        require_publisher(request, allow_capture=True)
        brand = brand_for(request, request.data.get("brand"), request.data.get("repoRemote"))
        s = FeatureSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        f = s.save(brand=brand, source=request.data.get("source") if request.data.get("source") in ("manual", "agent") else "manual")
        return Response(FeatureSerializer(f).data, status=201)
    brand = brand_for(request, request.query_params.get("brandId"), request.query_params.get("repoRemote"))
    qs = Feature.objects.filter(brand=brand).prefetch_related("films")
    if request.query_params.get("without") in ("film", "demo"):
        qs = qs.exclude(films__deleted_at__isnull=True, films__isnull=False)
    if q := request.query_params.get("search"):
        qs = qs.filter(title__icontains=q)
    limit = _int(request.query_params.get("limit"), 10, 1, 50)
    data = FeatureSerializer(qs[:limit], many=True).data
    docs_left = DocsSection.objects.filter(source__brand=brand, shows_action=True, removed=False, films__isnull=True).count()
    return Response({"features": data, "docsSectionsWithoutFilm": docs_left, "brand": brand.id})


@api_view(["PATCH", "DELETE"])
def feature_detail(request, feature_id: str):
    f = get_object_or_404(Feature, brand__in=brands_for(request), public_id=feature_id)
    if request.method == "DELETE":
        _deny_capture(request, "A prompt's token cannot delete features.")
        require_publisher(request)
        f.delete()
        return Response(status=204)
    require_publisher(request, allow_capture=True)
    s = FeatureSerializer(f, data=request.data, partial=True)
    s.is_valid(raise_exception=True)
    s.save()
    return Response(s.data)


# ------------------------------------------------------------------------------ films
@api_view(["GET"])
def films(request):
    trash = request.query_params.get("trash") == "1"
    qs = _films(request, include_deleted=trash)
    if trash:
        qs = qs.filter(deleted_at__isnull=False)
    if b := (request.query_params.get("brand") or request.query_params.get("brandId")):
        qs = qs.filter(brand_id=_int(b, 0, 0, 2**62))
    elif remote := request.query_params.get("repoRemote"):
        from accounts.services import brand_for_remote

        mapped = brand_for_remote(brands_for(request), remote)
        if mapped:
            qs = qs.filter(brand=mapped)
    params = request.query_params
    if params.get("shareable") == "1":
        qs = qs.filter(deleted_at__isnull=True, published_version__status=Version.READY).exclude(visibility=Film.PRIVATE)
    latest = Version.objects.filter(take__film_id=OuterRef("pk")).order_by("-id")
    take = Take.objects.filter(film_id=OuterRef("pk")).order_by("-number")
    qs = qs.annotate(last_cut=Subquery(latest.values("id")[:1]), last_take=Subquery(take.values("id")[:1]))
    if q := params.get("search", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(published_version__transcript_text__contains=q.casefold()))
    if params.get("stale") == "1":
        qs = qs.filter(stale=True)
    if params.get("review") == "1":
        qs = qs.filter(last_cut__in=Version.objects.filter(status=Version.READY, awaiting_publish=True).values("id"))
    if params.get("failed") == "1":
        qs = qs.filter(last_cut__in=Version.objects.filter(status=Version.FAILED).values("id"))
    if params.get("kind"):
        qs = qs.filter(kind=params["kind"])
    sort = {"views": "-views", "title": "title", "created": "-created_at"}.get(params.get("sort"), "-updated_at")
    qs = qs.order_by(sort, "-pk")
    paged = "page" in params
    limit = _int(params.get("limit"), 24, 1, 100) if paged else 200
    page = _int(params.get("page"), 1, 1, 1_000_000)
    offset = (page - 1) * limit
    # Fetch summaries in bulk. A library poll should never load manifests or frame timelines.
    fields = ("status", "poster", "duration", "progress", "stage", "error", "awaiting_publish")
    items = list(qs.select_related("published_version").only(
        "slug", "title", "kind", "brand_id", "public_id", "visibility", "stale", "views", "created_at", "updated_at",
        "deleted_at", "published_version__poster", "published_version__duration",
    )[offset:offset + limit])
    latest_versions = Version.objects.only(*fields).in_bulk([f.last_cut for f in items if f.last_cut])
    posters = Take.objects.only("poster").in_bulk([f.last_take for f in items if f.last_take])
    threads = Comment.objects.filter(film__in=items, resolved=False, parent=None)
    counts = dict(threads.values_list("film_id").annotate(n=Count("pk")))
    for film in items:
        film._library_version = latest_versions.get(film.last_cut)
        film._library_take = posters.get(film.last_take)
        film.comments_open = counts.get(film.pk, 0)
    data = FilmListSerializer(items, many=True).data
    return Response({"items": data, "total": qs.count(), "page": page, "limit": limit} if paged else data)


@api_view(["GET", "PATCH", "DELETE"])
def film_detail(request, film_id: str):
    film = _film(request, film_id)
    if request.method == "GET":
        return Response(FilmDetailSerializer(film).data)
    require_publisher(request)
    if request.method == "DELETE":
        services.trash(film)
        return Response(status=204)
    if "visibility" in request.data:
        if not isinstance(request.data["visibility"], str) or request.data["visibility"] not in dict(Film.VISIBILITY):
            raise ValidationError({"visibility": "private, unlisted or public"})
        film.visibility = request.data["visibility"]
    if "title" in request.data:
        t = str(request.data["title"]).strip()
        if not t or len(t) > 120:
            raise ValidationError({"title": "1-120 characters"})
        if SecretScanner().scan(t, "title"):
            raise ValidationError({"title": "The title appears to contain a secret."})
        film.title = t
    if "watch_paths" in request.data:
        wp = request.data["watch_paths"]
        if not isinstance(wp, list) or not all(isinstance(x, str) for x in wp):
            raise ValidationError({"watch_paths": "a list of repo paths"})
        film.watch_paths = wp[:32]
    if "features" in request.data:
        ids = services.id_list(request.data["features"], "features")
        film.features.set(Feature.objects.filter(brand=film.brand, public_id__in=ids))
    fields = [k for k in ("visibility", "title", "watch_paths") if k in request.data]
    film.save(update_fields=[*fields, "updated_at"])
    return Response(FilmDetailSerializer(film).data)


@api_view(["POST"])
def film_restore(request, film_id: str):
    require_publisher(request)
    film = _film(request, film_id, include_deleted=True)
    film.deleted_at = None
    film.save(update_fields=["deleted_at"])
    return Response(FilmListSerializer(film).data)


@api_view(["POST"])
@parser_classes([CheckedMultiPartParser, CheckedFormParser])
def take_upload(request):
    require_publisher(request, allow_capture=True)
    for name in ("manifest", "footage", "poster"):
        if name not in request.FILES:
            raise ValidationError({name: "required"})
    film, take, version = services.ingest_take(
        request, request.FILES["manifest"], request.FILES["footage"], request.FILES["poster"],
        brand_hint=request.data.get("brand") or request.query_params.get("brandId"),
    )
    return Response(
        {
            "film": film.public_id,
            "take": take.number,
            "version": version.id,
            "status": version.status,
            "studioUrl": film.studio_url,
            "shareUrl": film.share_url,
            "awaitingPublish": version.awaiting_publish,
            "watch": f"pfa watch-comments {film.public_id}",
        },
        status=201,
    )


@api_view(["POST"])
def film_plan(request, film_id: str):
    from .planning import storyboard

    _deny_capture(request)
    require_publisher(request)
    return Response(storyboard(_film(request, film_id), request.data.get("edits", {}), request.data.get("baseVersion")))


@api_view(["GET", "POST"])
def versions(request, film_id: str):
    film = _film(request, film_id)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Re-render from the studio or with your own login.")
        require_publisher(request)
        v = services.new_version(request, film, request.data.get("edits", {}), draft=request.data.get("draft", False),
                                 base_version=request.data.get("baseVersion"))
        return Response(VersionSerializer(v).data, status=201)
    qs = Version.objects.filter(take__film=film).select_related("take").order_by("-id")[:50]
    return Response(VersionSerializer(qs, many=True).data)


@api_view(["GET"])
def version_detail(request, version_id: int):
    v = get_object_or_404(Version.objects.select_related("take__film"), pk=version_id, take__film__brand__in=brands_for(request))
    data = VersionSerializer(v).data
    data["film"] = v.take.film.public_id
    data["shareUrl"] = v.take.film.share_url
    data["studioUrl"] = v.take.film.studio_url
    return Response(data)


@api_view(["POST"])
def version_publish(request, film_id: str, version_id: int):
    require_publisher(request)
    film = _film(request, film_id)
    if version_id >= 2**63:
        raise NotFound()
    v = get_object_or_404(Version.objects.select_related("take"), pk=version_id, take__film=film)
    review = request.data.get("review")
    if "review" in request.data and (not isinstance(review, str) or len(review) != 64):
        raise ValidationError({"review": "Use the review ID from the publication impact report."})
    film = services.publish_version(film, v, review=review)
    return Response(FilmDetailSerializer(film).data)


@api_view(["POST"])
def film_share(request, film_id: str):
    """Share link and embed, the way the Share button does. ``publish`` releases a waiting take first."""
    film = _film(request, film_id)
    if _is_capture(request):
        raise PermissionDenied("Sharing needs your own login, not a prompt's token (pfa login).")
    if request.data.get("publish"):
        require_publisher(request)
        waiting = Version.objects.filter(take__film=film, awaiting_publish=True, status=Version.READY).order_by("-id").first()
        if waiting:
            film = services.publish_version(film, waiting)
    if film.visibility == Film.PRIVATE and request.data.get("visibility") in (Film.UNLISTED, Film.PUBLIC):
        require_publisher(request)
        film.visibility = request.data["visibility"]
        film.save(update_fields=["visibility"])
    return Response({
        "shareUrl": film.share_url,
        "guideUrl": f"{film.share_url}/guide" if film.published_version_id else None,
        "tourUrl": f"{film.share_url}?tour=1" if film.published_version_id and film.published_version.timeline.get("tour") else None,
        "embedUrl": film.embed_url,
        "embedHtml": embed_html(film),
        "markdown": f"[![{film.title}]({settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg)]({film.share_url})",
        "visibility": film.visibility,
        "playing": VersionSerializer(film.published_version).data if film.published_version else None,
    })


@api_view(["GET"])
def film_stats(request, film_id: str):
    film = _film(request, film_id)
    ev = ViewEvent.objects.filter(film=film)
    totals = dict(ev.values_list("kind").annotate(n=Count("pk")))
    views = ev.filter(kind="view")
    refs = views.exclude(referrer_host="").values_list("referrer_host").annotate(n=Count("pk")).order_by("-n", "referrer_host")[:10]
    plays, completes = totals.get("play", 0), totals.get("complete", 0)
    live = film.published_version
    cut = None
    if live:
        counted = ev.filter(version=live)
        counts = dict(counted.values_list("kind").annotate(n=Count("pk")))
        reach = dict(counted.filter(kind="reach").values_list("beat_id").annotate(n=Count("pk")))
        cut = {
            "id": live.pk, "number": live.number, "views": counts.get("view", 0), "plays": counts.get("play", 0),
            "completes": counts.get("complete", 0), "actions": counts.get("action", 0), "guides": counts.get("guide", 0),
            "tours": counts.get("tour", 0), "toursFinished": counts.get("tour_end", 0),
            "beats": [{"id": seg["beat_id"], "start": seg["out_start"], "text": seg.get("caption") or seg.get("say", ""),
                       "reached": reach.get(seg["beat_id"], 0)}
                      for seg in live.timeline.get("segments", []) if seg["kind"] == "beat"],
        }
    # Only compare cuts with recorded playback. No raw take data or draft-only cuts.
    recent = (ev.filter(kind="play", version__isnull=False).order_by("-version_id")
              .values_list("version_id", flat=True).distinct()[:8])
    comparison = list(ev.filter(version_id__in=recent).values("version_id", number=F("version__number"))
                      .annotate(plays=Count("pk", filter=Q(kind="play")), finishes=Count("pk", filter=Q(kind="complete")),
                                clicks=Count("pk", filter=Q(kind="action"))).order_by("-version_id"))
    return Response({"views": totals.get("view", 0), "plays": plays, "completes": completes, "comparison": comparison,
                     "completionRate": round(completes / plays, 3) if plays else None,
                     "embeds": views.filter(surface="embed").count(), "actions": totals.get("action", 0),
                     "tours": totals.get("tour", 0), "toursFinished": totals.get("tour_end", 0),
                     "guides": totals.get("guide", 0), "topReferrers": list(refs), "published": cut})


# ------------------------------------------------------------------------------ staleness
@api_view(["GET"])
def film_changes(request, film_id: str):
    film = _film(request, film_id)
    take = film.latest_take
    sections = []
    for s in film.docs_sections.all():
        if take and s.changed_at > take.created_at:
            sections.append({"id": s.public_id, "heading": s.heading, "page": s.page_url, "now": s.text[:3000],
                             "before": s.previous_text[:3000], "changedAt": s.changed_at})
    lines = [{"beat": b["id"], "say": b["say"]} for b in (take.manifest["beats"] if take else [])]
    return Response({
        "film": film.public_id,
        "stale": film.stale,
        "recordedAtCommit": take.git_commit if take else None,
        "watchPaths": film.watch_paths,
        "codeChanges": [r for r in film.stale_reasons if r.get("type") == "code"],
        "docsChanges": sections,
        "lines": lines,
        "checkedAt": timezone.now().isoformat(),
        "howToDecide": "Read each commit (git show <commit>) and changed docs text. If nothing the film shows or says "
                       "is different, call film_still_accurate. Otherwise record a new take with filmId.",
    })


@api_view(["POST"])
def film_still_accurate(request, film_id: str):
    film = _film(request, film_id)
    require_publisher(request, allow_capture=True)
    reason = str(request.data.get("reason", "")).strip()
    if not reason:
        raise ValidationError({"reason": "One line on why the changes leave the film as it is."})
    checked = request.data.get("checkedAt")
    checked_at = _when(checked) if checked else None
    if checked and not checked_at:
        raise ValidationError({"checkedAt": "ISO 8601 timestamp"})
    # Changes that landed after checkedAt still count. Compared as instants: GitHub stamps commits in
    # the committer's own offset (-04:00), so comparing the strings got the order wrong.
    later = [r for r in film.stale_reasons if checked_at and (at := _when(r.get("at"))) and at > checked_at]
    services.mark_still_accurate(film, reason, checked_at)
    if later:
        film.stale = True
        film.stale_reasons = later
        film.save(update_fields=["stale", "stale_reasons"])
    return Response({"stale": film.stale, "note": reason[:300]})


# ------------------------------------------------------------------------------ comments
@api_view(["GET", "POST"])
def comments(request, film_id: str):
    film = _film(request, film_id)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Agents reply to comments; they do not start them.")
        body = str(request.data.get("body", "")).strip()
        if not body:
            raise ValidationError({"body": "required"})
        if "version" in request.data:
            version = get_object_or_404(Version, take__film=film, pk=_int(request.data["version"], 0, 0, 2**62), status=Version.READY)
        else:
            version = film.published_version or film.latest_version
        t = max(0.0, _float_or_none(request.data.get("t"), "t") or 0.0)
        x, y = _float_or_none(request.data.get("x"), "x"), _float_or_none(request.data.get("y"), "y")
        beat_id, line = "", ""
        if version and version.timeline:
            for seg in version.timeline.get("segments", []):
                if seg["kind"] == "beat" and seg["out_start"] <= t < seg["out_end"]:
                    beat_id, line = seg["beat_id"], seg["say"]
        c = Comment.objects.create(
            film=film, version=version, t=t, x=x, y=y, beat_id=beat_id,
            line=line, body=body[:4000], author=request.user, sent_to_agent=bool(request.data.get("send_to_agent")),
        )
        return Response(CommentSerializer(c).data, status=201)
    if request.query_params.get("agent") == "1":
        qs = services.comments_for_agent(film, request.query_params.get("include_resolved") == "1")
    else:
        qs = Comment.objects.filter(film=film, parent__isnull=True).select_related("author")
    watch = getattr(film, "agent_watch", None)
    watching = bool(watch and (timezone.now() - watch.last_seen).total_seconds() < 60)
    return Response({"comments": CommentSerializer(qs, many=True).data, "agentWatching": watching,
                     "agent": watch.agent if watching else None})


@api_view(["POST", "PATCH"])
def comment_action(request, film_id: str, comment_id: str):
    film = _film(request, film_id)
    c = get_object_or_404(Comment, film=film, public_id=comment_id, parent__isnull=True)
    if request.method == "PATCH":
        _deny_capture(request, "Agents resolve a comment by replying with resolve=true.")
        for k in ("resolved", "sent_to_agent"):
            if k in request.data:
                setattr(c, k, bool(request.data[k]))
        c.save()
        return Response(CommentSerializer(c).data)
    body = str(request.data.get("body", "")).strip()
    if not body:
        raise ValidationError({"body": "required"})
    if SecretScanner().scan(body, "reply"):
        raise ValidationError({"body": "The reply looks like it contains a secret."})
    agent = str(request.data.get("agent", "")).strip()[:40] if isinstance(request.auth, ApiToken) else ""
    reply = Comment.objects.create(film=film, version=c.version, parent=c, t=c.t, beat_id=c.beat_id, line=c.line,
                                   body=body[:4000], author=request.user, by_agent=agent or ("coding agent" if isinstance(request.auth, ApiToken) else ""))
    if request.data.get("resolve"):
        c.resolved = True
        c.save(update_fields=["resolved"])
    # Replies bump the thread so watchers see them.
    Comment.objects.filter(pk=c.pk).update(seq=reply.seq)
    return Response(CommentSerializer(c).data, status=201)


@api_view(["GET"])
def comments_watch(request, film_id: str):
    """Long-poll for new comments sent to the agent (or replies on them), up to 25 s."""
    film = _film(request, film_id)
    wait = _int(request.query_params.get("waitSeconds"), 25, 1, 25)
    cursor = _int(request.query_params.get("cursor"), 0, 0, 2**62)
    agent = str(request.query_params.get("agent", ""))[:40]
    deadline = time.monotonic() + wait
    while True:
        AgentWatch.objects.update_or_create(film=film, defaults={"agent": agent or "coding agent", "last_seen": timezone.now()})
        qs = Comment.objects.filter(film=film, sent_to_agent=True, parent__isnull=True, seq__gt=cursor).order_by("seq")
        items = list(qs[:20])
        if items or time.monotonic() >= deadline:
            new_cursor = max([cursor] + [c.seq for c in items])
            return Response({"comments": CommentSerializer(items, many=True).data, "cursor": str(new_cursor)})
        time.sleep(1.0)


# ------------------------------------------------------------------------------ booth (own voice)
@api_view(["POST", "DELETE"])
@parser_classes([CheckedMultiPartParser, CheckedFormParser, ObjectJSONParser])
def booth(request, film_id: str):
    _deny_capture(request, "The booth records a person's own voice: use the studio.")
    require_publisher(request)
    film = _film(request, film_id)
    take = film.latest_take
    if not take:
        raise ValidationError({"detail": "Record a take first."})
    if request.method == "DELETE":
        VoiceTake.objects.filter(take=take, beat_id=request.data.get("beat_id")).delete()
        return Response(status=204)
    beat_id = request.data.get("beat_id")
    if beat_id not in {b["id"] for b in take.manifest["beats"]}:
        raise ValidationError({"beat_id": "No such beat in the latest take."})
    media = request.FILES.get("media")
    if not media or media.size > 60 * 1024 * 1024:
        raise ValidationError({"media": "An audio or video recording up to 60 MB."})
    ctype = (media.content_type or "").split(";")[0]
    if not (ctype.startswith("audio/") or ctype.startswith("video/")):
        raise ValidationError({"media": "Upload audio/* or video/*."})
    VoiceTake.objects.filter(take=take, beat_id=beat_id).delete()
    vt = VoiceTake(film=film, take=take, beat_id=beat_id, has_camera=str(request.data.get("camera")).lower() in ("1", "true"),
                   created_by=request.user)
    ext = {"audio/webm": "webm", "video/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "video/mp4": "mp4",
           "audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3"}.get(ctype, "webm")
    vt.media.save(f"{beat_id}.{ext}", media, save=False)
    vt.save()
    return Response({"id": vt.id, "beat_id": beat_id, "camera": vt.has_camera}, status=201)


# ------------------------------------------------------------------------------ docs
@api_view(["GET", "POST"])
def docs_sources(request):
    if request.method == "POST":
        _deny_capture(request, "Connect docs on the Docs page or with your own login.")
        require_publisher(request)
        brand = brand_for(request, request.data.get("brand"))
        url = str(request.data.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            raise ValidationError({"url": "The docs address, starting with https://"})
        if len(url) > DocsSource._meta.get_field("url").max_length:
            raise ValidationError({"url": "At most 200 characters: give the docs' home page."})
        platform = request.data.get("platform") or "website"  # read from the site itself when not given
        if platform not in ("website", *docs_crawler.PLATFORMS):
            raise ValidationError({"platform": "website, " + ", ".join(docs_crawler.PLATFORMS)})
        src, _ = DocsSource.objects.get_or_create(brand=brand, url=url, defaults={"platform": platform})
        src.status = "queued"
        src.save(update_fields=["status"])
        from integrations.queue import enqueue
        from integrations.tasks import crawl_docs

        enqueue(crawl_docs, src.id)
        return Response(DocsSourceSerializer(src).data, status=201)
    brand = brand_for(request, request.query_params.get("brandId"))
    return Response(DocsSourceSerializer(DocsSource.objects.filter(brand=brand), many=True).data)


@api_view(["POST", "DELETE"])
def docs_source_action(request, source_id: str):
    _deny_capture(request, "Manage docs on the Docs page or with your own login.")
    require_publisher(request)
    src = get_object_or_404(DocsSource, brand__in=brands_for(request), public_id=source_id)
    source = DocsSource.objects.filter(pk=src.pk, public_id=src.public_id)
    if request.method == "DELETE":
        with transaction.atomic():
            # Serialize the cascade with a crawler saving its results, including on SQLite.
            if source.update(status="queued"):
                src.delete()
        return Response(status=204)
    if not source.update(status="queued"):
        raise NotFound()
    src.status = "queued"
    from integrations.queue import enqueue
    from integrations.tasks import crawl_docs

    enqueue(crawl_docs, src.id)
    return Response(DocsSourceSerializer(src).data, status=202)


@api_view(["GET"])
def docs_todo(request):
    """The docs films to record: re-takes of films whose docs changed first, then new films page by page."""
    brand = brand_for(request, request.query_params.get("brandId"))
    plan = services.docs_plan(brand, request.query_params.get("sourceId"))
    reading = [s for s in plan["sources"] if s.status in ("queued", "reading")]
    return Response({
        "sources": DocsSourceSerializer(plan["sources"], many=True).data,
        "toRecord": plan["toRecord"],
        "more": plan["more"],
        "counts": plan["counts"],
        "sectionsShowingAction": plan["sectionsShowingAction"],
        "withFilm": plan["counts"]["covered"],
        "reading": bool(reading),
        "howTo": (
            "Record one film per entry: film_start with its `start` arguments (title, docsSectionIds, and filmId for a "
            "re-take), and pass docsSection on the first beat that shows each section, so each section's embed starts "
            "at its own line. Start ONE demo instance and reset its data before each film."
            + (" Some docs are still being read: ask again in a minute for the rest." if reading else "")
            + (f" {plan['more']} more after these: call film_docs again once they are done." if plan["more"] else "")
        ),
    })


@api_view(["GET"])
def docs_sections(request):
    """Every section of the brand's docs, with its state, for the Docs page."""
    brand = brand_for(request, request.query_params.get("brandId"))
    qs = (DocsSection.objects.filter(source__brand=brand, removed=False)
          .select_related("source").prefetch_related("films").order_by("source_id", "page_index", "page_url", "order"))
    if sid := request.query_params.get("sourceId"):
        qs = qs.filter(source__public_id=sid)
    out = []
    for s in qs[:2000]:
        state, films = services.section_state(s)
        out.append({
            "id": s.public_id, "source": s.source.public_id, "page_url": s.page_url, "page_title": s.page_title,
            "heading": s.heading, "anchor": s.anchor, "text": s.text[:400],
            "shows_action": services.section_shows_action(s), "detected": s.shows_action,
            "overridden": s.shows_action_override is not None,
            "state": state if services.section_shows_action(s) else "not_needed",
            "films": [{"id": f.public_id, "title": f.title, "slug": f.slug} for f in films],
        })
    return Response(out)


@api_view(["PATCH"])
def docs_section_detail(request, section_id: str):
    """Change product-film-ai's call on whether a section shows something being done (null: back to the detector)."""
    _deny_capture(request, "Whether a section needs a film is a person's call: change it on the Docs page.")
    require_publisher(request)
    s = get_object_or_404(DocsSection, source__brand__in=brands_for(request), public_id=section_id)
    if "shows_action" not in request.data:
        raise ValidationError({"shows_action": "true, false or null"})
    v = request.data["shows_action"]
    if v is not None and not isinstance(v, bool):
        raise ValidationError({"shows_action": "true, false or null"})
    s.shows_action_override = v
    s.save(update_fields=["shows_action_override"])
    return Response({"id": s.public_id, "shows_action": services.section_shows_action(s), "overridden": v is not None})


@api_view(["GET"])
def docs_embeds(request):
    """Every finished docs film, page by page, with the snippet to paste under each heading.

    A private film plays in no embed, so it is left out (and listed under ``private``).
    """
    brand = brand_for(request, request.query_params.get("brandId"))
    fmt = request.query_params.get("format") or ""
    if fmt and fmt not in EMBED_FORMATS:
        raise ValidationError({"format": ", ".join(EMBED_FORMATS)})
    srcs = DocsSource.objects.filter(brand=brand)
    if sid := request.query_params.get("sourceId"):
        srcs = srcs.filter(public_id=sid)
    out: dict[str, list[dict]] = {}
    private: set[str] = set()
    # Each docs platform's own form; a plain website takes HTML (an MDX style object breaks an HTML page).
    platform_fmt = {"mintlify": "mdx", "docusaurus": "mdx", "gitbook": "gitbook", "website": "html"}
    for s in DocsSection.objects.filter(source__in=srcs, removed=False).select_related("source").prefetch_related("films").order_by(
            "source_id", "page_index", "page_url", "order"):
        films = [f for f in s.films.all() if f.deleted_at is None and f.published_version_id]
        if not films:
            continue
        film = max(films, key=lambda f: f.updated_at)  # the newest film under a heading wins
        if film.visibility == Film.PRIVATE:
            private.add(film.public_id)
            continue
        use = fmt or platform_fmt.get(s.source.platform, "html")
        out.setdefault(s.page_url, []).append({
            "heading": s.heading, "anchor": s.anchor, "section": s.public_id, "film": film.public_id,
            "title": film.title, "format": use, "snippet": embed_snippet(film, use, s.public_id),
        })
    return Response({
        "format": fmt or "auto",
        "pages": [{"page": k, "embeds": v} for k, v in out.items()],
        "private": sorted(private),
        "script": f'<script async src="{settings.PFA_PUBLIC_URL}/embed.js" data-key="{brand.embed_key}"></script>',
        "howTo": "Put each snippet on its own line right after its heading in the docs source in this repo; change nothing "
                 "else, replace an older embed of the same film instead of adding a second, and show the diff. Embeds always "
                 "play the newest published take. Or add the one script tag to the docs site's layout: it places every "
                 "player under its heading on the live site by itself.",
    })


def _section_start(film: Film, section_id: str) -> float:
    return services.section_start(film, section_id)


# ------------------------------------------------------------------------------ prompts & status
@api_view(["GET"])
def direction_options(request):
    from pfa.direction import FORMATS, HOOKS, PROFILES, TARGETS

    return Response({"profiles": PROFILES, "hooks": HOOKS, "formats": FORMATS, "targets": TARGETS})


@api_view(["POST"])
def record_prompt(request):
    """The prompt a person pastes into their coding agent (mode: film | docs | missing)."""
    if _is_capture(request):
        raise PermissionDenied("Use your own login to make prompts.")
    require_publisher(request)  # a prompt carries a capture token that uploads films
    brand = brand_for(request, request.data.get("brand"))
    film = _film(request, request.data["film"]) if request.data.get("film") else None
    out = services.record_prompt(
        request, brand,
        feature_ids=services.id_list(request.data.get("featureIds"), "featureIds"),
        section_ids=services.id_list(request.data.get("docsSectionIds"), "docsSectionIds"),
        film=film,
        instructions=str(request.data.get("instructions") or ""),
        own_login=bool(request.data.get("ownLogin")), brief=request.data.get("brief"),
        mode=str(request.data.get("mode") or "film"),
    )
    return Response(out, status=201)


@api_view(["GET"])
def record_requests(request):
    qs = RecordRequest.objects.filter(brand__in=brands_for(request)).select_related("film").prefetch_related("features")
    if brand := request.query_params.get("brand"):
        qs = qs.filter(brand_id=_int(brand, 0, 0, 2**62))
    return Response(RecordRequestSerializer(qs[:50], many=True).data)


@api_view(["POST"])
def agent_status(request):
    """The agent says whether it carries on by itself, waits for its person, or is stuck."""
    state = request.data.get("state")
    if state not in (RecordRequest.CONTINUING, RecordRequest.WAITING, RecordRequest.BLOCKED):
        raise ValidationError({"state": "continuing, waiting or blocked"})
    reason = request.data.get("reason") or ""
    if state != RecordRequest.CONTINUING and reason not in RecordRequest.REASONS:
        raise ValidationError({"reason": ", ".join(RecordRequest.REASONS)})
    note = str(request.data.get("note") or "")[:600]
    if SecretScanner().scan(note, "note"):
        note = "(note withheld: it looked like it held a key, password or token)"
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    req = None
    if rid := request.data.get("requestId"):
        # The request id names the brand too, whatever repo the agent runs in.
        req = RecordRequest.objects.filter(brand__in=brands_for(request), public_id=rid).first()
    if not req and tok and tok.kind == ApiToken.CAPTURE:
        req = RecordRequest.objects.filter(token=tok).order_by("-id").first()
    if not req:
        brand = brand_for(request, request.data.get("brandId"), request.data.get("repoRemote"))
        # One running request per token and agent: reuse the last open one rather than piling up rows.
        req = (RecordRequest.objects.filter(brand=brand, token=tok, created_by=request.user)
               .exclude(state=RecordRequest.DONE).order_by("-id").first()) if tok else None
        if not req:
            req = RecordRequest.objects.create(brand=brand, token=tok, created_by=request.user)
    req.state = state
    req.reason = reason if state != RecordRequest.CONTINUING else ""
    req.note = note
    req.agent = str(request.data.get("agent") or req.agent)[:40]
    if isinstance(request.data.get("check"), dict):
        req.check_summary = {k: v for k, v in request.data["check"].items() if v in ("ok", "check", "stop")}
    req.save()
    return Response(RecordRequestSerializer(req).data)


# ------------------------------------------------------------------------------ runners (films from anywhere)
def _str_list(value, limit: int = 20, size: int = 300) -> list[str]:
    return [str(x)[:size] for x in value[:limit]] if isinstance(value, list) else []


@api_view(["GET", "POST"])
def runners(request):
    ws = workspace_for(request)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Register a runner with your own login.")
        require_publisher(request)
        name = str(request.data.get("name") or "runner")[:80]
        r, _ = Runner.objects.update_or_create(
            workspace=ws, name=name,
            defaults={"agents": _str_list(request.data.get("agents"), 8, 20), "repos": _str_list(request.data.get("repos")),
                      "remotes": _str_list(request.data.get("remotes")),
                      "token": request.auth if isinstance(request.auth, ApiToken) else None, "last_seen": timezone.now(),
                      "enabled": True},
        )
        return Response(RunnerSerializer(r).data, status=201)
    return Response(RunnerSerializer(Runner.objects.filter(workspace=ws), many=True).data)


@api_view(["PATCH", "DELETE"])
def runner_detail(request, runner_id: str):
    if _is_capture(request):
        raise PermissionDenied("Use your own login.")
    require_publisher(request)
    r = get_object_or_404(Runner, workspace=workspace_for(request), public_id=runner_id)
    if request.method == "DELETE":
        r.delete()
        return Response(status=204)
    if "enabled" in request.data:
        r.enabled = bool(request.data["enabled"])
        r.save(update_fields=["enabled"])
    return Response(RunnerSerializer(r).data)


@api_view(["POST"])
def runner_heartbeat(request, runner_id: str):
    """A runner checks in; it gets the next queued job with an unattended prompt and a capture token."""
    if _is_capture(request):
        # A prompt's token is scoped to one brand: it must not claim jobs (and their tokens) of others.
        raise PermissionDenied("A runner checks in with its own login (pfa login).")
    # A runner receives jobs with capture tokens that upload films: an owner's or editor's machine only.
    require_publisher(request)
    r = get_object_or_404(Runner, workspace=workspace_for(request), public_id=runner_id)
    r.last_seen = timezone.now()
    for k in ("agents", "repos", "remotes"):
        if isinstance(request.data.get(k), list):
            setattr(r, k, _str_list(request.data[k], 20, 300 if k != "agents" else 20))
    r.save()
    if not r.enabled or request.data.get("busy"):
        return Response({"job": None, "enabled": r.enabled})
    job = services.claim_next_job(r, brands_for(request))
    if not job:
        return Response({"job": None, "enabled": r.enabled})
    out = services.issue_prompt(job.request, mode="film", unattended=True, user=services.job_user(job, request.user))
    return Response({"job": RunnerJobSerializer(job, context={"prompt": out["prompt"]}).data, "token": out["token"]})


@api_view(["GET", "POST"])
def runner_jobs(request):
    ws = workspace_for(request)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Use your own login.")
        require_publisher(request)
        fids = services.id_list(request.data.get("featureIds"), "featureIds")
        sids = services.id_list(request.data.get("docsSectionIds"), "docsSectionIds")
        film = _film(request, request.data["film"]) if request.data.get("film") else None
        if not fids and not sids and not film:
            raise ValidationError({"detail": "Name at least one feature, docs section or film."})
        brand = brand_for(request, request.data.get("brand"), default_id=film.brand_id if film else None)
        runner = services.runner_for(ws, request.data.get("runner") or None,
                                     (brand.repo_remotes or [None])[0] if not request.data.get("runner") else None)
        if not runner:
            raise ValidationError({"runner": "No runner is registered. Start `pfa runner` on a machine with your repo."})
        with transaction.atomic():  # an agent the runner does not have leaves no request behind
            req = services.create_request(request, brand, feature_ids=fids, section_ids=sids, film=film,
                                          instructions=str(request.data.get("instructions") or ""), source=RecordRequest.RUNNER)
            job = services.queue_job(req, runner, request.data.get("agent"), str(request.data.get("repo") or ""))
        return Response(RunnerJobSerializer(job).data, status=201)
    qs = (RunnerJob.objects.filter(runner__workspace=ws, request__brand__in=brands_for(request))
          .select_related("runner", "film", "request"))
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    return Response(RunnerJobSerializer(qs[:50], many=True).data)


@api_view(["GET", "PATCH", "POST"])
def runner_job_detail(request, job_id: str):
    """GET: status and log. POST: stop. PATCH: the runner reports progress, log lines and the outcome."""
    job = get_object_or_404(RunnerJob.objects.select_related("runner", "film", "request"),
                            runner__workspace=workspace_for(request), request__brand__in=brands_for(request), public_id=job_id)
    if request.method != "GET":
        if _is_capture(request):
            raise PermissionDenied("Use your own login to stop or report on runner jobs.")
        require_publisher(request)
    if request.method == "POST":  # stop
        if job.status in RunnerJob.OPEN:
            job.status = RunnerJob.CANCELLED
            job.step = "Stopped"
            job.finished_at = timezone.now()
            job.save()
            services.end_job_token(job)
    elif request.method == "PATCH":
        if job.status == RunnerJob.CANCELLED:
            return Response({**RunnerJobSerializer(job).data, "cancelled": True}, status=409)
        if job.status not in RunnerJob.OPEN:
            return Response(RunnerJobSerializer(job).data)
        if append := request.data.get("logAppend"):
            job.log = (job.log + str(append))[-RunnerJob.LOG_MAX:]
        if step := request.data.get("step"):
            job.step = str(step)[:200]
        job.save()
        st = request.data.get("status")
        if st in ("succeeded", "failed", "done"):
            job = services.finish_job(job, ok=st in ("succeeded", "done"), error=str(request.data.get("error") or ""))
    job.refresh_from_db()
    if not job.film and job.request.film_id:
        job.film = job.request.film
    return Response(RunnerJobSerializer(job, context={"log": True}).data)


# ------------------------------------------------------------------------------ GitHub Action: a film per merged PR
@api_view(["GET", "POST"])
def ci_keys(request):
    """Keys for the GitHub Action (owners and editors). A key can only queue pull-request films."""
    from accounts.serializers import TokenSerializer
    from accounts.services import require_publisher

    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if tok and tok.kind in (ApiToken.CAPTURE, ApiToken.CI):
        raise PermissionDenied("Use your own login to manage GitHub Action keys.")
    ws = workspace_for(request)
    if request.method == "POST":
        require_publisher(request)
        brand = brand_for(request, request.data.get("brand"))
        tok, raw = ApiToken.mint(request.user, ws, kind=ApiToken.CI, brand=brand,
                                 name=str(request.data.get("name") or "GitHub Action")[:80], client="github-action", days=365)
        return Response({**TokenSerializer(tok).data, "token": raw}, status=201)
    # Keys of people who left stopped working with their membership: only live keys are listed.
    qs = (ApiToken.objects.filter(workspace=ws, kind=ApiToken.CI, revoked_at__isnull=True, user__memberships__workspace=ws)
          .select_related("brand").order_by("-id"))
    return Response(TokenSerializer(qs, many=True).data)


@api_view(["POST"])
def ci_pull_request(request):
    """The GitHub Action calls this when a pull request is merged: a runner records a film of it."""
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    if not tok or tok.kind not in (ApiToken.CI, ApiToken.PERSONAL):
        raise PermissionDenied("Use a GitHub Action key (Settings > GitHub Action).")
    require_publisher(request)  # a key stops working once the person who made it can no longer publish
    d = request.data
    try:
        number = 0 if isinstance(d.get("number"), bool) else int(d.get("number"))
    except (TypeError, ValueError, OverflowError):
        number = 0
    if not 0 < number < 2**31:
        raise ValidationError({"number": "The pull request number."})
    repo = d.get("repo").strip() if isinstance(d.get("repo"), str) else ""
    if not repo:
        raise ValidationError({"repo": "owner/name or the clone URL."})
    remote = repo if ("/" in repo and ("." in repo.split("/")[0] or ":" in repo)) else f"github.com/{repo}"
    pr = {
        "number": number, "repo": remote[:200], "title": str(d.get("title") or "")[:300],
        "url": str(d.get("url") or "")[:300], "mergeCommit": str(d.get("mergeCommit") or "")[:64],
        "body": str(d.get("body") or "")[:4000], "author": str(d.get("author") or "")[:80],
    }
    if SecretScanner().scan(pr["title"] + "\n" + pr["body"], "pull request"):
        pr["body"] = "(description withheld: it looked like it held a secret)"
    brand = brand_for(request, d.get("brandId"), remote, default_id=tok.brand_id)
    job, created = services.queue_pr_film(brand, pr, user=request.user, runner_id=d.get("runner") or None,
                                          agent=d.get("agent") or None)
    return Response({
        "job": job.public_id, "status": job.status, "created": created, "runner": job.runner.name,
        "jobUrl": f"{settings.PFA_WEB_URL}/runners?job={job.public_id}",
        "statusUrl": f"{settings.PFA_PUBLIC_URL}/api/v1/ci/jobs/{job.public_id}",
    }, status=201 if created else 200)


@api_view(["GET"])
def ci_job(request, job_id: str):
    job = get_object_or_404(RunnerJob.objects.select_related("film", "runner"), runner__workspace=workspace_for(request),
                            request__brand__in=brands_for(request), public_id=job_id)
    film = job.film
    return Response({
        "job": job.public_id, "status": job.status, "step": job.step, "error": job.error[-1000:],
        "film": film.public_id if film else None,
        "shareUrl": film.share_url if film and film.published_version_id else None,
        "studioUrl": film.studio_url if film else None,
    })


# ------------------------------------------------------------------------------ posts
@api_view(["GET"])
def postable(request):
    brand = brand_for(request, request.query_params.get("brandId"))
    out = []
    for f in Film.objects.filter(brand=brand, deleted_at__isnull=True, published_version__isnull=False).order_by("-updated_at")[:50]:
        posts = list(f.posts.values("platform", "status", "scheduled_at", "text"))
        v = f.published_version
        out.append({
            "film": f.public_id, "title": f.title, "shareUrl": f.share_url,
            "features": [x.title for x in f.features.all()],
            "lines": [s["say"] for s in (v.timeline or {}).get("segments", []) if s.get("kind") == "beat"],
            "socialClipReady": bool(v.social_clip), "posts": posts,
        })
    out.sort(key=lambda x: len(x["posts"]) > 0)
    return Response({"films": out, "postWebhookConfigured": bool(brand.post_webhook_url),
                     "howTo": "Write each post yourself (you know the product), then call film_plan_posts with the texts."})


@api_view(["GET", "POST"])
def posts(request):
    if request.method == "POST":
        require_publisher(request, allow_capture=True)
        items = request.data.get("posts")
        if not isinstance(items, list) or not items:
            raise ValidationError({"posts": "A list of {film, platform, text, scheduled_at?}"})
        if request.data.get("schedule"):
            # Scheduled posts go out to the brand's social accounts by themselves.
            _deny_capture(request, "A prompt's token saves drafts only; your person schedules them on the Planner.")
        if not all(isinstance(it, dict) for it in items):
            raise ValidationError({"posts": "A list of {film, platform, text, scheduled_at?}"})
        created = []
        agent = str(request.data.get("agent") or "")[:40] if isinstance(request.auth, ApiToken) else ""
        with transaction.atomic():  # all or nothing: one bad post saves none of the batch
            for it in items[:40]:
                film = _film(request, str(it.get("film", "")))
                s = PostSerializer(data=it)
                s.is_valid(raise_exception=True)
                if SecretScanner().scan(s.validated_data["text"], "post"):
                    raise ValidationError({"text": "A post looks like it contains a secret."})
                st = Post.SCHEDULED if request.data.get("schedule") and s.validated_data.get("scheduled_at") else Post.DRAFT
                created.append(s.save(film=film, status=st, created_by=request.user, written_by=agent))
        return Response({"posts": PostSerializer(created, many=True).data,
                         "plannerUrl": f"{settings.PFA_WEB_URL}/planner"}, status=201)
    qs = Post.objects.filter(film__brand__in=brands_for(request)).select_related("film")
    return Response(PostSerializer(qs, many=True).data)


@api_view(["PATCH", "DELETE"])
def post_detail(request, post_id: str):
    _deny_capture(request, "Edit and schedule posts on the Planner.")
    require_publisher(request)
    p = get_object_or_404(Post, film__brand__in=brands_for(request), public_id=post_id)
    if request.method == "DELETE":
        p.delete()
        return Response(status=204)
    if p.status == Post.SENT:
        raise ValidationError({"detail": "This post was already sent."})
    s = PostSerializer(p, data=request.data, partial=True)
    s.is_valid(raise_exception=True)
    post = s.save()
    if "status" in request.data and request.data["status"] in (Post.DRAFT, Post.SCHEDULED):
        if request.data["status"] == Post.SCHEDULED and not post.scheduled_at:
            raise ValidationError({"scheduled_at": "Pick a time first."})
        post.status = request.data["status"]
        post.save(update_fields=["status"])
    return Response(PostSerializer(post).data)
