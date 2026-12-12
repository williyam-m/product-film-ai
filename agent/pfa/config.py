"""Local configuration: ``~/.pfa/config.json`` (dir 0700, file 0600).

Environment variables override the file: ``PFA_TOKEN``, ``PFA_API_URL``, ``PFA_WEB_URL``,
``PFA_BRAND_ID``. ``PFA_HOME`` moves the whole folder (useful for CI and tests).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_API_URL = "http://localhost:8010"


def pfa_home() -> Path:
    return Path(os.environ.get("PFA_HOME") or Path.home() / ".pfa")


def config_path() -> Path:
    return pfa_home() / "config.json"


@dataclass
class Config:
    token: str | None = None
    api_base_url: str = DEFAULT_API_URL
    web_base_url: str | None = None
    brand_id: str | None = None

    @property
    def web_url(self) -> str:
        return (self.web_base_url or self.api_base_url).rstrip("/")

    @property
    def api_url(self) -> str:
        return self.api_base_url.rstrip("/")


def load_config() -> Config:
    cfg = Config()
    path = config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text())
            cfg = Config(
                token=data.get("token"),
                api_base_url=data.get("apiBaseUrl") or DEFAULT_API_URL,
                web_base_url=data.get("webBaseUrl"),
                brand_id=data.get("brandId"),
            )
        except (OSError, ValueError):
            pass
    cfg.token = os.environ.get("PFA_TOKEN") or cfg.token
    cfg.api_base_url = os.environ.get("PFA_API_URL") or cfg.api_base_url
    cfg.web_base_url = os.environ.get("PFA_WEB_URL") or cfg.web_base_url
    cfg.brand_id = os.environ.get("PFA_BRAND_ID") or cfg.brand_id
    return cfg


def save_config(cfg: Config, home: Path | None = None) -> Path:
    """Write the config (folder 0700, file 0600) to ``home`` (default: this machine's pfa home)."""
    home = home or pfa_home()
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    path = home / "config.json"
    data = {
        "token": cfg.token,
        "apiBaseUrl": cfg.api_base_url,
        "webBaseUrl": cfg.web_base_url,
        "brandId": cfg.brand_id,
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({k: v for k, v in data.items() if v is not None}, fh, indent=2)
    os.chmod(path, 0o600)
    return path


def describe(cfg: Config) -> dict:
    d = asdict(cfg)
    d["token"] = f"{cfg.token[:8]}…" if cfg.token else None
    return d
