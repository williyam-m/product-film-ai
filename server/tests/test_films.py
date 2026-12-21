"""Takes, films, versions, comments, the booth and staleness: the API coding agents and the studio use."""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import ApiToken
from films.models import Comment, Film, RecordRequest, Version, VoiceTake

from .conftest import as_json, fake, film_with_take, manifest, take_files, upload


def _ready(v: Version) -> Version:
    v.status, v.progress = Version.READY, 1.0
    v.save()
    return v


# ---------------------------------------------------------------------------- uploading a take
def test_an_upload_makes_a_film_and_queues_its_render(owner, renders):
    resp = upload(owner.client())
    assert resp.status_code == 201, resp.content
    data = as_json(resp)
    film = Film.objects.get(public_id=data["film"])
    assert (data["take"], data["status"], data["awaitingPublish"]) == (1, "queued", False)
    assert data["studioUrl"] == f"http://testserver/studio/{film.public_id}"
    assert data["shareUrl"] == f"http://testserver/f/{film.slug}"
    assert data["watch"] == f"pfa watch-comments {film.public_id}"
    assert (film.title, film.kind, film.brand, film.created_by) == ("Send your first invoice", "web", owner.brand, owner.user)
    take = film.latest_take
    assert take.git_commit == "a" * 40 and take.footage_seconds == pytest.approx(3.0)
    assert renders == [data["version"]]


def test_a_take_must_carry_the_code_film_review_gave(owner):
    resp = upload(owner.client(), sign=False)
    assert resp.status_code == 400
    assert as_json(resp)["code"] == "bad_confirmation"
    assert "Run film_review again" in as_json(resp)["manifest"]
    # Changing anything after the review breaks the code.
    m = manifest()
    m.confirmation_code = m.compute_confirmation_code()
    m.title = "A title nobody reviewed"
    assert as_json(upload(owner.client(), m, sign=False))["code"] == "bad_confirmation"


def test_the_footage_must_be_the_reviewed_footage(owner):
    resp = upload(owner.client(), manifest(footage_sha256="0" * 64))
    assert resp.status_code == 400
    assert "does not match the reviewed take" in as_json(resp)["footage"]


def test_the_server_scans_the_take_for_secrets_again(owner):
    key = fake("AKIA", "ABCDEFGHIJKLMNOP")
    m = manifest()
    m.beats[1].screen_text = f"AWS_ACCESS_KEY_ID={key}"
    resp = upload(owner.client(), m)
    assert resp.status_code == 400
    assert as_json(resp)["code"] == "secret_found"
    assert "aws_access_key in b2 screen" in as_json(resp)["manifest"]
    assert key.encode() not in resp.content  # never echoed back
    assert not Film.objects.exists()


def test_every_file_of_a_take_is_required(owner):
    files = take_files()
    del files["poster"]
    resp = owner.client().post("/api/v1/takes", files, format="multipart")
    assert resp.status_code == 400 and as_json(resp)["poster"] == "required"


def test_uploads_are_limited_per_brand_per_hour(owner, settings):
    settings.PFA_UPLOADS_PER_HOUR = 2
    c = owner.client()
    assert upload(c).status_code == 201
    assert upload(c).status_code == 201
    resp = upload(c)
    assert resp.status_code == 429 and as_json(resp)["code"] == "throttled"
    assert as_json(c.get("/api/v1/agent/context"))["limits"]["uploadsLeftThisHour"] == 0


def test_viewers_cannot_upload(viewer):
    assert upload(viewer.client()).status_code == 403


# ---------------------------------------------------------------------------- which brand a take files under
def test_a_take_lands_in_the_brand_of_its_repo(owner, initech):
    resp = upload(owner.client(), manifest(git={"remote": "git@github.com:initech/app.git", "commit": "b" * 40}))
    assert Film.objects.get(public_id=as_json(resp)["film"]).brand == initech


def test_the_manifests_brand_id_wins(owner, initech):
    resp = upload(owner.client(), manifest(brand_id=str(initech.id)))
    assert Film.objects.get(public_id=as_json(resp)["film"]).brand == initech


