from django.http import JsonResponse
from django.views import defaults
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import exception_handler as drf_handler


@csrf_exempt
def api_not_found(request, *args, **kwargs):
    """Any path under /api/ that matches no endpoint: JSON like every other API error, never an HTML page."""
    return JsonResponse({"detail": f"No API endpoint at {request.path}. See /llms.txt for the API.", "code": "not_found"},
                        status=404)


def server_error(request):
    """handler500 (production): API clients and coding agents get JSON they can read; pages keep Django's page."""
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": "Something went wrong on the server. It is logged; try again, and report it if it "
                                       "keeps happening.", "code": "server_error"}, status=500)
    return defaults.server_error(request)


def _flat(value):
    """``["x"]`` -> ``"x"``: DRF wraps every value of a dict detail in a list."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
        return str(value[0])
    return value


def exception_handler(exc, context):
    """DRF's handler, with a stable string ``code`` (and ``detail``) that agents can branch on."""
    resp = drf_handler(exc, context)
    if resp is not None and isinstance(resp.data, dict):
        code = getattr(exc, "default_code", None)
        detail = getattr(exc, "detail", None)
        if hasattr(detail, "code"):
            code = detail.code
        resp.data.setdefault("code", code or "error")
        for key in ("code", "detail"):
            if key in resp.data:
                resp.data[key] = _flat(resp.data[key])
    return resp
