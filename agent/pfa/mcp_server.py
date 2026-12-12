"""``pfa serve``: the product-film-ai MCP server (stdio) for Claude Code, Copilot, Cursor, Codex...

Every recording tool answers with a picture of the screen, so the agent sees its footage.
"""

from __future__ import annotations

import sys
import traceback
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .recorder.base import Step, Target
from .tools import Result, Toolbox, ToolFailure

INSTRUCTIONS = """\
product-film-ai turns the app on this machine into narrated product and feature films.
You drive a throwaway demo instance of the app with these tools; the server adds voice,
captions, cursor, zoom, music and the brand's look. Start with film_guide.
Typical run: film_guide, film_check (tell your person what it found), film_start,
film_beat x N, film_review, film_upload, film_finish, film_app_note_save."""

server = MCPServer(name="product-film-ai", version=__version__, instructions=INSTRUCTIONS)
box = Toolbox()
# Declaring content blocks as the return type makes the SDK send text + image blocks, not JSON.
Content = list[str | Image]

def _out(res: Result) -> Content:
    text, img = res
    return [text, Image(data=img, format="jpeg")] if img else [text]


async def _run(coro) -> Content:
    try:
        return _out(await coro)
    except ToolFailure as exc:
        raise ToolError(str(exc))
    except Exception as exc:
        # Show the agent what broke instead of a bare "Error executing tool"; full trace goes to stderr.
        traceback.print_exc(file=sys.stderr)
        raise ToolError(f"Internal error ({type(exc).__name__}): {exc}")


# ---------------------------------------------------------------------------- models for schemas
class WebOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    appUrl: str = Field(description="URL of the demo instance, e.g. http://localhost:5199 (never a deployed site).")
    path: str | None = Field(None, description="Path to open after sign-in, e.g. /invoices.")
    signIn: list[Step] | None = Field(None, description="Steps run off camera before recording. Type secrets as $env:NAME.")
    storageState: str | None = Field(None, description="A Playwright storage-state file with a signed-in session.")
    allowHosts: list[str] | None = Field(None, description="Extra hosts the window may send writes to (test-mode services only).")
    displayHost: str | None = Field(None, description="What the address bar shows, e.g. app.acme.com.")
    width: int | None = Field(None, description="Viewport width in CSS px (default 1280).")
    height: int | None = Field(None, description="Viewport height in CSS px (default 800).")
    colorScheme: Literal["light", "dark"] | None = None


class TerminalOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cwd: str | None = None
    shell: str | None = Field(None, description="Default /bin/bash.")
    env: dict[str, str] | None = Field(None, description="Extra env vars; values may use $env:NAME.")
    title: str | None = Field(None, description="Window title shown in the frame.")
    setup: list[str] | None = Field(None, description="Commands run off camera before recording.")
    setupTimeoutMs: int | None = None
    home: Literal["scratch", "real"] | None = None
    fontSize: int | None = None


class Cta(BaseModel):
    label: str = Field(max_length=60)
    url: str | None = Field(None, description="https link")


class Persona(BaseModel):
    name: str | None = None
    email: str | None = None
    handle: str | None = None


class DataOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store: Literal["isolated", "seeded", "existing"] | None = None
    url: str | None = Field(None, description="The demo's database URL (checked to be on this machine).")
    allowRemote: bool | None = None
    reason: str | None = None


