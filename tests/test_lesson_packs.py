"""Add reviewed lessons to existing catalogs without republishing old records."""

import io
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection
from django.test.utils import CaptureQueriesContext

from challenges.catalog import import_package as publish_challenges
from challenges.catalog import load_package
from challenges.models import Challenge, ChallengeTask, Participation
from core import lesson_packs
from core.content import ContentError, compose_package, digest, import_package
from core.lesson_packs import (
    DECODER,
    DIPHOTON,
    FIT_WEIGHTS,
    HTTP_NOTES,
    IMAGE_EDGES,
    MINI_GIT,
    OBSERVATORY,
    PACKS,
    PAGING,
    REGRESSION,
    ROVER,
    TINY_NETWORK,
    extend,
)
from core.models import Draft, KnowledgeNode, Problem, ProblemVersion, Submission
from localization.models import KnowledgeSnapshot, KnowledgeTranslation, ProblemTranslation
from organizations.models import ManagedObject, Organization, Package
from organizations.services import OrganizationError
from projects.models import Project, ProjectRevision, ProjectStage
from tests.test_learning import current, job, next_version


def run_command(*args):
    output = io.StringIO()
    call_command("content_extend", *args, stdout=output)
    return json.loads(output.getvalue())


def assert_no_writes(queries):
    for row in queries:
        assert row["sql"].split()[0] not in {"UPDATE", "INSERT", "DELETE"}


@pytest.fixture
def previous_catalog(catalog, settings):
    root = settings.CONTENT_ROOT
    previous = compose_package(
        root / "starter.json",
        [
            root / "candidates/cuda.json",
            root / "candidates/numpy-attention.json",
            root / "candidates/cuda-optimization.json",
        ],
    )
    assert digest(previous) == "935bfd45e44a1aa6729949871b612476f760731b966133558da55e9b812bc159"
    import_package(previous)
    return previous


def test_output_file_is_exclusive_and_failing_to_write_it_rolls_back(previous_catalog, tmp_path):
    report = tmp_path / "preview.json"
    call_command("content_extend", *PACKS, "--output", str(report))
    before = report.read_bytes()
    assert json.loads(before) == run_command(*PACKS)
    with pytest.raises(CommandError):
        call_command("content_extend", *PACKS, "--apply", "--output", str(report))
    assert report.read_bytes() == before
    assert not Challenge.objects.exists()
    assert not Problem.objects.filter(pk="supply-routes").exists()
    assert not Problem.objects.filter(pk="relu-layer").exists()
    assert not Problem.objects.filter(pk="diphoton-mass").exists()


