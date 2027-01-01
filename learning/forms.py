from django import forms
from django.db.models import F, Q
from django.forms.models import ModelChoiceIterator, ModelChoiceIteratorValue
from django.utils.translation import gettext_lazy as _

from core.models import KnowledgeNode, ProblemVersion
from learning.models import Note
from localization.presentation import localized_graph, localized_problem_cards


class NoteTargets(ModelChoiceIterator):
    """Translate the allowed choices together, keeping normal model validation."""

    def __iter__(self):
        if self.field.empty_label is not None:
            yield "", self.field.empty_label
        objects = list(self.queryset)
        versions = self.queryset.model is ProblemVersion
        if versions:
            items = localized_problem_cards(objects)
        else:
            graph = localized_graph(objects)
            items = ((obj, graph[obj.pk]) for obj in objects)
        for obj, data in items:
            label = data["title"]
            if versions:
                label += f" · v{obj.revision}"
            if data["translation_fallback"]:
                label += " · " + str(_("中文原文"))
            yield ModelChoiceIteratorValue(self.field.prepare_value(obj), obj), label


class TargetChoiceField(forms.ModelChoiceField):
    iterator = NoteTargets


class NoteForm(forms.ModelForm):
    version = TargetChoiceField(
        label=_("关联题目版本"), queryset=ProblemVersion.objects.none(), required=False
    )
    node = TargetChoiceField(
        label=_("关联知识节点"), queryset=KnowledgeNode.objects.none(), required=False
    )

    class Meta:
        model = Note
        fields = ["title", "body", "version", "node"]
        labels = {"title": _("标题"), "body": _("笔记正文")}
        help_texts = {
            "title": _("最多 120 个字符。"),
            "body": _("最多 10,000 个字符，按纯文本保存，仅你可见。"),
        }
        widgets = {"body": forms.Textarea(attrs={"rows": 12, "maxlength": 10000})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        versions = Q(problem__published=True, pk=F("problem__current_id"))
        nodes = Q(published=True)
        # An existing private note can retain its original withdrawn/old target.
        # Other unpublished or old targets cannot be selected through a forged POST.
        if self.instance.pk:
            if self.instance.version_id:
                versions |= Q(pk=self.instance.version_id)
            if self.instance.node_id:
                nodes |= Q(pk=self.instance.node_id)
        self.fields["version"].queryset = ProblemVersion.objects.filter(versions).order_by(
            "problem_id", "revision"
        )
        self.fields["node"].queryset = KnowledgeNode.objects.filter(nodes).order_by("id")