def test_the_machines_default_brand_is_only_a_hint(owner, initech):
    files = take_files(manifest(git={"remote": "git@github.com:someone/else.git"}))
    resp = owner.client().post("/api/v1/takes", {**files, "brand": str(initech.id)}, format="multipart")
    assert Film.objects.get(public_id=as_json(resp)["film"]).brand == initech
    resp = upload(owner.client(), manifest(git={"remote": "git@github.com:someone/else.git"}))
    assert Film.objects.get(public_id=as_json(resp)["film"]).brand == owner.brand  # the workspace's first brand


def test_a_prompts_token_files_takes_under_its_own_brand(owner, initech):
    c = owner.client(ApiToken.CAPTURE, brand=initech)
    resp = upload(c, manifest(git={"remote": "git@github.com:acme/app.git"}))
    assert Film.objects.get(public_id=as_json(resp)["film"]).brand == initech
    assert upload(c, manifest(brand_id=str(owner.brand.id))).status_code == 404


def test_a_take_answers_its_record_request(owner, renders):
    req = RecordRequest.objects.create(brand=owner.brand, created_by=owner.user)
    resp = upload(owner.client(), manifest(request_id=req.public_id))
    req.refresh_from_db()
    assert req.state == RecordRequest.DONE and req.film.public_id == as_json(resp)["film"]


# ---------------------------------------------------------------------------- re-recording
def test_a_rerecord_from_a_prompt_waits_for_a_person(owner, renders):
    film = film_with_take(owner)
    first = film.published_version
    resp = upload(owner.client(ApiToken.CAPTURE), manifest(film_id=film.public_id, title="Send an invoice"))
    assert resp.status_code == 201 and as_json(resp)["awaitingPublish"] is True
    film.refresh_from_db()
    assert film.published_version == first and film.takes.count() == 2 and film.title == first.take.manifest["title"]
    waiting = Version.objects.get(pk=as_json(resp)["version"])
    publish = f"/api/v1/films/{film.public_id}/versions/{waiting.id}/publish"
    assert owner.client().post(publish).status_code == 400  # not rendered yet
    _ready(waiting)
    assert owner.client(ApiToken.CAPTURE).post(publish).status_code == 403
    published = as_json(owner.client().post(publish))
    assert published["published_version"]["id"] == waiting.id and published["title"] == "Send an invoice"


def test_a_rerecord_with_a_persons_own_login_replaces_the_film(owner, renders):
    film = film_with_take(owner)
    resp = upload(owner.client(), manifest(film_id=film.public_id))
    assert as_json(resp)["awaitingPublish"] is False


def test_a_rerecord_keeps_every_link_the_film_has(owner, renders):
    fid = as_json(owner.client().post("/api/v1/features", {"title": "Send an invoice"}, format="json"))["id"]
    film = film_with_take(owner, feature_ids=[fid])
    resp = upload(owner.client(), manifest(film_id=film.public_id))
    assert resp.status_code == 400 and as_json(resp)["code"] == "links_dropped"
    assert fid in as_json(resp)["detail"]
    assert upload(owner.client(), manifest(film_id=film.public_id, feature_ids=[fid])).status_code == 201


def test_one_render_at_a_time(owner, renders):
    film = film_with_take(owner, ready=False)
    resp = upload(owner.client(), manifest(film_id=film.public_id))
    assert resp.status_code == 400 and as_json(resp)["code"] == "still_rendering"


def test_a_rerecord_of_a_film_from_elsewhere_is_not_found(owner, stranger, renders):
    film = film_with_take(owner)
    assert upload(stranger.client(), manifest(film_id=film.public_id)).status_code == 404


# ---------------------------------------------------------------------------- versions and edits
def test_edits_make_new_versions_that_build_on_each_other(owner, renders):
    film = film_with_take(owner)
    path = f"/api/v1/films/{film.public_id}/versions"
    resp = owner.client().post(path, {"edits": {"beats": {"b1": {"say": "All your invoices, in one place."}},
                                                "style": {"music": "upbeat"}}}, format="json")
    assert resp.status_code == 201, resp.content
    v2 = Version.objects.get(pk=as_json(resp)["id"])
    assert v2.number == 2 and renders[-1] == v2.id
    assert owner.client().post(path, {"edits": {"title": "Again"}}, format="json").status_code == 400  # v2 still rendering
    _ready(v2)
    v3 = as_json(owner.client().post(path, {"edits": {"beats": {"b1": {"caption": "One place"}}}}, format="json"))
    assert v3["edits"] == {"beats": {"b1": {"say": "All your invoices, in one place.", "caption": "One place"}},
                           "style": {"music": "upbeat"}}
    assert [v["number"] for v in as_json(owner.client().get(path))] == [3, 2, 1]


