"""Films, takes, versions and everything around them.

* A **Film** is one product or feature film: its share link and embeds never change.
* A **Take** is footage a coding agent recorded and uploaded (manifest + raw footage).
* A **Version** is one render of a take with a set of edits. Re-recording makes a new
  take; editing makes a new version of the same take. The film plays its published version.
"""

from __future__ import annotations

import string

from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.models import ApiToken, Brand, random_id


def film_slug() -> str:
    return random_id(8, string.ascii_lowercase + string.digits)


def film_public_id() -> str:
    return "film_" + random_id(10)


class Feature(models.Model):
    """Something the product does that deserves a film."""

    MANUAL, DOCS, GITHUB, AGENT = "manual", "docs", "github", "agent"

    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="features")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    routes = models.JSONField(default=list, blank=True, help_text="Likely app routes, e.g. ['/invoices/new'].")
    source = models.CharField(max_length=10, default=MANUAL)
    external_ref = models.CharField(max_length=200, blank=True, help_text="PR URL, docs URL...")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "feat_" + random_id(10)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.title


class DocsSource(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="docs_sources")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    url = models.URLField()
    platform = models.CharField(max_length=20, default="website")  # website | mintlify | gitbook | docusaurus
    status = models.CharField(max_length=20, default="queued")
    error = models.CharField(max_length=300, blank=True)
    pages_read = models.PositiveIntegerField(default=0)
    last_read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "docs_" + random_id(10)
        super().save(*args, **kwargs)


class DocsSection(models.Model):
    source = models.ForeignKey(DocsSource, on_delete=models.CASCADE, related_name="sections")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    page_url = models.URLField(max_length=500)
    page_title = models.CharField(max_length=300)
    heading = models.CharField(max_length=300)
    anchor = models.CharField(max_length=200, blank=True)
    text = models.TextField(blank=True)
    text_hash = models.CharField(max_length=64)
    shows_action = models.BooleanField(default=False, help_text="Describes something being done in the app.")
    shows_action_override = models.BooleanField(
        null=True, blank=True, help_text="A person's call on shows_action; survives re-reads of the docs."
    )
    page_index = models.PositiveIntegerField(default=0, help_text="The page's position in the docs' own order.")
    order = models.PositiveIntegerField(default=0)
    changed_at = models.DateTimeField(default=timezone.now)
    previous_text = models.TextField(blank=True)
    removed = models.BooleanField(default=False)

    class Meta:
        ordering = ["page_url", "order"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "sec_" + random_id(10)
        super().save(*args, **kwargs)


class Film(models.Model):
    PRIVATE, UNLISTED, PUBLIC = "private", "unlisted", "public"
    VISIBILITY = [(PRIVATE, "Private (workspace only)"), (UNLISTED, "Anyone with the link"), (PUBLIC, "Public")]

    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="films")
    public_id = models.CharField(max_length=24, unique=True, default=film_public_id)
    slug = models.CharField(max_length=16, unique=True, default=film_slug)
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, default="web")
    visibility = models.CharField(max_length=10, choices=VISIBILITY, default=UNLISTED)
    features = models.ManyToManyField(Feature, blank=True, related_name="films")
    docs_sections = models.ManyToManyField(DocsSection, blank=True, related_name="films")
    watch_paths = models.JSONField(default=list, blank=True)
    published_version = models.ForeignKey("Version", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stale = models.BooleanField(default=False)
    stale_reasons = models.JSONField(default=list, blank=True)
    stale_checked_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return self.title

    @property
    def share_url(self) -> str:
        return f"{settings.PFA_PUBLIC_URL}/f/{self.slug}"

    @property
    def embed_url(self) -> str:
        return f"{settings.PFA_PUBLIC_URL}/embed/{self.slug}"

    @property
    def studio_url(self) -> str:
        return f"{settings.PFA_WEB_URL}/studio/{self.public_id}"

    @property
    def latest_take(self) -> Take | None:
        return self.takes.order_by("-number").first()

    @property
    def latest_version(self) -> Version | None:
        if hasattr(self, "_library_version"):
            return self._library_version
        return Version.objects.filter(take__film=self).order_by("-id").first()


def take_path(instance: Take, filename: str) -> str:
    return f"films/{instance.film.public_id}/takes/{instance.number}/{filename}"


class Take(models.Model):
    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name="takes")
    number = models.PositiveIntegerField()
    manifest = models.JSONField()
    footage = models.FileField(upload_to=take_path)
    poster = models.FileField(upload_to=take_path)
    confirmation_code = models.CharField(max_length=12)
    footage_seconds = models.FloatField(default=0)
    git_commit = models.CharField(max_length=40, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    token_kind = models.CharField(max_length=10, default=ApiToken.PERSONAL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("film", "number")]
        ordering = ["-number"]


def version_path(instance: Version, filename: str) -> str:
    return f"films/{instance.take.film.public_id}/versions/{instance.pk or 'new'}/{filename}"


class Version(models.Model):
    QUEUED, RENDERING, READY, FAILED = "queued", "rendering", "ready", "failed"

    take = models.ForeignKey(Take, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField(default=1)
    edits = models.JSONField(default=dict, blank=True)
    style = models.JSONField(default=dict, blank=True, help_text="Resolved brand style at render time.")
    status = models.CharField(max_length=10, default=QUEUED)
    progress = models.FloatField(default=0)
    stage = models.CharField(max_length=60, blank=True)
    error = models.TextField(blank=True)
    workflow_id = models.CharField(max_length=120, blank=True)
    video = models.FileField(upload_to=version_path, blank=True)
    poster = models.FileField(upload_to=version_path, blank=True)
    captions = models.FileField(upload_to=version_path, blank=True)
    chapters = models.FileField(upload_to=version_path, blank=True)
    social_clip = models.FileField(upload_to=version_path, blank=True)
    preview_gif = models.FileField(upload_to=version_path, blank=True)
    duration = models.FloatField(default=0)
    timeline = models.JSONField(default=dict, blank=True, help_text="Where each beat/line/chapter lands in the film.")
    guide_images = models.JSONField(default=dict, blank=True, editable=False)
    transcript_text = models.TextField(blank=True, editable=False)
    awaiting_publish = models.BooleanField(default=False)
    voice_seconds = models.FloatField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if not fields or "timeline" in fields:
            self.transcript_text = "\n".join(
                text for s in (self.timeline or {}).get("segments", []) if s.get("kind") == "beat"
                for text in (s.get("chapter"), s.get("say"), s.get("caption")) if isinstance(text, str)
            ).casefold()
            if fields:
                kwargs["update_fields"] = [*fields, "transcript_text"]
        super().save(*args, **kwargs)

    @property
    def film(self) -> Film:
        return self.take.film


class LanguageTrack(models.Model):
    """An editor can keep revising a translation without changing its released captions."""

    version = models.ForeignKey(Version, on_delete=models.CASCADE, related_name="languages")
    code = models.CharField(max_length=12)
    revision = models.PositiveIntegerField(default=0)
    draft = models.JSONField(default=dict)
    published = models.JSONField(null=True, blank=True)
    # A job belongs to the draft lines. Only an explicit release can switch the viewer's audio.
    dub = models.JSONField(default=dict, blank=True)
    published_dub = models.CharField(max_length=32, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("version", "code"), name="one_language_per_cut")]


def voice_take_path(instance: VoiceTake, filename: str) -> str:
    return f"films/{instance.film.public_id}/booth/{random_id(8)}-{filename}"


class VoiceTake(models.Model):
    """A line read in the booth: the person's own voice (and optionally camera)."""

    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name="voice_takes")
    take = models.ForeignKey(Take, on_delete=models.CASCADE, related_name="voice_takes")
    beat_id = models.CharField(max_length=10)
    media = models.FileField(upload_to=voice_take_path)
    has_camera = models.BooleanField(default=False)
    duration = models.FloatField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)


