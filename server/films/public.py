"""Public pages: share page, embed player, oEmbed, posters and media.

Private films need a signed-in workspace member. Unlisted and public films play for anyone
with the link. Embeds may be framed anywhere; everything else denies framing.
"""

from __future__ import annotations

import math
import mimetypes
import os
import re
import secrets
from html import escape
from urllib.parse import urlparse

from django.conf import settings
from django.db.models import Case, F, When
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotModified, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.http import http_date
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Membership

from . import dubs, guides, languages
from .models import Film, LearningPath, Version, ViewEvent

RANGE = re.compile(r"bytes=(\d*)-(\d*)")


class PrivateFilm(Exception):
    def __init__(self, film: Film):
        self.film = film


def _local_user(request):
    """In local mode (one machine, no sign-in) a request with no login acts as the local owner."""
    if request.user.is_authenticated or not settings.PFA_LOCAL_MODE:
        return request.user
    from accounts.auth import local_owner

    request.user = local_owner()
    return request.user


def _is_member(request, film: Film) -> bool:
    _local_user(request)
    return request.user.is_authenticated and Membership.objects.filter(user=request.user, workspace_id=film.brand.workspace_id).exists()


def _can_view(request, film: Film) -> bool:
    if film.deleted_at:
        return False
    if film.visibility != Film.PRIVATE:
        return True
    return _is_member(request, film)


def _film(request, slug: str, *, asset: str = "") -> Film:
    qs = Film.objects.select_related("brand", "published_version")
    if asset:
        # Seeking makes many requests. Don't deserialize the timeline, transcript and brand settings
        # for every range or still image. Only use caller-selected model fields, never a URL segment.
        qs = qs.only("deleted_at", "visibility", "slug", "brand__workspace_id", "published_version__video", f"published_version__{asset}")
    film = get_object_or_404(qs, slug=slug)
    if film.deleted_at:
        raise Http404("Not found")
    if not _can_view(request, film):
        raise PrivateFilm(film)
    return film


def _private_page(request, film: Film, embed: bool):
    resp = render(request, "films/private.html", {"film": film, "embed": embed, "web_url": settings.PFA_WEB_URL}, status=403)
    resp["X-Robots-Tag"] = "noindex"
    if embed:
        resp["Content-Security-Policy"] = "frame-ancestors *"
    return resp


def _start_seconds(film: Film, request) -> float:
    """Where playback starts: ``?s=<docs section id>`` (resolved now, so it survives re-records) or ``?t=<s>``."""
    from .services import section_start

    sid = request.GET.get("s")
    if sid and re.fullmatch(r"sec_[a-z0-9]{6,20}", sid):
        return section_start(film, sid)
    try:
        t = float(request.GET.get("t") or 0)
    except ValueError:
        return 0.0
    # The value is written into the player's script: ?t=inf or ?t=nan printed `const start = inf;`, a
    # ReferenceError that broke chapters and play counts on that page.
    return min(max(0.0, t), 86400.0) if math.isfinite(t) else 0.0


def _language(request, version):
    if version is None:
        return [], "", None
    code = request.GET.get("lang", "")
    if code not in languages.LANGUAGES:
        code = ""
    available, content = [], None
    # Keep text and voice selection in one snapshot without fetching every translated script.
    selected = Case(When(code=code, then=F("published")))
    for key, dub_id, text in version.languages.filter(published__isnull=False).order_by("code").values_list(
        "code", "published_dub", selected,
    ):
        if key in languages.LANGUAGES:
            available.append({"code": key, "label": languages.LANGUAGES[key], "dub": dub_id})
            if key == code:
                content = text
    # Old language links still open the original film after a new cut replaces it.
    return available, code if content else "", content


