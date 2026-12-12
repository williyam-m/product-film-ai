"""``film_check``: a read-only safety checklist run before a demo instance starts.

It reads env files and the shell environment (names and hosts, never values), the seed
command, ports and tools, and marks each row ``ok``, ``check`` or ``stop``. Only each row's
status is ever sent to the server.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import gitutil
from .secrets import parse_env_file

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal", "db", "postgres", "redis", "mysql"}

_DATA_NAMES = re.compile(r"(DATABASE_URL|DB_URL|POSTGRES_URL|PG_?HOST|MYSQL_HOST|MONGO(DB)?_URI|SUPABASE_URL|DB_HOST)$", re.I)
_QUEUE_NAMES = re.compile(r"(REDIS_URL|REDIS_HOST|CELERY_BROKER_URL|AMQP_URL|RABBITMQ_URL|KAFKA_BROKERS|SQS_QUEUE_URL|UPSTASH_REDIS_REST_URL)$", re.I)
_SEND_SERVICES = [
    ("Payments", re.compile(r"^(STRIPE|PADDLE|BRAINTREE|LEMONSQUEEZY|RAZORPAY)_", re.I)),
    ("Email", re.compile(r"^(SENDGRID|POSTMARK|MAILGUN|RESEND|SES|SMTP|EMAIL_HOST)", re.I)),
    ("SMS / push", re.compile(r"^(TWILIO|VONAGE|MESSAGEBIRD|ONESIGNAL|FCM|APNS)", re.I)),
    ("Chat webhooks", re.compile(r"(SLACK|DISCORD|TEAMS).*(WEBHOOK|TOKEN)", re.I)),
    ("Analytics", re.compile(r"^(SEGMENT|MIXPANEL|POSTHOG|AMPLITUDE|GA_)", re.I)),
]
_LIVE_VALUE = re.compile(r"^(sk_live_|rk_live_|pk_live_)|live", re.I)
_COMMON_DEV_PORTS = [3000, 3001, 4200, 5000, 5173, 8000, 8080]


@dataclass
class Row:
    name: str
    status: str  # ok | check | stop
    lines: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"name": self.name, "status": self.status, "lines": self.lines}


def _host_of(value: str) -> str | None:
    if "://" in value:
        try:
            return urlparse(value).hostname
        except ValueError:
            return None
    v = value.strip()
    return v if v and " " not in v and len(v) < 256 else None


def _is_local(host: str | None) -> bool:
    if not host:
        return True
    return host in LOCAL_HOSTS or host.endswith(".local") or host.startswith("127.")


def _env_sources(repo: Path, env_file: Path | None) -> list[tuple[str, dict[str, str]]]:
    sources: list[tuple[str, dict[str, str]]] = []
    for p in sorted(repo.glob(".env*")):
        if p.is_file() and not p.name.endswith((".example", ".sample", ".template")):
            sources.append((p.name, parse_env_file(p)))
    if env_file:
        sources.append((env_file.name, parse_env_file(env_file)))
    shell = {k: v for k, v in os.environ.items() if _DATA_NAMES.search(k) or _QUEUE_NAMES.search(k)}
    if shell:
        sources.append(("shell", shell))
    return sources


def detect_seed_command(repo: Path) -> str | None:
    pkg = repo / "package.json"
    if pkg.exists():
        try:
            scripts = json.loads(pkg.read_text()).get("scripts", {})
            for name in ("seed", "db:seed", "seed:dev", "demo:seed"):
                if name in scripts:
                    return f"npm run {name}"
        except ValueError:
            pass
    if (repo / "manage.py").exists():
        return "python manage.py loaddata / a seed management command"
    for mk in ("Makefile", "justfile"):
        p = repo / mk
        if p.exists() and re.search(r"^seed\s*:", p.read_text(errors="ignore"), re.M):
            return f"{'make' if mk == 'Makefile' else 'just'} seed"
    for cand in ("prisma/seed.ts", "prisma/seed.js", "db/seeds.rb", "scripts/seed.py", "seed.py", "seed.sql"):
        if (repo / cand).exists():
            return cand
    return None


def port_in_use(port: int) -> bool:
    for host in ("127.0.0.1", "::1"):
        fam = socket.AF_INET6 if ":" in host else socket.AF_INET
        with socket.socket(fam, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            try:
                if s.connect_ex((host, port)) == 0:
                    return True
            except OSError:
                continue
    return False


def free_port(start: int = 5199) -> int:
    port = start
    while port < start + 200:
        if not port_in_use(port):
            return port
        port += 1
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def electron_binary(app_dir: Path) -> str | None:
    """The Electron binary an app in ``app_dir`` would launch with.

    Prefers the real binary from the ``electron`` npm package (``node_modules/electron/path.txt``)
    over the ``.bin/electron`` Node wrapper, looking in the folder and up to three parents
    (workspaces hoist node_modules), then on the PATH.
    """
    for base in [app_dir, *app_dir.parents][:4]:
        pkg = base / "node_modules" / "electron"
        path_txt = pkg / "path.txt"
        if path_txt.exists():
            exe = pkg / "dist" / path_txt.read_text().strip()
            if exe.exists():
                return str(exe)
        for cand in (pkg / "dist" / "Electron.app" / "Contents" / "MacOS" / "Electron", pkg / "dist" / "electron",
                     pkg / "dist" / "electron.exe", base / "node_modules" / ".bin" / "electron"):
            if cand.exists():
                return str(cand)
    return shutil.which("electron")


def electron_apps(repo: Path) -> list[Path]:
    """Folders in the repo (two levels deep) whose node_modules has Electron installed."""
    found = []
    for pattern in ("node_modules/electron/package.json", "*/node_modules/electron/package.json",
                    "*/*/node_modules/electron/package.json"):
        found += [p.parent.parent.parent for p in repo.glob(pattern)]
    return sorted(set(found))


def chromium_available() -> bool:
    cache = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / "Library/Caches/ms-playwright")
    if not cache.exists():
        cache = Path.home() / ".cache/ms-playwright"
    return cache.exists() and any(cache.glob("chromium*"))


def run_check(repo: Path, kind: str = "web", env_file: Path | None = None) -> dict:
    rows: list[Row] = []

    # Repo
    root = gitutil.repo_root(repo)
    if root:
        dirty = gitutil.status_lines(root)
        rows.append(
            Row(
                "Repo",
                "ok" if not dirty else "check",
                [f"Branch {gitutil.branch(root)}."]
                + ([f"{len(dirty)} uncommitted file(s) will show in the film."] if dirty else ["Working tree clean."]),
            )
        )
    else:
        rows.append(Row("Repo", "check", ["Not a git repository: changes cannot be compared at the end."]))

    sources = _env_sources(repo, env_file)

    # Data
    data_lines: list[str] = []
    data_status = "ok"
    for src, env in sources:
        for name, value in env.items():
            if _DATA_NAMES.search(name):
                host = _host_of(value)
                local = _is_local(host)
                data_lines.append(f"{name} in {src}: {'on this machine' if local else f'remote host {host}'}.")
                if not local:
                    data_status = "stop"
    seed = detect_seed_command(repo)
    data_lines.append(f"Seed command: {seed}." if seed else "No seed command found: write made-up demo data.")
    if not any(_DATA_NAMES.search(n) for _, env in sources for n in env):
        data_lines.insert(0, "No database settings found in env files or the shell.")
    rows.append(Row("Data", data_status, data_lines))

    # Queues and caches
    q_lines: list[str] = []
    q_status = "ok"
    for src, env in sources:
        for name, value in env.items():
            if _QUEUE_NAMES.search(name):
                host = _host_of(value)
                if _is_local(host):
                    q_lines.append(f"{name} in {src}: on this machine. Use its own key prefix or database number.")
                else:
                    q_lines.append(f"{name} in {src}: hosted ({host}); the demo instance would share it.")
                    q_status = "check"
    rows.append(Row("Queues and caches", q_status, q_lines or ["None found."]))

    # Server keys
    k_lines: list[str] = []
    k_status = "ok"
    for src, env in sources:
        for name, value in env.items():
            for label, pat in _SEND_SERVICES:
                if pat.search(name) and value:
                    live = bool(_LIVE_VALUE.search(value)) and "test" not in value.lower()
                    k_lines.append(f"{label}: {name} in {src}{' looks LIVE' if live else ''}.")
                    if live:
                        k_status = "stop"
                    elif k_status == "ok":
                        k_status = "check"
    rows.append(
        Row(
            "Server keys",
            k_status,
            k_lines or ["No payment, email, SMS or webhook keys found."],
        )
    )

    # Ports
    busy = [p for p in _COMMON_DEV_PORTS if port_in_use(p)]
    demo_port = free_port()
    rows.append(
        Row(
            "Ports",
            "ok",
            ([f"In use (left alone): {', '.join(map(str, busy))}."] if busy else [])
            + [f"Free port for the demo instance: {demo_port}."],
        )
    )

    # Tools
    t_lines: list[str] = []
    t_status = "ok"
    if shutil.which("ffmpeg"):
        t_lines.append("ffmpeg found.")
    else:
        t_lines.append("ffmpeg missing: install it (brew install ffmpeg / apt install ffmpeg).")
        t_status = "stop"
    if kind == "web":
        if chromium_available():
            t_lines.append("Playwright Chromium found.")
        else:
            t_lines.append("Chromium missing: run `python -m playwright install chromium`.")
            t_status = "stop"
    if kind == "electron":
        apps = electron_apps(repo)
        exe = electron_binary(apps[0] if apps else repo)
        if exe:
            where = ", ".join(str(a.relative_to(repo)) or "." for a in apps[:4]) if apps else None
            t_lines.append(f"Electron found: {exe}" + (f" (apps: {where}; pass electron.appDir)." if where else "."))
        else:
            t_lines.append("No Electron binary in node_modules: run `npm install` in the app, or pass electron.executablePath "
                           "(or attach to a build started with --remote-debugging-port).")
            if t_status == "ok":
                t_status = "check"
    rows.append(Row("Tools", t_status, t_lines))

    order = {"ok": 0, "check": 1, "stop": 2}
    worst = max(rows, key=lambda r: order[r.status]).status
    dict_rows = [r.as_dict() for r in rows]
    return {"rows": dict_rows, "overall": worst, "demo_port": demo_port, "tell": what_to_tell(dict_rows, worst)}


def what_to_tell(rows: list[dict], worst: str) -> str:
    """What the agent says to its person before it starts anything."""
    if worst == "ok":
        return "Everything is local and in test mode. You may carry on without asking."
    items = [f"{r['name']}: {r['lines'][0] if r['lines'] else r['status']}" for r in rows if r["status"] != "ok"]
    head = (
        "STOP and ask your person before starting anything:"
        if worst == "stop"
        else "Tell your person, in a few lines, what the film will use and wait for their OK:"
    )
    return head + "\n- " + "\n- ".join(items)


def format_check(result: dict) -> str:
    mark = {"ok": "ok   ", "check": "check", "stop": "STOP "}
    out = []
    for row in result["rows"]:
        out.append(f"[{mark[row['status']]}] {row['name']}")
        out.extend(f"        {line}" for line in row["lines"])
    out.append("")
    out.append(result["tell"])
    return "\n".join(out)