def test_old_installation_keeps_its_custom_content_users_and_achievements(
    previous_catalog, user, settings, logged_client
):
    root = settings.CONTENT_ROOT
    previous = previous_catalog
    extra = dict(previous["problems"][0], id="local-exercise", title="Local exercise")
    import_package({**previous, "problems": [*previous["problems"], extra]})
    old = load_package(root / "challenges.json")["challenges"][0]
    publish_challenges({"schema_version": 1, "challenges": [old]})
    original = Challenge.objects.get(pk=old["id"])
    joined = Participation.objects.create(user=user, revision=original.current)
    local = current("local-exercise")
    saved = Draft.objects.create(user=user, version=local, source="# original")
    passed = job(user, local)
    before = dict(Problem.objects.values_list("id", "current_id"))
    with CaptureQueriesContext(connection) as reads:
        plan = run_command(*PACKS)
    assert_no_writes(reads)
    assert plan["mode"] == "preview" and not Challenge.objects.filter(pk=REGRESSION).exists()
    assert len(plan[OBSERVATORY]["nodes"]["add"]) == 8
    assert plan[OBSERVATORY]["problems"]["add"] == [
        "observing-nights",
        "supply-routes",
        "telescope-windows",
    ]
    assert plan[REGRESSION]["challenges"]["add"] == [REGRESSION]
    assert len(plan[TINY_NETWORK]["nodes"]["add"]) == 8
    assert plan[TINY_NETWORK]["problems"]["add"] == [
        "minibatch-update",
        "relu-layer",
        "two-layer-prediction",
    ]
    assert len(plan[DIPHOTON]["nodes"]["add"]) == 9
    assert plan[DIPHOTON]["problems"]["add"] == [
        "diphoton-mass",
        "mass-histogram",
        "sideband-yield",
    ]
    assert plan[DECODER]["projects"] == {"add": [DECODER], "keep": []}
    assert len(plan[DECODER]["problems"]["add"]) == 4
    assert len(plan[DECODER]["nodes"]["add"]) == 11
    assert plan[MINI_GIT]["projects"] == {"add": [MINI_GIT], "keep": []}
    assert len(plan[MINI_GIT]["problems"]["add"]) == 4
    assert len(plan[MINI_GIT]["nodes"]["add"]) == 11
    assert plan[HTTP_NOTES]["projects"] == {"add": [HTTP_NOTES], "keep": []}
    assert len(plan[HTTP_NOTES]["problems"]["add"]) == 4
    assert len(plan[HTTP_NOTES]["nodes"]["add"]) == 11
    assert len(plan[IMAGE_EDGES]["nodes"]["add"]) == 11
    assert plan[IMAGE_EDGES]["problems"]["add"] == [
        "edge-landmarks",
        "kernel-scan",
        "pixel-patch",
        "pool-switches",
    ]
    assert len(plan[ROVER]["nodes"]["add"]) == 9
    assert plan[ROVER]["problems"]["add"] == ["action-return", "policy-value", "rover-planner"]
    assert len(plan[PAGING]["nodes"]["add"]) == 9
    assert plan[PAGING]["problems"]["add"] == [
        "trace-page-faults",
        "translate-pages",
        "writeback-pager",
    ]
    assert plan[FIT_WEIGHTS]["nodes"]["add"] == ["tutorial-fit-weights"]
    assert plan[FIT_WEIGHTS]["problems"] == {"add": [], "keep": []}
    assert not Project.objects.exists()
    assert run_command(*PACKS, "--apply") == dict(plan, mode="apply")
    assert dict(Problem.objects.filter(pk__in=before).values_list("id", "current_id")) == before
    assert Problem.objects.filter(published=True).count() == 61
    assert KnowledgeNode.objects.filter(published=True).count() == 151
    assert ProblemTranslation.objects.filter(published=True).count() == 31
    assert KnowledgeTranslation.objects.filter(published=True).count() == 88
    project = Project.objects.get(pk=DECODER, published=True)
    assert project.current.stages.count() == 4
    assert Participation.objects.get(pk=joined.pk).joined_at == joined.joined_at
    assert Draft.objects.get(pk=saved.pk).updated_at == saved.updated_at
    assert Submission.objects.get(pk=passed.pk).version_id == local.pk
    assert logged_client.get("/me/").context["completed"] == 1
    lesson = logged_client.get("/learn/observatory-planning/", HTTP_ACCEPT_LANGUAGE="en")
    assert b"Dynamic programming at the observatory" in lesson.content
    activity = logged_client.get(f"/challenges/{REGRESSION}/", HTTP_ACCEPT_LANGUAGE="en")
    assert b"Train your first regression model" in activity.content
    assert b"Adjust the slope" in activity.content
    assert (
        b"2026 introductory coding challenge"
        in logged_client.get("/challenges/mine/", HTTP_ACCEPT_LANGUAGE="en").content
    )

    # A maintainer has since hidden the old activity and two translations.
    Challenge.objects.filter(pk=original.pk).update(published=False)
    ProblemTranslation.objects.filter(version__problem_id="supply-routes").update(published=False)
    KnowledgeTranslation.objects.filter(snapshot__node_id="dynamic-programming").update(
        published=False
    )
    with CaptureQueriesContext(connection) as repeat:
        next_plan = run_command(*PACKS, "--apply")
    assert_no_writes(repeat)
    assert next_plan[DECODER]["projects"] == {"add": [], "keep": [DECODER]}
    assert next_plan[HTTP_NOTES]["projects"] == {"add": [], "keep": [HTTP_NOTES]}
    assert next_plan[MINI_GIT]["projects"] == {"add": [], "keep": [MINI_GIT]}
    assert next_plan[OBSERVATORY]["problems"]["keep"] == plan[OBSERVATORY]["problems"]["add"]
    assert next_plan[TINY_NETWORK]["problems"]["keep"] == plan[TINY_NETWORK]["problems"]["add"]
    assert next_plan[DIPHOTON]["problems"]["keep"] == plan[DIPHOTON]["problems"]["add"]
    assert next_plan[REGRESSION]["challenges"]["keep"] == [REGRESSION]
    assert not Challenge.objects.get(pk=original.pk).published
    assert ProblemTranslation.objects.filter(published=False).count() == 1
    assert KnowledgeTranslation.objects.filter(published=False).count() == 1