def _context(film: Film, embed: bool, request) -> dict:
    v = film.published_version
    start_f = _start_seconds(film, request)
    available, code, content = _language(request, v)
    dub_id = next((lang["dub"] for lang in available if lang["code"] == code), "")
    missing = bool(dub_id and not dubs.available(film, v, dub_id))
    dubbed = bool(dub_id and not missing and request.GET.get("audio") != "original")
    steps = languages.lines(v, content) if v else []
    chapters = (v.timeline or {}).get("chapters", []) if v else []
    if content:
        headings = {s["start"]: s["chapter"] for s in steps if s["chapter"]}
        chapters = [{**c, "title": headings[c["start"]]} for c in chapters if c["start"] in headings]
    identity = guides.identity(film, v)
    color = identity["primary"] or "#fb651e"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#fb651e"
    surface = "embed" if embed else "share"
    path_id = None
    if embed and request.GET.get("pfa_path"):
        path = LearningPath.objects.filter(brand_id=film.brand_id, public_id=request.GET["pfa_path"]).only("published").first()
        if not path or not path.published or film.public_id not in path.published["films"] or not v or str(v.pk) != request.GET.get("cut"):
            raise Http404()
        path_id = path.pk
    page_key = _view(request, film, surface, path_id)
    slides = guides.slides(film, v, steps) if v else []
    interactive = bool(slides and request.GET.get("tour") == "1")
    if interactive:
        ViewEvent.objects.create(film=film, version=v, kind="tour", surface=surface, page_key=page_key, learning_path_id=path_id)
    return {
        "film": film,
        "version": v,
        "page_key": page_key,
        "slides": slides, "interactive": interactive, "watch": film.share_url,
        "brand": identity["name"], "monochrome": identity["monochrome"],
        "website": film.brand.website if identity["name"] == film.brand.name else "",
        "lines": steps, "languages": available, "code": code,
        "title": content["title"] if content else film.title,
        "rtl": code in {"ar", "fa", "he", "ur"},
        "length": languages.time_label(v.duration) if v else "",
        "action": v.edits.get("cta") if v else None,
        "embed": embed,
        "start": start_f,
        "color": color,
        "public_url": settings.PFA_PUBLIC_URL,
        "web_url": settings.PFA_WEB_URL,
        "video_url": (f"/f/{film.slug}/dub/{code}/{dub_id}.mp4" if dubbed else f"/f/{film.slug}/film.mp4") if v else None,
        "dubbed": dubbed, "has_dub": bool(dub_id and not missing), "missing_dub": missing,
        "poster_url": f"/f/{film.slug}/poster.jpg",
        "captions_url": f"/f/{film.slug}/captions.vtt" if v and v.captions else None,
        "chapters_url": f"/f/{film.slug}/chapters.vtt" if v and v.chapters else None,
        "chapters": chapters,
        "badge": film.brand.badge,
        "noindex": film.visibility != Film.PUBLIC,
    }


def _referrer_host(request) -> str:
    """The Referer's host, or "" when it is not a URL (``http://[``) or holds what text cannot store."""
    try:
        host = urlparse(request.META.get("HTTP_REFERER", "")).hostname or ""
    except ValueError:
        return ""
    return host[:200] if host.isprintable() else ""


def _view(request, film: Film, surface: str, path_id=None) -> str:
    key = secrets.token_hex(16)
    ViewEvent.objects.create(film=film, version_id=film.published_version_id, kind="view", surface=surface,
                             page_key=key, referrer_host=_referrer_host(request), learning_path_id=path_id)
    Film.objects.filter(pk=film.pk).update(views=F("views") + 1)
    return key


@require_GET
def share_page(request, slug: str):
    try:
        film = _film(request, slug)
    except PrivateFilm as p:
        return _private_page(request, p.film, embed=False)
    data = _context(film, False, request)
    resp = render(request, "films/tour.html" if data["interactive"] else "films/share.html", data)
    resp["Cache-Control"] = "private, no-store"
    if film.visibility != Film.PUBLIC:
        resp["X-Robots-Tag"] = "noindex"
    return resp


