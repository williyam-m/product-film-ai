# Development

How to run product-film-ai from a checkout, the checks every change passes, and the end-to-end
runs that exercise the whole flow with a real coding-agent session.

- [Requirements](#requirements)
- [Set up](#set-up)
- [Run the stack](#run-the-stack)
- [Tests and checks](#tests-and-checks)
- [End-to-end runs](#end-to-end-runs)
- [Repository layout](#repository-layout)
- [Conventions](#conventions)

## Requirements

- Python 3.11+ (3.13 is what CI and the Docker image use), Node 22.12+, ffmpeg.
- The [Temporal CLI](https://docs.temporal.io/cli) (`brew install temporal`) for the dev server.
- Docker, for Redis and RabbitMQ (or run your own on the ports in `.env.example`).
- Optional: `espeak-ng` (the offline narrator), Electron for desktop films (`npm install` in
  `examples/acme-desktop`).

## Set up

```bash
python3 -m venv .venv
.venv/bin/pip install -r server/requirements-dev.txt -e "./agent[agent,dev]"
.venv/bin/pfa install-browser          # Chromium for the web recorder
(cd web && npm ci)
cp .env.example .env                   # optional: scripts fall back to .env.example
```

The server imports the agent package (the take manifest schema and the secret scanner), which is
why both install into one environment.

## Run the stack

```bash
scripts/dev.sh
```

It starts Redis and RabbitMQ in Docker if they are not running, the Temporal dev server, then the
Django API on `127.0.0.1:8010`, the render worker, the Celery worker and beat, and the Vite dev
server on <http://localhost:5273>. Ctrl+C stops everything.

One process at a time, with the same settings: `scripts/run.sh api|worker|celery|beat`, and
`scripts/run.sh manage <command>` for any management command.

Create an account and a token:

```bash
scripts/run.sh manage bootstrap --email you@example.com
```

With `DJANGO_DEBUG=true`, the sign-in page shows the code too, so no mail server is needed.

Without Temporal, set `PFA_RENDER_BACKEND=inline` to render in a thread of the API process.
Without RabbitMQ, background tasks run in a thread of the process that queued them.

## Tests and checks

| | Command | Covers |
|---|---|---|
| Server | `cd server && pytest` | The API, roles and tokens, public pages, docs, posts, runners, the GitHub Action and webhook, settings, odd input, the render engine. `-m "not e2e"` skips the real ffmpeg renders, the Temporal workflow run and the wheel build. |
| Agent | `cd agent && pytest` | The manifest, the lint of lines, the secret scanner, the safety check, notes, config, the MCP server and the shell route, the API client and the runner, the terminal recorder. `-m "not e2e"` skips recording with Chromium and ffmpeg. |
| Web | `cd web && npm test` | The API client, session and workspace handling, library search, draft history, sign-in, settings and shared components. |
| Types | `cd web && npm run typecheck` | |
| Lint | `ruff check .` | Every Python package (config in `ruff.toml`). |
| Django | `cd server && python manage.py check && python manage.py makemigrations --check --dry-run` | With `--settings=pfa_server.test_settings` when no `.env` is set. |
| Build | `cd web && npm run build`, `docker compose build` | |

The server tests use `pfa_server.test_settings`: SQLite in a temporary folder, Celery tasks run
in-process, renders run synchronously with a silent narrator, and nothing reads your `.env`.

Production runs on PostgreSQL, which refuses input SQLite stores (a NUL character, a lone UTF-16
surrogate, a date before year 1, text longer than its column). CI runs the server suite on both;
to run it on PostgreSQL locally, point `PFA_TEST_DATABASE_URL` at a server (pytest creates and
drops its own `test_` database):

```bash
docker run -d --name pfa-pg -e POSTGRES_USER=pfa -e POSTGRES_PASSWORD=pfa -p 55432:5432 postgres:16-alpine
cd server && PFA_TEST_DATABASE_URL=postgres://pfa:pfa@127.0.0.1:55432/pfa pytest
```

## End-to-end runs

These drive the real stack the way a coding agent does. They need the stack running
(`scripts/dev.sh`) and the Acme Invoices example app:

```bash
ACME_DEMO_PASSWORD=pick-one python examples/acme-invoices/serve.py --port 5199 &
```

**An MCP session.** `scripts/e2e_mcp.py` starts `pfa serve` over stdio and calls the tools in the
order an agent would: guide, check, status, features, start, beats (including one refused because
it would type a secret on camera), a discarded beat, review, an upload with a wrong code
(refused), the real upload and render, finish, the app note, share, comments, changes, still
accurate, posts and whoami. It also saves a Spanish draft and checks that a stale edit is rejected.

```bash
PFA_HOME=$(mktemp -d) .venv/bin/pfa install --token pfa_... --api-url http://localhost:8010 --client none
PFA_HOME=<that folder> ACME_DEMO_PASSWORD=pick-one .venv/bin/python scripts/e2e_mcp.py
```

It ends with `E2E OK · film <id>`.

### Local capture through publication

Use a fresh local database, the Acme app on port 5199 and the installed Chromium browser.
The Studio check changes a film, publishes it, restores the previous version, trashes it and
restores it. It only accepts a local-mode server and a new Acme fixture. Use matching
`ACME_DEMO_PASSWORD` values in both terminals. Pick a free port for the product server.

```bash
# Terminal 1, after starting Acme as above
PFA_VAR_DIR="$(mktemp -d)" PFA_PORT=8015 PFA_BRAND_FONTS=false PFA_TTS=espeak scripts/local.sh
```

On macOS use `PFA_TTS=say`. On Linux install espeak-ng. The agent and the web app use the same origin.

```bash
# Terminal 2, from the checkout
export PFA_HOME="$(mktemp -d)" PFA_API_URL=http://localhost:8015 ACME_DEMO_PASSWORD=pick-one
.venv/bin/python scripts/e2e_mcp.py
.venv/bin/python scripts/e2e_guides.py "$(cat "$PFA_HOME/e2e-film")"
.venv/bin/python scripts/e2e_studio.py "$(cat "$PFA_HOME/e2e-film")"
```

Run the scripts in order. The guides check publishes the Spanish draft, switches languages during
playback, prints a PDF, opens the exported guide and tour from disk, tries the embedded tour and
checks withdrawal and republication. The Studio check then edits one step and verifies that the
other three translations can be reused.

The Studio check uses a simulated microphone and intercepts the example action destination. It exercises
script recovery, publication review and rollback, comment resolution, exports, timed playback,
the transcript, an embed, published step counts and narrow screens. Run it once per new fixture.
To test the distributed renderer, use the same three checks with a disposable local-mode Compose
stack and `PFA_API_URL` set to its public loopback origin. The authenticated deployment flow
below uses the MCP check alone.

### Learning path browser check

After the local Studio check, keep the same server and Acme app running. Create a second
recording in a new agent home and trim it to the last two steps. The recording fixture
discards b4, so the final step is b5. The script creates and deletes its own path.

```bash
FIRST=$(cat "$PFA_HOME/e2e-film")
export PFA_HOME="$(mktemp -d)"
.venv/bin/python scripts/e2e_mcp.py
SECOND=$(cat "$PFA_HOME/e2e-film")
.venv/bin/pfa films edit "$SECOND" --title "Find and share the payment link" --cut b1 --cut b2 --say b5="Choose Send invoice and share the payment link." --watch
.venv/bin/python scripts/e2e_paths.py "$FIRST" "$SECOND"
```

The check covers draft recovery, ordering, publication, release checks, embeds, timed search,
language fallback, AI task notes, guide links, clipboard actions, per-lesson activity and withdrawal. It also downloads a live course, checks
its release ID, disables networking and completes a video and practice tour from the ZIP.
The Python 3.13 CI job installs Chromium to exercise the recorder and player tests, including
blocked storage and progress after a replacement cut.

Run `cd server && pytest -q tests/test_courses.py tests/test_impact.py` for coverage of
archive contents, release conflicts, access controls and publishing. With Chromium and ffmpeg
installed, the suite also loads a translated offline course, checks captions and seeks, and
uses a simulated SCORM 1.2 host to exercise resume, completion, retry and read-only sessions.

**A runner.** `scripts/scripted_agent.py` stands in for a coding agent: it follows a runner's
prompt through the shell route (`pfa call`) with fixed steps. Queue a job on the Runners page, then:

```bash
pfa runner --once --agent-cmd ".venv/bin/python scripts/scripted_agent.py {prompt}"
```

**The Docker stack.** `docker compose up -d --build`, `bootstrap` inside the `server` container,
then the MCP session above against `http://localhost:8010`.

## Repository layout

```text
agent/            the pfa package: MCP server, recorders, safety, CLI, runner (+ tests)
server/           Django project: accounts, films, rendering, integrations, pfa_server (+ tests)
web/              React + TypeScript web app (Vite)
github-action/    the GitHub Action for films of merged pull requests
docs/             these docs; docs/agents/ is served as /skill.md and /llms.txt
examples/         Acme Invoices (web) and Acme Tasks (Electron), for films and end-to-end tests
scripts/          dev.sh, run.sh, install.sh (served as /install.sh), end-to-end scripts
compose.yaml      the self-hosted stack; Dockerfile builds its one image
```

## Conventions

- **Messages are for the reader who acts on them.** Tool answers and API errors say what happened
  and what to do next, in plain words: coding agents read them and decide.
- **Errors** are JSON with `detail` (or field names) and a stable `code` agents can branch on. Odd
  input is a 400, never a 500; `server/tests/test_api_inputs.py` sweeps every endpoint.
- **Security first.** Tokens are hashed at rest; capture tokens are refused everywhere a person
  should decide; secrets are scanned on both ends.
- **Tests come with fixes.** A bug fix adds a test that fails without it.
- Python: ruff (`ruff.toml`), 140 columns, typed where it helps. TypeScript: strict, 2-space indent
  (`.editorconfig`).
- Commits: one logical change each, a subject line in the imperative, and a body that says why.

## Verify local dubbing

Use two terminals with a disposable data directory and an unused port. This exercise
uploads the repository's Acme example, creates a film and a path and changes their
published translations. It refuses a nonempty film library. It requires Playwright,
FFmpeg and an installed Spanish voice in macOS or eSpeak NG. A silent original keeps
the fixture offline. The translated soundtrack still uses real local speech.

```bash
# Terminal 1
PFA_VAR_DIR="$(mktemp -d)" PFA_TTS=silent PFA_BRAND_FONTS=false PFA_PORT=8099 scripts/local.sh
```

```bash
# Terminal 2
.venv/bin/python scripts/e2e_dubs.py http://localhost:8099
```

The exercise checks an overlong line and its correction, private playback and byte ranges,
the master and dub stream hashes, publication, original audio with translated text, downloads,
embedded and offline playback, cancellation, withdrawal and an agent-prepared private draft.
Set `PFA_DUB_SCREENSHOTS` to an existing directory for desktop and narrow-screen screenshots.
