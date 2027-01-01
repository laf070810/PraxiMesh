"""Read-only localized projections. Callers retain responsibility for object access."""

import json
from copy import deepcopy

from django.db.models import OuterRef
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from core.content import digest, public_problem
from core.discovery import EVALUATORS
from core.models import KnowledgeNode
from localization.models import KnowledgeTranslation, ProblemTranslation

VERDICTS = {
    "accepted": _("通过"),
    "wrong_answer": _("答案有误"),
    "syntax_error": _("语法错误"),
    "runtime_error": _("运行错误"),
    "time_limit": _("超过时间限制"),
    "memory_limit": _("超过内存限制"),
    "output_limit": _("输出过多"),
    "internal_error": _("评测服务故障，请稍后重试"),
}
DIFFICULTIES = {"入门": _("入门"), "基础": _("基础"), "进阶": _("进阶")}
PROBLEM_CARD_FIELDS = (
    "id",
    "revision",
    "title",
    "summary",
    "tags",
    "concepts",
    "difficulty",
    "language",
    "evaluator",
)


def _locale(locale):
    return (locale or get_language() or "zh-hans").split("-")[0]


def _keywords(data):
    return " ".join(
        [
            data.get("title", ""),
            data.get("summary", ""),
            *data.get("aliases", ()),
            *data.get("tags", ()),
        ]
    )


def _visible_english(model, owner):
    # The latest revision can withdraw a translation. Filtering before ordering would revive it.
    latest = model.objects.filter(locale="en", **{owner: OuterRef(owner)}).order_by("-revision")
    return model.objects.filter(published=True, pk=latest.values("pk")[:1])


def _apply(data, translation, locale, source_digest, *, fields=None):
    if fields is not None:
        data = {key: data[key] for key in fields}
    result = deepcopy(data)
    translated = locale == "en" and translation is not None
    if translated:
        translated_fields = (
            translation
            if fields is None
            else {key: value for key, value in translation.items() if key in data}
        )
        result.update({key: value for key, value in translated_fields.items() if key != "examples"})
        if "examples" in translated_fields:
            for case, name in zip(result["examples"], translated_fields["examples"], strict=True):
                case["name"] = name
    result["source_search"] = _keywords(data)
    result.update(
        content_language="en" if translated else "zh-hans",
        translation_fallback=locale == "en" and not translated,
        source_digest=source_digest,
    )
    return result


def localized_node(node, locale=None):
    language = _locale(locale)
    checksum = digest(node.data)
    translation = (
        _visible_english(KnowledgeTranslation, "snapshot_id")
        .filter(snapshot__node=node, snapshot__source_digest=checksum)
        .values_list("fields", flat=True)
        .first()
        if language == "en"
        else None
    )
    return _apply(node.data, translation, language, checksum)


def _search_text(item, translation):
    return " ".join((item["id"], item["source_search"], _keywords(translation or {}))).casefold()


def localized_graph(nodes, *, searchable=False):
    language = _locale(None)
    sources = [(node, digest(node.data)) for node in nodes]
    translations = {}
    if language == "en" or searchable:
        rows = _visible_english(KnowledgeTranslation, "snapshot_id").filter(
            snapshot__source_digest__in=[checksum for _, checksum in sources]
        )
        translations = {
            (node_id, checksum): fields
            for node_id, checksum, fields in rows.values_list(
                "snapshot__node_id", "snapshot__source_digest", "fields"
            )
        }
    graph = {}
    for node, checksum in sources:
        translation = translations.get((node.pk, checksum))
        item = _apply(node.data, translation, language, checksum)
        if searchable:
            item["search_text"] = _search_text(item, translation)
        graph[node.pk] = item
    return graph


def translated_public_problem(version, translation, language):
    """Render the same public examples from a published or file-backed version."""
    return _apply(public_problem(version), translation, language, version.digest)


