"""Site-level views: health, the agent-facing text files, and the React app."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.db import connection
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

DOCS_DIR = Path(settings.BASE_DIR).parent / "docs"


@require_GET
def health(request):
    checks = {"db": False, "cache": False}
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        checks["db"] = True
    except Exception:
        pass
    try:
        from django.core.cache import cache

        cache.set("health", 1, 5)
        checks["cache"] = cache.get("health") == 1
    except Exception:
        pass
    ok = all(checks.values())
    return JsonResponse({"ok": ok, **checks, "render": settings.PFA_RENDER_BACKEND}, status=200 if ok else 503)


def _text(body: str, ctype: str = "text/markdown; charset=utf-8") -> HttpResponse:
    from .agent_dist import package_spec

    body = (body.replace("{{PUBLIC_URL}}", settings.PFA_PUBLIC_URL).replace("{{WEB_URL}}", settings.PFA_WEB_URL)
            .replace("{{AGENT_PACKAGE}}", package_spec()))
    resp = HttpResponse(body, content_type=ctype)
    resp["Access-Control-Allow-Origin"] = "*"
    return resp


@require_GET
def skill_md(request):
    return _text((DOCS_DIR / "agents" / "skill.md").read_text())


@require_GET
def llms_txt(request):
    return _text((DOCS_DIR / "agents" / "llms.txt").read_text(), "text/plain; charset=utf-8")


@require_GET
def install_sh(request):
    return _text((Path(settings.BASE_DIR).parent / "scripts" / "install.sh").read_text(), "text/x-shellscript; charset=utf-8")


@require_GET
def agent_wheel(request, name: str):
    """The `pfa` agent wheel install.sh installs (public: it is the open-source agent, nothing secret)."""
    from .agent_dist import wheel

    w = wheel()
    if not w or w.name != name:
        raise Http404("No such agent build. Run `manage.py build_agent_wheel` on the server.")
    resp = FileResponse(open(w, "rb"), content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{w.name}"'
    resp["Cache-Control"] = "public, max-age=300"
    return resp


@require_GET
def spa(request):
    index = Path(settings.WEB_DIST) / "index.html"
    if index.exists():
        resp = FileResponse(open(index, "rb"), content_type="text/html")
        resp["Cache-Control"] = "no-cache"
        return resp
    return HttpResponse(
        f"<p>The web app is not built. Run it with <code>npm run dev</code> in <code>web/</code> "
        f"and open <a href='{settings.PFA_WEB_URL}'>{settings.PFA_WEB_URL}</a>.</p>",
        content_type="text/html",
    )
