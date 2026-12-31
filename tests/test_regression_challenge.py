"""The 2027 example builds on existing tasks without moving the 2026 window."""

from datetime import UTC, datetime, timedelta

import pytest
from django.conf import settings
from django.core.management import call_command

from challenges.catalog import import_package, load_package
from challenges.models import Challenge, ChallengeRevision, Participation
from core.models import KnowledgeNode, Problem, Submission

SLUG = "first-regression-2027"
DETAIL = f"/challenges/{SLUG}/"
LESSON = "/learn/tutorial-statistics-to-gradient/"


@pytest.fixture
def annual(catalog):
    package = load_package(settings.CONTENT_ROOT / "challenges.json")
    import_package(package)
    return Challenge.objects.select_related("current").get(pk=SLUG).current


def test_challenge_keeps_2026_and_the_three_2027_pins(annual, logged_client, user):
    old = Challenge.objects.get(pk="practice-2026").current
    assert old.digest == "255190208caead946f3b3c58df2c7e7290c2896c05fd357abfb46277aa676453"
    assert old.ends_at == annual.starts_at == datetime(2027, 1, 1, tzinfo=UTC)
    assert annual.ends_at == datetime(2028, 1, 1, tzinfo=UTC)
    import_package(load_package(settings.CONTENT_ROOT / "challenges.json"))
    assert ChallengeRevision.objects.count() == 2
    response = logged_client.get(DETAIL)
    assert [item["problem_id"] for item in response.context["tasks"]] == [
        "regression-errors",
        "gradient-step",
        "train-linear-model",
    ]
    assert response.context["gradient_lab"]
    for item in response.context["tasks"]:
        assert item["problem_revision"] == 1
        url = f"{DETAIL}revisions/1/tasks/{item['key']}/"
        assert url in response.content.decode()
        task = logged_client.get(url)
        assert f"/problems/{item['problem_id']}/" in task.content.decode()
    assert not Participation.objects.filter(user=user).exists()
    assert not Submission.objects.filter(user=user).exists()


def test_join_before_midnight_retains_start_time_and_old_participation(
    annual, logged_client, user, monkeypatch
):
    old = "/challenges/practice-2026/revisions/1/participate/"
    new = DETAIL + "revisions/1/participate/"
    before = annual.starts_at - timedelta(seconds=1)
    monkeypatch.setattr("challenges.views.timezone.now", lambda: before)
    logged_client.force_login(user)
    assert logged_client.post(old, {"action": "join"}).status_code == 302
    assert logged_client.post(new, {"action": "join"}).status_code == 302
    cards = logged_client.get("/challenges/").context["challenges"]
    assert [(c["id"], c["state"]) for c in cards] == [
        ("practice-2026", "active"),
        (SLUG, "upcoming"),
    ]
    monkeypatch.setattr("challenges.views.timezone.now", lambda: annual.starts_at)
    cards = logged_client.get("/challenges/").context["challenges"]
    assert [(c["id"], c["state"]) for c in cards] == [
        (SLUG, "active"),
        ("practice-2026", "ended"),
    ]
    assert logged_client.post(old, {"action": "join"}).status_code == 409
    assert logged_client.post(new, {"action": "join"}).status_code == 302
    assert Participation.objects.filter(user=user, joined_at=before).count() == 2
    assert logged_client.get(DETAIL).context["completed"] == 0


def test_teaching_aid_follows_the_original_activity_and_lesson(annual, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    for lang, title in [("en", "How far is too far?"), ("zh-hans", "步子迈大了，会怎样？")]:
        for url in (DETAIL, LESSON):
            page = client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
            assert title in page.content.decode()
            assert b'class="gradient-lab" hidden' in page.content
    assert b"gradient-lab" not in client.get("/challenges/practice-2026/").content
    assert b"gradient-lab" not in client.get("/learn/tutorial-functions/").content
    node = KnowledgeNode.objects.get(pk="tutorial-statistics-to-gradient")
    node.data = dict(node.data, body="New lesson")
    node.save()
    assert b"gradient-lab" not in client.get(LESSON).content
    updated = dict(annual.data, revision=2, summary="Revised challenge")
    import_package({"schema_version": 1, "challenges": [updated]})
    assert b"gradient-lab" not in client.get(DETAIL).content
    original = DETAIL + "revisions/1/"
    assert b"gradient-lab" in client.get(original).content
    Problem.objects.filter(pk="gradient-step").update(published=False)
    assert b"gradient-lab" not in client.get(original).content
