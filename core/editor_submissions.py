"""One queue reservation and draft update per confirmed editor action."""

import uuid
from contextlib import suppress

from django.db import transaction
from django.utils.translation import gettext

from core.drafts import draft_revision, write_draft
from core.queue import AdmissionError, enqueue, lock_queue
from core.resources import BUDGET_POLICY, GPU_BUDGET_POLICY, GPU_EVALUATOR, reservation_units, usage
from practice_api.models import SubmissionRequest
from practice_api.services import previous_submission, request_digest


def submission_key(fields):
    values = fields.getlist("submission_key")
    if not values:
        return None  # Forms opened before the upgrade.
    if len(values) != 1 or len(values[0]) != 36:
        raise ValueError
    key = uuid.UUID(values[0])
    if str(key) != values[0] or key.version != 4:
        raise ValueError
    return key


def form_key(fields):
    # A native error page (including a rate limit) can be a retry of an
    # already received POST. Keep a valid key until acknowledgement.
    with suppress(ValueError):
        if key := submission_key(fields):
            return key
    return uuid.uuid4()


def editor_budget(user, version):
    """Use the same quota snapshot for the editor and an in-page acknowledgement."""
    gpu = version.data["evaluator"] == GPU_EVALUATOR
    values = usage(user, policy=GPU_BUDGET_POLICY if gpu else BUDGET_POLICY)
    values.update(
        run=reservation_units(version, "run"), submit=reservation_units(version, "submit")
    )
    if gpu:
        summary = gettext("GPU 整卡时段 · %(remaining)s / %(limit)s 秒")
        details = gettext(
            "%(day)s UTC 日 GPU 整卡时段：剩余 %(remaining)s / %(limit)s 秒。本题运行样例预约 %(run)s 秒，正式提交预约 %(submit)s 秒。"
        )
    else:
        summary = gettext("CPU 练习额度 · %(remaining)s / %(limit)s")
        details = gettext(
            "%(day)s UTC 日 CPU 练习额度：剩余 %(remaining)s / %(limit)s 单位。本题运行样例预约 %(run)s，正式提交预约 %(submit)s。"
        )
    return {"gpu": gpu, "summary": summary % values, "details": details % values}


@transaction.atomic
def submit_editor(
    user, slug, problem, version_id, source, mode, expected, key, *, custom_case=None
):
    if key is not None:
        digest = request_digest(
            slug, version_id, source, mode, editor=True, custom_case=custom_case
        )
        lock_queue()
        previous = previous_submission(user, key, digest)
        if previous:
            # Only acknowledge the copy the editor actually sent. A different
            # draft may have been saved since the original response was lost.
            return previous, draft_revision(user, previous.version, source), False
    if problem is None or version_id != str(problem.current_id):
        raise AdmissionError(gettext("题目版本已更新，请刷新后重试。"), 409)
    # An admission error leaves the draft alone. A conflict rolls back the
    # reservation and job before a worker can see either.
    job = enqueue(user, problem.current, source, mode, custom_case=custom_case)
    revision = write_draft(user, problem.current, source, expected)
    if key is not None:
        SubmissionRequest.objects.create(user=user, key=key, request_digest=digest, submission=job)
    return job, revision, True
