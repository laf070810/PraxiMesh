from copy import deepcopy

from django.core.management import call_command
from django.test import Client
from django.utils import translation

from core.content import digest
from core.models import Draft, KnowledgeNode, Problem, ProblemVersion, Submission
from showcase.models import PublicProfile, SharedResult
from tests.gpu_evidence_fixtures import job_fixture, rebind, version_fixture, with_v1_timing


def history(version):
    return f"/problems/{version.problem_id}/history/"


def compare(first, second):
    return f"/submissions/{first.pk}/compare/{second.pk}/"


def measured(user, version, milliseconds):
    job = job_fixture(user, version)
    job.result["performance"].update(samples_ms=[milliseconds] * 5, median_batch_ms=milliseconds)
    job.save(update_fields=["result"])
    return job


def test_batch_schedule_is_bound_to_saved_timing_not_live_settings(logged_client, user):
    version = version_fixture()
    old = [with_v1_timing(job_fixture(user, version)) for _ in range(2)]
    for job in old:
        job.save()
    current = job_fixture(user, version)
    for job, hint in ((old[0], "no fixed pause"), (current, "100 ms pause")):
        page = logged_client.get(f"/submissions/{job.pk}/", HTTP_ACCEPT_LANGUAGE="en")
        assert hint in page.content.decode()
    previous = logged_client.get(compare(*old))
    assert previous.status_code == 200 and "没有固定的等待时间" in previous.content.decode()
    assert "100 毫秒" not in previous.content.decode()
    assert logged_client.get(compare(old[0], current)).status_code == 400
    old[0].result["performance"] = current.result["performance"]
    old[0].save(update_fields=["result"])
    assert b"batch-schedule" not in logged_client.get(f"/submissions/{old[0].pk}/").content
    assert logged_client.get(compare(*old)).status_code == 400


def test_private_batch_times_preserve_order_and_use_one_scale(logged_client, user, other_user):
    version = version_fixture()
    first = measured(user, version, 9.9945)
    first.result["performance"]["samples_ms"] = [9.9945, 61.8215, 9.32, 11.432, 9.1]
    first.save(update_fields=["result"])
    second = measured(user, version, 10.25)
    url = f"/submissions/{first.pk}/"
    detail = logged_client.get(url, HTTP_ACCEPT_LANGUAGE="en")
    assert b"Batch times (ms)" in detail.content and b"9.995 ms" in detail.content
    assert detail.context["batches"] == {
        "rows": [["9.995"], ["61.822"], ["9.320"], ["11.432"], ["9.100"]],
        "limit": "61.822",
    }
    assert b"61.8215" not in detail.content
    pair = logged_client.get(compare(first, second), HTTP_ACCEPT_LANGUAGE="en")
    assert b"identical code" in pair.content
    assert b"100 ms pause" in pair.content
    assert pair.content.count(b'max="61.822"') == 10
    assert pair.context["batches"]["rows"][1] == ["61.822", "10.250"]
    assert b"0.255 ms" in pair.content
    assert first.source_digest.encode() not in pair.content
    assert first.source.encode() not in pair.content
    assert b"61.822" not in logged_client.get(history(version)).content
    different = job_fixture(user, version, source=first.source + "\n")
    assert (
        b"identical code"
        not in logged_client.get(compare(first, different), HTTP_ACCEPT_LANGUAGE="en").content
    )
    logged_client.force_login(other_user)
    assert logged_client.get(url).status_code == 404
    assert logged_client.get(compare(first, second)).status_code == 404
    assert not SharedResult.objects.exists() and not PublicProfile.objects.exists()


def test_batch_times_require_complete_formal_evidence_and_allow_displayed_zero(logged_client, user):
    version = version_fixture()
    first = measured(user, version, 0.0001)
    second = measured(user, version, 0.0004)
    pair = logged_client.get(compare(first, second))
    assert pair.content.count(b'max="0.001" value="0.000"') == 10
    assert "两次计时在 0.001 ms 的显示精度下相同" in pair.content.decode()
    url = f"/submissions/{first.pk}/"
    first.result["performance"]["samples_ms"].pop()
    first.save(update_fields=["result"])
    assert b"batch-times" not in logged_client.get(url).content
    assert logged_client.get(compare(first, second)).status_code == 400
    second.budget_units += 1
    second.save(update_fields=["budget_units"])
    assert b"batch-times" not in logged_client.get(f"/submissions/{second.pk}/").content


def test_finished_result_keeps_the_queue_timeout_without_repeating_the_verdict(
    catalog, logged_client, user
):
    job = Submission.objects.create(
        user=user, version=Problem.objects.get(pk="sum-positive").current, mode="submit"
    )
    url = f"/submissions/{job.pk}/"
    assert b'id="poll-status"' in logged_client.get(url).content
    job.status = "finished"
    job.verdict = "internal_error"
    job.result = {"label": "等待评测超时，请稍后重新提交。"}
    job.save()
    for lang, message in (
        ("zh-hans", "等待评测超时，请稍后重新提交。"),
        ("en", "The wait for judging timed out. Please submit again later."),
    ):
        reply = logged_client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
        assert message in reply.content.decode() and b'id="poll-status"' not in reply.content
    job.result = {}
    job.save()
    assert logged_client.get(url).content.decode().count("评测服务故障，请稍后重试") == 1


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
