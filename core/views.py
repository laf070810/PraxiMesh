import json
import secrets
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from coaching import plan_progress
from coaching.export import export_user_data as export_coaching
from community.services import export_user_data as export_community
from core.discovery import (
    EVALUATORS,
    KNOWLEDGE_KINDS,
    LIBRARIES,
    PRACTICE_PAGE_SIZE,
    RUNTIMES,
    choices,
    evaluation_status,
    filter_resources,
    metadata,
)
from core.drafts import DraftConflict, attach_current_drafts, draft_revision, write_draft
from core.editor_submissions import editor_budget, form_key, submission_key, submit_editor
from core.forms import ProfileForm, RecoveryForm, RegisterForm, SourceForm
from core.limits import consume
from core.models import AccountProfile, Draft, Enrollment, KnowledgeNode, Problem, Submission
from core.queue import AdmissionError, available, gpu_available, supports
from core.resources import GPU_BUDGET_POLICY, reservation_data, usage
from core.result_evidence import (
    evidence_jobs,
    is_formal_evidence,
    safe_result,
)
from core.self_tests import editor_case, result_cases, submitted_case
from core.submission_history import batch_times, submission_timing
from judge.backends import result_environment_label
from judge.gpu_contract import EVALUATOR as CUDA_EVALUATOR
from judge.gpu_contract import SOURCE_BYTES as CUDA_SOURCE_BYTES
from learning.concept_map import build as build_concept_map
from learning.interactive import interactive_example
from learning.models import Bookmark, TutorialReading
from learning.offline import download_lessons
from learning.paths import path_progress, reading_digests, tracked_paths
from learning.services import export_user_data as export_learning
from localization.presentation import VERDICTS as LABELS
from localization.presentation import (
    localized_graph,
    localized_problem_cards,
    problem_knowledge,
    result_label,
)
from localization.presentation import localized_problem as public_problem
from organizations.export import export_user_data as export_organizations
from practice_api.models import AccessToken
from practice_api.services import RequestMismatch
from practice_api.services import export_user_data as export_practice_api
from projects.presentation import filter_practice_projects, learner_projects
from showcase.services import SharingError, result_metrics
from showcase.services import export_user_data as export_showcase


def has_node(nodes, target, kind):
    return target in nodes and nodes[target]["kind"] == kind


def graph(*, searchable=False):
    nodes = localized_graph(KnowledgeNode.objects.filter(published=True), searchable=searchable)
    # One package can stay published after another withdraws a target it referenced.
    for node in nodes.values():
        for field, kind in (("domains", "domain"), ("topics", "topic"), ("concepts", "concept")):
            node[field] = [key for key in node[field] if has_node(nodes, key, kind)]
        node["relations"] = [
            edge for edge in node["relations"] if has_node(nodes, edge["target"], "concept")
        ]
        node["steps"] = [
            step
            for step in node["steps"]
            if step["kind"] == "problem" or has_node(nodes, step["target"], "tutorial")
        ]
    return nodes


def states(user):
    if not user.is_authenticated:
        return {}, set()
    tried, accepted = set(), set()
    for job in evidence_jobs(user).iterator(chunk_size=100):
        if is_formal_evidence(job):
            tried.add(job.version.problem_id)
            if job.verdict == "accepted":
                accepted.add(job.version_id)
    return {key: "attempted" for key in tried}, accepted


def problem_cards(user, *, for_practice=False):
    attempted, accepted = states(user)
    versions = [
        p.current
        for p in Problem.objects.filter(published=True, current__isnull=False).select_related(
            "current"
        )
    ]
    services = evaluation_status(versions) if for_practice else None
    cards = []
    for version, card in localized_problem_cards(versions, searchable=for_practice):
        if services is not None:
            card.update(metadata(version, **services))
            card["judge_message"] = assessment_message(version, card["ready"])
        card["version_id"] = version.pk
        card["state"] = (
            "completed" if version.pk in accepted else attempted.get(version.problem_id, "new")
        )
        cards.append(card)
    return cards


@require_GET
def home(request):
    nodes = graph()
    return render(
        request,
        "home.html",
        {
            "domains": [n for n in nodes.values() if n["kind"] == "domain"],
            "paths": [n for n in nodes.values() if n["kind"] == "path"],
            "has_examples": any(interactive_example(slug, node) for slug, node in nodes.items()),
            "problem_count": Problem.objects.filter(published=True).count(),
        },
    )


