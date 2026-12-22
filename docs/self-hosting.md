# Self-hosting product-film-ai

product-film-ai is one Docker image plus four standard services. This guide takes a server
from nothing to films your team and their coding agents use, and covers domains and HTTPS,
email, backups, upgrades and scaling.

- [Requirements](#requirements)
- [Start the stack](#start-the-stack)
- [What runs](#what-runs)
- [Put it on a domain with HTTPS](#put-it-on-a-domain-with-https)
- [Email](#email)
- [Settings reference](#settings-reference)
- [Backups and restores](#backups-and-restores)
- [Upgrades](#upgrades)
- [Scaling](#scaling)
- [Troubleshooting](#troubleshooting)

## Requirements

- Docker with Compose v2 (`docker compose version`).
- 2 CPU cores and 4 GB of memory for a small team. Rendering is the heavy part: each render
  worker uses about one core per chunk it renders in parallel.
- Disk for the films: a minute of finished 1080p film with its raw take, social clip and GIF
  is about 15 to 30 MB.
- Outbound HTTPS from the server, for the neural narrator voices (Microsoft Edge voices
  through `edge-tts`) and for reading brands' websites and docs. Without it, films are
  narrated with `espeak-ng` instead.

The machines your coding agents record on need Python 3.11+ and ffmpeg (see the
[README](../README.md#connect-your-coding-agent)); they reach the server over HTTPS.

## Start the stack

```bash
git clone https://github.com/williyam-m/product-film-ai.git
cd product-film-ai
docker compose up -d
```

The first start builds the image (the React app, the `pfa` agent wheel and the server; a few
minutes), runs the database migrations once, then starts everything. Check it:

```bash
docker compose ps                              # every service Up; server (healthy)
curl -s http://localhost:8010/api/v1/health    # {"ok": true, "db": true, "cache": true, "render": "temporal"}
```

Open http://localhost:8010. The server starts in **local mode**: it is bound to this machine
only, so there is no account, token or sign-in. `pfa` on the same machine works straight away.

Local mode grants owner access to **everyone who can reach the port**. Set
`PFA_LOCAL_MODE=false` in `.env` and run `docker compose up -d` before sharing the server.
A non-loopback binding, an external public or web URL, or `DJANGO_BEHIND_PROXY=true`
also disables local mode, even with `PFA_LOCAL_MODE=true`. The app cannot detect a
tunnel or proxy that forwards requests without changing those settings.

When sign-in is required, people use email codes and coding agents use tokens. To create
the first account, run

```bash
docker compose exec server python manage.py bootstrap --email you@company.com --superuser
```

It prints an API token, a one-time web sign-in code and, with `--superuser`, access to `/admin/`.
Enter the same email on the sign-in page, select **I already have a code** and enter the
printed code. Requesting a new code retires the previous one.

Add `--brand "Acme" --website https://acme.com` to name the first brand and read its logo,
colours and fonts from the website.

## What runs

| Service | What it does |
|---|---|
| `server` | The API, the web app, share pages and embeds (gunicorn on port 8010). Also hands out the `pfa` agent: `/install.sh` installs the wheel this image was built with, from `/dist/`. |
| `render-worker` | The Temporal worker that renders films: voices the lines, plans camera and cursor, renders video chunks in parallel, mixes the soundtrack, publishes. |
| `celery` | Background jobs on RabbitMQ for local dubs, website reading, docs crawling and webhooks. |
| `beat` | Celery's scheduler: sends scheduled posts every minute, reads connected docs again every day, expires stale requests and runner jobs, empties the trash after 30 days. |
| `migrate` | Applies database migrations, then exits. Every other product-film-ai service waits for it. |
| `db` | Postgres 16: accounts, films, versions, comments, posts. |
| `redis` | Cache, rate limits and Celery results. |
| `rabbitmq` | Celery's broker. |
| `temporal` | Temporal's single-binary server with a SQLite store, and its web UI on `127.0.0.1:8233`. |

Data lives in four named volumes: `pfa-data` (films, takes, renders' scratch space, voice
cache, the generated secret key), `pg-data`, `rabbitmq-data` and `temporal-data`.

Only the server is published, and only on `127.0.0.1` unless you set `PFA_BIND`. The other
services are reachable inside the Compose network only.

## Put it on a domain with HTTPS

Coding agents, share links and embeds all use `PFA_PUBLIC_URL`, so set it to the address
people will use, and put a TLS-terminating reverse proxy in front of the server.

`.env` next to `compose.yaml`:

```bash
PFA_PUBLIC_URL=https://films.example.com
PFA_LOCAL_MODE=false
DJANGO_BEHIND_PROXY=true          # trust X-Forwarded-Proto from the proxy
DJANGO_SSL_REDIRECT=true          # http -> https (the health check is exempt)
# DJANGO_HSTS_SECONDS=300          # enable after testing HTTPS
POSTGRES_PASSWORD=<a long random string>    # before the first start
RABBITMQ_PASSWORD=<a long random string>    # before the first start
```

The host of `PFA_PUBLIC_URL` is accepted automatically, and cookies become secure because the
address is HTTPS. Keep the application port private and ensure your proxy replaces any
client-supplied `X-Forwarded-Proto` with the actual scheme. Review
[Django's proxy settings](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header).

Run `docker compose up -d`, then `docker compose exec server python manage.py check --deploy`.
`accounts.E001` means local owner access is still enabled. Verify that a request without
a token or session to `https://films.example.com/api/v1/me` receives HTTP 401.

Django may also warn about HSTS. Start with a short lifetime after validating HTTPS, then
increase it gradually. Include subdomains only if every affected host supports HTTPS.
Preloading is optional and requires a separate submission. Read the
[HSTS deployment guidance](https://hstspreload.org/) before making a long-term commitment.

A [Caddy](https://caddyserver.com) proxy that gets and renews the certificate by itself, as a
`compose.override.yaml` next to `compose.yaml`:

```yaml
services:
  caddy:
    image: caddy:2-alpine
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    command: caddy reverse-proxy --from films.example.com --to server:8010
    volumes: [caddy-data:/data]
volumes:
  caddy-data:
```

nginx works the same way; keep request bodies large enough for takes (raw footage, up to
800 MB by default) and pass the scheme:

```nginx
client_max_body_size 900m;
proxy_read_timeout 300s;
proxy_set_header Host $host;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_pass http://127.0.0.1:8010;
```

## Email

People sign in to the web app with a 6-digit code by email, and coding agents sign their
person up the same way. Until email is set up, codes are printed to the server log
(`docker compose logs server | grep -A2 "code is"`) and `bootstrap` prints one for you.

Any SMTP service works:

```bash
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.postmarkapp.com
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL="Acme films <films@example.com>"
```

## Settings reference

Set these in `.env` next to `compose.yaml` (see [`.env.example`](../.env.example)), then
`docker compose up -d`.

| Variable | Default | |
|---|---|---|
| `PFA_PUBLIC_URL` | `http://localhost:8010` | The address of the server for people, agents, share links and embeds. |
| `PFA_MAX_COURSE_BYTES` | `536870912` | Maximum [course ZIP](courses.md) in bytes, including media and archive overhead. Allow at least this much free temporary disk per concurrent export. |
| `PFA_PORT` | `8010` | The host port the server is published on. |
| `PFA_LOCAL_MODE` | `true` on local Compose | Allow sign-in-free owner access only on a loopback setup. A standalone production process without a declared loopback binding requires sign-in. |
| `PFA_BIND` | `127.0.0.1` | The host address it is published on; `0.0.0.0` serves other machines directly. |
| `DJANGO_ALLOWED_HOSTS` | | Extra host names to accept (the public address's host always is). |
| `DJANGO_BEHIND_PROXY` | `false` | Trust `X-Forwarded-Proto` from a reverse proxy. |
| `DJANGO_SSL_REDIRECT` | `false` | Redirect http to https. Needs `DJANGO_BEHIND_PROXY` behind a proxy. |
| `DJANGO_HSTS_SECONDS` | `0` | Send `Strict-Transport-Security` for this many seconds. |
| `DJANGO_HSTS_INCLUDE_SUBDOMAINS` | `false` | Apply the HSTS policy to subdomains when the lifetime is positive. |
| `DJANGO_HSTS_PRELOAD` | `false` | Add the HSTS preload directive when the lifetime is positive. |
| `DJANGO_SECRET_KEY` | generated | Signs sessions. Compose generates one into the data volume on first start; set it only to bring your own. |
| `POSTGRES_PASSWORD` | `pfa` | Set before the first start (Postgres keeps the first one). |
| `RABBITMQ_PASSWORD` | `pfa` | Set before the first start. |
| `PFA_RENDER_PARALLELISM` | `2` | Video chunks a film is split into, rendered in parallel. |
| `PFA_TTS` | `auto` | Automatic narration tries Edge online, then available system voices. Set `espeak` in Compose or `say` on native macOS to keep narration local. Other options include `edge` and `silent`. |
| `PFA_BRAND_FONTS` | `true` | Set to `false` to skip remote Google Fonts downloads. Existing bundled fonts remain available. |
| `PFA_UPLOADS_PER_HOUR` | `12` | Takes one brand can upload per hour. |
| `PFA_DOCS_REFRESH_HOURS` | `24` | How often connected docs are read again, so changed sections flag their films. `0`: only when someone asks. |
| `PFA_AGENT_PACKAGE` | this image's wheel | What `install.sh` installs, e.g. a PyPI release `product-film-ai[agent]==0.1.0`. |
| `PFA_ALLOW_PRIVATE_FETCH` | `false` | Let brand reads, docs crawls and webhooks reach private addresses (SSRF protection is on by default). |
| `PFA_TEMPORAL_ADDRESS` | `temporal:7233` | Use a Temporal cluster of your own (plain gRPC). |
| `PFA_TEMPORAL_NAMESPACE` | `default` | Its namespace. |
| `TEMPORAL_UI_PORT` | `8233` | Temporal's web UI, on `127.0.0.1`. |
| `WEB_CONCURRENCY` | `2` | gunicorn worker processes (8 threads each). |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | console | See [Email](#email). |
| `LOG_LEVEL` | `INFO` | |

## Backups and restores

Two things hold everything: the Postgres database and the `pfa-data` volume's `media/`
folder (takes, rendered films, posters, booth recordings, logos) plus `secret_key`.
Temporal's and RabbitMQ's volumes hold only work in flight.

Back up:

```bash
mkdir -p backups
docker compose exec -T db pg_dump -U pfa -d pfa --clean --if-exists > backups/pfa.sql
docker compose exec -T server tar czf - -C /data media secret_key > backups/pfa-files.tgz
```

Restore (into a running stack, or a fresh one after `docker compose up -d`):

```bash
docker compose exec -T db psql -U pfa -d pfa -q < backups/pfa.sql
docker compose exec -T server tar xzf - -C /data < backups/pfa-files.tgz
docker compose restart server render-worker celery beat
```

Keeping `secret_key` keeps everyone signed in across a restore. API tokens are stored hashed
in the database and keep working either way.

## Upgrades

```bash
git pull
docker compose up -d --build
```

If a previously shared server opens at sign-in after upgrading, check its binding and
public URL. Keep authentication on for network access. Use the original owner's email
with `bootstrap` to regain access to that workspace. For a workspace created automatically
on the local machine, the original account is `local@localhost`. Create another owner with
a working email address before relying on email login.

`migrate` runs first and the other services wait for it. Your secret key, database and films
are in volumes and stay. Coding agents' machines pick up the new `pfa` agent the next time
they run the install line.

## Scaling

- **More renders at once:** `docker compose up -d --scale render-worker=3`. Temporal hands
  each worker chunks of whichever films are rendering; a film's chunks render in parallel
  across all workers. Raise `PFA_RENDER_PARALLELISM` to split each film into more chunks.
  Every render worker and the server must share the `pfa-data` volume (on several hosts, use
  a shared filesystem mounted at `/data`).
- **More requests:** raise `WEB_CONCURRENCY`. A coding agent watching for comments holds a
  request open for up to 25 seconds, which the threaded workers absorb.
- **Temporal:** the bundled single-binary server suits one machine. For more, run a Temporal
  cluster and set `PFA_TEMPORAL_ADDRESS`.
- **Postgres, Redis, RabbitMQ:** any managed service works; point `DATABASE_URL`,
  `REDIS_URL` and `CELERY_BROKER_URL` at it in a `compose.override.yaml`.

## Troubleshooting

| Symptom | Look at |
|---|---|
| `server` is not healthy | `docker compose logs migrate server`. A migration error stops everything after it. |
| A film stays at "Queued" | `docker compose logs render-worker`; the Temporal UI on `127.0.0.1:8233` shows the workflow and the failed step. |
| A film fails with "Could not reach Temporal" | `docker compose ps temporal`, then re-render from the studio. |
| Narration sounds robotic | The server cannot reach the Edge voices, so it fell back to `espeak-ng`. Allow outbound HTTPS. |
| Sign-in codes never arrive | Codes go to the server log until [email](#email) is set up. |
| `Bad Request (400)` on your domain | `PFA_PUBLIC_URL` must be the exact address in the browser. |
| CSRF errors after signing in | Behind a proxy, set `DJANGO_BEHIND_PROXY=true` and send `X-Forwarded-Proto`. |
| A brand's website or docs cannot be read | The server refuses private addresses by default: `PFA_ALLOW_PRIVATE_FETCH=true` for an internal site. |
| An agent cannot install the tools | It needs Python 3.11+ and ffmpeg; `pfa doctor` on that machine says what is missing. |


## Local translated voices

The API lists installed voices and the Celery worker runs the voice and FFmpeg commands.
Install the same voices on both and share the data volume. The Docker image contains
eSpeak NG. Standalone macOS installs can use system voices. Restart the API and workers
after changing voices. Dubbing does not call the online Edge service. `PFA_TTS` still
controls the original film. A language without a matching voice remains available for text.

Each language can retain one released MP4 and one newer preview per cut, in addition to
cached speech and temporary mixing files. Budget approximately one master-sized file per
retained dub and monitor the data volume. If a job is interrupted, check the Celery log,
then use **Cancel dub** and render again. Previously released audio stays available.
Follow the [voice release guide](publishing.md#dub-a-film) to check the result.
