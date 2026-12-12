"""Public pages: share page, embed player, oEmbed, posters and media.

Private films need a signed-in workspace member. Unlisted and public films play for anyone
with the link. Embeds may be framed anywhere; everything else denies framing.
"""

from __future__ import annotations

import mimetypes
import os
import re
from urllib.parse import urlparse

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotModified, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.http import http_date
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Membership

from .models import Film, ViewEvent

RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def _can_view(request, film: Film) -> bool:
    if film.deleted_at:
        return False
    if film.visibility != Film.PRIVATE:
        return True
    return request.user.is_authenticated and Membership.objects.filter(user=request.user, workspace=film.brand.workspace).exists()


def _film(request, slug: str) -> Film:
    film = get_object_or_404(Film.objects.select_related("brand", "published_version"), slug=slug)
    if not _can_view(request, film):
        raise Http404("Not found")
    return film


def _context(film: Film, embed: bool, request) -> dict:
    v = film.published_version
    start = request.GET.get("t") or "0"
    try:
        start_f = max(0.0, float(start))
    except ValueError:
        start_f = 0.0
    color = (film.brand.colors or {}).get("primary", "#fb651e")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#fb651e"
    return {
        "film": film,
        "version": v,
        "embed": embed,
        "start": start_f,
        "color": color,
        "public_url": settings.PFA_PUBLIC_URL,
        "web_url": settings.PFA_WEB_URL,
        "video_url": f"/f/{film.slug}/film.mp4" if v else None,
        "poster_url": f"/f/{film.slug}/poster.jpg",
        "captions_url": f"/f/{film.slug}/captions.vtt" if v and v.captions else None,
        "chapters_url": f"/f/{film.slug}/chapters.vtt" if v and v.chapters else None,
        "chapters": (v.timeline or {}).get("chapters", []) if v else [],
        "badge": film.brand.badge,
        "noindex": film.visibility != Film.PUBLIC,
    }


def _log(request, film: Film, kind: str, surface: str) -> None:
    ref = urlparse(request.META.get("HTTP_REFERER", "")).hostname or ""
    ViewEvent.objects.create(film=film, kind=kind, surface=surface, referrer_host=ref[:200])
    if kind == "view":
        Film.objects.filter(pk=film.pk).update(views=film.views + 1)


@require_GET
def share_page(request, slug: str):
    film = _film(request, slug)
    _log(request, film, "view", "share")
    resp = render(request, "films/share.html", _context(film, False, request))
    if film.visibility != Film.PUBLIC:
        resp["X-Robots-Tag"] = "noindex"
    return resp


@xframe_options_exempt
@require_GET
def embed_page(request, slug: str):
    film = _film(request, slug)
    _log(request, film, "view", "embed")
    resp = render(request, "films/embed.html", _context(film, True, request))
    resp["Content-Security-Policy"] = "frame-ancestors *"
    resp["X-Robots-Tag"] = "noindex"
    return resp


@csrf_exempt
@require_POST
def event(request, slug: str):
    film = get_object_or_404(Film, slug=slug, deleted_at__isnull=True)
    kind = request.GET.get("k")
    if kind in ("play", "complete"):
        _log(request, film, kind, "embed" if request.GET.get("s") == "embed" else "share")
    return HttpResponse(status=204)


def _serve(request, path: str, content_type: str | None = None):
    """Serve a media file with HTTP Range support (needed for video seeking)."""
    if not path or not os.path.exists(path):
        raise Http404()
    size = os.path.getsize(path)
    mtime = os.path.getmtime(path)
    ctype = content_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
    etag = f'"{int(mtime)}-{size}"'
    if request.headers.get("If-None-Match") == etag:
        return HttpResponseNotModified()
    rng = request.headers.get("Range")
    m = RANGE.fullmatch(rng.strip()) if rng else None
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        else:
            start = max(0, size - int(m.group(2)))
            end = size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            resp = HttpResponse(status=416)
            resp["Content-Range"] = f"bytes */{size}"
            return resp
        fh = open(path, "rb")
        fh.seek(start)
        length = end - start + 1
        resp = HttpResponse(fh.read(length), status=206, content_type=ctype)
        fh.close()
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(length)
    else:
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["Content-Length"] = str(size)
    resp["Accept-Ranges"] = "bytes"
    resp["ETag"] = etag
    resp["Last-Modified"] = http_date(mtime)
    resp["Cache-Control"] = "public, max-age=60"
    resp["Access-Control-Allow-Origin"] = "*"
    return resp


