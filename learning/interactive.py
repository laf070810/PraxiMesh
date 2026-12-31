"""Keep discovery and the interactive examples bound to the same reviewed lessons."""

from typing import NamedTuple

from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


class Example(NamedTuple):
    component: str
    digest: str
    prompt: Promise


EXAMPLES = {
    "tutorial-route-ties": Example(
        "route",
        "9cfff4f25927f71cf222fefed3b284cdfafeb7f31bbd94169d44a6c25932b5b2",
        _("在运送镜片的地图上封掉一格，看看还剩几条最省钱的路线。"),
    ),
    "tutorial-statistics-to-gradient": Example(
        "gradient",
        "09c818f14249093eab626c73e826c0cc7978ab48ff20bf93c0bcc660dba1be6a",
        _("调大学习率，看看权重会靠近目标、来回跳动，还是越走越远。"),
    ),
    "tutorial-attention-shapes": Example(
        "attention",
        "e25afbdf7180c7cdd7007661d2238904b84e22f8620b4b4e064582c2bd30052b",
        _("拖动查询向量的两个分量，看看输出更接近 2 还是 6。"),
    ),
    "tutorial-xor-lights": Example(
        "xor",
        "3eb3aec9fc64d2eaed4a19d2c808634e7b11c106078162d558a8b5aabefffdac",
        _("拨动两个开关，沿着隐藏层找出点亮灯的那条路径。"),
    ),
}


def interactive_example(slug, node):
    example = EXAMPLES.get(slug)
    if example and node["kind"] == "tutorial" and node["source_digest"] == example.digest:
        return example
    return None
