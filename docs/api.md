# HTTP API

Everything the web app, the `pfa` agent and the GitHub Action do goes through this API, so
anything can be automated with it. Base URL: `https://<your server>/api/v1/`.

- [Authentication](#authentication)
- [Errors](#errors)
- [Accounts and sign-in](#accounts-and-sign-in)
- [Workspace, team and brands](#workspace-team-and-brands)
- [Features and docs](#features-and-docs)
- [Takes, films and versions](#takes-films-and-versions)
- [Learning paths](#learning-paths)
- [Comments and the booth](#comments-and-the-booth)
- [Prompts, agent status and runners](#prompts-agent-status-and-runners)
- [GitHub](#github)
- [Posts](#posts)
- [Public pages and embeds](#public-pages-and-embeds)

## Authentication

**Bearer tokens** (agents, scripts, CI):

```bash
curl -H "Authorization: Bearer pfa_..." https://films.example.com/api/v1/me
```

A token acts in its own workspace, as its person, within their role. Capture tokens (from Record
prompts and runner jobs) are limited to one brand and to recording; GitHub Action keys can only
call `/ci/`. See [SECURITY.md](../SECURITY.md#on-the-server) for exactly what each kind can do.

**Sessions** (the web app): the session cookie from `/auth/verify`, plus the `X-CSRFToken`
header (from the `csrftoken` cookie or `GET /auth/csrf`) on every request that changes something.
A person in several workspaces picks one with the `X-Workspace: <id>` header; without it, or with
a workspace they are not in, requests act in their first workspace.

**Roles.** Viewers can read and comment. Recording, editing, publishing, sharing, docs, runners,
posts and brand settings need an owner or editor. The team endpoints need an owner. A refused
request is a `403` that says which role is needed.

**Rate limits.** Signed-out requests: 120 a minute. Agent sign-up, sign-in code emails and
device sign-in: 10 an hour per address. Code checks: 30 an hour per address. Take uploads:
`PFA_UPLOADS_PER_HOUR` per brand (12).

## Errors

Errors are JSON with a message and a stable `code`:

```json
{"detail": "This film is still rendering its last take. Record it again once that finishes.", "code": "still_rendering"}
{"featureIds": "A list of ids.", "code": "invalid"}
```

Field errors use the field's name as the key. Request bodies must be JSON objects (or multipart
forms where noted); anything else is `400 parse_error`. So is text no database can store (a NUL
character `\u0000` or a lone UTF-16 surrogate such as `\ud800`), a number out of range (`1e999`,
`NaN`, `Infinity`) and nesting deeper than 32 levels, anywhere in the body or an uploaded take's
manifest. A NUL character (`%00`) in the address is `400 invalid`.

| Code | Status | Meaning |
|---|---|---|
| `invalid`, `parse_error` | 400 | A field or the body is not what the endpoint takes. |
| `bad_confirmation` | 400 | The take's confirmation code does not match its manifest: run `film_review` again. |
| `secret_found` | 400 | The take contains something that looks like a secret. |
| `links_dropped` | 400 | A re-record must keep every feature and docs section the film is linked to. |
| `version_changed` | 400 | The latest cut changed after you loaded it. Read the film again and reconcile your edit. |
| `still_rendering` | 400 | The film's last take or version is still rendering. |
| `no_runner` | 400 | No runner with the repo is registered. |
| `last_owner` | 400 | A workspace keeps at least one owner. |
| `invalid_code`, `disposable_email` | 400 | Sign-in or sign-up code wrong or expired; throwaway inbox refused. |
| `not_authenticated`, `authentication_failed` | 401 | No token or session; unknown, expired or revoked token. |
| `permission_denied` | 403 | The role or the token kind cannot do this. |
| `not_found` | 404 | Not there, or not in your workspace. |
| `already_member` | 409 | The person is already in the workspace. |
| `throttled` | 429 | Too many requests; the message says when to try again. |
| `server_error` | 500 | Something broke on the server. It is logged; retry, and report it if it keeps happening. |

## Accounts and sign-in

| Endpoint | |
|---|---|
| `GET /health` | `{"ok", "db", "cache", "render"}`; 503 when the database or cache is down. No auth. |
| `POST /agent/sign-up` | `{email, name?, client?}`. Emails a 6-digit code and an Approve link (60 minutes). `201 {requestId, statusUrl, tell}`. No auth. |
| `POST /agent/verify` | `{email, code}` → `{status: "signed_up", token, setup}`. No auth. |
| `GET /agent/sign-up/{requestId}` | Poll after the person clicks Approve: `{status}`, then once `{status: "approved", token, setup}`. No auth. |
| `GET, POST /agent/approve` | The Approve page: `?r=&t=` shows the request; `POST {r, t, decision: "approve" or "deny"}`. No auth. |
| `POST /device/start` | `{client?}` → `{deviceCode, userCode, verificationUrl, interval, expiresIn}` (`pfa login`). No auth. |
| `POST /device/poll` | `{deviceCode}` → `{status}`, then once `{status: "approved", token, setup}`. No auth. |
| `POST /device/approve` | `{userCode, decision?}`. Signed in with a session only (a token cannot approve a wider one). |
| `GET /auth/csrf` · `POST /auth/login` · `POST /auth/verify` · `POST /auth/logout` | Web sign-in: `login {email}` emails a code (shown as `devCode` with `DJANGO_DEBUG`), `verify {email, code, name?}` starts the session. |
| `GET /me` | You, your workspace and role, `workspaces` (each with your role), the brands you can see, the token in use, and the server's addresses. |
| `GET, POST /tokens` | Your tokens in this workspace. `POST {name, client?, kind?: "capture", brand?}` → the token once (`token`); a capture token needs `brand`. Not with a capture token. |
| `DELETE /tokens/{id}` | Revoke one of your tokens, or (owners and editors) any of the workspace's GitHub Action keys. |

## Workspace, team and brands

| Endpoint | |
|---|---|
| `GET /members` | The team: `{id, user, email, name, role}`. |
| `POST /members` | Owners: `{email, role?: "owner" or "editor" or "viewer"}` invites someone (default editor). `409 already_member` if they are in. |
| `PATCH /members/{id}` | Owners: `{role}`. |
| `DELETE /members/{id}` | Owners remove someone; anyone can remove themselves (leave). Their tokens in the workspace are revoked. |
| `GET, POST /brands` | Brands. `POST {name, website?, …}`; a website is read for its logo, colours and fonts in the background. |
| `GET, PATCH, DELETE /brands/{id}` | One brand: `name, website, colors, fonts, locked, style` (film defaults); `colors`/`fonts` changed by hand are added to `locked` (`colors.primary`, `fonts.heading`…) so nothing learned replaces them, and sending `locked` sets it exactly. Read-only `look` (what films are cut in, with `sources`: `you`, `app`, `website`, `default`) and `learned_look` (read from the product while recording), `badge, repo_remotes, notify_webhook_url, post_webhook_url, auto_refresh` (`off`, `docs`, `all`), `auto_refresh_publish, pr_films`; read-only `embed_key, read_status`. Owners and editors also get `github_webhook_secret`. `PATCH` takes JSON or multipart with a `logo` file. A workspace keeps one brand. |
| `POST /brands/{id}/read` | Read the website again (202). |

`style` keys: `voice` (an Edge voice id or `none`), `music` (`calm`, `upbeat`, `focus`, `none`),
`music_volume` (0–1), `burn_captions`, `show_labels`, `zoom` (`auto`, `off`), `zoom_strength` (0–2), `cursor`,
`click_sounds`, `key_sounds`, `title_card`, `end_card`, `background` (`brand`, `light`, `dark`),
`frame` (`auto`, `browser`, `window`, `none`), `quality` (`720p`, `1080p`),
`opening` (`title`, `result`), `pace` (`standard`, `brisk`, `guided`), `caption_mode` (`classic`, `phrase`),
`progress` and `spotlight` (boolean), `social_format` (`4:5`, `9:16`, `1:1`).
Set `title_card` to false for immediate action. New brands use sidecar subtitles by default. Set `burn_captions` to true to reserve space for captions below the recording.
Set `show_labels` to true to overlay callouts, chapter names and shortcut keys. Chapter navigation and subtitle files remain available with both settings off.

## Features and docs

| Endpoint | |
|---|---|
| `GET /features` | `?brandId=&repoRemote=&search=&without=film&limit=` → `{features, docsSectionsWithoutFilm, brand}`. |
| `POST /features` | `{title, description?, routes?, brand?, repoRemote?}`. |
| `PATCH, DELETE /features/{id}` | Edit; delete (not with a capture token). |
| `GET, POST /docs/sources` | Connected docs sites. `POST {url, platform?, brand?}` reads it in the background (`platform`: `website`, `docusaurus`, `gitbook`, `mintlify`; detected when left out). |
| `POST, DELETE /docs/sources/{id}` | Read again (202); disconnect. |
| `GET /docs/sections` | Every section with its `state`: `covered`, `in_progress`, `docs_changed`, `unfinished`, `no_video`, `not_needed`. |
| `PATCH /docs/sections/{id}` | `{shows_action: true, false or null}`: a person's call on whether a section needs a film (`null` returns it to the detector). |
| `GET /docs/todo` | The films to record: re-takes first, then new films page by page, each with its `start` arguments for `film_start`. |
| `GET /docs/embeds` | `?format=mdx|html|gitbook|markdown|link` → every finished docs film by page with its snippet, and the `embed.js` script tag. |

## Takes, films and versions

### Upload a take

`POST /takes`, multipart: `manifest` (the JSON manifest), `footage` (MP4), `poster` (JPEG), and
optionally `brand`. The `pfa` agent does this in `film_upload`. The server checks the confirmation
code, the footage hash, the length, the size, the rate limit and the text, then makes the film (or
a new take of `film_id`) and queues the render:

```json
{"film": "film_abc", "take": 1, "version": 12, "status": "queued", "studioUrl": "…", "shareUrl": "…", "awaitingPublish": false}
```

The brand is, in order: the manifest's `brand_id`, the Record request's brand, the brand whose
`repo_remotes` include the take's git remote, the `brand` field, the first brand you can see.

### Films

| Endpoint | |
|---|---|
| `GET /films` | Filter by `brandId`, `repoRemote`, `search`, `kind` (web, electron, terminal), `stale=1`, `review=1`, `failed=1` or `trash=1`. Sort by `updated` (default), `created`, `views` or `title` with `?sort=`. |
| `GET /films/{id}` | A film (by id or slug) with its published and latest version, latest take, features, docs sections, staleness and embed code. |
| `PATCH /films/{id}` | `{title?, visibility?: "private" or "unlisted" or "public", watch_paths?, features?}`. |
| `DELETE /films/{id}` · `POST /films/{id}/restore` | To the trash (emptied after 30 days) and back. |
| `GET /films/{id}/versions` | The newest 50 cuts including version titles and take numbers. |
| `POST /films/{id}/plan` | With editor access, submit `{edits, baseVersion?}` to estimate the merged script without saving edits or rendering. Returns `identity, baseVersion, duration, payoff, beats, social, notes`. Beat estimates include `id, say, start, seconds, hold, notes`. |
| `GET /versions/{id}/social.vtt`, `social.srt` | Subtitles timed to the selected cut's clip. Add `?lang=es` for a released translation. Requires a ready cut with clip timing and workspace access. |
| `POST /films/{id}/versions` | Render a new cut from `{edits, draft?, baseVersion?}`. Edits can include `title, product_name, palette, headline, payoff, kicker, subtitle, cta, style, unbooth` and `beats: {<beat id>: {say, caption, callout, chapter, hidden, zoom, highlight, framing, trim_end}}`. |
| `GET /versions/{versionId}/impact` | Preview the effect of publishing a ready version. Requires a workspace session or personal token. |
| `POST /films/{id}/versions/{versionId}/publish` | Switch links and embeds to this ready cut. Supply `{"review": "<id>"}` to guard against changes since review. |
| `GET /versions/{id}` | One version's status, stage, progress and files (agents poll this after uploading). |
| `POST /films/{id}/share` | `{publish?, visibility?}` → `{shareUrl, guideUrl, tourUrl, embedUrl, embedHtml, markdown, visibility, playing}`. `publish` releases a take waiting for a person. Not with a capture token. |
| `GET /films/{id}/stats` | Lifetime `views, plays, completes, completionRate, actions, embeds, guides, tours, toursFinished, topReferrers` and the current cut under `published`. |
| `GET /films/{id}/changes` | For an out-of-date film: code and docs changes since the take, and its lines. |
| `POST /films/{id}/still-accurate` | `{reason, checkedAt?}`: stop flagging it. Changes after `checkedAt` still count. |

A version's `status` is `queued`, `rendering`, `ready` or `failed`, with `stage` and `progress`
(0–1) while it renders; a ready version has `video_url`, `poster_url`, `captions_url`,
`chapters_url`, `social_url`, `gif_url`, `duration` and `timeline`.

`product_name` accepts up to 80 printable characters. An empty name restores automatic
selection. Choose `auto`, `monochrome` or `brand` for `palette`. The plan reports
`identity` with `name`, `primary` and `monochrome`. Each new cut stores that snapshot in
`timeline.identity` for its player and guides.

Each take beat exposes `max_trim` in seconds. Set `trim_end` between zero and this limit.
For a close-up use `"framing":{"x":0.2,"y":0.3,"w":0.5,"h":0.25}` in the beat edit.
All values are fractions of the recorded viewport measured from the top left. The box
must fit inside the recording and span at least 1% in each direction. Set `zoom` to
`auto` if a previous edit turned it off. Use `framing: null` to clear the selection.

`headline` is display copy up to 90 characters. An empty headline falls back to the film title.
`payoff` takes a beat ID or null for automatic selection. A hidden result falls back to a
visible recorded payoff or the last step. A fresh render records the effective style,
`timeline.voices` by step and `timeline.social` with `format, width, height, fps, first, end, seconds, beats, partial`.
The frame interval includes `first` and excludes `end`. A partial clip begins inside a result
that exceeds 30 seconds. Older versions can lack these fields.

### Find a film

`GET /films?search=payment%20link&review=1&page=1&limit=24` searches titles and the **published**
script, captions and chapters. Review status and failures refer to the latest cut. Supplying
`page` returns `{items, total, page, limit}`, with one-based pages and 1–100 items per page
(default 24). Omitting `page` preserves the array response of up to 200 films. Each summary
includes `comments_open`, the number of unresolved top-level comments.

### Review before publishing

Read `latest_version.id` from the film and send it as `baseVersion` to guard against a concurrent
edit. For example, submit this JSON to `POST /films/film_abc/versions`.

```json
{
  "draft": true,
  "baseVersion": 12,
  "edits": {
    "title": "Get paid faster",
    "beats": {"b2": {"say": "Choose a customer to start an invoice."}},
    "cta": {"label": "Create an invoice", "url": "https://app.example.com/invoices/new"}
  }
}
```

Edits merge with the latest cut of the same take. Pending drafts keep their review requirement
on later edits. In other cases, omitting `draft` preserves automatic publishing on successful render.
A draft can be `ready` with `awaiting_publish: true`. To release it or roll back, post to
`/films/{id}/versions/{versionId}/publish` using the version's numeric **id**. Existing links
switch to that cut. Explicit changes to visibility or film metadata via `PATCH` take effect immediately.

For a [publication review](publishing.md#review-a-replacement-or-rollback), fetch the impact
of the numeric version ID. Compare `live` (possibly null) and `candidate`. The response includes
`video_available`, `visibility`, `languages`, `lost_languages`, `added_languages`, `dubbed`,
`lost_dubs`, `missing_dubs`, `open_threads`,
`docs_sections`, `path_count` and up to eight affected live `paths` with lesson numbers.
Studio sends the returned `review` ID on publication. A changed report yields HTTP 409
with `review_changed`. Fetch a fresh report and review it again. A missing candidate video or released dub
on an otherwise matching review yields HTTP 400 with `video_missing`. Omitting `review`
preserves the original publication behavior for existing integrations.

An action requires a label of 1–60 characters and an HTTPS URL of up to 500 characters without
credentials. It appears on the share page, at the end of embeds and in enabled end cards.
Set `cta` to `null` to remove it. An uploaded end card alone never enables a clickable link.

### Translations and guide downloads

Supply the numeric version ID from `GET /films/{id}/versions`. These routes require access to a
ready version in the workspace. Owners and editors can write. Viewers can read. Capture tokens
cannot use these routes.

| Route | Response or request |
| --- | --- |
| `GET /versions/{id}/languages` | Supported `languages` keyed by code, saved `tracks` with revision and status, and the step image count `images`. |
| `GET /versions/{id}/languages/{code}` | `version, number, film, code, revision, published, changed, source, draft, suggestions, seconds, voices, dub, published_dub, published_lines`. A new language starts at revision 0. |
| `POST /versions/{id}/languages/{code}` | Send the current `revision`, an `action` and, for save, dub or publish, a complete replacement `content` object. Returns the updated track. |
| `GET /versions/{id}/languages/{code}/{dubId}.mp4` | Preview the ready draft or released MP4. Add `?released=1` to require the currently released ID or `?download=1` for an attachment. Supports byte ranges. |
| `GET /versions/{id}/guide.zip` | Download a [portable guide](publishing.md#take-a-copy-with-you) for this cut. Add `?lang=es` for its published Spanish text. |

For example, given a version with step `b1` and a chapter on that step, send this body to
`POST /versions/12/languages/es` to create a draft.

```json
{
  "revision": 0,
  "action": "save",
  "content": {
    "title": "Envía tu primera factura",
    "lines": {"b1": "Crea una factura para Northwind."},
    "chapters": {"b1": "Facturas"}
  }
}
```

Preserve every key from `source.lines` and `source.chapters`. Use at most 200 characters for
each title or chapter and 800 for a line. A save accepts incomplete text and clears any omitted
fields. To publish, send `action` set to `publish`, the new revision and the full translation.
Use `revert` to replace a draft with its published text or `unpublish` to withdraw the track
while keeping the draft. Both take only an action and revision. A stale revision returns HTTP
409 with code `translation_changed`. Fetch the current track and merge before trying again.

#### Review and release a voice

1. Read the language. `seconds` maps step IDs to shot durations. `voices` maps installed IDs to
   labels. With an empty map, use text only. A complete draft can request a private dub by
   sending the same body as above with `"action": "dub"` and a top-level `"voice": "espeak:es"`
   or another listed ID. This saves a revision. The job cannot publish.
2. Read the language again while `dub.status` is `queued` or `rendering`. `dub.done` counts
   measured steps. Use `cancelDub` with the current revision to abandon a stuck job.
   A worker failure produces `failed` and `dub.error`. A timing failure produces `overflow`.
   Inspect `dub.steps[stepId]` for speech `seconds`, shot `window` and `speed`. A null speed
   means the step needs rewriting. Worker progress leaves the revision unchanged.
3. For `ready`, preview the MP4 using `dub.id`. To release it, submit `action` set to `publish`,
   the current revision, the matching content and `dubId` set to that ID. Publishing text alone
   never promotes a private voice. Existing released narration survives unchanged lines.
   Send `removeDub: true` to explicitly revert to original audio on publication.
   `published_dub` is the released ID or an empty string. `published_lines` contains only the
   script lines for that released voice, or null. Editing spoken text invalidates its draft preview.
4. Share the film or embed URL with `?lang=es`. An optional `&audio=original` keeps the original
   soundtrack. Direct dubbed MP4 URLs require the current cut, release ID and film access.
   Old URLs stop working after withdrawal or replacement.

### Interpret statistics

`comparison` contains up to eight recent versions with plays. Each row has `version_id, number,
plays, finishes, clicks`. These are observed counts across potentially different audiences.
No traffic is assigned to a test group.

`published` is null until a cut is live. It contains `id, number, views, plays, completes, actions, guides, tours, toursFinished`
and ordered `beats` with `id, start, text, reached`. A page load counts once per event type
and once per reached step. A seek or a timed link may skip steps, and reaching the end does
not establish that someone watched every second. Completion rate is completes divided by plays,
or null before the first play. Embed totals and top referring hosts count page views only.
Guide visits increment `guides` separately. Online tour visits count in `views` and `tours`.
The last screen increments `toursFinished` at most once per tour page. Offline guides and tours
send no events. Older events without a version contribute to lifetime counts. These are player signals, subject
to repeat loads, bots and blocked requests. They cannot establish unique viewers or purchases.

## Learning paths

Use a session or personal token. Viewers can read. Owners and editors can write. Capture
tokens and GitHub Action keys cannot access these endpoints.

| Method and path | Behaviour |
| --- | --- |
| `GET /films?shareable=1&brand=1&page=1` | Eligible public or unlisted films with a ready published version. Combine with `search` and `limit`. |
| `GET /paths?brand=1&page=1&search=setup` | Returns `items`, `total`, `page` and `limit`. Searches draft titles. Each page holds up to 12 paths. |
| `POST /paths` | Create a workspace draft with `brand`, `title` (1–120 characters), optional `description` (up to 600), optional `task` notes and `films` (1–24 distinct film IDs in order). Returns 201 and revision 1. |
| `GET /paths/{id}` | Returns draft title, description, ordered film summaries, `revision`, live snapshot in `published` or null, `changed`, hidden live lesson count in `hidden`, `url`, `embed_html`, lifetime path event counts in `stats` and current lesson counts in `activity` (ordered `id, title, version, stats`). |
| `POST /paths/{id}` | Pass `revision` and `action`. Send complete content for `save` or `publish`. Use `revert` to copy the live snapshot to the draft or `withdraw` to disable the shared link while keeping the draft. |
| `GET /paths/{id}/check?lang=es` | Live readiness report. Add `draft=1` to check the saved draft. Omit `lang` to skip translation checks. Returns `ready`, revision and ordered `lessons` with issues. |
| `GET /paths/{id}/course.zip?release={release}&lang=es` | [Download a course](courses.md) as `application/zip`. Owners and editors only. Pass the live check's release ID and the same language, omitting `lang` for the original. |
| `DELETE /paths/{id}` | JSON body with `revision`. Removes the path and detaches its events. Individual films and their stats remain. |

Writes increment the revision. A conflicting write returns 409 with `path_changed`.
The optional `task` object accepts strings up to 600 characters each in `prerequisites`,
`inputs`, `decisions`, `side_effects` and `success`. Supplying the object replaces all
notes. Omit it to preserve the draft or send `{}` to clear it. To publish a path with
notes, include `reviewed_cuts` with the integer `cut` values from the selected film
summaries in order. A missing or mismatched list returns 409 with `cuts_changed`.
Check `task_needs_review` on the path after replacing a film.

Supplying an ineligible film returns 400 with `film_unavailable`. Readiness issues include
`unavailable`, `video_missing`, `storage_unavailable`, `stale` and `translation_missing`.
An unpublished path fails the live check with `unpublished`. A failed readiness check
returns HTTP 200 with `ready` set to false.

A ready live check includes a 64-character `release` ID, `video_bytes` and `export_limit`.
The final ZIP size includes additional assets. The export can return HTTP 409
(`release_changed`), 413 (`course_too_large`), 429 (six attempts per minute per user) or
503 (`course_unavailable`). Request a fresh check before retrying a release conflict.

### Published path guides

Use `GET /learn/{id}/guide.md` for Markdown or `GET /learn/{id}/guide.json` for JSON
at the server root. The unlisted link grants read access to published material. Both
routes accept the following filters.

| Query parameter | Result |
| --- | --- |
| `lang=es` | Select released Spanish text where available. Each untranslated lesson uses the original text and sets `fallback` to true. |
| `outline=1` | Omit step details. Use the returned lesson slugs to narrow a later request. |
| `film={slug}` | Select one visible lesson. The path introduction and any approved task notes still apply to the whole path. |
| `q=payment+link` | Case-insensitive substring search, up to 120 characters. Returns matching chapters and steps. If only a title matches, returns the whole lesson. |

JSON schema 1 includes `title`, `description`, `url`, requested `language`, available
`languages`, `task`, `task_needs_review`, `incomplete`, `outline`, `filtered`, `content_id`
and ordered `lessons`. Each lesson has its current `cut`, `slug`, language, `stale` flag,
guide link and optional tour link. Step IDs are scoped to the cut. Steps include their
original number, chapter, text, start and end in seconds, a timed URL and an optional
`image_url`. Timestamps can move on a replacement cut. Compare `content_id` across reads
of the same language to detect changes to the full visible guide, independent of filters.
This identifier is separate from the offline course release.

An unsupported language or overlong search returns 400. A missing, withdrawn or empty
path or a missing lesson slug returns 404. No search matches returns an empty lesson list.
If any lesson is unavailable, `incomplete` is true. Task notes are withheld when the
visible cuts differ from those reviewed at publication. No request creates a view event.

## Comments and the booth

| Endpoint | |
|---|---|
| `GET /films/{id}/comments` | `?agent=1&include_resolved=1` → `{comments, agentWatching, agent}`. `agent=1` lists the ones sent to the agent. |
| `POST /films/{id}/comments` | `{body, t, version?, x?, y?, send_to_agent?}` pins the line at `t` seconds. Supply the numeric id of a ready version of this film. Defaults to the live cut or, if unpublished, the latest cut. Requires a session or personal token. |
| `POST /films/{id}/comments/{commentId}` | Reply: `{body, resolve?, agent?}`. |
| `PATCH /films/{id}/comments/{commentId}` | `{resolved?, sent_to_agent?}`. |
| `GET /films/{id}/comments/watch` | Long poll up to 25 s: `?cursor=&waitSeconds=&agent=` → `{comments, cursor}`. Marks the agent as watching. |
| `POST /films/{id}/booth` | Multipart `{beat_id, media (audio/* or video/*, ≤ 60 MB), camera?}`: your own take of a line. Session or personal token only. |
| `DELETE /films/{id}/booth` | `{beat_id}`: back to the narrator for that line. |

## Prompts, agent status and runners

| Endpoint | |
|---|---|
| `GET /record/direction` | Available `profiles` with label, story and style, `hooks` with guidance, `formats` and target lengths in `targets`. |
| `POST /record/prompt` | `{mode?: "film" or "docs" or "missing", brand?, film?, featureIds?, docsSectionIds?, instructions?, ownLogin?, brief?}` → `{prompt, requestId, token, install}`. The prompt carries a capture token unless `ownLogin`. |
| `GET /record/requests` | The latest Record requests and what their agents said. |
| `GET /agent/context` | `?brandId=&repoRemote=`: the brand, its look, counts and upload limits. |
| `POST /agent/status` | `{state: "continuing" or "waiting" or "blocked", reason?, note?, requestId?, agent?, check?}`. `reason`: `needs_ok_on_check`, `question`, `cant_start_app`, `missing_tool`, `not_product_repo`, `needs_login_or_data`, `needs_restart`, `server_refused`, `nothing_to_show`, `other`. |
| `GET, POST /runners` | Runners. `POST {name, agents, repos, remotes}` registers (or updates) one, with your own login (owner or editor). |
| `PATCH, DELETE /runners/{id}` | `{enabled}`; remove. |
| `POST /runners/{id}/heartbeat` | `{agents?, repos?, remotes?, busy?}` → `{job, token}`: the next job with its unattended prompt and capture token, or `{job: null}`. |
| `GET, POST /runner-jobs` | `?status=`. `POST {featureIds?, docsSectionIds?, film?, brand?, runner?, agent?, repo?, instructions?}` queues a job. |
| `GET, PATCH, POST /runner-jobs/{id}` | `GET`: status and the full log. `PATCH` (the runner): `{logAppend?, step?, status?: "succeeded" or "failed", error?}`. `POST`: stop. |

A job's `status` is `queued`, `running`, `succeeded`, `skipped` (nothing a user can see, or the
film is still accurate), `failed` or `cancelled`.

All fields of `brief` are optional. Use the keys from `record/direction` for `profile`, `hook` and
`format`, an integer from `targets` for `seconds` and up to 120 printable characters each for
`audience` and `outcome`. The selected profile and format travel with the request into its
first cut. The other fields guide scriptwriting. For example, a request body can be

```json
{"mode":"film","brief":{"profile":"launch","hook":"question","seconds":30,"format":"9:16","audience":"Freelancers","outcome":"Send a payment link"}}
```

## GitHub

| Endpoint | |
|---|---|
| `GET, POST /ci/keys` | GitHub Action keys. `POST {brand?, name?}` → the key once (`token`). |
| `POST /ci/pull-request` | With a GitHub Action key: `{number, repo, title?, url?, mergeCommit?, body?, author?, runner?, agent?}` → `{job, status, created, runner, jobUrl, statusUrl}`. One film per pull request: asking again returns the same job (200). |
| `GET /ci/jobs/{id}` | `{job, status, step, error, film, shareUrl, studioUrl}`. |
| `POST /integrations/github/{brandId}` | The GitHub webhook (`push`, `pull_request`, `ping`), verified with `X-Hub-Signature-256` and the brand's secret. A push flags films whose `watch_paths` it touched; a merged pull request becomes a feature, and a runner job when the brand has `pr_films` on. |

## Posts

| Endpoint | |
|---|---|
| `GET /posts/postable` | Finished films with their lines, share links and existing posts. |
| `GET /posts` | Every post. |
| `POST /posts` | `{posts: [{film, platform: "x" or "linkedin" or "bluesky" or "mastodon", text, scheduled_at?, account?}], schedule?, agent?}`. All or nothing. Capture tokens save drafts only. |
| `PATCH, DELETE /posts/{id}` | `{text?, platform?, scheduled_at?, status?: "draft" or "scheduled"}`. Scheduled posts go to the brand's post webhook when their time comes. |

## Public pages and embeds

These live at the site root, not under `/api/v1/`, and need no account unless the film is private.

| Path | |
|---|---|
| `/learn/{id}` · `/learn/{id}/embed` | Unlisted learning path and embed. Choose a lesson with `?film={slug}`. Supports `lang`, `t` and `tour=1`. Withdrawing the path or hiding all lessons returns 404. |
| `/learn/{id}/guide.md` · `/learn/{id}/guide.json` | [Published path guides](#published-path-guides) with optional task notes and timed step links. |
| `/example/tour.html` · `/example/index.html` · `/example/acme-guide.zip` | Bundled Acme tour, illustrated guide and portable example. |
| `/f/{slug}` | The share page. `?t=<seconds>` or `?s=<docs section id>` starts at a moment. |
| `/embed/{slug}` | The embeddable player (may be framed anywhere). Same `?t=` and `?s=`. Private films never play in embeds. |
| `/f/{slug}/guide` | Printable step guide with timed links. Append `?lang=es` to a guide, share or embed URL to choose a published language. |
| `/f/{slug}?tour=1` · `/embed/{slug}?tour=1` | Interactive tour of the live cut, falling back to video if unavailable. Supports `&lang=es`. |
| `/f/{slug}/captions.srt` | Download SubRip captions. SRT, VTT captions and transcript accept `?lang=es` and return 404 if that translation is unavailable. |
| `/f/{slug}/social.vtt`, `social.srt` | Subtitles clipped and rebased to the live social video. Accepts `?lang=es` for released text. Returns 404 for versions without clip timing. |
| `/f/{slug}/film.mp4` (`?download=1`), `poster.jpg`, `captions.vtt`, `chapters.vtt`, `social.mp4`, `preview.gif` | The published version's files, with HTTP range support. |
| `/f/{slug}/transcript.txt` | Timed plain text from the published captions, falling back to narration when a caption is empty. Follows the film's visibility. |
| `POST /f/{slug}/event` | The player sends `k` (play, complete, action, tour_end or reach), `page` (the per-load key) and `beat` for reach. Repeated reports with the same key and stale cut reports are ignored. Legacy play and complete reports without a key count only toward lifetime totals. |
| `/oembed?url=` (also `/api/oembed`) | oEmbed for a share or embed link: `maxwidth`, `maxheight`. |
| `/unfurl?url=` | For apps that turn pasted links into players: `{playable, title, brand, mp4, poster, captions, embed, duration, aspectRatio}`. |
| `/embed.js` · `/embed/placements?key=&url=` | The docs script: `<script async src="…/embed.js" data-key="<brand embed_key>">` places each docs film under its heading on the live site. |
| `/media/{path}` | Raw takes, renders and booth recordings, for signed-in members of the film's workspace. |
| `/skill.md`, `/llms.txt`, `/install.sh`, `/dist/{wheel}` | What coding agents read and install. |
