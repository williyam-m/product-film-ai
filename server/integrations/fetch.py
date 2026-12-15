"""Outbound HTTP for brand reading, docs crawling and webhooks, with SSRF protection.

Private, loopback and link-local addresses are refused unless ``PFA_ALLOW_PRIVATE_FETCH``
is on (local development). Redirects are followed by hand so each hop is checked.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
from django.conf import settings

MAX_BYTES = 5 * 1024 * 1024
UA = "product-film-ai/0.1 (+https://github.com/williyam-m/product-film-ai)"


class FetchError(RuntimeError):
    pass


def _check_host(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise FetchError(f"Only http(s) URLs are fetched: {url}")
    if settings.PFA_ALLOW_PRIVATE_FETCH:
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        raise FetchError(f"Cannot resolve {p.hostname}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise FetchError(f"Refusing to fetch a private address ({p.hostname}).")


def get(url: str, timeout: float = 15.0, max_redirects: int = 5) -> httpx.Response:
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": UA}) as c:
        for _ in range(max_redirects + 1):
            _check_host(url)
            with c.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise FetchError("Response too large.")
                # iter_bytes() already decoded gzip/br: drop the encoding headers or httpx decodes it twice.
                headers = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "content-length")]
                return httpx.Response(r.status_code, headers=headers, content=body, request=r.request)
    raise FetchError("Too many redirects.")


def post_json(url: str, payload: dict, timeout: float = 10.0) -> int:
    _check_host(url)
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": UA}) as c:
        return c.post(url, json=payload).status_code
