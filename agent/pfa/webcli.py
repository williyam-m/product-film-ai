"""The web app, from a terminal: every page of the web app as ``pfa`` commands.

    pfa whoami                         account, workspace, role and brands
    pfa films …                        Films and the Studio (script, look, comments, booth, share, versions, stats)
    pfa paths …                        Learning paths, draft revisions, publication and activity
    pfa record …                       the Record dialog: the prompt for your coding agent (or run it)
    pfa activity                       "Agents at work"
    pfa features …                     Features
    pfa docs …                         Docs films
    pfa posts …                        the Launch planner
    pfa runners … · pfa jobs …         Runners and their jobs
    pfa brand …                        Brand & look
    pfa team … · pfa tokens … · pfa ci …   Settings
    pfa prompts · pfa prompt <name>    the MCP server's slash commands
    pfa styles                         voices, music and the other look options
    pfa open [page]                    open a page of the web app

Every command takes ``--json`` (the API's answer as is) and ``--plain`` (no colour); ``--brand``
picks the brand for one command and ``pfa brand use <id>`` for every command after.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlsplit
from zipfile import BadZipFile, ZipFile

from . import term as t
from .api import Api, ApiError
from .config import load_config, save_config
from .direction import FORMATS, HOOKS, PROFILES, TARGETS

# web/src/api.ts
VOICES = [
    ("en-US-AndrewNeural", "Andrew (US, warm)"), ("en-US-AvaNeural", "Ava (US, bright)"),
    ("en-US-BrianNeural", "Brian (US, casual)"), ("en-US-EmmaNeural", "Emma (US, clear)"),
    ("en-GB-RyanNeural", "Ryan (UK)"), ("en-GB-SoniaNeural", "Sonia (UK)"), ("en-AU-WilliamNeural", "William (AU)"),
    ("en-IN-NeerjaNeural", "Neerja (IN)"), ("none", "No voice (step notes only)"),
]
MUSIC = [("calm", "Calm"), ("upbeat", "Upbeat"), ("focus", "Focus"), ("none", "No music")]
STYLE_OPTIONS = {
    "pace": "standard | brisk | guided",
    "progress": "true | false",
    "spotlight": "true | false",
    "opening": "title | result (with title_card on)",
    "caption_mode": "classic | phrase",
    "social_format": "4:5 | 9:16 | 1:1",
    "voice": "a voice id (pfa styles)",
    "music": "calm | upbeat | focus | none",
    "music_volume": "0 to 0.4 in the studio (0 to 1 allowed)",
    "background": "brand | light | dark",
    "frame": "auto | browser | window | none",
    "quality": "1080p | 720p",
    "zoom": "auto | off",
    "zoom_strength": "0 to 1.5 in the studio (0 to 2 allowed)",
    "burn_captions": "true | false",
    "show_labels": "true | false",
    "cursor": "true | false",
    "click_sounds": "true | false",
    "key_sounds": "true | false",
    "title_card": "true | false",
    "end_card": "true | false",
}
STYLE_LABELS = {
    "burn_captions": "Burned-in captions", "show_labels": "Callouts, chapters and shortcut keys",
    "cursor": "Smooth cursor", "click_sounds": "Click sounds",
    "key_sounds": "Key sounds", "title_card": "Title card", "end_card": "End card",
}
AGENTS = {"claude": "Claude Code", "codex": "Codex", "copilot": "GitHub Copilot CLI", "custom": "Custom command"}
SOURCES = {"prompt": "Prompt", "runner": "Runner", "auto": "Auto-refresh", "github": "Pull request"}
JOB_OPEN = {"queued", "running"}
DOC_STATES = [("covered", "Have a film", "ready"), ("in_progress", "Rendering", "rendering"),
              ("docs_changed", "Docs changed since the film", "stale"), ("unfinished", "Film not published", "draft"),
              ("no_video", "No film yet", "draft")]
DOC_STATE_LABEL = {"covered": "Has a film", "in_progress": "Rendering", "docs_changed": "Docs changed",
                   "unfinished": "Not published", "no_video": "No film yet", "not_needed": "No film needed"}
DOC_STATE_PILL = {"covered": "ready", "in_progress": "rendering", "docs_changed": "stale", "unfinished": "draft",
                  "no_video": "draft"}
POST_LIMITS = {"x": 280, "bluesky": 300, "mastodon": 500, "linkedin": 3000}
PAGES = {"films": "/films", "paths": "/paths", "features": "/features", "docs": "/docs", "planner": "/planner", "runners": "/runners",
         "brand": "/brand", "connect": "/connect", "settings": "/settings"}
DOWNLOADS = {"video": ("video_url", "mp4"), "social": ("social_url", "social.mp4"), "gif": ("gif_url", "gif"),
             "poster": ("poster_url", "jpg"), "captions": ("captions_url", "vtt"), "chapters": ("chapters_url", "chapters.vtt")}


class CliError(RuntimeError):
    """A mistake in what was asked: printed as is, exit code 2."""


# ---------------------------------------------------------------------------- context
class Ctx:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.api = Api()
        self._me: dict | None = None

    @property
    def me(self) -> dict:
        if self._me is None:
            self._me = self.api.get("me")
        return self._me

    def brand(self) -> dict:
        """The brand for this command: --brand > `pfa brand use` > the first."""
        brands = self.me.get("brands") or []
        if not brands:
            raise CliError("This account has no brand.")
        want = getattr(self.a, "brand_opt", None) or self.api.cfg.brand_id
        if want:
            for b in brands:
                if str(b["id"]) == str(want) or b["name"].lower() == str(want).lower():
                    return b
            if getattr(self.a, "brand_opt", None):
                raise CliError(f"No brand {want!r}. Brands: " + ", ".join(f"{b['id']} {b['name']}" for b in brands))
        return brands[0]

    @property
    def public_url(self) -> str:
        return (self.me.get("publicUrl") or self.api.cfg.api_url).rstrip("/")

    @property
    def web_url(self) -> str:
        return (self.me.get("webUrl") or self.api.cfg.web_url).rstrip("/")

    def can_publish(self) -> bool:
        return self.me.get("role") in ("owner", "editor")


def _q(path: str, **params: Any) -> str:
    clean = {k: v for k, v in params.items() if v not in (None, "", False)}
    return f"{path}?{urlencode(clean)}" if clean else path


def confirm(a: argparse.Namespace, question: str) -> None:
    """Ask before anything the web app asks about; --yes skips the question."""
    if getattr(a, "yes", False):
        return
    if not sys.stdin.isatty():
        raise CliError(f"{question} Pass --yes to confirm.")
    answer = input(f"{question} [y/N] ").strip().lower()
    if answer not in ("y", "yes"):
        raise CliError("Cancelled.")


def copy_to_clipboard(text: str) -> bool:
    for cmd in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["clip"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text, text=True, check=True, timeout=10)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


def parse_time(value: str) -> float:
    """12, 12.5, 0:12 or 1:02:03 as seconds."""
    try:
        parts = [float(p) for p in str(value).split(":")]
    except ValueError:
        raise CliError(f"Not a time: {value!r} (use seconds or m:ss).") from None
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


def parse_when(value: str | None) -> str | None:
    """An ISO 8601 time, or 'YYYY-MM-DD HH:MM' in this machine's time zone; '' or 'none' clears it."""
    if value is None:
        return None
    if value.strip().lower() in ("", "none", "clear"):
        return ""
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise CliError(f"Not a time: {value!r}. Use 2026-05-01 09:30 or an ISO 8601 time.") from None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.isoformat()


def parse_value(raw: str) -> Any:
    low = raw.strip().lower()
    if low in ("true", "on", "yes"):
        return True
    if low in ("false", "off", "no"):
        return False
    if re.fullmatch(r"-?\d+(\.\d+)?", raw.strip()):
        return float(raw) if "." in raw else int(raw)
    return raw


def pairs(items: list[str] | None, what: str) -> list[tuple[str, str]]:
    out = []
    for it in items or []:
        if "=" not in it:
            raise CliError(f"{what} takes KEY=VALUE, got {it!r}.")
        k, v = it.split("=", 1)
        out.append((k.strip(), v))
    return out


def _rel(url: str | None) -> str:
    return urlsplit(url).path if url else ""


# ---------------------------------------------------------------------------- whoami / open / styles
def cmd_whoami(ctx: Ctx, a) -> int:
    me = ctx.me
    if t.is_json():
        t.out_json(me)
        return 0
    local = bool(me.get("localMode"))
    t.header(me.get("name") or me["email"], "Local mode" if local else "Signed in", me["email"] if me.get("name") else None)
    tok = me.get("token") or {}
    t.kv([("Workspace", me["workspace"]["name"]), ("Role", me.get("role")), ("Server", ctx.api.cfg.api_url),
          ("Web app", ctx.web_url), ("Access", "this machine, no token needed" if local else tok.get("kind"))])
    t.section("Brands")
    current = ctx.brand()
    t.table(["", "ID", "Brand", "Website"], [
        [t.accent("●") if b["id"] == current["id"] else "", b["id"], t.strong(b["name"]) if b["id"] == current["id"] else b["name"],
         b.get("website")] for b in me.get("brands") or []])
    if len(me.get("workspaces") or []) > 1:
        t.section("Workspaces")
        t.table(["ID", "Workspace", "Role"], [[w["id"], w["name"], w.get("role")] for w in me["workspaces"]])
        print(t.muted("A token acts in the workspace it was made in: `pfa login` again from another workspace to switch."))
    return 0


def cmd_open(ctx: Ctx, a) -> int:
    target = a.page or "films"
    if target in PAGES:
        path = PAGES[target]
    elif re.fullmatch(r"path_[a-z0-9]{20}", target):
        path = f"/paths/{target}"
    elif target.startswith("film_") or re.fullmatch(r"[a-z0-9]{6,}", target):
        path = f"/studio/{target}"
    else:
        path = "/" + target.lstrip("/")
    url = f"{ctx.web_url}{path}"
    print(t.link(url))
    if not a.no_browser:
        import webbrowser

        webbrowser.open(url)
    return 0


def cmd_styles(ctx: Ctx | None, a) -> int:
    if t.is_json():
        t.out_json({"voices": [{"id": i, "label": label} for i, label in VOICES],
                    "music": [{"id": i, "label": label} for i, label in MUSIC], "style": STYLE_OPTIONS})
        return 0
    t.header("The look of a film", "Styles", "Use with `pfa films edit <film> --style KEY=VALUE` or `pfa brand set style.KEY=VALUE`.")
    t.section("Narrator voices")
    t.table(["Voice", "Sounds like"], [[t.accent(i), label] for i, label in VOICES])
    t.section("Music")
    t.table(["Music", ""], [[t.accent(i), label] for i, label in MUSIC])
    t.section("Every style key")
    t.table(["Key", "Values"], [[t.accent(k), v] for k, v in STYLE_OPTIONS.items()])
    return 0


# ---------------------------------------------------------------------------- learning paths
def _archive_release(file: str) -> tuple[str, str]:
    """Read just the small release record. No extraction, script execution or uploads."""
    try:
        source = Path(file)
        if source.suffix.lower() == ".json":
            with source.open("rb") as stream:
                body = stream.read(65537)
        else:
            with ZipFile(source) as bundle, bundle.open("release.json") as stream:
                body = stream.read(65537)
        if len(body) > 65536:
            raise ValueError()
        data = json.loads(body)
        release, lang = data["release"], data["language"]
        if re.fullmatch("[a-f0-9]{64}", release) and isinstance(lang, str) and len(lang) <= 12:
            return release, lang
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, BadZipFile):
        pass
    raise CliError("Choose an exported product-film-ai course ZIP or its release.json file.")


def _download_target(out: str | None, name: str) -> Path:
    if not out:
        return Path(name)
    dest = Path(out)
    if out.endswith(("/", "\\")) or dest.is_dir() or not dest.suffix:
        dest.mkdir(parents=True, exist_ok=True)
        return dest / name
    return dest


def _course_export(ctx: Ctx, a, endpoint: str) -> int:
    if a.lang and not re.fullmatch(r"[a-z]{2}(-[a-zA-Z]{2,4})?", a.lang):
        raise CliError("Choose a language code such as es or pt-BR.")
    report = ctx.api.get(_q(f"{endpoint}/check", lang=a.lang))
    release = report.get("release")
    if not report.get("ready") or not re.fullmatch("[a-f0-9]{64}", release or ""):
        raise CliError(f"Live export unavailable. Review `pfa paths check {a.path}` for this language.")
    if a.release and a.release != release:
        raise CliError("The live release changed. Review the latest release check before exporting.")
    url = _q(f"/api/v1/{endpoint}/course.zip", lang=a.lang, release=release)
    name = f"{a.path}-{a.lang or 'original'}-{release[:12]}.zip"
    dest = _download_target(a.out, name)
    size = ctx.api.download(url, dest)
    if t.is_json():
        t.out_json({"file": str(dest), "bytes": size, "release": release, "lang": a.lang or ""})
    else:
        t.success(f"Saved {dest} ({size / 1_000_000:.1f} MB). Open index.html after extracting, or import the ZIP into a SCORM 1.2 LMS.")
    return 0


