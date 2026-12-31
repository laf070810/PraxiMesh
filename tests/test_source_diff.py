"""Private line comparison never reads a draft or requires a passing result."""

import hashlib

from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Draft, Problem, Submission
from core.source_diff import MATCH_LINES, compare_sources
from tests.test_learning import current, job, next_version


def test_numbers_follow_insertions_and_trailing_context():
    shared = "unchanged\n" * 5
    diff = compare_sources(
        shared + "before\nkeep\nafter\n" + shared,
        shared + "first\nsecond\nkeep\n" + shared,
    )
    assert diff["added"] == 2 and diff["removed"] == 2
    rows = diff["rows"]
    assert rows[0] == rows[-1] == {"gap": 2}
    assert [(r.get("left"), r.get("right"), r["code"]) for r in rows[4:9]] == [
        (6, None, "before"),
        (None, 6, "first"),
        (None, 7, "second"),
        (7, 8, "keep"),
        (8, None, "after"),
    ]
    assert (rows[9]["left"], rows[9]["right"]) == (9, 9)


def test_whitespace_and_unicode_are_exact():
    raw = "\t🌿 \r\n\nreturn 7\r"
    assert compare_sources(raw, raw) == {"same": True}
    labels = compare_sources("", raw, whitespace=True)
    assert [(row["code"], row["ending"]) for row in labels["rows"]] == [
        ("→   🌿·", "CRLF"),
        ("", "LF"),
        ("return·7", "CR"),
    ]
    diff = compare_sources("x\n", "x")
    assert diff["removed"] == diff["added"] == 1
    assert [line["ending"] for line in diff["rows"]] == ["LF", None]
    assert compare_sources("a\u2028b", "")["removed"] == 1


def test_unchanged_middle_keeps_both_sets_of_line_numbers():
    between = "kept\n" * 100
    diff = compare_sources("before\n" + between + "x", between + "after\ny")
    assert diff["rows"][4] == {"gap": 94}
    assert diff["rows"][5]["left"] == 99 and diff["rows"][5]["right"] == 98
    assert diff["removed"] == diff["added"] == 2


def test_large_inputs_keep_exact_regions_without_per_line_markup():
    many = "\n" * 19_999
    patch = compare_sources(many + "1", many + "2")
    assert patch["rows"][0] == {"gap": 19_996}
    assert patch["rows"][-1]["right"] == 20_000
    assert compare_sources("", "x\n" * MATCH_LINES)["added"] == MATCH_LINES
    a = "before\r\n" + "same\n" * MATCH_LINES + "after\n"
    changes = compare_sources("top\n" + a + "bottom\n", "top\nbottom\n")
    first, last = changes["blocks"]
    assert first == {"side": "A", "start": 2, "end": MATCH_LINES + 3, "body": a}
    assert not last["body"]
    different = compare_sources(many + "1", "🌿" * 20_000, whitespace=True)
    assert different["blocks"][0]["body"].count("[LF]") == 19_999
    marked = compare_sources("", "\r\n\r\r\n" * 200, whitespace=True)
    assert marked["blocks"][1]["body"] == "[CRLF]\n[CR]\n[CRLF]\n" * 200
    assert patch["max_line"] == 20_000
    assert different["blocks"][1]["body"] == "🌿" * 20_000


def entry(user, source, *, version=None, mode="submit"):
    return Submission.objects.create(
        user=user,
        version=version or current(),
        source=source,
        source_digest=hashlib.sha256(source.encode()).hexdigest(),
        mode=mode,
    )


def url(first, second):
    return reverse("source_diff", args=[first.pk, second.pk])


def test_two_owners_and_versions_never_mix(catalog, logged_client, user, other_user):
    first = entry(user, "# first")
    other = entry(other_user, "# cross-account")
    different = entry(user, "# another task", version=current("unique-stable"))
    revision = entry(user, "# new version", version=next_version(first.version))
    for candidate in (first, other, different, revision):
        for path in (url(first, candidate), url(candidate, first)):
            reply = logged_client.get(path)
            assert reply.status_code == 404
            assert candidate.source not in reply.content.decode()
    history = reverse("problem_history", args=["sum-positive"])
    for value in ("", "invalid", other.pk, different.pk):
        assert logged_client.get(history, {"code_from": value}).status_code == 404
    assert (
        logged_client.get(history, {"code_from": first.pk, "baseline": first.pk}).status_code == 404
    )
    assert (
        "当前只保存了这一份代码"
        in logged_client.get(history, {"code_from": first.pk}).content.decode()
    )


def test_viewing_code_is_private_and_read_only_after_withdrawal(catalog, logged_client, user):
    draft = Draft.objects.create(user=user, version=current(), source="# unsent draft")
    first = entry(user, "unchanged\n<script>alert(1)</script>\r\n", mode="run")
    second = entry(user, "unchanged\n\treturn 7")
    path = url(first, second)
    assert Client().get(path).status_code == 302
    assert logged_client.post(path).status_code == 405
    page = logged_client.get(path, HTTP_ACCEPT_LANGUAGE="en")
    html = page.content.decode()
    assert page["Cache-Control"] == "no-store"
    assert "Compare code" in html and "No final newline" in html
    assert "CRLF" in html and "&lt;script&gt;" in html and "<script>alert(1)" not in html
    assert draft.source not in html and first.source_digest not in html
    assert url(second, first) in html
    for item in (first, second):
        assert reverse("edit_submission", args=[item.pk]) in html
    marked = logged_client.get(path, {"whitespace": "1"}).content.decode()
    assert "→   return·7" in marked and "<small>CRLF</small>" in marked
    assert "<small>LF</small>" in marked and "<small>行尾无换行</small>" in marked
    assert f"{url(second, first)}?whitespace=1" in marked
    assert (
        logged_client.get(reverse("compare_submissions", args=[first.pk, second.pk])).status_code
        == 400
    )
    Problem.objects.filter(pk="sum-positive").update(published=False)
    archived = logged_client.get(path)
    assert archived.status_code == 200 and b"return 7" in archived.content
    assert b"/edit/" not in archived.content
    assert Draft.objects.get(pk=draft.pk).updated_at == draft.updated_at
    assert Submission.objects.filter(user=user).count() == 2


def test_choose_any_attempt_across_pages_without_loading_sources(catalog, logged_client, user):
    original = entry(user, "# original")
    candidates = [entry(user, f"# source {i}") for i in range(22)]
    newer = entry(user, "# newer", version=next_version(original.version))
    history = reverse("problem_history", args=["sum-positive"])
    with CaptureQueriesContext(connection) as read:
        listing = logged_client.get(history, {"code_from": original.pk})
        last = logged_client.get(history, {"code_from": original.pk, "page": 2})
    assert all('"core_submission"."source"' not in q["sql"] for q in read)
    assert listing.context["page"].paginator.count == len(candidates)
    assert f"?page=2&amp;code_from={original.pk}" in listing.content.decode()
    assert url(original, candidates[0]) in last.content.decode()
    assert str(newer.pk) not in listing.content.decode()
    assert original.source not in listing.content.decode()
    assert b"/edit/" not in logged_client.get(url(original, candidates[0])).content
    same = entry(user, newer.source, version=newer.version)
    assert "两份代码完全相同" in logged_client.get(url(newer, same)).content.decode()


def test_review_pairs_a_verified_pass_and_a_later_miss(catalog, logged_client, user):
    before = job(user)
    after = job(user, verdict="wrong_answer")
    page = logged_client.get("/coaching/analysis/?review=retry")
    assert url(before, after) in page.content.decode()
    assert before.source not in page.content.decode()