@require_GET
def film_asset(request, slug: str, name: str):
    film = _film(request, slug)
    v = film.published_version
    if name == "poster.jpg":
        if v and v.poster:
            return _serve(request, v.poster.path, "image/jpeg")
        t = film.latest_take
        return _serve(request, t.poster.path if t else "", "image/jpeg")
    if not v:
        raise Http404()
    field = {"film.mp4": "video", "captions.vtt": "captions", "chapters.vtt": "chapters", "social.mp4": "social_clip",
             "preview.gif": "preview_gif"}.get(name)
    if not field:
        raise Http404()
    f = getattr(v, field)
    if not f:
        raise Http404()
    ctype = {"captions": "text/vtt", "chapters": "text/vtt"}.get(field)
    resp = _serve(request, f.path, ctype)
    if name == "film.mp4" and request.GET.get("download"):
        resp["Content-Disposition"] = f'attachment; filename="{film.slug}.mp4"'
    return resp


@require_GET
def media(request, path: str):
    """Media for signed-in members (studio previews, takes, booth recordings)."""
    if not request.user.is_authenticated and not request.headers.get("Authorization"):
        raise Http404()
    from rest_framework.request import Request

    from accounts.auth import BearerTokenAuthentication

    user = request.user
    if not user.is_authenticated:
        res = BearerTokenAuthentication().authenticate(Request(request))
        if not res:
            raise Http404()
        user = res[0]
    m = re.match(r"films/(film_[a-z0-9]+)/", path)
    if m:
        film = Film.objects.filter(public_id=m.group(1)).select_related("brand").first()
        if not film or not Membership.objects.filter(user=user, workspace=film.brand.workspace).exists():
            raise Http404()
    elif not path.startswith("brands/"):
        raise Http404()
    full = os.path.realpath(os.path.join(settings.MEDIA_ROOT, path))
    if not full.startswith(os.path.realpath(settings.MEDIA_ROOT) + os.sep):
        raise Http404()
    return _serve(request, full)


@require_GET
def oembed(request):
    url = request.GET.get("url", "")
    m = re.search(r"/(?:f|embed)/([a-z0-9]{6,16})", url)
    if not m:
        return JsonResponse({"error": "Not a product-film-ai link."}, status=404)
    film = Film.objects.filter(slug=m.group(1), deleted_at__isnull=True).exclude(visibility=Film.PRIVATE).first()
    if not film:
        return JsonResponse({"error": "Not found."}, status=404)
    try:
        maxwidth = min(int(request.GET.get("maxwidth", 960)), 1920)
    except ValueError:
        maxwidth = 960
    w, h = maxwidth, int(maxwidth * 9 / 16)
    resp = JsonResponse({
        "version": "1.0",
        "type": "video",
        "provider_name": "product-film-ai",
        "provider_url": settings.PFA_PUBLIC_URL,
        "title": film.title,
        "author_name": film.brand.name,
        "width": w,
        "height": h,
        "thumbnail_url": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg",
        "thumbnail_width": 1920,
        "thumbnail_height": 1080,
        "html": f'<iframe src="{film.embed_url}" width="{w}" height="{h}" frameborder="0" allow="fullscreen; picture-in-picture" title="{film.title}"></iframe>',
        "duration": film.published_version.duration if film.published_version else None,
    })
    resp["Access-Control-Allow-Origin"] = "*"
    return resp


@require_GET
def unfurl(request):
    """For apps that turn a pasted link into a player: no account or key needed."""
    url = request.GET.get("url", "")
    m = re.search(r"/(?:f|embed)/([a-z0-9]{6,16})", url)
    film = Film.objects.filter(slug=m.group(1), deleted_at__isnull=True).exclude(visibility=Film.PRIVATE).first() if m else None
    if not film or not film.published_version:
        resp = JsonResponse({"playable": False}, status=404)
    else:
        v = film.published_version
        resp = JsonResponse({
            "playable": True,
            "title": film.title,
            "brand": film.brand.name,
            "duration": v.duration,
            "poster": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg",
            "mp4": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/film.mp4",
            "captions": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/captions.vtt" if v.captions else None,
            "embed": film.embed_url,
            "aspectRatio": "16:9",
        })
    resp["Access-Control-Allow-Origin"] = "*"
    return resp
