"""Small, read-mostly git helpers. Every call uses an argument list, never a shell."""

from __future__ import annotations

import subprocess
from pathlib import Path


def git(repo: Path, *args: str, check: bool = False, timeout: float = 20) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=check,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def repo_root(start: Path) -> Path | None:
    top = git(start, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def branch(repo: Path) -> str | None:
    return git(repo, "rev-parse", "--abbrev-ref", "HEAD") or None


def head_commit(repo: Path) -> str | None:
    return git(repo, "rev-parse", "HEAD") or None


def remote_url(repo: Path) -> str | None:
    return git(repo, "config", "--get", "remote.origin.url") or None


def status_lines(repo: Path) -> set[str]:
    out = git(repo, "status", "--porcelain=v1", "--untracked-files=all")
    return {line for line in out.splitlines() if line.strip()}


def user_identity(repo: Path) -> tuple[str | None, str | None]:
    return (git(repo, "config", "user.name") or None, git(repo, "config", "user.email") or None)


def changes_since(repo: Path, commit: str, paths: list[str]) -> list[dict]:
    """Commits touching ``paths`` since ``commit`` (exclusive)."""
    if not commit:
        return []
    args = ["log", "--pretty=format:%H%x1f%s%x1f%an%x1f%aI", f"{commit}..HEAD"]
    if paths:
        args += ["--", *paths]
    out = git(repo, *args)
    commits = []
    for line in out.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4:
            commits.append({"commit": parts[0], "subject": parts[1], "author": parts[2], "date": parts[3]})
    return commits


def diff_stat(repo: Path, commit: str, paths: list[str]) -> str:
    args = ["diff", "--stat", f"{commit}..HEAD"]
    if paths:
        args += ["--", *paths]
    return git(repo, *args)


def has_commit(repo: Path, commit: str) -> bool:
    return bool(git(repo, "cat-file", "-t", commit))


def add_worktree(repo: Path, ref: str, dest: Path) -> bool:
    out = subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "--detach", str(dest), ref],
        capture_output=True,
        text=True,
    )
    return out.returncode == 0


def remove_worktree(repo: Path, dest: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(dest)], capture_output=True)