class Replacement(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str = Field(alias="from")
    to: str


class PostIn(BaseModel):
    film: str = Field(description="Film id")
    platform: Literal["x", "linkedin", "bluesky", "mastodon"]
    text: str
    account: Literal["brand", "me"] = "brand"
    scheduled_at: str | None = Field(None, description="ISO 8601 time")


def _dump(m: BaseModel | None) -> dict | None:
    return m.model_dump(exclude_none=True, by_alias=True) if m else None


# ---------------------------------------------------------------------------- before recording
@server.tool(description="product-film-ai's guide to recording a film: the voiceover, beats, web and terminal apps, data, docs films, re-records, comments, posts. Lists this repo's app notes. Call it first.")
async def film_guide(topic: str | None = None, repoDir: str | None = None) -> Content:
    return await _run(box.film_guide(topic, repoDir))


@server.tool(description="What earlier films saved about starting this repo's apps (.pfa/apps and .pfa/local). Show your person each command before running it.")
async def film_app_notes(appKey: str | None = None, repoDir: str | None = None) -> Content:
    return await _run(box.film_app_notes(appKey, repoDir))


@server.tool(description="Save or replace the note on starting one app for a film: commands with placeholders, variable NAMES (never values), ports, dev sign-in path, what to avoid. Refused if it looks like a secret. keep='repo' to commit and share, 'local' for this machine only. Ask first in a public repo.")
async def film_app_note_save(appKey: str, body: str, keep: Literal["repo", "local"] = "repo", repoDir: str | None = None) -> Content:
    return await _run(box.film_app_note_save(appKey, body, keep, repoDir))


@server.tool(description="Read-only safety checklist before starting a demo instance: repo, data, queues, server keys, ports, tools. Reads env names and hosts, never values. Tell your person what it says; wait for their OK on 'check' or 'stop' rows. Run again after you make a demo env file.")
async def film_check(repoDir: str | None = None, kind: Literal["web", "terminal"] = "web", envFile: str | None = None, offline: bool = False) -> Content:
    return await _run(box.film_check(repoDir, kind, envFile, offline))


@server.tool(description="Tell your person (on their Films page) whether you carry on by yourself, are waiting for them, or are stuck, and why. Call it whenever you stop for them before the upload, and with 'continuing' when you go on.")
async def film_status(
    state: Literal["continuing", "waiting", "blocked"],
    reason: Literal["needs_ok_on_check", "question", "cant_start_app", "missing_tool", "not_product_repo", "needs_login_or_data", "needs_restart", "server_refused", "other"] | None = None,
    note: Annotated[str | None, Field(max_length=600)] = None,
    requestId: str | None = None,
    agent: str | None = None,
    repoDir: str | None = None,
) -> Content:
    return await _run(box.film_status(state, reason, note, requestId, agent, repoDir))


@server.tool(description="The product's features, newest first: which have a film and which do not, likely routes, and each feature id for film_start.")
async def film_features(without: Literal["film"] | None = None, search: str | None = None, limit: Annotated[int, Field(ge=1, le=50)] = 10,
                        brandId: str | None = None, repoDir: str | None = None) -> Content:
    return await _run(box.film_features(without, search, limit, brandId, repoDir))


@server.tool(description="Add a feature you just built (so it can get a film and be tracked for staleness).")
async def film_add_feature(title: str, description: str = "", routes: list[str] | None = None, brandId: str | None = None) -> Content:
    return await _run(box.film_add_feature(title, description, routes, brandId))


@server.tool(description="The docs films to make: connected docs sites, which sections show something being done in the app, which have a film, and suggested films with their docsSectionIds.")
async def film_docs(sourceId: str | None = None, brandId: str | None = None) -> Content:
    return await _run(box.film_docs(sourceId, brandId))


@server.tool(description="Every finished docs film, page by page, with the snippet to paste under each heading in this repo's docs.")
async def film_embed_docs(format: Literal["mdx", "html", "gitbook", "markdown", "link"] | None = None, sourceId: str | None = None, brandId: str | None = None) -> Content:
    return await _run(box.film_embed_docs(format, sourceId, brandId))


@server.tool(description="For a film flagged out of date: the commits on its watched code since the take, changed docs sections, and the lines the film says. Decide whether it needs a new take.")
async def film_changes(filmId: str) -> Content:
    return await _run(box.film_changes(filmId))


@server.tool(description="After film_changes, when nothing the film shows or says is different: stop flagging it until the next change.")
async def film_still_accurate(filmId: str, reason: str, checkedAt: str | None = None) -> Content:
    return await _run(box.film_still_accurate(filmId, reason, checkedAt))


@server.tool(description="Comments your team pinned to moments of a film and sent to you. Record the film again with every change, then answer each with film_comment_reply.")
async def film_comments(filmId: str, includeResolved: bool = False) -> Content:
    return await _run(box.film_comments(filmId, includeResolved))


@server.tool(description="Wait up to 25 s for a new comment (or reply) sent to you. While you keep calling it, the studio shows your team you are watching.")
async def film_comments_watch(filmId: str, cursor: str | None = None, waitSeconds: Annotated[int, Field(ge=1, le=25)] = 25, agent: str | None = None) -> Content:
    return await _run(box.film_comments_watch(filmId, cursor, waitSeconds, agent))


@server.tool(description="Reply to a comment as the coding agent, saying what changed in the new take. resolve=true only for what you fixed.")
async def film_comment_reply(filmId: str, commentId: str, body: str, resolve: bool = False, agent: str | None = None) -> Content:
    return await _run(box.film_comment_reply(filmId, commentId, body, resolve, agent))


@server.tool(description="The film's share link and embed. publish=true publishes a waiting take first (after you watched it). Needs your own login, not a prompt's token.")
async def film_share(filmId: str, publish: bool = False) -> Content:
    return await _run(box.film_share(filmId, publish))


# ---------------------------------------------------------------------------- recording
@server.tool(description="Start recording a film of a demo instance of the app (a second copy on a free port with throwaway data). Swaps your name, email, user and machine name for a persona on screen. Answers with a picture of the first frame.")
async def film_start(
    kind: Literal["web", "terminal"],
    title: Annotated[str, Field(max_length=120, description="The title card's headline.")],
    kicker: Annotated[str | None, Field(max_length=60, description="Short line above the title (product or feature name).")] = None,
    subtitle: Annotated[str | None, Field(max_length=160)] = None,
    cta: Cta | None = None,
    appName: str | None = None,
    web: WebOptions | None = None,
    terminal: TerminalOptions | None = None,
    featureIds: list[str] | None = None,
    docsSectionIds: list[str] | None = None,
    filmId: Annotated[str | None, Field(description="Re-record: the film this take becomes a new version of.")] = None,
    watchPaths: Annotated[list[str] | None, Field(description="Repo paths this film covers, for staleness detection.")] = None,
    repoDir: str | None = None,
    envFile: Annotated[str | None, Field(description="A scratch env file (e.g. .env.demo) for $env:NAME; its values are scanned for too.")] = None,
    data: DataOptions | None = None,
    persona: Persona | None = None,
    headed: bool = False,
) -> Content:
    args = {
        "kind": kind, "title": title, "kicker": kicker, "subtitle": subtitle, "cta": _dump(cta), "appName": appName,
        "web": _dump(web), "terminal": _dump(terminal), "featureIds": featureIds, "docsSectionIds": docsSectionIds,
        "filmId": filmId, "watchPaths": watchPaths, "repoDir": repoDir, "envFile": envFile, "data": _dump(data),
        "persona": _dump(persona), "headed": headed,
    }
    if web and web.displayHost:
        args["displayHost"] = web.displayHost
    return await _run(box.film_start({k: v for k, v in args.items() if v is not None}))


@server.tool(description="Record one beat: a narrated line and the steps it covers, performed on camera. The footage holds until the line has been said; anything between beats is cut. A beat whose step fails is not kept. Answers with notes on the line and a picture.")
async def film_beat(
    say: Annotated[str, Field(max_length=400, description="The narrated line, voiced exactly as written.")],
    do: Annotated[list[Step] | None, Field(max_length=24, description="Steps this line covers. None: hold on the screen.")] = None,
    caption: Annotated[str | None, Field(max_length=400, description="What the caption shows instead, e.g. '/approve'.")] = None,
    focus: Annotated[Target | None, Field(description="What the line is about when it is not a clicked control. Terminal: {match: regex}.")] = None,
    payoff: Annotated[bool, Field(description="The one beat with the result to remember.")] = False,
    chapter: str | None = None,
    callout: Annotated[str | None, Field(max_length=120)] = None,
    docsSection: str | None = None,
) -> Content:
    args = {"say": say, "do": [s.model_dump(exclude_none=True) for s in (do or [])], "caption": caption,
            "focus": _dump(focus), "payoff": payoff, "chapter": chapter, "callout": callout, "docsSection": docsSection}
    return await _run(box.film_beat(args))


@server.tool(description="Swap text on screen for demo data, now and on every page after (text, titles, placeholders, form values). Terminal: output from now on.")
async def film_fill(replacements: Annotated[list[Replacement], Field(min_length=1, max_length=50)], wholeWords: bool = True) -> Content:
    return await _run(box.film_fill([{"from": r.from_, "to": r.to} for r in replacements], wholeWords))


@server.tool(description="A picture and outline of the screen, NOT recorded. With steps, runs them off camera first: reach the state the next beat starts from, undo a cut beat, or sign in again.")
async def film_view(do: Annotated[list[Step] | None, Field(max_length=40)] = None) -> Content:
    return await _run(box.film_view([s.model_dump(exclude_none=True) for s in do] if do else None))


@server.tool(description="Cut the last beat, or the named beat (e.g. b3) and every beat after it.")
async def film_discard_beat(beat: str | None = None) -> Content:
    return await _run(box.film_discard_beat(beat))


@server.tool(description="Check out another git ref (a branch, a PR, the 'before' of a before/after) in a temporary worktree outside the repo. Removed at film_finish.")
async def film_worktree(ref: str, repoDir: str | None = None) -> Content:
    return await _run(box.film_worktree(ref, repoDir))


@server.tool(description="Register a file made only for the film; it is deleted at film_finish.")
async def film_temp_file(path: str) -> Content:
    return await _run(box.film_temp_file(path))


@server.tool(description="Build the take and its manifest, run the checks and the secret scan over every line, step and the text on screen, and write the local review page with a confirmation code.")
async def film_review() -> Content:
    return await _run(box.film_review())


@server.tool(description="Upload the take a clean film_review passed (its confirmation code), then wait for the render. Call again with the same code to check on it.")
async def film_upload(confirm: str, waitSeconds: Annotated[int, Field(ge=0, le=600)] = 240) -> Content:
    return await _run(box.film_upload(confirm, waitSeconds))


@server.tool(description="Close the browser or terminal, delete scratch dirs, temp files and worktrees, and compare git status with the start.")
async def film_finish() -> Content:
    return await _run(box.film_finish())


# ---------------------------------------------------------------------------- posts & runners
@server.tool(description="Finished films that can be posted, newest with nothing posted first, with their lines and share links.")
async def film_postable(brandId: str | None = None) -> Content:
    return await _run(box.film_postable(brandId))


@server.tool(description="Save launch posts you wrote for films as drafts on the Planner (schedule=true only when your person asked). Each post carries the film's social clip.")
async def film_plan_posts(posts: Annotated[list[PostIn], Field(min_length=1, max_length=40)], schedule: bool = False, agent: str | None = None) -> Content:
    return await _run(box.film_plan_posts([p.model_dump(exclude_none=True) for p in posts], schedule, agent))


@server.tool(description="Machines running `pfa runner`, which record films with their own coding agent on request.")
async def film_runners() -> Content:
    return await _run(box.film_runners())


@server.tool(description="Ask a runner machine to record a film with its own coding agent, with nobody at that computer.")
async def film_record_on_runner(featureIds: list[str] | None = None, docsSectionIds: list[str] | None = None, filmId: str | None = None,
                                runnerId: str | None = None, agent: Literal["claude", "codex", "copilot", "custom"] | None = None,
                                repo: str | None = None, instructions: str | None = None) -> Content:
    return await _run(box.film_record_on_runner(featureIds, docsSectionIds, filmId, runnerId, agent, repo, instructions))


@server.tool(description="A runner job's status and step, or your latest jobs.")
async def film_runner_job(jobId: str | None = None) -> Content:
    return await _run(box.film_runner_job(jobId))


@server.tool(description="Stop a runner job.")
async def film_stop_runner_job(jobId: str) -> Content:
    return await _run(box.film_stop_runner_job(jobId))


@server.tool(description="Who this machine is signed in as, and which brands it can record for.")
async def film_whoami() -> Content:
    return await _run(box.film_whoami())


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