class Comment(models.Model):
    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name="comments")
    version = models.ForeignKey(Version, null=True, on_delete=models.SET_NULL, related_name="comments")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    t = models.FloatField(default=0, help_text="Seconds into the version.")
    x = models.FloatField(null=True, blank=True)
    y = models.FloatField(null=True, blank=True)
    beat_id = models.CharField(max_length=10, blank=True)
    line = models.TextField(blank=True, help_text="The line being narrated at t.")
    body = models.TextField(max_length=4000)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    by_agent = models.CharField(max_length=40, blank=True)
    sent_to_agent = models.BooleanField(default=False)
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    seq = models.BigIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "cmt_" + random_id(10)
        if not self.seq:
            self.seq = int(timezone.now().timestamp() * 1_000_000)
        super().save(*args, **kwargs)


class AgentWatch(models.Model):
    """Shows the team that a coding agent is watching a film's comments."""

    film = models.OneToOneField(Film, on_delete=models.CASCADE, related_name="agent_watch")
    agent = models.CharField(max_length=40, blank=True)
    last_seen = models.DateTimeField(default=timezone.now)


class RecordRequest(models.Model):
    """A Record prompt handed to a coding agent, and what the agent says about it."""

    CONTINUING, WAITING, BLOCKED, DONE = "continuing", "waiting", "blocked", "done"
    REASONS = [
        "needs_ok_on_check", "question", "cant_start_app", "missing_tool", "not_product_repo",
        "needs_login_or_data", "needs_restart", "server_refused", "nothing_to_show", "other",
    ]

    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="record_requests")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    film = models.ForeignKey(Film, null=True, blank=True, on_delete=models.SET_NULL, related_name="record_requests")
    features = models.ManyToManyField(Feature, blank=True)
    docs_sections = models.ManyToManyField(DocsSection, blank=True)
    token = models.ForeignKey(ApiToken, null=True, blank=True, on_delete=models.SET_NULL)
    instructions = models.TextField(blank=True)
    brief = models.JSONField(default=dict, blank=True)
    PROMPT, RUNNER, AUTO, GITHUB = "prompt", "runner", "auto", "github"
    source = models.CharField(max_length=10, default=PROMPT, help_text="prompt | runner | auto (auto-refresh) | github")
    pull_request = models.JSONField(default=dict, blank=True, help_text="{number, title, url, mergeCommit, repo, body}")
    auto_publish = models.BooleanField(default=False, help_text="A re-record from this request publishes as soon as it is ready.")
    agent = models.CharField(max_length=40, blank=True)
    state = models.CharField(max_length=12, default="")
    reason = models.CharField(max_length=30, blank=True)
    note = models.CharField(max_length=600, blank=True)
    check_summary = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "req_" + random_id(10)
        super().save(*args, **kwargs)


