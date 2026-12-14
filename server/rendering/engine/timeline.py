"""Film timeline: where every card, beat, line, caption and chapter lands.

Pure functions over the take manifest, the edits and the voice durations, so the studio,
the renderer and the tests all agree on the same plan.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from pfa.lint import speech_seconds
from pfa.manifest import Beat, Manifest

TITLE_SECONDS = 3.0
END_SECONDS = 3.6
VOICE_LEAD = 0.35
VOICE_TAIL = 0.5
CAPTION_MAX_CHARS = 64


@dataclass
class CaptionCue:
    start: float
    end: float
    text: str


@dataclass
class Segment:
    kind: str  # title | beat | end
    out_start: float
    out_end: float
    beat_id: str | None = None
    footage_start: float = 0.0
    footage_end: float = 0.0
    voice_start: float = 0.0
    voice_duration: float = 0.0
    say: str = ""
    caption: str = ""
    chapter: str | None = None
    callout: str | None = None
    zoom: str = "auto"
    highlight: bool = False
    payoff: bool = False
    url_path: str | None = None
    docs_section: str | None = None

    @property
    def duration(self) -> float:
        return self.out_end - self.out_start

    def footage_time(self, t_out: float) -> float:
        """Footage time shown at output time ``t_out`` (holds the last frame when the line runs long)."""
        local = t_out - self.out_start
        span = self.footage_end - self.footage_start
        return self.footage_start + min(max(local, 0.0), max(span - 1e-3, 0.0))


@dataclass
class Timeline:
    segments: list[Segment] = field(default_factory=list)
    captions: list[CaptionCue] = field(default_factory=list)
    duration: float = 0.0

    def beats(self) -> list[Segment]:
        return [s for s in self.segments if s.kind == "beat"]

    def at(self, t: float) -> Segment:
        for s in self.segments:
            if s.out_start <= t < s.out_end:
                return s
        return self.segments[-1]

    def chapters(self) -> list[tuple[float, float, str]]:
        out: list[tuple[float, float, str]] = []
        for s in self.beats():
            if s.chapter and (not out or out[-1][2] != s.chapter):
                if out:
                    out[-1] = (out[-1][0], s.out_start, out[-1][2])
                out.append((s.out_start, s.out_end, s.chapter))
            elif out:
                out[-1] = (out[-1][0], s.out_end, out[-1][2])
        return out

    def as_dict(self) -> dict:
        return {
            "duration": round(self.duration, 3),
            "segments": [
                {k: (round(v, 3) if isinstance(v, float) else v) for k, v in asdict(s).items()} for s in self.segments
            ],
            "captions": [{"start": round(c.start, 3), "end": round(c.end, 3), "text": c.text} for c in self.captions],
            "chapters": [{"start": round(a, 3), "end": round(b, 3), "title": t} for a, b, t in self.chapters()],
        }


def effective_beats(manifest: Manifest, edits: dict) -> list[tuple[Beat, dict]]:
    beat_edits = (edits or {}).get("beats") or {}
    out = []
    for b in manifest.beats:
        e = beat_edits.get(b.id) or {}
        if e.get("hidden"):
            continue
        out.append((b, e))
    return out


def line_text(beat: Beat, e: dict) -> str:
    return (e.get("say") or beat.say).strip()


def chunk_caption(text: str, max_chars: int = CAPTION_MAX_CHARS) -> list[str]:
    """Split a line into caption chunks at sentence and clause boundaries."""
    text = re.sub(r"\s+", " ", text.strip())
    if len(text) <= max_chars:
        return [text] if text else []
    parts = re.split(r"(?<=[.!?;:,])\s+", text)
    chunks: list[str] = []
    cur = ""
    for part in parts:
        words = part.split(" ")
        for w in words:
            cand = (cur + " " + w).strip()
            if len(cand) > max_chars and cur:
                chunks.append(cur)
                cur = w
            else:
                cur = cand
        if cur and re.search(r"[.!?]$", cur) and len(cur) > max_chars * 0.45:
            chunks.append(cur)
            cur = ""
    if cur:
        chunks.append(cur)
    # A stray last word or two ("too.") would flash by on its own; move words down from the cue
    # before it so both read evenly.
    while len(chunks) > 1 and len(chunks[-1]) < max_chars * 0.3:
        prev = chunks[-2].split(" ")
        if len(prev) < 2 or re.search(r"[.!?]$", chunks[-2]):
            break
        moved = prev.pop()
        if len(moved) + 1 + len(chunks[-1]) > max_chars:
            break
        chunks[-2], chunks[-1] = " ".join(prev), f"{moved} {chunks[-1]}"
        if len(chunks[-1]) >= len(chunks[-2]):
            break
    return chunks


def plan(
    manifest: Manifest,
    voice_durations: dict[str, float],
    edits: dict | None = None,
    style: dict | None = None,
) -> Timeline:
    edits = edits or {}
    style = style or {}
    tl = Timeline()
    t = 0.0
    if style.get("title_card", True):
        tl.segments.append(Segment(kind="title", out_start=0.0, out_end=TITLE_SECONDS))
        t = TITLE_SECONDS
    chapter: str | None = None
    for beat, e in effective_beats(manifest, edits):
        say = line_text(beat, e)
        caption = (e.get("caption") or beat.caption or say).strip()
        voice = voice_durations.get(beat.id)
        if voice is None:
            voice = speech_seconds(say)
        footage = beat.footage_duration
        dur = max(footage, VOICE_LEAD + voice + VOICE_TAIL, 1.2)
        if "chapter" in e:
            chapter = e.get("chapter") or None
        elif beat.chapter:
            chapter = beat.chapter
        seg = Segment(
            kind="beat",
            out_start=t,
            out_end=t + dur,
            beat_id=beat.id,
            footage_start=beat.footage_start,
            footage_end=beat.footage_end,
            voice_start=t + VOICE_LEAD,
            voice_duration=voice,
            say=say,
            caption=caption,
            chapter=chapter,
            callout=e.get("callout", beat.callout),
            zoom=e.get("zoom") or ("off" if style.get("zoom") == "off" else "auto"),
            highlight=bool(e.get("highlight", beat.payoff)),
            payoff=beat.payoff,
            url_path=beat.url_path,
            docs_section=beat.docs_section,
        )
        tl.segments.append(seg)
        # Caption cues, timed across the voice by character share.
        chunks = chunk_caption(caption)
        total = sum(len(c) for c in chunks) or 1
        cs = seg.voice_start
        span = max(voice, 0.8)
        for c in chunks:
            d = span * len(c) / total
            tl.captions.append(CaptionCue(start=cs, end=min(cs + d, seg.out_end), text=c))
            cs += d
        t += dur
    if not tl.beats():
        raise ValueError("Every beat is hidden; show at least one.")
    if style.get("end_card", True):
        tl.segments.append(Segment(kind="end", out_start=t, out_end=t + END_SECONDS))
        t += END_SECONDS
    tl.duration = t
    return tl


def _ts(t: float) -> str:
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def captions_vtt(tl: Timeline) -> str:
    lines = ["WEBVTT", ""]
    for i, c in enumerate(tl.captions, 1):
        lines += [str(i), f"{_ts(c.start)} --> {_ts(c.end)}", c.text, ""]
    return "\n".join(lines)


def chapters_vtt(tl: Timeline) -> str:
    lines = ["WEBVTT", ""]
    for i, (a, b, title) in enumerate(tl.chapters(), 1):
        lines += [f"chapter-{i}", f"{_ts(a)} --> {_ts(b)}", title, ""]
    return "\n".join(lines)
