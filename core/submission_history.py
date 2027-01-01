"""Owner-only practice history, code changes and verified CUDA timings."""

from datetime import UTC, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models.fields.json import KT
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext
from django.views.decorators.http import require_GET

from core.models import Problem, Submission
from core.source_diff import compare_sources
from judge.gpu_contract import EVALUATOR
from localization.presentation import (
    VERDICTS,
    localized_problem,
    localized_problem_cards,
    verdict_label,
)
from showcase.services import SharingError, batch_milliseconds, result_metrics


def dashboard_history(user, query):
    """Filter the owner's activity log, independently of verified learning progress."""
    mode = query.get("mode", "")
    outcome = query.get("outcome", "")
    month = query.get("month", "")
    statuses = dict(Submission.Status.choices)
    outcomes = {
        **statuses,
        **VERDICTS,
        "internal_error": gettext("平台故障"),
    }
    if (mode and mode not in Submission.Mode.values) or (outcome and outcome not in outcomes):
        raise Http404

    jobs = Submission.objects.filter(user=user)
    months = {
        stamp.date().isoformat()[:7]: stamp
        for stamp in jobs.datetimes("created_at", "month", order="DESC", tzinfo=UTC)
    }
    if month:
        if month not in months:
            raise Http404
        start = months[month]
        jobs = jobs.filter(created_at__gte=start)
        if (start.year, start.month) < (9999, 12):
            jobs = jobs.filter(created_at__lt=(start + timedelta(days=32)).replace(day=1))
    if mode:
        jobs = jobs.filter(mode=mode)
    if outcome in statuses:
        jobs = jobs.filter(status=outcome)
    elif outcome:
        jobs = jobs.filter(status=Submission.Status.FINISHED, verdict=outcome)

    # Only the stored label distinguishes queue timeouts from other service errors.
    jobs = (
        jobs.select_related("version")
        .only(
            "mode",
            "status",
            "verdict",
            "created_at",
            "version__problem_id",
            "version__data",
            "version__digest",
            "version__revision",
        )
        .annotate(saved_label=KT("result__label"))
        .order_by("-created_at", "-pk")
    )
    page = Paginator(jobs, 20).get_page(query.get("page"))
    titles = dict(localized_problem_cards(dict.fromkeys(job.version for job in page)))
    for job in page:
        job.card = titles[job.version]
        job.outcome = (
            verdict_label(job.verdict, job.saved_label)
            if job.status == Submission.Status.FINISHED
            else job.get_status_display()
        )
    selected = {"mode": mode, "outcome": outcome, "month": month}
    return {
        "page": page,
        "history": {
            **selected,
            "modes": Submission.Mode.choices,
            "outcomes": outcomes,
            "months": list(months),
            "query": urlencode({key: value for key, value in selected.items() if value}),
        },
    }


def submission_timing(job):
    """Server-side intervals for the owner's result page, independent of scoring."""
    if job.status != Submission.Status.FINISHED:
        return None
    created, claimed, finished = job.created_at, job.started_at, job.finished_at
    if None in (created, claimed, finished) or not created <= claimed <= finished:
        return None
    if job.execution_started_at and not claimed <= job.execution_started_at <= finished:
        return None
    # Round both timestamps relative to enqueue so the displayed parts add up.
    millisecond = timedelta(milliseconds=1)
    queue = round((claimed - created) / millisecond)
    total = round((finished - created) / millisecond)
    return {
        "queue": f"{queue / 1000:.3f}",
        "processing": f"{(total - queue) / 1000:.3f}",
        "total": f"{total / 1000:.3f}",
    }


def batch_times(*jobs):
    """For verified owner views only. Keep samples out of shared result metrics."""
    rows = []
    limit = Decimal("0.001")  # Meters need a positive maximum even if every value rounds to zero.
    samples = (job.result["performance"]["samples_ms"] for job in jobs)
    for batch in zip(*samples, strict=True):
        values = [batch_milliseconds(value) for value in batch]
        limit = max(limit, *values)
        rows.append([format(value, ".3f") for value in values])
    return {"rows": rows, "limit": format(limit, ".3f")}


def gpu_timing(job):
    if job.version.data.get("evaluator") != EVALUATOR or job.verdict != "accepted":
        return None
    try:
        return result_metrics(job)
    except SharingError:
        return None


def same_conditions(first, second):
    return (
        first.version_id == second.version_id
        and first.evaluation_fingerprint == second.evaluation_fingerprint
        and first.environment == second.environment
    )


