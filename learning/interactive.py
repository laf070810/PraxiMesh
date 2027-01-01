"""Keep discovery and the interactive examples bound to the same reviewed lessons."""

from typing import NamedTuple

from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


class Example(NamedTuple):
    component: str
    digest: str
    prompt: Promise

    @property
    def asset(self):
        return "route-map" if self.component == "route" else f"{self.component}-lab"

    @property
    def template(self):
        return f"learning/{self.asset.replace('-', '_')}.html"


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
    "tutorial-first-backward-pass": Example(
        "backward",
        "8bf7e238dc8fc164f5d40aa3cddbdb9caa8b19b61e1b800f24be0e29e0c9b6f9",
        _("换一批样本，追踪反向传播时每个权重和偏置的变化。"),
    ),
    "tutorial-mass-window": Example(
        "spectrum",
        "5d49caacf4824b54e03165b835f853b7d211748c8fef2d5254f44712fce58428",
        _("调整双光子质量谱的信号区，看看本底估计和净产额怎么变。"),
    ),
    "tutorial-causal-mask": Example(
        "causal",
        "d7107828ec7e0b3146dc997a093d3a702b2bbdbc187c71176a6219b017f94914",
        _("改变最后一个词元的值，比较有无因果掩码时前三行的输出。"),
    ),
    "tutorial-fit-weights": Example(
        "fit",
        "96a7604212fbf1a63ade8a10e03d92aee75abfe82ca0dd094f3d39f7e8daef29",
        _("改变最后一次测量的误差，看看哪几个点把拟合直线拉向了自己。"),
    ),
    "tutorial-stale-edit": Example(
        "notes",
        "c28fd2c20213758030ab6b89a3957231760ac3afc58b58f8ba7eb78af17104a0",
        _("两人同时编辑一条便签。先改时间，再加地点，想办法把两处修改都留下。"),
    ),
    "tutorial-edge-filter": Example(
        "pixels",
        "a3af5f6282de01b8c4af53a84e0a0b082d185cac9ee3145e4e6c66d25d279040",
        _("改动一个像素，看看哪些滤波结果会跟着变。"),
    ),
    "tutorial-rover-horizon": Example(
        "rover",
        "2991f731b85372af1be7aef12bceed8fba167d1b6d857c40f848d52248d68d9a",
        _("改变爬坡成功率和剩余天数，帮探测车选出今天的动作。"),
    ),
    "tutorial-frame-race": Example(
        "paging",
        "b34adf8fec143735b25fff5e2352fdbc0b9afc4d9a6032327215ad51f4f4bcc1",
        _("在同一串访问中切换页框数，看看哪一页先被换走。"),
    ),
    "tutorial-staging": Example(
        "staging",
        "6e3bfb5ae7d1ed97dfe156b848c5eecfac779083c09c6a4c227f6442b085ed80",
        _("把报告暂存为 B，再改成 C。猜猜这次提交保存了哪一版。"),
    ),
}


def interactive_example(slug, node):
    example = EXAMPLES.get(slug)
    if example and node["kind"] == "tutorial" and node["source_digest"] == example.digest:
        return example
    return None
