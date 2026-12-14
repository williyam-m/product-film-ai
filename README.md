# product-film-ai

**The open-source agentic OS for product and feature films.** Your coding agent records the app
you are building; product-film-ai narrates it, styles it in your brand and renders a film your
team can edit, share, embed in the docs and launch. It runs on your own server, and the film's
script comes from the model you already use in Claude Code, GitHub Copilot, Cursor or Codex.

```text
You:    /mcp__product-film-ai__record_film  the invoice reminders we just shipped
Agent:  film_check → demo instance on :5200 → film_start → 6 × film_beat → film_review → film_upload
        The film is ready (48s). Share link: https://films.example.com/f/k3v9q2xd
```

[![product-film-ai, a 48-second product film made with product-film-ai](docs/film/preview.gif)](docs/film/product-film-ai.mp4)

*product-film-ai's own product film (48s, [MP4 with sound](docs/film/product-film-ai.mp4),
[captions](docs/film/captions.vtt)). A coding agent recorded it with product-film-ai's tools and
the server voiced and rendered it. [How it was made](docs/film/README.md).*

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Connect your coding agent](#connect-your-coding-agent)
- [Record your first film](#record-your-first-film)
- [Features](#features)
- [product-film-ai and tday.com](#product-film-ai-and-tdaycom)
- [Architecture](#architecture)
- [Documentation](#documentation)
- [Contributing](#contributing) · [Security](#security) · [License](#license)

## How it works

1. **Ask for a film.** In plain words, with a slash command, or by pasting a prompt made in the
   web app. A runner machine or a merged pull request can ask too.
2. **Your coding agent records it on your machine.** It runs the safety check, starts a throwaway
   demo instance of the app, and drives it beat by beat with product-film-ai's MCP tools, writing
   every narrated line itself. Each beat answers with a picture of the screen.
3. **Nothing leaves without a review.** product-film-ai builds the take, scans every line and the
   text on screen for secrets, blocks outbound writes from the app, swaps your identity for a
   persona, and writes a local review page. Only a clean take gets the confirmation code that
   uploads it. Your source code never leaves the machine.
4. **The server finishes it.** It voices the lines, draws the cursor and camera, adds captions,
   title and end cards, music and your brand, and renders in parallel on Temporal workers. Your
   team edits the film in the studio, comments on moments (the agent answers with a new take),
   shares it, embeds it in the docs and plans the launch posts.

## Quick start

Self-host the whole stack with Docker Compose (Django, Temporal, Celery, RabbitMQ, Redis,
Postgres and the React web app):

```bash
git clone https://github.com/williyam-m/product-film-ai.git
cd product-film-ai
docker compose up -d
docker compose exec server python manage.py bootstrap --email you@company.com --superuser
```

`bootstrap` prints an API token for your coding agent and a one-time code to sign in at
<http://localhost:8010/login>. Putting it on a domain with HTTPS, email, backups, upgrades and
scaling are covered in [docs/self-hosting.md](docs/self-hosting.md).

## Connect your coding agent

On the machine where you build your product (Python 3.11+ and ffmpeg needed):

```bash
curl -fsSL http://localhost:8010/install.sh | PFA_TOKEN=pfa_... bash
```

It installs the `pfa` CLI and MCP server (the build that matches your server), Chromium for the
recorder, and adds the `product-film-ai` MCP server to every coding agent it finds: Claude Code,
GitHub Copilot in VS Code, Cursor and Codex. `pfa install --print` shows the setup for any other
MCP client, and `pfa doctor` checks the result.

No account yet? Your coding agent can sign you up itself. Tell it:

```text
Sign me up for product-film-ai. Follow http://localhost:8010/skill.md
```

It asks for your email; you approve with the link or the 6-digit code it sends. Details for each
agent, the slash commands and the shell route for agents without MCP are in
[docs/coding-agents.md](docs/coding-agents.md).

## Record your first film

Reload your agent's MCP servers, then ask:

```text
Use product-film-ai to record a narrated film of the feature I just built.
```

Or use a slash command: `/mcp__product-film-ai__record_film` in Claude Code,
`/mcp.product-film-ai.record_film` in VS Code. The other three are `films_needed` (features
without a film and films that went out of date), `docs_films` (the films your docs need, with
the embeds put into the docs) and `launch_posts`.

The agent shows you what the safety check found and waits for your OK if anything needs it.
The film appears on the Films page of the web app a minute or two after the upload.

## Features

**Recording, by the coding agent you already use**
- Web apps in headless Chromium, Electron desktop apps (with the repo's own Electron and a
  throwaway profile, or attached to an app you started) and terminal tools in a real shell.
- The agent writes the script and the steps (click, type, select, press, drag, upload, scroll…);
  `film_view` looks around off camera, `film_fill` swaps real-looking data for demo data,
  `film_worktree` films another branch for before-and-after films.
- 33 MCP tools and 4 MCP prompts, plus a shell route (`pfa tools`, `pfa call`) with the same
  tools for agents that have a shell but no MCP. The server makes no model calls and needs no
  model API keys: every word comes from your agent.
- The whole web app works from the terminal too: `pfa films`, `pfa films edit`, `pfa docs`,
  `pfa posts`, `pfa jobs`, `pfa brand`, `pfa team` and more, in the web app's colours, with
  `--json` for scripts ([docs/terminal.md](docs/terminal.md)).

**Finishing**
- Neural narrator voices (Microsoft Edge voices, with `espeak-ng` as a fallback), burned-in
  captions plus WebVTT captions and chapters.
- Smooth cursor, clicks, auto zoom and pan, highlights, callouts, key caps, chapters, title and
  end cards, a browser or window frame, generated music beds with ducking, click and key sounds,
  720p or 1080p.
- Your brand's logo, colours and fonts, read from its website.
- The booth: read the lines yourself off a teleprompter, with your camera in the corner if you
  like. Your voice replaces the narrator line by line.
- Every film comes with an MP4, a poster, a 4:5 social clip of up to 30 seconds and a preview GIF.

**The studio and the team**
- Rewrite any line, caption, callout or chapter, hide beats, change the voice, music or frame,
  and render a new cut (only the changed lines are voiced again). Every cut is a version you can
  publish.
- Comments pinned to a moment of the film. Send them to the coding agent: it records a new take
  and replies to each one.
- Workspaces, owner, editor and viewer roles, invites, and tokens scoped to what they do.

**Sharing and docs**
- Share pages, embeds, private, unlisted or public films, oEmbed and an `/unfurl` endpoint for
  apps that turn pasted links into players, Markdown for READMEs and pull requests, view, play
  and completion stats.
- Docs films: connect a docs site (any static site; Mintlify, GitBook and Docusaurus are
  detected), and product-film-ai finds the sections that show something being done and plans one
  film per page. Embeds open at their section's line and survive re-records; snippets come in
  each platform's own form, or one `embed.js` script tag places every player under its heading.

**Keeping films current**
- Films watch the code they show: a GitHub push to a watched path, or a docs section that
  changed (docs are read again every day), flags the film out of date. The agent checks the
  change with `film_changes` and either records a new take or marks the film still accurate.
- **Runners**: `pfa runner` on any machine with the repo records films with its own coding agent
  (Claude Code, Codex, the Copilot CLI or a command of your own), nobody at the keyboard. Jobs
  come from the web app, from agents, from out-of-date films (auto-refresh) and from merged pull
  requests through the [GitHub Action](github-action/README.md) or a webhook.

**Launching**
- Agents write launch posts for X, LinkedIn, Bluesky and Mastodon from what they know of the
  feature; your team edits and schedules them on the launch planner, and they go out through a
  webhook (Zapier, Make, n8n, Buffer) with the social clip. A Slack-compatible webhook announces
  every finished film.

**Safe by default**
- A read-only safety check before recording (repo, data, queues, server keys, ports, tools).
- An outbound guard that blocks the app's writes to anything off the machine while filming,
  persona swaps for your name, email, user and host name, secrets typed off camera from
  `$env:NAME`, and a secret scan of every line, step and the text on screen, on your machine and
  again on the server. See [SECURITY.md](SECURITY.md).

## product-film-ai and tday.com

product-film-ai is an open-source alternative to [tday.com](https://tday.com). The same idea
(paste one prompt, your coding agent records, the service finishes the film) with your own server
and the model you already pay for.

| tday.com | product-film-ai |
|---|---|
| One prompt in Claude Code, Cursor, Codex or any MCP client | The same, plus GitHub Copilot in VS Code set up by the installer, MCP slash commands, and a shell route for agents without MCP |
| Agent sign-up through `skill.md` | `/skill.md` sign-up with an emailed code or an Approve link, and `pfa login` device sign-in |
| Web apps, desktop apps, terminal | Web apps, Electron desktop apps, terminal tools |
| Narrated, captioned lines | Lines written by your agent, neural voices, burned-in and WebVTT captions |
| Zoom, cursor, callouts, your brand | Auto zoom, smooth cursor, clicks, highlights, callouts, key caps, chapters, cards, frames, brand read from your website |
| Say the lines yourself | The booth: teleprompter, your voice line by line, optional camera |
| Change anything after | The studio: lines, captions, callouts, chapters, hidden beats, look, versions |
| Docs embeds | Docs crawler, section-anchored embeds in each platform's form, `embed.js` auto-placement |
| Flags stale demos | Watched code paths, daily docs re-reads, `film_changes` / `film_still_accurate`, auto-refresh on runners |
| Release demos, demos from anywhere | Films of merged pull requests (GitHub Action or webhook), runners |
| Share links, private team demos, pasted-link players | Share pages, embeds, private, unlisted and public films, oEmbed, `/unfurl` |
| Secrets blocked, records on your machine | Safety check, outbound guard, persona swaps, secret scan on both ends, local review page and confirmation code |
| Hosted, priced by saved demos | Apache-2.0 and self-hosted, with no limit on films |
| | Comments the coding agent answers with a new take; launch posts written by the agent |
| iPhone and Android, a Mac screen recorder | Not yet. Contributions welcome |

## Architecture

```text
 your machine                                   your product-film-ai server
┌──────────────────────────────────┐           ┌──────────────────────────────────────────────┐
│ coding agent (Claude Code, …)    │           │ Django + DRF API, React web app, share pages │
│   │ MCP (stdio)                  │  take     │   │ start workflow        │ tasks             │
│ pfa: recorders, safety, review ──┼──────────▶│ Temporal ─▶ render workers   RabbitMQ ─▶ Celery │
│   │ drives and films             │  HTTPS    │ Postgres · Redis · media volume               │
│ demo instance of your app        │           └──────────────────────────────────────────────┘
└──────────────────────────────────┘
```

- **`agent/`** — the `pfa` package: the MCP server, the web, Electron and terminal recorders,
  the safety check, secret scan and review page, the CLI, the shell-route daemon and the runner.
  The server imports its take manifest schema and secret scanner, so both ends agree.
- **`server/`** — Django: `accounts` (people, workspaces, brands, tokens), `films` (films, takes,
  versions, comments, docs, runners, posts), `rendering` (the Temporal workflow and the render
  engine), `integrations` (Celery tasks, docs crawler, brand reader, GitHub webhook).
- **`web/`** — the React and TypeScript web app (Vite), served by Django in production.
- **`github-action/`** — the GitHub Action for films of merged pull requests.

Rendering is a Temporal workflow (prepare → voice → plan → render chunks in parallel → mix and
encode → publish), so more render workers render more films at once. Short jobs (reading a
brand's website, crawling docs, scheduled posts, webhooks, cleanups) run on Celery with RabbitMQ.
More in [docs/architecture.md](docs/architecture.md).

## Documentation

| | |
|---|---|
| [Self-hosting](docs/self-hosting.md) | Compose, domains and HTTPS, email, settings, backups, upgrades, scaling |
| [Coding agents](docs/coding-agents.md) | Each agent's setup, slash commands, the recording flow, the shell route, runners |
| [The terminal](docs/terminal.md) | Every web app page and MCP tool as a `pfa` command, Super mode output, `--json` for scripts |
| [Architecture](docs/architecture.md) | Components, the render pipeline, background jobs, data model |
| [HTTP API](docs/api.md) | Authentication, tokens and roles, every endpoint, errors |
| [Development](docs/development.md) | Running the stack natively, tests, lint, end-to-end checks |
| [The `pfa` agent](agent/README.md) | The CLI and MCP server |
| [GitHub Action](github-action/README.md) | A film of every merged pull request |
| [Security](SECURITY.md) | What leaves your machine, safeguards, reporting a vulnerability |

Coding agents read [`/skill.md`](docs/agents/skill.md) and [`/llms.txt`](docs/agents/llms.txt)
from your server.

## Contributing

Bug reports, fixes and new recorders are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the
development setup, the checks a change must pass and how to propose larger changes.

## Security

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE). The bundled fonts (Inter, Source Serif 4, JetBrains Mono) are
under the SIL Open Font License; their licences sit next to them.
