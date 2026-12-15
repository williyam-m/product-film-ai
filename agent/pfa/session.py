"""A recording session: one take, from ``film_start`` to ``film_finish``.

All state lives here so the MCP server, the CLI plan runner and tests share one engine.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import getpass
import io
import shutil
import socket
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from . import __version__, gitutil
from .check import _host_of, _is_local  # noqa: F401  (re-exported helpers used by tests)
from .lint import lint_line
from .manifest import (
    MAX_BEATS,
    MAX_DURATION_S,
    MAX_LINE_CHARS,
    MAX_STEPS_PER_BEAT,
    Beat,
    Check,
    Cta,
    GitInfo,
    GuardStats,
    Look,
    Manifest,
    Viewport,
    file_sha256,
)
from .recorder import EnvResolver, Recorder, Step, StepError, Target, make_recorder
from .recorder.frames import FPS, concat_segments, encode_segment
from .review_page import write_review_page
from .secrets import SecretScanner, parse_env_file


class SessionError(RuntimeError):
    pass


@dataclass
class RecordedBeat:
    beat: Beat
    segment: Path


@dataclass
class Session:
    kind: str
    title: str
    repo_dir: Path
    options: dict[str, Any]
    work_dir: Path
    recorder: Recorder
    scanner: SecretScanner
    beats: list[RecordedBeat] = field(default_factory=list)
    git_start: set[str] = field(default_factory=set)
    temp_files: list[Path] = field(default_factory=list)
    worktrees: list[Path] = field(default_factory=list)
    persona_swaps: int = 0
    chapter: str | None = None
    reviewed_code: str | None = None
    review_dir: Path | None = None
    warnings: list[str] = field(default_factory=list)
    check_ran: bool = False
    look: dict[str, Any] = field(default_factory=dict)
    look_reads: int = 0
    beat_counter: int = 0
    started_at: float = field(default_factory=time.time)

    @property
    def footage_seconds(self) -> float:
        return sum(rb.beat.footage_duration for rb in self.beats)


class SessionManager:
    """Owns at most one active session (one take at a time per MCP server)."""

    def __init__(self) -> None:
        self.session: Session | None = None
        self.last_check: dict | None = None
        self.last_review: dict | None = None
        self._lock = asyncio.Lock()

    def require(self) -> Session:
        if not self.session:
            raise SessionError("No film is recording. Call film_start first.")
        return self.session

    # ------------------------------------------------------------------ start
    async def start(self, args: dict[str, Any]) -> tuple[Session, list[str]]:
        async with self._lock:
            if self.session:
                raise SessionError(
                    "A film is already recording. Call film_review/film_upload, or film_finish to close it."
                )
            kind = args.get("kind") or "web"
            if kind not in ("web", "terminal", "electron"):
                raise SessionError(f"kind is web, electron or terminal, not {kind!r}.")
            title = (args.get("title") or "").strip()
            if not title:
                raise SessionError("title is required: the title card's headline.")
            if len(title) > 120:
                raise SessionError("title is at most 120 characters.")
            repo_dir = Path(args.get("repoDir") or Path.cwd()).expanduser().resolve()
            root = gitutil.repo_root(repo_dir) or repo_dir

            env_vals: dict[str, str] = {}
            env_file = args.get("envFile")
            env_path = Path(env_file).expanduser() if env_file else None
            if env_path:
                if not env_path.exists():
                    raise SessionError(f"envFile not found: {env_path}")
                env_vals = parse_env_file(env_path)
            scanner = SecretScanner.for_repo(root, env_path)

            warnings: list[str] = []
            data = args.get("data") or {}
            if data.get("url"):
                host = _host_of(data["url"])
                if not _is_local(host) and not data.get("allowRemote"):
                    raise SessionError(
                        f"The demo's data store is on {host}, not this machine. Use a throwaway local store, "
                        "or ask your person and pass data.allowRemote=true with data.reason."
                    )
            if self.last_check is None:
                warnings.append("film_check did not run first. Run it before starting a demo instance next time.")
            elif self.last_check.get("overall") == "stop":
                warnings.append("film_check reported STOP rows. Make sure your person said OK to each of them.")

            work = Path(tempfile.mkdtemp(prefix="pfa-take-"))
            options = dict(args)
            options["repoDir"] = str(root)
            recorder = make_recorder(kind, EnvResolver(env_vals))
            try:
                await recorder.start(options)
            except StepError as exc:
                await recorder.close()
                shutil.rmtree(work, ignore_errors=True)
                raise SessionError(str(exc))
            except Exception as exc:
                await recorder.close()
                shutil.rmtree(work, ignore_errors=True)
                raise SessionError(f"Could not start the {kind} recorder: {exc}")

            sess = Session(
                kind=kind,
                title=title,
                repo_dir=root,
                options=options,
                work_dir=work,
                recorder=recorder,
                scanner=scanner,
                git_start=gitutil.status_lines(root),
                warnings=warnings,
                check_ran=self.last_check is not None,
            )
            # Persona: swap the developer's identity for a made-up one on screen.
            persona = args.get("persona") or {}
            name, email = gitutil.user_identity(root)
            swaps: list[tuple[str, str]] = []
            p_name = persona.get("name") or "Alex Rivera"
            p_email = persona.get("email") or "alex@example.com"
            p_handle = persona.get("handle") or "alex"
            if email:
                swaps.append((email, p_email))
            if name:
                swaps.append((name, p_name))
            user = getpass.getuser()
            if user and len(user) >= 3:
                swaps.append((user, p_handle))
            host = socket.gethostname().split(".")[0]
            if host and len(host) >= 3:
                swaps.append((host, "demo-mac"))
            sess.persona_swaps = await recorder.apply_swaps(swaps) if swaps else 0
            await _learn_look(sess)
            self.session = sess
            return sess, warnings

    # ------------------------------------------------------------------ beats
    async def beat(self, args: dict[str, Any]) -> tuple[RecordedBeat, list[str]]:
        sess = self.require()
        say = (args.get("say") or "").strip()
        if not say:
            raise SessionError("say is required: the narrated line, voiced exactly as written.")
        if len(say) > MAX_LINE_CHARS:
            raise SessionError(f"say is at most {MAX_LINE_CHARS} characters.")
        if len(sess.beats) >= MAX_BEATS:
            raise SessionError(f"A take has at most {MAX_BEATS} narrated lines.")
        if sess.footage_seconds > MAX_DURATION_S:
            raise SessionError("A take is at most 10 minutes.")
        raw_steps = args.get("do") or []
        if len(raw_steps) > MAX_STEPS_PER_BEAT:
            raise SessionError(f"A beat has at most {MAX_STEPS_PER_BEAT} steps.")
        try:
            steps = [Step.model_validate(s) for s in raw_steps]
            focus = Target.model_validate(args["focus"]) if args.get("focus") else None
        except Exception as exc:
            raise SessionError(f"Bad step or target: {exc}")
        # A line spoken on camera must not contain a secret either.
        line_findings = sess.scanner.scan(say + "\n" + (args.get("caption") or ""), "narration")
        if line_findings:
            raise SessionError(
                "The line looks like it contains a secret ("
                + ", ".join(f.kind for f in line_findings)
                + "). Rewrite it."
            )
        async with self._lock:
            try:
                result = await sess.recorder.run_beat(steps, focus)
            except StepError as exc:
                raise SessionError(f"Beat not kept: {exc}")
            except Exception as exc:
                raise SessionError(f"Beat not kept: {type(exc).__name__}: {exc}")
            sess.beat_counter += 1
            bid = f"b{sess.beat_counter}"
            seg = sess.work_dir / f"{bid}.mp4"
            vw, vh = sess.recorder.viewport
            scale = getattr(sess.recorder, "scale", 1.0)
            n_frames = await asyncio.to_thread(
                encode_segment, seg, result.t0, result.t1, result.times, result.frames, FPS, 18,
                (int(vw * scale), int(vh * scale)),
            )
            start = sess.footage_seconds
            dur = n_frames / FPS
            if args.get("chapter"):
                sess.chapter = args["chapter"]
            beat = Beat(
                id=bid,
                say=say,
                caption=args.get("caption"),
                payoff=bool(args.get("payoff")),
                chapter=args.get("chapter") or None,
                docs_section=args.get("docsSection"),
                callout=args.get("callout"),
                focus=result.focus,
                url_path=result.url_path,
                footage_start=round(start, 3),
                footage_end=round(start + dur, 3),
                steps=result.steps,
                # A page or terminal can show a NUL; the server cannot store one (and the scan needs no such byte).
                screen_text=result.screen_text.replace("\x00", "")[:20000],
            )
            rb = RecordedBeat(beat=beat, segment=seg)
            sess.beats.append(rb)
            await _learn_look(sess)
            sess.reviewed_code = None
            notes = lint_line(say, args.get("caption"), dur)
            return rb, notes

    async def discard(self, beat_id: str | None) -> list[str]:
        sess = self.require()
        if not sess.beats:
            raise SessionError("There are no beats to discard.")
        idx = len(sess.beats) - 1
        if beat_id:
            ids = [rb.beat.id for rb in sess.beats]
            if beat_id not in ids:
                raise SessionError(f"No beat {beat_id}. Beats: {', '.join(ids)}")
            idx = ids.index(beat_id)
        cut = sess.beats[idx:]
        sess.beats = sess.beats[:idx]
        # Re-base the remaining footage offsets (they are unchanged, beats before idx stay).
        for rb in cut:
            rb.segment.unlink(missing_ok=True)
        sess.reviewed_code = None
        return [rb.beat.id for rb in cut]

    async def fill(self, replacements: list[dict], whole_words: bool = True) -> int:
        sess = self.require()
        if not replacements or len(replacements) > 50:
            raise SessionError("replacements needs 1 to 50 {from, to} pairs.")
        pairs = [(r["from"], r["to"]) for r in replacements if r.get("from")]
        total = await sess.recorder.apply_swaps(pairs, whole_words)
        sess.persona_swaps = total
        return total

    async def view(self, steps: list[dict] | None) -> tuple[bytes, str]:
        sess = self.require()
        if steps:
            if len(steps) > 40:
                raise SessionError("film_view runs at most 40 steps.")
            try:
                await sess.recorder.run_off_camera([Step.model_validate(s) for s in steps])
            except StepError as exc:
                raise SessionError(str(exc))
        return await sess.recorder.screenshot(), await sess.recorder.outline()

    def add_temp_file(self, path: str) -> Path:
        sess = self.require()
        p = Path(path).expanduser().resolve()
        sess.temp_files.append(p)
        return p

    def add_worktree(self, ref: str, repo_dir: str | None) -> Path:
        repo = Path(repo_dir).expanduser().resolve() if repo_dir else (self.session.repo_dir if self.session else Path.cwd())
        root = gitutil.repo_root(repo)
        if not root:
            raise SessionError("Not a git repository.")
        dest = Path(tempfile.mkdtemp(prefix="pfa-worktree-"))
        dest.rmdir()
        if not gitutil.add_worktree(root, ref, dest):
            raise SessionError(f"Could not check out {ref!r} in a worktree.")
        if self.session:
            self.session.worktrees.append(dest)
        return dest

    # ------------------------------------------------------------------ review
    async def review(self) -> dict:
        sess = self.require()
        if not sess.beats:
            raise SessionError("Record at least one beat before film_review.")
        footage = sess.work_dir / "footage.mp4"
        await asyncio.to_thread(concat_segments, [rb.segment for rb in sess.beats], footage)
        # Re-base beat offsets on the concatenated file.
        t = 0.0
        beats: list[Beat] = []
        for rb in sess.beats:
            d = rb.beat.footage_duration
            beats.append(rb.beat.model_copy(update={"footage_start": round(t, 3), "footage_end": round(t + d, 3)}))
            t += d

        # Poster: the payoff beat's last frame, else the last beat's.
        poster = sess.work_dir / "poster.jpg"
        payoff = next((b for b in beats if b.payoff), beats[-1])
        await asyncio.to_thread(_extract_frame, footage, max(0.0, payoff.footage_end - 0.1), poster)

        # Secret scan: every line, caption, step value and the text on screen.
        items: list[tuple[str, str]] = []
        for b in beats:
            items.append((f"{b.id} narration", b.say + "\n" + (b.caption or "")))
            items.append((f"{b.id} screen", b.screen_text))
            for s in b.steps:
                items.append((f"{b.id} step {s.index}", s.intent or ""))
        findings = [f.as_dict() for f in sess.scanner.scan_many(items)]

        # Repo unchanged? (The .pfa folder is ours: review pages and notes.)
        now = gitutil.status_lines(sess.repo_dir)
        changed = sorted(line for line in now - sess.git_start if ".pfa/" not in line)

        blocked, hosts = sess.recorder.guard_stats
        checks = [
            Check(name="Secret scan", status="fail" if findings else "ok",
                  detail=f"{len(findings)} finding(s)" if findings else "No secrets or env values on screen or in the lines."),
            Check(name="Safety check", status="ok" if sess.check_ran else "warn",
                  detail="film_check ran before the take." if sess.check_ran else "film_check did not run first."),
            Check(name="Outbound guard", status="ok",
                  detail=f"{blocked} request(s) from the window blocked" + (f" ({', '.join(hosts)})" if hosts else "")),
            Check(name="Persona", status="ok", detail=f"{sess.persona_swaps} swap(s) on screen."),
            Check(name="Repo", status="warn" if changed else "ok",
                  detail=(f"{len(changed)} file(s) changed during the take." if changed else "No files changed.")),
            Check(name="Length", status="ok" if t <= MAX_DURATION_S else "fail", detail=f"{t:.1f}s of footage."),
        ]
        vw, vh = sess.recorder.viewport
        frame = {"terminal": "terminal", "electron": "window"}.get(sess.kind, sess.options.get("frame") or "browser")
        git_info = GitInfo(
            branch=gitutil.branch(sess.repo_dir),
            commit=gitutil.head_commit(sess.repo_dir),
            remote=gitutil.remote_url(sess.repo_dir),
            dirty_files=len(sess.git_start),
        )
        cta = sess.options.get("cta")
        try:
            manifest = Manifest(
                kind=sess.kind,
                frame=frame,
                title=sess.title,
                kicker=sess.options.get("kicker"),
                subtitle=sess.options.get("subtitle"),
                cta=Cta.model_validate(cta) if cta else None,
                app_name=sess.options.get("appName"),
                display_host=sess.options.get("displayHost") or _display_host(sess),
                viewport=Viewport(width=vw, height=vh),
                look=_manifest_look(sess),
                fps=FPS,
                beats=beats,
                checks=checks,
                guard=GuardStats(blocked=blocked, hosts=hosts),
                persona_swaps=sess.persona_swaps,
                git=git_info,
                film_id=sess.options.get("filmId"),
                brand_id=str(sess.options["brandId"]) if sess.options.get("brandId") else None,
                request_id=sess.options.get("requestId"),
                feature_ids=list(sess.options.get("featureIds") or [])[:8],
                docs_section_ids=list(sess.options.get("docsSectionIds") or [])[:24],
                watch_paths=list(sess.options.get("watchPaths") or [])[:32],
                footage_sha256=file_sha256(str(footage)),
                recorder_version=__version__,
                recorded_at=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            )
        except Exception as exc:
            raise SessionError(f"The take does not form a valid manifest: {exc}")

        blocking: list[str] = []
        if findings:
            blocking.append("the secret scan found something that looks like a secret")
        if t > MAX_DURATION_S:
            blocking.append("the take is longer than 10 minutes")
        manifest.confirmation_code = manifest.compute_confirmation_code() if not blocking else ""

        review_dir = sess.repo_dir / ".pfa" / "local" / "reviews" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        review_dir.mkdir(parents=True, exist_ok=True)
        _ensure_pfa_readme(sess.repo_dir)
        shutil.copy2(footage, review_dir / "footage.mp4")
        shutil.copy2(poster, review_dir / "poster.jpg")
        (review_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2))
        page = write_review_page(review_dir / "index.html", manifest, findings, blocking)
        sess.review_dir = review_dir
        sess.reviewed_code = manifest.confirmation_code or None
        self.last_review = {
            "code": manifest.confirmation_code,
            "dir": str(review_dir),
            "page": str(page),
            "blocking": blocking,
            "findings": findings,
            "changed_files": changed,
            "manifest": manifest,
        }
        return self.last_review

    # ------------------------------------------------------------------ finish
    async def finish(self) -> dict:
        sess = self.session
        if not sess:
            return {"closed": False, "note": "No film was recording."}
        try:
            await sess.recorder.close()
        finally:
            removed = []
            for p in sess.temp_files:
                try:
                    if p.is_dir():
                        shutil.rmtree(p)
                    else:
                        p.unlink()
                    removed.append(str(p))
                except OSError:
                    pass
            for wt in sess.worktrees:
                gitutil.remove_worktree(sess.repo_dir, wt)
            shutil.rmtree(sess.work_dir, ignore_errors=True)
            now = gitutil.status_lines(sess.repo_dir)
            # The .pfa folder is ours; ignore it.
            changed = sorted(line for line in (now ^ sess.git_start) if ".pfa/" not in line)
            self.session = None
        return {
            "closed": True,
            "removed_temp_files": removed,
            "removed_worktrees": [str(w) for w in sess.worktrees],
            "repo_changes": changed,
            "review_dir": str(sess.review_dir) if sess.review_dir else None,
        }


LOOK_READS = 4  # the start and the first beats; later screens rarely add anything


async def _learn_look(sess: Session) -> None:
    """Read the app's look while it is on screen. The first screen may be a sign-in page with no
    buttons yet, so later reads fill in what earlier ones missed; a value once found is kept."""
    if sess.options.get("learnLook") is False or sess.look_reads >= LOOK_READS:
        return
    sess.look_reads += 1
    try:
        found = await sess.recorder.read_look()
    except Exception:
        found = None
    for k, v in (found or {}).items():
        if v not in (None, "") and sess.look.get(k) in (None, ""):
            sess.look[k] = v


def _manifest_look(sess: Session) -> Look | None:
    if not sess.look:
        return None
    look = Look.model_validate(sess.look)
    return None if look.is_empty() else look


def _display_host(sess: Session) -> str | None:
    if sess.kind == "electron":
        # The window frame shows the app's title, not a host.
        return getattr(sess.recorder, "window_title", None) or sess.options.get("appName")
    if sess.kind != "web":
        return None
    web = sess.options.get("web") or {}
    return web.get("displayHost") or None


def _extract_frame(video: Path, t: float, out: Path) -> None:
    import subprocess

    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video),
         "-frames:v", "1", "-q:v", "3", str(out)],
        capture_output=True,
    )
    if not out.exists():
        Image.new("RGB", (1280, 800), (245, 245, 238)).save(out, "JPEG")


def _ensure_pfa_readme(repo: Path) -> None:
    folder = repo / ".pfa"
    folder.mkdir(exist_ok=True)
    readme = folder / "README.md"
    if not readme.exists():
        readme.write_text(
            "# .pfa\n\nWritten by product-film-ai's coding-agent tools.\n\n"
            "- `apps/<app>.md`: how to start each app for a film (commit to share with your team's agents).\n"
            "- `local/`: this machine only (review pages, private notes). Ignored by git.\n"
        )
    gi = folder / ".gitignore"
    if not gi.exists():
        gi.write_text("local/\n")


def thumbnail(jpeg: bytes, width: int = 960) -> bytes:
    img = Image.open(io.BytesIO(jpeg))
    if img.width > width:
        img = img.resize((width, int(img.height * width / img.width)), Image.LANCZOS)
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=70)
    return out.getvalue()
