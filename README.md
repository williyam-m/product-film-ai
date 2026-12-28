# product-film-ai

**Record product walkthroughs with your coding agent and keep them current as you ship.**
Capture a browser, Electron app or terminal on your own machine. Turn one recording into a
narrated video, an illustrated guide and, for supported apps, a clickable tour. Translate the
walkthrough with your team, dub it with local voices and group films into searchable learning paths.
Check for stale lessons and translation gaps before sharing. Links follow each published cut.
The open-source server renders the video. The script comes from the model you already use
in Claude Code, GitHub Copilot, Cursor or Codex.

[![The film library, Studio editor and interactive tour in product-film-ai](docs/film/preview.gif)](docs/film/product-film-ai.mp4?raw=true)

**[Watch the 54-second walkthrough with sound](docs/film/product-film-ai.mp4?raw=true)** ·
[Captions](docs/film/captions.vtt) · [Chapters](docs/film/chapters.vtt) ·
[How we recorded it](docs/film/README.md)

See how to brief an agent, edit a line in Studio and preview a vertical clip. To try the
same controls yourself, [download the product tour and guide](docs/film/product-film-ai-guide.zip?raw=true),
unzip the archive and open `tour.html`.

```text
You:    /mcp__product-film-ai__record_film  the invoice reminders we just shipped
Agent:  film_check → demo instance on :5200 → film_start → film_beat → film_review → film_upload
        Your film is ready at https://films.example.com/f/k3v9q2xd
```

**Watch one recording in two formats.** The Acme Invoices [1080p launch film](docs/film/acme-launch.mp4?raw=true)
opens with the result. Its [vertical clip](docs/film/acme-vertical.mp4?raw=true) pairs the workflow
with close-ups and captions for phones. [Direct a film in Studio](docs/creative-direction.md).