@pytest.mark.parametrize("edits,message", [
    ({"nope": 1}, "Unknown keys: nope"),
    ({"beats": {"b9": {"say": "x"}}}, "No beat b9"),
    ({"beats": {"b1": {"say": " "}}}, "1-400 characters"),
    ({"beats": {"b1": {"volume": 2}}}, "beats.b1 may set"),
    ({"beats": {"b1": {"hidden": True}, "b2": {"hidden": True}}}, "Keep at least one beat visible"),
    ({"style": {"music": "metal"}}, "style.music is one of calm, focus, none, upbeat"),
    ({"style": {"music_volume": 3}}, "style.music_volume is between 0.0 and 1.0"),
    ({"style": {"cursor": "yes"}}, "style.cursor is true or false"),
    ({"style": {"font": "Comic"}}, "Unknown style keys: font"),
    ({"title": ""}, "title must be 1-120 characters"),
    ({"beats": {"b1": {"say": "Paste " + fake("ghp_", "a" * 36)}}}, "looks like a secret"),
])
def test_bad_edits_are_refused_with_a_reason(owner, renders, edits, message):
    film = film_with_take(owner)
    queued = len(renders)
    resp = owner.client().post(f"/api/v1/films/{film.public_id}/versions", {"edits": edits}, format="json")
    assert resp.status_code == 400
    assert message in as_json(resp)["edits"]
    assert len(renders) == queued and film.takes.get().versions.count() == 1


def test_only_publishers_rerender_with_their_own_login(owner, viewer, renders):
    film = film_with_take(owner)
    path = f"/api/v1/films/{film.public_id}/versions"
    assert owner.client(ApiToken.CAPTURE).post(path, {"edits": {"title": "x"}}, format="json").status_code == 403
    assert viewer.client().post(path, {"edits": {"title": "x"}}, format="json").status_code == 403


def test_version_detail_names_its_film(owner):
    film = film_with_take(owner)
    data = as_json(owner.client().get(f"/api/v1/versions/{film.published_version_id}"))
    assert data["film"] == film.public_id and data["status"] == "ready" and data["take_number"] == 1


# ---------------------------------------------------------------------------- films
def test_publishers_rename_films_and_set_who_can_watch(owner, viewer):
    film = film_with_take(owner)
    path = f"/api/v1/films/{film.public_id}"
    data = as_json(owner.client().patch(path, {"title": "Invoices in 30 seconds", "visibility": "private",
                                               "watch_paths": ["src/invoices/"]}, format="json"))
    assert (data["title"], data["visibility"], data["watch_paths"]) == ("Invoices in 30 seconds", "private", ["src/invoices/"])
    assert owner.client().patch(path, {"visibility": "everyone"}, format="json").status_code == 400
    assert owner.client().patch(path, {"title": ""}, format="json").status_code == 400
    assert owner.client().patch(path, {"watch_paths": "src"}, format="json").status_code == 400
    assert viewer.client().patch(path, {"title": "Mine now"}, format="json").status_code == 403
    assert as_json(viewer.client().get(path))["title"] == "Invoices in 30 seconds"


def test_a_film_goes_to_the_trash_and_comes_back(owner):
    film = film_with_take(owner)
    c = owner.client()
    assert c.delete(f"/api/v1/films/{film.public_id}").status_code == 204
    assert as_json(c.get("/api/v1/films")) == []
    assert [f["id"] for f in as_json(c.get("/api/v1/films?trash=1"))] == [film.public_id]
    assert c.get(f"/api/v1/films/{film.public_id}").status_code == 404
    assert c.post(f"/api/v1/films/{film.public_id}/restore").status_code == 200
    assert [f["id"] for f in as_json(c.get("/api/v1/films"))] == [film.public_id]


