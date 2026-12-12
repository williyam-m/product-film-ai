"""The local review page: what the take shows and says, every check, and the code."""

from __future__ import annotations

import html
from pathlib import Path

from .manifest import Manifest


def write_review_page(path: Path, manifest: Manifest, findings: list[dict], blocking: list[str]) -> Path:
    esc = html.escape
    rows = "".join(
        f"<tr><td class=mono>{esc(b.id)}</td><td>{esc(b.say)}"
        + (f"<div class=cap>caption: {esc(b.caption)}</div>" if b.caption else "")
        + f"</td><td class=mono>{b.footage_duration:.1f}s</td><td class=mono>{len(b.steps)}</td></tr>"
        for b in manifest.beats
    )
    checks = "".join(
        f"<li class={esc(c.status)}><b>{esc(c.name)}</b> <span>{esc(c.status)}</span><div>{esc(c.detail)}</div></li>"
        for c in manifest.checks
    )
    found = "".join(
        f"<li class=fail><b>{esc(f['kind'])}</b> in {esc(f['where'])} <span class=mono>{esc(f['hint'])}</span></li>"
        for f in findings
    )
    verdict = (
        f"<div class='verdict ok'>Clean. Confirmation code <b class=mono>{esc(manifest.confirmation_code)}</b></div>"
        if not blocking
        else "<div class='verdict fail'>Blocked: " + esc("; ".join(blocking)) + "</div>"
    )
    page = f"""<!doctype html><html><head><meta charset=utf-8><title>Review · {esc(manifest.title)}</title>
<style>
body{{font-family:Avenir,'Avenir Next',ui-sans-serif,system-ui,sans-serif;background:#f5f5ee;color:#16140f;margin:0;padding:40px}}
main{{max-width:1040px;margin:0 auto}} h1{{font-family:'Source Serif 4',Georgia,serif;font-weight:500;font-size:40px;margin:0 0 4px}}
.k{{color:#fb651e;text-transform:uppercase;letter-spacing:.08em;font-size:12px;font-weight:700}}
video{{width:100%;border-radius:10px;background:#000;margin:20px 0}} table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e6e4dc}}
td,th{{padding:10px 12px;border-bottom:1px solid #eeece4;text-align:left;vertical-align:top}} th{{font-size:12px;color:#8a8575;text-transform:uppercase}}
.mono{{font-family:ui-monospace,Menlo,monospace;font-size:13px}} .cap{{color:#8a8575;font-size:13px}}
ul{{list-style:none;padding:0}} li{{background:#fff;border:1px solid #e6e4dc;border-left:4px solid #7ed385;padding:10px 12px;margin:6px 0}}
li.warn{{border-left-color:#f0be5a}} li.fail{{border-left-color:#d0021b}} li span{{float:right;color:#8a8575}}
.verdict{{padding:14px 16px;border-radius:8px;margin:20px 0;font-size:18px}} .ok{{background:#e8f6ea}} .fail{{background:#fde8e8}}
</style></head><body><main>
<div class=k>product-film-ai · local review</div><h1>{esc(manifest.title)}</h1>
<p>{len(manifest.beats)} lines · {sum(len(b.steps) for b in manifest.beats)} steps · {manifest.footage_duration:.1f}s of footage ·
{manifest.persona_swaps} persona swap(s) · {manifest.guard.blocked} outbound request(s) blocked</p>
{verdict}
<video src="footage.mp4" controls poster="poster.jpg"></video>
<p class=cap>Raw footage. The server adds the voice, cursor, zoom, captions, cards and music.</p>
<h2>Lines</h2><table><tr><th>Beat</th><th>Narration</th><th>Footage</th><th>Steps</th></tr>{rows}</table>
<h2>Checks</h2><ul>{checks}</ul>
{"<h2>Secret scan findings</h2><ul>" + found + "</ul>" if found else ""}
<p class=cap>This page stays on your machine as a record of what was sent.</p>
</main></body></html>"""
    path.write_text(page)
    return path
