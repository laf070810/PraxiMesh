# 学习计划与 AI 辅导

## 制订自己的学习计划

登录后打开 `/coaching/`，最多选择 8 个公开概念作为学习目标。站点会根据这些概念的前置知识和你已有的正式成绩，推荐最多 24 道指定版本的练习。生成计划无需连接 AI 服务。

你可以跳过、恢复、关闭或删除建议。重新选择目标会生成新计划，原计划保存在私有历史中。每份计划都保留当时的目标内容摘要和题目版本。内容撤回后，正文会隐藏，你仍可删除自己的计划记录。

## 如何读懂学习记录

统计页显示最近最多 500 条已完成的正式提交。你可以按题目、版本、题型、难度、概念、领域和自选目标查看结果。更早的记录仍能从提交历史查到。

同一道题通过多次只算一道。通过旧版不会自动算作通过新版。通过后又答错，或超过 30 天没有练习，页面会单独提醒。每条成绩都由 `core.result_evidence.verified_evidence` 核对，页面只展示能从记录中确认的进度，不给学习者打总能力分。

## 发送问题前

使用 AI 辅导时，先看预览，确认后才会发送。你可以[查看提供方配置](deployment/ai.md)，下文说明发送范围和站点限制。

## 可选提供方

默认 `COACHING_ENABLED=0`。启用需要维护者配置固定提供方、模型、公开说明和凭证；用户不能传入服务 URL、请求头或工具。配置均只交给 Web，不交给 worker 或管理容器：

- `COACHING_ENABLED=1`
- `COACHING_ENDPOINT`：固定 HTTPS `/v1/chat/completions` 地址。
- `COACHING_MODEL`：维护者选定的模型标识。
- `COACHING_TOKEN`：私有服务凭证，不进入 argv、用户回执或导出。
- `COACHING_PROVIDER_DESCRIPTION`：用户发送前可读的提供方及数据处理说明，不能为空。
- `COACHING_CA_PEM`：可选私有 CA PEM；与 `COACHING_CA_FILE` 互斥。自部署协调器使用内嵌 CA，避免任意宿主文件挂载。
- `COACHING_MAX_TOKENS`：默认 192，上限 256。
- `COACHING_DAILY_LIMIT`：默认每用户 UTC 日五次，可配置 1–100。
- `COACHING_CONCURRENCY`：默认全站同时处理一个请求，可配置 1–4。
- `COACHING_DISABLE_THINKING=1`：可选的兼容服务配置。

显式本地开发才设置 `COACHING_ALLOW_LOOPBACK_HTTP=1`，只允许数字回环 HTTP；生产协调器仍仅接受 HTTPS 提供方。应用的独立传输进程硬截止 20 秒，固定 JSON 契约，拒绝重定向、环境代理、工具调用及超限/格式错误响应。失败不会生成替代提示或修改正式评测结果。

## 明确同意与私有记录

每次先生成输入预览，再提交确认。预览只包含题目公开说明、约束、公开样例、用户问题及本人主动选中的作者提示。源码默认不发送；用户只有勾选明确同意并主动粘贴片段才会把该片段加入预览。应用不自动读取草稿、提交源码、隐藏测试、参考实现或他人资料。发送的用户 JSON 和系统指令就是预览展示的内容，绑定请求摘要、提供方配置摘要和提示版本。

调用按 UUID 幂等。数据库锁内预约全局并发槽和 UTC 日配额，再出事务调用模型；已外发后失败或结果不确定仍保守计额。删除会话不会重置当日次数；账号删除级联清除目标、计划、会话和个人用量。执行中删除不会重新创建正文。无正文、无用户身份的短期执行租约保留到完成或 25 秒截止，避免删除动作绕过并发限制；其他请求和账户页面不需要等待模型事务。

回答只按纯文本展示。站点不会执行回答中的代码、调用工具或修改成绩。浏览器测试中，小模型能给出“严格正数求和”的概念提示，也曾给出错误的统计学解释。遇到拿不准的建议，可以回到教程核对，或用公开样例验证。

## 复现

应用/边界单元测试可使用替身验证隐私、超时及失败；替身不证明真实模型可用。

```console
python -m pytest tests/test_coaching.py tests/test_coaching_provider.py -q
```

PostgreSQL 原子预约和执行中删除测试使用独立可销毁的 owner 数据库：

```console
DATABASE_URL=... DB_SSLMODE=disable python -m pytest tests/test_coaching_postgres.py -q
```

直接运行 `python scripts/coaching_acceptance.py` 会检查私有目标、计划版本、尚无成绩的页面、导出和删除，以及禁用 AI 时的界面。报告中的 `actual_model_request=false` 表示没有向模型发送请求。浏览器通过站点页面完成操作。

要检查模型回复，先启动选定的模型服务，再准备仅文件所有者可读写的 JSON 配置文件（权限 `0600`）。字段与 `ProviderConfig` 一致，包括 endpoint、model 和 token。

```console
PLAYWRIGHT_BROWSERS_PATH=/path/to/browsers python scripts/coaching_acceptance.py --provider-config /private/model-connection.json
```

启动器只创建临时本地 Web/数据库和合成账号，测试真实模型调用、预览默认排除源码、私有导出、计划/会话删除及账号删除；随后停止自己启动的 Web 并移除临时数据库，不管理模型服务。既有 HTTPS 演练可直接设置 `BROWSER_URL`、`BROWSER_COACHING=1`，必要时沿用回环 `BROWSER_TEST_SPKI` 精确证书固定，再运行 `tests/browser_coaching.py`。不要通过忽略全部 TLS 错误运行。

报告和截图位于 `test-results/coaching-browser.json`、`coaching-real-model.png`、`coaching-launcher.json`。浏览器报告只保留公开合成问题的回答用于质量审阅，不保留账号凭证、私有导出或真实用户内容。
