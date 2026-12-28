# pfa — the product-film-ai agent

The half of [product-film-ai](https://github.com/williyam-m/product-film-ai) that runs on
your machine: the MCP server your coding agent records films with, the web, Electron and terminal
recorders, the safety check, secret scan and local review page, and the `pfa` command line.

## Install

From your product-film-ai server, which hands out the build that matches it:

```bash
curl -fsSL http://localhost:8010/install.sh | bash
```

That installs this package with `pipx` (or into `~/.pfa/venv`), downloads Chromium for the web
recorder and runs `pfa install`, which saves the token and adds the `product-film-ai` MCP server
to the coding agents it finds. Your server's `/skill.md` prints the exact `pipx install` line for
installing by hand. From a checkout: `pipx install "./agent[agent]"`.

Needs Python 3.11+ and ffmpeg. Web films need Chromium (`pfa install-browser`); desktop films
need the app's own Electron (`npm install` in the app).

## Commands

| Command | |
|---|---|
| `pfa serve` | Run the MCP server on stdio (what coding agents launch). |
| `pfa install [--token T] [--api-url U] [--client …] [--project DIR] [--print]` | Connect to the server and add the MCP server to Claude Code, VS Code (GitHub Copilot), Cursor and Codex. Local mode needs no token. Shared servers ask you to sign in. `--project` writes `.vscode/mcp.json` and `.cursor/mcp.json` in a repo; `--print` only prints each client's setup. |
| `pfa login [--api-url U]` | Only for a server with local mode off: sign this machine in with a code you approve in the browser. |
| `pfa install-browser` | Download Chromium for the web recorder. |
| `pfa doctor` | Check Python, ffmpeg, Chromium, the token, the server and the coding agents on the PATH. |
| `pfa check [--repo DIR] [--kind web\|electron\|terminal]` | The read-only safety checklist for a repo. |
| `pfa tools [tool]` · `pfa call <tool> ['<json>' \| -]` | The shell route: the same tools as the MCP server, for agents with a shell but no MCP. |
| `pfa daemon status\|stop` | The background process that keeps a recording open between `pfa call`s. |
| `pfa run plan.json [--yes] [--no-upload]` | Run a list of tool calls without an agent (scripted re-records, CI). |
| `pfa watch-comments <filmId>` | Print new comments your team sends to the agent, as they arrive. |
| `pfa runner [--repo DIR …] [--agent-cmd CMD] [--once]` | Record films on request with this machine's coding agent, unattended. |
| `pfa skill` · `pfa version` | Print the recording guide · the version. |
| `pfa films` · `films show/edit/render/versions/publish/share/download/stats/changes/…` | The Films page and the studio. |
| `pfa paths` · `paths create/show/read/edit/check/publish/revert/withdraw/delete` | [Learning paths](../docs/learning-paths.md) and release checks. |
| `pfa comments` · `pfa booth` | Comments pinned to moments; read the lines yourself (teleprompter, or `--file`). |
| `pfa record` · `pfa activity` · `pfa prompts` · `pfa prompt <name>` | The Record dialog (`--run claude` starts the agent), Agents at work, the MCP slash commands. |
| `pfa features` · `pfa docs` · `pfa posts` | Features, Docs films and the Launch planner. |
| `pfa runners` · `pfa jobs` | Runner machines and their jobs (`jobs record --follow`). |
| `pfa brand` · `pfa team` · `pfa tokens` · `pfa ci` | Brand & look, and Settings. |
| `pfa whoami` · `pfa open [page]` · `pfa styles` | The account, a web page in the browser, every look option. |

The web commands take `--json` (the API's answer) and `--plain` (no colour), and `--brand ID|NAME`
for one command (`pfa brand use` for every command after). In a terminal the output uses the web
app's colours (Super mode). See [docs/terminal.md](../docs/terminal.md).

## Configuration

`~/.pfa/config.json` (folder `0700`, file `0600`) holds `token`, `apiBaseUrl`, `webBaseUrl` and
`brandId`. Environment variables override it: `PFA_TOKEN`, `PFA_API_URL`, `PFA_WEB_URL`,
`PFA_BRAND_ID`. `PFA_HOME` moves the whole folder (CI, tests, several accounts).

In each repo, product-film-ai writes `.pfa/apps/<app>.md` (how to start the app for a film;
commit it so your team's agents start it the same way) and `.pfa/local/` (review pages and
private notes, ignored by git).

## The MCP server

**Tools.** Before recording: `film_guide`, `film_app_notes`, `film_app_note_save`, `film_check`,
`film_status`, `film_features`, `film_add_feature`, `film_docs`, `film_embed_docs`,
`film_changes`, `film_still_accurate`, `film_comments`, `film_comments_watch`,
`film_comment_reply`, `film_share`. Recording: `film_start`, `film_beat`, `film_fill`,
`film_view`, `film_discard_beat`, `film_worktree`, `film_temp_file`, `film_review`,
`film_upload`, `film_finish`. After: `film_list`, `film_whoami`, `film_postable`,
`film_plan_posts`, `film_runners`, `film_record_on_runner`, `film_runner_job`,
`film_stop_runner_job`, `film_impact`, `film_translation`, `film_save_translation`, `film_paths`, `film_read_path` and `film_save_path`.
`pfa tools <tool>` prints any tool's arguments.

**Prompts** (slash commands): `record_film`, `films_needed`, `docs_films`, `translate_film`, `learning_path` and `launch_posts`.
Claude Code shows them as `/mcp__product-film-ai__<name>`, VS Code as
`/mcp.product-film-ai.<name>`.

A film is recorded in this order:

```text
film_guide → film_check → (start a demo instance) → film_start → film_beat × N
           → film_review → film_upload <confirmation code> → film_finish → film_app_note_save
```

## The shell route

```bash
pfa call film_start '{"kind": "web", "title": "Send your first invoice", "web": {"appUrl": "http://localhost:5200"}}'
pfa call film_beat '{"say": "Add a line item. The total updates as you type.", "do": [{"action": "click", "target": {"role": "button", "name": "Add line"}}]}'
```

A small local daemon holds the recording between calls and validates arguments exactly as the MCP
server does; pictures are saved to files the agent can open.

## Runners

```bash
cd ~/code/your-app && pfa runner
```

The runner checks in with the server every few seconds. When a job is queued for it (from the web
app, from an agent with `film_record_on_runner`, from an out-of-date film or a merged pull request)
it runs the coding agent in the repo with an unattended prompt and a token that only records for
that brand and ends with the job. It finds `claude`, `codex` and `copilot` on the PATH; anything
else works with `--agent-cmd "my-agent --prompt {prompt}"`.

## Scripted plans

`pfa run plan.json` runs `{"calls": [{"tool": "film_start", "args": {…}}, {"tool": "film_beat", "args": {…}}]}`
without an agent and reviews the take. It then asks you to type the confirmation code before it
uploads; `--yes` uploads a clean take without asking, and `--no-upload` stops at the review.

## What leaves the machine

The footage, a poster still and the take's manifest: the lines, captions and steps, the checks,
the visible text at the end of each beat (so the server can scan it again), and the git branch,
commit and remote. Never your source code, env files, cookies or network traffic. Every take is
scanned before it can be uploaded, and the review page in `.pfa/local/reviews/` keeps a copy of
exactly what was sent.

## Development

```bash
pip install -e "./agent[agent,dev]"
cd agent && pytest              # -m "not e2e" skips the tests that record with Chromium and ffmpeg
```

## License

Apache License 2.0. The bundled JetBrains Mono font is under the SIL Open Font License.