def test_the_films_list_filters(owner, initech):
    acme = film_with_take(owner)
    other = film_with_take(owner, title="Initech reports", git={"remote": "https://github.com/initech/app.git"})
    Film.objects.filter(pk=other.pk).update(stale=True)
    c = owner.client()
    ids = lambda q: [f["id"] for f in as_json(c.get(f"/api/v1/films{q}"))]  # noqa: E731
    assert set(ids("")) == {acme.public_id, other.public_id}
    assert ids(f"?brand={initech.id}") == [other.public_id]
    assert ids("?repoRemote=git@github.com:initech/app.git") == [other.public_id]
    assert ids("?search=reports") == [other.public_id]
    assert ids("?stale=1") == [other.public_id]
    assert as_json(c.get("/api/v1/films"))[0]["status"] in ("ready", "stale")


def test_library_search_paging_and_review_queue(owner, renders, django_assert_max_num_queries):
    films = [film_with_take(owner, title=f"Tutorial {n}") for n in range(8)]
    f = films[2]
    Film.objects.filter(pk=f.pk).update(views=15)
    Comment.objects.create(film=f, body="Check the last step")
    c = owner.client()
    path = "/api/v1/films?page=1&limit=3&sort=views"
    with django_assert_max_num_queries(15):
        data = as_json(c.get(path))
    assert data["total"] == 8 and len(data["items"]) == 3
    assert data["items"][0]["id"] == f.public_id and data["items"][0]["comments_open"] == 1
    assert len(as_json(c.get("/api/v1/films?page=3&limit=3"))["items"]) == 2
    assert as_json(c.get(path + "&search=PAYMENT+LINK"))["total"] == 8
    assert as_json(c.get(path + "&search=INV-0001"))["total"] == 0  # never index raw screen text
    assert as_json(c.get(path + "&kind=terminal"))["total"] == 0
    v = _ready(Version.objects.create(take=f.latest_take, number=2, awaiting_publish=True))
    v.timeline = {"segments": [{"kind": "beat", "beat_id": "b1", "say": "Unpublished words"}]}
    v.save()
    assert as_json(c.get(path + "&search=Unpublished"))["total"] == 0
    assert as_json(c.get(path + "&review=1"))["total"] == 1
    c.post(f"/api/v1/films/{f.public_id}/versions/{v.pk}/publish")
    assert as_json(c.get(path + "&search=Unpublished"))["total"] == 1


def test_strangers_never_see_a_film(owner, stranger):
    film = film_with_take(owner)
    assert as_json(stranger.client().get("/api/v1/films")) == []
    assert stranger.client().get(f"/api/v1/films/{film.public_id}").status_code == 404
    assert stranger.client().get(f"/api/v1/versions/{film.published_version_id}").status_code == 404


def test_film_detail_carries_the_take_for_the_studio(owner):
    film = film_with_take(owner)
    data = as_json(owner.client().get(f"/api/v1/films/{film.slug}"))  # the slug works as an id too
    assert data["id"] == film.public_id
    assert [b["id"] for b in data["latest_take"]["beats"]] == ["b1", "b2"]
    assert data["latest_take"]["beats"][1]["steps"] == [{"action": "click", "intent": None}]
    assert data["embed_html"].startswith(f'<iframe src="http://testserver/embed/{film.slug}"')
    assert data["published_version"]["timeline"]["chapters"][0]["title"] == "Invoices"


# ---------------------------------------------------------------------------- sharing
def test_share_gives_the_link_the_embed_and_markdown(owner):
    film = film_with_take(owner)
    data = as_json(owner.client().post(f"/api/v1/films/{film.public_id}/share", {}, format="json"))
    assert data["shareUrl"] == f"http://testserver/f/{film.slug}"
    assert data["embedUrl"] == f"http://testserver/embed/{film.slug}"
    assert 'allow="autoplay; fullscreen; picture-in-picture"' in data["embedHtml"]
    assert data["markdown"] == f"[![{film.title}](http://testserver/f/{film.slug}/poster.jpg)](http://testserver/f/{film.slug})"
    assert data["playing"]["id"] == film.published_version_id
    assert owner.client(ApiToken.CAPTURE).post(f"/api/v1/films/{film.public_id}/share", {}, format="json").status_code == 403