def comparison_error(request, problem_id, message):
    return render(
        request, "submission_compare.html", {"problem_id": problem_id, "error": message}, status=400
    )


@require_GET
@login_required
def problem_history(request, slug):
    problem = get_object_or_404(Problem.objects.select_related("current"), pk=slug)
    jobs = (
        Submission.objects.filter(user=request.user, version__problem=problem)
        .select_related("version")
        .defer("source", "custom_case")
        .order_by("-created_at", "-pk")
    )
    current_available = problem.published and problem.current_id is not None
    baseline = None
    code_from = None
    timing = None
    if "code_from" in request.GET:
        if "baseline" in request.GET:
            raise Http404
        try:
            identifier = UUID(request.GET["code_from"])
        except ValueError:
            raise Http404 from None
        code_from = get_object_or_404(jobs, pk=identifier)
        title_version = code_from.version
        jobs = jobs.filter(version_id=code_from.version_id).exclude(pk=code_from.pk)
    elif "baseline" in request.GET:
        try:
            identifier = UUID(request.GET["baseline"])
        except ValueError:
            raise Http404 from None
        baseline = get_object_or_404(jobs, pk=identifier)
        timing = gpu_timing(baseline)
        if timing is None:
            return comparison_error(
                request, slug, gettext("请选择有完整计时的正确 CUDA 正式提交作为基准。")
            )
        title_version = baseline.version
        jobs = jobs.filter(
            version_id=baseline.version_id,
            evaluation_fingerprint=baseline.evaluation_fingerprint,
            status=Submission.Status.FINISHED,
            mode=Submission.Mode.SUBMIT,
            verdict="accepted",
        ).exclude(pk=baseline.pk)
    elif current_available:
        title_version = problem.current
    else:
        latest = jobs.first()
        if latest is None:
            raise Http404
        title_version = latest.version

    page = Paginator(jobs, 20).get_page(request.GET.get("page"))
    rows = []
    for job in page:
        score = None if code_from else gpu_timing(job)
        rows.append(
            {
                "job": job,
                "timing": score,
                "comparable": baseline is not None
                and score is not None
                and same_conditions(baseline, job),
            }
        )
    return render(
        request,
        "submission_history.html",
        {
            "problem": localized_problem(title_version, summary_only=True),
            "current_available": current_available,
            "page": page,
            "rows": rows,
            "baseline": baseline,
            "baseline_timing": timing,
            "code_from": code_from,
        },
    )


@require_GET
@login_required
def source_diff(request, job_id, other_id):
    if job_id == other_id:
        raise Http404
    jobs = Submission.objects.filter(user=request.user).select_related("version__problem")
    first = get_object_or_404(jobs, pk=job_id)
    second = get_object_or_404(jobs, pk=other_id, version_id=first.version_id)
    problem = first.version.problem
    whitespace = request.GET.get("whitespace") == "1"
    return render(
        request,
        "source_diff.html",
        {
            "first": first,
            "second": second,
            "problem": localized_problem(first.version, summary_only=True),
            "is_current": problem.published and problem.current_id == first.version_id,
            "diff": compare_sources(first.source, second.source, whitespace=whitespace),
            "whitespace": whitespace,
        },
    )


@require_GET
@login_required
def compare_submissions(request, job_id, other_id):
    jobs = Submission.objects.filter(user=request.user).select_related("version")
    first = get_object_or_404(jobs, pk=job_id)
    second = get_object_or_404(jobs, pk=other_id)
    problem_id = first.version.problem_id
    if first.pk == second.pk:
        return comparison_error(request, problem_id, gettext("请选择两次不同的提交。"))
    first_score, second_score = gpu_timing(first), gpu_timing(second)
    if first_score is None or second_score is None or not same_conditions(first, second):
        return comparison_error(
            request,
            problem_id,
            gettext(
                "两次提交须在同一题目版本及评测环境下正确通过正式评测，并具有完整的 CUDA 计时。"
            ),
        )
    difference = second_score["score_us"] - first_score["score_us"]
    return render(
        request,
        "submission_compare.html",
        {
            "problem_id": problem_id,
            "problem": localized_problem(first.version, summary_only=True),
            "baseline": first,
            "candidate": second,
            "baseline_timing": first_score,
            "candidate_timing": second_score,
            "same_source": first.source == second.source,
            "batches": batch_times(first, second),
            "difference": difference,
            "difference_ms": format(Decimal(abs(difference)).scaleb(-3), ".3f"),
        },
    )