class Runner(models.Model):
    """A machine running `pfa runner`: it records films with its own coding agent on request."""

    workspace = models.ForeignKey("accounts.Workspace", on_delete=models.CASCADE, related_name="runners")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    name = models.CharField(max_length=80)
    agents = models.JSONField(default=list)
    repos = models.JSONField(default=list)
    remotes = models.JSONField(default=list, blank=True, help_text="git remotes of the repos, to route PR and refresh jobs.")
    enabled = models.BooleanField(default=True)
    last_seen = models.DateTimeField(default=timezone.now)
    token = models.ForeignKey(ApiToken, null=True, on_delete=models.SET_NULL)

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "run_" + random_id(10)
        super().save(*args, **kwargs)

    @property
    def online(self) -> bool:
        return (timezone.now() - self.last_seen).total_seconds() < 90


class RunnerJob(models.Model):
    QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED, SKIPPED = "queued", "running", "succeeded", "failed", "cancelled", "skipped"
    OPEN = (QUEUED, RUNNING)
    LOG_MAX = 20_000
    PICKUP_MINUTES = 30

    runner = models.ForeignKey(Runner, on_delete=models.CASCADE, related_name="jobs")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    request = models.ForeignKey(RecordRequest, on_delete=models.CASCADE, related_name="jobs")
    agent = models.CharField(max_length=20, default="claude")
    repo = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, default=QUEUED)
    step = models.CharField(max_length=200, blank=True)
    error = models.TextField(blank=True)
    log = models.TextField(blank=True, help_text="The tail of the coding agent's output, as the runner reports it.")
    film = models.ForeignKey(Film, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "job_" + random_id(10)
        super().save(*args, **kwargs)


class Post(models.Model):
    DRAFT, SCHEDULED, SENT, FAILED = "draft", "scheduled", "sent", "failed"

    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name="posts")
    public_id = models.CharField(max_length=24, unique=True, null=True)
    platform = models.CharField(max_length=12)  # x | linkedin | bluesky | mastodon
    account = models.CharField(max_length=8, default="brand")  # brand | me
    text = models.TextField(max_length=3000)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, default=DRAFT)
    error = models.CharField(max_length=300, blank=True)
    written_by = models.CharField(max_length=40, blank=True, help_text="The agent that wrote it, if any.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["scheduled_at", "id"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = "post_" + random_id(10)
        super().save(*args, **kwargs)


def path_public_id() -> str:
    return "path_" + random_id(20)


class LearningPath(models.Model):
    """Two ordered snapshots of title, description and film IDs. Never copy film content or permissions."""

    public_id = models.CharField(max_length=28, unique=True, default=path_public_id)
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="learning_paths")
    revision = models.PositiveIntegerField(default=1)
    draft = models.JSONField()
    published = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["brand", "-updated_at", "-id"], name="brand_recent_paths")]


class ViewEvent(models.Model):
    learning_path = models.ForeignKey(LearningPath, null=True, on_delete=models.SET_NULL, related_name="events")
    film = models.ForeignKey(Film, on_delete=models.CASCADE, related_name="view_events")
    version = models.ForeignKey(Version, null=True, on_delete=models.SET_NULL, related_name="view_events")
    # Random per page load. No viewer identity or cross-page tracking.
    page_key = models.CharField(max_length=32, null=True)
    beat_id = models.CharField(max_length=10, blank=True)
    kind = models.CharField(max_length=10)  # view | play | complete | reach | action
    surface = models.CharField(max_length=10, default="share")  # share | embed | oembed
    referrer_host = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["page_key", "kind", "beat_id"], name="one_event_per_page_and_beat"),
        ]