def _problem_data(version, translation, language, *, summary_only):
    if summary_only:
        # Catalogs need display metadata; constructing examples also checks every protected case.
        result = _apply(
            version.data, translation, language, version.digest, fields=PROBLEM_CARD_FIELDS
        )
    else:
        result = translated_public_problem(version, translation, language)
    result["difficulty_label"] = DIFFICULTIES.get(result["difficulty"], result["difficulty"])
    return result


def localized_problem(version, locale=None, *, summary_only=False):
    language = _locale(locale)
    translation = (
        _visible_english(ProblemTranslation, "version_id")
        .filter(version=version)
        .values_list("fields", flat=True)
        .first()
        if language == "en"
        else None
    )
    return _problem_data(version, translation, language, summary_only=summary_only)


def problem_knowledge(concept_ids, *, nodes=None):
    """Use the exercise's own concept IDs and current, public, direct prerequisites."""
    kinds = {"required", "recommended"}
    if nodes is None:
        # Pinned task pages need only two levels. Translate both in one batch.
        public = KnowledgeNode.objects.filter(published=True, kind="concept")
        sources = list(public.filter(pk__in=concept_ids))
        targets = {
            edge["target"]
            for source in sources
            for edge in source.data["relations"]
            if edge["kind"] in kinds
        }
        nodes = localized_graph([*sources, *public.filter(pk__in=targets.difference(concept_ids))])

    def link(key):
        node = nodes.get(key)
        if node and node["kind"] == "concept":
            return {k: node[k] for k in ("id", "title", "content_language", "translation_fallback")}
        return None

    concepts, grouped = [], {}
    for key in concept_ids:
        source = link(key)
        if source is None:
            continue
        concepts.append(source)
        for edge in nodes[key]["relations"]:
            if edge["kind"] not in kinds:
                continue
            target = link(edge["target"])
            if target:
                row = grouped.setdefault(target["id"], {"target": target, "uses": []})
                row["uses"].append({"kind": edge["kind"], "concept": source})
    return {"concepts": concepts, "prerequisites": list(grouped.values())}


def localized_problem_statement(version):
    """Reading a pinned version uses its public cases and omits editor and search data."""
    data = localized_problem(version)
    statement = {
        field: data[field]
        for field in (
            "id",
            "title",
            "statement",
            "constraints",
            "difficulty_label",
            "language",
            "evaluator",
            "comparison",
            "outcomes",
            "examples",
            "content_language",
            "translation_fallback",
        )
    }
    return {
        **statement,
        **problem_knowledge(data["concepts"]),
        "evaluator_label": EVALUATORS[data["evaluator"]],
        "runtime_description": runtime_description(version),
    }


def translated_title_versions(query):
    """Versions whose currently visible English title matches the public search."""
    return (
        _visible_english(ProblemTranslation, "version_id")
        .filter(fields__title__icontains=query)
        .order_by()
        .values("version_id")
    )


def _problem_translations(versions):
    rows = _visible_english(ProblemTranslation, "version_id").filter(
        version_id__in=[version.pk for version in versions]
    )
    return dict(rows.values_list("version_id", "fields"))


def localized_pack_statements(versions, rows):
    """Translate only the public statements, leaving CLI data in the source language."""
    language = _locale(None)
    translations = _problem_translations(versions) if language == "en" else {}
    for version, row in zip(versions, rows, strict=True):
        row["problem"] = _apply(
            row["problem"], translations.get(version.pk), language, version.digest
        )


def localized_problem_cards(versions, *, searchable=False):
    language = _locale(None)
    translations = _problem_translations(versions) if language == "en" or searchable else {}
    for version in versions:
        translation = translations.get(version.pk)
        item = _problem_data(version, translation, language, summary_only=True)
        if searchable:
            item["search_text"] = _search_text(item, translation)
            item["search_tags"] = set(version.data["tags"]) | set(
                (translation or {}).get("tags", ())
            )
        yield version, item