@pytest.mark.parametrize(
    "change", ["node", "problem", "withdraw", "translation", "network-translation", "old-task"]
)
def test_collision_or_late_failure_never_leaves_half_a_lesson(
    previous_catalog, change, monkeypatch
):
    if change == "translation":
        monkeypatch.setattr(lesson_packs, "OBSERVATORY_EN_DIGEST", "0" * 64)
    elif change == "network-translation":
        monkeypatch.setattr(lesson_packs, "NETWORK_EN_DIGEST", "0" * 64)
    elif change == "old-task":
        next_version(current("gradient-step"))
    elif change == "problem":
        Problem.objects.create(pk="observing-nights", published=False)
    elif change == "withdraw":
        extend([REGRESSION], apply=True)
        Challenge.objects.filter(pk=REGRESSION).update(published=False)
    else:
        KnowledgeNode.objects.create(
            id="supply-routes", title="User-owned", kind="topic", data={}, published=False
        )
    counts = [
        KnowledgeNode,
        Problem,
        ProblemVersion,
        KnowledgeSnapshot,
        Challenge,
        ChallengeTask,
        Project,
        ProjectRevision,
        ProjectStage,
    ]
    before = [model.objects.count() for model in counts]
    for options in ((), ("--apply",)):
        with pytest.raises(CommandError):
            run_command(*PACKS, *options)
        assert [model.objects.count() for model in counts] == before
        assert not ProblemTranslation.objects.exists() and not KnowledgeTranslation.objects.exists()
    assert not Challenge.objects.filter(published=True).exists()


@pytest.mark.parametrize(
    "pack, path, final, prefix",
    [
        (DECODER, "decoder-inference", "increment", "DECODER"),
        (MINI_GIT, "version-control-lab", "replay", "GIT"),
        (HTTP_NOTES, "http-notes-lab", "serve", "NOTES"),
    ],
)
@pytest.mark.parametrize("conflict", ["withdrawn", "occupied", "pin", "translation", "binding"])
def test_project_and_exercises_publish_together(
    previous_catalog, conflict, monkeypatch, pack, path, final, prefix
):
    if conflict in {"withdrawn", "binding"}:
        extend([pack], apply=True)
        if conflict == "withdrawn":
            Project.objects.filter(pk=pack).update(published=False)
        else:
            ProjectStage.objects.filter(key=final).update(data={})
    elif conflict == "occupied":
        Project.objects.create(pk=pack, published=False)
    elif conflict == "pin":
        monkeypatch.setattr(lesson_packs, prefix + "_PROJECT", "1" * 64)
    else:
        monkeypatch.setattr(lesson_packs, prefix + "_PROJECT_EN", "2" * 64)
    before = list(Project.objects.values_list("pk", "published", "current_id"))
    versions = dict(Problem.objects.values_list("pk", "current_id"))
    for apply in (False, True):
        with pytest.raises(ContentError):
            extend([OBSERVATORY, pack], apply=apply)
        assert not KnowledgeNode.objects.filter(pk="observatory-planning").exists()
        assert dict(Problem.objects.values_list("pk", "current_id")) == versions
        assert list(Project.objects.values_list("pk", "published", "current_id")) == before
        if conflict not in {"withdrawn", "binding"}:
            assert not KnowledgeNode.objects.filter(pk=path).exists()
            assert not ProblemTranslation.objects.exists()


