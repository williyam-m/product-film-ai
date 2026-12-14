"""Test setup: a throwaway pfa home and no product-film-ai account, so nothing reaches a server.

This runs before any test module imports ``pfa`` (the MCP server reads the config at import).
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

os.environ["PFA_HOME"] = tempfile.mkdtemp(prefix="pfa-test-home-")
os.environ["PFA_DAEMON_IDLE"] = "120"
# Never a real server on this machine: local mode needs no token, so calls would reach it.
os.environ["PFA_API_URL"] = "http://127.0.0.1:9"
for _name in ("PFA_TOKEN", "PFA_WEB_URL", "PFA_BRAND_ID", "PFA_REQUEST_ID"):
    os.environ.pop(_name, None)


def fake(prefix: str, body: str) -> str:
    """A secret-shaped test string, built at runtime so scanners do not flag this repo."""
    return prefix + body


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """An empty git repository with one commit."""
    root = tmp_path / "repo"
    root.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    (root / "README.md").write_text("# demo\n")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True, env=env)
    return root
