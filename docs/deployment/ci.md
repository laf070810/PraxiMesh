# GitHub CI 与部署 runner

**用 Compose 自部署，无需注册 GitHub runner。** 学员提交的代码由站点自己的评测进程（worker）运行。需要 CUDA 时，按 [PostgreSQL Compose 指南](compose-postgres.md)准备四镜像包和一张可独占的显卡。[SQLite 维护](compose.md) · [部署方式对照](README.md)

GitHub Actions 把工作流中的任务交给 runner。推送代码后，GitHub 托管的 CPU 节点就能检查应用和 WASI。想从 Actions 发布到使用 HTTPS 协调器的站点，再[准备专用部署节点](#部署主机需要准备什么)。

## 三种执行任务分别放在哪里

| 任务 | 当前入口 | 所需机器与权限 |
| --- | --- | --- |
| 应用检查、浏览器、Compose 与真实 WASI 验收 | [ci.yml](../../.github/workflows/ci.yml)、[wasi.yml](../../.github/workflows/wasi.yml) | GitHub 托管 `ubuntu-24.04`，无需自有 GPU 或生产配置 |
| 发布状态、激活与中断恢复 | [deploy.yml](../../.github/workflows/deploy.yml) | 专用 `self-hosted, linux, x64, praximesh-deploy` runner，访问预装协调器和目标站点配置 |
| 原生代码隔离验收 | [sandbox.yml](../../.github/workflows/sandbox.yml) | 可销毁的 `praximesh-judge` 节点。只运行已审查代码，当前仅为 gVisor Python 适配器检查 |

**部署节点**上的 `praximesh-deploy` 调用预装的协调器。即使发布 GPU 版本，显卡也由站点的 worker 使用。协调器已在独立站点验证过[单卡提交、升级、恢复和切回 CPU 版本](../acceptance-gpu-site.md#public-command-success)。

**隔离测试节点**上的 `praximesh-judge` 只检查可选的 [CPU Python gVisor 后端](gvisor.md)。手工触发后，它从默认分支检出指定提交，工作副本不保留 Git 凭据。为该节点选择受信的源码仓库或限制访问的 runner 组，将 `judge-acceptance` 环境限定到受保护的默认分支。部署配置和凭据留在部署节点。[GitHub 手工触发工作流](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) · [自托管 runner 的访问边界](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners)

## 如何查看检查结果

打开 [PraxiMesh 的 Actions 页面](https://github.com/laf070810/PraxiMesh/actions)，核对分支和提交 SHA。默认分支是 `main`。进入具体任务查看实际执行、跳过和失败的步骤。匿名 API 达到限额时也可以从网页查看。读取完整日志或下载制品可能需要登录有权限的账号。

- **应用检查**分别运行 SQLite 和 PostgreSQL 测试，其中一项失败时另一项仍会完成。浏览器任务用临时库里的合成 CUDA 成绩检查编辑器、私有历史、跨账号访问和报告目录。[编辑器验收](../editor.md#维护前端资源)
- **WASI 验收**先检查浏览器能否截图，再构建解释器、执行评测和部署演练。实际 CUDA 评测另在有显卡的站点进行。改动评测代码后，需要用对应版本的镜像重新验证。
- **部署验证**分两步。[临时 HTTPS 演练](production.md#full-deployment-validation)使用预装入口和模拟的工作流输入，执行真实的发布和恢复。验证 GitHub 的权限、审批和接单，还要在选定的部署节点上[运行部署工作流](#注册与首次接单)。[预装入口的实测结果](../acceptance-hosted-ci.md#installed-runner) · [旧工作流的本地实测](../acceptance-f-current.md#runner-upgrade)

[按提交查阅托管验收记录](../acceptance-hosted-ci.md) · [在本地运行检查](../../README.md#开发与检查) · [待验收事项](../requirements.md#remaining-gates)

<a id="查看后续提交及失败位置"></a>

## 如何定位失败

| 失败位置 | 先看什么 |
| --- | --- |
| pytest | `Report failed test locations` 从 JUnit 报告中提取最多十处测试位置。点击注释查看该次提交的文件、行号和函数。报告损坏或找不到对应源码时，直接查看失败步骤的日志。 |
| HTTPS 站点验收 | 查看调用检查的位置和失败的辅助函数。若浏览器在独立进程运行，注释也会标出测试模块。提交响应解析失败时，检查 HTTP 状态和响应类型。 |
| HTTPS 站点的做题流程和 NumPy 练习 | `browser_smoke.py` 和 `browser_numpy.py` 分别把失败行号写到本次验收的私有临时目录。若异常发生在辅助函数内，先看注释指向的调用行。若子进程提前退出，可能只显示模块第 1 行。[草稿检查的排查实例](../acceptance-hosted-ci.md#draft-https) |
| 关闭评测的本地浏览器流程 | 在 `Local browser journey, evaluation disabled` 查看 `Browser acceptance` 注释。启动器标出失败的步骤和子程序。编辑器检查还会标出具体断言及调用它的辅助函数。若只看到模块第 1 行，请查看该次运行的 `browser` 测试报告。 |
| CUDA 编辑器和私有成绩页 | 查看 `Browser acceptance` 注释。检查失败时，注释会指出经过源码核对的调用位置和辅助函数行号。若提示报告数量有误，检查 `BROWSER_ARTIFACTS` 指向的目录里是否恰好有一份 `px-gpu-results-*/result.json`。该项使用临时数据库，不需要显卡。 |
| Chromium | `Install Chromium system dependencies` 检查系统依赖，`Install pinned Chromium` 下载指定版本。两步都通过后，再看截图预检。 |

失败注释以 `${{ github.sha }}` 对应的源码为准。HTTPS 和浏览器检查还会比对工作区文件和提交内容。注释省略测试参数、异常正文、测试输出、请求数据、原始响应头和正文。[按注释复现失败的例子](../acceptance-hosted-ci.md#fractional-clock)

安装系统依赖时，`scripts/ci_install_diagnostics.py` 在内存中分析最多 4 MiB 的 Playwright 安装输出。注释只显示已知公共软件源和错误类别，便于区分网络、APT 索引、依赖、签名、锁、空间和权限问题。脚本保留原退出码和任务日志，不另存或上传日志，也不自动重试、换源或跳过安装。

## 先选择 runner 的权限边界

当前应用仓库公开。**推荐将部署工作流放在独立的私有运维仓库，仅受信维护者可写。部署 runner 只注册到该仓库。** 保持应用 PR 和构建任务在托管 runner 上。运维仓库使用审查过的 `deploy.yml`，固定控制器与发布包仍留在部署主机。

也可以使用组织级 runner，并在服务端实际限制可访问仓库及选定工作流/分支。先确认组织和套餐支持这些限制。自定义 `praximesh-deploy` 标签只负责路由。`deploy.yml` 的默认分支条件和 `production` environment 只约束这个 job，不能阻止另一个工作流直接使用同一 runner。不要将带生产凭证或共享 Docker socket 的长期 runner 直接暴露给公开仓库的 PR 执行入口。[GitHub runner 访问策略](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access)

GitHub 对私有仓库的 environment、分支保护和必需审核人功能有套餐限制。私有仓库不能直接照搬公开仓库的设置。若所选仓库无法满足保护要求，保留主机上的手工协调器入口，先完成应用 CI。不要删掉工作流的保护条件来绕过。参见 [GitHub environment 支持范围](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)。

<a id="installed-runner"></a>

## 部署主机需要准备什么

按[生产部署手册](production.md)先完成独立站点的初始化、代理与服务监管。部署 runner 不需要 GPU，也不需要构建 CUDA。当前工作流使用固定路径：

| 路径 | 用途 |
| --- | --- |
| `/srv/praximesh/controller/` | 经过审查的控制器源码及固定 `.venv`。runner 不在线更新依赖 |
| `/srv/praximesh/controller/scripts/deploy_runner.py` | 接收 GitHub 的操作选项，核对后执行同目录的 `deploy.py` |
| `/srv/praximesh/config.json` | 私有配置和凭证，权限 `0600` |
| `/srv/praximesh/state/` | 私有部署记录、锁、代理状态与诊断 |
| `/srv/praximesh/releases/<SHA-256>/` | 已验证的 `release.json`、`source.tar.gz`、`images.tar` |

runner 账户需要读取固定控制器、配置和制品，操作本实例状态目录，并有维护该实例所需的 Docker/代理权限。它不得共享科研任务、学员执行器或其他业务的配置与 Docker daemon。Docker 管理权限属于目标实例的高权限运维能力，普通 PR job 不应获得它。

**从旧工作流升级时，先更新主机，再更新运维仓库。** 请把审查过的控制器和 [`deploy_runner.py`](../../scripts/deploy_runner.py) 一起装好。新版工作流在主机上找不到入口时会失败。只使用 Compose 或手动调用 `deploy.py` 的站点不需要部署 runner。

先在主机上用 runner 账户检查文件，再读取已有的部署状态。

```sh
test -r /srv/praximesh/controller/scripts/deploy_runner.py &&
  /srv/praximesh/controller/.venv/bin/python -IB \
  /srv/praximesh/controller/scripts/deploy.py \
  --config /srv/praximesh/config.json \
  --state /srv/praximesh/state status
```

命令读取已有部署记录，显示实例、阶段、当前代、发布摘要和 GPU 节点绑定阶段。执行时无需连接数据库或启动容器。请核对实例名和发布摘要，再从实际站点地址检查健康状态。

若看到 `initialized` 但实例名为空，请检查状态目录是否正确，并更新主机上的控制器。旧版即使找不到记录也可能返回成功。新版[状态查询](production.md#deployment-status)不会创建目录或锁，缺少记录时返回非零退出码。原先用空目录测试 runner 的脚本，请改用已经完成初始化的独立测试站。

## 注册与首次接单

1. 在选定的运维仓库进入 **Settings → Actions → Runners → New self-hosted runner**，选择 Linux x64。使用 GitHub 页面当次提供的下载地址、摘要和注册命令，不把注册令牌写入仓库、日志或聊天。[官方注册步骤](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
2. 在专用账户/节点安装 runner，配置标签 `praximesh-deploy`，保留默认 `self-hosted`、`linux`、`x64` 标签。注册到选定的运维仓库，保持其写权限仅限受信维护者。根据目标主机的服务管理方式配置常驻运行。注册令牌有效期只有一小时。
3. 配置该仓库默认分支保护以及 `production` environment：允许实际默认分支，按套餐可用能力设置审核要求。工作流使用仓库默认分支表达式，支持 `main`，无需改成 `master`。
4. 将 `PRAXIMESH_DEPLOY_ENABLED=true` 设置为**仓库级 Actions variable**。job 的 `if` 在进入 environment 前判断，因此不要只把它放在 environment variables 中。
5. 在 Actions 手工运行 **Activate a reviewed release**，选择默认操作 `status`，摘要留空，初始题库保持关闭。核对接单节点、实例、阶段及摘要，应与主机上查询的结果相符。

[GitHub 的条件表达式比较字符串时忽略大小写](https://docs.github.com/en/actions/reference/workflows-and-actions/expressions#operators)。即使 job 已经派发，预装入口仍会逐字核对分支和启用开关。假设默认分支为 `main`，从 `Main` 触发或将开关写成 `True` 都无法执行控制器。入口检查发生在接单后，仍需按[权限边界](#先选择-runner-的权限边界)限制能使用该节点的仓库和工作流。

runner 只需主动连接 GitHub。无需为 runner 额外开放入站控制端口。服务运行状态显示在线/空闲后才能接单。网络要求见 [GitHub 自托管 runner 说明](https://docs.github.com/en/actions/reference/runners/self-hosted-runners)。

## 发布与恢复

| 操作 | `release_sha256` | `initial_content` |
| --- | --- | --- |
| `status` 查询已记录的状态 | 留空 | 关闭 |
| `apply` 首次发布 | 核对过的清单摘要 | 只有希望导入示例题库时才开启 |
| `apply` 升级 | 新版本的清单摘要 | 关闭，保留原目录 |
| `recover` 恢复原操作 | 留空，目标版本由站点记录决定 | 关闭 |

1. 在受信默认分支上找到通过 WASI 检查的提交，核对 SHA，下载该次运行的 `immutable-release`。这是 CPU 包，工作流保留七天。PR 检查跳过这项上传。若制品已过期，请重新构建并验证。需要 CUDA 时，另行准备[四镜像包](releases.md#gpu-release)。
2. 发布审核通过后，将三个文件传到部署主机上以摘要命名的目录。使用[发布校验命令](releases.md)核对独立确认的 `release.json` SHA-256。
3. 明确选择 `apply`，输入 64 位小写十六进制摘要。仅首次安装且明确希望导入示例目录时启用 `initial_content`。升级保持关闭。
4. 检查部署 job、协调器阶段、HTTPS 健康和实际评测。超时或中断先查询 `status` 和私有 journal，按[恢复流程](production.md)明确选择 `recover`。不要自动重试另一个版本。

工作流不 checkout、不下载执行代码，不接受任意路径或命令。不会自动将运行中的 Compose 站点转成协调器站点。Compose 的 SQLite 数据也不会随 runner 注册而迁入 PostgreSQL。

部署 job 的外层上限配置为 360 分钟，以容纳最长 72 分钟的 GPU 完整启动，以及失败候选的原库恢复。各任务、启动和观察期限仍由协调器分别执行，不随 job 时长增加。GitHub 达到 job 上限会取消作业，届时保留原站点并先运行 `status`、再按原操作 `recover`，不要重新发布另一版本。[GitHub 超时语义](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idtimeout-minutes)。

## 作业没有启动时

| 表现 | 检查位置 |
| --- | --- |
| `skipped` 或入口拒绝执行 | 是否从实际默认分支手动触发。仓库变量是否为小写 `true`。核对操作与上表中的两个输入 |
| 等待审批或分支被拒绝 | `production` environment 的保护、可用套餐和部署分支规则 |
| `Waiting for a runner` | runner 是否在线。四个标签是否齐全。runner 是否属于该仓库或可访问的组 |
| 控制器路径/权限失败 | 同一账户是否能执行上面的主机 `status` 命令。私有文件和固定环境是否准备好 |
| `status` 找不到部署记录 | 确认原挂载、目录、锁和记录是否齐全。已有站点先找回原记录，只有新站需要初次 `init` |
| `status` 成功但网站不可用 | 如果仅完成初始化，检查维护页。已有活动版本时，检查代理、Web、worker、数据库及健康入口 |
| 应用或 WASI job 失败 | 打开失败步骤和报告处理实际错误。添加部署 runner 不会修复托管测试失败 |

runner 清单 API 需要相应 GitHub 权限。未认证查询返回 `401` 不能证明没有 runner。设计和验证范围见 [RFC-017](../rfcs/017-hosted-deployment-runner.md)。
