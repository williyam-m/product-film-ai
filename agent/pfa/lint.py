"""Notes on narrated lines. Deterministic, so the server and the agent agree.

The coding agent's own LLM writes the script; these notes only nudge it toward lines that
read well out loud.
"""

from __future__ import annotations

import re

WORDS_PER_SECOND = 2.6

_WEAK_OPENERS = [
    (re.compile(r"^(now|next|then)\b[, ]", re.I), "Drop the filler opener ('Now', 'Next'); start with what happens."),
    (re.compile(r"^(let'?s|let us)\b", re.I), "Skip 'Let's'; say what the viewer gets."),
    (re.compile(r"^(here|in this (video|demo|film))\b", re.I), "Skip the preamble; the title card already sets it up."),
    (re.compile(r"\bas you can see\b", re.I), "'As you can see' adds nothing; the viewer can see it."),
    (re.compile(r"\b(simply|just|easily|obviously)\b", re.I), "Avoid 'simply/just/easily'; show it instead."),
]
_UI_MECHANICS = re.compile(r"\b(click(ing)? (on )?(the )?|press(ing)? the|tap(ping)? (on )?the)\b", re.I)
_URL = re.compile(r"https?://\S+")
_SYMBOLS = re.compile(r"[/_#{}<>|\\]")
_SHOUT = re.compile(r"\b[A-Z]{6,}\b")


def speech_seconds(text: str) -> float:
    words = len(re.findall(r"[\w'’-]+", text))
    return words / WORDS_PER_SECOND


def lint_line(say: str, caption: str | None = None, footage_seconds: float | None = None) -> list[str]:
    notes: list[str] = []
    s = say.strip()
    words = len(s.split())
    if words == 0:
        return ["The line is empty."]
    if words > 32:
        notes.append(f"{words} words is long for one beat; split it so each line covers one action.")
    for pattern, note in _WEAK_OPENERS:
        if pattern.search(s):
            notes.append(note)
    if _UI_MECHANICS.search(s):
        notes.append("Say what the viewer gets, not where to click; the cursor shows the click.")
    if _URL.search(s):
        notes.append("A URL is hard to hear; say the name and put the link in the caption or end card.")
    elif _SYMBOLS.search(s) and not caption:
        notes.append("Symbols are read literally; write the spoken form in `say` and the symbol form in `caption`.")
    if s.count("!") > 1:
        notes.append("One exclamation mark at most.")
    if _SHOUT.search(s):
        notes.append("All-caps words are spelled or shouted by the voice; use normal case.")
    if footage_seconds is not None:
        need = speech_seconds(s)
        if need > footage_seconds + 1.5:
            notes.append(
                f"The line needs about {need:.1f}s of voice but the footage is {footage_seconds:.1f}s; "
                "the last frame will hold. Shorten it, or add steps."
            )
    return notes