@require_GET
def learn(request):
    query = request.GET.get("q", "")[:100].strip().casefold()
    domain = request.GET.get("domain", "")
    kind = request.GET.get("kind", "")
    download = request.GET.get("download") == "html"
    if download and kind != "interactive":
        raise Http404
    catalog = graph(searchable=bool(query))
    for slug, node in catalog.items():
        node["example"] = interactive_example(slug, node)
        node["kind_label"] = KNOWLEDGE_KINDS[node["kind"]]
        if kind == "interactive" and query and node["example"]:
            node["search_text"] = " ".join(
                [node["search_text"], *(catalog[key]["search_text"] for key in node["concepts"])]
            )
    nodes = catalog.values()
    interactive_count = sum(node["example"] is not None for node in nodes)
    kinds = KNOWLEDGE_KINDS.copy()
    if interactive_count or kind == "interactive":
        kinds["interactive"] = gettext("互动教程")
    context = {
        "nodes": nodes,
        "domains": [node for node in nodes if node["kind"] == "domain"],
        "kinds": kinds,
        "interactive_count": interactive_count,
        "interactive": kind == "interactive",
        "page": None,
    }
    if query or domain or kind:
        matches = [
            node
            for node in nodes
            if (not query or query in node["search_text"])
            and (not kind or node["kind"] == kind or (kind == "interactive" and node["example"]))
            and (
                not domain
                or domain in node["domains"]
                or (node["kind"] == "domain" and node["id"] == domain)
            )
        ]
        if download:
            return download_lessons(matches)
        context["page"] = Paginator(matches, 12).get_page(request.GET.get("page"))
    return render(request, "learn.html", context)


@require_GET
def concept_map(request):
    context = build_concept_map(
        graph(),
        problem_cards(request.user),
        goal=request.GET.get("goal", ""),
        focus=request.GET.get("focus", ""),
    )
    return render(request, "learning/concept_map.html", context)


@require_GET
def node_detail(request, slug):
    nodes = graph()
    if slug not in nodes:
        raise Http404
    data = nodes[slug]
    example = interactive_example(slug, data)
    if request.GET.get("download") == "html":
        if not example:
            raise Http404
        return download_lessons([data])
    cards = problem_cards(request.user)
    related_nodes = [
        n for n in nodes.values() if slug in n["domains"] + n["topics"] + n["concepts"]
    ]
    concepts = {slug} if data["kind"] == "concept" else set(data["concepts"])
    if data["kind"] in {"domain", "topic"}:
        concepts |= {n["id"] for n in related_nodes if n["kind"] == "concept"}
    problems = [p for p in cards if concepts.intersection(p["concepts"])]
    edges = [{**edge, "node": nodes[edge["target"]]} for edge in data["relations"]]
    incoming = [n for n in nodes.values() if any(e["target"] == slug for e in n["relations"])]
    progress = {}
    enrolled = False
    if data["kind"] == "path":
        lessons = [step["target"] for step in data["steps"] if step["kind"] == "tutorial"]
        progress = path_progress(
            data, {p["id"]: p for p in cards}, nodes, reading_digests(request.user, lessons)
        )
        enrolled = (
            request.user.is_authenticated
            and Enrollment.objects.filter(user=request.user, path_id=slug).exists()
        )
    reading = None
    if request.user.is_authenticated and data["kind"] == "tutorial":
        reading = TutorialReading.objects.filter(user=request.user, tutorial_id=slug).first()
    return render(
        request,
        "node.html",
        {
            "node": data,
            "example": example,
            "example_first": request.GET.get("experiment") == "1",
            "related": related_nodes,
            "linked_concepts": [nodes[c] for c in data["concepts"]],
            "problems": problems,
            "edges": edges,
            "incoming": incoming,
            **progress,
            "enrolled": enrolled,
            "reading": reading,
            "reading_current": reading is not None
            and reading.content_digest == data["source_digest"],
        },
    )


