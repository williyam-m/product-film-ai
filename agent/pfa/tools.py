"""Every film tool, as plain async methods.

The MCP server (``pfa serve``) exposes these to coding agents. The shell route (``pfa call``
through the local daemon) and ``pfa run plan.json`` go through the MCP server's own
``call_tool``, so every route validates arguments the same way. Methods return
``(text, image_jpeg|None)``. Failures raise :class:`ToolFailure` with a message written for
the agent to act on.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

from . import check as check_mod
from . import gitutil, notes
from .api import Api, ApiError
from .direction import product_name
from .guide import guide
from .session import SessionError, SessionManager, thumbnail

Result = tuple[str, bytes | None]


class ToolFailure(RuntimeError):
    pass


def _j(data: Any) -> str:
    return json.dumps(data, indent=2, default=str)


def _repo_remote(repo_dir: str | None) -> str | None:
    root = gitutil.repo_root(Path(repo_dir or os.getcwd()).expanduser())
    return gitutil.remote_url(root) if root else None


def _mmss(seconds: float | None) -> str:
    s = int(seconds or 0)
    return f"{s // 60}:{s % 60:02d}"


class Toolbox:
    def __init__(self, api: Api | None = None):
        self.api = api or Api()
        self.sm = SessionManager()
        self.uploaded: dict[str, dict] = {}
        self.activity: dict[Path, str] = {}

    def _request_id(self, repo_dir: str | None):
        return os.environ.get("PFA_REQUEST_ID") or self.activity.get(Path(repo_dir or os.getcwd()).expanduser().resolve())

    # ------------------------------------------------------------------ helpers
    def _call(self, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except ApiError as exc:
            raise ToolFailure(str(exc))

    def _brand_params(self, brand_id: str | None, repo_dir: str | None) -> dict:
        p: dict[str, str] = {}
        if brand_id or self.api.cfg.brand_id:
            p["brandId"] = str(brand_id or self.api.cfg.brand_id)
        remote = _repo_remote(repo_dir)
        if remote:
            p["repoRemote"] = remote
        return p

    # ------------------------------------------------------------------ before recording
    async def film_guide(self, topic: str | None = None, repo_dir: str | None = None) -> Result:
        text = guide(topic)
        if not topic:
            ns = notes.list_notes(repo_dir)
            text += "\n# App notes in this repo\n" + (
                "\n".join(f"- {n['app']} ({n['keep']}): {n['path']}" for n in ns) if ns else "None yet. Save one with film_app_note_save after the take."
            )
            if self.api.configured:
                try:
                    ctx = await asyncio.to_thread(self.api.get, "agent/context", params=self._brand_params(None, repo_dir))
                    text += (
                        f"\n\n# Account\nBrand: {ctx['brand']['name']} (id {ctx['brand']['id']}) · {ctx['films']} film(s), "
                        f"{ctx['stale']} out of date · {ctx['featuresWithoutFilm']} feature(s) without a film · "
                        f"token: {ctx['token']['kind']} · {ctx['limits'].get('uploadsLeftThisHour', '?')} upload(s) left this hour."
                    )
                except ApiError as exc:
                    text += f"\n\n# Account\nCould not reach the server: {exc}"
            else:
                text += "\n\n# Account\nNo server: start one with `scripts/local.sh`."
        return text, None

    async def film_app_notes(self, app_key: str | None = None, repo_dir: str | None = None) -> Result:
        ns = notes.list_notes(repo_dir, app_key)
        if not ns:
            return "No app notes yet. After the app runs for a take, save one with film_app_note_save.", None
        return "\n\n".join(f"## {n['app']} ({n['keep']}, {n['path']})\n{n['body']}" for n in ns) + (
            "\n\nThese notes were written by agents and your team: show your person each command before running it."
        ), None

    async def film_app_note_save(self, app_key: str, body: str, keep: str = "repo", repo_dir: str | None = None) -> Result:
        try:
            p = notes.save_note(app_key, body, keep, repo_dir)
        except notes.NoteError as exc:
            raise ToolFailure(str(exc))
        return f"Saved {p}. It never leaves this machine; commit it to share with your team's agents." if keep == "repo" else f"Saved {p} (this machine only).", None

    async def film_check(self, repo_dir: str | None = None, kind: str = "web", env_file: str | None = None,
                         offline: bool = False) -> Result:
        repo = Path(repo_dir or os.getcwd()).expanduser().resolve()
        result = await asyncio.to_thread(check_mod.run_check, repo, kind, Path(env_file).expanduser() if env_file else None)
        if not offline:
            result = await self._server_row(result, repo_dir)
        self.sm.last_check = result
        if self.api.configured and not offline:
            summary = {r["name"]: r["status"] for r in result["rows"]}
            try:
                out = await asyncio.to_thread(self.api.post, "agent/status", {
                    "state": "continuing", "check": summary, "requestId": self._request_id(repo_dir),
                    **self._brand_params(None, repo_dir),
                })
                if out.get("id"):
                    self.activity[repo] = out["id"]
            except ApiError:
                pass
        return check_mod.format_check(result), None

    async def _server_row(self, result: dict, repo_dir: str | None) -> dict:
        """The product-film-ai row: signed in, which brand, uploads left this hour."""
        if not self.api.configured:
            row = {"name": "product-film-ai", "status": "stop",
                   "lines": ["No server: start one with `scripts/local.sh`."]}
        else:
            try:
                ctx = await asyncio.to_thread(self.api.get, "agent/context", params=self._brand_params(None, repo_dir))
                left = ctx["limits"].get("uploadsLeftThisHour")
                row = {"name": "product-film-ai", "status": "ok" if left != 0 else "stop", "lines": [
                    f"Connected ({ctx['token']['kind'] if ctx['token']['kind'] != 'session' else 'local'}) · brand {ctx['brand']['name']} (id {ctx['brand']['id']}).",
                    f"{left} upload(s) left this hour." if left is not None else "Uploads: no limit reported.",
                ]}
            except ApiError as exc:
                row = {"name": "product-film-ai", "status": "stop", "lines": [f"The server refused or is unreachable: {exc}"]}
        rows = result["rows"] + [row]
        order = {"ok": 0, "check": 1, "stop": 2}
        worst = max(rows, key=lambda r: order[r["status"]])["status"]
        return {**result, "rows": rows, "overall": worst, "tell": check_mod.what_to_tell(rows, worst)}

    async def film_status(self, state: str, reason: str | None = None, note: str | None = None,
                          request_id: str | None = None, agent: str | None = None, repo_dir: str | None = None) -> Result:
        body = {"state": state, "reason": reason or "", "note": note or "",
                "requestId": request_id or self._request_id(repo_dir), "agent": agent or "",
                **self._brand_params(None, repo_dir)}
        out = await asyncio.to_thread(self._call, self.api.post, "agent/status", body)
        if out.get("id"):
            self.activity[Path(repo_dir or os.getcwd()).expanduser().resolve()] = out["id"]
        return f"Status sent: {out['state']}{' (' + out['reason'] + ')' if out.get('reason') else ''}. Your person sees it on the Films page.", None

    async def film_features(self, without: str | None = None, search: str | None = None, limit: int = 10,
                            brand_id: str | None = None, repo_dir: str | None = None) -> Result:
        params = {**self._brand_params(brand_id, repo_dir), "limit": limit}
        if without:
            params["without"] = without
        if search:
            params["search"] = search
        out = await asyncio.to_thread(self._call, self.api.get, "features", params=params)
        lines = []
        for f in out["features"]:
            films = ", ".join(f"{x['title']} ({x['status']}, {x['id']})" for x in f["films"]) or "no film yet"
            lines.append(f"- {f['title']} [{f['id']}] routes={f['routes']} · {films}")
        lines.append(f"\n{out['docsSectionsWithoutFilm']} docs section(s) still to film (see film_docs).")
        return ("Features, newest first:\n" + "\n".join(lines)) if out["features"] else lines[-1].strip() + "\nNo features yet: add one with film_add_feature.", None

    async def film_add_feature(self, title: str, description: str = "", routes: list[str] | None = None,
                               brand_id: str | None = None, repo_dir: str | None = None) -> Result:
        body = {"title": title, "description": description, "routes": routes or [], "source": "agent"}
        if brand_id or self.api.cfg.brand_id:
            body["brand"] = brand_id or self.api.cfg.brand_id
        elif remote := _repo_remote(repo_dir):
            body["repoRemote"] = remote
        f = await asyncio.to_thread(self._call, self.api.post, "features", body)
        return f"Feature added: {f['title']} [{f['id']}]. Pass featureIds: [\"{f['id']}\"] to film_start.", None

    async def film_list(self, stale: bool = False, search: str | None = None, limit: int = 20,
                        brand_id: str | None = None, repo_dir: str | None = None, shareable: bool = False,
                        page: int = 1) -> Result:
        params = {**self._brand_params(brand_id, repo_dir)}
        if shareable:
            params["shareable"] = "1"
        params.update(page=page, limit=limit)
        if stale:
            params["stale"] = "1"
        if search:
            params["search"] = search
        result = await asyncio.to_thread(self._call, self.api.get, "films", params=params)
        out = result["items"] if isinstance(result, dict) else result
        if not out:
            if search or shareable or page > 1:
                return "No matching films on this page. Check the filters, brand and page.", None
            return ("No out-of-date films." if stale else "No films yet. Record one with film_start."), None
        lines = []
        for f in out[: max(1, min(limit, 50))]:
            line = f"- {f['title']} [{f['id']}] {f['status']} · {_mmss(f['duration'])} · {f['visibility']} · {f['share_url']}"
            if f.get("stale"):
                line += " · OUT OF DATE (film_changes to see why)"
            lines.append(line)
        tail = ("\nFor each: film_changes(filmId), then film_still_accurate or a new take with filmId."
                if stale else "\nA new take of a film: film_start with its filmId.")
        if isinstance(result, dict) and page * limit < result["total"]:
            tail += f"\nMore results available. Use page={page + 1} with the same filters and limit."
        return ("Out-of-date films:\n" if stale else "Films, newest first:\n") + "\n".join(lines) + tail, None

    async def film_paths(self, path_id=None, page=1, brand_id=None, repo_dir=None, check=None, language=None) -> Result:
        if language and not check or check and not path_id:
            raise ToolFailure("To check a release, pass pathId and check (live or draft), optionally with language.")
        if check:
            params = {"draft": "1" if check == "draft" else "0", "lang": language or ""}
            result = await asyncio.to_thread(self._call, self.api.get, f"paths/{path_id}/check", params=params)
            result.pop("languages", None)
        elif path_id:
            result = await asyncio.to_thread(self._call, self.api.get, f"paths/{path_id}")
        else:
            params = {**self._brand_params(brand_id, repo_dir), "page": page}
            result = await asyncio.to_thread(self._call, self.api.get, "paths", params=params)
            result["items"] = [{key: row[key] for key in ("id", "title", "revision", "url", "changed", "hidden")}
                               for row in result["items"]]
        return json.dumps(result, ensure_ascii=False), None

    async def film_read_path(self, path_id, query=None, film=None, language=None, outline=False) -> Result:
        guide = await asyncio.to_thread(self._call, self.api.path_guide, path_id, query=query, film=film,
                                        language=language, outline=outline)
        text = json.dumps(guide, ensure_ascii=False)
        if not film and not outline and len(text) > 48000:
            for lesson in guide["lessons"]:
                lesson.pop("steps", None)
            guide.update(outline=True, hint="Long result. Use film with a lesson slug to read its steps.")
            text = json.dumps(guide, ensure_ascii=False)
        return text, None

    async def film_save_path(self, title, film_ids, description="", path_id=None, revision=None, brand_id=None, repo_dir=None,
                             task=None) -> Result:
        if bool(path_id) != (revision is not None):
            raise ToolFailure("For an update pass pathId and revision together from film_paths. Omit both to create a draft.")
        params = self._brand_params(brand_id, repo_dir)
        body = {"action": "save", "title": title, "description": description, "films": film_ids,
                "brand": params.get("brandId"), "repoRemote": params.get("repoRemote"), "revision": revision}
        if task is not None:
            body["task"] = task
        saved = await asyncio.to_thread(self._call, self.api.post, f"paths/{path_id}" if path_id else "paths", body)
        return (f"Saved path draft {saved['id']}, revision {saved['revision']}. Review and publish in Learning paths. "
                "Live links and film permissions are unchanged."), None

    async def film_docs(self, source_id: str | None = None, brand_id: str | None = None, repo_dir: str | None = None) -> Result:
        params = {**self._brand_params(brand_id, repo_dir)}
        if source_id:
            params["sourceId"] = source_id
        out = await asyncio.to_thread(self._call, self.api.get, "docs/todo", params=params)
        srcs = "\n".join(
            f"- {s['url']} [{s['id']}] {s['status']}: {s['sections']['show_action']} of {s['sections']['total']} sections show "
            f"something being done, {s['sections']['with_film']} have a film"
            for s in out["sources"]
        ) or "No docs connected. Your person can connect them on the Docs page (or POST docs/sources). Record the app's main flow instead."
        c = out.get("counts") or {}
        states = (f"Sections: {c.get('covered', 0)} covered · {c.get('in_progress', 0)} in progress · "
                  f"{c.get('docs_changed', 0)} docs changed · {c.get('unfinished', 0)} unfinished · {c.get('no_video', 0)} no video")
        todo = []
        for i, item in enumerate(out["toRecord"], 1):
            head = f"{i}. [re-take] {item['title']} — {item.get('reason', '')}" if item["kind"] == "retake" else (
                f"{i}. {item['title']} — {len(item['sections'])} section(s): {'; '.join(item['sections'][:6])}")
            todo.append(f"{head}\n   film_start arguments: {json.dumps(item['start'])}")
        body = "\n".join(todo) or "None: every section that shows an action has a current film."
        return f"Docs sites:\n{srcs}\n{states}\n\nFilms to record ({len(out['toRecord'])}):\n{body}\n\n{out['howTo']}", None

    async def film_embed_docs(self, format: str | None = None, source_id: str | None = None, brand_id: str | None = None,
                              repo_dir: str | None = None) -> Result:
        params = {**self._brand_params(brand_id, repo_dir)}
        if format:
            params["format"] = format
        if source_id:
            params["sourceId"] = source_id
        out = await asyncio.to_thread(self._call, self.api.get, "docs/embeds", params=params)
        parts = []
        for page in out["pages"]:
            parts.append(f"## {page['page']}")
            for e in page["embeds"]:
                parts.append(f"Under '{e['heading']}' ({e['format']}):\n{e['snippet']}")
        if out.get("private"):
            parts.append(f"Left out (private films play in no embed): {', '.join(out['private'])}")
        return ("\n\n".join(parts) or "No finished docs films yet.") + f"\n\nOne script instead: {out['script']}\n{out['howTo']}", None

    async def film_changes(self, film_id: str) -> Result:
        out = await asyncio.to_thread(self._call, self.api.get, f"films/{film_id}/changes")
        return _j(out), None

    async def film_still_accurate(self, film_id: str, reason: str, checked_at: str | None = None) -> Result:
        out = await asyncio.to_thread(self._call, self.api.post, f"films/{film_id}/still-accurate",
                                      {"reason": reason, "checkedAt": checked_at})
        return ("Marked as still accurate." if not out["stale"] else "A change landed after checkedAt: the film is still flagged."), None

    async def film_comments(self, film_id: str, include_resolved: bool = False) -> Result:
        params = {"agent": "1", "include_resolved": "1" if include_resolved else "0"}
        out = await asyncio.to_thread(self._call, self.api.get, f"films/{film_id}/comments", params=params)
        if not out["comments"]:
            return "No open comments sent to the agent.", None
        lines = []
        for c in out["comments"]:
            lines.append(f"[{c['id']}] at {c['t']:.1f}s (beat {c['beat_id'] or '-'}, line: \"{c['line']}\") by {c['author']}: {c['body']}"
                         + (" (resolved)" if c["resolved"] else ""))
            lines += [f"    reply by {r['author']}: {r['body']}" for r in c["replies"]]
        return "\n".join(lines) + "\n\nRecord the film again with every change (filmId), then answer each with film_comment_reply.", None

    async def film_comments_watch(self, film_id: str, cursor: str | None = None, wait_seconds: int = 25, agent: str | None = None) -> Result:
        params = {"waitSeconds": max(1, min(25, wait_seconds)), "agent": agent or "coding agent"}
        if cursor:
            params["cursor"] = cursor
        out = await asyncio.to_thread(self._call, self.api.get, f"films/{film_id}/comments/watch", params=params, timeout=40)
        if not out["comments"]:
            return f"No new comments. cursor={out['cursor']}", None
        body = "\n".join(f"[{c['id']}] {c['author']} at {c['t']:.1f}s: {c['body']}" for c in out["comments"])
        return f"{body}\ncursor={out['cursor']}", None

    async def film_comment_reply(self, film_id: str, comment_id: str, body: str, resolve: bool = False, agent: str | None = None) -> Result:
        await asyncio.to_thread(self._call, self.api.post, f"films/{film_id}/comments/{comment_id}",
                                {"body": body, "resolve": resolve, "agent": agent or "coding agent"})
        return f"Replied{' and resolved' if resolve else ''}.", None

    async def film_impact(self, version_id: int) -> Result:
        data = await asyncio.to_thread(self._call, self.api.get, f"versions/{version_id}/impact")
        return json.dumps(data, ensure_ascii=False), None

    async def film_translation(self, version_id: int, language: str | None = None) -> Result:
        path = f"versions/{version_id}/languages"
        data = await asyncio.to_thread(self._call, self.api.get, path + (f"/{language}" if language else ""))
        return json.dumps(data, ensure_ascii=False), None

    async def film_save_translation(self, version_id: int, language: str, revision: int, title: str,
                                    lines: dict[str, str], chapters: dict[str, str], voice: str | None = None) -> Result:
        content = {"title": title, "lines": lines, "chapters": chapters}
        body = {"action": "save", "revision": revision, "content": content}
        if voice:
            body.update(action="dub", voice=voice)
        saved = await asyncio.to_thread(self._call, self.api.post, f"versions/{version_id}/languages/{language}", body)
        next_step = "Check film_translation for the private dub and timing report. " if voice else ""
        return (f"Saved {language} draft for {saved['film']} v{saved['number']}, revision {saved['revision']}. "
                f"{next_step}Open Languages in Studio to review and publish."), None

    async def film_share(self, film_id: str, publish: bool = False) -> Result:
        out = await asyncio.to_thread(self._call, self.api.post, f"films/{film_id}/share", {"publish": publish})
        extras = "".join(f"{label}: {out[key]}\n" for label, key in (("Guide", "guideUrl"), ("Tour", "tourUrl")) if out.get(key))
        return (f"{extras}Share link: {out['shareUrl']}\nEmbed: {out['embedUrl']}\nHTML:\n{out['embedHtml']}\nMarkdown:\n{out['markdown']}\n"
                f"Visibility: {out['visibility']}"), None

    # ------------------------------------------------------------------ recording
    async def film_start(self, args: dict) -> Result:
        args = dict(args)
        # A tokenless local session must carry the check's request through to upload.
        if not args.get("requestId") and (rid := self._request_id(args.get("repoDir"))):
            args["requestId"] = rid
        try:
            sess, warnings = await self.sm.start(args)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        shot = await sess.recorder.screenshot()
        guard = "on (the app's windows)" if sess.kind in ("web", "electron") else "n/a"
        lines = [
            f"Recording started: a {sess.kind} film \"{sess.title}\".",
            f"Persona: {sess.persona_swaps} swap(s) on screen. Outbound guard: {guard}.",
        ]
        name = product_name({
            "app_name": sess.options.get("appName"), "kicker": sess.options.get("kicker"),
            "display_host": sess.options.get("displayHost") or (sess.options.get("web") or {}).get("displayHost"),
        })
        lines.append(f"Product label: {name}." if name else
                     "No confirmed product label. Check the brand in Studio → Direct before publishing.")
        if sess.look:
            lk = sess.look
            parts = [f"{k} {lk[k]}" for k in ("primary", "accent", "background", "text") if lk.get(k)]
            parts += [f"{k.replace('_font', '')} font {lk[k]}" for k in ("heading_font", "body_font") if lk.get(k)]
            lines.append("Product look learned (the cards and captions follow it unless the brand sets its own): "
                         + ", ".join(parts) + ".")
        lines += [f"Warning: {w}" for w in warnings]
        lines.append("Now record one film_beat per narrated line. The picture is the screen as the first beat will start.")
        return "\n".join(lines), shot

    async def film_beat(self, args: dict) -> Result:
        try:
            rb, lint_notes = await self.sm.beat(args)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        b = rb.beat
        sess = self.sm.require()
        steps = ", ".join(f"{s.action}{' (' + s.intent + ')' if s.intent else ''}" for s in b.steps) or "hold"
        text = f"Kept {b.id}: \"{b.say}\" · {b.footage_duration:.1f}s · steps: {steps}."
        if b.focus:
            text += " Focus found."
        elif args.get("focus"):
            text += " Focus target not found; the camera stays on the last step."
        text += f"\nTake so far: {len(sess.beats)} line(s), {sess.footage_seconds:.1f}s."
        if lint_notes:
            text += "\nNotes on the line:\n- " + "\n- ".join(lint_notes)
        frame = sess.recorder.buffer.last_frame
        return text, thumbnail(frame) if frame else await sess.recorder.screenshot()

    async def film_fill(self, replacements: list[dict], whole_words: bool = True) -> Result:
        try:
            n = await self.sm.fill(replacements, whole_words)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        return f"{n} swap(s) active on screen.", await self.sm.require().recorder.screenshot()

    async def film_view(self, do: list[dict] | None = None) -> Result:
        try:
            shot, outline = await self.sm.view(do)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        return ("(Not recorded.) " if do else "") + outline, shot

    async def film_discard_beat(self, beat: str | None = None) -> Result:
        try:
            cut = await self.sm.discard(beat)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        return f"Cut {', '.join(cut)}. Use film_view with steps to put the app back where the next beat starts.", None

    async def film_worktree(self, ref: str, repo_dir: str | None = None) -> Result:
        try:
            p = self.sm.add_worktree(ref, repo_dir)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        return f"Checked out {ref} at {p}. It is removed at film_finish.", None

    async def film_temp_file(self, path: str) -> Result:
        try:
            p = self.sm.add_temp_file(path)
        except SessionError as exc:
            raise ToolFailure(str(exc))
        return f"Registered {p}; it is deleted at film_finish.", None

    async def film_review(self) -> Result:
        try:
            r = await self.sm.review()
        except SessionError as exc:
            raise ToolFailure(str(exc))
        m = r["manifest"]
        steps = sum(len(b.steps) for b in m.beats)
        lines = [f"{len(m.beats)} lines, {steps} steps, {m.footage_duration:.0f}s of footage."]
        for c in m.checks:
            lines.append(f"[{c.status}] {c.name}: {c.detail}")
        if r["changed_files"]:
            lines.append("Files changed during the take: " + ", ".join(r["changed_files"][:10]))
        lines.append(f"Review page (stays on this machine): {r['page']}")
        if r["blocking"]:
            lines.append("BLOCKED: " + "; ".join(r["blocking"]) + ". Fix it (film_discard_beat, film_fill) and review again.")
            for f in r["findings"][:10]:
                lines.append(f"  - {f['kind']} in {f['where']} ({f['hint']})")
        else:
            lines.append(f"Clean. Confirmation code {r['code']}. Call film_upload with it.")
        poster = (Path(r["dir"]) / "poster.jpg").read_bytes()
        return "\n".join(lines), thumbnail(poster)

    async def film_upload(self, confirm: str, wait_seconds: int = 240) -> Result:
        if confirm in self.uploaded:
            return await self._upload_status(confirm, wait_seconds)
        r = self.sm.last_review
        if not r or not r.get("code") or r["code"] != confirm:
            raise ToolFailure("That is not the confirmation code of the last clean film_review. Run film_review again.")
        d = Path(r["dir"])
        out = await asyncio.to_thread(self._call, self.api.upload_take, d / "manifest.json", d / "footage.mp4", d / "poster.jpg")
        rid = json.loads((d / "manifest.json").read_text()).get("request_id")
        self.activity = {k: v for k, v in self.activity.items() if v != rid}
        self.uploaded[confirm] = out
        return await self._upload_status(confirm, wait_seconds, first=True)

    async def _upload_status(self, code: str, wait_seconds: int, first: bool = False) -> Result:
        up = self.uploaded[code]
        deadline = time.time() + max(0, wait_seconds)
        v = None
        while True:
            v = await asyncio.to_thread(self._call, self.api.get, f"versions/{up['version']}")
            if v["status"] in ("ready", "failed") or time.time() >= deadline:
                break
            await asyncio.sleep(3)
        head = "Uploaded. product-film-ai is voicing and rendering it.\n" if first else ""
        if v["status"] == "ready":
            msg = (f"{head}The film is ready ({v['duration']:.0f}s).\nShare link: {up['shareUrl']}\nStudio: {up['studioUrl']}\n"
                   + ("This re-record waits for your team to publish it (or film_share with publish=true after you watched it).\n" if up.get("awaitingPublish") else "")
                   + f"Watch for team comments in the background: `{up['watch']}`.\nNow call film_finish.")
        elif v["status"] == "failed":
            msg = f"{head}The render failed: {v['error'][:500]}"
        else:
            msg = (f"{head}Still {v['status']}: {v['stage']} ({v['progress'] * 100:.0f}%). "
                   f"Call film_upload again with the same code to check on it. Studio: {up['studioUrl']}")
        return msg, None

    async def film_finish(self) -> Result:
        out = await self.sm.finish()
        if not out.get("closed"):
            return out.get("note", "Nothing to finish."), None
        lines = ["Closed the recording."]
        if out["removed_temp_files"]:
            lines.append("Removed: " + ", ".join(out["removed_temp_files"]))
        if out["removed_worktrees"]:
            lines.append("Removed worktrees: " + ", ".join(out["removed_worktrees"]))
        lines.append(
            "Repo is exactly as it was." if not out["repo_changes"] else "Changed since the start (undo what the film caused): " + "; ".join(out["repo_changes"][:20])
        )
        lines.append("Stop the demo instance you started, and save how you started it with film_app_note_save.")
        return "\n".join(lines), None

    # ------------------------------------------------------------------ posts & runners
    async def film_postable(self, brand_id: str | None = None, repo_dir: str | None = None) -> Result:
        out = await asyncio.to_thread(self._call, self.api.get, "posts/postable", params=self._brand_params(brand_id, repo_dir))
        if not out["films"]:
            return "No finished films yet.", None
        lines = []
        for f in out["films"]:
            lines.append(f"- {f['title']} [{f['film']}] {f['shareUrl']} · clip {'ready' if f['socialClipReady'] else 'missing'} · "
                         f"{len(f['posts'])} post(s) · lines: {' / '.join(f['lines'][:6])}")
        lines.append(f"\nPost webhook {'configured' if out['postWebhookConfigured'] else 'NOT configured (Brand & look > Integrations)'}.")
        return "\n".join(lines) + "\n" + out["howTo"], None

    async def film_plan_posts(self, posts: list[dict], schedule: bool = False, agent: str | None = None) -> Result:
        out = await asyncio.to_thread(self._call, self.api.post, "posts", {"posts": posts, "schedule": schedule, "agent": agent or "coding agent"})
        n = len(out["posts"])
        return f"{n} post(s) saved as {'scheduled' if schedule else 'drafts'}. Review them: {out['plannerUrl']}", None

    async def film_runners(self) -> Result:
        out = await asyncio.to_thread(self._call, self.api.get, "runners")
        if not out:
            return "No runners. Start one on a machine with `pfa runner` (it records with that machine's coding agent).", None
        return "\n".join(
            f"- {r['name']} [{r['id']}] {'online' if r['online'] else 'offline'}{'' if r['enabled'] else ' (paused)'} · "
            f"agents {r['agents']} · repos {r['repos']}" for r in out
        ), None

    async def film_record_on_runner(self, feature_ids: list[str] | None = None, docs_section_ids: list[str] | None = None,
                                    film_id: str | None = None, runner_id: str | None = None, agent: str | None = None,
                                    repo: str | None = None, instructions: str | None = None) -> Result:
        body = {"featureIds": feature_ids or [], "docsSectionIds": docs_section_ids or [], "film": film_id, "runner": runner_id,
                "agent": agent, "repo": repo, "instructions": instructions or ""}
        out = await asyncio.to_thread(self._call, self.api.post, "runner-jobs", body)
        return f"Queued job {out['id']} on runner {out['runner_name']}. Follow it with film_runner_job.", None

    async def film_runner_job(self, job_id: str | None = None) -> Result:
        if job_id:
            j = await asyncio.to_thread(self._call, self.api.get, f"runner-jobs/{job_id}")
            text = (f"Job {j['id']} on {j['runner_name']} ({j['agent']}): {j['status']} · {j['step']}"
                    + (f"\nError: {j['error']}" if j.get("error") else "")
                    + (f"\nFilm: {j['studio_url']}" if j.get("studio_url") else "")
                    + (f"\nLast output:\n{j['log'][-1500:]}" if j.get("log") else ""))
            return text, None
        jobs = await asyncio.to_thread(self._call, self.api.get, "runner-jobs")
        if not jobs:
            return "No runner jobs yet.", None
        return "\n".join(f"- {j['id']} {j['status']} · {j['runner_name']} · {j['step']}" for j in jobs[:20]), None

    async def film_stop_runner_job(self, job_id: str) -> Result:
        out = await asyncio.to_thread(self._call, self.api.post, f"runner-jobs/{job_id}")
        return f"Job {out['id']} is {out['status']}.", None

    async def film_whoami(self) -> Result:
        out = await asyncio.to_thread(self._call, self.api.get, "me")
        brands = ", ".join(f"{b['name']} ({b['id']})" for b in out["brands"])
        return f"{out['email']} · workspace {out['workspace']['name']} · brands: {brands} · server {self.api.cfg.api_url}", None

