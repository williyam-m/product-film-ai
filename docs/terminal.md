# The terminal

Everything the web app does, and everything the MCP server does, also works from a terminal with
the `pfa` command. It talks to the same API as the web app, so both show the same films. Start the
server with `scripts/local.sh`: it runs on your machine in local mode, so `pfa` needs no token or
sign-in. `PFA_API_URL` points `pfa` at a server on another port.

- [Output: Super mode, plain and JSON](#output-super-mode-plain-and-json)
- [Web app pages and their commands](#web-app-pages-and-their-commands)
- [The studio](#the-studio)
- [Recording](#recording)
- [MCP tools and slash commands](#mcp-tools-and-slash-commands)
- [Brands](#brands)
- [Scripts and coding agents](#scripts-and-coding-agents)

## Output: Super mode, plain and JSON

In a terminal, `pfa` starts in **Super mode**, which uses the web app's design tokens from
`web/src/styles.css`:

| Web app | In the terminal |
|---|---|
| `--orange` `#ff6235` accents | Bold orange upper-case kickers, orange ids and links |
| `.pill.ready`, `.pill.rendering`, `.pill.stale`, `.pill.failed` | The same pill text and background colours, with the same labels as `StatusPill` ("Ready", "Waiting for you", "Out of date"…) |
| `--muted` `#67666c` secondary text | Muted grey for headings, times and hints |
| `--line-2` rules, `pre.code` blocks | Light rules under headings and tables; code blocks with an orange bar on the left |
| Manrope headlines | Bold headlines in your terminal font. |
| Brand colours on Brand & look | Colour swatches next to each hex value |

Body text keeps your terminal's own foreground colour, so it reads well on both light and dark
themes. If the terminal supports 24-bit colour (`COLORTERM=truecolor`, iTerm2, VS Code, Ghostty,
WezTerm, Apple Terminal), `pfa` uses the exact colours. Otherwise it picks the closest of the 256
standard colours.

| | |
|---|---|
| `--plain` | Same layout without colour. `pfa` also switches to plain by itself when it writes to a pipe, when `NO_COLOR` is set, or when `TERM=dumb`. |
| `--json` | The API's answer as is, for scripts and coding agents. |
| `PFA_STYLE=super\|plain\|json` | Sets the mode for every command. |
| `FORCE_COLOR=1` | Keeps Super mode when `pfa` writes to a pipe. |

These options can go anywhere on the line: `pfa --json films` and `pfa films --json` do the same
thing. The agent commands take them too: `pfa doctor --json`, `pfa tools --json` (every MCP tool
and its JSON schema).

## Web app pages and their commands

| Web app | Terminal |
|---|---|
| Films | `pfa films` · `--stale` · `--trash` · `--review` · `--failed` · `--search TEXT` · `--kind web` · `--sort views` · `--page 1 --limit 24` |
| [Learning paths](learning-paths.md) | `pfa paths` · `pfa films --shareable` · `pfa paths create --title "Setup" --films ID ID` · `pfa paths show ID` · `pfa paths read ID [--outline] [--film SLUG] [--search TEXT] [--lang es] [--json]` · `pfa paths check ID [--draft] [--lang es]` · `pfa paths publish ID --revision N` |
| [Offline and SCORM courses](courses.md) | `pfa paths export ID [--lang es] [--release HASH] [--to course.zip]` · `pfa paths check ID --against course.zip` |
| Agent activity | `pfa activity` (`--all` includes finished requests) |
| Record a film (dialog) | `pfa record [--feature ID] [--film ID] [--docs\|--missing] [--notes …] [--own-login] [--copy] [--run claude\|codex\|copilot]` |
| Studio | `pfa films show <film>` and the commands in [The studio](#the-studio) |
| Features | `pfa features` · `features add "Title" --routes /a,/b --description …` · `features delete <id>` |
| Docs | `pfa docs` · `docs connect <url>` · `docs refresh\|remove <source>` · `docs sections [--all]` · `docs need <section> yes\|no\|auto` · `docs embeds [--format mdx\|html\|gitbook\|markdown\|link]` · `docs record <n>\|--all` |
| Launch planner | `pfa posts` · `posts postable` · `posts add --film ID --platform x --text "…" [--at "2026-05-01 09:30"] [--schedule]` · `posts edit\|schedule\|unschedule\|delete <post>` · `posts schedule-all` |
| Runners | `pfa runners` · `runners pause\|resume\|remove <runner>` · `pfa jobs` · `jobs record --feature ID [--runner NAME] [--agent …] [--follow]` · `jobs show <job> --follow` · `jobs stop <job>` |
| Brand & look | `pfa brand` · `brand set KEY=VALUE…` · `brand logo <file>` · `brand read --wait` · `brand webhook` · `brand embed` · `brand list\|create\|use` |
| Connect your agent | `pfa install`, `pfa install --print`, `pfa doctor`, `pfa tokens create` |
| Settings | `pfa team` (`invite`, `role`, `remove`, `leave`) · `pfa tokens` (`create`, `revoke`) · `pfa ci keys` · `ci key` · `ci workflow [--write .github/workflows/product-film.yml]` |
| Approve a sign-in | `pfa login` on the new machine. You still approve it in the browser, because a token can never create a wider token. |
| Open a page | `pfa open [films\|features\|docs\|planner\|runners\|brand\|settings\|<film>]` |

Commands the web app asks you to confirm (moving a film to Trash, removing a runner, a teammate
or a docs site, revoking a token) also ask for confirmation in the terminal. Add `--yes` to skip
the question; you need it in scripts, because there is no terminal to answer.

## The studio

```bash
pfa films show film_k3v9q2xd                 # status, script with timings, links, downloads
pfa films edit film_k3v9q2xd \
    --say b2="Send it, and Northwind gets a payment link." \
    --caption b2=/send --callout b3="One click" --chapter b1=Invoices \
    --cut b4 --zoom b3=off --highlight b5=on \
    --style voice=en-GB-SoniaNeural --style music=focus --style frame=browser \
    --action "Create invoice" https://app.example.com/invoices/new \
    --draft --watch                           # review the result before publishing
pfa films edit film_k3v9q2xd --edits edits.json   # the studio's edits format, or - for stdin
pfa films versions film_k3v9q2xd
pfa films impact film_k3v9q2xd v3            # review affected paths and languages
pfa films publish film_k3v9q2xd v3 --review "$REVIEW"   # use the review ID from impact
pfa films share film_k3v9q2xd --visibility unlisted --copy
pfa films download film_k3v9q2xd --what video --to out/   # video, social, gif, poster, captions, chapters or guide
pfa films download film_k3v9q2xd --what guide --version v1 --to out/
pfa films download film_k3v9q2xd --what guide --lang es --version v1 --to out/
pfa films stats film_k3v9q2xd
pfa films changes film_k3v9q2xd               # then re-record, or:
pfa films still-accurate film_k3v9q2xd --reason "Only a refactor"
pfa films rename|visibility|trash|restore …
pfa comments film_k3v9q2xd                    # same as `comments list`; add "…" --at 0:12 · resolve <comment>
pfa booth film_k3v9q2xd                       # teleprompter: read each line into the mic (ffmpeg)
pfa booth film_k3v9q2xd --beat b2 --file b2.m4a   # or upload a recording
pfa films render film_k3v9q2xd --draft --watch        # a new cut with your voice
pfa styles                                    # every voice, music bed and style key
```

Search includes published narration, captions and chapter names. `--page` or `--limit` enables
pagination and changes the JSON response to `{items, total, page, limit}`. Sort by `updated`,
`created`, `title` or `views`. Recording kinds are `web`, `terminal` and `electron`.

Check an edit without saving it. The estimates describe the proposed patch combined with the latest
version. Replace `--check` with `--draft --watch` to render that patch for review.

```bash
pfa films edit film_k3v9q2xd --check --headline "From draft to payment link" --payoff b5 \
    --style title_card=true --style opening=result --style pace=brisk --style progress=true \
    --style spotlight=true --style caption_mode=phrase --style social_format=9:16
pfa films download film_k3v9q2xd --what social-vtt --to out/
pfa films download film_k3v9q2xd --what social-srt --lang es --to out/
```

For a [released voice](publishing.md#dub-a-film), run
`pfa films download film_k3v9q2xd --lang es --version v3 --to out/`. The command requires
a published Spanish dub on that cut. It fails if only the draft or captions are available.
Use `pfa films impact film_k3v9q2xd v3` to check which voices a release will add or lose.

Social subtitles follow the selected version's clip time. Specify a released language or omit
`--lang` for the original. Use `--version v3` to pin a download to a cut.

Use `--draft` with `films edit` or `films render` to keep the live cut unchanged. Edits to
a pending draft stay in review. Otherwise successful renders publish automatically.
Use `--remove-action` to clear a button. Pin a comment to a draft with
`pfa comments add film_k3v9q2xd "Check the total" --at 0:12 --version v3`.
Stats include live step reach and action clicks. [The API guide](api.md#interpret-statistics)
explains how they are counted.

## Recording

For a [directed recording](creative-direction.md), generate a prompt with a creative brief.
The duration guides the script. The profile and aspect ratio apply to the first render.

```bash
pfa record --profile launch --audience "Freelancers" --outcome "Send a payment link" \
    --hook question --seconds 30 --format 9:16
```

To record from the terminal:

- **Use a coding agent.** `pfa record --feature feat_… --run claude` creates the Record request
  and starts Claude Code with the prompt. `pfa activity` then shows what the agent tells you.
- **Use the shell route.** `pfa tools` lists the 39 MCP tools. `pfa call <tool> '<json>'` calls
  one, and the recording stays open between calls.
- **Use a plan.** `pfa run plan.json --yes` runs a list of tool calls with no agent: it reviews
  the take, uploads it and finishes the session.
- **Use a runner.** `pfa jobs record --feature feat_… --follow` asks a runner to record the film
  and streams the agent's output.

## MCP tools and slash commands

Every MCP tool is available as `pfa call <tool>`. The six MCP prompts (slash commands in Claude
Code and VS Code) are available too:

```bash
pfa prompts                                   # list prompt names and arguments
pfa prompt learning_path --arg goal="Set up billing"
pfa prompt translate_film --arg versionId=12 --arg language=es  # use the numeric version ID
pfa prompt record_film --feature "Recurring invoices"         # prints the prompt
pfa prompt launch_posts --platforms "x, bluesky" --run claude # or hands it to an agent
```

`pfa prompts`, `pfa prompt` and `pfa styles` also work before you sign in.

## Brands

Every command acts for one brand:

- `--brand ID|NAME` picks the brand for one command.
- `pfa brand use ID|NAME` saves the brand in `~/.pfa/config.json` for every later command.
- Otherwise `pfa` uses the first brand.

In local mode every command acts as the machine's owner. When local mode is off,
including on a network deployment, use `pfa login` to get a token.

## Scripts and coding agents

- `--json` prints exactly what the API returned, field for field (see [api.md](api.md)).
- Exit codes:
  - `0` the command worked.
  - `1` the server refused the request, or the server could not be reached. The server's message
    goes to stderr.
  - `2` the command line itself was wrong, for example a missing argument or an unknown style key.
    Nothing was sent to the server.
- Commands that write to the server use the same permission checks as the web app. A viewer
  cannot publish, and a prompt's capture token cannot make prompts, publish or change the team.
