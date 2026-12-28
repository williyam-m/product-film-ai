# Architecture

product-film-ai has two halves. The **agent** (`pfa`) runs on the machine where the product is
built, next to the coding agent; the **server** turns takes into finished films and is where the
team works on them.

```mermaid
flowchart LR
  subgraph machine["Developer's machine or a runner"]
    agent["Coding agent<br/>Claude Code, Copilot, Cursor, Codex"]
    pfa["pfa MCP server<br/>recorders, safety check, secret scan, review"]
    app["Demo instance of the app"]
    agent -- "MCP tools (stdio)" --> pfa
    pfa -- "drives and films" --> app
  end
  subgraph server["product-film-ai server"]
    api["Django + DRF<br/>API, web app, share pages, embeds"]
    db[("Postgres")]
    media[("Media volume")]
    temporal["Temporal"]
    workers["Render workers"]
    rabbit["RabbitMQ"]
    celery["Celery worker + beat"]
    redis[("Redis")]
  end
  pfa -- "take: footage, poster, manifest (HTTPS)" --> api
  api --> db
  api --> media
  api -- "start RenderFilm" --> temporal --> workers
  workers --> media
  api -- "tasks" --> rabbit --> celery
  celery --> redis
  api --> redis
```

## The agent (`agent/pfa`)

| Module | What it does |
|---|---|
| `mcp_server.py` | The MCP server (`pfa serve`): 39 tools and 6 prompts, with argument schemas and read/write annotations. |
| `tools.py` | Every tool as a plain async method. The MCP server, the shell route and `pfa run` all go through the MCP server's own `call_tool`, so arguments are validated the same way everywhere. |
| `session.py` | One take from `film_start` to `film_finish`: recorder, beats, persona swaps, review, upload, clean-up. |
| `recorder/web.py` | Headless Chromium over CDP: screencast footage at device scale, steps with where they acted, the outbound guard. |
| `recorder/electron.py` | A desktop app's window over CDP, launched with the repo's own Electron and a scratch profile, or attached. |
| `recorder/terminal.py` | A real shell in a pty, emulated with pyte and rendered to frames; persona swaps rewrite output before it reaches the screen. |
| `recorder/frames.py` | Timestamped frames to exact-length constant-frame-rate H.264 segments. |
| `check.py` | The read-only safety checklist (`film_check`). |
| `secrets.py` | The secret scanner: known token formats and literal values from env files. The server imports it too. |
| `manifest.py` | The take manifest schema and its confirmation code. The server imports it too. |
| `review_page.py` | The local review page. |
| `daemon.py`, `cli.py` | The shell route and the `pfa` command line. |
| `runner.py` | `pfa runner`: unattended films with the machine's coding agent. |

A beat is filmed as the agent's steps run. Frames between beats are cut, so the agent can think
as long as it needs. The recorders never film the real cursor; each step records where it acted
(a box, a point, key presses), and the server draws the cursor, clicks and camera from that.

`film_review` turns the beats into one MP4, a poster and a manifest, runs the checks and the
secret scan, and writes the review page. The confirmation code is the first 12 hex digits of the
SHA-256 of the manifest's canonical JSON; `film_upload` sends the take only with the code of the
last clean review, and the server recomputes it.

## The server (`server/`)

| App | Models and responsibilities |
|---|---|
| `accounts` | `Workspace`, `Membership` (owner, editor, viewer), `Brand` (look, film defaults, repos, webhooks, auto-refresh, embed key), `ApiToken` (personal, capture, ci), `AgentSignupRequest`, `DeviceAuthorization`, `LoginCode`. Bearer-token authentication. |
| `films` | `Feature`, `DocsSource`, `DocsSection`, `Film`, `Take`, `Version`, `LanguageTrack`, `VoiceTake` (booth), `Comment`, `AgentWatch`, `RecordRequest`, `Runner`, `RunnerJob`, `Post`, `ViewEvent`. The API, the public share and embed pages, and the domain logic in `services.py`. |
| `rendering` | The Temporal workflow and activities, the Temporal worker command, and the render engine. |
| `integrations` | Celery tasks, the docs crawler, the brand reader, SSRF-safe outbound HTTP, the GitHub webhook, the broker-down fallback. |
| `pfa_server` | Settings, URLs, the error format, the site views (`/skill.md`, `/llms.txt`, `/install.sh`, `/dist/`, the web app). |

### A film's life

```mermaid
sequenceDiagram
  participant A as pfa (agent)
  participant S as Django API
  participant T as Temporal
  participant W as Render workers
  A->>S: POST /api/v1/takes (manifest, footage, poster)
  S->>S: check the confirmation code, footage hash, secrets, limits
  S->>S: Film (new or re-record) + Take + Version (queued)
  S->>T: start RenderFilm(version)
  T->>W: prepare, voice, plan
  par chunk 1..N
    T->>W: render_chunk(k, N)
  end
  T->>W: finalize (mix, encode, captions, social clip, GIF), publish
  W->>S: Version ready, published unless it waits for a person
  A->>S: GET /api/v1/versions/{id} until ready
```