def test_share_can_release_a_waiting_take(owner, renders):
    film = film_with_take(owner)
    resp = upload(owner.client(ApiToken.CAPTURE), manifest(film_id=film.public_id))
    waiting = _ready(Version.objects.get(pk=as_json(resp)["version"]))
    data = as_json(owner.client().post(f"/api/v1/films/{film.public_id}/share", {"publish": True}, format="json"))
    assert data["playing"]["id"] == waiting.id


def test_share_opens_up_a_private_film_only_when_asked(owner):
    film = film_with_take(owner)
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    c = owner.client()
    assert as_json(c.post(f"/api/v1/films/{film.public_id}/share", {}, format="json"))["visibility"] == "private"
    assert as_json(c.post(f"/api/v1/films/{film.public_id}/share", {"visibility": "unlisted"}, format="json"))["visibility"] == "unlisted"


# ---------------------------------------------------------------------------- comments
def test_people_comment_and_coding_agents_reply(owner):
    film = film_with_take(owner)
    base = f"/api/v1/films/{film.public_id}/comments"
    resp = owner.client().post(base, {"body": "Say Northwind more slowly.", "t": 7.0, "send_to_agent": True}, format="json")
    assert resp.status_code == 201
    c = as_json(resp)
    assert (c["beat_id"], c["line"]) == ("b2", "Send it, and Northwind gets a payment link.")
    agent = owner.client(ApiToken.CAPTURE)
    assert agent.post(base, {"body": "I start threads too"}, format="json").status_code == 403
    assert [x["id"] for x in as_json(agent.get(f"{base}?agent=1"))["comments"]] == [c["id"]]
    leaky = agent.post(f"{base}/{c['id']}", {"body": "Token " + fake("ghp_", "b" * 36)}, format="json")
    assert leaky.status_code == 400
    reply = agent.post(f"{base}/{c['id']}", {"body": "Slowed the line down.", "resolve": True, "agent": "claude-code"},
                       format="json")
    assert reply.status_code == 201 and as_json(reply)["resolved"] is True
    thread = as_json(owner.client().get(base))["comments"][0]
    assert thread["replies"][0]["author"] == "claude-code" and thread["replies"][0]["body"] == "Slowed the line down."
    assert as_json(agent.get(f"{base}?agent=1"))["comments"] == []  # resolved
    assert agent.patch(f"{base}/{c['id']}", {"resolved": False}, format="json").status_code == 403
    assert as_json(owner.client().patch(f"{base}/{c['id']}", {"resolved": False}, format="json"))["resolved"] is False


def test_coding_agents_watch_for_new_comments(owner):
    film = film_with_take(owner)
    base = f"/api/v1/films/{film.public_id}/comments"
    owner.client().post(base, {"body": "Not for the agent", "t": 1}, format="json")
    owner.client().post(base, {"body": "Cut the second line", "t": 4, "send_to_agent": True}, format="json")
    agent = owner.client(ApiToken.CAPTURE)
    first = as_json(agent.get(f"{base}/watch?waitSeconds=1&agent=claude-code"))
    assert [c["body"] for c in first["comments"]] == ["Cut the second line"]
    again = as_json(agent.get(f"{base}/watch?waitSeconds=1&cursor={first['cursor']}"))
    assert again["comments"] == [] and again["cursor"] == first["cursor"]
    seen = as_json(owner.client().get(base))
    assert seen["agentWatching"] is True
    assert Comment.objects.filter(film=film).count() == 2


# ---------------------------------------------------------------------------- the booth (a person's own voice)
def test_the_booth_takes_a_persons_own_voice(owner, viewer):
    film = film_with_take(owner)
    path = f"/api/v1/films/{film.public_id}/booth"

    def media(name="b1.webm", ctype="audio/webm"):
        return SimpleUploadedFile(name, b"\x1aE\xdf\xa3 not really webm", ctype)

    c = owner.client()
    resp = c.post(path, {"beat_id": "b1", "media": media()}, format="multipart")
    assert resp.status_code == 201 and as_json(resp)["camera"] is False
    assert c.post(path, {"beat_id": "b1", "media": media("b1.mp4", "video/mp4"), "camera": "true"},
                  format="multipart").status_code == 201
    vt = VoiceTake.objects.get(film=film)  # a new reading replaces the old one
    assert vt.has_camera and vt.media.name.endswith("-b1.mp4")
    assert as_json(c.get(f"/api/v1/films/{film.public_id}"))["booth"][0]["beat_id"] == "b1"
    assert c.post(path, {"beat_id": "b9", "media": media()}, format="multipart").status_code == 400
    assert c.post(path, {"beat_id": "b1", "media": media("x.txt", "text/plain")}, format="multipart").status_code == 400
    assert owner.client(ApiToken.CAPTURE).post(path, {"beat_id": "b1", "media": media()}, format="multipart").status_code == 403
    assert viewer.client().post(path, {"beat_id": "b1", "media": media()}, format="multipart").status_code == 403
    assert c.delete(path, {"beat_id": "b1"}, format="json").status_code == 204
    assert not VoiceTake.objects.filter(film=film).exists()


