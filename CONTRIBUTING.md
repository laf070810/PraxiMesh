# 参与贡献

先从[需求追踪](docs/requirements.md)找到对应的[产品需求](PRD.md)和[设计记录](docs/README.md)。如果准备改动架构、分类、版本规则、评测、安全、身份或部署方式，先写 RFC 说明问题和备选方案。确定方案后，用 ADR 记录决定和理由，保留被替代的旧决定。

## 开发和测试

1. 按[源码开发指南](docs/deployment/README.md#development)创建独立环境和空数据库，再导入示例内容。搭建长期站点请看[部署指南](docs/deployment/README.md)。
2. 修复问题时，先写一个能复现它的测试。扩展题型或社区功能时，检查旧版本、数据可见性和评测隔离是否仍符合约定。学员代码、题解和参考实现都只能在经过验证的隔离环境中运行。
3. 按 [README](README.md#开发与检查)运行 pytest、Ruff、内容校验和迁移检查。改动依赖后，更新锁文件，重新导出 `requirements.lock` 并审计依赖。
4. 添加题目时，按[内容规范](docs/content.md)标明作者、来源和授权，附上边界用例、参考实现和典型错解。通过沙箱实测前，题目标为“待验证”。

## 提交改动

按 [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) 写提交标题。类型说明改动的目的，括号里的范围可省略，冒号后留一个空格。

| 改动 | 标题示例 |
| --- | --- |
| 增加功能 | `feat(practice): show prerequisites on exercise pages` |
| 修复缺陷 | `fix(editor): keep the draft when reopening a submission` |
| 更新文档 | `docs: explain where Compose stores backups` |

测试、重构、构建和持续集成可分别用 `test`、`refactor`、`build`、`ci`。有不兼容改动时，在类型或范围后加 `!`，或空一行后用 `BREAKING CHANGE: ...` 开头的页脚说明。写清受影响的接口、旧行为和迁移步骤。

每次提交解决一个完整问题，同步更新 README 和受影响的指南。在合并请求里写明关联的 PRD 或 RFC、使用者会看到的变化、运行过的检查，以及哪些检查失败或因缺少环境而跳过。

提交前检查差异和暂存区，保留他人已有的改动。请勿提交数据库、用户源码、`.env`、恢复码、镜像凭据或带有私人信息的截图。使用开发代理时还需遵循 [AGENTS.md](AGENTS.md)。

项目的[代码、内容许可和投稿条款](LICENSES.md)尚待维护者确定。只提交你有权提供的材料，避免引入来源或授权不明的数据和受版权限制的题目。

<a id="versioning"></a>

## 版本号和发布

PraxiMesh 使用 [SemVer 2.0.0](https://semver.org/spec/v2.0.0.html)。判断兼容性时，检查文档公开的 HTTP API、命令行选项和输出、内容包格式，以及部署配置、备份和恢复接口。题目修订号、评测协议、镜像摘要和构建目录各有自己的用途，独立于项目版本。

| 对使用者的影响 | 稳定版本（1.0.0 起） | 本项目在 0.x 开发期的约定 |
| --- | --- | --- |
| 修复错误，保留现有接口 | 增加 PATCH | 增加 PATCH |
| 增加兼容功能，或宣布弃用某个接口 | 增加 MINOR，PATCH 归零 | 增加 MINOR，PATCH 归零 |
| 现有调用者必须改动 | 增加 MAJOR，MINOR 和 PATCH 归零 | 增加 MINOR，PATCH 归零，并说明迁移方法 |

版本号由整次发布中影响最大的改动决定。公开接口稳定后使用 `1.0.0`。日常提交保留当前项目版本。

预发布时，Git 和变更日志沿用 SemVer 的写法。Python 工具按[打包规范](https://packaging.python.org/en/latest/specifications/version-specifiers/#pre-release-separators)去掉预发布标记两侧的分隔符。下面两行分别以候选版和正式版为例。

| 发布阶段 | Git 标签 | 变更日志中的版本号 | `pyproject.toml` 和 `uv.lock` 中的项目版本 |
| --- | --- | --- | --- |
| 第一个候选版 | `v1.0.0-rc.1` | `1.0.0-rc.1` | `1.0.0rc1` |
| 正式版 | `v1.0.0` | `1.0.0` | `1.0.0` |

### 维护变更日志

按 [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) 在 [CHANGELOG.md](CHANGELOG.md) 顶部的 `Unreleased` 里记录值得用户或部署者了解的变化。说明哪些行为变了、已有站点是否受影响、需要采取什么操作。相关提交合并为一条，测试细节链接到[验收记录](docs/verification.md)。

| 类别 | 用途 |
| --- | --- |
| `Added` | 新功能 |
| `Changed` | 现有功能的行为变化 |
| `Deprecated` | 仍可用但计划移除的接口，注明替代办法 |
| `Removed` | 已删除的功能和接口 |
| `Fixed` | 缺陷修复 |
| `Security` | 安全更新 |

### 准备一次发布

1. 核对上个版本以来的改动，选定版本号。在独立开发环境用 [`uv version`](https://docs.astral.sh/uv/guides/package/) 更新版本。例如，准备上表的候选版时运行 `uv version 1.0.0-rc.1 --no-sync`。这会更新 `pyproject.toml` 和 `uv.lock`，保留虚拟环境。
2. 用 `uv lock --check` 检查一致性，再查看这两个文件的差异。锁文件参与评测策略摘要，按[开发指南](AGENTS.md#环境与验证)复查两份 Docker 依赖导出、评测自检和发布包。
3. 把即将发布的条目移入形如 `## [1.2.3] - YYYY-MM-DD` 的小节，填入实际发布日期。最新版本排在最前，保留 `Unreleased` 供后续改动使用。
4. 发布时让 Git 标签指向对应提交。为首版链接标签，后续版本链接两次发布间的差异，`Unreleased` 链接最近标签到 `main` 的差异。已发布的版本保持不变，后续修正使用新版本号。
