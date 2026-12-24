"""Keep a stale editor from replacing a different private draft."""

import json

from django.utils.crypto import constant_time_compare, salted_hmac

from core.models import Draft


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