# ---------------------------------------------------------------------------- staleness
def test_film_changes_shows_what_moved_since_the_take(owner):
    film = film_with_take(owner)
    film.stale, film.stale_reasons = True, [{"type": "code", "commit": "b" * 40, "message": "Rename Send", "path": "app.js",
                                             "at": "2026-12-12T10:00:00+00:00"}]
    film.save()
    data = as_json(owner.client(ApiToken.CAPTURE).get(f"/api/v1/films/{film.public_id}/changes"))
    assert data["stale"] is True and data["recordedAtCommit"] == "a" * 40
    assert data["codeChanges"][0]["message"] == "Rename Send"
    assert [line["beat"] for line in data["lines"]] == ["b1", "b2"]
    assert "film_still_accurate" in data["howToDecide"]


def test_still_accurate_needs_a_reason_and_keeps_changes_that_came_later(owner, viewer):
    film = film_with_take(owner)
    film.stale, film.stale_reasons = True, [
        {"type": "code", "commit": "b" * 40, "path": "app.js", "at": "2026-12-12T10:00:00+00:00"},
        {"type": "code", "commit": "c" * 40, "path": "app.js", "at": "2026-12-12T12:00:00+00:00"},
    ]
    film.save()
    path = f"/api/v1/films/{film.public_id}/still-accurate"
    agent = owner.client(ApiToken.CAPTURE)
    assert agent.post(path, {}, format="json").status_code == 400
    assert agent.post(path, {"reason": "x", "checkedAt": "yesterday"}, format="json").status_code == 400
    assert viewer.client().post(path, {"reason": "Looks fine"}, format="json").status_code == 403
    out = as_json(agent.post(path, {"reason": "Only a copy fix.", "checkedAt": "2026-12-12T11:00:00Z"}, format="json"))
    assert out["stale"] is True
    film.refresh_from_db()
    assert [r["commit"] for r in film.stale_reasons] == ["c" * 40]
    assert as_json(agent.post(path, {"reason": "Checked the newer commit too."}, format="json"))["stale"] is False


def test_still_accurate_compares_times_not_strings(owner):
    """GitHub stamps commits in the committer's offset: 08:30-04:00 is 12:30 UTC, after an 11:00 UTC check."""
    film = film_with_take(owner)
    film.stale = True
    film.stale_reasons = [{"type": "code", "commit": "d" * 40, "path": "app.js", "at": "2026-12-12T08:30:00-04:00"}]
    film.save()
    out = as_json(owner.client().post(f"/api/v1/films/{film.public_id}/still-accurate",
                                      {"reason": "Checked.", "checkedAt": "2026-12-12T11:00:00Z"}, format="json"))
    assert out["stale"] is True


def test_a_comment_points_at_a_moment_with_numbers(owner):
    film = film_with_take(owner)
    base = f"/api/v1/films/{film.public_id}/comments"
    resp = owner.client().post(base, {"body": "Here", "t": "soon"}, format="json")
    assert resp.status_code == 400 and as_json(resp)["t"] == "a number"
    assert owner.client().post(base, {"body": "Here", "t": 2, "x": "left"}, format="json").status_code == 400
    ok = as_json(owner.client().post(base, {"body": "Here", "t": -3, "x": 0.4, "y": "0.6"}, format="json"))
    assert (ok["t"], ok["x"], ok["y"]) == (0.0, 0.4, 0.6)


