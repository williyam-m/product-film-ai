"""The `pfa` agent package this server hands out.

``install.sh`` installs the agent from the server itself (``/dist/<wheel>``), so a self-hosted
server works without anything published to PyPI, and every machine gets the agent that matches
its server. ``manage.py build_agent_wheel`` builds the wheel from ``../agent``; the Docker image
builds it at image build time.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from django.conf import settings

AGENT_SRC = Path(settings.BASE_DIR).parent / "agent"
WHEEL_NAME = re.compile(r"^product_film_ai-[0-9][0-9A-Za-z.+!]*-py3-none-any\.whl$")


class BuildError(RuntimeError):
    pass


def wheel() -> Path | None:
    """The newest agent wheel in PFA_DIST_DIR, if one was built."""
    folder = Path(settings.PFA_DIST_DIR)
    if not folder.is_dir():
        return None
    found = sorted((p for p in folder.iterdir() if WHEEL_NAME.match(p.name)), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def package_spec() -> str:
    """What install.sh passes to pip/pipx."""
    if settings.PFA_AGENT_PACKAGE:
        return settings.PFA_AGENT_PACKAGE
    w = wheel()
    if w:
        return f"product-film-ai[agent] @ {settings.PFA_PUBLIC_URL}/dist/{w.name}"
    return "product-film-ai[agent]"


def build(src: Path = AGENT_SRC, dest: Path | None = None) -> Path:
    """Build the agent wheel into ``dest`` (default PFA_DIST_DIR), replacing older builds."""
    dest = Path(dest or settings.PFA_DIST_DIR)
    if not (src / "pyproject.toml").exists():
        raise BuildError(f"No agent package at {src}.")
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / ".build"
    tmp.mkdir(exist_ok=True)
    res = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--quiet", "--wheel-dir", str(tmp), str(src)],
        capture_output=True, text=True, check=False,
    )
    built = [p for p in tmp.iterdir() if WHEEL_NAME.match(p.name)]
    if res.returncode != 0 or not built:
        raise BuildError(f"pip wheel failed: {(res.stderr or res.stdout)[-800:]}")
    for old in dest.glob("product_film_ai-*.whl"):
        old.unlink()
    out = dest / built[0].name
    built[0].replace(out)
    tmp.rmdir()
    return out
