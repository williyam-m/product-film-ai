from __future__ import annotations

from django.conf import settings
from rest_framework import serializers

from pfa.direction import product_name
from pfa.manifest import max_trim

from .models import Comment, DocsSection, DocsSource, Feature, Film, Post, RecordRequest, Runner, RunnerJob, Take, Version


def _url(f) -> str | None:
    try:
        return f"{settings.PFA_PUBLIC_URL}{f.url}" if f else None
    except ValueError:
        return None


class VersionSerializer(serializers.ModelSerializer):
    title = serializers.SerializerMethodField()
    video_url = serializers.SerializerMethodField()
    poster_url = serializers.SerializerMethodField()
    captions_url = serializers.SerializerMethodField()
    chapters_url = serializers.SerializerMethodField()
    social_url = serializers.SerializerMethodField()
    gif_url = serializers.SerializerMethodField()
    take_number = serializers.IntegerField(source="take.number", read_only=True)

    class Meta:
        model = Version
        fields = [
            "id", "number", "take_number", "title", "status", "progress", "stage", "error", "edits", "style", "duration",
            "timeline", "awaiting_publish", "voice_seconds", "video_url", "poster_url", "captions_url", "chapters_url",
            "social_url", "gif_url", "created_at", "finished_at",
        ]

    def get_title(self, o):
        return o.edits.get("title") or o.take.manifest.get("title", "")

    def get_video_url(self, o):
        return _url(o.video)

    def get_poster_url(self, o):
        return _url(o.poster)

    def get_captions_url(self, o):
        return _url(o.captions)

    def get_chapters_url(self, o):
        return _url(o.chapters)

    def get_social_url(self, o):
        return _url(o.social_clip)

    def get_gif_url(self, o):
        return _url(o.preview_gif)


class TakeSerializer(serializers.ModelSerializer):
    footage_url = serializers.SerializerMethodField()
    poster_url = serializers.SerializerMethodField()
    beats = serializers.SerializerMethodField()
    product_name = serializers.SerializerMethodField()

    title = serializers.CharField(source="manifest.title", read_only=True)
    kind = serializers.CharField(source="manifest.kind", read_only=True)
    kicker = serializers.CharField(source="manifest.kicker", read_only=True)
    subtitle = serializers.CharField(source="manifest.subtitle", read_only=True)
    cta = serializers.JSONField(source="manifest.cta", read_only=True)

    class Meta:
        model = Take
        fields = ["id", "number", "footage_seconds", "git_commit", "token_kind", "confirmation_code", "footage_url",
                  "poster_url", "beats", "product_name", "created_at", "title", "kind", "kicker", "subtitle", "cta"]

    def get_product_name(self, o):
        return product_name(o.manifest, o.film.brand.name)

    def get_footage_url(self, o):
        return _url(o.footage)

    def get_poster_url(self, o):
        return _url(o.poster)

    def get_beats(self, o):
        out = []
        for b in o.manifest.get("beats", []):
            out.append({k: b.get(k) for k in ("id", "say", "caption", "payoff", "chapter", "callout", "docs_section",
                                               "url_path", "footage_start", "footage_end")}
                       | {"max_trim": max_trim(b, o.manifest.get("fps", 30)),
                          "steps": [{"action": s.get("action"), "intent": s.get("intent")} for s in b.get("steps", [])]})
        return out


class FeatureSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    films = serializers.SerializerMethodField()

    class Meta:
        model = Feature
        fields = ["id", "title", "description", "routes", "source", "external_ref", "films", "created_at"]

    def get_films(self, o):
        return [{"id": f.public_id, "title": f.title, "status": _film_status(f)} for f in o.films.filter(deleted_at__isnull=True)]

    def validate_routes(self, v):
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise serializers.ValidationError("routes must be a list of strings")
        return v[:20]


def _film_status(f: Film) -> str:
    lv = f.latest_version
    if lv and lv.status in (Version.QUEUED, Version.RENDERING):
        return "rendering"
    if lv and lv.status == Version.FAILED:
        return "failed"
    if lv and lv.awaiting_publish:
        return "awaiting_publish"
    if f.published_version_id:
        return "stale" if f.stale else "ready"
    return "draft"


class FilmListSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    cut = serializers.IntegerField(source="published_version_id", read_only=True)
    status = serializers.SerializerMethodField()
    published = serializers.SerializerMethodField()
    comments_open = serializers.IntegerField(read_only=True)
    poster_url = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()
    share_url = serializers.CharField(read_only=True)
    studio_url = serializers.CharField(read_only=True)
    brand = serializers.IntegerField(source="brand_id", read_only=True)

    class Meta:
        model = Film
        fields = ["id", "slug", "title", "kind", "brand", "visibility", "published", "comments_open", "status", "progress", "stale", "poster_url",
                  "cut", "duration", "share_url", "studio_url", "views", "created_at", "updated_at", "deleted_at"]

    def get_published(self, o):
        return o.published_version_id is not None

    def get_status(self, o):
        return _film_status(o)

    def _v(self, o):
        return o.published_version or o.latest_version

    def get_poster_url(self, o):
        v = self._v(o)
        if v and v.poster:
            return _url(v.poster)
        t = o._library_take if hasattr(o, "_library_take") else o.latest_take
        return _url(t.poster) if t else None

    def get_duration(self, o):
        v = self._v(o)
        return v.duration if v else 0

    def get_progress(self, o):
        v = o.latest_version
        return {"status": v.status, "progress": v.progress, "stage": v.stage, "error": v.error} if v else None


class FilmDetailSerializer(FilmListSerializer):
    published_version = VersionSerializer(read_only=True)
    latest_version = serializers.SerializerMethodField()
    latest_take = serializers.SerializerMethodField()
    features = FeatureSerializer(many=True, read_only=True)
    docs_sections = serializers.SerializerMethodField()
    embed_url = serializers.CharField(read_only=True)
    embed_html = serializers.SerializerMethodField()
    booth = serializers.SerializerMethodField()

    class Meta(FilmListSerializer.Meta):
        fields = FilmListSerializer.Meta.fields + [
            "published_version", "latest_version", "latest_take", "features", "docs_sections", "watch_paths",
            "stale_reasons", "embed_url", "embed_html", "booth",
        ]

    def get_latest_version(self, o):
        v = o.latest_version
        return VersionSerializer(v).data if v else None

    def get_latest_take(self, o):
        t = o.latest_take
        return TakeSerializer(t).data if t else None

    def get_docs_sections(self, o):
        return [{"id": s.public_id, "heading": s.heading, "page_url": s.page_url} for s in o.docs_sections.all()]

    def get_embed_html(self, o):
        return embed_html(o)

    def get_booth(self, o):
        t = o.latest_take
        if not t:
            return []
        return [{"id": vt.id, "beat_id": vt.beat_id, "camera": vt.has_camera, "url": _url(vt.media)}
                for vt in t.voice_takes.order_by("created_at")]


EMBED_FORMATS = ("mdx", "html", "gitbook", "markdown", "link")


def embed_snippet(film: Film, fmt: str = "html", section_id: str | None = None) -> str:
    """One embed in the form a docs platform takes.

    A docs section's embed opens at the section's first narrated line. It names the section
    (``?s=sec_...``), never a timestamp, so it still opens at the right line after a re-record.
    """
    from html import escape

    url = film.embed_url + (f"?s={section_id}" if section_id else "")
    title = escape(film.title, quote=True)
    if fmt == "mdx":
        # MDX takes a style object; an HTML style string breaks the page when it renders.
        return (f'<iframe src="{url}" title="{title}" style={{{{ width: "100%", aspectRatio: "16 / 9", border: 0, '
                f'borderRadius: 12 }}}} allow="autoplay; fullscreen; picture-in-picture" allowFullScreen loading="lazy" />')
    if fmt == "html":
        return (f'<iframe src="{url}" title="{title}" style="width:100%;aspect-ratio:16/9;border:0;border-radius:12px" '
                f'allow="autoplay; fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe>')
    if fmt == "gitbook":
        return f'{{% embed url="{film.share_url}" %}}'
    if fmt == "markdown":
        return f"[![{film.title}]({settings.PFA_PUBLIC_URL}/f/{film.slug}/poster.jpg)]({film.share_url})"
    return film.share_url


def embed_html(film: Film) -> str:
    return embed_snippet(film, "html")


class CommentSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    author = serializers.SerializerMethodField()
    replies = serializers.SerializerMethodField()
    version = serializers.IntegerField(source="version_id", read_only=True)

    class Meta:
        model = Comment
        fields = ["id", "version", "t", "x", "y", "beat_id", "line", "body", "author", "by_agent", "sent_to_agent",
                  "resolved", "replies", "created_at"]

    def get_author(self, o):
        if o.by_agent:
            return o.by_agent
        return (o.author.first_name or o.author.email) if o.author else "someone"

    def get_replies(self, o):
        return CommentSerializer(o.replies.all().order_by("created_at"), many=True).data if o.parent_id is None else []


class DocsSourceSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    sections = serializers.SerializerMethodField()

    class Meta:
        model = DocsSource
        fields = ["id", "url", "platform", "status", "error", "pages_read", "last_read_at", "sections", "created_at"]
        read_only_fields = ["status", "error", "pages_read", "last_read_at"]

    def get_sections(self, o):
        qs = o.sections.filter(removed=False)
        return {"total": qs.count(), "show_action": qs.filter(shows_action=True).count(),
                "with_film": qs.filter(films__isnull=False, films__deleted_at__isnull=True).distinct().count()}


class DocsSectionSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    films = serializers.SerializerMethodField()

    class Meta:
        model = DocsSection
        fields = ["id", "page_url", "page_title", "heading", "anchor", "text", "shows_action", "changed_at", "films"]

    def get_films(self, o):
        return [{"id": f.public_id, "title": f.title, "status": _film_status(f)} for f in o.films.filter(deleted_at__isnull=True)]


class RecordRequestSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    film = serializers.CharField(source="film.public_id", read_only=True, default=None)
    film_title = serializers.CharField(source="film.title", read_only=True, default=None)
    features = serializers.SerializerMethodField()

    class Meta:
        model = RecordRequest
        fields = ["id", "film", "film_title", "features", "source", "pull_request", "agent", "state", "reason", "note",
                  "check_summary", "instructions", "created_at", "updated_at"]

    def get_features(self, o):
        return [f.title for f in o.features.all()]


class RunnerSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    online = serializers.BooleanField(read_only=True)

    class Meta:
        model = Runner
        fields = ["id", "name", "agents", "repos", "remotes", "enabled", "online", "last_seen"]


class RunnerJobSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    runner = serializers.CharField(source="runner.public_id", read_only=True)
    runner_name = serializers.CharField(source="runner.name", read_only=True)
    film = serializers.CharField(source="film.public_id", read_only=True, default=None)
    request = serializers.CharField(source="request.public_id", read_only=True)
    source = serializers.CharField(source="request.source", read_only=True)
    pull_request = serializers.JSONField(source="request.pull_request", read_only=True)
    studio_url = serializers.SerializerMethodField()
    share_url = serializers.SerializerMethodField()
    prompt = serializers.SerializerMethodField()
    log = serializers.SerializerMethodField()

    class Meta:
        model = RunnerJob
        fields = ["id", "runner", "runner_name", "agent", "repo", "status", "step", "error", "film", "request", "source",
                  "pull_request", "studio_url", "share_url", "prompt", "log", "created_at", "updated_at", "started_at",
                  "finished_at"]

    def get_studio_url(self, o):
        return o.film.studio_url if o.film else None

    def get_share_url(self, o):
        return o.film.share_url if o.film and o.film.published_version_id else None

    def get_prompt(self, o):
        return (self.context or {}).get("prompt")

    def get_log(self, o):
        # The full log only on a single job (it can be 20 KB); lists carry the last lines.
        return o.log if (self.context or {}).get("log") else o.log[-600:]


class PostSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="public_id", read_only=True)
    film = serializers.CharField(source="film.public_id", read_only=True)
    film_title = serializers.CharField(source="film.title", read_only=True)

    class Meta:
        model = Post
        fields = ["id", "film", "film_title", "platform", "account", "text", "scheduled_at", "status", "error",
                  "written_by", "created_at", "sent_at"]
        read_only_fields = ["status", "error", "sent_at", "written_by"]

    def validate_platform(self, v):
        if v not in ("x", "linkedin", "bluesky", "mastodon"):
            raise serializers.ValidationError("x, linkedin, bluesky or mastodon")
        return v

    def validate(self, attrs):
        limits = {"x": 280, "bluesky": 300, "mastodon": 500, "linkedin": 3000}
        p = attrs.get("platform") or getattr(self.instance, "platform", "x")
        text = attrs.get("text", getattr(self.instance, "text", ""))
        if len(text) > limits[p]:
            raise serializers.ValidationError({"text": f"{p} posts are at most {limits[p]} characters."})
        return attrs