@xframe_options_exempt
@require_GET
def embed_page(request, slug: str):
    try:
        film = _film(request, slug)
    except PrivateFilm as p:
        # A private film plays in no embed, not even for a signed-in member (embeds live on public pages).
        return _private_page(request, p.film, embed=True)
    if film.visibility == Film.PRIVATE:
        return _private_page(request, film, embed=True)
    data = _context(film, True, request)
    resp = render(request, "films/tour.html" if data["interactive"] else "films/embed.html", data)
    resp["Cache-Control"] = "private, no-store"
    resp["Content-Security-Policy"] = "frame-ancestors *"
    resp["X-Robots-Tag"] = "noindex"
    return resp


def _norm_page(url: str) -> tuple[str, str]:
    """(host+path, path) without query, fragment, index.html or a trailing slash."""
    try:
        p = urlparse(url or "")
    except ValueError:  # "http://[": not a URL, so no page of the docs
        return ("", "")
    path = re.sub(r"(/index\.html?)$", "", p.path or "/").rstrip("/") or "/"
    return (f"{(p.hostname or '').lower()}{path}", path)


@require_GET
def embed_placements(request):
    """For embed.js: the players to place on one docs page, by heading. Public (keyed by the brand's embed key)."""
    from accounts.models import Brand

    from .models import DocsSection

    key = request.GET.get("key", "")
    brand = Brand.objects.filter(embed_key=key).first() if re.fullmatch(r"pk_[a-z0-9]{10,40}", key) else None
    if not brand:
        resp = JsonResponse({"error": "Unknown key."}, status=404)
        resp["Access-Control-Allow-Origin"] = "*"
        return resp
    full, path = _norm_page(request.GET.get("url", ""))
    out = []
    for s in DocsSection.objects.filter(source__brand=brand, removed=False).prefetch_related("films").order_by("order"):
        s_full, s_path = _norm_page(s.page_url)
        if s_full != full and s_path != path:
            continue
        films = [f for f in s.films.all() if f.deleted_at is None and f.published_version_id and f.visibility != Film.PRIVATE]
        if not films:
            continue
        film = max(films, key=lambda f: f.updated_at)
        out.append({"heading": s.heading, "anchor": s.anchor, "section": s.public_id, "film": film.public_id,
                    "title": film.title, "embed": f"{film.embed_url}?s={s.public_id}"})
    resp = JsonResponse({"placements": out})
    resp["Access-Control-Allow-Origin"] = "*"
    resp["Cache-Control"] = "public, max-age=60"
    return resp


EMBED_JS = r"""/* product-film-ai docs embeds: one script tag places each film under its heading and keeps it current. */
(function () {
  var me = document.currentScript; if (!me) return;
  var key = me.getAttribute("data-key"), base = me.src.replace(/\/embed\.js.*$/, "");
  function norm(t) { return (t || "").replace(/\s+/g, " ").replace(/[#¶]+$/, "").trim().toLowerCase(); }
  function place(list) {
    var heads = Array.prototype.slice.call(document.querySelectorAll("h1,h2,h3,h4"));
    list.forEach(function (p) {
      if (document.querySelector('iframe[data-pfa-section="' + p.section + '"]')) return;
      var h = (p.anchor && document.getElementById(p.anchor)) || heads.filter(function (x) { return norm(x.textContent) === norm(p.heading); })[0];
      if (!h) return;
      if (h.nextElementSibling && h.nextElementSibling.querySelector && h.nextElementSibling.querySelector('iframe[src*="/embed/"]')) return;
      var wrap = document.createElement("div");
      wrap.style.cssText = "margin:12px 0 20px";
      var f = document.createElement("iframe");
      f.src = p.embed; f.title = p.title; f.loading = "lazy"; f.allowFullscreen = true;
      f.setAttribute("allow", "autoplay; fullscreen; picture-in-picture");
      f.setAttribute("data-pfa-section", p.section);
      f.style.cssText = "width:100%;aspect-ratio:16/9;border:0;border-radius:12px";
      wrap.appendChild(f); h.parentNode.insertBefore(wrap, h.nextSibling);
    });
  }
  function run() {
    fetch(base + "/embed/placements?key=" + encodeURIComponent(key) + "&url=" + encodeURIComponent(location.href))
      .then(function (r) { return r.ok ? r.json() : { placements: [] }; })
      .then(function (d) { place(d.placements || []); })
      .catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run); else run();
  // Single-page docs (Docusaurus, Mintlify...): place again after client-side navigation.
  var last = location.href;
  setInterval(function () { if (location.href !== last) { last = location.href; setTimeout(run, 400); } }, 800);
})();
"""


