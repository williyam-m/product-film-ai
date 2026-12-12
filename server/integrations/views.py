"""GitHub webhook: flag stale films on push, add features from merged pull requests."""

from __future__ import annotations

import hashlib
import hmac
import json

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.models import Brand
from films.models import Feature
from films.services import detect_stale_from_push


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
            return JsonResponse({"feature": f.public_id, "created": created})
        return JsonResponse({"ignored": payload.get("action")})
    return JsonResponse({"ignored": event})