def runtime_description(version=None):
    from django.conf import settings
    from django.utils.translation import gettext

    if version and version.data["evaluator"] == "cuda-kernel-v1":
        return gettext("CUDA C++ 设备内核；入口与启动参数由题目固定，只提交内核源码。")
    if (
        version
        and settings.JUDGE_BACKEND != "wasi"
        and version.data["evaluator"] != "python-function-v1"
    ):
        return gettext("当前评测环境不支持这道题的运行方式；仍可阅读、编辑和保存草稿。")
    if settings.JUDGE_BACKEND == "wasi":
        if version and version.data["evaluator"] == "python-numpy-function-v1":
            return gettext(
                "NumPy 2.5.4 · CPython 3.15.2 / WASI。输入是二维 float64 数组。每用例 128 MiB 线性内存、15 秒总等待、32 KiB 输出。"
            )
        if version and version.data["evaluator"] == "python-agent-tools-v1":
            return gettext(
                "Python / WASI 受控工具任务；每轮独立实例，最多6轮。每轮墙钟5秒、每场景墙钟20秒、累计驱动CPU 6秒；输出每轮4096字节。没有网络、外部账户或系统命令工具。"
            )
        if version and version.data["language"] == "javascript":
            return gettext(
                "JavaScript / QuickJS 2026-06-04；只支持同步 JSON 函数，不提供 Node.js、DOM、网络或模块导入。每用例 128 MiB 线性内存、15 秒总等待、32 KiB 输出；运算量超限也会终止。"
            )
        if version and version.data["evaluator"] == "python-stdio-v1":
            return gettext(
                "Python 3.14.9 / WASI 完整程序；从标准输入读取文本，标准输出须恰为一个 JSON 值。编译检查与运行分别限 15 秒、128 MiB 线性内存；输出上限 32 KiB。没有网络、文件写入、进程、线程或第三方扩展。"
            )
        return gettext(
            "Python 3.14.9 / WASI 基础标准库；不支持网络、文件写入、进程、线程和第三方扩展。每用例 128 MiB 线性内存、15 秒总等待、32 KiB 输出；运算量超限也会终止。"
        )
    return gettext(
        "Python 3.11.15 标准库；每用例 128 MiB 内存、2 秒 CPU、8 秒总等待、32 KiB 输出。"
    )


ANSWER_TYPES = {
    "integer": _("整数"),
    "float": _("浮点数"),
    "boolean": _("布尔值"),
    "null": _("空值"),
    "string": _("字符串"),
    "array": _("数组"),
    "object": _("对象"),
}


def _matrix_window(expected, path, actual, comparison):
    """Show at most three rows and columns of the public answer, with absolute indices."""
    from judge.numpy_arrays import matrix

    if len(path) != 2 or not matrix(expected):
        return None
    row, column = path

    def neighbors(index, size):
        start = max(0, min(index - 1, size - 3))
        return range(start, min(start + 3, size))

    columns = neighbors(column, len(expected[0]))
    window = {
        "columns": columns,
        "rows": [
            (i, [(j, repr(expected[i][j])) for j in columns]) for i in neighbors(row, len(expected))
        ],
        "row": row,
        "column": column,
    }
    if comparison["kind"] == "numeric":
        # matches() compares floats with math.isclose, even for integer inputs.
        left, right = float(actual), float(expected[row][column])
        window["error"] = repr(abs(left - right))
        window["limit"] = repr(
            max(comparison["absolute"], comparison["relative"] * max(abs(left), abs(right)))
        )
    return window


