"""App notes: how to start each app for a film, kept in the repo's ``.pfa`` folder.

``.pfa/apps/<app>.md`` is committed and shared with the team's agents; ``.pfa/local/<app>.md``
stays on this machine. Notes never go to the server and are refused if they look like they
hold a secret.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import gitutil
from .secrets import SecretScanner

APP_KEY = re.compile(r"^[a-z0-9._-]{1,40}$")
MAX_BYTES = 8 * 1024


class NoteError(ValueError):
    pass


def _root(repo_dir: str | None) -> Path:
    p = Path(repo_dir or Path.cwd()).expanduser().resolve()
    return gitutil.repo_root(p) or p


def list_notes(repo_dir: str | None = None, app_key: str | None = None) -> list[dict]:
    root = _root(repo_dir)
    out = []
    for keep in ("apps", "local"):
        folder = root / ".pfa" / keep
        if not folder.exists():
            continue
        for f in sorted(folder.glob("*.md")):
            if app_key and f.stem != app_key:
                continue
            out.append({"app": f.stem, "keep": "repo" if keep == "apps" else "local", "path": str(f.relative_to(root)),
                        "body": f.read_text(errors="ignore")[:MAX_BYTES]})
    return out


def save_note(app_key: str, body: str, keep: str = "repo", repo_dir: str | None = None) -> Path:
    if not APP_KEY.match(app_key or ""):
        raise NoteError("appKey: lowercase letters, digits, '.', '_' or '-', up to 40 characters.")
    if keep not in ("repo", "local"):
        raise NoteError("keep is 'repo' or 'local'.")
    data = (body or "").strip()
    if not data:
        raise NoteError("The note is empty.")
    if len(data.encode()) > MAX_BYTES:
        raise NoteError("A note is at most 8 KB.")
    root = _root(repo_dir)
    findings = SecretScanner.for_repo(root).scan(data, "note")
    if findings:
        raise NoteError(
            "Not written: the note looks like it holds a secret ("
            + ", ".join(sorted({f.kind for f in findings}))
            + "). Use variable names like $env:NAME, never values."
        )
    folder = root / ".pfa" / ("apps" if keep == "repo" else "local")
    folder.mkdir(parents=True, exist_ok=True)
    gi = root / ".pfa" / ".gitignore"
    if not gi.exists():
        gi.write_text("local/\n")
    readme = root / ".pfa" / "README.md"
    if not readme.exists():
        readme.write_text(
            "# .pfa\n\nWritten by product-film-ai's coding-agent tools.\n\n"
            "- `apps/<app>.md`: how to start each app for a film. Review changes like build scripts.\n"
            "- `local/`: this machine only (review pages, private notes). Ignored by git.\n"
        )
    path = folder / f"{app_key}.md"
    path.write_text(data + "\n")
    return path
