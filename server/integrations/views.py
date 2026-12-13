"""GitHub webhook: flag stale films on push, add features from merged pull requests."""

from __future__ import annotations

import hashlib
import hmac
import json

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError

from accounts.models import Brand
from films.services import detect_stale_from_push, feature_for_pr, queue_pr_film
from pfa.secrets import SecretScanner
from pfa_server import parsers


def _obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


@csrf_exempt
@require_POST
def github_webhook(request, brand_id: int):
    brand = get_object_or_404(Brand, pk=brand_id)
    sig = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(brand.github_secret.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return HttpResponse("bad signature", status=401)
    event = request.headers.get("X-GitHub-Event", "")
    try:
        # GitHub sends what people typed: a NUL in a commit message is dropped, not a reason to lose the push.
        payload = _obj(parsers.scrub(json.loads(request.body or b"{}")))
    except (ValueError, RecursionError):
        return HttpResponse("bad json", status=400)
    if event == "ping":
        return JsonResponse({"ok": True})
    if event == "push":
        commits = payload.get("commits")
        flagged = detect_stale_from_push(brand, [c for c in commits if isinstance(c, dict)] if isinstance(commits, list) else [])
        return JsonResponse({"stale": [f.public_id for f in flagged]})
    if event == "pull_request":
        pr = _obj(payload.get("pull_request"))
        if payload.get("action") == "closed" and pr.get("merged"):
            repository = _obj(payload.get("repository"))
            info = {
                "number": pr.get("number") if isinstance(pr.get("number"), int) else None,
                "repo": _text(repository.get("clone_url") or repository.get("full_name"), 200),
                "title": _text(pr.get("title"), 300), "url": _text(pr.get("html_url"), 300),
                "mergeCommit": _text(pr.get("merge_commit_sha"), 64), "body": _text(pr.get("body"), 4000),
                "author": _text(_obj(pr.get("user")).get("login"), 80),
            }
            f, created = feature_for_pr(brand, {**info, "title": info["title"] or "Merged pull request"})
            out = {"feature": f.public_id, "created": created}
            if brand.pr_films:
                # "A film of every merged PR": a runner with this repo records it with its own agent.
                if SecretScanner().scan(info["title"] + "\n" + info["body"], "pull request"):
                    info["body"] = "(description withheld: it looked like it held a secret)"
                try:
                    job, queued = queue_pr_film(brand, info)
                    out.update({"job": job.public_id, "queued": queued})
                except ValidationError as exc:
                    detail = exc.detail.get("runner", exc.detail) if isinstance(exc.detail, dict) else exc.detail
                    out["job"] = None
                    out["note"] = str(detail[0] if isinstance(detail, list) and detail else detail)
            return JsonResponse(out)
        return JsonResponse({"ignored": payload.get("action")})
    return JsonResponse({"ignored": event})
