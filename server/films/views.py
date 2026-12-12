"""The films API: what the MCP tools, the CLI and the web app call."""

from __future__ import annotations

import time
from datetime import datetime

from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from accounts.models import ApiToken
from accounts.services import brand_for, brands_for, require_publisher, workspace_for
from pfa.secrets import SecretScanner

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
    Version,
    ViewEvent,
    VoiceTake,
)
from .serializers import (
    CommentSerializer,
    DocsSectionSerializer,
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


def _is_capture(request) -> bool:
    return isinstance(request.auth, ApiToken) and request.auth.kind == ApiToken.CAPTURE


# ------------------------------------------------------------------------------ context for agents
@api_view(["GET"])
def agent_context(request):
    """What a coding agent needs before recording: brand, look, plan counts, voice budget."""
    brand = brand_for(request, request.query_params.get("brandId"), request.query_params.get("repoRemote"))
    films = Film.objects.filter(brand=brand, deleted_at__isnull=True)
    return Response({
        "brand": {"id": brand.id, "name": brand.name, "website": brand.website, "colors": brand.colors,
                  "style": brand.resolved_style},
        "films": films.count(),
        "stale": films.filter(stale=True).count(),
        "featuresWithoutFilm": Feature.objects.filter(brand=brand, films__isnull=True).count(),
        "token": {"kind": request.auth.kind if isinstance(request.auth, ApiToken) else "session"},
        "limits": {"uploadsPerHour": settings.PFA_UPLOADS_PER_HOUR, "maxBeats": 40, "maxSeconds": 600},
        "web": settings.PFA_WEB_URL,
    })


# ------------------------------------------------------------------------------ features
@api_view(["GET", "POST"])
def features(request):
    if request.method == "POST":
        brand = brand_for(request, request.data.get("brand"))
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
        f.delete()
        return Response(status=204)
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
    if b := request.query_params.get("brand"):
        qs = qs.filter(brand_id=b)
    if q := request.query_params.get("search"):
        qs = qs.filter(title__icontains=q)
    if request.query_params.get("stale") == "1":
        qs = qs.filter(stale=True)
    return Response(FilmListSerializer(qs[:200], many=True).data)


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
        if request.data["visibility"] not in dict(Film.VISIBILITY):
            raise ValidationError({"visibility": "private, unlisted or public"})
        film.visibility = request.data["visibility"]
    if "title" in request.data:
        t = str(request.data["title"]).strip()
        if not t or len(t) > 120:
            raise ValidationError({"title": "1-120 characters"})
        film.title = t
    if "watch_paths" in request.data:
        wp = request.data["watch_paths"]
        if not isinstance(wp, list) or not all(isinstance(x, str) for x in wp):
            raise ValidationError({"watch_paths": "a list of repo paths"})
        film.watch_paths = wp[:32]
    if "features" in request.data:
        film.features.set(Feature.objects.filter(brand=film.brand, public_id__in=request.data["features"] or []))
    film.save()
    return Response(FilmDetailSerializer(film).data)


@api_view(["POST"])
def film_restore(request, film_id: str):
    require_publisher(request)
    film = _film(request, film_id, include_deleted=True)
    film.deleted_at = None
    film.save(update_fields=["deleted_at"])
    return Response(FilmListSerializer(film).data)


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser])
def take_upload(request):
    for name in ("manifest", "footage", "poster"):
        if name not in request.FILES:
            raise ValidationError({name: "required"})
    brand = brand_for(request, request.data.get("brand") or request.query_params.get("brandId"))
    film, take, version = services.ingest_take(
        request, brand, request.FILES["manifest"], request.FILES["footage"], request.FILES["poster"]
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


@api_view(["GET", "POST"])
def versions(request, film_id: str):
    film = _film(request, film_id)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Re-render from the studio or with your own login.")
        v = services.new_version(request, film, request.data.get("edits") or {})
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
    v = get_object_or_404(Version, pk=version_id, take__film=film)
    services.publish_version(film, v)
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
            services.publish_version(film, waiting)
    if film.visibility == Film.PRIVATE and request.data.get("visibility") in (Film.UNLISTED, Film.PUBLIC):
        require_publisher(request)
        film.visibility = request.data["visibility"]
        film.save(update_fields=["visibility"])
    return Response({
        "shareUrl": film.share_url,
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
    by_kind = {k: ev.filter(kind=k).count() for k in ("view", "play", "complete")}
    refs = list(ev.exclude(referrer_host="").values_list("referrer_host", flat=True)[:500])
    top: dict[str, int] = {}
    for r in refs:
        top[r] = top.get(r, 0) + 1
    return Response({"views": by_kind["view"], "plays": by_kind["play"], "completes": by_kind["complete"],
                     "completionRate": round(by_kind["complete"] / by_kind["play"], 3) if by_kind["play"] else None,
                     "embeds": ev.filter(surface="embed").count(),
                     "topReferrers": sorted(top.items(), key=lambda x: -x[1])[:10]})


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
    reason = str(request.data.get("reason", "")).strip()
    if not reason:
        raise ValidationError({"reason": "One line on why the changes leave the film as it is."})
    checked = request.data.get("checkedAt")
    checked_at = None
    if checked:
        try:
            checked_at = datetime.fromisoformat(str(checked).replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError({"checkedAt": "ISO 8601 timestamp"})
    # Changes that landed after checkedAt still count.
    later = [r for r in film.stale_reasons if checked_at and r.get("at") and str(r["at"]) > checked_at.isoformat()]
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
        version = film.published_version or film.latest_version
        t = float(request.data.get("t") or 0)
        beat_id, line = "", ""
        if version and version.timeline:
            for seg in version.timeline.get("segments", []):
                if seg["kind"] == "beat" and seg["out_start"] <= t < seg["out_end"]:
                    beat_id, line = seg["beat_id"], seg["say"]
        c = Comment.objects.create(
            film=film, version=version, t=t, x=request.data.get("x"), y=request.data.get("y"), beat_id=beat_id,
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
@parser_classes([MultiPartParser, FormParser, JSONParser])
def booth(request, film_id: str):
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
        brand = brand_for(request, request.data.get("brand"))
        url = str(request.data.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            raise ValidationError({"url": "The docs address, starting with https://"})
        src, _ = DocsSource.objects.get_or_create(brand=brand, url=url, defaults={"platform": request.data.get("platform") or "website"})
        src.status = "queued"
        src.save(update_fields=["status"])
        from integrations.tasks import crawl_docs

        crawl_docs.delay(src.id)
        return Response(DocsSourceSerializer(src).data, status=201)
    brand = brand_for(request, request.query_params.get("brandId"))
    return Response(DocsSourceSerializer(DocsSource.objects.filter(brand=brand), many=True).data)


@api_view(["POST", "DELETE"])
def docs_source_action(request, source_id: str):
    src = get_object_or_404(DocsSource, brand__in=brands_for(request), public_id=source_id)
    if request.method == "DELETE":
        src.delete()
        return Response(status=204)
    src.status = "queued"
    src.save(update_fields=["status"])
    from integrations.tasks import crawl_docs

    crawl_docs.delay(src.id)
    return Response(DocsSourceSerializer(src).data, status=202)


@api_view(["GET"])
def docs_todo(request):
    """The docs films to make: sections that show something being done, with or without a film."""
    brand = brand_for(request, request.query_params.get("brandId"))
    srcs = DocsSource.objects.filter(brand=brand)
    if sid := request.query_params.get("sourceId"):
        srcs = srcs.filter(public_id=sid)
    sections = DocsSection.objects.filter(source__in=srcs, removed=False, shows_action=True).prefetch_related("films")
    todo, done = [], []
    for s in sections:
        live = [f for f in s.films.all() if f.deleted_at is None]
        entry = DocsSectionSerializer(s).data
        entry["text"] = s.text[:600]
        (done if live else todo).append(entry)
    # Group consecutive sections of one page into one suggested film.
    pages: dict[str, list[dict]] = {}
    for e in todo:
        pages.setdefault(e["page_url"], []).append(e)
    suggestions = [
        {"page": url, "title": items[0]["heading"] if len(items) == 1 else f"{items[0]['page_title']}",
         "docsSectionIds": [i["id"] for i in items][:24], "sections": [i["heading"] for i in items]}
        for url, items in pages.items()
    ]
    return Response({
        "sources": DocsSourceSerializer(srcs, many=True).data,
        "toRecord": suggestions,
        "withFilm": len(done),
        "howTo": "For each suggestion: film_start with its docsSectionIds, and pass docsSection on the beat that shows each section.",
    })


@api_view(["GET"])
def docs_embeds(request):
    """Every finished docs film, page by page, with the snippet to paste under each heading."""
    brand = brand_for(request, request.query_params.get("brandId"))
    fmt = request.query_params.get("format") or "mdx"
    if fmt not in ("mdx", "html", "gitbook", "link", "markdown"):
        raise ValidationError({"format": "mdx, html, gitbook, markdown or link"})
    srcs = DocsSource.objects.filter(brand=brand)
    if sid := request.query_params.get("sourceId"):
        srcs = srcs.filter(public_id=sid)
    out: dict[str, list[dict]] = {}
    for s in DocsSection.objects.filter(source__in=srcs, removed=False).prefetch_related("films"):
        for film in s.films.filter(deleted_at__isnull=True, published_version__isnull=False):
            if film.visibility == Film.PRIVATE:
                film.visibility = Film.UNLISTED
                film.save(update_fields=["visibility"])
            start = _section_start(film, s.public_id)
            url = film.embed_url + (f"?t={start:.1f}" if start else "")
            snippet = {
                "mdx": f'<iframe src="{url}" title="{film.title}" style={{{{width: "100%", aspectRatio: "16 / 9", border: 0}}}} allow="fullscreen" />',
                "html": embed_html(film).replace(film.embed_url, url),
                "gitbook": f"{{% embed url=\"{film.share_url}\" %}}",
                "markdown": f"[![{film.title}]({settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg)]({film.share_url})",
                "link": film.share_url,
            }[fmt]
            out.setdefault(s.page_url, []).append({"heading": s.heading, "anchor": s.anchor, "film": film.public_id, "snippet": snippet})
    return Response({"format": fmt, "pages": [{"page": k, "embeds": v} for k, v in out.items()],
                     "howTo": "Put each snippet right under its heading in the docs source in this repo. The embed always plays the newest take."})


def _section_start(film: Film, section_id: str) -> float:
    v = film.published_version
    if not v or not v.timeline:
        return 0.0
    for seg in v.timeline.get("segments", []):
        if seg.get("docs_section") == section_id:
            return float(seg["out_start"])
    return 0.0


# ------------------------------------------------------------------------------ prompts & status
@api_view(["POST"])
def record_prompt(request):
    if _is_capture(request):
        raise PermissionDenied("Use your own login to make prompts.")
    brand = brand_for(request, request.data.get("brand"))
    film = _film(request, request.data["film"]) if request.data.get("film") else None
    out = services.record_prompt(
        request, brand,
        feature_ids=request.data.get("featureIds") or [],
        section_ids=request.data.get("docsSectionIds") or [],
        film=film,
        instructions=str(request.data.get("instructions") or ""),
        own_login=bool(request.data.get("ownLogin")),
    )
    return Response(out, status=201)


@api_view(["GET"])
def record_requests(request):
    qs = RecordRequest.objects.filter(brand__in=brands_for(request)).prefetch_related("features")[:50]
    return Response(RecordRequestSerializer(qs, many=True).data)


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
    brand = brand_for(request, request.data.get("brandId"), request.data.get("repoRemote"))
    tok = request.auth if isinstance(request.auth, ApiToken) else None
    req = None
    if rid := request.data.get("requestId"):
        req = RecordRequest.objects.filter(brand=brand, public_id=rid).first()
    if not req and tok:
        req = RecordRequest.objects.filter(token=tok).order_by("-id").first()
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
@api_view(["GET", "POST"])
def runners(request):
    ws = workspace_for(request)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Register a runner with your own login.")
        name = str(request.data.get("name") or "runner")[:80]
        r, _ = Runner.objects.update_or_create(
            workspace=ws, name=name,
            defaults={"agents": request.data.get("agents") or [], "repos": request.data.get("repos") or [],
                      "token": request.auth if isinstance(request.auth, ApiToken) else None, "last_seen": timezone.now(),
                      "enabled": True},
        )
        return Response(RunnerSerializer(r).data, status=201)
    return Response(RunnerSerializer(Runner.objects.filter(workspace=ws), many=True).data)


@api_view(["POST"])
def runner_heartbeat(request, runner_id: str):
    r = get_object_or_404(Runner, workspace=workspace_for(request), public_id=runner_id)
    r.last_seen = timezone.now()
    for k in ("agents", "repos"):
        if isinstance(request.data.get(k), list):
            setattr(r, k, request.data[k][:20])
    r.save()
    job = RunnerJob.objects.filter(runner=r, status=RunnerJob.QUEUED).order_by("created_at").first()
    if not job or not r.enabled:
        return Response({"job": None, "enabled": r.enabled})
    job.status = RunnerJob.RUNNING
    job.step = "Starting the coding agent"
    job.save()
    prompt = services.record_prompt(
        request, job.request.brand,
        feature_ids=list(job.request.features.values_list("public_id", flat=True)),
        section_ids=list(job.request.docs_sections.values_list("public_id", flat=True)),
        film=job.request.film, instructions=job.request.instructions,
    )
    return Response({"job": RunnerJobSerializer(job, context={"prompt": prompt["prompt"]}).data, "token": prompt["token"]})


@api_view(["GET", "POST"])
def runner_jobs(request):
    ws = workspace_for(request)
    if request.method == "POST":
        if _is_capture(request):
            raise PermissionDenied("Use your own login.")
        rid = request.data.get("runner")
        qs = Runner.objects.filter(workspace=ws, enabled=True)
        runner = qs.filter(public_id=rid).first() if rid else (qs.first() if qs.count() == 1 else None)
        if not runner:
            raise ValidationError({"runner": "Name the runner (several are registered, or none is)."})
        fids, sids = request.data.get("featureIds") or [], request.data.get("docsSectionIds") or []
        if not fids and not sids and not request.data.get("film"):
            raise ValidationError({"detail": "Name at least one feature, docs section or film."})
        brand = brand_for(request, request.data.get("brand"))
        req = RecordRequest.objects.create(brand=brand, created_by=request.user, instructions=str(request.data.get("instructions") or "")[:2000],
                                           film=_film(request, request.data["film"]) if request.data.get("film") else None)
        req.features.set(Feature.objects.filter(brand=brand, public_id__in=fids))
        req.docs_sections.set(DocsSection.objects.filter(source__brand=brand, public_id__in=sids))
        agent = request.data.get("agent") or (runner.agents[0] if runner.agents else "claude")
        job = RunnerJob.objects.create(runner=runner, request=req, agent=agent, repo=str(request.data.get("repo") or "")[:300])
        return Response(RunnerJobSerializer(job).data, status=201)
    qs = RunnerJob.objects.filter(runner__workspace=ws).select_related("runner", "film")[:30]
    return Response(RunnerJobSerializer(qs, many=True).data)


@api_view(["GET", "PATCH", "POST"])
def runner_job_detail(request, job_id: str):
    job = get_object_or_404(RunnerJob.objects.select_related("runner", "film", "request"), runner__workspace=workspace_for(request), public_id=job_id)
    if request.method == "POST":  # stop
        if job.status in (RunnerJob.QUEUED, RunnerJob.RUNNING):
            job.status = RunnerJob.CANCELLED
            job.save()
    elif request.method == "PATCH":  # runner reports progress
        if job.status == RunnerJob.CANCELLED:
            return Response(RunnerJobSerializer(job).data, status=409)
        st = request.data.get("status")
        if st in (RunnerJob.RUNNING, RunnerJob.SUCCEEDED, RunnerJob.FAILED):
            job.status = st
        job.step = str(request.data.get("step") or job.step)[:200]
        job.error = str(request.data.get("error") or "")[:4000]
        if job.request.film_id:
            job.film = job.request.film
        job.save()
    job.refresh_from_db()
    if not job.film and job.request.film_id:
        job.film = job.request.film
    return Response(RunnerJobSerializer(job).data)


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
        items = request.data.get("posts")
        if not isinstance(items, list) or not items:
            raise ValidationError({"posts": "A list of {film, platform, text, scheduled_at?}"})
        created = []
        for it in items[:40]:
            film = _film(request, str(it.get("film", "")))
            s = PostSerializer(data=it)
            s.is_valid(raise_exception=True)
            if SecretScanner().scan(s.validated_data["text"], "post"):
                raise ValidationError({"text": "A post looks like it contains a secret."})
            st = Post.SCHEDULED if request.data.get("schedule") and s.validated_data.get("scheduled_at") else Post.DRAFT
            agent = str(request.data.get("agent") or "")[:40] if isinstance(request.auth, ApiToken) else ""
            created.append(s.save(film=film, status=st, created_by=request.user, written_by=agent))
        return Response({"posts": PostSerializer(created, many=True).data,
                         "plannerUrl": f"{settings.PFA_WEB_URL}/planner"}, status=201)
    qs = Post.objects.filter(film__brand__in=brands_for(request)).select_related("film")
    return Response(PostSerializer(qs, many=True).data)


@api_view(["PATCH", "DELETE"])
def post_detail(request, post_id: str):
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
