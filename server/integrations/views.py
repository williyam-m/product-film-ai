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
from films.models import Feature
from films.services import detect_stale_from_push, queue_pr_film
from pfa.secrets import SecretScanner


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
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse("bad json", status=400)
    if event == "ping":
        return JsonResponse({"ok": True})
    if event == "push":
        flagged = detect_stale_from_push(brand, payload.get("commits") or [])
        return JsonResponse({"stale": [f.public_id for f in flagged]})
    if event == "pull_request":
        pr = payload.get("pull_request") or {}
        if payload.get("action") == "closed" and pr.get("merged"):
            f, created = Feature.objects.get_or_create(
                brand=brand, external_ref=pr.get("html_url", "")[:200],
                defaults={"title": (pr.get("title") or "Merged pull request")[:160], "description": (pr.get("body") or "")[:4000],
                          "source": Feature.GITHUB},
            )
            out = {"feature": f.public_id, "created": created}
            if brand.pr_films:
                # "A film of every merged PR": a runner with this repo records it with its own agent.
                repo = (payload.get("repository") or {}).get("clone_url") or (payload.get("repository") or {}).get("full_name", "")
                info = {
                    "number": pr.get("number"), "repo": str(repo)[:200], "title": (pr.get("title") or "")[:300],
                    "url": (pr.get("html_url") or "")[:300], "mergeCommit": (pr.get("merge_commit_sha") or "")[:64],
                    "body": (pr.get("body") or "")[:4000], "author": ((pr.get("user") or {}).get("login") or "")[:80],
                }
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
