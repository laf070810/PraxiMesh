"""Keep a stale editor from replacing a different private draft."""

import json

from django.db.models import F
from django.utils.crypto import constant_time_compare, salted_hmac

from core.models import Draft


def attach_current_drafts(user, cards):
    """Mark saved exercises and return unfinished ones in last-saved order."""
    if not user.is_authenticated:
        return []
    by_version = {card["version_id"]: card for card in cards}
    drafts = (
        Draft.objects.filter(
            user=user,
            version__problem__published=True,
            version_id=F("version__problem__current_id"),
        )
        .order_by("-updated_at", "-pk")
        .values("id", "version_id", "updated_at")
    )
    unfinished = []
    for draft in drafts.iterator():
        card = by_version.get(draft["version_id"])
        if card is not None:
            card["saved_draft"] = draft
            if card["state"] != "completed":
                unfinished.append(card)
    return unfinished


def draft_revision(user, version, source):
    # None means no draft. An empty string is a deliberately saved blank file.
    snapshot = json.dumps([user.pk, version.pk, source])
    return salted_hmac("praximesh.editor.draft", snapshot, algorithm="sha256").hexdigest()


class DraftConflict(Exception):
    def __init__(self, source, revision):
        super().__init__("The saved draft has changed.")
        self.source = source
        self.revision = revision


def write_draft(user, version, source, expected):
    """Run inside the caller's transaction, including admission for Run and Submit."""
    # The unique (user, version) constraint also covers two simultaneous first saves.
    draft, created = Draft.objects.select_for_update().get_or_create(
        user=user, version=version, defaults={"source": source}
    )
    if not created:
        if expected is not None and draft.source != source:
            current = draft_revision(user, version, draft.source)
            if not constant_time_compare(expected, current):
                raise DraftConflict(draft.source, current)
        draft.source = source
        draft.save(update_fields=["source", "updated_at"])
    return draft_revision(user, version, source)