A re-record (`filmId`) adds a take to the same film, so its share link and embeds stay and play
the new take once it is published. A re-record made with a prompt's capture token waits for a
person to publish it, unless it came from auto-refresh with auto-publish on.

### Version and playback boundaries

The signed-in editor reads both `latest_version` and `published_version`. Studio keeps a bounded
undo history in memory and stores the current edit patch in session storage by workspace, user,
film and base version. A submitted patch merges on the server under a film lock. The base version
guard rejects edits against a superseded cut. Publishing changes the selected version and film
metadata in one transaction. The public player reads the published timeline.

Studio obtains a publication report from `films/impact.py` and sends its digest to the
publish endpoint. The server checks the digest again under the film lock. The check covers
all affected paths, including those beyond the preview, and the released translations.
Other resources can still change independently after the check.

`films/path_guides.py` uses the viewer's playlist to produce the shared Markdown and
JSON guides. The path stores optional task notes in its draft and published snapshots.
Only the published snapshot records the approved cut IDs. If those no longer match,
the guide hides the notes until the reviewed cuts return or the path is republished.
The public reader never enters the player or writes analytics.

`films/paths.py` builds a release report using the live snapshot, eligible films and
selected published translations. `films/courses.py` uses the same report before and after
packaging. It copies assets into a capped temporary archive outside any database transaction,
then hands the completed file to Django for streaming. The online and offline players
share search and navigation. Only the offline template includes the LMS adapter.

