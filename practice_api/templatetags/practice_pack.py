"""Bind a download to the public exercise versions on this page."""

from django import template

from practice_api.packs import selection_signer

register = template.Library()


@register.simple_tag(takes_context=True)
def practice_selection(context, page):
    versions = {str(card["version_id"]): [card["id"], card["source_digest"]] for card in page}
    return selection_signer(context["request"]).sign_object(versions)