@require_POST
@login_required
def enroll(request, slug):
    path = get_object_or_404(KnowledgeNode, id=slug, kind="path", published=True)
    if request.POST.get("action") == "leave":
        Enrollment.objects.filter(user=request.user, path=path).delete()
    else:
        Enrollment.objects.get_or_create(user=request.user, path=path)
    return redirect("node", slug=slug)


@never_cache
@require_GET
def practice(request):
    state = request.GET.get("state", "")
    bookmarked = request.GET.get("bookmarked", "")
    if bookmarked not in ("", "1", "0"):
        raise Http404
    if (state in ("unfinished", "incomplete") or bookmarked) and not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    query = request.GET.get("q", "")[:100].strip().casefold()
    nodes = graph(searchable=bool(query))
    cards = problem_cards(request.user, for_practice=True)
    unfinished = attach_current_drafts(request.user, cards)
    if request.user.is_authenticated:
        saved = set(
            Bookmark.objects.filter(user=request.user)
            .order_by()
            .values_list("problem_id", flat=True)
        )
        for card in cards:
            card["bookmarked"] = card["id"] in saved
    for card in cards:
        card["concepts"] = [key for key in card["concepts"] if has_node(nodes, key, "concept")]
    tag = request.GET.get("tag", "")
    tag_choices = {name for card in cards for name in card["tags"]}
    if tag and any(tag in card["search_tags"] for card in cards):
        tag_choices.add(tag)
    options = {
        "evaluator_choices": choices(cards, "evaluator", EVALUATORS),
        "runtime_choices": choices(cards, "runtime", RUNTIMES),
        "library_choices": choices(cards, "library", LIBRARIES),
        "has_gpu": any(card["resource_kind"] == "gpu" for card in cards),
        "tag_choices": sorted(tag_choices, key=lambda name: (name.casefold(), name)),
    }
    if state == "unfinished":
        cards = unfinished
        state = ""
    elif state == "incomplete":
        cards = [card for card in cards if card["state"] != "completed"]
        state = ""
    if bookmarked:
        cards = [card for card in cards if card["bookmarked"] == (bookmarked == "1")]
    project = request.GET.get("project", "")
    cards, projects = filter_practice_projects(cards, project)
    options["project_choices"] = projects.values()
    options["selected_project"] = projects.get(project)
    cards = filter_resources(cards, request.GET)
    if tag:
        cards = [card for card in cards if tag in card["search_tags"]]
    domain = request.GET.get("domain", "")
    topic = request.GET.get("topic", "")
    concept = request.GET.get("concept", "")
    path = request.GET.get("path", "")
    difficulty = request.GET.get("difficulty", "")
    language = request.GET.get("language", "")
    evaluator = request.GET.get("evaluator", "")
    if evaluator:
        cards = [p for p in cards if p["evaluator"] == evaluator]
    for key, value in [("difficulty", difficulty), ("state", state), ("language", language)]:
        if value:
            cards = [p for p in cards if p[key] == value]
    if query:
        cards = [
            p
            for p in cards
            if query in p["search_text"]
            or any(query in nodes[c]["search_text"] for c in p["concepts"])
        ]
    if concept:
        cards = [p for p in cards if concept in p["concepts"]]
    if domain:
        cards = [p for p in cards if any(domain in nodes[c]["domains"] for c in p["concepts"])]
    if topic:
        cards = [p for p in cards if any(topic in nodes[c]["topics"] for c in p["concepts"])]
    if path:
        targets = {
            s["target"] for s in nodes.get(path, {}).get("steps", []) if s["kind"] == "problem"
        }
        cards = [p for p in cards if p["id"] in targets]
    pagination = Paginator(cards, PRACTICE_PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "practice.html",
        {"page": pagination, "nodes": nodes.values(), "params": params.urlencode(), **options},
    )


def current_problem(slug, *, required=True):
    problem = (
        Problem.objects.select_related("current")
        .filter(id=slug, published=True, current__isnull=False)
        .first()
    )
    if required and problem is None:
        raise Http404
    return problem


def assessment_message(version, ready):
    if ready:
        return gettext("评测已就绪。")
    if version.data["evaluator"] == CUDA_EVALUATOR:
        from core.gpu_admission import configured

        if settings.JUDGE_ENABLED and configured():
            return gettext("CUDA 评测暂不可用。")
        return gettext("此站点未启用 CUDA 评测。")
    if not supports(version):
        return gettext("当前环境不支持此运行方式，仍可阅读与保存草稿。")
    if version.data["evaluator"] == "python-numpy-function-v1":
        return gettext("NumPy 评测暂不可用。")
    return gettext("评测暂不可用。")


