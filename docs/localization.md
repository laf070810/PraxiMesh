# 中文与英文

在页首切换简体中文（`zh-hans`）和英文（`en`）时，网址和内容 ID 都保持不变。站点优先使用你上次选择的语言。首次访问时，如果支持浏览器首选语言就使用它，否则显示中文。

## 更新界面译文

切换语言的表单使用 POST 和 CSRF 保护。语言偏好保存在带 HttpOnly 和 SameSite=Lax 的 cookie 中，生产环境还启用 Secure。

界面目录为 `locale/en/LC_MESSAGES/django.po` 和 `djangojs.po`。JS 使用同源 `/jsi18n/`。在仓库根目录提取当前源码中的字符串，并编译这两份目录。

```sh
python manage.py makemessages -l en --no-location --no-wrap --ignore=var --ignore=test-results --ignore=node_modules
python manage.py makemessages -l en -d djangojs --no-location --no-wrap --ignore=var --ignore=test-results --ignore=node_modules
msgfmt --check-format -o locale/en/LC_MESSAGES/django.mo locale/en/LC_MESSAGES/django.po
msgfmt --check-format -o locale/en/LC_MESSAGES/djangojs.mo locale/en/LC_MESSAGES/djangojs.po
python -m pytest tests/test_localization.py
```

需要 GNU gettext 工具。英文目录必须有实际译文；空译文、fuzzy、格式占位符错误或 `.mo` 与 `.po` 不一致均不能发布。构建必须携带 `localization/`、`locale/` 和编译后的 `.mo`，源码制品也要纳入这些目录。

## 可信内容翻译

当前源码的默认目录含 151 个知识节点（其中 18 条学习路径）和 60 道题。中英文共享知识 ID、题目版本、公开样例数据与成绩。第三方内容或旧版本缺少匹配译文时显示“中文原文”。帖子、评论、私有笔记、源代码及历史导出保留作者使用的语言。

| 英文包（相对 `content/`） | 对应源内容 | 知识节点 | 题目 |
| --- | --- | ---: | ---: |
| `en.json` | 基础目录的首批译文 | 20 | 10 |
| `en-paths.json` | 基础目录其余教程、路径和练习 | 30 | 16 |
| `candidates/cuda-en.json` | CUDA 学习路径、线程索引、向量加法与矩阵乘法 | 6 | 2 |
| `candidates/numpy-attention-en.json` | NumPy Attention | 5 | 1 |
| `candidates/cuda-optimization-en.json` | CUDA 矩阵分块教程与优化路径 | 2 | 0 |
| `candidates/observatory-en.json` | 观测站里的动态规划 | 8 | 3 |
| `candidates/tiny-network-en.json` | 从零训练一个小型神经网络 | 8 | 3 |
| `candidates/diphoton-en.json` | 从两束光子到一张质量谱 | 9 | 3 |
| `candidates/mini-transformer-en.json` | 从零实现 Mini Transformer | 11 | 4 |
| `candidates/mini-git-en.json` | 用 Python 写一个 Mini Git | 11 | 4 |
| `candidates/fit-weights-en.json` | 加权直线拟合 | 1 | 0 |
| `candidates/http-notes-en.json` | HTTP 便签服务 | 11 | 4 |
| `candidates/virtual-memory-en.json` | 虚拟内存 | 9 | 3 |
| `candidates/rover-en.json` | 探测车的最后一天 | 9 | 3 |
| `candidates/image-edges-en.json` | 从像素到边缘 | 11 | 4 |

```sh
# 在新建空库发布当前默认目录及十五份英文包
python manage.py migrate
python manage.py content_import --translations content/en.json
```

