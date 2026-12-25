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
    ui = Path(__file__).parent / "assets" / "ui"
    page = f"""<!doctype html><html lang="en"><head><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Review · {esc(manifest.title)}</title>
<style>
*{{box-sizing:border-box}}
body{{font:15px/1.5 system-ui,sans-serif;color:#29292c;margin:0;padding:clamp(16px,4vw,48px);overflow-wrap:anywhere;
background:radial-gradient(ellipse at top left,#ffcdce,transparent 70%) 0 0/100% 560px no-repeat,
linear-gradient(#ffe6d0,#faf9f8) 0 0/100% 560px no-repeat #faf9f8}}
main{{max-width:1000px;margin:auto}}
h1,h2{{font-weight:760;letter-spacing:-.04em;line-height:1.12}}
h1{{font-size:clamp(28px,4vw,44px);margin:16px 0}}
h2{{margin:30px 0 16px}}
.k{{color:#9b371e;text-transform:uppercase;letter-spacing:.06em;font-size:12px;font-weight:600}}
video{{width:100%;display:block;border-radius:18px;background:#101014;padding:8px}}
table{{width:100%;border-collapse:collapse;background:white;border-radius:16px}}
td,th{{padding:12px;border-bottom:1px solid #edecee;text-align:left;vertical-align:top}}
th{{font-size:12px;color:#636267;text-transform:uppercase}}
.mono{{font:13px ui-monospace,Menlo,monospace}}
.cap,li span{{color:#636267;font-size:13px}}
ul{{list-style:none;padding:0}}
li,.verdict{{background:white;border:1px solid #23232a1a;border-radius:14px;padding:14px 18px;margin:8px 0}}
li.warn{{background:#fff0db}}
li span{{float:right}}
.verdict{{margin:20px 0;font-size:17px}}
.ok{{background:#e1f7eb;color:#13563f}}
.fail{{background:#ffedec;color:#982c30}}
@media(max-width:580px){{
table,tr,td{{display:block}}
tr{{display:grid;grid-template-columns:1fr auto auto;gap:10px;padding:14px;border-bottom:1px solid #edecee}}
tr:first-child{{display:none}}
td{{padding:0;border:none}}
td:nth-child(2){{grid-row:2;grid-column:1/-1}}
td:last-child:after{{content:' steps'}}
}}
{(ui / "slider.css").read_text()}
{(ui / "media.css").read_text()}
</style></head><body><main>
<div class=k>product-film-ai · local review</div><h1>{esc(manifest.title)}</h1>
<p>{len(manifest.beats)} lines · {sum(len(b.steps) for b in manifest.beats)} steps · {manifest.footage_duration:.1f}s of footage ·
{manifest.persona_swaps} persona swap(s) · {manifest.guard.blocked} outbound request(s) blocked</p>
{verdict}
<div><video src="footage.mp4" playsinline controls poster="poster.jpg" aria-label="Raw footage"></video></div>
<script type="module">
{(ui / "media.js").read_text()}
bindMedia(document.querySelector("video"));
</script>
<p class=cap>Raw footage. The server adds the voice, cursor, zoom, captions, cards and music.</p>
<h2>Lines</h2><table><tr><th>Beat</th><th>Narration</th><th>Footage</th><th>Steps</th></tr>{rows}</table>
<h2>Checks</h2><ul>{checks}</ul>
{"<h2>Secret scan findings</h2><ul>" + found + "</ul>" if found else ""}
<p class=cap>This page stays on your machine as a record of what was sent.</p>
</main></body></html>"""
    path.write_text(page)
    return path
