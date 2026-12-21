"""Localize the visible script of a cut. Never use raw take text as a fallback."""

from __future__ import annotations

import json
from html import escape

from rest_framework.exceptions import ValidationError

from pfa.secrets import SecretScanner

from .models import LanguageTrack, Version

LANGUAGES = {
    "ar": "العربية", "bn": "বাংলা", "cs": "Čeština", "da": "Dansk", "de": "Deutsch",
    "el": "Ελληνικά", "en": "English", "es": "Español", "es-MX": "Español (México)",
    "fa": "فارسی", "fi": "Suomi", "fr": "Français", "fr-CA": "Français (Canada)",
    "gu": "ગુજરાતી", "he": "עברית", "hi": "हिन्दी", "hu": "Magyar", "id": "Bahasa Indonesia",
    "it": "Italiano", "ja": "日本語", "kn": "ಕನ್ನಡ", "ko": "한국어", "ml": "മലയാളം",
    "mr": "मराठी", "ms": "Bahasa Melayu", "nl": "Nederlands", "no": "Norsk", "pl": "Polski",
    "pt": "Português", "pt-BR": "Português (Brasil)", "ro": "Română", "ru": "Русский",
    "sv": "Svenska", "ta": "தமிழ்", "te": "తెలుగు", "th": "ไทย", "tr": "Türkçe",
    "uk": "Українська", "ur": "اردو", "vi": "Tiếng Việt", "zh-Hans": "简体中文", "zh-Hant": "繁體中文",
}


def time_label(seconds):
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}:{secs:02}"


def lines(version, content=None):
    result = []
    for s in version.timeline.get("segments", []):
        if s["kind"] != "beat":
            continue
        key = s["beat_id"]
        result.append({
            "id": key, "start": s["out_start"], "end": s["out_end"], "time": time_label(s["out_start"]),
            "chapter": content["chapters"].get(key, "") if content else s.get("chapter") or "",
            "text": content["lines"][key] if content else s.get("caption") or s.get("say", ""),
        })
    return result


def source(version):
    rows = lines(version)
    return {
        "title": version.edits.get("title") or version.take.manifest.get("title", ""),
        "lines": {r["id"]: r["text"] for r in rows},
        "chapters": {r["id"]: r["chapter"] for r in rows if r["chapter"]},
    }


def suggestions(version, code, original):
    """Reuse reviewed strings from the nearest earlier cut, only for exact, unambiguous matches."""
    previous = LanguageTrack.objects.filter(
        version__take__film_id=version.take.film_id, version__id__lt=version.id, code=code, published__isnull=False,
    ).select_related("version__take").order_by("-version_id").first()
    if not previous:
        return None
    old = source(previous.version)
    translated = previous.published
    reuse = {"title": translated["title"] if old["title"] == original["title"] else ""}
    for field in ("lines", "chapters"):
        lookup = {}
        for key, text in old[field].items():
            value = translated[field][key]
            lookup[text] = value if lookup.get(text, value) == value else None
        reuse[field] = {k: lookup[v] for k, v in original[field].items() if lookup.get(v)}
    return {"number": previous.version.number, "content": reuse}


def validate_content(data, original, *, complete):
    if not isinstance(data, dict) or data.keys() - original.keys():
        raise ValidationError({"content": "Expected title, lines and chapters."})

    def clean(value, limit, label):
        if not isinstance(value, str) or len(value) > limit:
            raise ValidationError({label: f"Expected text up to {limit} characters."})
        value = " ".join(value.split())
        if not value and complete:
            raise ValidationError({label: "Finish this translation before publishing."})
        return value

    result = {"title": clean(data.get("title", ""), 200, "title")}
    for field, limit in (("lines", 800), ("chapters", 200)):
        part = data.get(field, {})
        if not isinstance(part, dict) or part.keys() - original[field].keys():
            raise ValidationError({field: "Use the step IDs from this version."})
        result[field] = {k: clean(part.get(k, ""), limit, f"{field}.{k}") for k in original[field]}
    if SecretScanner().scan(json.dumps(result, ensure_ascii=False), "translation"):
        raise ValidationError({"content": "The translation appears to contain a secret."})
    return result


def released(version: Version, code: str):
    if code not in LANGUAGES:
        return None
    return version.languages.filter(code=code).values_list("published", flat=True).first()


def subtitle_text(version, content=None, *, srt=False, player=False, social=False):
    """Write timed plain text. Keep markup out of the cue parser, including strings like <Enter>."""
    def stamp(seconds):
        total, millis = divmod(round(seconds * 1000), 1000)
        minutes, seconds = divmod(total, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02}{',' if srt else '.'}{millis:03}"

    def cues():
        if not content and version.timeline.get("captions"):
            for cue in version.timeline["captions"]:
                yield cue["start"], cue["end"], cue["text"]
            return
        for row in lines(version, content):
            if clip and row["id"] not in clip["beats"]:
                continue  # Rounding to the next frame can otherwise include a sliver of the next step.
            # Split long translated captions, weighting their time by character count.
            text = " ".join(row["text"].split())
            start, duration = row["start"], row["end"] - row["start"]
            left = 0
            while left < len(text):
                right = min(left + 80, len(text))
                if right < len(text):
                    space = text.rfind(" ", left + 35, right + 1)
                    if space != -1:
                        right = space + 1
                yield start + duration * left / len(text), start + duration * right / len(text), text[left:right].strip()
                left = right

    # Keep switchable subtitles clear of the original captions baked into the lower edge.
    position = " line:8%" if player and not srt and version.style.get("burn_captions", True) else ""
    parts = [] if srt else ["WEBVTT", ""]
    clip = version.timeline["social"] if social else None
    n = 0
    for start, end, text in cues():
        if clip:
            origin = clip["first"] / clip["fps"]
            start = max(0, start - origin)
            end = min(end, clip["end"] / clip["fps"]) - origin
            if round(end * 1000) <= round(start * 1000):
                continue
        n += 1
        parts.extend((str(n), f"{stamp(start)} --> {stamp(end)}{position}", escape(" ".join(text.split()), quote=False), ""))
    return "\n".join(parts) + "\n"
