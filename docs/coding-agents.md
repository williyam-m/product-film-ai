# product-film-ai with your coding agent

Everything in product-film-ai can be done from the coding agent you already use. The agent
writes the script with its own model, drives a throwaway copy of your app with product-film-ai's
MCP tools, and uploads the take; your server does the rest.

- [Read a shared learning path](#read-a-shared-learning-path)
- [Set up](#set-up)
- [Ask for a film](#ask-for-a-film)
- [What the agent does](#what-the-agent-does)
- [Re-records, comments, docs and posts](#re-records-comments-docs-and-posts)
- [Agents without MCP: the shell route](#agents-without-mcp-the-shell-route)
- [Runners: films with nobody at the keyboard](#runners-films-with-nobody-at-the-keyboard)
- [Troubleshooting](#troubleshooting)

## Read a shared learning path

To ask about a product shown in a path, choose [Copy for AI](learning-paths.md#give-a-path-to-an-ai-assistant)
on its shared page. Paste the text or give the assistant a guide link it can reach.
Anyone with that link can read the published lessons. Reading requires no installation.

If you already have the MCP server, try “Use `film_read_path` on this path to find
the payment link step. Show me the prerequisites and cite the video timestamp.”
For a long path start with `outline=true` and use `film` with one returned slug.
If the tool is missing, update the agent package from your server and reload MCP.

## Set up

### Install the tools

On the machine where you build the product (Python 3.11+ and ffmpeg):

```bash
curl -fsSL http://localhost:8010/install.sh | bash
```

A server in local mode (the default, `scripts/local.sh`) needs no token. When local mode
is off, including on a network deployment, the installer asks you to sign in (`pfa login`).

In local mode there is no account to create. (A server with local mode off also lets an agent sign
you up through `/skill.md`.)

### What the installer configures

`pfa install` adds a stdio MCP server named `product-film-ai` to every client it finds:

| Client | Where |
|---|---|
| Claude Code | `claude mcp add product-film-ai --scope user -- <python> -m pfa serve` |
| GitHub Copilot in VS Code | `mcp.json` in your VS Code user folder (`"servers"`, `"type": "stdio"`) |
| Cursor | `~/.cursor/mcp.json` (`"mcpServers"`) |
| Codex | `~/.codex/config.toml` (`[mcp_servers.product-film-ai]`) |

`pfa install --project .` writes the VS Code and Cursor config into the repo (`.vscode/mcp.json`,
`.cursor/mcp.json`) instead of your user folder, so everyone who opens the repo gets the server.
`pfa install --print` prints the setup for any other MCP client. Reload the agent's MCP servers
afterwards.

## Ask for a film

**In plain words**

```text
Use product-film-ai to record a narrated film of the feature I just built.
Record a film of the new CSV export, 30 seconds, ending on the downloaded file.
```

**With a slash command.** The MCP server includes these prompts.

| Prompt | Claude Code | VS Code (Copilot) |
|---|---|---|
| Record a film of a feature (default: what you just built) | `/mcp__product-film-ai__record_film` | `/mcp.product-film-ai.record_film` |
| Features without a film, and films that went out of date | `/mcp__product-film-ai__films_needed` | `/mcp.product-film-ai.films_needed` |
| The films your docs need, with the embeds put into the docs | `/mcp__product-film-ai__docs_films` | `/mcp.product-film-ai.docs_films` |
| Draft a [learning path](learning-paths.md) | `/mcp__product-film-ai__learning_path` | `/mcp.product-film-ai.learning_path` |
| Translate a ready version for review | `/mcp__product-film-ai__translate_film` | `/mcp.product-film-ai.translate_film` |
| Launch posts for finished films | `/mcp__product-film-ai__launch_posts` | `/mcp.product-film-ai.launch_posts` |

**Translate a film.** Open **Languages** in Studio and copy the translation prompt. Your
connected agent needs a personal editor or owner session, or local mode. It reads the visible
script with `film_translation`, preserves the step IDs and saves a draft with
`film_save_translation`. To include a private voice preview, give that tool a `voice` ID
from `film_translation.voices`. Use `seconds` to budget the lines. Check the returned language
again for `dub.status` and any steps with a null speed. Review and
[publish the language in Studio](publishing.md#add-a-language).
The server does not call a translation service.

**With a prompt from the web app.** **Record a film** (on Films and Features), **Record** and
**Record them with my agent** (on Docs) and **Re-record with my agent** (in the studio) make a
prompt for exactly what you picked. Copy it as a command (`claude '…'`, `codex '…'`) or paste it
into Copilot Chat or Cursor. The prompt carries a token that can only record films for that brand,
expires in 14 days and cannot share, delete or change settings; a re-record made with it waits for
someone to publish it. Tick **Record it with my own login** to leave the token out on a machine
that is already signed in.

## What the agent does

```text
film_guide          how to record a good film (topics: script, beats, web, electron, terminal, data, docs…)
film_app_notes      how earlier films started this app (.pfa/apps/)
film_check          read-only safety checklist; the agent shows it to you and waits for your OK if needed
                    → starts a demo instance: a second copy of the app on a free port, made-up data
film_start          kind web | electron | terminal, title, how to reach the app, sign-in steps (off camera)
film_beat × N       one narrated line and the steps it covers; each answers with a picture
film_review         the take, the checks, the secret scan, the local review page, a confirmation code
film_upload         uploads the clean take and waits for the render; prints the share link
film_finish         closes the app, removes temp files and worktrees, compares git status with the start
film_app_note_save  how it started the app, so the next film starts the same way
```

The agent tells you where it is with `film_status` (continuing, waiting for you, or blocked, and
why), which shows on the Films page under **Agent activity**.

Good to know:

- **Data.** The demo instance gets its own database (a branch, a temporary SQLite file, a
  temporary local database, or the app's demo mode) seeded with a believable made-up story.
  `film_start` refuses a database URL that is not on the machine unless you allow it.
- **Secrets.** Sign-in steps type passwords as `$env:NAME`, resolved from an env file or the
  shell; a step that would type one on camera is refused. Pass `envFile` so the scan knows those
  values too.
- **What the viewer sees.** `displayHost` puts your product's address in the browser frame
  instead of `localhost`; `film_fill` swaps text on screen; persona swaps replace your name,
  email, user and host name with made-up ones.
- **Staleness.** Pass `watchPaths` (the code the film shows) to `film_start`, so a push that
  changes it flags the film.

## Re-records, comments, docs and posts

- **Out of date.** `film_changes` lists the commits and docs changes since the take and the lines
  the film says. If nothing the film shows is different, the agent calls `film_still_accurate`
  with a reason; otherwise it records again with `filmId`, which keeps the share link and embeds.
- **Comments.** Your team pins comments to moments in the studio and sends them to the agent.
  `film_comments` lists them; the agent records a new take and answers each with
  `film_comment_reply`. After an upload it can keep watching with `pfa watch-comments <filmId>`
  in the background, and the studio shows when an agent is watching.
- **Docs.** `film_docs` lists the docs films to record, each with its exact `film_start`
  arguments; `docsSection` on the first beat that shows a section makes that section's embed open
  at its line. `film_embed_docs` gives the snippet for each heading in the form your docs platform
  takes (MDX, HTML, GitBook, Markdown or a link), or the one `embed.js` script tag.
- **Launch posts.** `film_postable` lists finished films; the agent writes the posts (it knows the
  feature from the code) and saves them with `film_plan_posts` as drafts on the launch planner.

## Agents without MCP: the shell route

Any agent that can run shell commands can use the same tools:

```bash
pfa tools                      # every tool and its arguments
pfa tools film_beat            # one tool's arguments
pfa call film_check '{"kind": "web"}'
pfa call film_start '{"kind": "web", "title": "Export to CSV", "web": {"appUrl": "http://localhost:5200"}}'
echo '{"say": "Export the list in one click."}' | pfa call film_beat -
```

A background daemon keeps the recording open between calls; pictures are saved to files and their
paths printed. `pfa daemon stop` ends it.

## Runners: films with nobody at the keyboard

A runner is any machine with a checkout of the repo and a coding agent:

```bash
pfa login
cd ~/code/your-app && pfa runner
```

It records the jobs queued for it with the agent it finds (`claude -p`, `codex exec --full-auto`,
`copilot -p`) or the command you give (`pfa runner --agent-cmd "my-agent {prompt}"`), streams the
agent's output to the Runners page (secrets redacted) and stops when someone presses Stop. The
prompt tells the agent it is unattended: anything that would need your OK ends the job with a note
instead of waiting.

Jobs come from:

- the **Runners** page and `film_record_on_runner` in any agent session,
- **auto-refresh** (Brand & look → Keep films current): a film that goes out of date is
  re-recorded, or confirmed still accurate,
- **merged pull requests**, through the [GitHub Action](../github-action/README.md) or the GitHub
  webhook. The agent reads the change first and records nothing for refactors, tests or CI.

For scripted re-records without any agent, `pfa run plan.json` replays a list of tool calls.

## Troubleshooting

| Symptom | Try |
|---|---|
| The agent does not see the tools | Reload its MCP servers; `pfa install --print` shows the expected config; `pfa doctor` checks the token and the server. |
| `film_start` cannot reach the app | The demo instance must be running; use the free port `film_check` printed. |
| A beat is not kept | The answer says which step failed and why; fix it with `film_view` (off camera) and record the beat again. |
| The review blocks the upload | It names each finding. Swap the text with `film_fill`, rewrite the line, or record the beat again. |
| The upload is refused with `bad_confirmation` | Run `film_review` again and upload with its new code. |
| `still_rendering` | The film's last take is still rendering; record again once it is ready. |
| Throttled uploads | A brand can upload `PFA_UPLOADS_PER_HOUR` takes an hour (12 by default). |