# ---------------------------------------------------------------------------- features
def test_features_agents_add_and_the_films_they_need(owner, viewer):
    agent = owner.client(ApiToken.CAPTURE)
    resp = agent.post("/api/v1/features", {"title": "Send an invoice", "routes": ["/invoices/new"], "source": "agent"},
                      format="json")
    assert resp.status_code == 201 and as_json(resp)["source"] == "agent"
    fid = as_json(resp)["id"]
    assert agent.post("/api/v1/features", {"title": "x", "routes": "/x"}, format="json").status_code == 400
    listed = as_json(agent.get("/api/v1/features?without=film"))
    assert [f["id"] for f in listed["features"]] == [fid]
    film_with_take(owner, feature_ids=[fid])
    assert as_json(agent.get("/api/v1/features?without=film"))["features"] == []
    assert as_json(agent.get("/api/v1/features?search=invoice"))["features"][0]["films"][0]["status"] == "ready"
    assert agent.delete(f"/api/v1/features/{fid}").status_code == 403
    assert viewer.client().patch(f"/api/v1/features/{fid}", {"title": "Renamed"}, format="json").status_code == 403
    assert owner.client().delete(f"/api/v1/features/{fid}").status_code == 204


def test_draft_review_keeps_live_metadata_and_anchors_comments_to_the_selected_cut(owner, renders):
    film = film_with_take(owner)
    c = owner.client()
    path = f"/api/v1/films/{film.public_id}"
    original = film.published_version
    cta = {"label": "Create invoice", "url": "https://acme.test/new"}
    patch = {"title": "New title", "cta": cta, "beats": {"b1": {"hidden": True}}}
    data = as_json(c.post(path + "/versions", {"edits": patch, "baseVersion": original.pk, "draft": True}, format="json"))
    draft = _ready(Version.objects.get(pk=data["id"]))
    draft.timeline = {"segments": [{"kind": "beat", "beat_id": "b2", "say": "Changed", "out_start": 0, "out_end": 4}]}
    draft.save()
    assert draft.awaiting_publish and draft.edits == patch
    assert data["title"] == patch["title"]
    assert as_json(c.get(path))["published_version"]["title"] == original.take.manifest["title"]
    assert as_json(c.get(path))["status"] == "awaiting_publish"
    assert b"New title" not in c.get(f"/f/{film.slug}").content
    pin = as_json(c.post(path + "/comments", {"version": draft.id, "body": "Looks good", "t": 2}, format="json"))
    assert (pin["version"], pin["line"]) == (draft.id, "Changed")
    other = film_with_take(owner)
    assert c.post(path + "/comments", {"body": "Hi", "version": other.published_version_id}, format="json").status_code == 404

    conflict = c.post(path + "/versions", {"baseVersion": original.pk}, format="json")
    assert conflict.status_code == 400 and as_json(conflict)["code"] == "version_changed"
    last = c.post(path + "/versions", {"edits": {"beats": {"b2": {"hidden": True}}}}, format="json")
    assert last.status_code == 400 and "Keep at least one" in as_json(last)["edits"]
    retry = as_json(c.post(path + "/versions", {"edits": {}}, format="json"))
    assert retry["awaiting_publish"]
    ready = _ready(Version.objects.get(pk=retry["id"]))
    live = as_json(c.post(f"{path}/versions/{ready.pk}/publish"))
    assert live["title"] == "New title" and live["published_version"]["edits"]["cta"] == cta
    assert not Version.objects.filter(take__film=film, awaiting_publish=True).exists()
    assert as_json(c.post(f"{path}/versions/{original.pk}/publish"))["title"] == film.title


@pytest.mark.parametrize("edits", [
    {"beats": None}, {"style": []}, {"beats": {"b1": {"hidden": "false"}}}, {"style": {"music": []}},
    {"unbooth": [1]}, {"subtitle": {}}, {"cta": "button"}, {"cta": {"label": "Open", "url": "javascript:alert(1)"}},
    {"cta": {"label": "Open", "url": "https://user@example.org"}}, {"cta": {"label": "Open", "url": "https://"}},
    {"cta": {"label": " ", "url": "https://acme.test"}},
])
def test_invalid_draft_inputs_are_refused_before_render(owner, renders, edits):
    film = film_with_take(owner)
    r = owner.client().post(f"/api/v1/films/{film.public_id}/versions", {"edits": edits, "draft": True}, format="json")
    assert r.status_code == 400 and len(renders) == 1
