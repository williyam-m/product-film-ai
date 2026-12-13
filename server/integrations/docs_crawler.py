"""Crawl a docs site into sections, and judge which ones show something being done.

Works on any static docs site, and on Mintlify/GitBook/Docusaurus sites through their
``llms.txt`` / ``sitemap.xml`` when present. Only pages under the docs address are read.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from . import fetch

MAX_PAGES = 60
ACTION_VERBS = re.compile(
    r"\b(click|select|open|choose|press|type|enter|drag|upload|create|add|connect|invite|configure|enable|disable|"
    r"set up|go to|navigate|sign in|log in|run|install|deploy|send|share|record|edit|delete|export|import|toggle|fill)\b",
    re.I,
)
UI_HINTS = re.compile(r"\b(button|tab|menu|page|dialog|modal|field|settings|dashboard|sidebar|toolbar|form)\b", re.I)


@dataclass
class Section:
    page_url: str
    page_title: str
    heading: str
    anchor: str
    text: str
    order: int

    @property
    def text_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    @property
    def shows_action(self) -> bool:
        return shows_action(self.heading, self.text)


def shows_action(heading: str, text: str) -> bool:
    if len(text) < 60:
        return False
    verbs = len(ACTION_VERBS.findall(text)) + 2 * len(ACTION_VERBS.findall(heading))
    ui = len(UI_HINTS.findall(text))
    steps = len(re.findall(r"(^|\n)\s*(\d+[.)]|[-*•])\s+", text))
    return verbs >= 3 or (verbs >= 2 and (ui >= 1 or steps >= 2)) or bool(re.match(r"^(how to|create|add|set up|connect|invite)\b", heading, re.I))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def split_sections(url: str, html: str) -> list[Section]:
    # A page can hold a NUL character; PostgreSQL stores none, and it never belongs in a heading or a line.
    soup = BeautifulSoup(html.replace("\x00", ""), "html.parser")
    for t in soup(["script", "style", "nav", "header", "footer", "aside", "noscript", "svg"]):
        t.decompose()
    title = (soup.title.string.strip() if soup.title and soup.title.string else "") or url
    main = soup.find("main") or soup.find("article") or soup.body or soup
    sections: list[Section] = []
    cur_heading, cur_anchor, buf = title, "", []
    order = 0

    def flush():
        nonlocal order, buf
        text = "\n".join(x for x in buf if x).strip()
        if text:
            sections.append(Section(url, title[:300], cur_heading[:300], cur_anchor[:200], text[:8000], order))
            order += 1
        buf = []

    for el in main.find_all(["h1", "h2", "h3", "p", "li", "pre", "td"]):
        if el.name in ("h1", "h2", "h3"):
            flush()
            cur_heading = el.get_text(" ", strip=True)
            cur_anchor = el.get("id") or _slug(cur_heading)
        else:
            if el.find_parent(["li", "td"]) and el.name == "p":
                continue
            t = el.get_text(" ", strip=True)
            if el.name == "li":
                t = "- " + t
            buf.append(t)
    flush()
    return sections


def _within(base: str, url: str) -> bool:
    b, u = urlparse(base), urlparse(url)
    return u.netloc == b.netloc and u.path.startswith(b.path.rsplit("/", 1)[0] if not b.path.endswith("/") else b.path)


def discover(base: str) -> list[str]:
    """Page URLs from llms.txt or sitemap.xml, else none (fall back to crawling links)."""
    root = f"{urlparse(base).scheme}://{urlparse(base).netloc}"
    for cand in (urljoin(base if base.endswith("/") else base + "/", "llms.txt"), root + "/llms.txt"):
        try:
            r = fetch.get(cand, timeout=10)
        except fetch.FetchError:
            continue
        if r.status_code == 200 and "text/html" not in r.headers.get("content-type", ""):
            urls = re.findall(r"\((https?://[^)\s]+)\)", r.text)
            urls = [u.removesuffix(".md") for u in urls if _within(base, u)]
            if urls:
                return list(dict.fromkeys(urls))[:MAX_PAGES]
    try:
        r = fetch.get(root + "/sitemap.xml", timeout=10)
        if r.status_code == 200:
            tree = ET.fromstring(r.content)
            urls = [e.text.strip() for e in tree.iter() if e.tag.endswith("loc") and e.text]
            urls = [u for u in urls if _within(base, u)]
            if urls:
                return urls[:MAX_PAGES]
    except (fetch.FetchError, ET.ParseError):
        pass
    return []


PLATFORMS = ("docusaurus", "gitbook", "mintlify")
_ASSET_HOSTS = re.compile(r"""(?:src|href)=["'][^"']*(mintlify|mintcdn)""", re.I)


def detect_platform(html: str) -> str:
    """The docs platform a page was built with: docusaurus, gitbook, mintlify or website.

    It decides the form of the embeds (MDX for Docusaurus and Mintlify, GitBook's own embed block,
    plain HTML for any other site). Read from the generator tag, then from tell-tale markup.
    """
    head = html[:200_000]
    gen = BeautifulSoup(head, "html.parser").find("meta", attrs={"name": "generator"})
    content = str(gen.get("content", "")).lower() if gen else ""
    for name in PLATFORMS:
        if name in content:
            return name
    if 'id="__docusaurus"' in head:
        return "docusaurus"
    if _ASSET_HOSTS.search(head):
        return "mintlify"
    return "website"


@dataclass
class CrawlResult:
    sections: list[Section]
    platform: str = "website"


def crawl(base: str) -> list[Section]:
    return crawl_site(base).sections


def crawl_site(base: str) -> CrawlResult:
    pages = discover(base)
    seen: set[str] = set()
    queue = deque(pages or [base])
    sections: list[Section] = []
    platform = None
    while queue and len(seen) < MAX_PAGES:
        url = urldefrag(queue.popleft())[0]
        if url in seen:
            continue
        seen.add(url)
        try:
            r = fetch.get(url, timeout=12)
        except fetch.FetchError:
            continue
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", "text/html"):
            continue
        if platform is None:
            platform = detect_platform(r.text)
        sections.extend(split_sections(url, r.text))
        if not pages:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                nxt = urldefrag(urljoin(url, a["href"]))[0]
                if _within(base, nxt) and nxt not in seen and not re.search(r"\.(png|jpe?g|gif|svg|pdf|zip|css|js)$", nxt, re.I):
                    queue.append(nxt)
    return CrawlResult(sections, platform or "website")