def assessment_status(version):
    ready = available(version)
    return {
        "version_id": version.pk,
        "available": ready,
        "message": assessment_message(version, ready),
    }


@require_GET
def problem_readiness(request, slug):
    response = JsonResponse(assessment_status(current_problem(slug).current))
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def problem_detail(request, slug):
    return render_problem(request, current_problem(slug))


@require_GET
@login_required
def edit_submission(request, job_id):
    job = get_object_or_404(
        Submission.objects.select_related("version__problem__current"), pk=job_id, user=request.user
    )
    problem = job.version.problem
    if not problem.published or problem.current_id != job.version_id:
        return redirect("submission", job_id=job.pk)
    return render_problem(request, problem, submission=job)


def render_problem(
    request,
    problem,
    *,
    submission=None,
    submitted_source=None,
    source_error="",
    http_status=200,
    conflict=None,
    new_request=False,
):
    from localization.presentation import runtime_description

    request.code_editor = True
    data = public_problem(problem.current)
    source = data["starter"]
    revision = request.POST.get("draft_revision")
    if request.user.is_authenticated and revision is None:
        saved = (
            Draft.objects.filter(user=request.user, version=problem.current)
            .values_list("source", flat=True)
            .first()
        )
        revision = draft_revision(request.user, problem.current, saved)
        if saved is not None:
            source = saved
    # When redisplaying a rejected form, keep its original comparison point.
    if submitted_source is not None:
        source = submitted_source
    elif submission is not None:
        source = submission.source
    nodes = graph()
    knowledge = problem_knowledge(data["concepts"], nodes=nodes)
    concepts = {node["id"] for node in knowledge["concepts"]}
    tutorials = sorted(
        (
            n
            for n in nodes.values()
            if n["kind"] == "tutorial" and concepts.intersection(n["concepts"])
        ),
        key=lambda n: (-len(concepts.intersection(n["concepts"])), n["title"], n["id"]),
    )
    status = assessment_status(problem.current)
    return render(
        request,
        "problem.html",
        {
            "problem": data,
            "version_id": problem.current_id,
            "version_digest": problem.current.digest,
            "source": source,
            "source_error": source_error,
            "draft_revision": revision,
            "submission_key": uuid.uuid4() if new_request else form_key(request.POST),
            "draft_conflict": conflict,
            "cuda_source_bytes": CUDA_SOURCE_BYTES,
            "editing_submission": submission is not None,
            "self_test": editor_case(request, problem.current, submission, data["examples"]),
            "editor_budget": editor_budget(request.user, problem.current)
            if request.user.is_authenticated
            else None,
            **knowledge,
            "tutorials": tutorials,
            "fit_experiment": data["evaluator"] == "python-weighted-fit-v1"
            and any(
                n["id"] == "tutorial-fit-weights" and interactive_example(n["id"], n)
                for n in tutorials
            ),
            "judge_available": status["available"],
            "judge_message": status["message"],
            "runtime_description": runtime_description(problem.current),
            "bookmarked": request.user.is_authenticated
            and Bookmark.objects.filter(user=request.user, problem=problem).exists(),
        },
        status=http_status,
    )


def editor_source(fields):
    source = fields.get("source", "")
    if fields.get("source_line_endings") == "lf":
        # HTML forms can transmit the textarea's LF as CRLF.
        return source.replace("\r\n", "\n")
    return source


def editor_error(request, problem, source, message, status=400):
    if request.get_preferred_type(["application/json", "text/html"]) == "text/html":
        # Never put old code into a form targeting the replacement version.
        if (
            problem is None
            or status == 409
            or request.POST.get("version") != str(problem.current_id)
        ):
            return render(
                request,
                "unsaved_code.html",
                {
                    "source": source,
                    "custom_case": submitted_case(request.POST)
                    if request.POST.get("mode") == "custom"
                    else None,
                },
                status=404 if problem is None else 409,
            )
        return render_problem(
            request, problem, submitted_source=source, source_error=message, http_status=status
        )
    if problem is None:
        raise Http404
    return JsonResponse({"error": message}, status=status)