def cmd_paths(ctx: Ctx, a) -> int:
    action = a.paths_cmd or "list"
    if action == "list":
        if a.page < 1:
            raise CliError("--page starts at 1.")
        result = ctx.api.get(_q("paths", brand=ctx.brand()["id"], page=a.page, search=a.search))
        if t.is_json():
            t.out_json(result)
            return 0
        t.header("Learning paths", f"Page {a.page} · {result['total']} paths")
        rows = [[r["id"], r["title"], len(r["films"]), r["revision"], "Draft" if not r["url"] else
                 "Unpublished changes" if r["changed"] else "Live", r["hidden"]] for r in result["items"]]
        if rows:
            t.table(["Path", "Title", "Films", "Revision", "Status", "Hidden"], rows, flex=1)
        else:
            t.empty("No paths on this page. Use `pfa paths create --help` to make one.")
        return 0
    if action == "create":
        path = ctx.api.post("paths", {"brand": ctx.brand()["id"], "title": a.title,
                                      "description": a.description, "films": a.films})
    else:
        if not re.fullmatch(r"path_[a-z0-9]{20}", a.path):
            raise CliError("Choose a path ID from `pfa paths`.")
        if action == "read":
            guide = ctx.api.path_guide(a.path, language=a.lang, query=a.search, film=a.film, outline=a.outline, markdown=not t.is_json())
            if t.is_json():
                t.out_json(guide)
            else:
                print(guide, end="")
            return 0
        endpoint = f"paths/{a.path}"
        if action == "export":
            return _course_export(ctx, a, endpoint)
        if action == "check":
            if a.against and (a.draft or a.lang):
                raise CliError("--against checks the live path in the archived language. Omit --draft and --lang.")
            expected, language = _archive_release(a.against) if a.against else (None, a.lang)
            report = ctx.api.get(_q(f"{endpoint}/check", lang=language, draft="1" if a.draft else None))
            if expected:
                report = {**report, "archived_release": expected, "matches": expected == report.get("release")}
            if t.is_json():
                t.out_json({k: v for k, v in report.items() if k != "languages"})
            elif not report["lessons"]:
                t.notice("This path is unpublished. Use --draft to check the saved draft.")
            else:
                t.header("Release check", f"{'Draft' if a.draft else 'Live'} · {language or 'Original'} · revision {report['revision']}")
                t.table(["Film", "Title", "Issues"], [
                    [f["id"], f.get("title", "Unavailable"), ", ".join(f["issues"]) or "Ready"] for f in report["lessons"]
                ], flex=1)
                if report.get("release"):
                    print("Release " + report["release"])
                if expected:
                    print("Course matches the live release." if report["matches"] else "Course differs from the live release.")
            return 0 if report["ready"] and report.get("matches", True) else 1
        path = ctx.api.get(endpoint)
        if action != "show":
            if a.revision != path["revision"]:
                raise CliError(f"This path changed. Run `pfa paths show {a.path}` to review its current revision.")
            body = {"revision": a.revision, "action": "save" if action == "edit" else action}
            if action in ("edit", "publish"):
                body.update(title=path["title"], description=path["description"], films=[f["id"] for f in path["films"]])
                if action == "edit":
                    body.update({key: getattr(a, key) for key in ("title", "description", "films") if getattr(a, key) is not None})
                elif path.get("task"):
                    body["reviewed_cuts"] = [f.get("cut") for f in path["films"]]
            if action == "delete":
                confirm(a, "Delete the path? Individual films will remain available.")
                ctx.api.delete(endpoint, {"revision": a.revision})
                if t.is_json():
                    t.out_json({"deleted": a.path})
                else:
                    t.success("Path deleted.")
                return 0
            if action != "edit":
                confirm(a, {"publish": "Share all lessons, including unlisted films and any task notes, with anyone who has the link?",
                            "withdraw": "Withdraw the path link and embed?", "revert": "Replace the draft with the live version?"}[action])
            path = ctx.api.post(endpoint, body)
    if t.is_json():
        t.out_json(path)
        return 0
    t.header(path["title"], f"Learning path · {path['id']} · revision {path['revision']}", path["description"])
    if path.get("task"):
        t.kv([(k.replace("_", " ").capitalize(), v) for k, v in path["task"].items()])
    if path.get("task_needs_review"):
        t.notice("The live task notes are hidden. Review the current lessons before republishing.")
    t.table(["#", "Film", "Title", "Status"], [[n, f["id"], f.get("title", "Unavailable"),
                                               "Out of date" if f.get("stale") else f.get("visibility", "Hidden")]
                                              for n, f in enumerate(path["films"], 1)], flex=2)
    stats = path["stats"]
    t.kv([("Status", "Draft" if not path["url"] else "Unpublished changes" if path["changed"] else "Live"),
          ("Lessons loaded", stats.get("view", 0)), ("Plays", stats.get("play", 0)), ("Finishes", stats.get("complete", 0)),
          ("Tours", stats.get("tour", 0)), ("Tours finished", stats.get("tour_end", 0)), ("Action clicks", stats.get("action", 0)),
          ("Link", path["url"] or "Unpublished"), ("Embed", path["embed_html"] or "–")])
    if path.get("activity"):
        t.table(["Live lesson", "Plays", "Finished", "Tours", "Finished"], [
            [row["title"], *(row["stats"].get(kind, 0) for kind in ("play", "complete", "tour", "tour_end"))]
            for row in path["activity"]
        ], flex=0)
    return 0


# ---------------------------------------------------------------------------- films
def _film_row(f: dict) -> list:
    return [t.accent(f["id"]), f["title"], t.pill(f["status"]), f["kind"], t.fmt_time(f.get("duration")) if f.get("duration") else "–",
            f.get("views", 0), t.ago(f.get("updated_at"))]


def cmd_films_list(ctx: Ctx, a) -> int:
    brand = ctx.brand()
    if a.page is not None and a.page < 1:
        raise CliError("--page starts at 1.")
    if a.limit is not None and not 1 <= a.limit <= 100:
        raise CliError("--limit must be between 1 and 100.")
    result = ctx.api.get(_q("films", brand=brand["id"], stale="1" if a.stale else None, trash="1" if a.trash else None,
                            shareable="1" if a.shareable else None,
                            search=a.search, review="1" if a.review else None, failed="1" if a.failed else None,
                            kind=a.kind, sort=a.sort, page=a.page or (1 if a.limit else None), limit=a.limit))
    if t.is_json():
        t.out_json(result)
        return 0
    films = result["items"] if isinstance(result, dict) else result
    what = "Trash" if a.trash else "Out of date" if a.stale else "Films"
    t.header(what, brand["name"], "Share links and embeds play the published cut.")
    if isinstance(result, dict):
        print(t.muted(f"Page {result['page']} · {result['total']} films in total"))
    if not films and (a.search or a.review or a.failed or a.kind or (a.page or 1) > 1):
        t.empty("No films match this page and filters.")
        return 0
    if not films:
        t.empty("Trash is empty." if a.trash else "Nothing is out of date." if a.stale else
                "No films yet. Ask your coding agent: “Use product-film-ai to record a film of the feature I just built.” "
                "or run `pfa record`.")
        return 0
    t.table(["Film", "Title", "Status", "Kind", "Length", "Views", "Updated"], [_film_row(f) for f in films], flex=1)
    for f in films:
        p = f.get("progress") or {}
        if f["status"] == "rendering" and p:
            print(f"{t.accent(f['id'])}  {t.progress(p.get('progress'), p.get('stage') or '')}")
    print()
    print(t.muted("`pfa films show <film>` opens one in the studio view."))
    return 0


def _film(ctx: Ctx, film_id: str) -> dict:
    return ctx.api.get(f"films/{quote(film_id)}")


def _shown_version(f: dict) -> dict | None:
    latest = f.get("latest_version")
    if latest and latest.get("status") == "ready":
        return latest
    return f.get("published_version") or latest


def cmd_films_show(ctx: Ctx, a) -> int:
    f = _film(ctx, a.film)
    if t.is_json():
        t.out_json(f)
        return 0
    latest = f.get("latest_version") or {}
    take = f.get("latest_take") or {}
    edits = latest.get("edits") or {}
    t.header(edits.get("title") or f["title"], f"Studio · {f['kind']} film")
    status = t.pill(f["status"])
    if latest.get("awaiting_publish") and latest.get("status") == "ready":
        status += " " + t.pill("awaiting_publish", "New take waits for you")
    facts = f"Take {take.get('number', '–')} · version {latest.get('number', '–')} · {f.get('views', 0)} views · {f['visibility']}"
    print(f"{status}  {t.muted(facts)}")
    if latest.get("status") in ("queued", "rendering"):
        print(t.progress(latest.get("progress"), latest.get("stage") or "Queued"))
    if latest.get("status") == "failed":
        t.notice("The render failed. " + (latest.get("error") or "")[-300:], "err")
    if f.get("stale"):
        reasons = []
        for r in (f.get("stale_reasons") or [])[-3:]:
            if r.get("type") == "code":
                reasons.append(f"{r.get('path')} changed in {(r.get('commit') or '')[:7]} “{r.get('message', '')}”")
            else:
                reasons.append(f"Docs section “{r.get('heading', '')}” changed")
        t.notice("This film may be out of date. " + " · ".join(reasons)
                 + f" Run `pfa films changes {f['id']}`, re-record (`pfa record --film {f['id']}`), or "
                   f"`pfa films still-accurate {f['id']}`.")
    print()
    t.kv([("Studio", t.link(f.get("studio_url") or "")), ("Share", t.link(f.get("share_url") or "")),
          ("Features", ", ".join(x["title"] for x in f.get("features") or [])),
          ("Docs sections", ", ".join(s["heading"] for s in f.get("docs_sections") or [])),
          ("Watches", ", ".join(f.get("watch_paths") or []))])
    shown = _shown_version(f) or {}
    segs = {s.get("beat_id"): s for s in ((shown.get("timeline") or {}).get("segments") or []) if s.get("kind") == "beat"}
    beats = take.get("beats") or []
    if beats:
        t.section("Script")
        if edits.get("kicker") or edits.get("subtitle"):
            t.kv([("Kicker", edits.get("kicker")), ("Subtitle", edits.get("subtitle"))])
        booth = {b["beat_id"] for b in f.get("booth") or []}
        rows = []
        for b in beats:
            be = (edits.get("beats") or {}).get(b["id"]) or {}
            say = be.get("say") or b["say"]
            flags = []
            if b.get("payoff"):
                flags.append(t.pill("rendering", "payoff"))
            if be.get("hidden"):
                flags.append(t.pill("draft", "cut"))
            if b["id"] in booth:
                flags.append(t.pill("ready", "your voice"))
            seg = segs.get(b["id"])
            steps = " → ".join(s.get("intent") or s.get("action") or "" for s in b.get("steps") or []) or "hold"
            rows.append([t.accent(b["id"]), t.fmt_time(seg["out_start"]) if seg else "–",
                         say + ("  " + " ".join(flags) if flags else ""), t.muted(steps)])
        t.table(["Beat", "At", "Line", "Steps"], rows, flex=2)
    if shown.get("video_url"):
        t.section("Downloads")
        t.kv([(k.capitalize(), "yes" if shown.get(field) else "–") for k, (field, _) in DOWNLOADS.items()])
        print(t.muted(f"`pfa films download {f['id']} --what video|social|social-vtt|social-srt|gif|poster|captions|chapters|guide`"))
    return 0


def cmd_films_watch(ctx: Ctx, a) -> int:
    """Follow a render until it is ready or failed (the studio's progress overlay)."""
    deadline = time.time() + a.timeout
    live = sys.stdout.isatty() and not t.is_json()
    last = ""
    while True:
        f = _film(ctx, a.film)
        v = f.get("latest_version") or {}
        st = v.get("status")
        line = t.progress(v.get("progress"), v.get("stage") or st or "")
        if t.is_json():
            pass
        elif live:
            sys.stdout.write("\r\x1b[2K" + line)
            sys.stdout.flush()
        elif line != last:
            print(line, flush=True)
        last = line
        if st not in ("queued", "rendering") or time.time() > deadline:
            break
        time.sleep(2)
    if live:
        print()
    if t.is_json():
        t.out_json(v)
    elif st == "ready":
        t.success(f"Ready ({t.fmt_time(v.get('duration'))}). {f.get('studio_url') or ''}")
    elif st == "failed":
        t.error("The render failed. " + (v.get("error") or "")[-300:])
        return 1
    elif st in ("queued", "rendering"):
        t.error("Still rendering; run the command again to keep watching.")
        return 1
    return 0


def _edits_from_args(a) -> dict:
    import json as _json

    edits: dict[str, Any] = {}
    if a.edits:
        text = sys.stdin.read() if a.edits == "-" else Path(a.edits).read_text()
        try:
            edits = _json.loads(text)
        except ValueError as exc:
            raise CliError(f"--edits is not valid JSON: {exc}") from None
        if not isinstance(edits, dict):
            raise CliError("--edits must be a JSON object.")
    for k in ("title", "kicker", "subtitle", "headline", "payoff", "product_name", "palette"):
        if getattr(a, k) is not None:
            edits[k] = getattr(a, k)
    if a.action:
        edits["cta"] = dict(zip(("label", "url"), a.action, strict=True))
    elif a.remove_action:
        edits["cta"] = None
    beats: dict[str, dict] = dict(edits.get("beats") or {})

    def beat(bid: str) -> dict:
        return beats.setdefault(bid, {})

    for flag, key in (("say", "say"), ("caption", "caption"), ("callout", "callout"), ("chapter", "chapter")):
        for bid, v in pairs(getattr(a, flag), f"--{flag}"):
            beat(bid)[key] = v
    for bid, v in pairs(a.trim_end, "--trim-end"):
        value = parse_value(v)
        if type(value) not in (float, int) or not 0 <= value <= 600:
            raise CliError("--trim-end takes BEAT=SECONDS, e.g. b2=0.75.")
        beat(bid)["trim_end"] = value
    for bid, v in pairs(a.zoom, "--zoom"):
        if v not in ("auto", "off"):
            raise CliError("--zoom takes BEAT=auto or BEAT=off.")
        beat(bid)["zoom"] = v
    for bid, v in pairs(a.highlight, "--highlight"):
        beat(bid)["highlight"] = bool(parse_value(v))
    for bid in a.cut or []:
        beat(bid)["hidden"] = True
    for bid in a.keep or []:
        beat(bid)["hidden"] = False
    if beats:
        edits["beats"] = beats
    style = dict(edits.get("style") or {})
    for k, v in pairs(a.style, "--style"):
        if k not in STYLE_OPTIONS:
            raise CliError(f"Unknown style key {k!r}. Keys: {', '.join(STYLE_OPTIONS)}.")
        style[k] = parse_value(v) if k not in ("voice", "music", "quality", "frame", "background", "zoom") else v
    if style:
        edits["style"] = style
    return edits


def cmd_films_edit(ctx: Ctx, a) -> int:
    """The studio's Script and Look tabs: render a new cut with these changes."""
    edits = _edits_from_args(a)
    if a.check:
        report = ctx.api.post(f"films/{quote(a.film)}/plan", {"edits": edits})
        if t.is_json():
            t.out_json(report)
        else:
            if identity := report.get("identity"):
                color = "black and white" if identity["monochrome"] else identity["primary"]
                print(f"Product · {identity['name']} · {color}")
            social = report["social"]
            print(f"Estimated film {report['duration']}s · {social['format']} clip {social['seconds']}s · payoff {report['payoff']}")
            for beat in report["beats"]:
                print(f"{beat['id']} · {beat['seconds']}s · {beat['say']}")
                for note in beat["notes"]:
                    print("  " + note)
            for note in report["notes"]:
                print(note)
        return 0
    if not edits:
        raise CliError("Nothing to change. Pass --title, --say b1=…, --cut b2, --style voice=…, or --edits file.json.")
    v = ctx.api.post(f"films/{quote(a.film)}/versions", {"edits": edits, **({"draft": True} if a.draft else {})})
    if t.is_json() and not a.watch:
        t.out_json(v)
        return 0
    t.success(f"Rendering a new cut: version {v['number']} of take {v.get('take_number')}.")
    if a.watch:
        a.timeout = 900
        return cmd_films_watch(ctx, a)
    print(t.muted(f"Follow it with `pfa films watch {a.film}`."))
    return 0


