# GitHub CI 与部署 runner

把代码推送到 GitHub 后，可以用托管 runner 检查应用和 WASI。要从 GitHub 发布到 HTTPS 站点，还需单独注册有权操作发布协调器的部署 runner。学员提交代码后，负责评测的是站点自己的 worker。

在主机上直接启动或维护 Compose 无需注册 GitHub runner。[SQLite 维护](compose.md) · [PostgreSQL 维护](compose-postgres.md) · [部署方式对照](README.md)

## 三种执行任务分别放在哪里

| 任务 | 当前入口 | 所需机器与权限 |
| --- | --- | --- |
| 应用检查、浏览器、Compose 与真实 WASI 验收 | [ci.yml](../../.github/workflows/ci.yml)、[wasi.yml](../../.github/workflows/wasi.yml) | GitHub 托管 `ubuntu-24.04`，无需自有 GPU 或生产配置 |
| 发布状态、激活与中断恢复 | [deploy.yml](../../.github/workflows/deploy.yml) | 专用 `self-hosted, linux, x64, praximesh-deploy` runner，访问预装协调器和目标站点配置 |
| 原生代码隔离验收 | [sandbox.yml](../../.github/workflows/sandbox.yml) | 可销毁的 `praximesh-judge` 节点。只运行已审查代码，当前仅为 gVisor Python 适配器检查 |