def draft_conflict_response(request, problem, source, conflict):
    if request.get_preferred_type(["application/json", "text/html"]) == "text/html":
        return render_problem(
            request, problem, submitted_source=source, conflict=conflict, http_status=409
        )
    return JsonResponse(
        {
            "error": gettext("草稿已在别处更新。本页的改动尚未保存，也没有发起评测。"),
            "draft_conflict": {"revision": conflict.revision, "source": conflict.source},
        },
        status=409,
    )


@require_POST
@login_required
def save_draft(request, slug):
    problem = current_problem(slug, required=False)
    return _save_draft(request, slug, problem)


@never_cache
@require_http_methods(["GET", "POST"])
def guest_draft(request, slug):
    """Let the original guest tab confirm the account after login in another tab."""
    if not request.user.is_authenticated:
        return HttpResponse(status=401)
    problem = current_problem(slug)
    if request.method == "GET" and request.headers.get("Accept") != "application/json":
        return render(request, "editor_signed_in.html", {"slug": slug})
    # The guest has never seen a saved draft. Bind the confirmation to this
    # account and version even on the first write, when no draft row exists.
    initial = draft_revision(request.user, problem.current, None)
    if request.method == "GET":
        return JsonResponse(
            {
                "username": request.user.get_username(),
                "version_id": problem.current_id,
                "draft_revision": initial,
                "csrf_token": get_token(request),
            }
        )
    if request.POST.get("version") != str(problem.current_id):
        return HttpResponse(status=409)
    if (
        request.headers.get("Accept") != "application/json"
        or "source" not in request.POST
        or not constant_time_compare(request.POST.get("draft_revision", ""), initial)
    ):
        return HttpResponse(status=403)
    return _save_draft(request, slug, problem)


def _save_draft(request, slug, problem):
    source = editor_source(request.POST)
    if problem is None or request.POST.get("version") != str(problem.current_id):
        return editor_error(
            request, problem, source, gettext("题目已更新，请刷新页面。旧版本草稿仍保留。"), 409
        )
    if len(source) > 20000:
        return editor_error(request, problem, source, gettext("代码不能超过 20000 字符。"))
    if not consume("draft", str(request.user.pk), 60, 60):
        return editor_error(request, problem, source, gettext("保存过于频繁，请稍后重试。"), 429)
    expected = request.POST.get("replace_draft", request.POST.get("draft_revision"))
    try:
        with transaction.atomic():
            revision = write_draft(request.user, problem.current, source, expected)
    except DraftConflict as conflict:
        return draft_conflict_response(request, problem, source, conflict)
    if request.headers.get("Accept") == "application/json":
        data = {"saved": True}
        if expected is not None:
            data["draft_revision"] = revision
        return JsonResponse(data)
    messages.success(request, gettext("草稿已私密保存。"))
    return redirect("problem", slug=slug)


@require_GET
@login_required
def resume_draft(request, draft_id):
    draft = get_object_or_404(
        Draft.objects.select_related("version__problem__current").defer("source"),
        pk=draft_id,
        user=request.user,
    )
    problem = draft.version.problem
    if not problem.published or problem.current_id != draft.version_id:
        return redirect("draft_detail", draft_id=draft.pk)
    return render_problem(request, problem)


@require_GET
@login_required
def draft_detail(request, draft_id):
    draft = get_object_or_404(
        Draft.objects.select_related("version__problem"), id=draft_id, user=request.user
    )
    problem = draft.version.problem
    return render(
        request,
        "draft.html",
        {
            "draft": draft,
            "problem": public_problem(draft.version),
            "current_available": problem.published and problem.current_id is not None,
            "is_current": problem.current_id == draft.version_id,
        },
    )


