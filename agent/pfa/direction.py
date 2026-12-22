"""A recording brief shared by MCP, the CLI, Studio and the first cut."""

from __future__ import annotations

from .secrets import SecretScanner

HOOKS = {
    "result-first": "Open on the finished outcome. Show how the viewer can repeat it.",
    "question": "Ask a specific question the viewer needs answered. Demonstrate the answer.",
    "problem": "Name one frustrating task. Show the friction disappearing.",
    "curiosity": "Point out a detail the viewer might miss. Reveal why it matters.",
    "negative": "Show one recoverable mistake in demo data and how to avoid it.",
    "contrarian": "Challenge a familiar assumption with a workflow the viewer can verify.",
    "visual": "Start with a visible transformation and give the result room to register.",
    "audio": "Start with a meaningful click or key action. Make the change clear on mute too.",
    "statistical": "Use a sourced, verified number with context. Without evidence, ask a question instead.",
    "emotional": "Name a feeling in a familiar situation. Show the moment of relief.",
    "challenge": "Set one test a viewer can repeat. Show the actual outcome, including limits.",
    "story": "Give a fictional demo customer one goal and one obstacle. Resolve it on screen.",
    "comparison": "Show the same task before and after with identical inputs.",
    "fomo": "Only mention a deadline supplied and confirmed by the team. Otherwise lead with the result.",
    "pattern-interrupt": "Break the expected sequence with an unexpected shortcut. Explain it immediately.",
    "open-loop": "Promise a specific reveal. Close the loop in the payoff before the next step.",
}
PROFILES = {
    "launch": {
        "label": "Launch",
        "story": "Win a first look. Show the change, prove the benefit, then give one next step.",
        "style": {"opening": "result", "title_card": True, "pace": "brisk", "progress": True, "spotlight": True,
                  "caption_mode": "phrase", "music": "upbeat", "background": "dark"},
    },
    "tutorial": {
        "label": "Tutorial",
        "story": "Teach one repeatable task. Name the starting state, chapter each stage and check the result.",
        "style": {"opening": "title", "title_card": True, "pace": "guided", "progress": True, "spotlight": False,
                  "caption_mode": "classic", "music": "focus", "background": "light"},
    },
    "showcase": {
        "label": "Showcase",
        "story": "Start inside the product. Follow one customer's obstacle, decision and visible outcome.",
        "style": {"opening": "title", "title_card": False, "pace": "standard", "progress": False, "spotlight": False,
                  "caption_mode": "phrase", "music": "calm", "background": "brand"},
    },
}
FORMATS = {"4:5": "Feed", "9:16": "Shorts & Reels", "1:1": "Square"}
TARGETS = (15, 30, 45, 60, 90, 120)


def validate_brief(brief: dict) -> dict:
    choices = {"profile": PROFILES, "hook": HOOKS, "format": FORMATS}
    if not isinstance(brief, dict) or set(brief) - {*choices, "audience", "outcome", "seconds"}:
        raise ValueError("A brief can specify profile, hook, format, audience, outcome and seconds.")
    for key, values in choices.items():
        if key in brief and (not isinstance(brief[key], str) or brief[key] not in values):
            raise ValueError(f"Choose a {key} from {', '.join(values)}.")
    for key in ("audience", "outcome"):
        value = brief.get(key, "")
        if not isinstance(value, str) or len(value) > 120 or not value.isprintable() or SecretScanner().scan(value, key):
            raise ValueError(f"Use up to 120 printable characters without credentials for {key}.")
    if "seconds" in brief and (type(brief["seconds"]) is not int or brief["seconds"] not in TARGETS):
        raise ValueError("Choose a target of 15, 30, 45, 60, 90 or 120 seconds.")
    return brief


def brief_style(brief: dict) -> dict:
    style = dict(PROFILES.get(brief.get("profile"), {}).get("style", {}))
    if "format" in brief:
        style["social_format"] = brief["format"]
    return style


def brief_prompt(brief: dict) -> str:
    if not brief:
        return ""
    validate_brief(brief)
    lines = ["Plan the story before film_start. Read film_guide(topic=\"script\")."]
    if "profile" in brief:
        lines.append(PROFILES[brief["profile"]]["story"])
    if brief.get("audience"):
        lines.append(f"Write for {brief['audience']}.")
    if brief.get("outcome"):
        lines.append(f"The viewer should be able to {brief['outcome']}.")
    if "format" in brief:
        lines.append(f"Frame for {FORMATS[brief['format']]} ({brief['format']}). Keep the key action in focus.")
    if "seconds" in brief:
        seconds = brief["seconds"]
        lines.append(f"Aim for {seconds} seconds including cards and pauses. Budget about {max(12, (seconds - 6) * 2)} spoken words.")
    if "hook" in brief:
        lines.append(HOOKS[brief["hook"]])
    lines.extend([
        "Try two opening lines privately and choose the clearest one. Use a short, specific title for the social headline.",
        "Make each beat show a change. Mark one conclusive beat payoff=true, focus on its result and leave it visible.",
        "Close with one useful action. Use only confirmed links, offers and evidence. Never invent testimonials or metrics.",
    ])
    return "\n\n" + "\n".join(lines)


def product_name(manifest: dict, fallback: str = "") -> str:
    """Use an explicit name first. A kicker alone can be a feature or release label."""
    name = (manifest.get("app_name") or "").strip()
    if name:
        return name
    kicker = (manifest.get("kicker") or "").strip()
    host = (manifest.get("display_host") or "").split("/")[0].split(":")[0]

    def key(value):
        return "".join(c for c in value.casefold() if c.isalnum())

    # An old web recording may identify the product only in its display host and kicker.
    label = key(kicker)
    if len(label) >= 3 and label not in {"app", "www", "demo", "localhost"} and any(
        label == key(part) for part in host.split(".")[:-1]
    ):
        return kicker
    return fallback
