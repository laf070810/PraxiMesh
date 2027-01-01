"""Read one page of the owner's notes without materializing unrelated text."""

import re

from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from core.models import KnowledgeNode, Problem, ProblemVersion
from learning.models import Note
from localization.presentation import (
    localized_graph,
    localized_node,
    localized_problem,
    localized_problem_cards,
)

KINDS = {
    "problem": Q(version__isnull=False),
    "node": Q(node__isnull=False),
    "independent": Q(version__isnull=True, node__isnull=True),
}


def excerpt(body, pattern):
    match = pattern.search(body)
    if not match:
        return None
    before, after = match.span()
    return {
        "before": ("…" if before > 45 else "") + body[max(0, before - 45) : before],
        "match": match.group(),
        "after": body[after : after + 55] + ("…" if after + 55 < len(body) else ""),
    }


def _prepare_page(page, query):
    # Bind translated titles to the original versions, even after a revision.
    versions = {note.version_id: note.version for note in page if note.version_id}
    nodes = {note.node_id: note.node for note in page if note.node_id}
    problems = {v.pk: card for v, card in localized_problem_cards(versions.values())}
    knowledge = localized_graph(nodes.values())
    pattern = re.compile(re.escape(query), re.IGNORECASE) if query else None
    for note in page:
        if note.version_id:
            problem = note.version.problem
            note.target = problems[note.version_id]
            note.withdrawn = not problem.published or not problem.current_id
            note.old_revision = note.version_id != problem.current_id
        elif note.node_id:
            note.target = knowledge[note.node_id]
            note.withdrawn = not note.node.published
        if pattern:
            note.excerpt = excerpt(note.body, pattern)


def notebook(user, *, problem, node, query, kind, number):
    notes = Note.objects.filter(user=user)
    target = None
    create_url = reverse("learning:note_create")
    if kind:
        if kind not in KINDS or problem or node:
            raise Http404
        notes = notes.filter(KINDS[kind])
    if problem:
        current = get_object_or_404(
            Problem.objects.select_related("current"),
            pk=problem,
            published=True,
            current__isnull=False,
        ).current
        target = localized_problem(current, summary_only=True)
        create_url += f"?version={current.pk}"
        notes = notes.filter(version__problem_id=problem)
    elif node:
        target = localized_node(get_object_or_404(KnowledgeNode, pk=node, published=True))
        create_url += f"?node={node}"
        notes = notes.filter(node_id=node)
    if query:
        notes = notes.filter(Q(title__icontains=query) | Q(body__icontains=query))
    else:
        notes = notes.defer("body")
    notes = notes.prefetch_related(
        "node", Prefetch("version", queryset=ProblemVersion.objects.select_related("problem"))
    )
    page = Paginator(notes, 20).get_page(number)
    _prepare_page(page, query)
    return {
        "page": page,
        "query": query,
        "kind": kind,
        "target": target,
        "create_url": create_url,
        "problem": problem,
        "node": node,
    }