@require_POST
@login_required
def submit(request, slug):
    problem = current_problem(slug, required=False)
    source = editor_source(request.POST)
    form = SourceForm({"source": source, "mode": request.POST.get("mode")})
    if len(request.POST.getlist("mode")) != 1:
        return editor_error(request, problem, source, gettext("请选择一种评测方式。"))
    if not form.is_valid():
        return editor_error(
            request, problem, source, gettext("请提供不超过 20000 字符的源代码及有效的提交方式。")
        )
    try:
        key = submission_key(request.POST)
    except ValueError:
        return editor_error(
            request, problem, source, gettext("提交标识无效，请保留代码并重新打开题目。")
        )
    if not consume("submit", str(request.user.pk), 12, 60):
        return editor_error(request, problem, source, gettext("提交过于频繁，请稍后再试。"), 429)
    custom = form.cleaned_data["mode"] == "custom"
    if custom and (key is None or len(request.POST.getlist("custom_case")) != 1):
        return editor_error(request, problem, source, gettext("请从当前题目页发起一次自测。"))
    expected = request.POST.get("draft_revision")
    source = form.cleaned_data["source"]
    try:
        job, revision, created = submit_editor(
            request.user,
            slug,
            problem,
            request.POST.get("version"),
            source,
            form.cleaned_data["mode"],
            expected,
            key,
            custom_case=submitted_case(request.POST) if custom else None,
        )
    except DraftConflict as conflict:
        return draft_conflict_response(request, problem, source, conflict)
    except RequestMismatch:
        message = gettext("上次请求已收到，但内容或操作不同。请先核对提交历史，确认后再提交。")
        if request.get_preferred_type(["application/json", "text/html"]) == "text/html":
            if problem is None or request.POST.get("version") != str(problem.current_id):
                return editor_error(request, problem, source, message, 409)
            return render_problem(
                request,
                problem,
                submitted_source=source,
                source_error=message,
                http_status=409,
                new_request=True,
            )
        return JsonResponse(
            {"error": message, "next_submission_key": str(uuid.uuid4())}, status=409
        )
    except AdmissionError as exc:
        return editor_error(request, problem, source, str(exc), exc.status)
    if request.headers.get("Accept") == "application/json":
        from django.urls import reverse

        data = {"id": str(job.id), "url": reverse("submission", args=[job.id])}
        if key is not None:
            data["next_submission_key"] = str(uuid.uuid4())
            if job.mode in {Submission.Mode.RUN, Submission.Mode.CUSTOM}:
                data["run_feedback_url"] = reverse("run_feedback", args=[job.id])
            if problem and job.version_id == problem.current_id:
                data["editor_budget"] = editor_budget(request.user, problem.current)
        if expected is not None:
            data["draft_revision"] = revision
        return JsonResponse(data, status=202 if created else 200)
    return redirect("submission", job_id=job.id)


@require_GET
@login_required
def submission_detail(request, job_id):
    job = get_object_or_404(
        Submission.objects.select_related("version__problem"), id=job_id, user=request.user
    )
    result = safe_result(job)
    problem = public_problem(job.version)
    parent = job.version.problem
    current_available = parent.published and parent.current_id is not None
    try:
        metrics = result_metrics(job)
    except SharingError:
        metrics = None
    gpu_score = metrics if job.version.data.get("evaluator") == CUDA_EVALUATOR else None
    return render(
        request,
        "submission.html",
        {
            "job": job,
            "result": result,
            "problem": problem,
            "verdict_label": LABELS.get(job.verdict, ""),
            "pending": job.status != "finished",
            "timing": submission_timing(job),
            "evaluation_image": result_environment_label(
                job.environment, job.evaluation_fingerprint
            ),
            "public_cases": result_cases(job, result, problem),
            "reservation": reservation_data(job),
            "shareable": metrics is not None and current_available,
            "gpu_score": gpu_score,
            "batches": batch_times(job) if gpu_score else None,
            "current_available": current_available,
            "is_current": current_available and parent.current_id == job.version_id,
            "tracked_paths": tracked_paths(request.user, after=job) if current_available else [],
            "learner_projects": learner_projects(request.user, after=job),
            "active_plan": plan_progress.active_for(request.user, after=job),
        },
    )


@require_GET
@login_required
def submission_status(request, job_id):
    job = get_object_or_404(Submission, id=job_id, user=request.user)
    return JsonResponse(
        {
            "status": job.status,
            "status_label": job.get_status_display(),
            "verdict": job.verdict,
            "label": LABELS.get(job.verdict, ""),
        }
    )


