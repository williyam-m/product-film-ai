from rest_framework.views import exception_handler as drf_handler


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