def test_does_not_reactivate_or_replace_an_existing_lesson(catalog):
    extend([OBSERVATORY], apply=True)
    KnowledgeNode.objects.filter(pk="prefix-decisions").update(published=False)
    with pytest.raises(ContentError, match="prefix-decisions"):
        extend([OBSERVATORY], apply=True)
    KnowledgeNode.objects.filter(pk="prefix-decisions").update(published=True)
    latest = next_version(current("observing-nights"))
    with pytest.raises(ContentError, match="observing-nights"):
        extend([OBSERVATORY], apply=True)
    assert current("observing-nights").pk == latest.pk
    assert not Challenge.objects.exists()


def test_third_party_ownership_and_missing_prerequisites(catalog, user):
    org = Organization.objects.create(pk="college", name="College", created_by=user)
    package = Package.objects.create(organization=org, slug="workshop")
    ManagedObject.objects.create(
        pk="telescope-windows", package=package, kind="problem", digest="a" * 64
    )
    with pytest.raises(OrganizationError):
        extend([OBSERVATORY], apply=True)
    assert not Problem.objects.filter(pk="telescope-windows").exists()
    assert extend([REGRESSION], apply=True)[REGRESSION]["challenges"]["add"] == [REGRESSION]
    with pytest.raises(ContentError):
        extend(["../arbitrary"], apply=True)


def test_missing_prerequisites_are_not_silently_restored(catalog):
    with pytest.raises(ContentError, match="deep-learning"):
        extend([TINY_NETWORK], apply=True)
    assert not KnowledgeNode.objects.filter(pk="tiny-neural-network").exists()
    KnowledgeNode.objects.filter(pk="programming").update(published=False)
    with pytest.raises(ContentError, match="reference"):
        extend([OBSERVATORY], apply=True)
    assert not KnowledgeNode.objects.get(pk="programming").published
    assert not KnowledgeNode.objects.filter(pk="observatory-planning").exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL publication lock")
def test_concurrent_publishers_add_each_lesson_only_once(previous_catalog):
    barrier = Barrier(2)

    def publish():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return extend(PACKS, apply=True)
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        plans = list(pool.map(lambda _: publish(), range(2)))
    assert sorted(len(p[OBSERVATORY]["problems"]["add"]) for p in plans) == [0, 3]
    assert sorted(len(p[TINY_NETWORK]["problems"]["add"]) for p in plans) == [0, 3]
    assert sorted(len(p[DIPHOTON]["problems"]["add"]) for p in plans) == [0, 3]
    assert sorted(len(p[ROVER]["problems"]["add"]) for p in plans) == [0, 3]
    assert sorted(len(p[ROVER]["nodes"]["add"]) for p in plans) == [0, 9]
    assert sorted(len(p[IMAGE_EDGES]["nodes"]["add"]) for p in plans) == [0, 11]
    assert sorted(len(p[IMAGE_EDGES]["problems"]["add"]) for p in plans) == [0, 4]
    projects = (DECODER, MINI_GIT, HTTP_NOTES)
    assert ProjectRevision.objects.count() == len(projects)
    for name in projects:
        published = sorted(
            (len(p[name]["problems"]["add"]), p[name]["projects"]["add"]) for p in plans
        )
        assert published == [(0, []), (4, [name])]
        revision = ProjectRevision.objects.get(project_id=name)
        assert ProjectStage.objects.filter(revision=revision).count() == 4
    assert sorted(len(p[REGRESSION]["challenges"]["add"]) for p in plans) == [0, 1]
    assert ChallengeTask.objects.count() == 3
