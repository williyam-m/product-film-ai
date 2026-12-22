"""Read-only storyboard estimates. Use the same patch and time math as a real cut."""

from __future__ import annotations

from pfa.lint import lint_line
from pfa.manifest import Manifest
from rendering.brand_look import film_look
from rendering.engine.timeline import plan

from .models import Film
from .services import prepare_edits


def storyboard(film: Film, edits: dict, base_version: int | None) -> dict:
    take, base, merged = prepare_edits(film, edits, base_version)
    manifest = Manifest.model_validate(take.manifest)
    style = {**film.brand.resolved_style, **merged.get("style", {})}
    tl = plan(manifest, {}, merged, style)
    result = tl.payoff()
    clip = tl.social(manifest.fps, style)
    notes = []
    if not result.payoff:
        notes.append("The final step supplies the result. Pick a payoff to use a different shot.")
    if clip["partial"]:
        notes.append("The result alone exceeds 30 seconds. The clip starts partway through it. Split or shorten this step.")
    elif len(clip["beats"]) < len(tl.beats()):
        notes.append("The clip uses complete steps ending at the result. Check that its first line makes sense alone.")
    if not style["burn_captions"] and style["voice"] == "none":
        notes.append("For silent playback, burn in captions so downloaded videos carry the script.")
    if len((merged.get("headline") or merged.get("title") or manifest.title).split()) > 10:
        notes.append("Try a shorter headline that names the benefit in a single glance.")
    if not merged.get("cta", manifest.cta):
        notes.append("For a launch, give viewers one next step with an action button in Script.")
    beats = []
    for seg in tl.beats():
        hold = max(0, seg.duration - (seg.footage_end - seg.footage_start))
        hints = lint_line(seg.say, seg.caption if seg.caption != seg.say else None)
        if hold > 2:
            hints.append(f"The picture holds for {hold:.1f}s. Trim this line or show more of the action.")
        if len(seg.caption) > 20 * max(seg.voice_duration, 0.8):
            hints.append("This caption may be hard to read in time. Shorten the caption or give it a longer spoken line.")
        beats.append({"id": seg.beat_id, "say": seg.say, "start": round(seg.out_start, 2),
                      "seconds": round(seg.duration, 1), "hold": round(hold, 1), "notes": hints})
    identity = film_look(film.brand, take.manifest, merged)["identity"]
    return {"identity": identity, "baseVersion": base.pk if base else None, "duration": round(tl.duration, 1), "beats": beats,
            "payoff": result.beat_id, "social": clip, "notes": notes}