已有站点只需发布与本机题库匹配的译文。指定源内容文件或其他译文时，命令只导入所选内容。只导入英文包不能新增原题。Compose 与源码安装的操作集中在[已有站点补充译文](deployment/README.md#catalog-translations)。

这些命令只供可信维护者/数据库 owner 使用。Web 对以下表只有 SELECT 权限，worker 不需要新权限：

- `localization_knowledgesnapshot`
- `localization_knowledgetranslation`
- `localization_problemtranslation`

授权应先检查当前数据库已记录的 localization 迁移，兼容旧代数据库恢复；不能对尚不存在的表直接 GRANT。`content_import --translations` 将源包与译文包导入放在同一事务，译文无效则源包变更一起回滚。

知识快照由稳定 node ID、canonical digest、源数据构成。迁移只保存升级时实际存在的知识内容；导入前后分别保存旧、新快照。不能据此声称恢复了以前从未记录的知识版本。题目继续使用原 ProblemVersion，其 data、digest、历史提交和评测规则不因翻译而改变。

两种界面都能检索当前源文本以及对应的已发布英文名称、别名和简介。题库的精确标签选项按当前界面显示；切换语言时保留已选标签。译文标签可独立增减。源版本更新或最新译文撤回后，旧译文的词条和标签立即退出当前目录。

翻译包格式为 `schema_version: 1`、`locale: "en"`、`nodes` 和 `problems` 数组。每个节点条目含 `id`、`source_digest`、正整数 `revision` 和 `fields`；题目还必须含 `source_revision`。翻译 revision 追加，正文与摘要不可覆盖。可用相同 revision/相同正文和 `published: false` 撤回译文；撤回最新译文后回退中文，不自动恢复更早译文。包中缺席的条目不受影响。

节点 fields 必须恰含 title、summary、body、outcomes、aliases。题目 fields 必须恰含 title、summary、statement、constraints、outcomes、hints、changelog、tags、examples。examples 是该明确源版本的**公开样例顺序**对应的名称列表，不接受测试输入、输出或隐藏用例。关系、ID、许可、参考解、starter、函数名、评测配置等均不允许覆盖。译文以纯文本转义显示，翻译仍需人工核对数值约束及语义。

展示先执行现有对象访问检查，再选择精确源版本译文；不存在匹配译文时明确回退。题目下线与社区隐藏等权限不因语言变化。旧提交只使用其绑定版本的译文。阅读记录始终比较原始源 digest。判题结果按稳定 verdict 在 Web 展示层翻译，不重写历史结果或改变 judge 安全策略。

<a id="activity-text"></a>

## 项目与挑战的英文说明

在英文界面的 **Engineering projects** 可以选择 **Sensor data report**、**A Mini Transformer in plain Python**、**Build a Mini Git in Python** 或 **Build an HTTP notes service in Python**。四个项目各有四个阶段，都提供英文说明、最终交付要求和建议先练的组件。题库筛选使用同一个项目名。在 **Challenges** 里可以读到 2026 年入门挑战和 2027 年回归模型挑战的规则和任务说明。「我的挑战」按报名时的修订显示。

这些文字在 [`content/activities-en.json`](../content/activities-en.json) 里，随应用发布。已有站点使用新版应用后，原来发布过的匹配项目和挑战就能显示英文，**无需重新导入题库**。应用升级不会替你发布新活动。如果还没有 2027 年回归模型挑战，可以[单独添加这一项](deployment/README.md#add-lessons)。

维护译文时，先在源文件里找到对应的项目或挑战。用 `core.content.digest()` 对那一项完整定义计算摘要，包括阶段或任务。每份译文要写明原 ID、修订号 `source_revision` 和摘要 `source_digest`，再按各自的 ID 提供每个阶段或任务的标题与说明。更新项目或挑战时追加新条目，保留用于历史页面的旧译文。

**项目说明和练习题可以有不同的显示语言。** 比如项目修订有英文说明，某阶段固定的练习题译文已撤回，项目目标仍用英文显示，那道题会标明「中文原文」。换了项目要求或活动规则，即使沿用同名标题，也须为新修订单独准备译文。

用 `tests/test_activity_translations.py` 核对源摘要、报名记录、同名自建内容、题目撤回和语言切换。规则见 [ADR-158](adr/158-activity-translations.md)。

## 浏览器验收

`tests/browser_smoke.py` 和 `browser_community.py` 明确使用 `zh-CN`。`tests/browser_i18n.py` 使用 `en-US`，实际切换语言、注册、保存草稿、记录阅读、提交社区审核请求、撤回/删除并删除自己的合成账号；`BROWSER_JUDGE=1` 时还要求真实英文 AC。语言切换本身不依赖评测服务。

英文脚本沿用 `BROWSER_URL`、`BROWSER_TEST_SPKI` 的约束：自签例外仅允许回环 HTTPS 的明确临时 SPKI，不关闭上下文 TLS 校验或安装系统信任。receipt 只记录步骤、布尔结果和失败行号；不保存凭证、恢复码或私有代码。`scripts/browser_acceptance.py` 在一次性数据库中运行中文 smoke、社区、英文个人流程和只读项目页面；`--judge` 还实际执行三种契约的 CLI 提交及自愿分享。

用 `scripts/browser_acceptance.py --interface` 验证题库中的项目筛选、四个阶段、推荐前置和挑战任务。旧发布包没有项目译文时，浏览器仍核对中文原文提示。正式成绩、逐阶段完成度及另一账号的访问由 `scripts/browser_acceptance.py --project` 在真实 worker 上核对。[工程项目验收](../projects/README.md#check-the-complete-learner-journey)

2027 年 1 月 1 日，在临时 WASI 站点完成了传感器项目。先通过最终报告，随后运行样例、提交一次错解，再完成三个组件并重复提交一个组件。题库的已通过数量依次为 1、1、1、2、3、4、4。切换到英文后显示 4/4，四个阶段仍分别链接到最初计入的正式成绩。另一账号在两种语言下都看到 0/4，直接访问四条成绩链接都得到 404。

2026-11-29 在独立的 `1333890` PostgreSQL Compose 站点中，先保存私有草稿并取得真实 CPU 正式成绩，再导入两份新增译文。故意改错第二个包的源摘要时，数据库完整回滚；Web 角色写译文也被拒绝。有效导入后重复一次，两轮得到相同的译文数据。61 个知识节点与 29 道题的中英文页面共 180 次请求均通过，英文浏览器完成 320 像素 CUDA 阅读、语言切换和真实 CPU 正式提交。原会话可读取原成绩，知识快照、题目版本、草稿和成绩的逐表摘要及四个服务的容器与启动时间均一致。最终脚本已在第二个新站点重放，记录位于 `test-results/catalog-english-2026-11-29-final/frozen-compose.json`。

SQLite 的两条 Compose 导入命令也在独立卷上实测。使用 `1333890` 的 Web 镜像与对应 WASI 清单摘要，导入后节点和题目的英文数量由 25、11 增至 61、29。另一次使用本机旧缓存镜像 `87e8ee78dce8` 新建空库时，Django 迁移未创建 `django_content_type` 表，启动停在译文导入之前。原 8000 站点继续提供 CPU 评测。SQLite 记录位于 `test-results/catalog-english-sqlite-2026-11-29/sqlite-compose.json`。
