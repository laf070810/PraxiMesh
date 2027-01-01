from datetime import UTC, date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.content import digest
from core.limits import consume
from core.models import KnowledgeNode, Problem
from learning.activity import month_activity, month_of
from learning.evidence import build_evidence, subject_evidence
from learning.forms import NoteForm
from learning.models import Bookmark, Note, TutorialReading
from learning.notebook import notebook
from localization.presentation import localized_problem_cards


def limit_writes(view):
    @wraps(view)
    def limited(request, *args, **kwargs):
        if request.method == "POST" and not consume("learning-write", str(request.user.pk), 60, 60):
            response = HttpResponse(gettext("保存操作过于频繁，请一分钟后重试。"), status=429)
            response["Retry-After"] = "60"
            return response
        return view(request, *args, **kwargs)

    return limited


@require_GET
@login_required
def index(request):
    evidence = build_evidence(request.user)
    evidence["recommendations"] = Paginator(evidence["recommendations"], 10).get_page(
        request.GET.get("page")
    )
    return render(request, "learning/index.html", evidence)


@require_GET
@login_required
@never_cache
def activity(request):
    now = timezone.now()
    today = now.astimezone(UTC).date()
    query = request.GET
    if query.get("show", "") not in ("", "corrected"):
        raise Http404
    corrected = query.get("show") == "corrected"
    if "day" in query and ("month" in query or corrected):
        raise Http404
    selected = None
    try:
        if "day" in query:
            selected = anchor = date.fromisoformat(query["day"])
            if selected.isoformat() != query["day"]:
                raise Http404
        else:
            month = query.get("month", month_of(today))
            anchor = date.fromisoformat(month + "-01")
            if month_of(anchor) != month:
                raise Http404
    except ValueError as exc:
        raise Http404 from exc
    if anchor > today:
        raise Http404

    return render(
        request,
        "learning/activity.html",
        month_activity(
            request.user,
            anchor=anchor,
            selected=selected,
            corrected=corrected,
            page=query.get("page"),
            now=now,
        ),
    )


@require_GET
@login_required
def progress(request, slug):
    evidence = subject_evidence(request.user, slug)
    if evidence is None:
        raise Http404
    cards = evidence.pop("cards")
    summary = evidence["summary"]
    filters = {
        "": (gettext("全部"), summary["problems"]),
        "new": (gettext("未尝试"), summary["problems"] - summary["attempted"]),
        "attempted": (gettext("尝试中"), summary["attempted"] - summary["completed"]),
        "completed": (gettext("已通过"), summary["completed"]),
    }
    state = request.GET.get("state", "")
    if state not in filters:
        raise Http404
    if state:
        cards = [card for card in cards if card["state"] == state]
    # Stable exercise ID order breaks ties and keeps untouched exercises together.
    cards.sort(key=lambda c: (c["last_result_at"] is not None, c["last_result_at"]), reverse=True)
    return render(
        request,
        "learning/progress.html",
        {
            **evidence,
            "progress_state": state,
            "filters": filters,
            "page": Paginator(cards, 10).get_page(request.GET.get("page")),
        },
    )


@require_GET
@login_required
def bookmarks(request):
    page = Paginator(
        Bookmark.objects.filter(user=request.user).select_related("problem__current"), 20
    ).get_page(request.GET.get("page"))
    versions = [item.problem.current for item in page if item.problem.current_id]
    cards = {version.pk: card for version, card in localized_problem_cards(versions)}
    for item in page:
        item.card = cards.get(item.problem.current_id)
    return render(request, "learning/bookmarks.html", {"page": page})


@require_GET
@login_required
@never_cache
def achievements(request):
    from learning.achievements import achievements as build_achievements

    return render(
        request, "learning/achievements.html", {"achievements": build_achievements(request.user)}
    )


@require_POST
@login_required
@limit_writes
def bookmark(request, slug):
    inline = request.POST.get("inline") == "1"
    catalog = request.POST.get("from_practice") == "1"
    owner = request.POST.get("owner")
    # Older native forms send just the action. New forms also bind the account
    # that originally opened this page, including after a login in another tab.
    if (inline or catalog or owner is not None) and owner != str(request.user.pk):
        return HttpResponse(gettext("登录账号已更换，请重新打开题目。"), status=409)
    action = request.POST.get("action")
    if action == "save":
        problem = get_object_or_404(Problem, pk=slug, published=True, current__isnull=False)
        Bookmark.objects.get_or_create(user=request.user, problem=problem)
        confirmation = gettext("题目已加入私有收藏。")
    elif action == "remove":
        Bookmark.objects.filter(user=request.user, problem_id=slug).delete()
        confirmation = gettext("已取消收藏。")
    else:
        return HttpResponse(gettext("请选择收藏或取消收藏。"), status=400)
    if inline:
        return JsonResponse({"problem": slug, "bookmarked": action == "save"})
    messages.success(request, confirmation)
    if catalog:
        return redirect(reverse("practice", query=request.GET, fragment="practice-results"))
    return redirect("learning:bookmarks")


