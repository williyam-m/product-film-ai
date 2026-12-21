"""Keep a reviewed publication bound to the cut and its downstream changes."""

from copy import deepcopy

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films.models import Comment, Film, LanguageTrack, LearningPath, Version

from .conftest import TIMELINE, film_with_take


@pytest.fixture
def candidate(owner, renders):
    film = film_with_take(owner)
    cut = Version.objects.create(take=film.latest_take, status=Version.READY, number=2, awaiting_publish=True,
                                 edits={"title": "Revised"}, timeline=deepcopy(TIMELINE))
    cut.video.save("video.mp4", ContentFile(b"new video"))
    return film, cut, f"/api/v1/versions/{cut.pk}/impact", f"/api/v1/films/{film.public_id}/versions/{cut.pk}/publish"


def publish(client, url, review):
    return client.post(url, {"review": review}, format="json")


def test_impact_matches_actual_publication_and_excludes_draft_text(owner, viewer, candidate):
    film, cut, api, post = candidate
    live = film.published_version
    live.timeline["tour"] = [{"step": 1, "x": 50, "y": 50}]
    live.guide_images = {"tour-1": "first.jpg", "2": "end.jpg"}
    live.save()
    hidden = {"title": "Draft path", "films": [film.public_id]}
    LearningPath.objects.create(brand=film.brand, draft=hidden)
    path = LearningPath.objects.create(brand=film.brand, draft=hidden,
        published={"title": "Getting started", "films": ["other", film.public_id]})
    LanguageTrack.objects.create(version=live, code="es", draft={}, published={"title": "Primero"})
    LanguageTrack.objects.create(version=cut, code="es", draft={"title": "A draft"})
    LanguageTrack.objects.create(version=cut, code="de", draft={}, published={"title": "Fertig"})
    thread = Comment.objects.create(film=film, version=cut, body="Unpublished discussion")
    Comment.objects.create(film=film, version=cut, body="Reply", parent=thread)
    Comment.objects.create(film=film, version=live, body="Live comments")
    resp = viewer.client().get(api)
    report = resp.json()
    assert resp["Cache-Control"] == "private, no-store"
    assert report["paths"] == [{"id": path.public_id, "title": "Getting started", "lesson": 2}]
    assert report["path_count"] == 1 and report["lost_languages"] == ["es"] and report["added_languages"] == ["de"]
    assert report["live"]["tour"] and not report["candidate"]["tour"]
    assert report["open_threads"] == 1 and report["video_available"]
    assert all(s not in resp.content.decode() for s in ("Draft path", "A draft", "Unpublished discussion"))
    path.draft = {"title": "Unrelated edit", "films": ["other"]}
    path.save()
    c = owner.client()
    data = publish(c, post, report["review"]).json()
    assert data["published_version"]["id"] == cut.id and data["title"] == report["candidate"]["title"]
    assert publish(c, post, report["review"]).status_code == 409


@pytest.mark.parametrize("change", ["paths", "language", "live", "visibility", "comments", "media"])
def test_publication_after_another_change_requires_a_new_review(owner, candidate, change):
    film, cut, api, post = candidate
    c = owner.client()
    reviewed = c.get(api).json()["review"]
    if change == "paths":
        LearningPath.objects.create(brand=film.brand, draft={}, published={"title": "New", "films": [film.public_id]})
    elif change == "language":
        LanguageTrack.objects.create(version=cut, code="es", draft={}, published={"title": "Nueva"})
    elif change == "live":
        Film.objects.filter(pk=film.pk).update(published_version=None)
    elif change == "visibility":
        Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    elif change == "comments":
        Comment.objects.create(film=film, version=cut, body="Review this")
    elif change == "media":
        cut.video.storage.delete(cut.video.name)
    result = publish(c, post, reviewed)
    assert result.status_code == 409 and result.json()["code"] == "review_changed"
    cut.refresh_from_db()
    film.refresh_from_db()
    assert cut.awaiting_publish and film.published_version_id != cut.pk
    if change == "media":
        updated = c.get(api).json()
        assert not updated["video_available"]
        assert publish(c, post, updated["review"]).json()["code"] == "video_missing"


def test_impact_cannot_bypass_workspace_or_publisher_checks(owner, viewer, stranger, candidate, initech):
    film, _, api, post = candidate
    assert APIClient().get(api).status_code == 401
    assert owner.client(ApiToken.CAPTURE).get(api).status_code == 403
    assert owner.client(brand=initech).get(api).status_code == 404
    assert stranger.client().get(api).status_code == 404
    c = viewer.client()
    assert publish(c, post, c.get(api).json()["review"]).status_code == 403
    for value in (None, ["abc"], True, "wrong"):
        assert publish(owner.client(), post, value).status_code == 400
    Film.objects.filter(pk=film.pk).update(deleted_at=timezone.now())
    assert c.get(api).status_code == 404
