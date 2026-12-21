# Security

product-film-ai records apps that hold real code, real credentials and sometimes real customer
data, so it is built to keep all of that on your machine. This page says what leaves it, what
guards the recording, how tokens and roles work on the server, and how to report a vulnerability.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting
(**Security → Report a vulnerability** on the repository), with the version or commit, the steps
to reproduce and what an attacker gains. We aim to acknowledge reports within three working days
and to agree on a disclosure date with you once a fix is ready.

Supported: the latest release and the `main` branch.

## What leaves your machine

A take is three files: the footage, a poster still and the manifest. The manifest holds the
narrated lines and captions, the steps (action, target description, timing, where they acted),
the results of the checks, the visible text at the end of each beat (so the server can scan it
again), and the git branch, commit and remote.

Never sent: your source code, `.env` files, cookies, local storage, network traffic, or the
values of `$env:` variables. The review page in `.pfa/local/reviews/` keeps a copy of exactly what
was uploaded.

## While recording

- **Safety check first.** `film_check` reads (and never changes) the repo, its env files and the
  machine: uncommitted files, database settings, queues and caches, payment, email, SMS and webhook
  keys, ports, tools. The agent shows you the result and waits for your OK on anything marked
  `check` or `stop`.
- **A throwaway demo instance.** The agent films a second copy of the app on a free port with its
  own made-up data, never your running dev server or a shared database. `film_start` refuses a
  database URL that is not on this machine unless you allow it.
- **Outbound guard.** Requests from the filmed window that would change something off the machine
  (anything but GET, HEAD and OPTIONS to a non-local host) are blocked; reads still load. Allow a
  test-mode service with `allowHosts`. For Electron apps the guard covers the window, not the main
  process, so use test keys there.
- **Persona swaps.** Your git name and email, user name and host name are replaced on screen with
  made-up ones; `film_fill` swaps anything else.
- **Secrets stay off camera.** Sign-in steps run before recording; passwords are typed as
  `$env:NAME`, and a step that would type an `$env:` value on camera is refused.
- **Secret scan.** Every line, caption, step and the text on screen is scanned for known token
  formats (cloud, GitHub, OpenAI, Anthropic, Stripe live, Slack, Google, private keys, JWTs,
  database URLs with passwords, product-film-ai tokens) and for the literal values of secret-looking
  variables in your env files. Any finding blocks the upload.
- **A confirmation code.** Only a clean review produces the code, the code is bound to the
  manifest (a SHA-256), and the server recomputes it, checks the footage hash and scans the text
  again before it accepts the take.
- **Clean-up.** `film_finish` closes the browser, app or terminal, deletes scratch profiles, temp
  files and worktrees, and compares `git status` with the start.

## On the server

**Tokens** are random 40-character strings stored as SHA-256 hashes.

| Kind | Made by | Can |
|---|---|---|
| Personal | `pfa login`, sign-up, Connect your agent | Act as its person in one workspace, within that person's role. Expires after 90 days. |
| Capture | A Record prompt or a runner job | Record films for one brand: read what a film needs, upload takes, add features, say a film is still accurate, reply to comments, save draft posts. It cannot share, publish, delete, schedule, change settings, see the team or mint tokens. Expires after 14 days; a runner job's token is revoked when the job ends. A re-record made with it waits for a person to publish it. |
| GitHub Action | Settings | Only queue films of merged pull requests. Expires after a year. Stops working when its maker can no longer publish. |

Anyone removed from a workspace loses it at once, tokens and running agents included, and their
tokens in that workspace are revoked so they stay dead if the person is invited back.

**Roles.** Owners invite people, change roles and remove people, and do everything editors do.
Editors record, edit, publish, share and manage docs, runners, posts and brands. Viewers watch and
comment. A workspace always keeps an owner.

**Sign-in** is by a 6-digit code by email (15 minutes, five attempts), or by approving a device
code in the browser. Agent sign-up uses an emailed code or an Approve link (60 minutes); throwaway
inboxes are refused and sign-ups are rate-limited.

**Public pages.** Share pages, embeds, oEmbed and `/unfurl` show only films that are unlisted or
public and not in the trash. Private films play only for signed-in members of their workspace.
Raw takes, renders in progress and booth recordings under `/media/` are for members only, and
the path is checked after it is resolved.

**Outbound requests** (reading a brand's website, crawling docs, webhooks) refuse private,
loopback and link-local addresses, and check every redirect, unless `PFA_ALLOW_PRIVATE_FETCH` is
on. GitHub webhooks are verified with their HMAC signature.

**Uploads** are limited per brand per hour (`PFA_UPLOADS_PER_HOUR`) and in size
(`PFA_MAX_FOOTAGE_BYTES`, 800 MB).

## Running it safely

- Set `PFA_LOCAL_MODE=false` before sharing a server. Local mode gives everyone who can reach
  the server owner access. Run `python manage.py check --deploy` on the shared configuration.
- Serve it over HTTPS (`PFA_PUBLIC_URL=https://…`, `DJANGO_BEHIND_PROXY`, `DJANGO_SSL_REDIRECT`,
  `DJANGO_HSTS_SECONDS`); cookies are secure when the address is https.
- Set `POSTGRES_PASSWORD` and `RABBITMQ_PASSWORD` before the first start. Only the server is
  published, on `127.0.0.1` unless you set `PFA_BIND`.
- Keep the `pfa-data` volume's `secret_key` private and backed up with the database.

See [docs/self-hosting.md](docs/self-hosting.md).