@require_http_methods(["GET", "POST"])
@login_required
@never_cache
@sensitive_post_parameters("q")
def notes(request, problem=None, node=None):
    # Search terms may contain private text. Never put them in the URL or session.
    if request.method == "POST" and not consume("note-search", str(request.user.pk), 60, 60):
        response = HttpResponse(gettext("搜索过于频繁，请一分钟后重试。"), status=429)
        response["Retry-After"] = "60"
        return response
    query = request.POST.get("q", "")
    if len(query) > 120 or "\x00" in query:
        return HttpResponse(gettext("请输入不超过 120 个字符的搜索词。"), status=400)
    context = notebook(
        request.user,
        problem=problem,
        node=node,
        query=query.strip(),
        kind=request.POST.get("kind", ""),
        number=(request.POST if request.method == "POST" else request.GET).get("page"),
    )
    return render(request, "learning/notes.html", context)


@require_http_methods(["GET", "POST"])
@login_required
@limit_writes
def note_create(request):
    form = NoteForm(
        request.POST if request.method == "POST" else None,
        initial={"version": request.GET.get("version"), "node": request.GET.get("node")},
    )
    if request.method == "POST" and form.is_valid():
        note = form.save(commit=False)
        note.user = request.user
        note.save()
        return redirect("learning:note_detail", pk=note.pk)
    return render(
        request,
        "learning/note_form.html",
        {"form": form, "editing": False},
        status=400 if request.method == "POST" else 200,
    )


@require_GET
@login_required
def note_detail(request, pk):
    note = get_object_or_404(
        Note.objects.select_related("version__problem", "node"), pk=pk, user=request.user
    )
    return render(request, "learning/note.html", {"note": note})


@require_http_methods(["GET", "POST"])
@login_required
@limit_writes
def note_edit(request, pk):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    form = NoteForm(request.POST if request.method == "POST" else None, instance=note)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("learning:note_detail", pk=note.pk)
    return render(
        request,
        "learning/note_form.html",
        {"form": form, "editing": True, "note": note},
        status=400 if request.method == "POST" else 200,
    )


@require_POST
@login_required
@limit_writes
def note_delete(request, pk):
    get_object_or_404(Note, pk=pk, user=request.user).delete()
    messages.success(request, gettext("笔记已删除。"))
    return redirect("learning:notes")


@require_GET
@login_required
def reading(request):
    declarations = {
        item.tutorial_id: item for item in TutorialReading.objects.filter(user=request.user)
    }
    tutorials = KnowledgeNode.objects.filter(
        Q(kind="tutorial", published=True) | Q(pk__in=declarations)
    )
    page = Paginator(tutorials, 20).get_page(request.GET.get("page"))
    rows = []
    for tutorial in page:
        declaration = declarations.get(tutorial.pk)
        rows.append(
            {
                "tutorial": tutorial,
                "reading": declaration,
                "changed": bool(
                    declaration and declaration.content_digest != digest(tutorial.data)
                ),
            }
        )
    return render(request, "learning/reading.html", {"page": page, "rows": rows})


@require_POST
@login_required
@limit_writes
def reading_mark(request, slug):
    action = request.POST.get("action")
    if action == "complete":
        tutorial = get_object_or_404(KnowledgeNode, pk=slug, kind="tutorial", published=True)
        TutorialReading.objects.update_or_create(
            user=request.user,
            tutorial=tutorial,
            defaults={"completed_at": timezone.now(), "content_digest": digest(tutorial.data)},
        )
        messages.success(request, gettext("已记录你自述的阅读完成状态。"))
    elif action == "reset":
        TutorialReading.objects.filter(user=request.user, tutorial_id=slug).delete()
        messages.success(request, gettext("已取消阅读标记。"))
    else:
        return HttpResponse(gettext("请选择阅读完成或取消标记。"), status=400)
    return redirect("learning:reading")
