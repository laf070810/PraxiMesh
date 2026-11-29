from copy import deepcopy

from django.core.management import call_command
from django.test import Client
from django.utils import translation

from core.content import digest
from core.models import Draft, KnowledgeNode, Problem, ProblemVersion, Submission
from showcase.models import PublicProfile, SharedResult
from tests.gpu_evidence_fixtures import job_fixture, rebind, version_fixture


def history(version):
    return f"/problems/{version.problem_id}/history/"


def compare(first, second):
    return f"/submissions/{first.pk}/compare/{second.pk}/"


def measured(user, version, milliseconds):
    job = job_fixture(user, version)
    job.result["performance"].update(samples_ms=[milliseconds] * 5, median_batch_ms=milliseconds)
    job.save(update_fields=["result"])
    return job


def test_editing_a_submission_opens_its_own_source_without_replacing_the_draft(
    logged_client, user, other_user
):
    version = version_fixture()
    job = job_fixture(user, version)
    draft = Draft.objects.create(user=user, version=version, source="// newer private draft")
    problem = f"/problems/{version.problem_id}/"
    result = f"/submissions/{job.pk}/"
    edit = result + "edit/"
    assert logged_client.get(problem).context["source"] == draft.source
    assert f'href="{edit}"'.encode() in logged_client.get(result).content
    for language in ("zh-hans", "en"):
        page = logged_client.get(edit, HTTP_ACCEPT_LANGUAGE=language)
        assert page.status_code == 200 and page.headers["Cache-Control"] == "no-store"
        assert page.context["source"] == job.source and page.context["version_id"] == version.pk
    assert logged_client.get(problem).context["source"] == draft.source
    assert Submission.objects.filter(user=user).count() == 1
    stored = Draft.objects.get(pk=draft.pk)
    assert stored.source == draft.source and stored.updated_at == draft.updated_at
    stranger = Client()
    assert stranger.get(edit).status_code == 302
    stranger.force_login(other_user)
    assert stranger.get(edit).status_code == 404
    assert logged_client.post(edit).status_code == 405
    edited = job.source + "\n// revision"
    logged_client.post(problem + "draft/", {"version": version.pk, "source": edited})
    assert logged_client.get(problem).context["source"] == edited
    assert logged_client.get(edit).context["source"] == job.source
    Problem.objects.filter(pk=version.problem_id).update(published=False)
    assert logged_client.get(edit).url == result
    assert f'href="{edit}"'.encode() not in logged_client.get(result).content


