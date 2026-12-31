"""Read-only text projections; project plans and progress evidence stay unchanged."""

from django.db.models import F
from django.db.models.fields.json import KT
from django.utils.translation import get_language

from localization.activities import activity_text, english_text
from localization.presentation import localized_problem_cards
from projects.models import ProjectRevision, ProjectStage
from projects.progress import candidate_projects, stage_cards, stage_progress, stages_by_revision


def filter_practice_projects(cards, selection):
    revisions = (
        ProjectRevision.objects.filter(project__published=True, pk=F("project__current_id"))
        .annotate(title=KT("data__title"))
        .order_by("project_id")
        .values("project_id", "pk", "revision", "title", "digest")
    )
    choices = {revision["project_id"]: revision for revision in revisions}
    english = (get_language() or "").split("-")[0] == "en"
    for slug, choice in choices.items():
        fingerprint = choice.pop("digest")
        if not english:
            continue
        translation = english_text("projects", slug, choice["revision"], fingerprint)
        if translation:
            choice["title"] = translation["title"]
        else:
            choice["translation_fallback"] = True
    if not selection:
        return cards, choices
    stages = ProjectStage.objects.filter(
        revision__project__published=True,
        revision_id=F("revision__project__current_id"),
        problem_version__problem__published=True,
        problem_version_id=F("problem_version__problem__current_id"),
    )
    if selection != "*":
        if selection not in choices:
            return [], choices
        # Link and filter by the same immutable revision if a plan changes mid-request.
        stages = stages.filter(revision_id=choices[selection]["pk"])
    versions = set(stages.order_by().values_list("problem_version_id", flat=True).distinct())
    return [card for card in cards if card["version_id"] in versions], choices


def revision_card(project, revision, *, stages=()):
    return {
        "id": project.pk,
        "revision": revision.revision,
        **activity_text("projects", revision, cards=stages),
        "historical": project.current_id != revision.pk,
    }


def project_cards(projects, user):
    if not user.is_authenticated:
        return [revision_card(project, project.current) for project in projects]
    groups = stages_by_revision([project.current_id for project in projects], user)
    summaries = []
    for project in projects:
        stages = groups.get(project.current_id, [])
        plan = revision_card(project, project.current, stages=stages)
        plan.update(stage_progress(stages))
        summaries.append(plan)
    return summaries


def learner_projects(user, *, after=None):
    plans = project_cards(candidate_projects(user, after), user)
    return sorted(
        (plan for plan in plans if plan["completed"]),
        key=lambda plan: plan["latest_completion"],
        reverse=True,
    )


def localized_stage_cards(revision, user):
    cards = stage_cards(revision, user)
    versions = {
        stage.key: stage.problem_version
        for stage in revision.stages.select_related("problem_version")
    }
    titles = dict(localized_problem_cards([versions[c["key"]] for c in cards if c["available"]]))
    for card in cards:
        # Withdrawn problems have no title projection or accessible stage page.
        if card["available"]:
            problem = titles[versions[card["key"]]]
            card["problem_title"] = problem["title"]
            card["problem_language"] = problem["content_language"]
            card["problem_translation_fallback"] = problem["translation_fallback"]
    return cards