**Try a tour offline.** [Download the Acme Invoices example](docs/film/acme-guide.zip?raw=true),
unzip it and open `tour.html`. Select the highlighted controls to send a sample invoice.
Open `index.html` for the printable guide. Both work without an account or a running server.

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Setup guide, start to finish](#setup-guide-start-to-finish)
  - [1. Requirements](#1-requirements)
  - [2. Start the server](#2-start-the-server)
  - [3. Install the `pfa` CLI and MCP server](#3-install-the-pfa-cli-and-mcp-server)
  - [4. Connect your coding agent](#4-connect-your-coding-agent)
  - [5. Check the setup](#5-check-the-setup)
- [Record your first film](#record-your-first-film)
- [Demo walkthroughs](#demo-walkthroughs)
- [Features](#features)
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
4. **The server finishes it.** It renders the narration, camera moves, cursor and brand styling,
   then generates captions, chapters and a social clip. Local mode renders on your machine.
   Team deployments can distribute the work across Temporal workers. Review the draft in Studio,
   leave comments at specific moments and publish a link or embed the result in your docs.

## Quick start

Local mode runs on this machine with no sign-in. Keep the server on loopback. Anyone who can
reach this port can act as the owner. Automatic narration can use the online Edge service,
and custom fonts can be downloaded from Google Fonts. For a local voice and bundled fonts,
prefix the server command with `PFA_TTS=say PFA_BRAND_FONTS=false` on macOS or use
`PFA_TTS=espeak PFA_BRAND_FONTS=false` with espeak-ng installed. Your coding agent, docs
sources and integrations have their own network requirements.

```bash
git clone https://github.com/williyam-m/product-film-ai.git
cd product-film-ai
scripts/local.sh                                   # terminal 1: server + web app on :8010
```

```bash
source .venv/bin/activate                          # terminal 2: the `pfa` CLI local.sh installed
pfa install-browser
pfa install --client claude                        # or vscode, cursor, codex (repeat --client for several)
```

Reload your agent's MCP servers and ask it: *"Use product-film-ai to record a film of the feature
I just built."* The [setup guide](#setup-guide-start-to-finish) below walks through every step and
every agent, and the [demo walkthroughs](#demo-walkthroughs) show how to film a whole product or a
single feature.

## Setup guide, start to finish

### 1. Requirements

| Need                    | Why                                          | Install                                                                  |
| ----------------------- | -------------------------------------------- | ------------------------------------------------------------------------ |
| Python 3.11+            | Server and the `pfa` CLI                   | `brew install python@3.12` / your package manager                      |
| ffmpeg                  | Recording and rendering                      | `brew install ffmpeg` / `apt install ffmpeg`                         |
| Node 22.12+                | Builds the web app once (and Electron demos) | `brew install node`                                                    |
| A coding agent          | Writes the script and drives the app         | Claude Code, GitHub Copilot in VS Code, Cursor, Codex or the Copilot CLI |
| Optional: `espeak-ng` | Offline narrator fallback                    | `brew install espeak-ng`                                               |

### 2. Start the server

```bash
git clone https://github.com/williyam-m/product-film-ai.git
cd product-film-ai
scripts/local.sh
```

On the first run it creates `.venv`, installs the server and the agent package, builds the web
app, and then serves the web app and API at [http://localhost:8010](http://localhost:8010) in one
process (SQLite, inline renders, no Docker, Redis or Temporal). Data lives in `server/var`. Leave
this terminal open.

Choose **Open your films** on the home page or go straight to the [film library](http://localhost:8010/films).
Local navigation uses the computer name. Set a nickname for this browser under **Settings → Display name**.
Use **Brand & look** for the product name, colours and film defaults. Select a colour swatch to
open the spectrum, enter a hex value or sample the screen in browsers with an eyedropper.

- Another port: `PFA_PORT=8099 scripts/local.sh`, then `export PFA_API_URL=http://localhost:8099`
  wherever you run `pfa`.
- A team server with Postgres, Temporal, Celery, RabbitMQ and Redis: see
  [docs/self-hosting.md](docs/self-hosting.md). Everything below works the same way against it;
  pass `--api-url https://films.example.com` to `pfa install` and sign in with `pfa login`.

### 3. Install the `pfa` CLI and MCP server

Pick **one** of these, on the machine where you build your product.

**A. Same machine as the checkout (simplest).** `scripts/local.sh` already installed `pfa` into
`.venv`:

```bash
source /path/to/product-film-ai/.venv/bin/activate
pfa install-browser          # Chromium for the web recorder
```

**B. The installer served by your server** (pipx or `~/.pfa/venv`, works on any machine that can
reach the server):

```bash
curl -fsSL http://localhost:8010/install.sh | bash
```

It installs `pfa`, Chromium, and runs `pfa install` for every agent it finds. Skip to step 5.

**C. Editable install into a venv of your own:**

```bash
python3 -m venv ~/.pfa/venv && source ~/.pfa/venv/bin/activate
pip install -e "/path/to/product-film-ai/agent[agent]"
pfa install-browser
```

### 4. Connect your coding agent

`pfa install` saves the server address in `~/.pfa` and adds a stdio MCP server named
`product-film-ai` (it runs `python -m pfa serve`) to your agents. With no `--client`, it sets up
every agent it detects. With `--client`, it sets up only the ones you name:

```bash
pfa install                                    # every agent found on this machine
pfa install --client claude                    # Claude Code only
pfa install --client vscode --client cursor    # several at once
pfa install --client vscode --project .        # write .vscode/mcp.json and .cursor/mcp.json into this repo
pfa install --print                            # only print the config for any MCP client
pfa install --client none                      # save the server address, touch no agent config
pfa install --api-url https://films.example.com --client codex   # point at a team server
```

| Agent                     | Command                         | What it writes                                                                       | Slash command                                    |
| ------------------------- | ------------------------------- | ------------------------------------------------------------------------------------ | ------------------------------------------------ |
| Claude Code               | `pfa install --client claude` | `claude mcp add product-film-ai --scope user`                                      | `/mcp__product-film-ai__record_film`           |
| GitHub Copilot in VS Code | `pfa install --client vscode` | `mcp.json` in the VS Code user folder (or `.vscode/mcp.json` with `--project`) | `/mcp.product-film-ai.record_film`             |
| Cursor                    | `pfa install --client cursor` | `~/.cursor/mcp.json` (or `.cursor/mcp.json` with `--project`)                  | Plain words, or paste `pfa prompt record_film` |
| Codex                     | `pfa install --client codex`  | `[mcp_servers.product-film-ai]` in `~/.codex/config.toml`                        | Plain words                                      |
| GitHub Copilot CLI        | Nothing to install              | Uses the shell route (`pfa call`)                                                  | `pfa record --run copilot`                     |
| Any other MCP client      | `pfa install --print`         | Copy the printed stdio config                                                        | Depends on the client                            |
| Agents without MCP        | Nothing to install              | Uses the shell route (`pfa call`)                                                  | Paste the `pfa record` prompt                  |

#### Claude Code

```bash
pfa install --client claude
claude mcp list                     # product-film-ai should be listed
cd /path/to/your-product && claude
```

In the session, `/mcp` shows the server and its tools. Then type
`/mcp__product-film-ai__record_film` or ask in plain words. To start Claude Code with the prompt
already filled in: `pfa prompt record_film --feature "CSV export" --run claude`.

#### GitHub Copilot in VS Code

```bash
pfa install --client vscode                 # for you, in every workspace
pfa install --client vscode --project .     # or: for everyone who opens this repo
```

1. Reload VS Code (**Developer: Reload Window**), then run **MCP: List Servers** and start
   `product-film-ai` if it is not running.
2. Open Copilot Chat and switch to **Agent** mode. The tools picker shows the `film_*` tools.
3. Type `/mcp.product-film-ai.record_film` or ask in plain words.

#### Cursor

```bash
pfa install --client cursor                 # or add --project . for a repo-level config
```

1. Open **Cursor Settings → MCP** (Tools & Integrations) and check that `product-film-ai` is
   enabled and shows its tools.
2. Open the chat in **Agent** mode and ask in plain words, or paste a prompt:
   `pfa prompt record_film --feature "CSV export" --copy`.

#### Codex

```bash
pfa install --client codex
cd /path/to/your-product
codex "Use product-film-ai to record a narrated film of the CSV export."
```

Inside a Codex session, `/mcp` lists the server. For an unattended run:
`codex exec --full-auto "<prompt>"`.

#### GitHub Copilot CLI and agents without MCP

Any agent that can run shell commands uses the same tools through `pfa call`. The prompts that
`pfa record` and `pfa prompt` produce already explain that route, so the agent needs no setup:

```bash
pfa record --feature feat_123 --run copilot        # starts `copilot -p "<prompt>"`
pfa prompt record_film --feature "CSV export" --copy   # or paste it into any agent
```

To try the shell route by hand: `pfa tools`, then `pfa call film_check '{"kind": "web"}'`.

#### Any other MCP client

`pfa install --print` prints the stdio command and ready-made JSON and TOML snippets. Add a
server named `product-film-ai` that runs that command, then reload the client.

### 5. Check the setup

```bash
pfa doctor
```

Every required row should say `ok`: Python, ffmpeg, Chromium and the server (local mode needs no
token). If your agent does not show the tools, reload its MCP servers and compare its config
with `pfa install --print`. More fixes are in
[docs/coding-agents.md](docs/coding-agents.md#troubleshooting).

## Record your first film

Open your agent **in the product's own folder** and ask:

```text
Use product-film-ai to record a narrated film of the feature I just built.
```

Or use a slash command: `/mcp__product-film-ai__record_film` in Claude Code,
`/mcp.product-film-ai.record_film` in VS Code. Other prompts include `films_needed` (features
without a film and films that went out of date), `docs_films` (the films your docs need, with
the embeds put into the docs), `launch_posts`, `translate_film` and `learning_path`.
`pfa prompts` lists them all.

What happens next:

1. `film_check` runs the read-only safety check. The agent shows you the result and waits for
   your OK if anything needs it.
2. The agent starts a demo instance of your app on a free port with made-up data.
3. `film_start` and a few `film_beat` calls record the film, one narrated line at a time.
4. `film_review` scans for secrets and writes a local review page. Only a clean take gets the
   confirmation code `film_upload` needs.
5. The film appears on the **Films** page at [http://localhost:8010/films](http://localhost:8010/films) a
   minute or two after the upload. `pfa activity` shows what each agent is doing meanwhile.

## Demo walkthroughs

### Demo the whole product (a product tour)

The repo ships **Acme Invoices** (`examples/acme-invoices`), a small web app with an in-memory
API, so you can try the whole flow before pointing it at your own product.

```bash
# terminal 3: the demo app
cd /path/to/product-film-ai
ACME_DEMO_PASSWORD=pick-one python3 examples/acme-invoices/serve.py --port 5199
```

Then export the same password in the shell you start your agent from (`export ACME_DEMO_PASSWORD=pick-one`), open the agent in the product-film-ai folder and ask:

```text
Use product-film-ai to record a 60-second product tour of Acme Invoices
(examples/acme-invoices, running on http://localhost:5199). Sign in off camera with the
Password field and $env:ACME_DEMO_PASSWORD. Show the invoice list, create an invoice for
Northwind Traders, send it, and end on the payment link. Show app.acme.test in the address bar.
```

For **your own product**, describe the tour in the same way: which flows, in what order, what to
end on, and how to start the app (or let the agent read the README). The agent saves how it
started the app with `film_app_note_save`, so the next film starts the same way.

### Demo a single feature

Register the feature once, then record it from any agent:

```bash
cd /path/to/your-product
pfa features add "Create an invoice" --routes /invoices/new   # prints feat_…
pfa record --feature feat_123 --run claude    # or --run codex / --run copilot
pfa record --feature feat_123 --copy          # or copy the prompt and paste it into VS Code or Cursor
```

Or skip the registration and ask in chat:

```text
Record a film of the new CSV export, 30 seconds, ending on the downloaded file.
```

To film every feature that has no film yet: `pfa record --missing --run claude`, or the
`films_needed` slash command.

### Demo a desktop app or a terminal tool

```bash
cd examples/acme-desktop && npm install       # the Electron example, Acme Tasks
```

```text
Use product-film-ai to record a desktop film of Acme Tasks (Electron app in examples/acme-desktop):
add a task to Today and mark it done.
```

```text
Use product-film-ai to record a terminal film: run `pfa films` and `pfa features` in this repo
and explain what each shows.
```

### Before and after a change

```text
Use product-film-ai to record a before-and-after film of the new checkout: the old flow on main,
then the new one on this branch.
```

The agent films the other branch in a throwaway worktree (`film_worktree`).

### Docs films and launch posts

```bash
pfa docs                       # connected docs, sections that need a film
pfa record --docs --run claude # record every docs film the docs need
pfa docs embeds --format mdx   # the embed to paste under each heading
```

Or use the `docs_films` and `launch_posts` slash commands. Posts land as drafts on the launch
planner (`pfa posts`).

### Hands-free: runners and pull requests

```bash
cd /path/to/your-product && pfa runner            # records queued jobs with the local agent
pfa jobs record --feature feat_123 --follow       # from anywhere: ask a runner for a film
```

Films of merged pull requests come from the [GitHub Action](github-action/README.md). See
[docs/coding-agents.md](docs/coding-agents.md#runners-films-with-nobody-at-the-keyboard).

### After the film

```bash
pfa films                                         # every film
pfa films show <film>                             # the studio view
pfa films edit <film> --say b2="A sharper line." --watch   # rewrite a line, re-render
pfa films share <film> --copy                     # share link, embed and Markdown
pfa films download <film> --to ~/Desktop/demo     # MP4 (--what for clip, GIF, poster, captions)
pfa films download <film> --what guide --to out/  # offline guide, tour, transcript and subtitles
pfa comments add <film> "Zoom in on the total" --at 0:12   # sent to the agent for a new take
```

Everything here is also in the web app at [http://localhost:8010](http://localhost:8010). Every
command is listed in [docs/terminal.md](docs/terminal.md).

## Features

**Recording, by the coding agent you already use**

- Web apps in headless Chromium, Electron desktop apps (with the repo's own Electron and a
  throwaway profile, or attached to an app you started) and terminal tools in a real shell.
- The agent writes the script and the steps (click, type, select, press, drag, upload, scroll…);
  `film_view` looks around off camera, `film_fill` swaps real-looking data for demo data,
  `film_worktree` films another branch for before-and-after films.
- 39 MCP tools and 6 MCP prompts, plus a shell route (`pfa tools`, `pfa call`) with the same
  tools for agents that have a shell but no MCP. The server makes no model calls and needs no
  model API keys: every word comes from your agent.
- The whole web app works from the terminal too: `pfa films`, `pfa films edit`, `pfa docs`,
  `pfa posts`, `pfa jobs`, `pfa brand`, `pfa team` and more, in the web app's colours, with
  `--json` for scripts ([docs/terminal.md](docs/terminal.md)).

**Finishing**

- Neural narrator voices (Microsoft Edge voices, with `espeak-ng` as a fallback), WebVTT
  captions and chapters, and optional permanent captions below the recording.
- Smooth cursor, clicks, auto zoom and pan, highlights, callouts, key caps, chapters, title and
  end cards, a browser or window frame, generated music beds with ducking, click and key sounds,
  720p or 1080p.
- Your brand's look, learned automatically: while the agent records, `pfa` reads the colours, fonts and
  button corner radius your app actually renders, and the server sets the title card, captions, callouts
  and end card in them (fonts fetched from Google Fonts). Your website fills in anything the app did not
  show. A colour or font you set on the Brand page or with `pfa brand set colors.primary=#… fonts.heading=…`
  always wins; `pfa brand set unlock=colors.primary` hands it back to what was learned.
- The booth: read the lines yourself off a teleprompter, with your camera in the corner if you
  like. Your voice replaces the narrator line by line.
- Choose an audience, outcome, target length and one of 16 hooks in the recording brief.
  Use Launch, Tutorial or Showcase to set the first cut's direction.
- Each film comes with an MP4, a poster, a preview GIF and a 4:5, 9:16 or 1:1 social clip
  of up to 30 seconds. Download clip-specific VTT or SRT subtitles, including published translations.

**The studio and the team**

| Review a new cut while the old one stays live | Follow a walkthrough one step at a time |
| --- | --- |
| [![Studio with a draft, live version, editing panel and timeline](docs/screens/studio.jpg)](docs/screens/studio.jpg) | [![Viewer with a synchronized transcript and step controls](docs/screens/walkthrough.jpg)](docs/screens/walkthrough.jpg) |

- Search the library by title or a phrase in the published script, captions or chapter names.
  Filter by recording type, drafts awaiting review, stale films or failed renders.
- [Direct](docs/creative-direction.md) the opening, payoff, pace, caption style and shot highlights.
  Check the storyboard for long holds and dense captions before rendering. Preview the actual
  social clip, then compare playback counts across releases in Stats.
- Rewrite a line, caption or chapter, cut steps and adjust the voice, music or frame. Enable
  **Show callouts, chapter names and shortcut keys** in **Direct** to edit callouts in **Script**.
  Undo and redo in Studio. Unrendered script and style edits survive reloads in the same tab.
- **Render draft** keeps the live film in place. Review the new cut in **Versions**, compare changes,
  jump to the exact version a teammate commented on, then **Publish**. Publish a previous cut to roll back.
  Agent uploads and the CLI keep their existing publishing defaults. Use `--draft` on CLI edits and renders.
- Send feedback on specific moments to a coding agent for a new take and a reply.
- Workspaces, owner, editor and viewer roles, invites, and tokens scoped to what they do.

**Sharing and docs**

| Click through the recorded app | Read the same workflow in Spanish |
| --- | --- |
| [![Interactive tour with the New invoice button highlighted](docs/screens/tour.jpg)](docs/screens/tour.jpg) | [![Spanish guide with a checklist and timed links](docs/screens/guide.jpg)](docs/screens/guide.jpg) |

- **Share** a screenshot tour of a browser or Electron workflow. Click the highlighted controls
  or use the arrow keys. Visitors can practice without access to your product.
- **Read guide** opens a checklist with step images and links back to the video. Print it or
  download the ZIP for offline HTML, Markdown, JPEGs, SRT, WebVTT and a timed transcript.
- **Languages** lets editors and their coding agents prepare translations in 42 languages and
  regional variants. [Dub a film with a local voice](docs/publishing.md#dub-a-film) where available.
  Check which lines fit, compare the audio at the same moment and release a translated MP4
  without re-encoding the picture. A draft stays private until an editor publishes it.
- Search a timed transcript, jump between steps, pause after each step, download the text
  or copy a link to the moment you need. Share privately within the workspace, by unlisted link
  or publicly. Public and unlisted films support embeds, oEmbed, unfurls and Markdown.
- Set an optional HTTPS action button in Studio. Check plays, completions and clicks in **Stats**.
  Select a step to watch it and see how many plays reached it. Counts are per page load.
- Docs films: connect a docs site (any static site; Mintlify, GitBook and Docusaurus are
  detected), and product-film-ai finds the sections that show something being done and plans one
  film per page. Embeds open at their section's line and survive re-records; snippets come in
  each platform's own form, or one `embed.js` script tag places every player under its heading.

**Learning paths**

| Check a release before sharing | Search lessons and try a workflow |
| --- | --- |
| [![Editor finding a missing Spanish translation](docs/screens/path-editor.jpg)](docs/screens/path-editor.jpg) | [![Interactive tour in a searchable learning path](docs/screens/learning-path.jpg)](docs/screens/learning-path.jpg) |

- Open **Learning paths → New path** to group published public or unlisted films. Save a
  workspace draft and publish it to one unlisted link or embed. Visitors can search across
  timed steps, try tours and resume locally. The path follows new cuts automatically.
- Choose [**Copy for AI**](docs/learning-paths.md#give-a-path-to-an-ai-assistant) to share
  published steps and timed links as Markdown or JSON. Add optional task notes for an
  assistant, or search a shared path with `film_read_path` or `pfa paths read`.
- Run `pfa paths check "$PATH_ID" --lang es --json` to flag missing videos, stale lessons and
  gaps in Spanish coverage. Ask your agent for a draft with
  `pfa prompt learning_path --arg goal="Teach a new customer to send invoices"`.
  [Create, check and share a path](docs/learning-paths.md).

- Choose **Download course ZIP** on a ready live path for an offline copy or a SCORM 1.2
  learning management system. Compare an existing course with the live lessons using
  `pfa paths check "$PATH_ID" --against course.zip`. [Export and update a course](docs/courses.md).
- [Review publication in Studio](docs/publishing.md#review-a-replacement-or-rollback) to see
  which paths will update, which translations will disappear and what the viewer button will do.

| Review a replacement before publishing | Take an interactive course offline |
| --- | --- |
| [![Studio showing a Spanish translation that will disappear](docs/screens/publication-review.jpg)](docs/screens/publication-review.jpg) | [![Practice inside an offline course](docs/screens/offline-course.jpg)](docs/screens/offline-course.jpg) |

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

| Guide | What it covers |
| --------------------------------------- | ----------------------------------------------------------------------------------------------- |
| [Learning paths](docs/learning-paths.md) | Ordered walkthroughs, sharing, release checks and viewer progress |
| [Direct a product film](docs/creative-direction.md) | Creative briefs, framing, trimming and social clips |
| [Publishing](docs/publishing.md) | Interactive tours, illustrated guides, translated subtitles, local dubbing and offline downloads |
| [Offline courses](docs/courses.md) | Export, SCORM completion and release checks |
| [Self-hosting](docs/self-hosting.md)     | Compose, domains and HTTPS, email, settings, backups, upgrades, scaling                         |
| [Coding agents](docs/coding-agents.md)   | Each agent's setup, slash commands, the recording flow, the shell route, runners                |
| [The terminal](docs/terminal.md)         | Every web app page and MCP tool as a `pfa` command, Super mode output, `--json` for scripts |
| [Architecture](docs/architecture.md)     | Components, the render pipeline, background jobs, data model                                    |
| [HTTP API](docs/api.md)                  | Authentication, tokens and roles, every endpoint, errors                                        |
| [Development](docs/development.md)       | Running the stack natively, tests, lint, end-to-end checks                                      |
| [The `pfa` agent](agent/README.md)     | The CLI and MCP server                                                                          |
| [GitHub Action](github-action/README.md) | A film of every merged pull request                                                             |
| [Security](SECURITY.md)                  | What leaves your machine, safeguards, reporting a vulnerability                                 |

Coding agents read [`/skill.md`](docs/agents/skill.md) and [`/llms.txt`](docs/agents/llms.txt)
from your server.

## Contributing

Bug reports, fixes and new recorders are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the
development setup, the checks a change must pass and how to propose larger changes.

## Security

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE). The interface uses Manrope, Chakra Petch and Inter.
The film renderer bundles Inter, Source Serif 4 and JetBrains Mono. All are under the
SIL Open Font License. See the [interface licences](web/public/fonts) and
[renderer licences](server/rendering_assets/fonts).
