"""Refuse URLs the database cannot look up.

``/api/v1/films/x%00y`` or ``?search=a%00b`` decodes to a NUL character, which PostgreSQL refuses
in any query: every lookup by id or filter crashed with a 500. One check here covers every view.
"""

from __future__ import annotations

from django.http import HttpResponseBadRequest, JsonResponse


def _has_nul(request) -> bool:
    if "\x00" in request.path:
        return True
    return any("\x00" in k or any("\x00" in v for v in vs) for k, vs in request.GET.lists())


class RefuseNulMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if _has_nul(request):
            msg = "The address contains a NUL character (%00), which no id, slug or filter holds."
            if request.path.startswith("/api/"):
                return JsonResponse({"detail": msg, "code": "invalid"}, status=400)
            return HttpResponseBadRequest(msg, content_type="text/plain; charset=utf-8")
        return self.get_response(request)
