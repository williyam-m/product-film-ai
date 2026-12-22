"""``film_guide``: how a coding agent records a good product film. Plain text, by topic."""

from __future__ import annotations

TOPICS: dict[str, str] = {}

TOPICS["overview"] = """\
# Recording a product film with product-film-ai

You (the coding agent) record the film on this machine with these tools. product-film-ai's
server voices it, draws the cursor and camera, adds captions, title and end cards, music
and the brand's look, and renders a film your person can edit, share and embed.

The usual order:
1. film_guide (this), film_app_notes (how earlier films started this app).
2. film_check, then tell your person what it found. Wait for their OK if anything is `check` or `stop`.
   Call film_status(waiting, needs_ok_on_check) while you wait, and film_status(continuing) after.
3. Start a throwaway *demo instance* of the app yourself: a second copy on the free port film_check
   printed, with its own database seeded with made-up data. Never restart or reuse their dev server.
4. film_start (kind web, electron or terminal; title; how to reach the app; sign-in steps that run off camera).
   Pass the prompt's requestId, and featureIds / docsSectionIds / filmId when it names them.
5. film_beat, once per narrated line. Look at the picture each answer carries.
   film_view to look around or reset off camera, film_fill to swap real-looking data, film_discard_beat to redo.
6. film_review. Fix whatever it blocks on, then film_upload with its confirmation code.
7. film_finish (closes the browser, app or terminal, removes temp files and worktrees, checks the repo).
8. film_app_note_save so the next film starts the same way. Stop the demo instance you started.

No MCP in this session? The same tools run from a shell: `pfa tools` lists them, `pfa call <tool> '<json>'`
calls one, and the recording stays open between calls.

Topics: overview, script, beats, web, electron, terminal, data, docs, rerecord, comments, posts, runners, limits.
"""

TOPICS["script"] = """\
# Writing the voiceover

* 4 to 10 lines for a feature film; up to 40 for a long walkthrough.
* Each line covers one action and what the viewer gets from it. Present tense, second person.
  Good: "Add a line item. The total updates as you type."  Weak: "Now let's click on the Add button."
* Lead with the outcome, not the mechanics. The cursor already shows where you click.
* 8 to 22 words per line. The footage holds until the line has been said.
* Set `appName` at film_start to the product name visible in the recorded UI. Keep the kicker
  for the topic. Confirm the app name and palette at review, especially in a shared workspace.
* Mark one line `payoff: true` and focus on the actual result. Leave it legible. End there
  unless the next action completes the same task. Avoid ending on setup or an empty list.
* Wait for slow responses off camera with film_view, then capture the settled answer.
* Spell things the way they should be said in `say` and the way they should read in `caption`:
  say "slash approve", caption "/approve".
* Title card: `title` up to 120 chars (what the viewer will be able to do), `kicker` (product or feature
  name), `subtitle` (one line of why). End card: `cta` {label, url}.
* Never read out secrets, real customer names or internal URLs. The scan blocks the upload if you do.
"""

TOPICS["beats"] = """\
# Beats and steps

film_beat {say, caption?, do: [steps], focus?, payoff?, chapter?, callout?, docsSection?}

A step: {action, target?, to?, value?, ms?, until?, intent?}
A target, best first: {role, name} > {label} > {placeholder} > {text} > {selector} > {selector:"@x,y"}.
Add `nth` when several match, `exact: true` for exact names.

* No steps: the beat holds on the screen as it is (good for intros and payoffs).
* `focus` names what the line is about when it is not the clicked control (e.g. the total, a toast);
  the camera zooms to it and a `payoff` or `highlight` outlines it.
* `chapter` starts a chapter; it carries on until another beat names a new one.
* `callout` puts a short label above the focus ("Live total").
* A beat whose step fails is not kept: the answer says why. Fix it with film_view (off camera) and retry.
* Anything between beats is cut, so take your time thinking.
"""

TOPICS["web"] = """\
# Web apps

film_start {kind:"web", title, appName, web:{appUrl, path?, signIn?:[steps], storageState?, allowHosts?, width?, height?, displayHost?}}

* appUrl is your demo instance (e.g. http://localhost:5199), never a deployed site.
* signIn steps run before recording starts. Type passwords as "$env:NAME" (from envFile or the shell);
  a step that would type a $env value on camera is refused.
* Use the product name from the UI for appName. Use only a confirmed displayHost for the
  address bar. If the public domain is unknown, use a frameless shot.
* The outbound guard blocks requests from the window that would change something off this machine
  (non-GET to non-local hosts); reads still load. Add allowHosts only for test-mode services.
* Actions: open (a path), click, dblclick, type, fill, select (value = option label), hover, scroll
  (value = pixels), press (Enter, Meta+K), drag (target -> to), upload (value = file path), wait (ms or target).
"""