需要让学员运行 CUDA 时，可在独占单卡上启动[完整 PostgreSQL Compose](compose-postgres.md)。它会建立专用 GPU 评测 worker，无需注册 GitHub runner。使用协调器的站点也已验证真实单卡提交、GPU 发布、恢复和回到 CPU 版本。[硬件验收](../acceptance-gpu-site.md#public-command-success)。

专用 `praximesh-judge` runner 用于验收可选的 CPU Python gVisor 后端。它从本仓库默认分支检出手工派单对应的提交，checkout 后不在工作副本保存 Git 凭据。为该节点使用限制访问的受信源码仓库或 runner 组，并将 `judge-acceptance` environment 的允许分支设为受保护的默认分支。部署主机的配置和凭据只供 `praximesh-deploy` 使用。两项任务的接单和结果分别核验。[GitHub 手工派单](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) · [自托管 runner 的访问边界](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners) · [CPU Python 验收环境](gvisor.md)

需要从 GitHub 发起目标站点发布时，才需要下文的部署 runner。它运行预装的协调器，GPU 仍由站点的评测 worker 使用。托管 CI 本身使用 CPU。

本地已用工作流指定的 `/srv/praximesh/` 路径和原始 job 命令，在独立 HTTPS 站点先发布 10 月 24 日题目反馈版，再升级到当前 CPU 包，最后执行 `recover`。恢复后数据库、业务记录与当前代均已核对，CPU 判题可用。交付自部署版本可以直接使用 Compose 或手工协调器。需要 GitHub 发起发布时，再按下文注册并从目标 runner 实际接单。[本地发布与恢复实测](../acceptance-f-current.md#runner-upgrade)。

远端为 `git@github.com:laf070810/PraxiMesh.git`，默认分支 `main`。每次验收都绑定确切提交。最新结果、历史失败、复现与制品范围统一保存在[托管验收记录](../acceptance-hosted-ci.md)。后续修改须核对同一提交的工作流，不能借用旧版本或其他分支的成功记录。

托管浏览器 job 在临时数据库中打开合成 CUDA 成绩，检查代码编辑、私有历史和跨账号访问，并核对报告写入指定的仓库外目录。真实 CUDA 判题由带物理显卡的站点单独验收。[编辑器验收入口](../editor.md#维护前端资源)

应用浏览器 job 和 WASI job 均先执行实际截图预检，WASI 在构建解释器前检查渲染能力。托管检查成功后，仍需在下方选定的专用部署节点验证 runner、目标站点发布和恢复。完整产品的仍需验证的事项见[需求追踪](../requirements.md)，本地检查入口见 [README](../../README.md#开发与检查)。

## 查看后续提交及失败位置

先核对运行的提交 SHA，再查看具体 job 和失败步骤。工作流整体成功不表示内部按条件跳过的检查已经执行。各数据库及实际运行时的结果应分别确认。若匿名 API 被限流，可以查看公开运行页面。完整日志和制品下载可能需要有权限的 GitHub 账号。

应用与 WASI 的 pytest 失败后，`Report failed test locations` 步骤读取保留的 JUnit 报告，将最多十个不同测试位置写入运行注释。文件、行号和函数名均来自 `${{ github.sha }}` 的原始 Git 对象，参数值、异常正文和测试输出不进入摘要。无法映射或报告损坏时仅输出固定错误提示，原失败状态保留。需要完整原因时，使用有权限的 GitHub 账号查看失败步骤及对应报告。

WASI 工作流中的 HTTPS 站点验收失败时，运行注释标出发起检查的位置及失败的辅助函数。如果失败来自独立浏览器进程，会同时标出其测试模块。提交响应无法解析时，还会报告 HTTP 状态及固定的响应类型。只有工作区文件与本次提交字节一致时才发布位置。响应正文、请求数据和原始头部留在公开注释之外。

NumPy 做题浏览器会把实际失败的脚本行号写入该次 HTTPS 验收的私有临时目录。GitHub 注释会核对提交中的源码并链接这行检查。子进程在写出行号前退出时，注释链接测试模块首页。

SQLite 和 PostgreSQL job 独立完成，单项失败不会取消另一项。浏览器安装分别显示 `Install Chromium system dependencies` 和 `Install pinned Chromium`，随后仍须通过真实截图预检。按实际失败阶段检查系统依赖、浏览器下载或渲染，不将拆分步骤本身视为故障已经修复。

系统依赖步骤通过 `scripts/ci_install_diagnostics.py` 执行同一固定 Playwright 安装命令。失败时的公开注释只含预定义错误及已知公共软件源类别，帮助区分网络、APT 索引/依赖、签名、锁、空间和权限问题。不会自动重试、替换软件源或跳过安装。最多在内存中解析 4 MiB，原退出码和已有 job 输出保留，原始日志不写入额外文件或上传制品。分类不足时仍需有权限的维护者查看完整 job 日志。

失败位置提示及本地复现的实例见[分数时钟记录](../acceptance-hosted-ci.md#fractional-clock)。修改执行源码后须重新验证匹配镜像。模拟设备检查不计作 GPU 通过。

## 先选择 runner 的权限边界

当前应用仓库公开。**推荐将部署工作流放在独立的私有运维仓库，仅受信维护者可写。部署 runner 只注册到该仓库。** 保持应用 PR 和构建任务在托管 runner 上。运维仓库使用审查过的 `deploy.yml`，固定控制器与发布包仍留在部署主机。

也可以使用组织级 runner，并在服务端实际限制可访问仓库及选定工作流/分支。先确认组织和套餐支持这些限制。自定义 `praximesh-deploy` 标签只负责路由。`deploy.yml` 的默认分支条件和 `production` environment 只约束这个 job，不能阻止另一个工作流直接使用同一 runner。不要将带生产凭证或共享 Docker socket 的长期 runner 直接暴露给公开仓库的 PR 执行入口。[GitHub runner 访问策略](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access)

GitHub 对私有仓库的 environment、分支保护和必需审核人功能有套餐限制。私有仓库不能直接照搬公开仓库的设置。若所选仓库无法满足保护要求，保留主机上的手工协调器入口，先完成应用 CI。不要删掉工作流的保护条件来绕过。参见 [GitHub environment 支持范围](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)。

## 部署主机需要准备什么

按[生产部署手册](production.md)先完成独立站点的初始化、代理与服务监管。部署 runner 不需要 GPU，也不需要构建 CUDA。当前工作流使用固定路径：

| 路径 | 用途 |
| --- | --- |
| `/srv/praximesh/controller/` | 经过审查的控制器源码及固定 `.venv`。runner 不在线更新依赖 |
| `/srv/praximesh/config.json` | 私有配置和凭证，权限 `0600` |
| `/srv/praximesh/state/` | 私有部署记录、锁、代理状态与诊断 |
| `/srv/praximesh/releases/<SHA-256>/` | 已验证的 `release.json`、`source.tar.gz`、`images.tar` |

runner 账户需要读取固定控制器、配置和制品，操作本实例状态目录，并有维护该实例所需的 Docker/代理权限。它不得共享科研任务、学员执行器或其他业务的配置与 Docker daemon。Docker 管理权限属于目标实例的高权限运维能力，普通 PR job 不应获得它。

先在主机上用相同账户检查命令：

```sh
/srv/praximesh/controller/.venv/bin/python \
  /srv/praximesh/controller/scripts/deploy.py \
  --config /srv/praximesh/config.json \
  --state /srv/praximesh/state status
```

命令读取并锁定协调器记录，只输出实例、阶段、当前代和发布摘要。必要时会建立状态目录及锁文件。它不连接数据库、不启动容器、不迁移或切换版本。空状态也可能成功返回，所以必须核对预期实例和部署阶段，并单独检查实际站点健康。

## 注册与首次接单

1. 在选定的运维仓库进入 **Settings → Actions → Runners → New self-hosted runner**，选择 Linux x64。使用 GitHub 页面当次提供的下载地址、摘要和注册命令，不把注册令牌写入仓库、日志或聊天。[官方注册步骤](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
2. 在专用账户/节点安装 runner，配置标签 `praximesh-deploy`，保留默认 `self-hosted`、`linux`、`x64` 标签。注册到选定的运维仓库，保持其写权限仅限受信维护者。根据目标主机的服务管理方式配置常驻运行。注册令牌有效期只有一小时。
3. 配置该仓库默认分支保护以及 `production` environment：允许实际默认分支，按套餐可用能力设置审核要求。工作流使用仓库默认分支表达式，支持 `main`，无需改成 `master`。
4. 将 `PRAXIMESH_DEPLOY_ENABLED=true` 设置为**仓库级 Actions variable**。job 的 `if` 在进入 environment 前判断，因此不要只把它放在 environment variables 中。
5. 在 Actions 手工运行 **Activate a reviewed release**，默认操作 `status`。无需填写发布摘要，不应触发升级。核对 runner 身份、目标实例、阶段及摘要。

runner 只需主动连接 GitHub。无需为 runner 额外开放入站控制端口。服务运行状态显示在线/空闲后才能接单。网络要求见 [GitHub 自托管 runner 说明](https://docs.github.com/en/actions/reference/runners/self-hosted-runners)。

## 发布与恢复

1. 选择受信默认分支上最终通过的 WASI 工作流及确切 commit，取得 `immutable-release` artifact。当前保留七天。若制品已不在运行页面的列表中，重新准备并验证完整发布包。历史绿色记录不是可下载制品。PR 制品不能直接作为生产批准依据。
2. 通过受信传输预置三个发布文件到摘要命名目录，使用[发布校验命令](releases.md)核对独立确认的 manifest SHA-256。下载制品本身不等于批准发布。
3. 明确选择 `apply`，输入 64 位小写十六进制摘要。仅首次安装且明确希望导入示例目录时启用 `initial_content`。升级保持关闭。
4. 检查部署 job、协调器阶段、HTTPS 健康和实际评测。超时或中断先查询 `status` 和私有 journal，按[恢复流程](production.md)明确选择 `recover`。不要自动重试另一个版本。

工作流不 checkout、不下载执行代码，不接受任意路径或命令。不会自动将运行中的 Compose 站点转成协调器站点。Compose 的 SQLite 数据也不会随 runner 注册而迁入 PostgreSQL。

部署 job 的外层上限配置为 360 分钟，以容纳最长 72 分钟的 GPU 完整启动，以及失败候选的原库恢复。各任务、启动和观察期限仍由协调器分别执行，不随 job 时长增加。GitHub 达到 job 上限会取消作业，届时保留原站点并先运行 `status`、再按原操作 `recover`，不要重新发布另一版本。[GitHub 超时语义](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idtimeout-minutes)。

## 作业没有启动时

| 表现 | 检查位置 |
| --- | --- |
| `skipped` | 是否从实际默认分支触发。仓库变量是否严格为字符串 `true` |
| 等待审批或分支被拒绝 | `production` environment 的保护、可用套餐和部署分支规则 |
| `Waiting for a runner` | runner 是否在线。四个标签是否齐全。runner 是否属于该仓库或可访问的组 |
| 控制器路径/权限失败 | 同一账户是否能执行上面的主机 `status` 命令。私有文件和固定环境是否准备好 |
| `status` 成功但网站不可用 | 它只读部署记录。继续检查代理、Web、worker、数据库及健康入口 |
| 应用或 WASI job 失败 | 打开失败步骤和报告处理实际错误。添加部署 runner 不会修复托管测试失败 |

runner 清单 API 需要相应 GitHub 权限。未认证查询返回 `401` 不能证明没有 runner。设计和验证范围见 [RFC-017](../rfcs/017-hosted-deployment-runner.md)。
