"""Request body parsers, and the check that keeps unstorable text out of the database.

PostgreSQL refuses a NUL character in text and in JSON, a lone UTF-16 surrogate (``"\\ud800"``)
cannot be encoded as UTF-8 at all, and ``Infinity`` is not JSON. SQLite stores all three, so
they passed every test and then crashed the server (or broke a film's page for good) in
production. Every parser checks its result once, here, so no view has to.
"""

from __future__ import annotations

import codecs
import json
import math

from rest_framework.exceptions import ParseError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

MAX_DEPTH = 32  # every body the API takes is a few levels deep; hundreds is an attack or a bug


def unstorable(value, depth: int = 0) -> str | None:
    """Why ``value`` cannot be stored as it is, or None. Walks lists and dicts, keys included."""
    if depth > MAX_DEPTH:
        return f"it is nested more than {MAX_DEPTH} levels deep"
    if isinstance(value, str):
        if "\x00" in value:
            return "text contains a NUL character (\\u0000)"
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return "text contains a lone UTF-16 surrogate (such as \\ud800), which is not valid Unicode"
        return None
    if isinstance(value, float):
        return None if math.isfinite(value) else "a number is infinite or not a number"
    if isinstance(value, dict):
        for k, v in value.items():
            if why := unstorable(k, depth + 1) or unstorable(v, depth + 1):
                return why
    elif isinstance(value, (list, tuple)):
        for v in value:
            if why := unstorable(v, depth + 1):
                return why
    return None


def scrub(value):
    """``value`` made storable rather than refused: NUL characters dropped, lone surrogates replaced.

    For what others send and we cannot ask to fix, such as a GitHub webhook's commit messages.
    """
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {scrub(k): scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def _finite(text: str) -> float:
    v = float(text)
    if not math.isfinite(v):  # 1e999 parses as inf
        raise ValueError(f"{text} is out of range for a number")
    return v


def loads(text: str):
    """``json.loads`` that refuses what cannot be stored: ValueError with the reason."""
    try:
        data = json.loads(text, parse_float=_finite, parse_constant=_no_constant)
    except RecursionError:
        raise ValueError(f"it is nested more than {MAX_DEPTH} levels deep") from None
    if why := unstorable(data):
        raise ValueError(why)
    return data


def _no_constant(name: str):
    raise ValueError(f"{name} is not valid JSON")


def _check(data, what: str):
    if why := unstorable(data):
        raise ParseError(f"The {what} cannot be stored: {why}.")
    return data


class ObjectJSONParser(JSONParser):
    """JSON bodies are objects (every endpoint reads named fields from them) of storable values.

    A list or a bare value (``[]``, ``5``, ``null``) used to reach the views and fail there with a 500.
    """

    def parse(self, stream, media_type=None, parser_context=None):
        encoding = (parser_context or {}).get("encoding") or "utf-8"
        try:
            text = codecs.getreader(encoding)(stream).read()
            data = loads(text)
        except (ValueError, LookupError) as exc:  # LookupError: an unknown charset
            raise ParseError(f"JSON parse error - {exc}") from None
        if not isinstance(data, dict):
            raise ParseError("The request body must be a JSON object.")
        return data


class CheckedFormParser(FormParser):
    """Form bodies (``a=b&c=d``) with the same check: ``%00`` decodes to a NUL character."""

    def parse(self, stream, media_type=None, parser_context=None):
        data = super().parse(stream, media_type, parser_context)
        _check({k: data.getlist(k) for k in data}, "form")
        return data


class CheckedMultiPartParser(MultiPartParser):
    """Multipart forms (uploads) with the same check on their text fields."""

    def parse(self, stream, media_type=None, parser_context=None):
        result = super().parse(stream, media_type, parser_context)
        _check({k: result.data.getlist(k) for k in result.data}, "form")
        return result