TOPICS["electron"] = """\
# Desktop apps (Electron)

film_start {kind:"electron", title, appName?, electron:{appDir?, executablePath?, args?, env?, attach?, window?,
            waitFor?, signIn?, allowHosts?, scratchProfile?}}

* product-film-ai launches the app with the repo's own Electron (node_modules/electron) and a throwaway
  profile, so no real sessions or settings show. appDir is the folder with the app's package.json; with
  one Electron app in the repo you can leave it out. executablePath films a built app instead.
* attach {port} films an app you started yourself with --remote-debugging-port=<port> (it keeps running).
* window picks the window by part of its title or URL; waitFor waits for an element before recording.
* Steps and targets are the web ones: click, type, press, select, scroll, drag, hover, wait... `open`
  takes a #route or a full URL; otherwise click through the app's own navigation.
* The frame shows the window's title; the outbound guard covers the window's requests, not what the
  app's main process sends, so use test keys and a scratch data folder (pass it with args or env).
* The window's size is the app's own: set it in the app (or with env the app reads) for a 16:10 frame.
"""

TOPICS["terminal"] = """\
# Terminal and CLI tools

film_start {kind:"terminal", title, terminal:{cwd?, setup?:[commands run off camera], env?, title?, fontSize?, home?:"scratch"|"real"}}

* Actions: run (value = command; waits for the prompt, or `until` a regex), type, press (Enter, Control+C),
  wait_for (value = regex on screen), wait (ms).
* HOME is a scratch folder by default so no dotfiles or history show. Use setup for exports and cd.
* focus {match: "regex"} zooms to the matching text.
"""

TOPICS["data"] = """\
# Where the demo's data lives

Take the first your repo supports:
1. Its own throwaway-database tooling (a database branch, a docker compose service, a migrate reset
   against a temporary URL).
2. A temp SQLite file or a temp database on the local server (createdb myapp_demo_<id>).
3. In-memory data if the app has a demo mode.

Point every command (migrate, seed) at the demo's own store, never at DATABASE_URL from .env.
Seed believable, made-up data: one consistent story (a few customers, orders, projects).
Use test keys for payments, log mode for email, no chat webhooks. Pass envFile (e.g. a scratch
.env.demo) to film_start so the secret scan knows those values too.
film_start refuses a data.url that is not on this machine unless data.allowRemote (with your person's OK).
"""

TOPICS["docs"] = """\
# Films for the docs

film_docs lists the films the docs need, each with its exact film_start arguments: first re-takes of
films whose docs section changed since the take (they carry filmId), then new films page by page in
the docs' own order, each covering up to six sections of one page. Record one film per entry: pass its
arguments to film_start and `docsSection` on the first beat that shows each section, so each section's
embed opens at its own line (embeds name the section, not a timestamp, so they survive re-records).

Start ONE demo instance and reset its data before each film. Then film_embed_docs gives the snippet to
paste under each heading in this repo's docs (mdx, html, gitbook, markdown or link), or one script tag
(embed.js) that places every player on the live site by itself. Embeds play the newest take forever.
"""

TOPICS["rerecord"] = """\
# Re-recording and stale films

A film is flagged stale when code under its watchPaths changes (GitHub push webhook) or a docs section
it shows changes. film_changes lists what changed since the take, with commits to `git show` and the
lines the film says. If nothing the film shows or says is different, call film_still_accurate with a
one-line reason. Otherwise record again with filmId: the share link and embeds stay and play the new
take once it is ready. Pass watchPaths to film_start (e.g. ["src/invoices", "app/routes/invoices.tsx"])
so staleness detection knows which code the film covers.
"""

TOPICS["comments"] = """\
# Comments from the team

Your team can pin comments to a moment of a film and send them to you. film_comments lists them with
the line being narrated then. Record the film again with every change, then answer each with
film_comment_reply (resolve only what you fixed). After film_upload, keep watching with the
background command it names (`pfa watch-comments <filmId>`), or film_comments_watch in a loop.
"""

TOPICS["posts"] = """\
# Launch posts

film_postable lists finished films and what was already posted. Write the posts yourself: you know the
feature from the code. One hook line, what it does for the reader, the share link. X <= 280 chars,
LinkedIn can be longer. film_plan_posts saves them as drafts on the Planner (schedule=true only when
your person asked). Each post carries the film's 30-second social clip.
"""

TOPICS["runners"] = """\
# Runners: films with nobody at the keyboard

`pfa runner` in a checkout of the repo turns a machine into a runner: it picks up Record requests (from
the web app, film_record_on_runner, auto-refresh of out-of-date films, or a merged pull request) and
records each with that machine's coding agent (Claude Code, Codex, Copilot CLI or --agent-cmd).

When you run as a runner's agent, nobody answers questions: if film_check reports a STOP row, call
film_status(blocked, needs_ok_on_check) and stop. For a pull request with nothing a user can see, call
film_status(blocked, nothing_to_show) with why, and record nothing. A take from a prompt token waits for
a person to publish it, unless the request asked for it to go live (auto-refresh with auto-publish).
"""

TOPICS["limits"] = """\
# Limits of one take

40 narrated lines · 10 minutes · 400 characters per line · 120-character title · 24 steps per beat ·
12 uploads per brand per hour. A film that is still rendering takes no new take.
"""


def guide(topic: str | None = None) -> str:
    if topic:
        t = topic.strip().lower()
        if t not in TOPICS:
            return f"No topic {topic!r}. Topics: {', '.join(TOPICS)}"
        return TOPICS[t]
    return TOPICS["overview"] + "\n" + TOPICS["script"]
