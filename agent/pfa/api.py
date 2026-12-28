"""HTTP client for the product-film-ai server."""

from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import httpx

from .config import Config, load_config


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class NotConfigured(ApiError):
    """The server wants a token (it runs with PFA_LOCAL_MODE=false) and this machine has none."""

    def __init__(self) -> None:
        super().__init__(
            401,
            "This server asks for a token (local mode is off). Run `pfa login`, or start your own server "
            "with `scripts/local.sh`, which needs none.",
            "not_configured",
        )


class Api:
    def __init__(self, cfg: Config | None = None, timeout: float = 30.0):
        self.cfg = cfg or load_config()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        """Always: a local server needs no token, and one that does says so with a 401."""
        return True

    def _headers(self, auth: bool = True) -> dict[str, str]:
        from . import __version__

        h = {"Accept": "application/json", "User-Agent": f"pfa-agent/{__version__}"}
        if auth and self.cfg.token:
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
        except ValueError:
            raise ApiError(resp.status_code, f"{resp.status_code}: {resp.text[:300]}", None) from None
        if not isinstance(body, dict):
            raise ApiError(resp.status_code, f"{resp.status_code}: {str(body)[:300]}", None)
        code = body.get("code")
        msg = body.get("detail") or body.get("error")
        if not msg:
            # A field error: {"manifest": ["Not a valid take manifest..."], "code": "..."}
            parts = []
            for k, v in body.items():
                if k == "code":
                    continue
                text = " ".join(map(str, v)) if isinstance(v, list) else str(v)
                parts.append(f"{k}: {text}")
            msg = "; ".join(parts) or "request failed"
        elif isinstance(msg, list):
            msg = " ".join(map(str, msg))
        raise ApiError(resp.status_code, f"{resp.status_code}: {msg}", code if isinstance(code, str) else None)

    def request(self, method: str, path: str, *, auth: bool = True, timeout: float | None = None, **kw: Any) -> Any:
        try:
            with httpx.Client(timeout=timeout or self.timeout) as c:
                resp = c.request(method, self._url(path), headers=self._headers(auth), **kw)
        except httpx.HTTPError as exc:
            raise ApiError(0, f"Cannot reach the product-film-ai server at {self.cfg.api_url} ({exc}). "
                              "Start it with `scripts/local.sh`.", "unreachable")
        if resp.status_code == 401 and auth and not self.cfg.token:
            raise NotConfigured()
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

    def delete(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.request("DELETE", path, json=json, **kw)

    def path_guide(self, path_id, *, language=None, query=None, film=None, outline=False, markdown=False):
        """A shared path needs no workspace credentials. Never follow an address supplied in lesson text."""
        suffix = "md" if markdown else "json"
        url = f"{self.cfg.api_url}/learn/{path_id}/guide.{suffix}"
        params = {"lang": language, "q": query, "film": film, "outline": "1" if outline else None}
        mime = "text/markdown" if markdown else "application/json"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                r = client.get(url, headers={**self._headers(auth=False), "Accept": mime},
                               params={k: v for k, v in params.items() if v})
        except httpx.HTTPError as exc:
            raise ApiError(0, f"Cannot reach the product-film-ai server at {self.cfg.api_url} ({exc}).", "unreachable") from None
        self._raise(r)
        if r.status_code != 200 or r.headers.get("content-type", "").split(";")[0] != mime:
            raise ApiError(r.status_code, "This server did not return a learning path guide. Check the address and server version.")
        return r.text if markdown else r.json()

    def download(self, url: str, dest: Path, timeout: float = 600) -> int:
        """Save a film file (a ``/media/...`` or ``/f/...`` URL from the API) to ``dest``; returns its size.

        Only the URL's path is used, against this machine's server address: the API names files by the
        server's public address, which a machine on the same network may reach under another name.
        """
        from urllib.parse import urlsplit

        parts = urlsplit(url)
        full = f"{self.cfg.api_url}{parts.path}" + (f"?{parts.query}" if parts.query else "")
        headers = self._headers(auth=bool(self.cfg.token))
        headers["Accept"] = "*/*"
        partial = None
        size = 0
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with httpx.Client(timeout=timeout, follow_redirects=True) as c, c.stream("GET", full, headers=headers) as resp:
                if resp.status_code >= 400:
                    # Bound proxy error bodies while preserving the API's structured error code.
                    body = next(resp.iter_bytes(chunk_size=65536), b"")
                    self._raise(httpx.Response(resp.status_code, content=body))
                kind = resp.headers.get("content-type", "").partition(";")[0].strip().lower()
                if resp.status_code != 200 or kind in {"text/html", "application/json"} or (
                    parts.path.endswith("/course.zip") and kind != "application/zip"
                ):
                    raise ApiError(resp.status_code, "The server did not return the requested file.", "download_failed")
                # Rename on the same filesystem only after a complete response, including the final byte.
                with NamedTemporaryFile(dir=dest.parent, prefix=".pfa-", suffix=".part", delete=False) as fh:
                    partial = Path(fh.name)
                    for chunk in resp.iter_bytes():
                        fh.write(chunk)
                        size += len(chunk)
                length = resp.headers.get("content-length")
                if not size or (length and length.isdecimal() and not resp.headers.get("content-encoding") and size != int(length)):
                    raise ApiError(0, "The download ended early. Please retry.", "incomplete_download")
            partial.replace(dest)
            partial = None
            return size
        except httpx.HTTPError as exc:
            raise ApiError(0, f"Cannot reach the product-film-ai server at {self.cfg.api_url}: {exc}", "unreachable") from None
        except OSError as exc:
            raise ApiError(0, f"Cannot save {dest}: {exc}", "save_failed") from None
        finally:
            if partial is not None:
                partial.unlink(missing_ok=True)

    def upload_take(self, manifest_path: Path, footage_path: Path, poster_path: Path) -> dict:
        """Upload a reviewed take. The machine's default brand goes along as a hint; the manifest's
        brandId, its Record request and the repo's git remote take precedence on the server."""
        with open(manifest_path, "rb") as m, open(footage_path, "rb") as f, open(poster_path, "rb") as p:
            files = {
                "manifest": ("manifest.json", m, "application/json"),
                "footage": ("footage.mp4", f, "video/mp4"),
                "poster": ("poster.jpg", p, "image/jpeg"),
            }
            data = {"brand": str(self.cfg.brand_id)} if self.cfg.brand_id else None
            return self.request("POST", "takes", files=files, data=data, timeout=600)
