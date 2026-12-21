from __future__ import annotations

import pytest
from pydantic import ValidationError

from pfa.lint import lint_line, speech_seconds
from pfa.manifest import MAX_BEATS, Manifest


def _manifest(**over) -> Manifest:
    data = {
        "kind": "web",
        "title": "Send your first invoice",
        "beats": [
            {"id": "b1", "say": "Open a new invoice for Northwind.", "footage_start": 0, "footage_end": 2.0},
            {"id": "b2", "say": "Send it, and Northwind gets a payment link.", "payoff": True,
             "footage_start": 2.0, "footage_end": 4.5},
        ],
    }
    data.update(over)
    return Manifest.model_validate(data)


def test_confirmation_code_is_stable_and_covers_the_content():
    m = _manifest()
    code = m.compute_confirmation_code()
    assert len(code) == 12
    assert code == _manifest().compute_confirmation_code()
    # The code itself is not part of what it signs.
    m.confirmation_code = code
    assert m.compute_confirmation_code() == code
    # Any change to what the film shows or says changes it.
    assert _manifest(title="Another title").compute_confirmation_code() != code
    changed = _manifest()
    changed.beats[0].say = "Open a new invoice for Globex."
    assert changed.compute_confirmation_code() != code


def test_footage_duration_sums_the_beats():
    assert _manifest().footage_duration == pytest.approx(4.5)


def test_cta_must_be_https():
    with pytest.raises(ValidationError):
        _manifest(cta={"label": "Try it", "url": "http://acme.test"})
    assert _manifest(cta={"label": "Try it", "url": "https://acme.test"}).cta.url == "https://acme.test"


def test_a_take_has_limits():
    beat = {"id": "b", "say": "A line.", "footage_start": 0, "footage_end": 1}
    with pytest.raises(ValidationError):
        _manifest(beats=[beat] * (MAX_BEATS + 1))
    with pytest.raises(ValidationError):
        _manifest(beats=[])
    with pytest.raises(ValidationError):
        _manifest(beats=[{**beat, "say": "x" * 401}])


@pytest.mark.parametrize("beat_id", ["b" * 11, "../x", "b 1", ""])
def test_a_beat_id_is_a_short_path_safe_name(beat_id):
    """The server stores 10 characters and names the beat's voice file after the id."""
    with pytest.raises(ValidationError, match="beats.0.id"):
        _manifest(beats=[{"id": beat_id, "say": "A line.", "footage_start": 0, "footage_end": 1}])


def test_beat_ids_are_unique():
    beat = {"id": "b1", "say": "A line.", "footage_start": 0, "footage_end": 1}
    with pytest.raises(ValidationError, match="unique"):
        _manifest(beats=[beat, {**beat, "footage_start": 1, "footage_end": 2}])


@pytest.mark.parametrize("value", [float("inf"), float("nan")])
def test_no_number_in_a_take_is_infinite(value):
    """JSON has no inf or NaN: a take carrying one could not be stored or rendered."""
    with pytest.raises(ValidationError):
        _manifest(beats=[{"id": "b1", "say": "A line.", "footage_start": 0, "footage_end": value}])
    with pytest.raises(ValidationError):
        _manifest(viewport={"width": 640, "height": 400}, beats=[
            {"id": "b1", "say": "A line.", "footage_start": 0, "footage_end": 1,
             "steps": [{"index": 0, "action": "click", "t_start": 0, "t_end": value}]}])


def test_lint_nudges_lines_toward_speech():
    assert lint_line("") == ["The line is empty."]
    assert any("filler" in n for n in lint_line("Now we open the invoice."))
    assert any("Let's" in n for n in lint_line("Let's open the invoice."))
    assert any("not where to click" in n for n in lint_line("Click on the button to save."))
    assert any("URL" in n for n in lint_line("Open https://acme.test/invoices to start."))
    assert any("caption" in n for n in lint_line("Type /approve in the box."))
    assert lint_line("Type slash approve in the box.", caption="/approve") == []
    assert lint_line("Send it, and Northwind gets a payment link.") == []


def test_lint_warns_when_the_line_outruns_the_footage():
    line = "Every invoice you send lives here, with its status, its due date and who owes you what."
    assert speech_seconds(line) > 4
    assert any("last frame will hold" in n for n in lint_line(line, footage_seconds=1.0))
    assert not any("last frame will hold" in n for n in lint_line(line, footage_seconds=10.0))


def test_a_learned_look_keeps_what_parses_and_drops_the_rest():
    from pfa.manifest import Look

    look = Look.model_validate({"primary": "#2F6FED", "accent": "rgb(1,2,3)", "heading_font": "'DM Sans'",
                                "body_font": "x;}{", "heading_weight": "700", "radius": "6.25", "extra": 1})
    assert look.primary == "#2f6fed" and look.accent is None
    assert look.heading_font == "DM Sans" and look.body_font is None
    assert look.heading_weight == 700 and look.radius == 6.2
    assert Look.model_validate({"radius": float("nan"), "heading_weight": 50}).is_empty()


def test_review_covers_every_card_and_overlay():
    from pfa.secrets import SecretScanner

    value = "secret-from-local-env"
    m = _manifest(title=value, kicker=value, cta={"label": value, "url": f"https://example.com/{value}"})
    m.beats[1].callout = m.beats[0].chapter = value
    findings = SecretScanner({"SECRET": value}).scan_many(m.review_text())
    assert {f.where for f in findings} == {"title", "kicker", "action", "action link", "b2 callout", "b1 chapter"}
    assert value not in str(findings)


@pytest.mark.parametrize("extra", [{"fps": 0}, {"fps": 600}, {"viewport": {"width": 0, "height": 200}}])
def test_invalid_render_dimensions_are_rejected(extra):
    with pytest.raises(ValidationError):
        _manifest(**extra)