def _answer_comparison(example, detail, comparison):
    from core.answer_feedback import expected_at
    from judge.evaluator import VALUE_TYPES

    kind = detail["kind"]
    if kind == "operation":
        index = detail["index"]
        return {
            "kind": kind,
            "step": index + 1,
            "call": example["call"].split("\n")[index],
            "expected": example["expected"][index],
        }
    path = detail["path"]
    location = "".join(f"[{json.dumps(key, ensure_ascii=False)}]" for key in path)
    expected = expected_at(example["expected"], path)
    actual = detail.get("actual")
    if kind == "type":
        expected, actual = ANSWER_TYPES[VALUE_TYPES[type(expected)]], ANSWER_TYPES[actual]
    if kind == "length":
        expected = len(expected)
    if kind == "character":
        return {"kind": kind, "location": location, "position": detail["index"] + 1}
    answer = {"kind": kind, "location": location, "expected": expected, "actual": actual}
    if kind == "number":
        answer["grid"] = _matrix_window(example["expected"], path, actual, comparison)
    return answer


def _matrix_hint(diagnostic):
    """Use only the two shapes and error already validated for this public example."""
    rows, columns = diagnostic["expected_shape"]
    actual = diagnostic["returned_shape"]
    if actual is None:
        return _("逐行检查输出，每一行的元素个数应该相同。")
    if not actual:
        return _("这里需要二维矩阵。检查取单个元素或求和时是否丢掉了行和列。")
    if len(actual) == 1:
        return _("返回的是一维数组。即使只有一行或一列，也要保留两个轴。")
    if len(actual) > 2:
        return _("题目需要两个轴。检查有没有多套一层列表，或在计算时引入了额外的轴。")
    if actual == [rows, columns]:
        if diagnostic["max_abs_error"] is None:
            return _("形状符合要求。检查每个元素是否都是有限的数。")
        return _("形状符合要求。先手算一个元素，核对参与运算的行、列和每一步的数值。")
    if actual == [columns, rows]:
        return _("行数和列数正好对调了。检查计算顺序和转置的位置。")
    if actual[0] == rows:
        return _(
            "行数对了。每行应有 %(expected)s 个元素，实际有 %(actual)s 个。检查哪一步决定了列数。"
        ) % {
            "expected": columns,
            "actual": actual[1],
        }
    if actual[1] == columns:
        return _("列数对了。应有 %(expected)s 行，实际有 %(actual)s 行。检查哪一步决定了行数。") % {
            "expected": rows,
            "actual": actual[0],
        }
    return _("行数和列数都不同。逐步写下每个数组的形状，找出第一次偏离预期的地方。")


def localized_public_cases(version, result, problem):
    from core.result_evidence import SEQUENTIAL_EVALUATORS

    names = (case["name"] for case in version.data["tests"] if case["public"])
    examples = dict(zip(names, problem["examples"], strict=True))
    rows = []
    for case in result.get("public_cases", []):
        example = examples[case["name"]]
        row = {**case, "name": example["name"], "label": VERDICTS.get(case.get("verdict"), "")}
        if problem["evaluator"] == "python-numpy-function-v1" and case["verdict"] == "wrong_answer":
            if "difference" in case:
                row["matrix_failure"] = _answer_comparison(
                    example, case["difference"], problem["comparison"]
                )
            else:
                row["matrix_hint"] = _matrix_hint(case["numerical"])
        if problem["evaluator"] in SEQUENTIAL_EVALUATORS:
            row["sample"] = {
                "content_language": problem["content_language"],
                "language": "json"
                if problem["evaluator"] == "python-stdio-v1"
                else problem["language"],
                "evaluator": problem["evaluator"],
                "examples": [example],
            }
            if "difference" in case:
                row["comparison"] = _answer_comparison(
                    example, case["difference"], problem["comparison"]
                )
        rows.append(row)
    return rows


def verdict_label(verdict, saved_label):
    from django.utils.translation import gettext

    if verdict == "internal_error" and saved_label == "等待评测超时，请稍后重新提交。":
        return gettext("等待评测超时，请稍后重新提交。")
    return VERDICTS.get(verdict, "")


def result_label(job):
    label = job.result.get("label") if job.verdict == "internal_error" else None
    return verdict_label(job.verdict, label)
