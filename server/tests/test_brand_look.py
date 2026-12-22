"""The look films are cut in: learned from the product, read from the website, or set by hand."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import ImageFont

from accounts.models import Brand
from rendering import brand_fonts, pipeline
from rendering.brand_look import resolve
from rendering.engine import fonts
from rendering.engine.style import BrandLook, contrast, hex_rgb

from .conftest import as_json, manifest, upload

APP_LOOK = {"primary": "#2f6fed", "accent": "#e8590c", "background": "#ffffff", "text": "#111827",
            "heading_font": "DM Sans", "body_font": "DM Sans", "heading_weight": 700, "radius": 6}


# ---------------------------------------------------------------------------- precedence (pure)
def test_with_nothing_learned_the_defaults_are_used():
    out = resolve({}, {}, [], {})
    assert out["colors"]["primary"] == "#fb651e" and out["fonts"] == {"heading": "Source Serif 4", "body": "Inter"}
    assert set(out["sources"].values()) == {"default"}


def test_the_product_beats_the_website_and_a_hand_set_value_beats_both():
    website = {"primary": "#123456", "accent": "#16140f", "background": "#fafaf7", "text": "#16140f"}
    out = resolve(website, {"heading": "Fraunces", "body": "Inter"}, ["colors.accent"], {}, APP_LOOK)
    assert out["colors"]["primary"] == "#2f6fed" and out["sources"]["colors.primary"] == "app"
    assert out["colors"]["accent"] == "#16140f" and out["sources"]["colors.accent"] == "you"
    assert out["fonts"]["heading"] == "DM Sans" and out["design"] == {"radius": 6, "heading_weight": 700}

    no_app = resolve(website, {"heading": "Fraunces", "body": "Inter"}, [], {})
    assert no_app["colors"]["primary"] == "#123456" and no_app["sources"]["colors.primary"] == "website"
    assert no_app["fonts"]["heading"] == "Fraunces" and no_app["sources"]["fonts.body"] == "default"


def test_this_takes_look_beats_what_earlier_takes_taught():
    out = resolve({}, {}, [], {"primary": "#000080", "body_font": "Lato"}, {"primary": "#2f6fed"})
    assert out["colors"]["primary"] == "#2f6fed" and out["fonts"]["body"] == "Lato"


# ---------------------------------------------------------------------------- learning from takes
def test_an_uploaded_take_teaches_the_brand_its_products_look(owner, renders):
    resp = upload(owner.client(), manifest(look=APP_LOOK))
    assert resp.status_code == 201, resp.content
    owner.brand.refresh_from_db()
    assert owner.brand.learned_look["primary"] == "#2f6fed" and owner.brand.learned_look["body_font"] == "DM Sans"
    b = as_json(owner.client().get(f"/api/v1/brands/{owner.brand.id}"))
    assert b["look"]["colors"]["primary"] == "#2f6fed" and b["look"]["sources"]["colors.primary"] == "app"


def test_a_take_with_an_unreadable_look_still_uploads(owner, renders):
    m = manifest(look={"primary": "red", "heading_font": "x" * 200, "radius": "wide", "heading_weight": 5000})
    assert m.look.is_empty()
    assert upload(owner.client(), m).status_code == 201
    owner.brand.refresh_from_db()
    assert owner.brand.learned_look == {}


def test_the_look_is_not_signed_so_older_servers_accept_the_take():
    m = manifest(look=APP_LOOK)
    assert m.compute_confirmation_code() == manifest().compute_confirmation_code()


def test_the_render_spec_carries_the_resolved_look(owner, renders, monkeypatch, transactional_db):
    # prepare() closes stale worker connections. Use committed rows so PostgreSQL
    # may reconnect without losing an enclosing test transaction.
    from films.models import Version

    monkeypatch.setattr(pipeline, "_font_files", lambda look: {})
    owner.brand.colors = {**owner.brand.colors, "accent": "#ff0000"}
    owner.brand.locked = ["colors.accent"]
    owner.brand.save()
    v = Version.objects.get(pk=as_json(upload(owner.client(), manifest(look=APP_LOOK)))["version"])
    work = Path(pipeline.prepare(v.id))
    brand = json.loads((work / "spec.json").read_text())["brand"]
    assert brand["colors"]["primary"] == "#2f6fed" and brand["colors"]["accent"] == "#ff0000"
    assert brand["fonts"] == {"heading": "DM Sans", "body": "DM Sans"} and brand["design"]["radius"] == 6


# ---------------------------------------------------------------------------- setting it by hand
def test_a_colour_or_font_changed_by_hand_is_locked(owner):
    path = f"/api/v1/brands/{owner.brand.id}"
    c = owner.client()
    colors = {**owner.brand.colors, "primary": "#00aa55"}
    b = as_json(c.patch(path, {"colors": colors, "fonts": {"heading": "Playfair Display", "body": "Inter"}}, format="json"))
    assert b["locked"] == ["colors.primary", "fonts.heading"]  # the unchanged values lock nothing
    assert b["look"]["sources"]["colors.primary"] == "you"

    b = as_json(c.patch(path, {"locked": ["fonts.heading"]}, format="json"))  # hand the colour back
    assert b["locked"] == ["fonts.heading"]
    assert c.patch(path, {"locked": ["style.voice"]}, format="json").status_code == 400
    assert c.patch(path, {"fonts": {"heading": "<script>"}}, format="json").status_code == 400


def test_reading_the_website_again_keeps_hand_set_values(owner, monkeypatch):
    from integrations import tasks

    owner.brand.website = "https://acme.test"
    owner.brand.colors = {**owner.brand.colors, "primary": "#00aa55"}
    owner.brand.locked = ["colors.primary"]
    owner.brand.save()
    monkeypatch.setattr(tasks.brand_reader, "read_site", lambda url: {
        "name": "", "logo_png": None, "fonts": {"heading": "Fraunces", "body": "DM Sans"},
        "colors": {"primary": "#123456", "accent": "#222222", "background": "#ffffff", "text": "#111111"}})
    tasks.read_brand.apply(args=(owner.brand.id,))
    owner.brand.refresh_from_db()
    assert owner.brand.colors["primary"] == "#00aa55" and owner.brand.colors["accent"] == "#222222"
    assert owner.brand.fonts["heading"] == "Fraunces"


def test_the_migration_locks_colours_only_on_brands_without_a_website(owner):
    from importlib import import_module

    from django.apps import apps

    mig = import_module("accounts.migrations.0003_brand_learned_look_locked")
    Brand.objects.filter(pk=owner.brand.pk).update(colors={**owner.brand.colors, "primary": "#00aa55"}, locked=[])
    site = Brand.objects.create(workspace=owner.workspace, name="Site", website="https://x.test",
                                colors={**owner.brand.colors, "primary": "#123456"})
    mig.lock_hand_set_colours(apps, None)
    assert Brand.objects.get(pk=owner.brand.pk).locked == ["colors.primary"]
    assert Brand.objects.get(pk=site.pk).locked == []


# ---------------------------------------------------------------------------- rendering in it
def test_card_text_stays_readable_whatever_the_brand_picks():
    look = BrandLook.from_dict({"colors": {"background": "#ffffff", "text": "#dddddd", "primary": "#ffee00"}})
    assert contrast(look.card_text, look.card_bg) >= 4.5
    assert contrast(look.emphasis, look.card_bg) >= 2.0
    dark = BrandLook.from_dict({"colors": {"background": "#0b0d12", "text": "#e6e6e6"}, "style": {"background": "dark"}})
    assert dark.card_bg == hex_rgb("#0b0d12", (0, 0, 0)) and dark.overlay == dark.card_bg
    assert contrast(dark.card_text, dark.card_bg) >= 4.5


def test_corners_follow_the_apps_buttons():
    assert BrandLook().corner(1.0, 60) == 12.0
    assert BrandLook.from_dict({"design": {"radius": 0}}).corner(1.0, 60) == 0
    assert BrandLook.from_dict({"design": {"radius": 999}}).corner(1.0, 60) == 30  # a pill stays a pill


def test_brand_fonts_replace_the_bundled_ones_and_bad_files_are_ignored(tmp_path):
    good = tmp_path / "brand.ttf"
    good.write_bytes((fonts.FONT_DIR / "JetBrainsMono-Regular.ttf").read_bytes())
    bad = tmp_path / "bad.ttf"
    bad.write_bytes(b"not a font")
    try:
        fonts.use_brand_fonts({"sans": str(good), "serif": str(bad), "nonsense": str(good)})
        assert fonts.font_path("sans") == str(good) and fonts.font_path("serif").endswith("SourceSerif4-Medium.ttf")
        assert fonts.font("sans", 20).getname()[0] == "JetBrains Mono"
    finally:
        fonts.use_brand_fonts({})
    assert fonts.font("sans", 20).getname()[0] == "Inter"


def test_a_google_font_is_fetched_once_and_cached(monkeypatch, settings, tmp_path):
    settings.VAR_DIR = tmp_path
    settings.PFA_BRAND_FONTS = True
    ttf = (fonts.FONT_DIR / "Inter-Regular.ttf").read_bytes()
    calls: list[str] = []

    class R:
        def __init__(self, status, text="", content=b""):
            self.status_code, self.text, self.content = status, text, content

    def fake_get(url, timeout=15.0):
        calls.append(url)
        if "fonts.googleapis.com" in url:
            w = url.split("wght@")[1].split("&")[0]
            return R(200, text=f"@font-face {{ font-weight: {w}; src: url(https://fonts.gstatic.com/{w}.ttf) format('truetype'); }}")
        return R(200, content=ttf)

    monkeypatch.setattr("integrations.fetch.get", fake_get)
    files = brand_fonts.family_files("Brand Sans")
    assert sorted(files) == [400, 600, 700] and len(calls) == 6
    assert brand_fonts.family_files("Brand Sans") == files and len(calls) == 6  # cached
    roles = brand_fonts.files_for({"heading": "Brand Sans", "body": "Brand Sans"}, 700)
    assert roles["sans-bold"].endswith("700.ttf") and roles["serif"].endswith("700.ttf")
    ImageFont.truetype(roles["sans"], 20)


def test_a_font_google_does_not_have_falls_back_and_is_not_asked_for_again(monkeypatch, settings, tmp_path):
    settings.VAR_DIR = tmp_path
    settings.PFA_BRAND_FONTS = True
    calls: list[str] = []

    class R:
        status_code, text, content = 400, "", b""

    monkeypatch.setattr("integrations.fetch.get", lambda url, timeout=15.0: calls.append(url) or R())
    assert brand_fonts.files_for({"heading": "Acme Grotesk", "body": "Inter"}) == {"heading_family": "Acme Grotesk", "body_family": "Inter"}
    n = len(calls)
    assert brand_fonts.family_files("Acme Grotesk") == {} and len(calls) == n


def test_bundled_families_and_offline_servers_never_fetch(monkeypatch, settings, tmp_path):
    settings.VAR_DIR = tmp_path
    monkeypatch.setattr("integrations.fetch.get", lambda *a, **k: pytest.fail("fetched"))
    assert brand_fonts.family_files("Inter")[700].name == "Inter-Bold.ttf"
    settings.PFA_BRAND_FONTS = False
    assert brand_fonts.family_files("DM Sans") == {}


@pytest.mark.parametrize(("paper", "ink"), [("#ffffff", "#0a0a0a"), ("#151515", "#eeeeee")])
def test_neutral_product_does_not_inherit_the_last_products_accent(paper, ink):
    sample = {"background": paper, "text": ink, "primary": None, "accent": None}
    result = resolve({}, {}, [], APP_LOOK, sample)
    assert result["colors"] == {"background": paper, "text": ink, "primary": ink, "accent": ink}
    locked = resolve({"primary": "#00aa33"}, {}, ["colors.primary"], APP_LOOK, sample)
    assert locked["colors"]["primary"] == "#00aa33"
    low_contrast = resolve({}, {}, [], {}, {"background": "#ffffff", "text": "#cccccc"})
    assert low_contrast["sources"]["colors.primary"] == "default"


def test_product_identity_is_scoped_to_a_film(owner):
    from rendering.brand_look import film_look

    b = owner.brand
    b.colors = {**b.colors, "primary": "#7862ab"}
    m = {"app_name": None, "display_host": "app.blue-fox.test", "kicker": "Blue Fox",
         "look": {"text": "#000000", "background": "#ffffff"}}
    assert film_look(b, m, {})["identity"] == {"name": "Blue Fox", "primary": "#000000", "monochrome": True}
    m["kicker"] = "New release"
    assert film_look(b, m, {})["identity"]["name"] == b.name
    m["app_name"] = "Slate"
    assert film_look(b, m, {"palette": "brand"})["identity"]["primary"] == "#7862ab"
    assert film_look(b, m, {})["identity"]["name"] == "Slate"
    own = film_look(b, m, {"product_name": "North", "palette": "monochrome"})
    assert own["identity"]["name"] == "North" and own["identity"]["monochrome"]
    assert b.colors["primary"] == "#7862ab"