def cmd_films_render(ctx: Ctx, a) -> int:
    """Render a new cut with no other change (after reading lines in the booth)."""
    v = ctx.api.post(f"films/{quote(a.film)}/versions", {"edits": {}, **({"draft": True} if a.draft else {})})
    if t.is_json() and not a.watch:
        t.out_json(v)
        return 0
    t.success(f"Rendering a new cut: version {v['number']} of take {v.get('take_number')}.")
    if a.watch:
        a.timeout = 900
        return cmd_films_watch(ctx, a)
    print(t.muted(f"Follow it with `pfa films watch {a.film}`."))
    return 0


def cmd_films_versions(ctx: Ctx, a) -> int:
    vs = ctx.api.get(f"films/{quote(a.film)}/versions")
    if t.is_json():
        t.out_json(vs)
        return 0
    f = _film(ctx, a.film)
    published = (f.get("published_version") or {}).get("id")
    t.header("Versions", f["title"])
    t.table(["Version", "Take", "Status", "Length", "Made", ""], [
        [t.accent(f"v{v['number']}"), v.get("take_number"), t.pill(v["status"]), t.fmt_time(v["duration"]) if v.get("duration") else "–",
         t.local_time(v.get("created_at")),
         t.pill("ready", "published") if v["id"] == published else (t.muted("waiting to publish") if v.get("awaiting_publish") else "")]
        for v in vs])
    print()
    print(t.muted(f"`pfa films publish {f['id']} v<N>` publishes a ready version."))
    return 0


def _version_id(ctx: Ctx, film: str, ref: str | None) -> int:
    vs = ctx.api.get(f"films/{quote(film)}/versions")
    if not vs:
        raise CliError("This film has no versions yet.")
    if not ref:
        waiting = [v for v in vs if v.get("awaiting_publish") and v["status"] == "ready"]
        if waiting:
            return waiting[0]["id"]
        ready = [v for v in vs if v["status"] == "ready"]
        if not ready:
            raise CliError("No ready version to publish yet.")
        return ready[0]["id"]
    n = ref.lower().lstrip("v")
    if not n.isdigit():
        raise CliError(f"Name a version as v3 or 3, got {ref!r}.")
    for v in vs:
        if v["number"] == int(n):
            return v["id"]
    raise CliError(f"No version {ref}. Versions: " + ", ".join(f"v{v['number']}" for v in vs))


def cmd_films_impact(ctx: Ctx, a) -> int:
    vid = _version_id(ctx, a.film, a.version)
    data = ctx.api.get(f"versions/{vid}/impact")
    if t.is_json():
        t.out_json(data)
    else:
        cut = data["candidate"]
        live = data["live"]
        action = cut.get("action")
        t.header("Publication impact", cut["title"], f"v{cut['number']} · {data['visibility']}")
        t.kv([("Live", f"v{live['number']}" if live else "Unpublished"),
              ("Video", "Available" if data["video_available"] else "Missing or unreadable"),
              ("Languages lost", ", ".join(data["lost_languages"]) or "None"),
              ("Languages added", ", ".join(data["added_languages"]) or "None"),
              ("Dubbed audio", ", ".join(data.get("dubbed", [])) or "None"),
              ("Voices lost", ", ".join(data.get("lost_dubs", [])) or "None"),
              ("Missing dub files", ", ".join(data.get("missing_dubs", [])) or "None"),
              ("Tour", "Available" if cut["tour"] else "Unavailable"),
              ("Viewer button", f"{action['label']} → {action['url']}" if action else "None"),
              ("Open threads", data["open_threads"]), ("Docs sections", data["docs_sections"]),
              ("Live paths", data["path_count"]), ("Review", data["review"])])
        for row in data["paths"]:
            print(f"  {row['title']} · lesson {row['lesson']} ({row['id']})")
    return 0 if data["video_available"] else 1


def cmd_films_publish(ctx: Ctx, a) -> int:
    vid = _version_id(ctx, a.film, a.version)
    body = {"review": a.review} if a.review is not None else None
    f = ctx.api.post(f"films/{quote(a.film)}/versions/{vid}/publish", body)
    if t.is_json():
        t.out_json(f)
        return 0
    t.success(f"Published v{(f.get('published_version') or {}).get('number')}. Share links and embeds play it now.")
    return 0


def cmd_films_share(ctx: Ctx, a) -> int:
    if a.visibility:
        ctx.api.patch(f"films/{quote(a.film)}", {"visibility": a.visibility})
    out = ctx.api.post(f"films/{quote(a.film)}/share", {"publish": bool(a.publish)})
    share = out["shareUrl"]
    oembed = f"{urlsplit(share).scheme}://{urlsplit(share).netloc}/oembed?url={quote(share, safe='')}"
    out["oembed"] = oembed
    if t.is_json():
        t.out_json(out)
        return 0
    who = {"private": "Only my workspace", "unlisted": "Anyone with the link", "public": "Public"}
    t.header("Share", "Studio", f"Who can watch: {who.get(out['visibility'], out['visibility'])}")
    for label, value in (("Share link", share), ("Guide", out.get("guideUrl")), ("Interactive tour", out.get("tourUrl")),
                         ("Embed (HTML)", out["embedHtml"]), ("Markdown (README, PRs)", out["markdown"]), ("oEmbed", oembed)):
        if not value:
            continue
        print(t.strong(label))
        t.code(value)
        print()
    if out["visibility"] == "private":
        t.notice("Private films play only for your workspace. `--visibility unlisted` lets anyone with the link watch.")
    print(t.muted("The link and embeds play the newest published take, so re-records update every docs page and post."))
    if a.copy:
        if copy_to_clipboard(share):
            t.success("Share link copied.")
    return 0


def cmd_films_visibility(ctx: Ctx, a) -> int:
    f = ctx.api.patch(f"films/{quote(a.film)}", {"visibility": a.visibility})
    if t.is_json():
        t.out_json(f)
        return 0
    t.success(f"{f['title']} is {f['visibility']}.")
    return 0


def cmd_films_rename(ctx: Ctx, a) -> int:
    f = ctx.api.patch(f"films/{quote(a.film)}", {"title": a.title})
    if t.is_json():
        t.out_json(f)
        return 0
    t.success(f"Renamed to “{f['title']}”.")
    return 0


def cmd_films_trash(ctx: Ctx, a) -> int:
    confirm(a, f"Move {a.film} to Trash? Its share link and embeds stop playing.")
    ctx.api.delete(f"films/{quote(a.film)}")
    if t.is_json():
        t.out_json({"film": a.film, "trashed": True})
        return 0
    t.success(f"Moved {a.film} to Trash. `pfa films restore {a.film}` brings it back (for 30 days).")
    return 0


def cmd_films_restore(ctx: Ctx, a) -> int:
    f = ctx.api.post(f"films/{quote(a.film)}/restore")
    if t.is_json():
        t.out_json(f)
        return 0
    t.success(f"Restored “{f['title']}”.")
    return 0


def cmd_films_changes(ctx: Ctx, a) -> int:
    out = ctx.api.get(f"films/{quote(a.film)}/changes")
    if t.is_json():
        t.out_json(out)
        return 0
    t.header("What changed since the take", "Studio", f"{out['film']} · recorded at commit {(out.get('recordedAtCommit') or '–')[:12]} · "
             + ("flagged out of date" if out.get("stale") else "not flagged"))
    if out.get("codeChanges"):
        t.section("Code")
        t.table(["Commit", "Path", "Message"], [[t.accent((c.get("commit") or "")[:7]), c.get("path"), c.get("message")]
                                                for c in out["codeChanges"]], flex=2)
    if out.get("docsChanges"):
        t.section("Docs")
        for d in out["docsChanges"]:
            print(t.strong(d["heading"]) + "  " + t.muted(d.get("page") or ""))
            t.code(d.get("now") or "")
    t.section("What the film says")
    t.table(["Beat", "Line"], [[t.accent(x["beat"]), x["say"]] for x in out.get("lines") or []], flex=1)
    print()
    print(t.muted(f"Nothing it shows changed? `pfa films still-accurate {out['film']} --reason \"…\"`. "
                  f"Otherwise `pfa record --film {out['film']}`."))
    return 0


def cmd_films_still_accurate(ctx: Ctx, a) -> int:
    out = ctx.api.post(f"films/{quote(a.film)}/still-accurate", {"reason": a.reason})
    if t.is_json():
        t.out_json(out)
        return 0
    if out.get("stale"):
        t.notice("Marked, but changes after that time still flag it.")
    else:
        t.success("Marked still accurate: it is no longer flagged until the next change.")
    return 0


def cmd_films_stats(ctx: Ctx, a) -> int:
    s = ctx.api.get(f"films/{quote(a.film)}/stats")
    if t.is_json():
        t.out_json(s)
        return 0
    t.header("Stats", "Studio", a.film)
    rate = s.get("completionRate")
    t.kv([("Views", s["views"]), ("Plays", s["plays"]), ("Watched to the end", s["completes"]), ("Embed views", s["embeds"]),
          ("Guide views", s.get("guides", 0)), ("Tour views", s.get("tours", 0)), ("Tours finished", s.get("toursFinished", 0)),
          ("Action clicks", s.get("actions", 0)), ("Completion rate", "–" if rate is None else f"{round(rate * 100)}%")])
    if cut := s.get("published"):
        t.section(f"Published v{cut['number']} · {cut['plays']} plays · {cut['actions']} action clicks")
        t.table(["Time", "Reached", "Line"], [
            [t.fmt_time(b["start"]), str(b["reached"]), b["text"]] for b in cut["beats"]
        ])
    if len(s.get("comparison", [])) > 1:
        t.section("Played versions · audiences may differ")
        t.table(["Version", "Plays", "Finishes", "Action clicks"], [
            [f"v{row['number']}", row["plays"], row["finishes"], row["clicks"]] for row in s["comparison"]
        ])
    if s.get("topReferrers"):
        t.section("Top referrers")
        t.table(["Site", "Views"], [[h, n] for h, n in s["topReferrers"]])
    return 0


def cmd_films_download(ctx: Ctx, a) -> int:
    f = _film(ctx, a.film)
    if a.version:
        vid = _version_id(ctx, a.film, a.version)
        v = ctx.api.get(f"versions/{vid}")
    else:
        v = _shown_version(f) or {}
    if a.lang and not re.fullmatch(r"[a-z]{2}(-[a-zA-Z]{2,4})?", a.lang):
        raise CliError("Choose a language code such as es or pt-BR.")
    if a.what == "video" and a.lang:
        if v.get("status") != "ready":
            raise CliError("Choose a ready version with a published voice.")
        endpoint = f"versions/{v['id']}/languages/{a.lang}"
        dub_id = ctx.api.get(endpoint).get("published_dub")
        if not isinstance(dub_id, str) or not re.fullmatch(r"[a-f0-9]{32}", dub_id):
            raise CliError("This version has no published dub for that language. Review and publish a voice in Studio.")
        url = f"/api/v1/{endpoint}/{dub_id}.mp4?released=1"
        ext = f"{a.lang}.v{v['number']}.mp4"
    elif a.what in ("guide", "social-srt", "social-vtt"):
        asset = "guide.zip" if a.what == "guide" else a.what.replace("-", ".")
        url = _q(f"/api/v1/versions/{v['id']}/{asset}", lang=a.lang) if v.get("status") == "ready" else None
        ext = f"v{v.get('number')}.{asset}"
        if a.lang:
            ext = f"{a.lang}.{ext}"
    else:
        if a.lang:
            raise CliError("Use --lang with video, guide, social-vtt or social-srt.")
        field, ext = DOWNLOADS[a.what]
        url = v.get(field)
    if not url:
        raise CliError(f"This film has no {a.what} yet" + (" (it is still rendering)." if v.get("status") != "ready" else "."))
    name = f"{f.get('slug') or f['id']}.{ext}"
    dest = _download_target(a.out, name)
    size = ctx.api.download(url, dest)
    if t.is_json():
        t.out_json({"file": str(dest), "bytes": size, "version": v.get("number")})
        return 0
    t.success(f"Saved {dest} ({size / 1_000_000:.1f} MB, version {v.get('number')}).")
    return 0


# ---------------------------------------------------------------------------- comments
def cmd_comments_list(ctx: Ctx, a) -> int:
    data = ctx.api.get(f"films/{quote(a.film)}/comments")
    comments = data["comments"]
    if not a.all:
        comments = [c for c in comments if not c.get("resolved")]
    if t.is_json():
        t.out_json({**data, "comments": comments})
        return 0
    t.header("Comments", "Studio", a.film)
    if data.get("agentWatching"):
        t.notice(f"{data.get('agent')} is watching comments and will re-record.", "ok")
    if not comments:
        t.empty("No comments yet. Pin one to a moment and send it to your agent: "
                f"`pfa comments add {a.film} \"…\" --at 0:12`.")
        return 0
    for c in comments:
        head = f"{t.accent(t.fmt_time(c['t']))}  {t.strong(c['author'])}  {t.muted(c['id'])}"
        if c.get("sent_to_agent"):
            head += t.muted(" · sent to agent")
        if c.get("resolved"):
            head += " " + t.pill("ready", "resolved")
        print(head)
        if c.get("line"):
            print(t.muted(f"  “{c['line']}”"))
        print(f"  {c['body']}")
        for r in c.get("replies") or []:
            print(f"    {t.accent('↳')} {t.strong(r['author'])}: {r['body']}")
        print()
    return 0


def cmd_comments_add(ctx: Ctx, a) -> int:
    data = {"body": a.body, "t": parse_time(a.at) if a.at else 0, "send_to_agent": not a.no_agent}
    if a.version:
        data["version"] = _version_id(ctx, a.film, a.version)
    c = ctx.api.post(f"films/{quote(a.film)}/comments", data)
    if t.is_json():
        t.out_json(c)
        return 0
    where = f" at {t.fmt_time(c['t'])}" + (f" (“{c['line']}”)" if c.get("line") else "")
    t.success(f"Commented{where}" + ("; sent to the coding agent." if c.get("sent_to_agent") else "."))
    return 0


def cmd_comments_resolve(ctx: Ctx, a) -> int:
    c = ctx.api.patch(f"films/{quote(a.film)}/comments/{quote(a.comment)}", {"resolved": not a.reopen})
    if t.is_json():
        t.out_json(c)
        return 0
    t.success("Reopened." if a.reopen else "Resolved.")
    return 0


