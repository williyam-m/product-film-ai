"""HTTP client for the product-film-ai server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from .config import Config, load_config


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class NotConfigured(ApiError):
    def __init__(self) -> None:
        super().__init__(
            401,
            "No product-film-ai token on this machine. Run `pfa login` (or `pfa install --token <token>`), "
            "or ask your person for the prompt from the Record dialog.",
            "not_configured",
        )


class Api:
    def __init__(self, cfg: Config | None = None, timeout: float = 30.0):
        self.cfg = cfg or load_config()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.cfg.token)

    def _headers(self, auth: bool = True) -> dict[str, str]:
        h = {"Accept": "application/json", "User-Agent": "pfa-agent/0.1"}
        if auth:
            if not self.cfg.token:
                raise NotConfigured()
            h["Authorization"] = f"Bearer {self.cfg.token}"
        return h

    def _url(self, path: str) -> str:
        return f"{self.cfg.api_url}/api/v1/{path.lstrip('/')}"

    @staticmethod
    def _raise(resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        try:
            body = resp.json()
            msg = body.get("detail") or body.get("error") or str(body)
            code = body.get("code")
        except ValueError:
            msg, code = resp.text[:300], None
        raise ApiError(resp.status_code, f"{resp.status_code}: {msg}", code)

    def request(self, method: str, path: str, *, auth: bool = True, timeout: float | None = None, **kw: Any) -> Any:
        try:
            with httpx.Client(timeout=timeout or self.timeout) as c:
                resp = c.request(method, self._url(path), headers=self._headers(auth), **kw)
        except httpx.HTTPError as exc:
            raise ApiError(0, f"Cannot reach the product-film-ai server at {self.cfg.api_url}: {exc}", "unreachable")
        self._raise(resp)
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    def get(self, path: str, **kw: Any) -> Any:
        return self.request("GET", path, **kw)

    def post(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.request("POST", path, json=json, **kw)

    def patch(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.request("PATCH", path, json=json, **kw)

    def upload_take(self, manifest_path: Path, footage_path: Path, poster_path: Path) -> dict:
        with open(manifest_path, "rb") as m, open(footage_path, "rb") as f, open(poster_path, "rb") as p:
            files = {
                "manifest": ("manifest.json", m, "application/json"),
                "footage": ("footage.mp4", f, "video/mp4"),
                "poster": ("poster.jpg", p, "image/jpeg"),
            }
            return self.request("POST", "takes", files=files, timeout=600)
