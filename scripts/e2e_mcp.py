"""End-to-end check: drive `pfa serve` over stdio like a coding agent would.

Needs a running server (API + Temporal worker) and the Acme demo app:
    ACME_DEMO_PASSWORD=... python examples/acme-invoices/serve.py --port 5199
    PFA_HOME=... python scripts/e2e_mcp.py
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
APP = os.environ.get("ACME_URL", "http://127.0.0.1:5199")


def text(res) -> str:
    return "\n".join(c.text for c in res.content if getattr(c, "type", "") == "text")


def images(res) -> int:
    return sum(1 for c in res.content if getattr(c, "type", "") == "image")


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "pfa", "serve"], cwd=str(ROOT),
        env={**os.environ, "ACME_DEMO_PASSWORD": os.environ.get("ACME_DEMO_PASSWORD", "demo-password-123")},
    )
    async with Client(params, read_timeout_seconds=600) as c:
        tools = [t.name for t in (await c.list_tools()).tools]
        print(f"{len(tools)} tools")

        async def call(name: str, args: dict | None = None, expect_error: bool = False):
            t0 = time.time()
            res = await c.call_tool(name, args or {})
            body = text(res)
            print(f"\n--- {name} ({time.time() - t0:.1f}s){' [image]' * images(res)}\n{body[:900]}")
            if res.is_error != expect_error:
                raise SystemExit(f"{name}: unexpected {'error' if res.is_error else 'success'}")
            return res, body

        await call("film_guide")
        await call("film_check", {"repoDir": str(ROOT), "kind": "web"})
        await call("film_status", {"state": "continuing", "agent": "e2e-script"})
        _, feat = await call("film_add_feature", {"title": "Send an invoice", "routes": ["/#/invoices/new"]})
        fid = re.search(r"\[(feat_[a-z0-9]+)\]", feat).group(1)
        await call("film_features", {"without": "film"})
        await call("film_beat", {"say": "Too early."}, expect_error=True)

        res, _ = await call("film_start", {
            "kind": "web", "title": "Send your first invoice", "kicker": "Acme Invoices",
            "subtitle": "From a blank page to a payment link in under a minute.",
            "cta": {"label": "Try Acme free", "url": "https://acme.test"},
            "appName": "Acme", "featureIds": [fid], "watchPaths": ["examples/acme-invoices/app.js"],
            "repoDir": str(ROOT),
            "web": {"appUrl": APP, "displayHost": "app.acme.test", "signIn": [
                {"action": "type", "target": {"label": "Password"}, "value": "$env:ACME_DEMO_PASSWORD"},
                {"action": "click", "target": {"role": "button", "name": "Sign in"}},
                {"action": "wait", "target": {"role": "heading", "name": "Invoices"}},
            ]},
        })
        assert images(res) == 1
        # A $env value typed on camera is refused, and the beat is not kept.
        await call("film_beat", {"say": "Type the password.", "do": [
            {"action": "type", "target": {"label": "Customer"}, "value": "$env:ACME_DEMO_PASSWORD"}]}, expect_error=True)
        await call("film_beat", {"say": "Every invoice you send lives here, with its status at a glance.", "chapter": "Invoices",
                                 "focus": {"role": "table"}})
        await call("film_beat", {"say": "Open a new invoice and pick Northwind as the customer.", "chapter": "New invoice", "do": [
            {"action": "click", "target": {"role": "button", "name": "New invoice"}, "intent": "Open a new invoice"},
            {"action": "select", "target": {"label": "Customer"}, "value": "Northwind Traders"}]})
        await call("film_beat", {"say": "Add a line item. The total updates as you type.", "callout": "Live total", "do": [
            {"action": "type", "target": {"label": "Item 1"}, "value": "Design sprint"},
            {"action": "type", "target": {"label": "Price 1"}, "value": "2400"}], "focus": {"text": "Total"}})
        await call("film_beat", {"say": "Oops, a beat to cut.", "do": [{"action": "hover", "target": {"role": "button", "name": "Save draft"}}]})
        await call("film_discard_beat")
        await call("film_view", {"do": []})
        await call("film_beat", {"say": "Send it, and Northwind gets a payment link right away.", "payoff": True, "do": [
            {"action": "click", "target": {"role": "button", "name": "Send invoice"}}], "focus": {"role": "status"}})
        _, review = await call("film_review")
        code = re.search(r"Confirmation code ([0-9a-f]{12})", review).group(1)
        await call("film_upload", {"confirm": "000000000000"}, expect_error=True)
        _, up = await call("film_upload", {"confirm": code, "waitSeconds": 400})
        if "The render failed" in up:
            raise RuntimeError(up)
        if "ready" not in up:
            _, up = await call("film_upload", {"confirm": code, "waitSeconds": 400})
        if "ready" not in up:
            raise RuntimeError(f"The film was not ready. Last upload status: {up}")
        film_id = re.search(r"/studio/(film_[a-z0-9]+)", up).group(1)
        await call("film_finish")
        # Never replace the developer's local web app instructions with a test fixture.
        with TemporaryDirectory(prefix="pfa-notes-") as notes:
            await call("film_app_note_save", {"appKey": "web", "keep": "local", "repoDir": notes,
                                              "body": "Start the Acme demo on a free port."})
            assert (Path(notes) / ".pfa/local/web.md").is_file()
            await call("film_app_note_save", {"appKey": "bad", "keep": "local", "repoDir": notes,
                                              "body": "token ghp_" + "a" * 36}, expect_error=True)
            assert not (Path(notes) / ".pfa/local/bad.md").exists()
        await call("film_share", {"filmId": film_id})
        # Personal and local sessions can translate. These edits must stay private.
        from pfa.api import Api

        version_id = Api().get(f"films/{film_id}")["latest_version"]["id"]
        _, review = await call("film_impact", {"versionId": version_id})
        assert json.loads(review)["video_available"] and json.loads(review)["film"] == film_id
        _, source = await call("film_translation", {"versionId": version_id, "language": "es"})
        data = json.loads(source)
        assert data["revision"] == 0 and not data["published"]
        draft = {
            "versionId": version_id, "language": "es", "revision": 0, "title": "Envía tu primera factura",
            "lines": dict(zip(data["source"]["lines"], [
                "Aquí aparecen las facturas enviadas y su estado.", "Crea una factura para Northwind.",
                "Añade un artículo y comprueba el total.", "Envía la factura para compartir el enlace de pago.",
            ], strict=True)),
            "chapters": {key: "Facturas" if label == "Invoices" else "Nueva factura"
                         for key, label in data["source"]["chapters"].items()},
        }
        await call("film_save_translation", draft)
        await call("film_save_translation", draft, expect_error=True)
        _, saved = await call("film_translation", {"versionId": version_id, "language": "es"})
        assert json.loads(saved)["revision"] == 1 and not json.loads(saved)["published"]
        await call("film_comments", {"filmId": film_id})
        await call("film_changes", {"filmId": film_id})
        await call("film_still_accurate", {"filmId": film_id, "reason": "Only a copy fix in a part the film never visits."})
        await call("film_postable")
        await call("film_plan_posts", {"posts": [
            {"film": film_id, "platform": "x", "text": "Invoices in Acme now take 30 seconds, start to payment link."}]})
        await call("film_whoami")
        print(f"\nE2E OK · film {film_id}")
        if home := os.environ.get("PFA_HOME"):
            Path(home).mkdir(parents=True, exist_ok=True)
            (Path(home) / "e2e-film").write_text(film_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