# ---------------------------------------------------------------------------- booth
def _mic_input() -> list[str]:
    if sys.platform == "darwin":
        return ["-f", "avfoundation", "-i", ":default"]
    if sys.platform.startswith("linux"):
        return ["-f", "pulse", "-i", "default"] if shutil.which("pactl") else ["-f", "alsa", "-i", "default"]
    if sys.platform == "win32":
        return ["-f", "dshow", "-i", "audio=default"]
    raise CliError("Recording from the microphone is not supported here: record a file and pass --file.")


def _record_mic(dest: Path) -> None:
    if not shutil.which("ffmpeg"):
        raise CliError("ffmpeg is needed to record from the microphone (or pass --file).")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *_mic_input(), "-ac", "1", "-ar", "48000", str(dest)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    print(t.paint(" ● REC ", "red_soft", "red", bold=True) if t.colored() else "[REC]", "Read the line, then press Enter to stop.")
    try:
        input()
    finally:
        if proc.poll() is None:
            try:
                proc.communicate("q", timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
    if not dest.exists() or dest.stat().st_size < 1000:
        err = (proc.stderr.read() if proc.stderr else "") or "no audio was captured"
        raise CliError(f"The recording failed: {err.strip()[:300]}")


def _booth_upload(ctx: Ctx, film_id: str, beat_id: str, path: Path, camera: bool) -> dict:
    ctype = mimetypes.guess_type(path.name)[0] or "audio/webm"
    if path.suffix.lower() == ".webm":
        ctype = "video/webm" if camera else "audio/webm"
    if path.suffix.lower() == ".m4a":
        ctype = "audio/mp4"
    with open(path, "rb") as fh:
        return ctx.api.request("POST", f"films/{quote(film_id)}/booth", files={"media": (path.name, fh, ctype)},
                               data={"beat_id": beat_id, "camera": "1" if camera else "0"}, timeout=300)


def cmd_booth(ctx: Ctx, a) -> int:
    """The booth: read each line yourself; your voice replaces the narrator for that line."""
    f = _film(ctx, a.film)
    beats = (f.get("latest_take") or {}).get("beats") or []
    if not beats:
        raise CliError("Record a take first.")
    ids = [b["id"] for b in beats]
    if a.clear:
        ctx.api.request("DELETE", f"films/{quote(a.film)}/booth", json={"beat_id": a.clear})
        t.success(f"{a.clear} uses the AI voice again.")
        return 0
    if a.file:
        if not a.beat:
            raise CliError("--file needs --beat (which line it reads).")
        if a.beat not in ids:
            raise CliError(f"No beat {a.beat}. Beats: {', '.join(ids)}")
        out = _booth_upload(ctx, a.film, a.beat, Path(a.file), a.camera)
        if t.is_json():
            t.out_json(out)
        else:
            t.success(f"Saved your take of {a.beat}. Render a new cut to hear it: `pfa films render {a.film} --watch`.")
        return 0
    if not sys.stdin.isatty():
        raise CliError("The teleprompter needs a terminal. Pass --beat and --file to upload a recording instead.")
    recorded = {b["beat_id"] for b in f.get("booth") or []}
    todo = [b for b in beats if not a.beat or b["id"] == a.beat]
    t.header("The booth", f["title"], "Read each line yourself. Your take replaces the AI voice for that line. "
                                     "Enter records, Enter again stops; s skips, q quits.")
    import tempfile

    saved = 0
    for b in todo:
        print(t.muted(b["id"] + (" · recorded before" if b["id"] in recorded else "")))
        print(t.paint(b["say"], bold=True) if t.colored() else b["say"])
        choice = input(t.muted("Enter to record, s to skip, q to quit: ")).strip().lower()
        if choice == "q":
            break
        if choice == "s":
            continue
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / f"{b['id']}.m4a"
            _record_mic(dest)
            _booth_upload(ctx, a.film, b["id"], dest, False)
        saved += 1
        t.success(f"Saved your take of {b['id']}.")
        print()
    if saved:
        print(t.muted(f"Render a new cut when you are done: `pfa films render {a.film} --watch`."))
    return 0


# ---------------------------------------------------------------------------- record / activity / prompts
def _agent_cmd(agent: str, prompt: str) -> list[str] | None:
    if agent == "claude":
        return ["claude", prompt]
    if agent == "codex":
        return ["codex", prompt]
    if agent == "copilot":
        return ["copilot", "-p", prompt]
    return None


def cmd_record(ctx: Ctx, a) -> int:
    """The Record dialog: the prompt to paste into a coding agent, or run it with --run."""
    if a.run and not shutil.which((_agent_cmd(a.run, "") or [""])[0]):
        # Checked first: a request made for an agent that cannot start would sit on the Films page.
        raise CliError(f"{AGENTS.get(a.run, a.run)} is not on the PATH here. Leave out --run and paste the prompt instead.")
    brand = ctx.brand()
    mode = "docs" if a.docs else "missing" if a.missing else "film"
    body = {"brand": brand["id"], "featureIds": a.feature or [], "docsSectionIds": a.section or [], "film": a.film,
            "instructions": a.notes or "", "ownLogin": bool(a.own_login), "mode": mode}
    brief = {k: getattr(a, k) for k in ("audience", "outcome", "profile", "hook", "seconds", "format") if getattr(a, k, None)}
    if brief:
        body["brief"] = brief
    out = ctx.api.post("record/prompt", body)
    if t.is_json():
        t.out_json(out)
        return 0
    heading = {"film": "A film of your product", "docs": "The films your docs need", "missing": "Films of every feature without one"}
    if a.film:
        heading["film"] = "A new take"
    t.header(heading[mode], "Record a film" if mode == "film" else "Record films",
             "Paste the prompt into the coding agent you already use. It records a throwaway copy of your app on your "
             "machine and uploads a take that passed every check.")
    t.code(out["prompt"])
    print()
    print(t.muted(f"Request {out['requestId']}" + (" · includes a 14-day token scoped to this brand" if out.get("token") else "")))
    if a.copy and copy_to_clipboard(out["prompt"]):
        t.success("Prompt copied.")
    if a.run:
        argv = _agent_cmd(a.run, out["prompt"]) or []
        print(t.muted(f"Starting {AGENTS.get(a.run, a.run)}…"))
        return subprocess.run(argv, check=False).returncode
    print(t.muted("Follow the agent's progress with `pfa activity`. In Claude Code or Copilot with the tools installed "
                  "you can also type /record_film."))
    return 0


def cmd_activity(ctx: Ctx, a) -> int:
    reqs = ctx.api.get("record/requests")
    if not a.all:
        now = time.time()
        reqs = [r for r in reqs if r.get("state") and r["state"] != "done"
                and now - datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00")).timestamp() < 86400]
    if t.is_json():
        t.out_json(reqs)
        return 0
    t.header("Agents at work", ctx.brand()["name"])
    if not reqs:
        t.empty("No agent is recording right now." + ("" if a.all else " `--all` shows earlier requests."))
        return 0
    rows = []
    for r in reqs:
        pr = r.get("pull_request") or {}
        what = (f"#{pr['number']} {pr.get('title') or ''}".strip() if pr.get("number")
                else f"New take of “{r['film_title']}”" if r.get("film_title") else ", ".join(r.get("features") or []))
        detail = " · ".join(x for x in [SOURCES.get(r["source"], r["source"]), what,
                                        (r.get("reason") or "").replace("_", " "), r.get("note") or ""] if x)
        checks = " ".join(t.pill({"ok": "ready", "stop": "failed"}.get(v, "stale"), f"{k}: {v}")
                          for k, v in (r.get("check_summary") or {}).items())
        rows.append([t.pill(r.get("state") or "draft"), t.strong(r.get("agent") or "Coding agent"), detail + ("  " + checks if checks else ""),
                     t.ago(r.get("updated_at"))])
    t.table(["State", "Agent", "What", "Updated"], rows, flex=2)
    return 0


def cmd_prompts(ctx: Ctx | None, a) -> int:
    import asyncio

    from . import mcp_server

    prompts = asyncio.run(mcp_server.server.list_prompts())
    if t.is_json():
        t.out_json([{"name": p.name, "title": p.title, "description": p.description,
                     "arguments": [x.name for x in (p.arguments or [])]} for p in prompts])
        return 0
    t.header("Slash commands", "MCP prompts", "Claude Code: /mcp__product-film-ai__<name>  ·  VS Code: /mcp.product-film-ai.<name>  ·  "
                                              "here: pfa prompt <name> [--run claude|codex|copilot]")
    t.table(["Name", "Arguments", "What it does"],
            [[t.accent(p.name), ", ".join(x.name for x in (p.arguments or [])) or "–", p.description] for p in prompts], flex=2)
    return 0


def cmd_prompt(ctx: Ctx | None, a) -> int:
    import asyncio

    from . import mcp_server

    args = dict(pairs(a.arg, "--arg"))
    if a.name == "record_film" and a.feature:
        args["feature"] = a.feature
    if a.name == "launch_posts" and a.platforms:
        args["platforms"] = a.platforms
    try:
        res = asyncio.run(mcp_server.server.get_prompt(a.name, args))
    except Exception as exc:  # noqa: BLE001 - an unknown prompt or argument, said plainly
        raise CliError(f"{exc}. `pfa prompts` lists them.") from None
    text = "\n".join(m.content.text for m in res.messages if getattr(m.content, "text", None))
    if t.is_json():
        t.out_json({"name": a.name, "prompt": text})
        return 0
    if a.run:
        argv = _agent_cmd(a.run, text)
        if not argv or not shutil.which(argv[0]):
            raise CliError(f"{AGENTS.get(a.run, a.run)} is not on the PATH here.")
        return subprocess.run(argv, check=False).returncode
    if sys.stdout.isatty():
        t.code(text)
    else:
        print(text)
    if a.copy and copy_to_clipboard(text):
        t.success("Prompt copied.")
    return 0


# ---------------------------------------------------------------------------- features
def cmd_features_list(ctx: Ctx, a) -> int:
    brand = ctx.brand()
    data = ctx.api.get(_q("features", brandId=brand["id"], limit=a.limit, without="film" if a.without_film else None, search=a.search))
    if t.is_json():
        t.out_json(data)
        return 0
    t.header("Features", brand["name"], "What your product does, and which parts have a film.")
    feats = data["features"]
    if not feats:
        t.empty("No features yet. `pfa features add \"Send an invoice\" --routes /invoices/new`.")
    else:
        rows = []
        for f in feats:
            films = ", ".join(f"{x['title']} {t.pill(x['status'])}" for x in f.get("films") or []) or t.muted("No film yet")
            rows.append([t.accent(f["id"]), t.strong(f["title"]) + ("  " + t.muted(" ".join(f["routes"])) if f.get("routes") else ""),
                         f"{f['source']} · {t.ago(f.get('created_at'))}", films])
        t.table(["Feature", "Title", "Source", "Films"], rows, flex=1)
    if data.get("docsSectionsWithoutFilm"):
        print()
        print(t.muted(f"{data['docsSectionsWithoutFilm']} docs sections still need a film. See `pfa docs`."))
    return 0


def cmd_features_add(ctx: Ctx, a) -> int:
    brand = ctx.brand()
    routes = [r.strip() for r in (a.routes or "").split(",") if r.strip()]
    f = ctx.api.post("features", {"brand": brand["id"], "title": a.title, "description": a.description or "", "routes": routes})
    if t.is_json():
        t.out_json(f)
        return 0
    t.success(f"Added {f['id']} “{f['title']}”. Record it: `pfa record --feature {f['id']}`.")
    return 0


def cmd_features_delete(ctx: Ctx, a) -> int:
    confirm(a, f"Delete the feature {a.feature}?")
    ctx.api.delete(f"features/{quote(a.feature)}")
    if t.is_json():
        t.out_json({"feature": a.feature, "deleted": True})
        return 0
    t.success(f"Deleted {a.feature}.")
    return 0


# ---------------------------------------------------------------------------- docs
def _docs_todo(ctx: Ctx) -> dict:
    return ctx.api.get(_q("docs/todo", brandId=ctx.brand()["id"]))


def cmd_docs(ctx: Ctx, a) -> int:
    todo = _docs_todo(ctx)
    if t.is_json():
        t.out_json(todo)
        return 0
    t.header("Docs films", ctx.brand()["name"], "Sections of your docs that show something being done, and their films.")
    if not todo["sources"]:
        t.empty("No docs connected. `pfa docs connect https://docs.yourproduct.com` (any static site; Mintlify, GitBook "
                "and Docusaurus via llms.txt or sitemap.xml).")
        return 0
    t.section("Connected docs")
    t.table(["Source", "Address", "Status", "Sections", "Read"], [
        [t.accent(s["id"]), s["url"], t.pill("ready" if s["status"] == "done" else "failed" if s["status"] == "failed" else "rendering",
                                            s["status"]),
         f"{s['sections']['show_action']}/{s['sections']['total']} show an action · {s['sections']['with_film']} have a film",
         t.ago(s.get("last_read_at"))] for s in todo["sources"]], flex=1)
    for s in todo["sources"]:
        if s.get("error"):
            t.notice(f"{s['url']}: {s['error']}", "err")
    if todo.get("sectionsShowingAction"):
        print()
        print("  ".join(t.pill(p, f"{todo['counts'].get(k, 0)} · {label}") for k, label, p in DOC_STATES))
    t.section(f"Films to record ({len(todo['toRecord'])}" + (f" of {len(todo['toRecord']) + todo['more']}" if todo.get("more") else "") + ")")
    if todo.get("reading"):
        print(t.muted("Reading your docs…"))
    if not todo["toRecord"]:
        t.empty("Every section that shows an action has a current film.")
    for i, r in enumerate(todo["toRecord"], 1):
        tag = " " + t.pill("stale", "New take") if r["kind"] == "retake" else ""
        print(f"{t.accent(str(i).rjust(2))}  {t.strong(r['title'])}{tag}")
        if r.get("reason"):
            print("    " + t.muted(r["reason"]))
        print("    " + t.muted(" · ".join(r.get("sections") or [])))
    if todo["toRecord"]:
        print()
        print(t.muted("`pfa docs record <n>` makes the prompt for one; `pfa docs record --all` for all of them."))
    return 0


def cmd_docs_connect(ctx: Ctx, a) -> int:
    src = ctx.api.post("docs/sources", {"brand": ctx.brand()["id"], "url": a.url})
    if t.is_json():
        t.out_json(src)
        return 0
    t.success(f"Connected {src['url']} ({src['id']}). Reading it now; `pfa docs` shows the sections as they come in.")
    return 0


def cmd_docs_refresh(ctx: Ctx, a) -> int:
    src = ctx.api.post(f"docs/sources/{quote(a.source)}")
    if t.is_json():
        t.out_json(src)
        return 0
    t.success(f"Reading {src['url']} again.")
    return 0


def cmd_docs_remove(ctx: Ctx, a) -> int:
    confirm(a, f"Disconnect {a.source}? Its sections and their film links are removed.")
    ctx.api.delete(f"docs/sources/{quote(a.source)}")
    if t.is_json():
        t.out_json({"source": a.source, "removed": True})
        return 0
    t.success(f"Disconnected {a.source}.")
    return 0


def cmd_docs_sections(ctx: Ctx, a) -> int:
    secs = ctx.api.get(_q("docs/sections", brandId=ctx.brand()["id"], sourceId=a.source))
    if not a.all:
        secs = [s for s in secs if s["state"] != "not_needed"]
    if t.is_json():
        t.out_json(secs)
        return 0
    t.header("Sections", "Docs films", "product-film-ai guesses which sections show something being done. Correct a guess "
                                       "with `pfa docs need <section> yes|no|auto`; it sticks after the docs are read again.")
    if not secs:
        t.empty("No sections" + ("." if a.all else " need a film. `--all` lists every section."))
        return 0
    page = None
    for s in secs:
        if s["page_url"] != page:
            page = s["page_url"]
            t.section(s.get("page_title") or page)
            print(t.muted(page))
        state = s["state"]
        label = t.pill(DOC_STATE_PILL[state], DOC_STATE_LABEL[state]) if state in DOC_STATE_PILL else t.muted(DOC_STATE_LABEL[state])
        need = ("needs a film" if s["shows_action"] else "no film") + (" (set by you)" if s["overridden"] else " (auto)")
        films = ", ".join(f["title"] for f in s.get("films") or [])
        print(f"  {t.accent(s['id'])}  {t.strong(s['heading'])}  {label}  {t.muted(need)}" + (f"  {films}" if films else ""))
    return 0


def cmd_docs_need(ctx: Ctx, a) -> int:
    value = {"yes": True, "no": False, "auto": None}[a.value]
    out = ctx.api.patch(f"docs/sections/{quote(a.section)}", {"shows_action": value})
    if t.is_json():
        t.out_json(out)
        return 0
    t.success(f"{a.section}: " + ("needs a film" if out["shows_action"] else "no film needed")
              + (" (your call)" if out["overridden"] else " (back to the detector's call)"))
    return 0


def cmd_docs_embeds(ctx: Ctx, a) -> int:
    out = ctx.api.get(_q("docs/embeds", brandId=ctx.brand()["id"], format=a.format, sourceId=a.source))
    if t.is_json():
        t.out_json(out)
        return 0
    t.header("Embeds for your docs", "Docs films")
    print(t.strong("One script tag places every film under its heading"))
    t.code(out["script"])
    print(t.muted("Add it to your docs site's layout, or paste each snippet below under its heading."))
    if out.get("private"):
        print()
        t.notice(f"{len(out['private'])} docs film(s) are private and play in no embed. Make them unlisted or public "
                 "(`pfa films visibility <film> unlisted`).")
    if not out["pages"]:
        print()
        t.empty("No finished docs films yet.")
    for p in out["pages"]:
        t.section(p["page"])
        for e in p["embeds"]:
            print(f"{t.strong('Under “' + e['heading'] + '”')}  {t.muted(e['format'])}")
            t.code(e["snippet"])
            print()
    return 0


def cmd_docs_record(ctx: Ctx, a) -> int:
    if a.all:
        a.docs, a.missing, a.feature, a.section, a.film = True, False, None, None, None
        return cmd_record(ctx, a)
    if a.n is None:
        raise CliError("Name the entry to record (its number in `pfa docs`) or pass --all.")
    todo = _docs_todo(ctx)
    items = todo["toRecord"]
    if not 1 <= a.n <= len(items):
        raise CliError(f"There are {len(items)} films to record; pick 1 to {len(items)}." if items else "Nothing to record.")
    item = items[a.n - 1]
    a.docs, a.missing, a.feature = False, False, None
    a.section, a.film = item["start"]["docsSectionIds"], item["start"].get("filmId")
    return cmd_record(ctx, a)


# ---------------------------------------------------------------------------- posts (launch planner)
def cmd_posts_list(ctx: Ctx, a) -> int:
    posts = ctx.api.get("posts")
    if a.status:
        posts = [p for p in posts if p["status"] == a.status]
    if t.is_json():
        t.out_json(posts)
        return 0
    t.header("Launch planner", ctx.brand()["name"], "Each post carries the film's social clip and goes out through your post "
                                                   "webhook (Zapier, Make, n8n, Buffer…).")
    postable = ctx.api.get(_q("posts/postable", brandId=ctx.brand()["id"]))
    if not postable.get("postWebhookConfigured"):
        t.notice("No post webhook yet. Add one with `pfa brand set post_webhook_url=https://…` so scheduled posts can go out.")
        print()
    if not posts:
        t.empty("No posts yet. `pfa posts add --film <film> --platform x --text \"…\"`, or ask your agent: "
                "“write launch posts for our newest films with film_plan_posts”.")
        return 0
    for p in posts:
        when = t.local_time(p["scheduled_at"]) if p.get("scheduled_at") else "no time set"
        head = f"{t.accent(p['id'])}  {t.strong(p['film_title'])}  {t.pill('draft', p['platform'])} {t.pill(p['status'])}  {t.muted(when)}"
        if p.get("written_by"):
            head += t.muted(f"  written by {p['written_by']}")
        print(head)
        for line in p["text"].splitlines() or [""]:
            print("  " + line)
        if p.get("error"):
            t.notice(p["error"], "err")
        print()
    return 0


def cmd_posts_postable(ctx: Ctx, a) -> int:
    out = ctx.api.get(_q("posts/postable", brandId=ctx.brand()["id"]))
    if t.is_json():
        t.out_json(out)
        return 0
    t.header("Films you can post", "Launch planner")
    if not out["films"]:
        t.empty("No published films yet.")
        return 0
    t.table(["Film", "Title", "Social clip", "Posts", "Share link"], [
        [t.accent(f["film"]), f["title"], "ready" if f.get("socialClipReady") else "–", len(f.get("posts") or []), f["shareUrl"]]
        for f in out["films"]], flex=1)
    return 0


def _text_arg(a) -> str:
    if a.text == "-":
        return sys.stdin.read().strip()
    return a.text


def cmd_posts_add(ctx: Ctx, a) -> int:
    text = _text_arg(a)
    limit = POST_LIMITS[a.platform]
    if len(text) > limit:
        raise CliError(f"{a.platform} posts are at most {limit} characters (this one is {len(text)}).")
    item: dict[str, Any] = {"film": a.film, "platform": a.platform, "text": text}
    when = parse_when(a.at)
    if when:
        item["scheduled_at"] = when
    out = ctx.api.post("posts", {"posts": [item], "schedule": bool(a.schedule)})
    if t.is_json():
        t.out_json(out)
        return 0
    p = out["posts"][0]
    t.success(f"Saved {p['id']} as {p['status']} ({len(text)}/{limit}).")
    return 0


def cmd_posts_edit(ctx: Ctx, a) -> int:
    body: dict[str, Any] = {}
    if a.text is not None:
        body["text"] = _text_arg(a)
    if a.platform:
        body["platform"] = a.platform
    when = parse_when(a.at)
    if when is not None:
        body["scheduled_at"] = when or None
    if not body:
        raise CliError("Nothing to change: --text, --platform or --at.")
    p = ctx.api.patch(f"posts/{quote(a.post)}", body)
    if t.is_json():
        t.out_json(p)
        return 0
    t.success(f"Saved {p['id']}.")
    return 0


def cmd_posts_schedule(ctx: Ctx, a) -> int:
    body: dict[str, Any] = {"status": "scheduled"}
    when = parse_when(a.at)
    if when:
        body["scheduled_at"] = when
    p = ctx.api.patch(f"posts/{quote(a.post)}", body)
    if t.is_json():
        t.out_json(p)
        return 0
    t.success(f"Scheduled {p['id']} for {t.local_time(p['scheduled_at'])}.")
    return 0


def cmd_posts_unschedule(ctx: Ctx, a) -> int:
    p = ctx.api.patch(f"posts/{quote(a.post)}", {"status": "draft"})
    if t.is_json():
        t.out_json(p)
        return 0
    t.success(f"{p['id']} is a draft again.")
    return 0


def cmd_posts_schedule_all(ctx: Ctx, a) -> int:
    drafts = [p for p in ctx.api.get("posts") if p["status"] == "draft" and p.get("scheduled_at")]
    done = [ctx.api.patch(f"posts/{quote(p['id'])}", {"status": "scheduled"}) for p in drafts]
    if t.is_json():
        t.out_json(done)
        return 0
    t.success(f"{len(done)} post(s) scheduled.")
    return 0


def cmd_posts_delete(ctx: Ctx, a) -> int:
    ctx.api.delete(f"posts/{quote(a.post)}")
    if t.is_json():
        t.out_json({"post": a.post, "deleted": True})
        return 0
    t.success(f"Deleted {a.post}.")
    return 0


# ---------------------------------------------------------------------------- runners and jobs
def _job_source(j: dict) -> str:
    if j.get("source") == "github":
        return f"PR #{(j.get('pull_request') or {}).get('number', '?')}"
    return {"auto": "Auto-refresh", "runner": "On request"}.get(j.get("source"), "Prompt")


def cmd_runners_list(ctx: Ctx, a) -> int:
    rs = ctx.api.get("runners")
    if t.is_json():
        t.out_json(rs)
        return 0
    t.header("Runners", "Record films from anywhere", "A runner is any machine with your repo and a coding agent. It records "
                                                      "requests, out-of-date films and merged pull requests, nobody at the keyboard.")
    if not rs:
        t.empty("No runners yet.")
    else:
        t.table(["Runner", "Name", "Status", "Seen", "Agents", "Repos"], [
            [t.accent(r["id"]), t.strong(r["name"]), t.pill("disabled" if not r["enabled"] else "online" if r["online"] else "offline"),
             "just now" if r["online"] else t.ago(r.get("last_seen")), ", ".join(AGENTS.get(x, x) for x in r["agents"]) or "none found",
             ", ".join(r["repos"])] for r in rs], flex=5)
    t.section("Add a machine")
    t.code("pfa login                          # once, on that machine\n"
           "cd ~/code/your-app && pfa runner   # Claude Code, Codex or Copilot CLI if installed\n"
           "pfa runner --repo ~/code/app --repo ~/code/docs\n"
           "pfa runner --agent-cmd 'my-agent --prompt {prompt}'")
    return 0


def _runner_id(ctx: Ctx, ref: str) -> str:
    for r in ctx.api.get("runners"):
        if ref in (r["id"], r["name"]):
            return r["id"]
    raise CliError(f"No runner {ref!r}. `pfa runners` lists them.")


def cmd_runners_toggle(ctx: Ctx, a) -> int:
    r = ctx.api.patch(f"runners/{_runner_id(ctx, a.runner)}", {"enabled": a.action == "resume"})
    if t.is_json():
        t.out_json(r)
        return 0
    t.success(f"{r['name']} is {'taking jobs' if r['enabled'] else 'paused'}.")
    return 0


def cmd_runners_remove(ctx: Ctx, a) -> int:
    rid = _runner_id(ctx, a.runner)
    confirm(a, f"Remove {a.runner}? Its queued jobs are dropped. Start `pfa runner` again to bring it back.")
    ctx.api.delete(f"runners/{rid}")
    if t.is_json():
        t.out_json({"runner": rid, "removed": True})
        return 0
    t.success(f"Removed {a.runner}.")
    return 0


def cmd_jobs_list(ctx: Ctx, a) -> int:
    jobs = ctx.api.get(_q("runner-jobs", status=a.status))
    if t.is_json():
        t.out_json(jobs)
        return 0
    t.header("Jobs", "Runners")
    if not jobs:
        t.empty("No jobs yet. `pfa jobs record --feature <id>` asks a runner for a film.")
        return 0
    t.table(["Job", "Status", "Step", "Source", "Runner", "Film", "Queued"], [
        [t.accent(j["id"]), t.pill(j["status"]), (j.get("step") or "") + (f" {t.muted(j['error'][:80])}" if j.get("error") else ""),
         _job_source(j), f"{j['runner_name']} · {AGENTS.get(j['agent'], j['agent'])}", j.get("film") or "–", t.ago(j.get("created_at"))]
        for j in jobs], flex=2)
    return 0


def cmd_jobs_show(ctx: Ctx, a) -> int:
    j = ctx.api.get(f"runner-jobs/{quote(a.job)}")
    if t.is_json() and not a.follow:
        t.out_json(j)
        return 0
    t.header(j["id"], "Runner job")
    facts = f"{_job_source(j)} · {j['runner_name']} · {AGENTS.get(j['agent'], j['agent'])}" + (f" · {j['repo']}" if j.get("repo") else "")
    print(f"{t.pill(j['status'])}  {t.muted(facts)}")
    pr = j.get("pull_request") or {}
    t.kv([("Step", j.get("step")), ("Pull request", f"#{pr['number']} {pr.get('title', '')} {pr.get('url', '')}" if pr.get("number") else None),
          ("Queued", t.ago(j.get("created_at"))), ("Started", t.ago(j["started_at"]) if j.get("started_at") else None),
          ("Finished", t.ago(j["finished_at"]) if j.get("finished_at") else None), ("Studio", j.get("studio_url")),
          ("Share", j.get("share_url"))])
    if j.get("error"):
        t.notice(j["error"], "info" if j["status"] == "skipped" else "err")
    t.section("The agent's output")
    log = j.get("log") or ""
    print(log.rstrip() if log else t.muted("Waiting for the agent's first output…" if j["status"] in JOB_OPEN else "No output was reported."))
    if not a.follow:
        return 0
    seen = len(log)
    while j["status"] in JOB_OPEN:
        time.sleep(3)
        j = ctx.api.get(f"runner-jobs/{quote(a.job)}")
        log = j.get("log") or ""
        if len(log) > seen:
            sys.stdout.write(log[seen:])
            sys.stdout.flush()
        seen = len(log)
    print()
    print(f"{t.pill(j['status'])}  {j.get('step') or ''}")
    return 0 if j["status"] in ("succeeded", "skipped") else 1


def cmd_jobs_record(ctx: Ctx, a) -> int:
    if not a.feature and not a.film and not a.section:
        raise CliError("Name what to film: --feature <id>, --film <id> or --section <id>.")
    body: dict[str, Any] = {"brand": ctx.brand()["id"], "agent": a.agent, "instructions": a.notes, "repo": a.repo,
                            "runner": _runner_id(ctx, a.runner) if a.runner else None}
    if a.feature:
        body["featureIds"] = a.feature
    if a.section:
        body["docsSectionIds"] = a.section
    if a.film:
        body["film"] = a.film
    job = ctx.api.post("runner-jobs", {k: v for k, v in body.items() if v not in (None, "")})
    if t.is_json() and not a.follow:
        t.out_json(job)
        return 0
    t.success(f"Queued {job['id']} on {job['runner_name']}.")
    if a.follow:
        a.job = job["id"]
        return cmd_jobs_show(ctx, a)
    print(t.muted(f"`pfa jobs show {job['id']} --follow` streams the agent's output."))
    return 0


def cmd_jobs_stop(ctx: Ctx, a) -> int:
    j = ctx.api.post(f"runner-jobs/{quote(a.job)}")
    if t.is_json():
        t.out_json(j)
        return 0
    t.success(f"{j['id']}: {t.pill(j['status'])}")
    return 0


# ---------------------------------------------------------------------------- brand & look
BRAND_FIELDS = {"name", "website", "badge", "notify_webhook_url", "post_webhook_url", "auto_refresh", "auto_refresh_publish",
                "pr_films", "repo_remotes"}
AUTO_REFRESH = {"off": "Flag it; we re-record by hand", "docs": "Re-record films in the docs on a runner",
                "all": "Re-record every film on a runner"}


def cmd_brand_show(ctx: Ctx, a) -> int:
    b = ctx.api.get(f"brands/{ctx.brand()['id']}")
    if t.is_json():
        t.out_json(b)
        return 0
    t.header(b["name"], "Brand & look", "Every film is cut in your brand. Change anything with `pfa brand set KEY=VALUE`.")
    t.kv([("ID", b["id"]), ("Website", b.get("website")), ("Logo", "yes" if b.get("logo_url") else "none (`pfa brand logo <file>`)"),
          ("Website read", b["read_status"] + (f" · {b['read_error']}" if b.get("read_error") else "")),
          ("End card badge", "on" if b.get("badge") else "off")])
    look = b.get("look") or {"colors": b["colors"], "fonts": b["fonts"], "sources": {}}
    src = look.get("sources") or {}
    names = {"you": "set by you", "app": "from your product", "website": "from your website", "default": "default"}

    def where(key: str) -> str:
        return t.muted(f"  ({names.get(src.get(key, 'default'), src.get(key))})")

    t.section("Colours (what films are cut in)")
    t.kv([(k.capitalize(), t.swatch(v) + v + where(f"colors.{k}")) for k, v in look["colors"].items()])
    t.section("Fonts")
    t.kv([(k.capitalize(), (v or "") + where(f"fonts.{k}")) for k, v in look["fonts"].items()])
    t.section("Film defaults")
    st = b.get("style") or {}
    voice = dict(VOICES).get(st.get("voice"), st.get("voice"))
    t.kv([("Narrator", voice), ("Music", f"{st.get('music')} · volume {st.get('music_volume')}"), ("Background", st.get("background")),
          ("Frame", st.get("frame")), ("Quality", st.get("quality")), ("Auto zoom", f"{st.get('zoom')} · strength {st.get('zoom_strength')}")]
         + [(label, "on" if st.get(k) else "off") for k, label in STYLE_LABELS.items()])
    t.section("Keep films current")
    t.kv([("When a film goes out of date", AUTO_REFRESH.get(b["auto_refresh"], b["auto_refresh"])),
          ("Publish re-records at once", "on" if b.get("auto_refresh_publish") else "off (they wait for you)"),
          ("A film of every merged PR", "on" if b.get("pr_films") else "off")])
    t.section("Integrations")
    t.kv([("Repos", ", ".join(b.get("repo_remotes") or [])), ("“Film ready” webhook", b.get("notify_webhook_url")),
          ("Post webhook", b.get("post_webhook_url"))])
    print()
    print(t.muted("Values you set win over what is learned from your product; `pfa brand set unlock=colors.primary` hands one back."))
    print(t.muted("`pfa brand webhook` prints the GitHub webhook; `pfa brand embed` the docs script tag."))
    return 0


def cmd_brand_set(ctx: Ctx, a) -> int:
    brand = ctx.api.get(f"brands/{ctx.brand()['id']}")
    body: dict[str, Any] = {}
    colors = dict(brand["colors"])
    fonts = dict(brand.get("fonts") or {})
    locked = set(brand.get("locked") or [])
    style: dict[str, Any] = {}
    for k, v in pairs(a.pairs, "pfa brand set"):
        key = k.replace("-", "_")
        if key.startswith("colors.") or key.startswith("color."):
            c = key.split(".", 1)[1]
            if c not in colors:
                raise CliError("Colours are primary, accent, background and text.")
            colors[c] = v
            body["colors"] = colors
            locked.add(f"colors.{c}")
            body["locked"] = sorted(locked)
        elif key.startswith("fonts.") or key.startswith("font."):
            f = key.split(".", 1)[1]
            if f not in ("heading", "body"):
                raise CliError("Fonts are heading and body.")
            fonts[f] = v
            body["fonts"] = fonts
            locked.add(f"fonts.{f}")
            body["locked"] = sorted(locked)
        elif key == "unlock":
            for item in [x.strip() for x in v.split(",") if x.strip()]:
                if item == "all":
                    locked.clear()
                elif item not in {f"colors.{c}" for c in colors} | {"fonts.heading", "fonts.body"}:
                    raise CliError("unlock takes colors.<name>, fonts.heading, fonts.body or all.")
                else:
                    locked.discard(item)
            body["locked"] = sorted(locked)
        elif key.startswith("style."):
            s = key.split(".", 1)[1]
            if s not in STYLE_OPTIONS:
                raise CliError(f"Unknown style key {s!r}. Keys: {', '.join(STYLE_OPTIONS)}.")
            style[s] = parse_value(v) if s not in ("voice", "music", "quality", "frame", "background", "zoom") else v
        elif key == "repo_remotes":
            body[key] = [x.strip() for x in v.replace("\n", ",").split(",") if x.strip()]
        elif key in ("badge", "auto_refresh_publish", "pr_films"):
            body[key] = bool(parse_value(v))
        elif key == "auto_refresh":
            if v not in AUTO_REFRESH:
                raise CliError("auto_refresh is off, docs or all.")
            body[key] = v
        elif key in BRAND_FIELDS:
            body[key] = v
        else:
            raise CliError(f"Unknown brand setting {k!r}. Settings: {', '.join(sorted(BRAND_FIELDS))}, colors.<name>, fonts.<heading|body>, unlock, style.<key>.")
    if style:
        body["style"] = {**(brand.get("style") or {}), **style}
    if not body:
        raise CliError("Nothing to change: pfa brand set name=Acme style.voice=en-GB-SoniaNeural colors.primary=#fb651e …")
    b = ctx.api.patch(f"brands/{brand['id']}", body)
    if t.is_json():
        t.out_json(b)
        return 0
    t.success("Saved." + (" Reading the new website for its logo, colours and fonts." if "website" in body and body["website"] else ""))
    return 0


def cmd_brand_logo(ctx: Ctx, a) -> int:
    path = Path(a.file)
    ctype = mimetypes.guess_type(path.name)[0] or ""
    if ctype not in ("image/png", "image/jpeg", "image/webp"):
        raise CliError("The logo is a PNG, JPEG or WebP file.")
    with open(path, "rb") as fh:
        b = ctx.api.request("PATCH", f"brands/{ctx.brand()['id']}", files={"logo": (path.name, fh, ctype)})
    if t.is_json():
        t.out_json(b)
        return 0
    t.success("Logo uploaded.")
    return 0


def cmd_brand_read(ctx: Ctx, a) -> int:
    bid = ctx.brand()["id"]
    out = ctx.api.post(f"brands/{bid}/read")
    if a.wait:
        deadline = time.time() + 120
        while time.time() < deadline:
            time.sleep(2)
            b = ctx.api.get(f"brands/{bid}")
            if b["read_status"] not in ("queued", "reading"):
                out = {"status": b["read_status"], "error": b.get("read_error")}
                break
    if t.is_json():
        t.out_json(out)
        return 0
    if out["status"] == "failed":
        t.error(f"Website read failed: {out.get('error')}")
        return 1
    t.success("Website read " + ("done. `pfa brand` shows what was found." if out["status"] == "done" else "queued."))
    return 0


def cmd_brand_use(ctx: Ctx, a) -> int:
    a.brand_opt = a.brand
    b = ctx.brand()
    cfg = load_config()
    cfg.brand_id = str(b["id"])
    save_config(cfg)
    if t.is_json():
        t.out_json({"brand": b["id"], "name": b["name"]})
        return 0
    t.success(f"Commands now act for {b['name']} (brand {b['id']}).")
    return 0


def cmd_brand_list(ctx: Ctx, a) -> int:
    brands = ctx.api.get("brands")
    if t.is_json():
        t.out_json(brands)
        return 0
    current = ctx.brand()["id"]
    t.header("Brands", ctx.me["workspace"]["name"])
    t.table(["", "ID", "Brand", "Website", "Colours"], [
        [t.accent("●") if b["id"] == current else "", b["id"], b["name"], b.get("website"),
         "".join(t.swatch(c) for c in b["colors"].values()) or " ".join(b["colors"].values())] for b in brands])
    return 0


def cmd_brand_create(ctx: Ctx, a) -> int:
    b = ctx.api.post("brands", {"name": a.name, "website": a.website or ""})
    if t.is_json():
        t.out_json(b)
        return 0
    t.success(f"Created {b['name']} (brand {b['id']}). `pfa brand use {b['id']}` to work in it.")
    return 0


def cmd_brand_webhook(ctx: Ctx, a) -> int:
    b = ctx.api.get(f"brands/{ctx.brand()['id']}")
    hook = f"{ctx.public_url}/api/v1/integrations/github/{b['id']}"
    secret = b.get("github_webhook_secret")
    if t.is_json():
        t.out_json({"payloadUrl": hook, "secret": secret, "contentType": "application/json", "events": ["push", "pull_request"]})
        return 0
    t.header("GitHub webhook", "Brand & look", "In your repo: Settings → Webhooks → Add webhook, content type application/json, "
                                              "events push and pull requests.")
    t.kv([("Payload URL", hook), ("Secret", secret or "(owners and editors only)")])
    return 0


def cmd_brand_embed(ctx: Ctx, a) -> int:
    b = ctx.brand()
    script = f'<script async src="{ctx.public_url}/embed.js" data-key="{b["embed_key"]}"></script>'
    if t.is_json():
        t.out_json({"script": script})
        return 0
    t.header("Docs embeds", "Brand & look", "One script tag on your docs site places every docs film under its heading.")
    t.code(script)
    return 0


# ---------------------------------------------------------------------------- settings: team, tokens, GitHub Action
def _member(ctx: Ctx, ref: str) -> dict:
    for m in ctx.api.get("members"):
        if ref in (str(m["id"]), m["email"]):
            return m
    raise CliError(f"No member {ref!r}. `pfa team` lists them.")


def cmd_team_list(ctx: Ctx, a) -> int:
    ms = ctx.api.get("members")
    if t.is_json():
        t.out_json(ms)
        return 0
    t.header("Team", ctx.me["workspace"]["name"], f"You are {ctx.me.get('role')}.")
    t.table(["ID", "Name", "Email", "Role"], [
        [t.accent(str(m["id"])), (m["name"] or m["email"]) + (t.muted(" (you)") if m["user"] == ctx.me["id"] else ""), m["email"], m["role"]]
        for m in ms])
    if ctx.me.get("role") == "owner":
        print()
        print(t.muted("`pfa team invite <email> --role editor` · `pfa team role <email> viewer` · `pfa team remove <email>`"))
    return 0


def cmd_team_invite(ctx: Ctx, a) -> int:
    m = ctx.api.post("members", {"email": a.email, "role": a.role})
    if t.is_json():
        t.out_json(m)
        return 0
    t.success(f"Invited {m['email']} as {m['role']}.")
    return 0


def cmd_team_role(ctx: Ctx, a) -> int:
    m = _member(ctx, a.member)
    out = ctx.api.patch(f"members/{m['id']}", {"role": a.role})
    if t.is_json():
        t.out_json(out)
        return 0
    t.success(f"{out['name'] or out['email']} is now {out['role']}.")
    return 0


def cmd_team_remove(ctx: Ctx, a) -> int:
    if a.action == "leave":
        m = next((x for x in ctx.api.get("members") if x["user"] == ctx.me["id"]), None)
        if not m:
            raise CliError("You are not in this workspace.")
        confirm(a, f"Leave {ctx.me['workspace']['name']}? You lose its films, and your tokens for it stop working.")
    else:
        m = _member(ctx, a.member)
        confirm(a, f"Remove {m['email']} from {ctx.me['workspace']['name']}? Their tokens for this workspace stop working.")
    ctx.api.delete(f"members/{m['id']}")
    if t.is_json():
        t.out_json({"member": m["id"], "removed": True})
        return 0
    t.success("You left the workspace." if a.action == "leave" else f"Removed {m['email']}.")
    return 0


KIND_LABEL = {"personal": "personal", "capture": "prompt", "ci": "GitHub Action"}


def _token_rows(tokens: list[dict]) -> list[list]:
    return [[t.accent(str(x["id"])), f"{x['prefix']}…", x["name"], KIND_LABEL.get(x["kind"], x["kind"]), x.get("brand_name"),
             f"used {t.ago(x.get('last_used_at'))}"] for x in tokens]


def cmd_tokens_list(ctx: Ctx, a) -> int:
    toks = [x for x in ctx.api.get("tokens") if x["kind"] != "ci"]
    if t.is_json():
        t.out_json(toks)
        return 0
    t.header("Tokens", "Settings", "Personal tokens act as you. Prompt tokens are scoped to one brand, expire in 14 days, and "
                                   "their re-records wait for someone to publish.")
    if not toks:
        t.empty("No tokens. `pfa login` makes one for a machine.")
        return 0
    t.table(["ID", "Token", "Name", "Kind", "Brand", "Last used"], _token_rows(toks))
    return 0


def cmd_tokens_create(ctx: Ctx, a) -> int:
    out = ctx.api.post("tokens", {"name": a.name, "client": "cli", **({"brand": ctx.brand()["id"]} if a.brand_scoped else {})})
    if t.is_json():
        t.out_json(out)
        return 0
    t.success(f"Token “{out['name']}” (shown once):")
    t.code(out["token"])
    print(t.muted(f"On another machine: curl -fsSL {ctx.public_url}/install.sh | PFA_TOKEN={out['token']} bash"))
    return 0


def cmd_tokens_revoke(ctx: Ctx, a) -> int:
    toks = ctx.api.get("tokens") + ctx.api.get("ci/keys")
    tok = next((x for x in toks if a.token in (str(x["id"]), x["prefix"])), None)
    if not tok:
        raise CliError(f"No token {a.token!r}. `pfa tokens` lists yours, `pfa ci keys` the GitHub Action keys.")
    confirm(a, f"Revoke {tok['name']} ({tok['prefix']}…)? Anything using it stops working.")
    ctx.api.delete(f"tokens/{tok['id']}")
    if t.is_json():
        t.out_json({"token": tok["id"], "revoked": True})
        return 0
    t.success(f"Revoked {tok['prefix']}….")
    return 0


def workflow(api_url: str) -> str:
    return f"""# .github/workflows/product-film.yml
name: Product film
on:
  pull_request:
    types: [closed]
jobs:
  film:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    permissions:
      pull-requests: write   # to comment the film's link on the PR
    steps:
      - uses: williyam-m/product-film-ai/github-action@main
        with:
          api-url: {api_url}
          key: ${{{{ secrets.PFA_KEY }}}}
          wait: "true"        # wait for the film and comment its link"""


def cmd_ci_keys(ctx: Ctx, a) -> int:
    keys = ctx.api.get("ci/keys")
    if t.is_json():
        t.out_json(keys)
        return 0
    t.header("GitHub Action keys", "Settings", "A key can only queue pull-request films. Add it to your repo as the secret PFA_KEY.")
    if not keys:
        t.empty("No keys yet. `pfa ci key` makes one.")
        return 0
    t.table(["ID", "Key", "Name", "Kind", "Brand", "Last used"], _token_rows(keys))
    return 0


def cmd_ci_key(ctx: Ctx, a) -> int:
    b = ctx.brand()
    out = ctx.api.post("ci/keys", {"brand": b["id"], "name": a.name or f"GitHub Action ({b['name']})"})
    if t.is_json():
        t.out_json(out)
        return 0
    t.success("Add it to your repo as the secret PFA_KEY (Settings → Secrets and variables → Actions). It is shown once:")
    t.code(out["token"])
    print(t.muted("Then `pfa ci workflow` prints the workflow file, and `pfa runner` on a machine with the repo records the films."))
    return 0


def cmd_ci_workflow(ctx: Ctx, a) -> int:
    text = workflow(ctx.public_url)
    if a.write:
        dest = Path(a.write)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text + "\n")
        t.success(f"Wrote {dest}.")
        return 0
    if t.is_json():
        t.out_json({"workflow": text})
    else:
        print(text)
    return 0


# ---------------------------------------------------------------------------- argparse
def _p(sub, name: str, common: argparse.ArgumentParser, help_: str, func, **kw) -> argparse.ArgumentParser:
    p = sub.add_parser(name, help=help_, description=help_, parents=[common], **kw)
    p.set_defaults(func=func)
    return p


def _yes(p: argparse.ArgumentParser) -> None:
    p.add_argument("-y", "--yes", action="store_true", help="Do not ask for confirmation.")


COMMENTS_CMDS = {"list", "add", "resolve"}


def normalize_argv(argv: list[str]) -> list[str]:
    """Shorthands: ``pfa comments <film>`` is ``pfa comments list <film>``."""
    for i, word in enumerate(argv):
        if word.startswith("-"):
            continue
        if word == "comments" and i + 1 < len(argv):
            nxt = argv[i + 1]
            if not nxt.startswith("-") and nxt not in COMMENTS_CMDS:
                return argv[: i + 1] + ["list"] + argv[i + 1:]
        break
    return argv


def register(sub, common: argparse.ArgumentParser) -> None:
    """Add the web app's commands to the ``pfa`` parser."""
    _p(sub, "whoami", common, "Who this machine is signed in as: workspace, role and brands.", cmd_whoami)
    s = _p(sub, "open", common, "Open a page of the web app (films, paths, features, docs, planner, runners, brand, settings) or a film.",
           cmd_open)
    s.add_argument("page", nargs="?")
    s.add_argument("--no-browser", action="store_true", help="Only print the address.")
    _p(sub, "styles", common, "Narrator voices, music and every look option.", cmd_styles).set_defaults(needs_api=False)

    paths = _p(sub, "paths", common, "Group films into learning paths.", cmd_paths)
    commands = paths.add_subparsers(dest="paths_cmd", metavar="<command>")
    for parser in (paths, _p(commands, "list", common, "Browse paths in this brand.", cmd_paths)):
        parser.add_argument("--search", help="Search draft titles.")
        parser.add_argument("--page", type=int, default=1)
    s = _p(commands, "read", common, "Read a shared learning path as Markdown or JSON. No login required.", cmd_paths)
    s.add_argument("path", help="Published path ID from the /learn/ link.")
    s.add_argument("--lang", help="Preferred language code, e.g. es.")
    s.add_argument("--search", help="Find a phrase in lesson titles, chapters and steps.")
    s.add_argument("--film", help="One lesson slug from the outline.")
    s.add_argument("--outline", action="store_true", help="Omit step details.")
    s = _p(commands, "check", common, "Check live lessons for availability, stale content and missing translations.", cmd_paths)
    s.add_argument("path", help="Path ID from pfa paths.")
    s.add_argument("--draft", action="store_true", help="Check the saved draft instead of the live path.")
    s.add_argument("--lang", help="Require published translations for this language code, e.g. es.")
    s.add_argument("--against", help="Fail if an exported course ZIP or release.json differs from the live path.")
    s = _p(commands, "export", common, "Save a live path as an offline course and SCORM 1.2 ZIP.", cmd_paths)
    s.add_argument("path", help="Published path ID.")
    s.add_argument("--lang", help="Require a published translation for every lesson, e.g. es.")
    s.add_argument("--release", help="Only export this release ID from pfa paths check.")
    s.add_argument("-o", "--out", "--to", dest="out", help="Output ZIP file or folder.")
    for action, help_text in [
        ("create", "Create a draft."), ("show", "Inspect lessons, revision, link, embed and activity."),
        ("edit", "Update a draft."), ("publish", "Publish the reviewed draft."), ("withdraw", "Disable the link and embed."),
        ("revert", "Restore the published text and order."), ("delete", "Permanently remove a path, keeping its films."),
    ]:
        s = _p(commands, action, common, help_text, cmd_paths)
        if action != "create":
            s.add_argument("path", help="Path ID from pfa paths.")
        if action not in ("create", "show"):
            s.add_argument("--revision", required=True, type=int, help="Revision reviewed with pfa paths show.")
        if action in ("create", "edit"):
            s.add_argument("--title", required=action == "create")
            s.add_argument("--description", default="" if action == "create" else None)
            s.add_argument("--films", required=action == "create", nargs="+", help="Ordered film IDs from pfa films --shareable.")
        elif action != "show":
            _yes(s)

    # films and the studio
    films = sub.add_parser("films", help="Films and the studio.", description="Films and the studio.", parents=[common])
    films.set_defaults(func=cmd_films_list)
    fs = films.add_subparsers(dest="films_cmd", metavar="<command>")
    listing = _p(fs, "list", common, "Browse and search the film library.", cmd_films_list)
    for parser in (films, listing):
        parser.add_argument("--stale", action="store_true", help="Only films flagged out of date.")
        parser.add_argument("--shareable", action="store_true", help="Only published public and unlisted films.")
        parser.add_argument("--trash", action="store_true", help="Films in Trash.")
        parser.add_argument("--search", help="Search titles and published scripts, chapters and captions.")
        parser.add_argument("--review", action="store_true", help="Drafts ready for review.")
        parser.add_argument("--failed", action="store_true", help="Films whose last render failed.")
        parser.add_argument("--kind", choices=("web", "electron", "terminal"))
        parser.add_argument("--sort", choices=("updated", "created", "views", "title"))
        parser.add_argument("--page", type=int, help="Page number starting at 1. Adds page metadata to JSON.")
        parser.add_argument("--limit", type=int, help="Films per page, from 1 to 100. Enables pagination.")
    s = _p(fs, "show", common, "A film in the studio: status, script, links and downloads.", cmd_films_show)
    s.add_argument("film")
    s = _p(fs, "watch", common, "Follow a render until it is ready.", cmd_films_watch)
    s.add_argument("film")
    s.add_argument("--timeout", type=int, default=900)
    s = _p(fs, "edit", common, "Change lines, captions, callouts, chapters, cuts or the look, and render a new cut.", cmd_films_edit)
    s.add_argument("film")
    s.add_argument("--title")
    s.add_argument("--kicker")
    s.add_argument("--subtitle")
    s.add_argument("--product-name", help="Product name for this film and its player. Empty resets to automatic.")
    s.add_argument("--palette", choices=("auto", "monochrome", "brand"), help="Colors for this film.")
    s.add_argument("--trim-end", action="append", metavar="BEAT=SECONDS", help="Remove trailing idle footage.")
    s.add_argument("--headline", help="Opening and social headline, up to 90 characters. Empty uses the title.")
    s.add_argument("--payoff", metavar="BEAT", help="Result for the opening, poster and social cut.")
    s.add_argument("--check", action="store_true", help="Preview timing and script notes without rendering or saving.")
    s.add_argument("--say", action="append", metavar="BEAT=TEXT", help="Rewrite a line, e.g. b2=\"Send it in one click.\"")
    s.add_argument("--caption", action="append", metavar="BEAT=TEXT")
    s.add_argument("--callout", action="append", metavar="BEAT=TEXT")
    s.add_argument("--chapter", action="append", metavar="BEAT=TEXT")
    s.add_argument("--zoom", action="append", metavar="BEAT=auto|off")
    s.add_argument("--highlight", action="append", metavar="BEAT=on|off")
    s.add_argument("--cut", action="append", metavar="BEAT", help="Hide a beat.")
    s.add_argument("--keep", action="append", metavar="BEAT", help="Bring a cut beat back.")
    s.add_argument("--style", action="append", metavar="KEY=VALUE", help="voice, music, background, frame, quality… (pfa styles)")
    actions = s.add_mutually_exclusive_group()
    actions.add_argument("--action", nargs=2, metavar=("LABEL", "URL"), help="Set a viewer action with an HTTPS destination.")
    actions.add_argument("--remove-action", action="store_true", help="Remove the viewer action and end card link.")
    s.add_argument("--edits", metavar="FILE", help="All edits as JSON (the studio's format), or - for stdin.")
    s.add_argument("--draft", action="store_true", help="Keep the existing film live until you publish this version.")
    s.add_argument("--watch", action="store_true", help="Follow the render.")
    s = _p(fs, "render", common, "Render a new cut as it stands (after the booth).", cmd_films_render)
    s.add_argument("film")
    s.add_argument("--draft", action="store_true", help="Keep the existing film live until you publish this version.")
    s.add_argument("--watch", action="store_true", help="Follow the render.")
    s = _p(fs, "versions", common, "Every version of a film.", cmd_films_versions)
    s.add_argument("film")
    s = _p(fs, "impact", common, "Preview paths, languages and viewer changes before publishing.", cmd_films_impact)
    s.add_argument("film")
    s.add_argument("version", nargs="?", help="v3 or 3, defaulting to the waiting or latest ready cut.")
    s = _p(fs, "publish", common, "Publish a ready version (default: the take waiting for you, else the newest).", cmd_films_publish)
    s.add_argument("--review", help="Publish only if this review ID from pfa films impact still matches.")
    s.add_argument("film")
    s.add_argument("version", nargs="?", help="v3 or 3")
    _yes(s)
    s = _p(fs, "share", common, "Share link, embed, Markdown and oEmbed.", cmd_films_share)
    s.add_argument("film")
    s.add_argument("--visibility", choices=["private", "unlisted", "public"])
    s.add_argument("--publish", action="store_true", help="Publish a waiting take first.")
    s.add_argument("--copy", action="store_true", help="Copy the share link.")
    s = _p(fs, "visibility", common, "Who can watch: private (your workspace), unlisted (anyone with the link) or public.",
           cmd_films_visibility)
    s.add_argument("film")
    s.add_argument("visibility", choices=["private", "unlisted", "public"])
    s = _p(fs, "rename", common, "Change a film's title.", cmd_films_rename)
    s.add_argument("film")
    s.add_argument("title")
    s = _p(fs, "trash", common, "Move a film to Trash.", cmd_films_trash)
    s.add_argument("film")
    _yes(s)
    s = _p(fs, "restore", common, "Bring a film back from Trash.", cmd_films_restore)
    s.add_argument("film")
    s = _p(fs, "changes", common, "What changed in the code and docs since the take.", cmd_films_changes)
    s.add_argument("film")
    s = _p(fs, "still-accurate", common, "Stop flagging an out-of-date film until the next change.", cmd_films_still_accurate)
    s.add_argument("film")
    s.add_argument("--reason", default="Checked from the terminal")
    s = _p(fs, "stats", common, "Views, plays, completion and referrers.", cmd_films_stats)
    s.add_argument("film")
    s = _p(fs, "download", common, "Download the MP4, social clip, GIF, poster or captions.", cmd_films_download)
    s.add_argument("film")
    s.add_argument("--what", choices=[*DOWNLOADS, "guide", "social-srt", "social-vtt"], default="video")
    s.add_argument("--lang", help="Published language for a dubbed video, guide or social subtitles, e.g. es or pt-BR.")
    s.add_argument("--version", help="v3 or 3 (default: what the studio shows)")
    s.add_argument("-o", "--out", "--to", dest="out", help="File or folder.")

    # comments
    comments = sub.add_parser("comments", help="Comments pinned to moments of a film.", parents=[common])
    cs = comments.add_subparsers(dest="comments_cmd", metavar="<command>", required=True)
    s = _p(cs, "list", common, "A film's comments and the agent's replies.", cmd_comments_list)
    s.add_argument("film")
    s.add_argument("--all", action="store_true", help="Resolved ones too.")
    s = _p(cs, "add", common, "Pin a comment to a moment (sent to the coding agent unless --no-agent).", cmd_comments_add)
    s.add_argument("film")
    s.add_argument("body")
    s.add_argument("--at", help="Where in the film: seconds or m:ss.")
    s.add_argument("--version", help="Pin the comment to a specific cut, e.g. v3.")
    s.add_argument("--no-agent", action="store_true", help="Do not send it to the coding agent.")
    s = _p(cs, "resolve", common, "Resolve (or --reopen) a comment.", cmd_comments_resolve)
    s.add_argument("film")
    s.add_argument("comment")
    s.add_argument("--reopen", action="store_true")

    s = _p(sub, "booth", common, "Read the lines yourself, line by line, with a teleprompter (or upload recordings).", cmd_booth)
    s.add_argument("film")
    s.add_argument("--beat", help="Only this line.")
    s.add_argument("--file", help="Upload this recording (audio or video) for --beat instead of using the microphone.")
    s.add_argument("--camera", action="store_true", help="The file has your camera too (shown in the corner).")
    s.add_argument("--clear", metavar="BEAT", help="Use the AI voice for this line again.")

    # record / activity / prompts
    s = _p(sub, "record", common, "Make the prompt that records a film with your coding agent (the Record dialog).", cmd_record)
    s.add_argument("--feature", action="append", help="Feature id (repeat for several).")
    s.add_argument("--section", action="append", help="Docs section id (repeat for several).")
    s.add_argument("--film", help="A new take of this film.")
    s.add_argument("--docs", action="store_true", help="The films your docs need.")
    s.add_argument("--missing", action="store_true", help="Films of every feature without one.")
    s.add_argument("--notes", help="Notes for the agent.")
    s.add_argument("--profile", choices=list(PROFILES))
    s.add_argument("--hook", choices=list(HOOKS))
    s.add_argument("--audience", help="Who should watch?")
    s.add_argument("--outcome", help="What should viewers be able to do?")
    s.add_argument("--seconds", type=int, choices=TARGETS)
    s.add_argument("--format", choices=list(FORMATS), help="Social cut aspect ratio.")
    s.add_argument("--own-login", action="store_true", help="No prompt token; re-records publish straight away.")
    s.add_argument("--copy", action="store_true", help="Copy the prompt.")
    s.add_argument("--run", choices=["claude", "codex", "copilot"], help="Start this coding agent with the prompt.")
    s = _p(sub, "activity", common, "Agents at work: what each coding agent is doing.", cmd_activity)
    s.add_argument("--all", action="store_true", help="Every recent request, finished ones too.")
    _p(sub, "prompts", common, "The MCP server's slash commands.", cmd_prompts).set_defaults(needs_api=False)
    s = _p(sub, "prompt", common, "Print one slash command's prompt (or run a coding agent with it).", cmd_prompt)
    s.set_defaults(needs_api=False)
    s.add_argument("name", choices=["record_film", "films_needed", "docs_films", "launch_posts", "translate_film", "learning_path"])
    s.add_argument("--feature", help="record_film: what to film.")
    s.add_argument("--platforms", help="launch_posts: e.g. 'x, linkedin'.")
    s.add_argument("--arg", action="append", metavar="KEY=VALUE")
    s.add_argument("--copy", action="store_true")
    s.add_argument("--run", choices=["claude", "codex", "copilot"])

    # features
    feats = sub.add_parser("features", help="What your product does, and which parts have a film.", parents=[common])
    feats.set_defaults(func=cmd_features_list)
    feats.add_argument("--without-film", action="store_true")
    feats.add_argument("--search")
    feats.add_argument("--limit", type=int, default=50)
    ft = feats.add_subparsers(dest="features_cmd", metavar="<command>")
    s = _p(ft, "list", common, "Features, newest first.", cmd_features_list)
    s.add_argument("--without-film", action="store_true")
    s.add_argument("--search")
    s.add_argument("--limit", type=int, default=50)
    s = _p(ft, "add", common, "Add a feature.", cmd_features_add)
    s.add_argument("title")
    s.add_argument("--description")
    s.add_argument("--routes", help="Comma separated, e.g. /invoices/new")
    s = _p(ft, "delete", common, "Delete a feature.", cmd_features_delete)
    s.add_argument("feature")
    _yes(s)

    # docs
    docs = sub.add_parser("docs", help="Docs films: connected docs, sections, films to record and embeds.", parents=[common])
    docs.set_defaults(func=cmd_docs)
    ds = docs.add_subparsers(dest="docs_cmd", metavar="<command>")
    _p(ds, "status", common, "Connected docs and the films to record.", cmd_docs)
    s = _p(ds, "connect", common, "Connect a docs site.", cmd_docs_connect)
    s.add_argument("url")
    s = _p(ds, "refresh", common, "Read a docs site again.", cmd_docs_refresh)
    s.add_argument("source")
    s = _p(ds, "remove", common, "Disconnect a docs site.", cmd_docs_remove)
    s.add_argument("source")
    _yes(s)
    s = _p(ds, "sections", common, "Sections and their state.", cmd_docs_sections)
    s.add_argument("--all", action="store_true", help="Sections that need no film too.")
    s.add_argument("--source")
    s = _p(ds, "need", common, "Say whether a section needs a film (auto: back to the detector).", cmd_docs_need)
    s.add_argument("section")
    s.add_argument("value", choices=["yes", "no", "auto"])
    s = _p(ds, "embeds", common, "The embed to paste under each heading, and the one script tag.", cmd_docs_embeds)
    s.add_argument("--format", choices=["mdx", "html", "gitbook", "markdown", "link"])
    s.add_argument("--source")
    s = _p(ds, "record", common, "The prompt for one entry of `pfa docs` (or --all).", cmd_docs_record)
    s.add_argument("n", nargs="?", type=int)
    s.add_argument("--all", action="store_true")
    s.add_argument("--notes")
    s.add_argument("--own-login", action="store_true")
    s.add_argument("--copy", action="store_true")
    s.add_argument("--run", choices=["claude", "codex", "copilot"])

    # posts
    posts = sub.add_parser("posts", help="The launch planner.", parents=[common])
    posts.set_defaults(func=cmd_posts_list)
    posts.add_argument("--status", choices=["draft", "scheduled", "sent", "failed"])
    ps = posts.add_subparsers(dest="posts_cmd", metavar="<command>")
    s = _p(ps, "list", common, "Every post.", cmd_posts_list)
    s.add_argument("--status", choices=["draft", "scheduled", "sent", "failed"])
    _p(ps, "postable", common, "Published films you can post.", cmd_posts_postable)
    s = _p(ps, "add", common, "Write a post (a draft unless --schedule).", cmd_posts_add)
    s.add_argument("--film", required=True)
    s.add_argument("--platform", choices=list(POST_LIMITS), default="x")
    s.add_argument("--text", required=True, help="The post, or - to read it from stdin.")
    s.add_argument("--at", help="When: 2026-05-01 09:30 (this machine's time) or ISO 8601.")
    s.add_argument("--schedule", action="store_true", help="Schedule it (needs --at).")
    s = _p(ps, "edit", common, "Change a post's text, platform or time.", cmd_posts_edit)
    s.add_argument("post")
    s.add_argument("--text")
    s.add_argument("--platform", choices=list(POST_LIMITS))
    s.add_argument("--at", help="A time, or 'none' to clear it.")
    s = _p(ps, "schedule", common, "Schedule a post.", cmd_posts_schedule)
    s.add_argument("post")
    s.add_argument("--at")
    s = _p(ps, "unschedule", common, "Back to draft.", cmd_posts_unschedule)
    s.add_argument("post")
    _p(ps, "schedule-all", common, "Schedule every draft that has a time.", cmd_posts_schedule_all)
    s = _p(ps, "delete", common, "Delete a post.", cmd_posts_delete)
    s.add_argument("post")

    # runners and jobs
    runners = sub.add_parser("runners", help="Machines that record films with their own coding agent.", parents=[common])
    runners.set_defaults(func=cmd_runners_list)
    rs = runners.add_subparsers(dest="runners_cmd", metavar="<command>")
    _p(rs, "list", common, "Every runner.", cmd_runners_list)
    for action, text in (("pause", "Stop giving a runner jobs."), ("resume", "Give a paused runner jobs again.")):
        s = _p(rs, action, common, text, cmd_runners_toggle)
        s.add_argument("runner")
        s.set_defaults(action=action)
    s = _p(rs, "remove", common, "Remove a runner.", cmd_runners_remove)
    s.add_argument("runner")
    _yes(s)
    jobs = sub.add_parser("jobs", help="Runner jobs: queue, follow, stop.", parents=[common])
    jobs.set_defaults(func=cmd_jobs_list)
    jobs.add_argument("--status", choices=["queued", "running", "succeeded", "failed", "skipped", "cancelled"])
    js = jobs.add_subparsers(dest="jobs_cmd", metavar="<command>")
    s = _p(js, "list", common, "Recent jobs.", cmd_jobs_list)
    s.add_argument("--status", choices=["queued", "running", "succeeded", "failed", "skipped", "cancelled"])
    s = _p(js, "show", common, "A job's status and the agent's output.", cmd_jobs_show)
    s.add_argument("job")
    s.add_argument("-f", "--follow", action="store_true", help="Stream the output until the job ends.")
    s = _p(js, "record", common, "Ask a runner for a film.", cmd_jobs_record)
    s.add_argument("--feature", action="append")
    s.add_argument("--section", action="append")
    s.add_argument("--film")
    s.add_argument("--runner", help="Runner id or name (default: any runner with this brand's repo).")
    s.add_argument("--agent", choices=list(AGENTS))
    s.add_argument("--repo")
    s.add_argument("--notes")
    s.add_argument("-f", "--follow", action="store_true")
    s = _p(js, "stop", common, "Stop a job.", cmd_jobs_stop)
    s.add_argument("job")

    # brand
    brand = sub.add_parser("brand", help="Brand & look.", parents=[common])
    brand.set_defaults(func=cmd_brand_show)
    bs = brand.add_subparsers(dest="brand_cmd", metavar="<command>")
    _p(bs, "show", common, "The brand, its colours, film defaults and integrations.", cmd_brand_show)
    _p(bs, "list", common, "Every brand in the workspace.", cmd_brand_list)
    s = _p(bs, "create", common, "Add a brand.", cmd_brand_create)
    s.add_argument("name")
    s.add_argument("--website")
    s = _p(bs, "use", common, "Act for this brand from now on.", cmd_brand_use)
    s.add_argument("brand", help="Brand id or name.")
    s = _p(bs, "set", common, "Change settings: name, website, colors.primary, fonts.heading, unlock=colors.primary, style.voice…", cmd_brand_set)
    s.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    s = _p(bs, "logo", common, "Upload a logo (PNG, JPEG or WebP).", cmd_brand_logo)
    s.add_argument("file")
    s = _p(bs, "read", common, "Read the logo, colours and fonts from the website again.", cmd_brand_read)
    s.add_argument("--wait", action="store_true")
    _p(bs, "webhook", common, "The GitHub webhook's payload URL and secret.", cmd_brand_webhook)
    _p(bs, "embed", common, "The script tag that places docs films on your docs site.", cmd_brand_embed)

    # settings
    team = sub.add_parser("team", help="Workspace members and roles.", parents=[common])
    team.set_defaults(func=cmd_team_list)
    ts = team.add_subparsers(dest="team_cmd", metavar="<command>")
    _p(ts, "list", common, "Members and roles.", cmd_team_list)
    s = _p(ts, "invite", common, "Invite someone (owners).", cmd_team_invite)
    s.add_argument("email")
    s.add_argument("--role", choices=["owner", "editor", "viewer"], default="editor")
    s = _p(ts, "role", common, "Change someone's role (owners).", cmd_team_role)
    s.add_argument("member", help="Email or member id.")
    s.add_argument("role", choices=["owner", "editor", "viewer"])
    s = _p(ts, "remove", common, "Remove someone (owners).", cmd_team_remove)
    s.add_argument("member", help="Email or member id.")
    s.set_defaults(action="remove")
    _yes(s)
    s = _p(ts, "leave", common, "Leave this workspace.", cmd_team_remove)
    s.set_defaults(action="leave", member=None)
    _yes(s)

    tokens = sub.add_parser("tokens", help="Your API tokens.", parents=[common])
    tokens.set_defaults(func=cmd_tokens_list)
    tk = tokens.add_subparsers(dest="tokens_cmd", metavar="<command>")
    _p(tk, "list", common, "Your tokens.", cmd_tokens_list)
    s = _p(tk, "create", common, "Make a personal token (shown once).", cmd_tokens_create)
    s.add_argument("--name", default="pfa cli")
    s.add_argument("--brand-scoped", action="store_true", help="Only for the current brand.")
    s = _p(tk, "revoke", common, "Revoke a token or GitHub Action key (id or prefix).", cmd_tokens_revoke)
    s.add_argument("token")
    _yes(s)

    ci = sub.add_parser("ci", help="The GitHub Action: a film of every merged pull request.", parents=[common])
    ci.set_defaults(func=cmd_ci_keys)
    cis = ci.add_subparsers(dest="ci_cmd", metavar="<command>")
    _p(cis, "keys", common, "GitHub Action keys.", cmd_ci_keys)
    s = _p(cis, "key", common, "Make a key for the current brand (shown once).", cmd_ci_key)
    s.add_argument("--name")
    s = _p(cis, "workflow", common, "The workflow file for your repo.", cmd_ci_workflow)
    s.add_argument("--write", metavar="PATH", help="Write it, e.g. .github/workflows/product-film.yml")


def common_options() -> argparse.ArgumentParser:
    """--json, --plain and --brand, accepted before or after any sub-command.

    SUPPRESS keeps a sub-command's own (absent) copy from resetting a flag given to its parent.
    """
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Print the API's answer as JSON.")
    common.add_argument("--plain", action="store_true", default=argparse.SUPPRESS, help="No colour (Super mode is the default).")
    common.add_argument("--brand", dest="brand_opt", default=argparse.SUPPRESS, metavar="ID|NAME",
                        help="Act for this brand (default: `pfa brand use`, else the first).")
    return common


def output_options() -> argparse.ArgumentParser:
    """--json and --plain only, for the agent commands (doctor, tools, call…)."""
    flags = argparse.ArgumentParser(add_help=False)
    flags.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Print JSON.")
    flags.add_argument("--plain", action="store_true", default=argparse.SUPPRESS, help="No colour.")
    return flags


def run(a: argparse.Namespace) -> int:
    t.configure(json_out=getattr(a, "json", False), plain=getattr(a, "plain", False))
    ctx = None if getattr(a, "needs_api", True) is False else Ctx(a)
    try:
        return a.func(ctx, a)
    except CliError as exc:
        t.error(str(exc))
        return 2
    except ApiError as exc:
        t.error(str(exc))
        return 1
    except OSError as exc:  # a file that cannot be read or written: said plainly, never a traceback
        t.error(f"{exc.strerror or exc}: {exc.filename}" if exc.filename else str(exc))
        return 1
    except KeyboardInterrupt:
        print()
        return 130