Migration `0003_playback_events` keeps historical events and adds optional version and per-page
keys. The player reports each reached step at most once per page. A uniqueness constraint handles
retries, including out-of-order delivery of play and reach. Referrer aggregates use view events.
Migration `0004_searchable_transcripts` backfills case-folded chapter, narration and caption text
for ready versions. Budget upgrade time and storage for one pass over the existing timelines.
The library queries the live text and loads summary data in batches, including comment counts.
See [the API guide](api.md#find-a-film) for response compatibility and the counting rules.

### Guides, tours and subtitles

Migration `0005_guides_and_languages` adds an image map to each version and a language track
per version and code. A track keeps its draft, published text and revision together. Conditional
updates reject stale saves. Viewer routes resolve the published version first, then read its
published track. Guide image URLs include the version ID so a link to a former cut stops working
when another version goes live.

The motion planner projects recorded control positions through the camera for an earlier frame.
During chunk rendering the compositor shares the camera crop with a JPEG writer before drawing
video overlays. The pipeline stores the images alongside the cut. The guide, the tour and the
downloadable ZIP reuse those images. Building a translation or downloading a ZIP needs no new encode.
See [Publishing](publishing.md) for supported actions and fallback behavior.

### Rendering

`RenderFilm` (`rendering/workflows.py`) only orchestrates; every step is an activity, retried up
to three times:

| Activity | |
|---|---|
| `prepare_render` | Write the render spec: manifest, edits, the brand's look, booth recordings. |
| `voice_lines` | Voice every visible line. Lines are cached by engine, voice and text, so a re-render voices only what changed. |
| `plan_render` | The timeline (cards, beats, captions, chapters) and the motion plan (camera, cursor, clicks, overlays), as plain numbers every chunk agrees on. |
| `render_chunk` × N | Composite and encode one slice of the film. Chunks run in parallel across every worker. |
| `finalize_render` | Join the chunks, mix narration, music, clicks and keys, write captions and chapters, the social clip and the GIF. |
| `publish_render` | Store the files, mark the version ready, publish it, notify the brand's webhook. |
| `fail_render` | Record the stage and the error on the version. |

`PFA_RENDER_PARALLELISM` sets the number of chunks. `PFA_RENDER_BACKEND=inline` renders in a
thread without Temporal (development) and `sync` renders in the request (tests).

The recording brief is optional JSON on `RecordRequest`. The recorder and the server share
`pfa.direction` for hook instructions and style choices. The storyboard and the version writer
share edit validation and merge logic. Only the version writer locks the film and schedules
a render. Both accept the latest version ID to detect stale edits.

The timeline computes the social clip once in frame units. Chunks inside this window feed
a second H.264 encoder after compositing the product and before adding master captions.
`graphics.py` draws the clip at its target size. The vertical detail panel samples source
pixels. The finalizer concatenates each stream without another video encode and trims the
original PCM mix for the clip. Both streams use AAC. Subtitle downloads project the saved
cues or released translations onto this interval, so a translation needs no render.

When upgrading, drain existing render jobs, apply migrations, then run the server and workers
from the same revision. Old plans in progress lack the clip frame range. Already published
files remain available. Re-render to generate the new clip and subtitle timing.

The engine (`rendering/engine/`) is plain Python with numpy, Pillow and ffmpeg: `timeline.py`,
`motion.py`, `compositor.py` (frames, cursor, highlights, callouts, key caps, captions, cards,
camera bubble), `audio.py` (generated music beds, ducking, clicks), `tts.py` (Edge neural voices,
then macOS `say`, then `espeak-ng`, or silence) and `render.py`.

### Background jobs (Celery on RabbitMQ)

| Task | When |
|---|---|
| `read_brand` | A brand's website is set or read again: logo, colours, fonts. |
| `crawl_docs` | A docs site is connected or read again: sections, changes, stale films, auto-refresh. |
| `refresh_docs` | Every hour: docs not read for `PFA_DOCS_REFRESH_HOURS` (24) are read again. |
| `notify_film_ready` | A film finished: the brand's Slack-compatible webhook. |
| `dispatch_due_posts` | Every minute: scheduled posts go to the brand's post webhook. |
| `expire_runner_jobs` | Every 2 minutes: jobs nobody picked up in 30 minutes, jobs whose runner went quiet. |
| `expire_stale_requests` | Every 5 minutes: sign-up and device requests past their time. |
| `purge_trash` | Every hour: films in the trash for 30 days, with every file they had. |

When RabbitMQ cannot be reached, `integrations.queue.enqueue` runs the task in a background thread
instead, so a brand read or a docs crawl never turns into an error for the person.

### Requests, runners and pull requests

A `RecordRequest` is one ask for a film: what to film (features, docs sections, an existing
film), for which brand, and what the agent says about it (`film_status`: continuing, waiting or
blocked, and why). It comes from a prompt made in the web app, a runner job, auto-refresh or a
merged pull request.

A `RunnerJob` puts a request on a `Runner`. On each heartbeat the runner gets its oldest queued
job, with an unattended prompt and a fresh capture token for the brand; the job's token is revoked
when the job ends. A job ends as succeeded (a take was uploaded), skipped (the agent found nothing
a user can see, or the film is still accurate) or failed.

Merged pull requests reach the server through the GitHub Action (`/api/v1/ci/pull-request`, with
a CI key) or the GitHub webhook (`/api/v1/integrations/github/<brand>`, HMAC-signed). Both name
the pull request the same way, so one pull request gets one film.

## The web app (`web/`)

React 19, TypeScript and Vite. In production Django serves the built app (WhiteNoise) from the
same address as the API, and the app uses the session cookie and CSRF. In development the Vite
dev server (port 5273) proxies the API. The navigation bar links to Films, Learning paths,
Features, Docs and Launch planner. Open a film to enter Studio. The workspace menu contains
Brand & look, Connect your agent, Runners, Settings and the workspace and brand selectors.
Sign-in, device approval and agent sign-up approval share an authorization screen layout.

### Shared interface controls

Workspace pages use the React components in `web/src/ui/` for inputs, buttons, cards,
notifications, pickers, disclosure panels and playback. Keep page layouts in the
page stylesheets and shared colours and typography in `web/src/styles.css`.

The JavaScript and CSS in `agent/pfa/assets/ui/` run without React or a network connection.
Vite bundles them for the workspace. Django includes the same files in published pages and
course archives, and the agent wheel supplies the player for local recording reviews.
When changing these files, test the web app and exported pages, then rebuild the agent wheel
and the bundled example guide if affected.

## Deployment

One Docker image runs the API (gunicorn), the render worker, the Celery worker and Celery beat;
`compose.yaml` adds Postgres, Redis, RabbitMQ and Temporal's single-binary server. See
[self-hosting.md](self-hosting.md).

### Translated audio

`films/editions.py` accepts a complete draft and a voice listed for its language. The same
revision check applies to editors and coding agents. `films/dubs.py` schedules the job after
commit, with a single background worker in eager local mode or a Celery task on a team server.
Only the track ID and job ID enter the queue. The worker claims a queued ID once. Progress and
completion use conditional writes on that ID so an old task cannot replace a newer preview.
Cancellation invalidates the ID. Work already inside a speech or media command can take until
that command returns to stop. An interrupted job can be cancelled and requested again.

`rendering/engine/dubbing.py` uses the stored timeline and original sound events. It looks up
each visible line in the native voice cache, checks its duration, fits it if necessary, then
mixes a new soundtrack. FFmpeg copies the master video stream and encodes only the new audio.
A ready preview ID remains separate from `published_dub`. Publication requires matching draft
lines and the exact preview ID. Replacing either reference retires the old MP4 after commit
when neither reference needs it. Timed links still use the master's shot boundaries.

The public media route requires the current film, version, language and released ID on every
request, including seeks. A missing file falls back to the original soundtrack on the next
page load. The impact report blocks release of a cut with missing dubs. Course creation uses
the released voice ID and file size in the checked release and verifies it again after copying.
