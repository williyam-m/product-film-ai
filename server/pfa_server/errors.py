from rest_framework.views import exception_handler as drf_handler


def exception_handler(exc, context):
    """DRF's handler, with a stable ``code`` field agents can branch on."""
    resp = drf_handler(exc, context)
    if resp is not None and isinstance(resp.data, dict):
        code = getattr(exc, "default_code", None)
        detail = getattr(exc, "detail", None)
        if hasattr(detail, "code"):
            code = detail.code
        resp.data.setdefault("code", code or "error")
    return resp