@require_GET
@never_cache
def run_feedback(request, job_id):
    """An owner-only update for a public Run or private test on its original version."""
    if not request.user.is_authenticated:
        return JsonResponse({}, status=401)
    job = get_object_or_404(
        Submission.objects.defer("source"),
        id=job_id,
        user=request.user,
        mode__in=[Submission.Mode.RUN, Submission.Mode.CUSTOM],
    )
    data = {
        "id": str(job.pk),
        "version_id": job.version_id,
        "status": job.status,
        "label": job.get_status_display(),
    }
    if job.status == Submission.Status.FINISHED:
        result = safe_result(job)
        problem = public_problem(job.version)
        data.update(
            label=result_label(job) or job.get_status_display(),
            accepted=job.verdict == "accepted",
            details=render_to_string(
                "run_feedback.html",
                {
                    "result": result,
                    "problem": problem,
                    "public_cases": result_cases(job, result, problem),
                    "self_test": job.mode == Submission.Mode.CUSTOM,
                },
            ),
        )
    return JsonResponse(data)


@require_GET
@login_required
def dashboard(request):
    jobs = (
        Submission.objects.filter(user=request.user)
        .select_related("version")
        .defer("source", "custom_case")
    )
    cards = problem_cards(request.user)
    unfinished = attach_current_drafts(request.user, cards)
    latest = unfinished[0] if unfinished else None
    last_job = None
    if latest:
        last_job = (
            jobs.filter(version_id=latest["version_id"])
            .order_by("-created_at", "-pk")
            .values("pk", "mode")
            .first()
        )
    drafts = Paginator(
        Draft.objects.filter(user=request.user)
        .select_related("version")
        .defer("source")
        .order_by("-updated_at", "-pk"),
        20,
    ).get_page(request.GET.get("draft_page"))
    versions = [draft.version for draft in drafts]
    titles = dict(localized_problem_cards(versions))
    for draft in drafts:
        draft.card = titles[draft.version]
    return render(
        request,
        "dashboard.html",
        {
            "page": Paginator(jobs, 20).get_page(request.GET.get("page")),
            "completed": sum(p["state"] == "completed" for p in cards),
            "tracked_paths": tracked_paths(request.user, cards=cards),
            "learner_projects": learner_projects(request.user)[:3],
            "active_plan": plan_progress.active_for(request.user),
            "drafts": drafts,
            "latest_draft": latest,
            "unfinished_count": len(unfinished),
            "latest_draft_job": last_job,
        },
    )


@require_http_methods(["GET", "POST"])
def register(request):
    if not settings.REGISTRATION_OPEN:
        return render(
            request,
            "message.html",
            {
                "title": gettext("注册暂未开放"),
                "body": gettext("本站暂不接受新账号。公开知识和题目仍可浏览。"),
            },
            status=403,
        )
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        code = secrets.token_urlsafe(32)
        with transaction.atomic():
            user = form.save()
            AccountProfile.objects.create(user=user, recovery_hash=make_password(code))
        login(request, user)
        return render(
            request,
            "recovery_code.html",
            {"code": code, "from_editor": request.GET.get("from") == "editor"},
        )
    return render(
        request,
        "account_form.html",
        {
            "form": form,
            "title": gettext("创建学习账号"),
            "button": gettext("注册"),
            "intro": gettext("只需要用户名与密码。代码和学习记录默认仅你可见。"),
        },
    )


@require_http_methods(["GET", "POST"])
def recover(request):
    form = RecoveryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            profile = (
                AccountProfile.objects.select_for_update()
                .select_related("user")
                .filter(user__username=form.cleaned_data["username"])
                .first()
            )
            valid = (
                check_password(form.cleaned_data["recovery_code"], profile.recovery_hash)
                if profile
                else check_password(
                    form.cleaned_data["recovery_code"], make_password("unavailable")
                )
            )
            if profile and valid and profile.user.is_active:
                user = profile.user
                user.set_password(form.cleaned_data["password"])
                user.save(update_fields=["password"])
                from django.utils import timezone

                AccessToken.objects.filter(user=user, revoked_at=None).update(
                    revoked_at=timezone.now()
                )
                code = secrets.token_urlsafe(32)
                profile.recovery_hash = make_password(code)
                profile.save(update_fields=["recovery_hash"])
                login(request, user)
                return render(request, "recovery_code.html", {"code": code})
        form.add_error(None, gettext("用户名或恢复码无效。"))
    return render(
        request,
        "account_form.html",
        {
            "form": form,
            "title": gettext("恢复账号"),
            "button": gettext("重置密码"),
            "intro": gettext("使用注册时保存的恢复码。成功后旧码作废，原登录会话失效。"),
        },
    )


