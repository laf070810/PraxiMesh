"""Public discussion filters are independent of author and moderator privileges."""

from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import Http404, QueryDict
from django.shortcuts import get_object_or_404

from community.models import Comment, Post, State
from community.services import public_posts
from core.models import Problem, ProblemVersion
from localization.presentation import (
    localized_problem,
    localized_problem_cards,
    translated_title_versions,
)


def exercise_scope(posts, problem, revision):
    target = get_object_or_404(
        Problem.objects.select_related("current"),
        pk=problem,
        published=True,
        current__isnull=False,
    )
    posts = posts.filter(version__problem=target)
    # A private draft must not cause a historical option to appear.
    options = (
        target.versions.filter(
            Q(pk=target.current_id) | Q(pk__in=posts.order_by().values("version_id"))
        )
        .order_by("-revision")
        .values_list("revision", "pk")
    )
    versions = {str(number): pk for number, pk in options}
    heading = target.current
    if revision:
        if revision not in versions:
            raise Http404
        selected_id = versions[revision]
        posts = posts.filter(version_id=selected_id)
        if selected_id != target.current_id:
            heading = get_object_or_404(target.versions, pk=selected_id)
    return posts, {
        "exercise": localized_problem(heading, summary_only=True),
        "current_revision": str(target.current.revision),
        "versions": versions,
        "question_version": versions.get(revision, target.current_id),
        "question_revision": str(heading.revision),
    }


def discussion_page(posts, number):
    # Fetch a version's JSON just once even if the whole page discusses one exercise.
    versions = ProblemVersion.objects.select_related("problem").only(
        "data", "revision", "digest", "problem__current_id"
    )
    posts = (
        posts.select_related("author")
        .only("id", "kind", "title", "created_at", "author__username", "version_id")
        .prefetch_related(Prefetch("version", queryset=versions))
    )
    page = Paginator(posts, 20).get_page(number)
    linked = {post.version_id: post.version for post in page if post.version_id}
    cards = {v.pk: card for v, card in localized_problem_cards(list(linked.values()))}
    for post in page:
        if post.version_id:
            post.exercise = cards[post.version_id]
    return page


def directory(params):
    kind = params.get("kind", "")
    problem = params.get("problem", "")
    revision = params.get("revision", "")
    unanswered = params.get("unanswered", "")
    query = params.get("q", "").strip()[:100]
    if kind and kind not in Post.Kind.values:
        raise Http404
    if unanswered and (unanswered != "1" or kind != Post.Kind.QUESTION):
        raise Http404
    if (revision and not problem) or any("\x00" in value for value in (problem, query)):
        raise Http404

    posts = public_posts()
    scope = {}
    if problem:
        posts, scope = exercise_scope(posts, problem, revision)

    if kind:
        posts = posts.filter(kind=kind)
    if query:
        posts = posts.filter(
            Q(title__icontains=query)
            | Q(body__icontains=query)
            | Q(author__username__icontains=query)
            | Q(version__problem__id__icontains=query)
            | Q(version__data__title__icontains=query)
            | Q(version_id__in=translated_title_versions(query))
        )
    replies = Comment.objects.filter(post_id=OuterRef("pk"), state=State.PUBLISHED)
    posts = posts.annotate(has_reply=Exists(replies))
    if unanswered:
        posts = posts.filter(has_reply=False)

    filters = QueryDict(mutable=True)
    for key, value in (
        ("problem", problem),
        ("revision", revision),
        ("kind", kind),
        ("unanswered", unanswered),
        ("q", query),
    ):
        if value:
            filters[key] = value
    return {
        **scope,
        "page": discussion_page(posts, params.get("page")),
        "kind": kind,
        "problem": problem,
        "revision": revision,
        "unanswered": unanswered,
        "query": query,
        "filters": filters,
    }