@require_GET
def embed_js(request):
    resp = HttpResponse(EMBED_JS, content_type="application/javascript; charset=utf-8")
    resp["Access-Control-Allow-Origin"] = "*"
    resp["Cache-Control"] = "public, max-age=300"
    return resp


@csrf_exempt
@require_POST
def event(request, slug: str):
    try:
        film = _film(request, slug)
    except PrivateFilm:
        raise Http404() from None
    kind = request.GET.get("k")
    key = request.GET.get("page", "")
    if not film.published_version_id or kind not in ("play", "complete", "reach", "action", "tour_end"):
        return HttpResponse(status=204)
    if not key and kind in ("play", "complete"):
        # Older players can still report lifetime totals, without cut attribution.
        ViewEvent.objects.create(film=film, kind=kind, surface="embed" if request.GET.get("s") == "embed" else "share")
        return HttpResponse(status=204)
    if not re.fullmatch("[a-f0-9]{32}", key):
        return HttpResponse(status=204)
    page = ViewEvent.objects.filter(film=film, version_id=film.published_version_id, kind="view", page_key=key).first()
    if not page:
        return HttpResponse(status=204)
    beat_id = request.GET.get("beat", "") if kind == "reach" else ""
    if kind == "reach" and beat_id not in {line["id"] for line in languages.lines(film.published_version)}:
        return HttpResponse(status=204)
    if kind == "tour_end" and not ViewEvent.objects.filter(page_key=key, kind="tour", film=film, version_id=page.version_id).exists():
        return HttpResponse(status=204)
    if kind == "action" and not film.published_version.edits.get("cta"):
        return HttpResponse(status=204)
    attrs = dict(film=film, version_id=page.version_id, page_key=key, surface=page.surface, learning_path_id=page.learning_path_id)
    # A reach can arrive before the play beacon, especially on short films.
    if kind in ("reach", "complete"):
        ViewEvent.objects.get_or_create(**attrs, kind="play")
    ViewEvent.objects.get_or_create(**attrs, kind=kind, beat_id=beat_id)
    return HttpResponse(status=204)


def _range_chunks(path, start, length):
    with open(path, "rb") as fh:
        fh.seek(start)
        while length:
            data = fh.read(min(length, 256 * 1024))
            if not data:
                return
            yield data
            length -= len(data)


def _serve(request, path: str, content_type: str | None = None):
    """Serve a media file with HTTP Range support (needed for video seeking)."""
    if not path or not os.path.exists(path):
        raise Http404()
    size = os.path.getsize(path)
    mtime = os.path.getmtime(path)
    ctype = content_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
    etag = f'"{os.stat(path).st_mtime_ns}-{size}"'
    if request.headers.get("If-None-Match") == etag:
        return HttpResponseNotModified(headers={"Cache-Control": "private, no-cache", "ETag": etag})
    rng = request.headers.get("Range")
    m = RANGE.fullmatch(rng.strip()) if rng else None
    if m and (m.group(1) or m.group(2)):
        if max(map(len, m.groups())) > 20:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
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
        length = end - start + 1
        chunks = _range_chunks(path, start, length)
        if length > 256 * 1024:
            resp = StreamingHttpResponse(chunks, status=206, content_type=ctype)
        else:
            resp = HttpResponse(chunks, status=206, content_type=ctype)
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(length)
    else:
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["Content-Length"] = str(size)
    resp["Accept-Ranges"] = "bytes"
    resp["ETag"] = etag
    resp["Last-Modified"] = http_date(mtime)
    resp["Cache-Control"] = "private, no-cache"
    return resp