@require_http_methods(["GET", "POST"])
@login_required
def account(request):
    profile, _ = AccountProfile.objects.get_or_create(
        user=request.user, defaults={"recovery_hash": make_password(None)}
    )
    form = ProfileForm(request.POST or None, initial={"display_name": profile.display_name})
    if request.method == "POST" and form.is_valid():
        profile.display_name = form.cleaned_data["display_name"]
        profile.save(update_fields=["display_name"])
        messages.success(request, gettext("个人资料已保存。"))
        return redirect("account")
    return render(request, "account.html", {"form": form})


@require_POST
@login_required
def rotate_recovery(request):
    if not request.user.check_password(request.POST.get("password", "")):
        return HttpResponse(gettext("密码不正确。"), status=400)
    code = secrets.token_urlsafe(32)
    AccountProfile.objects.update_or_create(
        user=request.user, defaults={"recovery_hash": make_password(code)}
    )
    return render(request, "recovery_code.html", {"code": code})


@require_POST
@login_required
def export_account(request):
    jobs = Submission.objects.filter(user=request.user).select_related("version")
    profile = AccountProfile.objects.filter(user=request.user).first()
    data = {
        "cpu_budget": usage(request.user),
        "gpu_budget": usage(request.user, policy=GPU_BUDGET_POLICY),
        "username": request.user.username,
        "display_name": profile.display_name if profile else "",
        "submissions": [
            {
                "id": str(j.id),
                "problem": j.version.problem_id,
                "revision": j.version.revision,
                "problem_digest": j.version.digest,
                "source": j.source,
                "mode": j.mode,
                **({"custom_case": j.custom_case} if j.mode == Submission.Mode.CUSTOM else {}),
                "status": j.status,
                "verdict": j.verdict,
                "result": safe_result(j),
                "resource_reservation": reservation_data(j),
                "evaluation_image": result_environment_label(
                    j.environment, j.evaluation_fingerprint
                ),
                "evaluation_fingerprint": j.evaluation_fingerprint,
                "created_at": j.created_at.isoformat(),
            }
            for j in jobs
        ],
        "drafts": list(
            Draft.objects.filter(user=request.user).values(
                "version__problem_id", "version__revision", "source"
            )
        ),
        "paths": list(
            Enrollment.objects.filter(user=request.user).values_list("path_id", flat=True)
        ),
        "learning": export_learning(request.user),
        "community": export_community(request.user),
        "practice_api": export_practice_api(request.user),
        "showcase": export_showcase(request.user),
        "organizations": export_organizations(request.user),
        "coaching": export_coaching(request.user),
    }
    response = HttpResponse(
        json.dumps(data, ensure_ascii=False, indent=2), content_type="application/json"
    )
    response["Content-Disposition"] = 'attachment; filename="praximesh-data.json"'
    return response


@require_POST
@login_required
def delete_account(request):
    if (
        not request.user.check_password(request.POST.get("password", ""))
        or request.POST.get("confirm") != "DELETE"
    ):
        return HttpResponse(gettext("请输入当前密码，并输入 DELETE 确认删除。"), status=400)
    user = request.user
    logout(request)
    user.delete()
    return render(
        request,
        "message.html",
        {
            "title": gettext("账号已删除"),
            "body": gettext(
                "账号、草稿、提交、学习记录及你发布的社区内容已从当前数据库删除。"
                "审核事件只保留不含正文的操作记录，操作者关联已清除。备份按站点保留周期清除。"
            )
            + gettext(
                "组织拥有的课程与题库版本继续保留，作者、审核者和操作者关联会清除；你的成员关系、收到的邀请与课程加入记录会删除。"
            ),
        },
    )


@require_GET
def health(request):
    from django.db import connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse(
        {
            "status": "ok",
            "evaluation": "available" if available() else "unavailable",
            "gpu_evaluation": "available" if gpu_available() else "unavailable",
        }
    )