def test_matching_tutorial_is_one_click_in_both_directions(catalog, settings, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    problem = "/problems/numpy-scaled-dot-product-attention/"
    tutorial = "/learn/tutorial-attention-shapes/"
    for language in ("zh-hans", "en"):
        reply = client.get(problem, HTTP_ACCEPT_LANGUAGE=language)
        assert reply.content.count(f'href="{tutorial}"'.encode()) == 1
        assert b'href="/learn/tutorial-ledger-tool-loop/"' not in reply.content
        assert reply.context["tutorials"][0]["id"] == "tutorial-attention-shapes"
        assert (
            f'href="{problem}"'.encode()
            in client.get(tutorial, HTTP_ACCEPT_LANGUAGE=language).content
        )
    KnowledgeNode.objects.filter(pk="tutorial-attention-shapes").update(published=False)
    assert f'href="{tutorial}"'.encode() not in client.get(problem).content


def test_private_history_excludes_other_accounts_and_keeps_withdrawn_versions(
    catalog,
    logged_client,
    user,
    other_user,
):
    version = version_fixture()
    mine = measured(user, version, 1.2345)
    theirs = measured(other_user, version, 0.80)
    old = history(version)
    assert Client().get(old).status_code == 302
    page = logged_client.get(old)
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert str(mine.pk).encode() in page.content and str(theirs.pk).encode() not in page.content
    assert b"1.235" in page.content and b"PRIVATE_LEARNER_SOURCE" not in page.content
    assert old.encode() in logged_client.get(f"/problems/{version.problem_id}/").content
    assert old.encode() in logged_client.get(f"/submissions/{mine.pk}/").content
    assert logged_client.get(old, {"baseline": theirs.pk}).status_code == 404
    assert logged_client.get(compare(mine, theirs)).status_code == 404
    assert logged_client.get(compare(theirs, mine)).status_code == 404
    version.problem.published = False
    version.problem.save(update_fields=["published"])
    archived = logged_client.get(f"/submissions/{mine.pk}/")
    assert f'href="/problems/{version.problem_id}/"'.encode() not in archived.content
    assert logged_client.get(old).status_code == 200
    assert not SharedResult.objects.exists() and not PublicProfile.objects.exists()
    Submission.objects.filter(user=other_user).delete()
    logged_client.force_login(other_user)
    assert logged_client.get(old).status_code == 404


def test_history_offers_only_a_comparable_formal_result(logged_client, user):
    version = version_fixture()
    first = measured(user, version, 2.1014)
    second = measured(user, version, 1.2306)
    wrong = job_fixture(user, version, verdict="wrong_answer")
    run = job_fixture(user, version, mode="run")
    another = measured(user, version, 1.2)
    another.environment["target"]["driver"] = "585.52.01"
    rebind(another)
    another.save(update_fields=["environment", "evaluation_fingerprint"])
    for invalid in (wrong, run, another):
        assert logged_client.get(compare(first, invalid)).status_code == 400
    assert logged_client.get(compare(first, first)).status_code == 400
    listing = logged_client.get(history(version), {"baseline": first.pk})
    assert listing.status_code == 200 and compare(first, second).encode() in listing.content
    for invalid in (wrong, run, another):
        assert compare(first, invalid).encode() not in listing.content
    compared = logged_client.get(compare(first, second), HTTP_ACCEPT_LANGUAGE="en")
    assert compared.status_code == 200
    assert compared.headers["Cache-Control"] == "no-store"
    assert b"2.101" in compared.content and b"1.231" in compared.content
    assert b"0.870 ms" in compared.content
    assert first.evaluation_fingerprint.encode() not in compared.content
    assert b"PRIVATE_LEARNER_SOURCE" not in compared.content
    assert not SharedResult.objects.exists() and not PublicProfile.objects.exists()
    new_data = {**deepcopy(version.data), "revision": 2, "title": "New task revision"}
    revision = ProblemVersion.objects.create(
        problem=version.problem, revision=2, data=new_data, digest=digest(new_data)
    )
    version.problem.current = revision
    version.problem.save(update_fields=["current"])
    newer = measured(user, revision, 1.0)
    assert logged_client.get(compare(first, newer)).status_code == 400
    assert b"New task revision" not in logged_client.get(compare(first, second)).content
    assert logged_client.get(f"/submissions/{first.pk}/edit/").url == f"/submissions/{first.pk}/"
    old_detail = logged_client.get(f"/submissions/{first.pk}/", HTTP_ACCEPT_LANGUAGE="en")
    with translation.override("en"):
        assert translation.gettext("查看当前题目 →") in old_detail.content.decode()
        assert translation.gettext("编辑这次提交的代码") not in old_detail.content.decode()


def test_private_history_includes_cpu_runs_and_pending_submissions(catalog, logged_client, user):
    version = Problem.objects.get(pk="sum-positive").current
    assert (
        "You have not run or submitted"
        in logged_client.get(history(version), HTTP_ACCEPT_LANGUAGE="en").content.decode()
    )
    pending = Submission.objects.create(user=user, version=version, mode="submit")
    sample = Submission.objects.create(
        user=user,
        version=version,
        mode="run",
        status="finished",
        verdict="wrong_answer",
        result={"performance": {"median_batch_ms": 17.123}},
    )
    page = logged_client.get(history(version), HTTP_ACCEPT_LANGUAGE="en")
    assert [row["job"].pk for row in page.context["rows"]] == [sample.pk, pending.pk]
    assert all(row["timing"] is None for row in page.context["rows"])
    assert b"17.123" not in page.content and b"?baseline=" not in page.content
    assert logged_client.get(compare(pending, sample)).status_code == 400


def test_history_never_uses_damaged_timings_and_preserves_pagination(logged_client, user):
    version = version_fixture()
    first = measured(user, version, 0.5001)
    last = measured(user, version, 0.5004)
    for _ in range(20):
        measured(user, version, 0.503)
    listing = logged_client.get(history(version), {"baseline": first.pk})
    assert listing.context["page"].paginator.count == 21
    assert str(first.pk).encode() in listing.content and b"page=2" in listing.content
    other_page = logged_client.get(history(version), {"baseline": first.pk, "page": 2})
    assert compare(first, last).encode() in other_page.content
    tie = logged_client.get(compare(first, last), HTTP_ACCEPT_LANGUAGE="en")
    assert tie.status_code == 200 and b"0.001 ms" in tie.content
    last.result["performance"]["median_batch_ms"] = 0.0001
    last.save(update_fields=["result"])
    assert logged_client.get(compare(first, last)).status_code == 400
    assert logged_client.get(history(version), {"baseline": last.pk}).status_code == 400
    assert logged_client.get(history(version), {"baseline": "not-a-uuid"}).status_code == 404