@require_GET
def guide(request, slug: str):
    try:
        film = _film(request, slug)
    except PrivateFilm as p:
        return _private_page(request, p.film, embed=False)
    version = film.published_version
    if not version:
        raise Http404()
    available, code, content = _language(request, version)
    data = guides.context(film, version, code, content)
    response = render(request, "films/guide.html", {**data, "languages": available})
    response["Cache-Control"] = "private, no-store"
    if film.visibility != Film.PUBLIC:
        response["X-Robots-Tag"] = "noindex"
    ViewEvent.objects.create(film=film, version=version, kind="guide", surface="guide", referrer_host=_referrer_host(request))
    return response


@require_GET
def guide_image(request, slug: str, version_id: int, number: int, tour=False):
    try:
        film = _film(request, slug, asset="guide_images")
    except PrivateFilm:
        raise Http404() from None
    v = film.published_version
    key = f"tour-{number}" if tour else str(number)
    if not v or v.pk != version_id or key not in v.guide_images:
        raise Http404()
    return _serve(request, v.video.storage.path(v.guide_images[key]), "image/jpeg")


def social_subtitles(request, version: Version, *, srt: bool, public=False):
    """Build subtitles from this cut's actual frame range, including clipped edge cues."""
    if not version.social_clip or not version.timeline.get("social"):
        raise Http404()
    code = request.GET.get("lang", "")
    content = languages.released(version, code)
    if code and not content:
        raise Http404()
    response = HttpResponse(languages.subtitle_text(version, content, srt=srt, social=True),
                            content_type="application/x-subrip; charset=utf-8" if srt else "text/vtt; charset=utf-8")
    response["Cache-Control"] = "private, no-store"
    if public:
        response["Access-Control-Allow-Origin"] = "*"
    if srt or request.GET.get("download"):
        filename = f"v{version.number}-{code or 'original'}.social.{'srt' if srt else 'vtt'}"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@require_GET
def dub_asset(request, slug: str, code: str, dub_id: str):
    try:
        film = _film(request, slug, asset="video")
    except PrivateFilm:
        raise Http404() from None
    v = film.published_version
    if not v or code not in languages.LANGUAGES or not re.fullmatch("[a-f0-9]{32}", dub_id):
        raise Http404()
    if not v.languages.filter(code=code, published__isnull=False, published_dub=dub_id).exists():
        raise Http404()
    response = _serve(request, v.video.storage.path(dubs.filename(film, v.pk, dub_id)), "video/mp4")
    if film.visibility != Film.PRIVATE:
        response["Access-Control-Allow-Origin"] = "*"
    if request.GET.get("download"):
        response["Content-Disposition"] = f'attachment; filename="{film.slug}-{code}.mp4"'
    return response


@require_GET
def film_asset(request, slug: str, name: str):
    field = {"film.mp4": "video", "captions.vtt": "captions", "chapters.vtt": "chapters", "social.mp4": "social_clip",
             "preview.gif": "preview_gif", "poster.jpg": "poster"}.get(name)
    try:
        film = _film(request, slug, asset=field or "")
    except PrivateFilm:
        raise Http404()
    v = film.published_version
    if name == "poster.jpg":
        if v and v.poster:
            return _serve(request, v.poster.path, "image/jpeg")
        # A newer take may still be under review. Its artwork must not replace a missing live poster.
        t = v.take if v else film.latest_take
        return _serve(request, t.poster.path if t and t.poster else "", "image/jpeg")
    if not v:
        raise Http404()
    if name in {"social.vtt", "social.srt"}:
        return social_subtitles(request, v, srt=name == "social.srt", public=film.visibility != Film.PRIVATE)
    code = request.GET.get("lang", "")
    if name in {"transcript.txt", "captions.vtt", "captions.srt"}:
        content = languages.released(v, code)
        if code and not content:
            raise Http404()
        if name == "captions.srt" or (name == "captions.vtt" and content):
            srt = name == "captions.srt"
            response = HttpResponse(languages.subtitle_text(v, content, srt=srt, player=request.GET.get("player") == "1"),
                                    content_type="application/x-subrip; charset=utf-8" if srt else "text/vtt; charset=utf-8")
            response["Cache-Control"] = "private, no-store"
            if srt or request.GET.get("download"):
                response["Content-Disposition"] = f'attachment; filename="{film.slug}-{code or "original"}.{name[-3:]}"'
            if film.visibility != Film.PRIVATE:
                response["Access-Control-Allow-Origin"] = "*"
            return response
    if name == "transcript.txt":
        lines = [f"{line['time']}  {line['text']}" for line in languages.lines(v, content)]
        return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{film.slug}.txt"', "Cache-Control": "private, no-store"})
    if not field:
        raise Http404()
    f = getattr(v, field)
    if not f:
        raise Http404()
    ctype = {"captions": "text/vtt", "chapters": "text/vtt"}.get(field)
    resp = _serve(request, f.path, ctype)
    if film.visibility != Film.PRIVATE:
        resp["Access-Control-Allow-Origin"] = "*"
    if name == "film.mp4" and request.GET.get("download"):
        resp["Content-Disposition"] = f'attachment; filename="{film.slug}.mp4"'
    return resp


