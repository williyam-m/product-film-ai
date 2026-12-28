"""The web app from a terminal (`pfa films`, `pfa brand`, …) and its Super mode styling."""

from __future__ import annotations

import json

import httpx
import pytest

from pfa import cli, term
from pfa.api import Api, ApiError

ME = {
    "id": 1, "email": "founder@acme.test", "name": "Founder", "role": "owner",
    "workspace": {"id": 1, "name": "Acme"}, "workspaces": [{"id": 1, "name": "Acme", "role": "owner"}],
    "brands": [
        {"id": 1, "name": "Acme", "website": "", "embed_key": "pk_a", "colors": {"primary": "#fb651e"}},
        {"id": 2, "name": "Initech", "website": "", "embed_key": "pk_i", "colors": {"primary": "#123456"}},
    ],
    "publicUrl": "http://films.test", "webUrl": "http://films.test", "token": {"kind": "personal"},
}
FILM = {"id": "film_abc", "slug": "s1", "title": "Send an invoice", "kind": "web", "status": "ready", "duration": 48.0,
        "views": 3, "updated_at": "2026-01-01T00:00:00Z", "visibility": "unlisted", "progress": None}


class FakeApi:
    """Records every call and answers from a table of (method, path prefix) -> body."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.calls: list[tuple[str, str, object]] = []

    def __call__(self, api, method, path, **kw):
        self.calls.append((method, path, kw.get("json")))
        for (m, prefix), body in self.answers.items():
            if m == method and path.split("?")[0] == prefix:
                if isinstance(body, Exception):
                    raise body
                return body(path, kw.get("json")) if callable(body) else body
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("PFA_TOKEN", "pfa_test")
    monkeypatch.setenv("PFA_STYLE", "plain")
    monkeypatch.delenv("PFA_BRAND_ID", raising=False)

    def install(answers: dict) -> FakeApi:
        f = FakeApi({("GET", "me"): ME, **answers})
        monkeypatch.setattr(Api, "request", lambda self, method, path, **kw: f(self, method, path, **kw))
        return f

    return install


def run(*argv: str) -> int:
    term.configure()
    return cli.main(list(argv))


def test_films_list_uses_the_current_brand_and_reads_like_the_web_app(fake, capsys):
    api = fake({("GET", "films"): [FILM]})
    assert run("films") == 0
    out = capsys.readouterr().out
    assert "Films" in out and "film_abc" in out and "[Ready]" in out and "0:48" in out
    assert api.calls[-1][1] == "films?brand=1"
    assert run("films", "--stale", "--brand", "Initech") == 0
    assert api.calls[-1][1] == "films?brand=2&stale=1"


def test_film_library_can_search_review_cuts_and_paginate(fake, capsys):
    result = {"items": [FILM], "page": 2, "total": 30, "limit": 20}
    api = fake({("GET", "films"): result})
    assert run("films", "--search", "send link", "--review", "--kind", "web", "--sort", "views", "--page", "2", "--limit", "20") == 0
    assert api.calls[-1][1] == "films?brand=1&search=send+link&review=1&kind=web&sort=views&page=2&limit=20"
    assert "Page 2" in capsys.readouterr().out
    assert run("films", "list", "--limit", "20", "--json") == 0
    assert json.loads(capsys.readouterr().out) == result
    assert "page=1&limit=20" in api.calls[-1][1]
    assert run("films", "--limit", "101") == 2


def test_review_action_and_comments_pin_the_right_cut(fake):
    api = fake({("POST", "films/film_abc/versions"): {"id": 9, "number": 2, "take_number": 1},
                ("GET", "films/film_abc/versions"): [{"id": 9, "number": 2}],
                ("POST", "films/film_abc/comments"): {"id": "c1", "t": 5}})
    assert run("films", "edit", "film_abc", "--action", "Try it", "https://acme.test", "--draft") == 0
    assert api.calls[-1][2] == {"draft": True, "edits": {"cta": {"label": "Try it", "url": "https://acme.test"}}}
    assert run("films", "edit", "film_abc", "--remove-action", "--draft") == 0
    assert api.calls[-1][2]["edits"] == {"cta": None}
    assert run("comments", "add", "film_abc", "Watch this", "--at", "0:05", "--version", "v2") == 0
    assert api.calls[-1][2]["version"] == 9


def test_json_flag_prints_the_api_answer_anywhere_on_the_line(fake, capsys):
    fake({("GET", "films"): [FILM]})
    assert run("--json", "films") == 0
    assert json.loads(capsys.readouterr().out) == [FILM]
    assert run("films", "list", "--json") == 0
    assert json.loads(capsys.readouterr().out) == [FILM]


def test_learning_paths_use_reviewed_revisions_and_explicit_confirmation(fake, capsys):
    key = "path_" + "a" * 20
    path = {"id": key, "revision": 3, "title": "Getting paid", "description": "From draft to paid", "films": [FILM],
            "url": None, "embed_html": None, "stats": {}, "hidden": 0}
    endpoint = "paths/" + key
    api = fake({("GET", "films"): [FILM], ("GET", endpoint): path, ("POST", "paths"): path, ("POST", endpoint): path,
                ("GET", "paths"): {"items": [path], "total": 1}, ("DELETE", endpoint): {}})
    assert run("films", "--shareable") == 0 and "shareable=1" in api.calls[-1][1]
    assert run("paths", "create", "--title", "Getting paid", "--films", FILM["id"]) == 0
    assert api.calls[-1][2] == {"title": "Getting paid", "description": "", "films": ["film_abc"], "brand": 1}
    assert run("paths", "--search", "paid") == 0 and "search=paid" in api.calls[-1][1]
    assert run("paths", "show", key) == 0
    assert "Getting paid" in capsys.readouterr().out
    assert run("paths", "edit", key, "--revision", "3", "--title", "Invoicing") == 0
    assert api.calls[-1][2] == {"revision": 3, "action": "save", "title": "Invoicing", "description": "From draft to paid",
                               "films": ["film_abc"]}
    assert run("paths", "publish", key, "--revision", "2", "--yes") == 2 and api.calls[-1][0] == "GET"
    assert run("paths", "publish", key, "--revision", "3") == 2 and api.calls[-1][0] == "GET"
    assert run("paths", "publish", key, "--revision", "3", "--yes") == 0
    assert api.calls[-1][2]["action"] == "publish"
    assert run("paths", "delete", key, "--revision", "3", "--yes") == 0
    assert api.calls[-1] == ("DELETE", endpoint, {"revision": 3})


def test_path_check_exit_status_and_report(fake, capsys):
    key = "path_" + "a" * 20
    report = {"revision": 1, "lessons": [{"id": "film_a", "issues": ["translation_missing"]}], "ready": False}
    api = fake({("GET", "paths/" + key + "/check"): report})
    assert run("paths", "check", key, "--lang", "es", "--draft", "--json") == 1
    assert api.calls[-1][1].endswith("?lang=es&draft=1")
    assert json.loads(capsys.readouterr().out) == report
    report.update(ready=True, lessons=[{"id": "film_a", "title": "Demo", "issues": []}])
    assert run("paths", "check", key) == 0
    assert "Ready" in capsys.readouterr().out


def test_studio_edits_become_one_new_version(fake, capsys):
    api = fake({("POST", "films/film_abc/versions"): {"id": 9, "number": 2, "take_number": 1}})
    assert run("films", "edit", "film_abc", "--title", "Invoices", "--say", "b1=Every invoice.", "--cut", "b3",
               "--style", "voice=en-GB-SoniaNeural", "--style", "music_volume=0.2", "--style", "cursor=off") == 0
    method, path, body = api.calls[-1]
    assert (method, path) == ("POST", "films/film_abc/versions")
    assert body == {"edits": {"title": "Invoices", "beats": {"b1": {"say": "Every invoice."}, "b3": {"hidden": True}},
                              "style": {"voice": "en-GB-SoniaNeural", "music_volume": 0.2, "cursor": False}}}
    assert "version 2" in capsys.readouterr().out
    assert run("films", "edit", "film_abc", "--title", "Preview", "--draft") == 0
    assert api.calls[-1][2] == {"draft": True, "edits": {"title": "Preview"}}
    assert run("films", "render", "film_abc", "--draft") == 0
    assert api.calls[-1][2] == {"draft": True, "edits": {}}


def test_mistakes_are_said_plainly_without_calling_the_server(fake, capsys):
    api = fake({})
    assert run("films", "edit", "film_abc") == 2
    assert "Nothing to change" in capsys.readouterr().err
    assert run("films", "edit", "film_abc", "--style", "sparkle=1") == 2
    assert "Unknown style key" in capsys.readouterr().err
    assert run("posts", "add", "--film", "film_abc", "--platform", "x", "--text", "x" * 281) == 2
    assert "at most 280" in capsys.readouterr().err
    assert [c for c in api.calls if c[1] != "me"] == []


def test_server_errors_exit_1_with_the_servers_words(fake, capsys):
    fake({("POST", "films/film_abc/versions/7/publish"): ApiError(400, "400: Only a ready version can be published."),
          ("GET", "films/film_abc/versions"): [{"id": 7, "number": 1, "status": "failed"}]})
    assert run("films", "publish", "film_abc", "v1") == 1
    assert "Only a ready version" in capsys.readouterr().err
    assert run("films", "publish", "film_abc", "v4") == 2


def test_destructive_commands_ask_first(fake, capsys):
    api = fake({("DELETE", "films/film_abc"): {}})
    assert run("films", "trash", "film_abc") == 2  # no terminal to ask on: needs --yes
    assert "--yes" in capsys.readouterr().err
    assert not any(m == "DELETE" for m, _, _ in api.calls)
    assert run("films", "trash", "film_abc", "--yes") == 0
    assert ("DELETE", "films/film_abc", None) in api.calls


def test_brand_set_merges_colours_and_style(fake):
    brand = {**ME["brands"][0], "colors": {"primary": "#fb651e", "accent": "#16140f", "background": "#f5f5ee", "text": "#16140f"},
             "style": {"voice": "en-US-AndrewNeural", "music": "calm"}}
    api = fake({("GET", "brands/1"): brand, ("PATCH", "brands/1"): brand})
    assert run("brand", "set", "colors.primary=#000000", "style.music=focus", "pr_films=on", "repo_remotes=a,b") == 0
    body = api.calls[-1][2]
    assert body["colors"]["primary"] == "#000000" and body["colors"]["accent"] == "#16140f"
    assert body["style"] == {"voice": "en-US-AndrewNeural", "music": "focus"}
    assert body["pr_films"] is True and body["repo_remotes"] == ["a", "b"]


def test_brand_use_is_remembered(fake, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("PFA_HOME", str(tmp_path))
    api = fake({("GET", "films"): []})
    assert run("brand", "use", "Initech") == 0
    assert json.loads((tmp_path / "config.json").read_text())["brandId"] == "2"
    assert run("films") == 0
    assert api.calls[-1][1] == "films?brand=2"


def test_record_makes_the_prompt(fake, capsys):
    api = fake({("POST", "record/prompt"): {"prompt": "Use product-film-ai to …", "requestId": "req_1", "token": "pfa_c",
                                            "install": ""}})
    assert run("record", "--feature", "feat_1", "--notes", "short") == 0
    assert api.calls[-1][2] == {"brand": 1, "featureIds": ["feat_1"], "docsSectionIds": [], "film": None,
                                "instructions": "short", "ownLogin": False, "mode": "film"}
    assert "req_1" in capsys.readouterr().out


def test_record_refuses_an_agent_that_is_not_installed_before_making_a_request(fake, capsys, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    api = fake({})
    assert run("record", "--run", "codex") == 2
    assert not any(p == "record/prompt" for _, p, _ in api.calls)


def test_posts_and_comments_send_what_the_planner_and_studio_send(fake):
    api = fake({("POST", "posts"): {"posts": [{"id": "post_1", "status": "draft"}]},
                ("POST", "films/film_abc/comments"): {"t": 72.0, "line": "", "sent_to_agent": True}})
    assert run("posts", "add", "--film", "film_abc", "--platform", "linkedin", "--text", "Hello") == 0
    assert api.calls[-1][2] == {"posts": [{"film": "film_abc", "platform": "linkedin", "text": "Hello"}], "schedule": False}
    assert run("comments", "add", "film_abc", "Louder", "--at", "1:12") == 0
    assert api.calls[-1][2] == {"body": "Louder", "t": 72.0, "send_to_agent": True}


def test_download_saves_into_a_folder(fake, tmp_path, monkeypatch):
    film = {**FILM, "latest_version": {"status": "ready", "number": 2, "video_url": "http://elsewhere/media/v.mp4"}}
    fake({("GET", "films/film_abc"): film})
    got = {}

    def download(self, url, dest):
        got["url"], got["dest"] = url, dest
        dest.write_bytes(b"mp4")
        return 3

    monkeypatch.setattr(Api, "download", download)
    assert run("films", "download", "film_abc", "-o", str(tmp_path / "out") + "/") == 0
    assert got["dest"] == tmp_path / "out" / "s1.mp4" and got["dest"].read_bytes() == b"mp4"


def test_prompts_and_styles_work_without_an_account(monkeypatch, capsys):
    monkeypatch.delenv("PFA_TOKEN", raising=False)
    monkeypatch.setenv("PFA_STYLE", "plain")
    assert run("prompts") == 0
    assert "record_film" in capsys.readouterr().out
    assert run("prompt", "record_film", "--feature", "Recurring invoices") == 0
    assert "Recurring invoices" in capsys.readouterr().out
    assert run("prompt", "translate_film", "--arg", "versionId=3", "--arg", "language=es") == 0
    assert "film_save_translation" in capsys.readouterr().out
    assert run("styles", "--json") == 0
    assert any(v["id"] == "en-GB-SoniaNeural" for v in json.loads(capsys.readouterr().out)["voices"])


def test_no_server_says_how_to_start_one(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("PFA_TOKEN", raising=False)
    monkeypatch.setenv("PFA_HOME", str(tmp_path))
    assert run("films") == 1
    assert "scripts/local.sh" in capsys.readouterr().err


# ---------------------------------------------------------------------------- Super mode
def test_super_mode_paints_with_the_web_apps_tokens(monkeypatch):
    monkeypatch.setenv("PFA_STYLE", "super")
    monkeypatch.setenv("COLORTERM", "truecolor")
    term.configure()
    assert term.mode() == "super"
    assert term.accent("x") == "\x1b[38;2;255;98;53mx\x1b[0m"  # --orange #ff6235
    assert term.muted("x") == "\x1b[38;2;103;102;108mx\x1b[0m"  # --muted #67666c
    ready = term.pill("ready")  # .pill.ready: --green on --green-soft
    assert "38;2;22;96;67" in ready and "48;2;222;247;233" in ready and "Ready" in ready
    assert "Waiting for you" in term.pill("waiting") and "38;2;121;80;14" in term.pill("waiting")  # amber, as StatusPill
    assert term.visible_len(term.pill("ready")) == len(" ● Ready ")


def test_super_mode_falls_back_to_256_colours(monkeypatch):
    monkeypatch.setenv("PFA_STYLE", "super")
    monkeypatch.delenv("COLORTERM", raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "xterm")
    term.configure()
    assert term.accent("x") == "\x1b[38;5;203mx\x1b[0m"
    assert term.xterm256(0xF5, 0xF5, 0xEE) == 255


def test_plain_and_json_modes_have_no_colour(monkeypatch):
    monkeypatch.setenv("PFA_STYLE", "super")
    term.configure(plain=True)
    assert term.pill("ready") == "[Ready]" and term.accent("x") == "x"
    term.configure(json_out=True)
    assert term.is_json() and term.paint("x", "orange") == "x"
    term.configure()
    monkeypatch.delenv("PFA_STYLE")
    monkeypatch.setenv("NO_COLOR", "1")
    assert term.mode() == "plain"


def test_time_formats_match_the_web_app():
    assert term.fmt_time(48.6) == "0:48" and term.fmt_time(125) == "2:05"
    assert term.ago(None) == "never"
    assert term.progress(0.5, "Rendering", bar=10).startswith("[#####-----]  50%")


def test_every_web_command_has_help(capsys):
    for cmd in ("films", "comments", "booth", "record", "activity", "features", "docs", "posts", "runners", "jobs", "brand",
                "team", "tokens", "ci", "whoami", "open", "styles", "prompts", "prompt"):
        with pytest.raises(SystemExit) as e:
            cli.main([cmd, "-h"])
        assert e.value.code == 0, cmd
    assert "the web app, from the terminal" in _help(capsys)


def _help(capsys) -> str:
    with pytest.raises(SystemExit):
        cli.main(["-h"])
    return capsys.readouterr().out


def test_strip_ansi_removes_colour():
    assert term.strip_ansi("\x1b[1;38;2;1;2;3mhi\x1b[0m") == "hi"


def test_comments_film_is_short_for_comments_list(fake, capsys):
    api = fake({("GET", "films/film_abc/comments"): {"comments": []}})
    assert run("comments", "film_abc") == 0
    assert api.calls[-1][1].startswith("films/film_abc/comments")


def test_publish_takes_yes_and_download_takes_to(fake, tmp_path, monkeypatch):
    film = {**FILM, "latest_version": {"id": 7, "status": "ready", "number": 2, "video_url": "http://x/v.mp4"},
            "versions": [{"id": 7, "number": 2, "status": "ready"}]}
    fake({("GET", "films/film_abc"): film, ("GET", "films/film_abc/versions"): film["versions"],
          ("POST", "films/film_abc/versions/7/publish"): {**film, "published_version": {"number": 2}}})
    assert run("films", "publish", "film_abc", "--yes") == 0
    monkeypatch.setattr(Api, "download", lambda self, url, dest: dest.write_bytes(b"x") or 1)
    assert run("films", "download", "film_abc", "--to", str(tmp_path) + "/") == 0
    assert (tmp_path / "s1.mp4").exists()
    assert run("films", "download", "film_abc", "--what", "guide", "--lang", "es", "--to", str(tmp_path)) == 0
    assert (tmp_path / "s1.es.v2.guide.zip").exists()


def test_agent_commands_take_plain_and_json_after_the_command(capsys):
    assert cli.main(["tools", "--json"]) == 0
    tools = json.loads(capsys.readouterr().out)
    assert any(t["name"] == "film_beat" for t in tools)
    assert cli.main(["tools", "film_beat", "--plain"]) == 0
    assert "film_beat(" in capsys.readouterr().out


def test_terminal_films_draw_symbols_the_font_lacks():
    from PIL import Image, ImageDraw

    from pfa.recorder.terminal import draw_symbol

    for ch in "─│┌━●▶→✓✗█░":
        im = Image.new("RGB", (20, 30))
        assert draw_symbol(ImageDraw.Draw(im), ch, 0, 0, 20, 30, (255, 255, 255)), ch
        assert im.getbbox(), ch
    assert not draw_symbol(ImageDraw.Draw(Image.new("RGB", (20, 30))), "A", 0, 0, 20, 30, (255, 255, 255))


def test_export_checks_language_and_compares_course_without_extracting(fake, capsys, monkeypatch, tmp_path):
    from zipfile import ZipFile

    key = "path_" + "b" * 20
    saved = {"release": "a" * 64, "language": "es"}
    report = {"ready": True, "release": saved["release"], "revision": 2, "lessons": [{"id": "a", "issues": []}]}
    api = fake({("GET", "paths/" + key + "/check"): report})

    def download(self, url, dest):
        assert url == f"/api/v1/paths/{key}/course.zip?lang=es&release=" + saved["release"]
        with ZipFile(dest, "w") as bundle:
            bundle.writestr("release.json", json.dumps(saved))
            bundle.writestr("ignore", b"ignored")
        return dest.stat().st_size

    monkeypatch.setattr(Api, "download", download)
    args = ("paths", "export", key, "--lang", "es", "--to", str(tmp_path))
    assert run(*args, "--release", "0" * 64) == 2
    assert not list(tmp_path.iterdir())
    capsys.readouterr()
    assert run(*args, "--json") == 0
    file = json.loads(capsys.readouterr().out)["file"]
    assert file.endswith("-es-aaaaaaaaaaaa.zip")
    check = ("paths", "check", key, "--against", file, "--json")
    assert run(*check) == 0
    assert api.calls[-1][1].endswith("/check?lang=es")
    assert json.loads(capsys.readouterr().out)["matches"] is True
    report["release"] = "c" * 64
    assert run(*check) == 1
    assert json.loads(capsys.readouterr().out)["matches"] is False
    assert run(*check, "--draft") == 2
    assert not (tmp_path / "ignore").exists()
    report["ready"] = False
    assert run(*args) == 2
    assert run("paths", "check", key, "--against", str(tmp_path / "missing.zip")) == 2


def test_impact_can_pin_publication_to_a_reviewed_cut(fake, capsys):
    review = "e" * 64
    versions = [{"id": 16, "number": 3, "status": "ready"}]
    report = {"review": review, "video_available": True, "lost_languages": ["es"]}
    api = fake({("GET", "films/film_abc/versions"): versions, ("GET", "versions/16/impact"): report,
                ("POST", "films/film_abc/versions/16/publish"): {"published_version": versions[0]}})
    assert run("films", "impact", "film_abc", "v3", "--json") == 0
    assert json.loads(capsys.readouterr().out)["lost_languages"] == ["es"]
    report.update(candidate={"title": "Start", "number": 3, "tour": True,
                             "action": {"label": "Try it", "url": "https://example.org"}},
                  live=None, visibility="unlisted", added_languages=[], open_threads=0,
                  docs_sections=0, path_count=0, paths=[])
    assert run("films", "impact", "film_abc", "v3") == 0
    assert "https://example.org" in capsys.readouterr().out
    assert run("films", "publish", "film_abc", "v3", "--review", review) == 0
    assert api.calls[-1][2] == {"review": review}


def test_record_brief_and_non_rendering_edit_check(fake, capsys):
    report = {"duration": 18, "social": {"format": "9:16", "seconds": 12}, "payoff": "b2", "beats": [], "notes": []}
    api = fake({("POST", "record/prompt"): {"prompt": "Record", "requestId": "req_1"},
                ("POST", "films/film_abc/plan"): report})
    assert run("record", "--profile", "launch", "--audience", "designers", "--seconds", "15", "--hook", "story",
               "--format", "9:16", "--outcome", "review designs") == 0
    assert api.calls[-1][2]["brief"] == {"profile": "launch", "audience": "designers", "seconds": 15, "hook": "story",
                                         "format": "9:16", "outcome": "review designs"}
    capsys.readouterr()
    assert run("films", "edit", "film_abc", "--check", "--style", "progress=off", "--style", "social_format=9:16",
               "--product-name", "Slate", "--palette", "monochrome", "--trim-end", "b1=0.75",
               "--payoff", "b2", "--headline", "One review", "--json") == 0
    assert json.loads(capsys.readouterr().out) == report
    assert api.calls[-1][2] == {"edits": {"style": {"progress": False, "social_format": "9:16"},
                                        "beats": {"b1": {"trim_end": 0.75}}, "product_name": "Slate",
                                        "palette": "monochrome", "payoff": "b2", "headline": "One review"}}
    assert not any(path.endswith("/versions") for _, path, _ in api.calls)


def test_video_download_pins_only_the_published_dub(fake, tmp_path, monkeypatch):
    film = {**FILM, "latest_version": {"id": 7, "status": "ready", "number": 2, "video_url": "http://x/master.mp4"}}
    track = {"published_dub": "", "dub": {"id": "a" * 32, "status": "ready"}}
    fake({("GET", "films/film_abc"): film, ("GET", "versions/7/languages/es"): track})
    downloads = []
    monkeypatch.setattr(Api, "download", lambda self, url, dest: downloads.append((url, dest)) or 5)
    args = ("films", "download", "film_abc", "--to", str(tmp_path), "--lang")
    assert run(*args, "../es") == 2
    assert run(*args, "es") == 2
    assert not downloads
    track["published_dub"] = "b" * 32
    assert run(*args, "es") == 0
    assert downloads == [("/api/v1/versions/7/languages/es/" + "b" * 32 + ".mp4?released=1", tmp_path / "s1.es.v2.mp4")]


def test_read_path_uses_the_public_url_without_workspace_credentials(monkeypatch, capsys):
    key = "path_" + "x" * 20
    monkeypatch.setenv("PFA_TOKEN", "pfa_private")
    monkeypatch.setenv("PFA_API_URL", "https://guide.test")

    def reply(req):
        assert "authorization" not in req.headers and req.method == "GET"
        assert req.url.host == "guide.test"
        if req.url.path == f"/learn/{key}/guide.json":
            assert dict(req.url.params) == {"lang": "es", "q": "total & tax", "outline": "1"}
            return httpx.Response(200, json={"lessons": [{"slug": "abc"}]})
        assert req.url.path == f"/learn/{key}/guide.md" and req.url.params["film"] == "abc"
        return httpx.Response(200, text="# Invoices\n", headers={"content-type": "text/markdown; charset=utf-8"})

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    assert run("paths", "read", key, "--lang", "es", "--search", "total & tax", "--outline", "--json") == 0
    assert json.loads(capsys.readouterr().out)["lessons"][0]["slug"] == "abc"
    assert run("paths", "read", key, "--film", "abc") == 0
    assert capsys.readouterr().out == "# Invoices\n"
    assert run("paths", "read", "../x") == 2