@require_GET
def media(request, path: str):
    """Media for signed-in members (studio previews, takes, booth recordings)."""
    if not request.headers.get("Authorization"):
        _local_user(request)
    if not request.user.is_authenticated and not request.headers.get("Authorization"):
        raise Http404()
    from rest_framework.exceptions import APIException
    from rest_framework.request import Request

    from accounts.auth import BearerTokenAuthentication

    user, tok = request.user, None
    if not user.is_authenticated:
        try:
            res = BearerTokenAuthentication().authenticate(Request(request))
        except APIException:  # unknown, revoked or CI-only token: no media, and never a 500
            raise Http404() from None
        if not res:
            raise Http404()
        user, tok = res
    # Authorise the file the path resolves to, never the path as written: "brands/../films/<id>/..."
    # must not pass as a brand file.
    root = os.path.realpath(settings.MEDIA_ROOT)
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(root + os.sep):
        raise Http404()
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    if "/dubs/" in rel.casefold():
        raise Http404()  # Dub media requires a current language track and its workspace permissions.
    m = re.match(r"films/(film_[a-z0-9]+)/", rel)
    if m:
        film = Film.objects.filter(public_id=m.group(1)).select_related("brand").first()
        brand = film.brand if film else None
    elif rel.startswith("brands/"):
        from accounts.models import Brand

        brand = Brand.objects.filter(logo=rel).first()
    else:
        brand = None
    if not brand or not Membership.objects.filter(user=user, workspace_id=brand.workspace_id).exists():
        raise Http404()
    if tok and tok.brand_id and tok.brand_id != brand.id:
        raise Http404()  # a brand-scoped token (a prompt's capture token) sees its own brand only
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
    try:
        maxheight = int(request.GET.get("maxheight", 0))
    except ValueError:
        maxheight = 0
    if maxheight and h > maxheight:
        h = maxheight
        w = int(h * 16 / 9)
    sec = re.search(r"[?&]s=(sec_[a-z0-9]{6,20})", url)
    src = film.embed_url + (f"?s={sec.group(1)}" if sec else "")
    resp = JsonResponse({
        "version": "1.0",
        "type": "video",
        "provider_name": "product-film-ai",
        "provider_url": settings.PFA_PUBLIC_URL,
        "title": film.title,
        "author_name": guides.identity(film, film.published_version)["name"],
        "width": w,
        "height": h,
        "thumbnail_url": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg",
        "thumbnail_width": 1920,
        "thumbnail_height": 1080,
        "html": f'<iframe src="{src}" width="{w}" height="{h}" frameborder="0" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen title="{escape(film.title, quote=True)}"></iframe>',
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
            "brand": guides.identity(film, v)["name"],
            "duration": v.duration,
            "poster": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg",
            "mp4": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/film.mp4",
            "captions": f"{settings.PFA_PUBLIC_URL}/f/{film.slug}/captions.vtt" if v.captions else None,
            "embed": film.embed_url,
            "aspectRatio": "16:9",
        })
    resp["Access-Control-Allow-Origin"] = "*"
    return resp
