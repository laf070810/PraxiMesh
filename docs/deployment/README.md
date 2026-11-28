# 部署指南：选方案、启动与维护

部署操作说明统一维护在本目录。先根据下表选择一种方式，再沿对应手册执行。所有命令默认在仓库根目录运行。

## 选哪种方式

| 方式 | 适用场景 | 组成与数据 | 真实评测与 AI | 操作入口 |
| --- | --- | --- | --- | --- |
| **Docker Compose 单机自部署** | 自己使用、内网体验或小规模使用，希望少配置、通过服务器 IP 做题 | Web + worker；SQLite 命名卷；默认 HTTP `0.0.0.0:8000` | 默认七种 CPU/WASI 评测；可选本地 CPU 模型或已有 HTTPS 模型服务 | [Compose 完整操作](compose.md) |
| **PostgreSQL Compose 固定版本** | 需要独立 PostgreSQL，或准备在独占单卡上验收 GPU 与本地 AI 组合 | PostgreSQL + 初始化服务 + Web + CPU worker；可选 GPU worker、CPU tutor；默认 HTTP `0.0.0.0:8000` | CPU/AI 启动与重建通过；GPU 首次启动和两题 API 通过，重建仍待复验；跨版本维护未交付 | [准备、启动与数据边界](compose-postgres.md) |
| **发布协调器单机部署** | 需要域名/HTTPS、PostgreSQL、分离数据库权限、受控升级和失败恢复的长期站点 | Caddy + 固定 Web/worker 镜像 + PostgreSQL；私有配置、部署状态与备份 | CPU/GPU worker 各自通过完整检查后开放；GPU 需原节点绑定和四镜像包；AI 使用已配置的 HTTPS 服务 | [生产部署完整操作](production.md) |
| **源码开发环境** | 修改应用、调试页面、编写内容或开发评测器 | Python/uv + Django 开发服务器；默认仓库内 SQLite；回环访问 | 默认不启动评测或 AI；按需单独配置 WASI worker 和模型 | [下方源码开发](#development) |
| **本地 CUDA 编译工具** | 用自己的编辑器写 CUDA，需要编译检查且不占 GPU | 私有 rootless Docker + 固定 gVisor/NVRTC 镜像；独立状态目录 | 只编译，不运行样例；不需要网站或数据库 | [构建、使用与恢复](local-compiler.md) |
| **本地 GPU 公开样例** | 已获独占单卡，在自己的编辑器中调试公开 CUDA 样例 | 私有 rootless Docker + 固定控制/任务镜像；原物理状态；无需网站或数据库 | 两轮完整启动与公开样例已实测；每次重新检查，仅返回非正式公开结果 | [构建、首次绑定、运行与恢复](local-gpu.md) |
| **GPU 宿主 worker（开发验收）** | 已获得独占单卡、准备验证完整 CUDA 控制流程 | 普通用户 systemd + RootlessKit/Podman/runsc；持久私有目录与同一应用数据库 | 每次启动完整检查；新 CUDA 路径尚未验收，网站 GPU 提交关闭 | [配置与生命周期](gpu.md#gpu-worker) |
| **GPU 容器 worker（单独接入）** | 已有 PostgreSQL，需单独管理 GPU 节点 | 原私有 rootless Docker、锁/journal、数据库网络；固定四镜像发布包 | 协调器及新 Compose 的首次硬件启动已有实测；仍须为自己的原配置完成全部检查 | [构建、配置和 Compose](container-gpu-worker.md)、[统一发布包](releases.md#gpu-release) |

**想直接做 CPU 题，选默认 Compose；需要 GPU 与本地 AI 组合，按 PostgreSQL Compose 准备。** 后者的 GPU 重建和跨版本维护仍在验收。需要 HTTPS、受控升级和失败恢复时，选择发布协调器；这些都是单主机方案，没有交付多机高可用部署。

前四种方式沿用同一套账号、内容版本、学习、社区、组织、项目和挑战功能，主要差别在服务启动、数据存储、网络配置与升级保障。默认七种评测使用 CPU/WASI；容器 GPU 的正式提交及协调器发布已有实测，操作见[生产 GPU 入口](production.md#gpu-release)。使用新版本初始化的目录包含 CUDA 路径和两道题。GPU 提交需要配置允许的设备且对应 worker 就绪。独立 GPU Compose worker 使用 PostgreSQL，不能直接挂入默认 SQLite 单机方案的数据卷。

需要保存或分发匹配的 Web、CPU worker、GPU worker 和任务镜像时，使用[四镜像发布包](releases.md#gpu-release)。它提供统一构建、校验与导入；协调器可先完成[原 GPU 节点绑定](container-gpu-worker.md#coordinator-binding)。[整站发布与恢复](container-gpu-worker.md#whole-site-release)已接入同一公共 `apply/recover`；两镜像包用于 CPU，四镜像包用于已绑定的 GPU 节点。

GPU 0 已通过[两轮完整启动与本地公开样例](../acceptance-gpu0-startup.md)，网站两题正式 Submit、队列、升级和公共命令也已通过[独立站点验收](../acceptance-gpu-site.md#public-command-success)。准备执行节点或排障时使用 [GPU 单卡环境检查](gpu.md#重放单卡环境检查)及[内核组件检查](gpu.md#重放内核正确性检查)。显卡被占用时，可按 [GPU 指南的检查入口表](gpu.md#validation-options)选择控制链、离线 runsc、异常恢复、可信容器监督、容器内 runsc 或[控制端 UID/锁映射检查](gpu.md#container-controller)；它们只运行固定 CPU 程序，尚不能作为接收学员提交的 GPU 部署方案。

[单卡设备节点检查](gpu.md#container-device-nodes)属于需要明确授权的真实设备接入，即使固定程序只读取节点信息也不能当作无设备 CPU 检查。该组件已在限定版本上实测；它不是 GPU Compose 的启动命令。

## Compose：直接做题和使用可选 AI

[PostgreSQL/GPU Compose](compose-postgres.md)另有独立数据库和固定版本准备流程。以下是配置较少的默认 SQLite 方案；两者的数据卷互不通用。

在 Linux x86_64 主机准备 Docker Engine、Docker Compose 和构建时可用的下载网络。无需宿主 Python、预先构建的 WASI 或模型服务。基础运行建议预留 3 GiB 可用内存，带本地 AI 建议 6 GiB；首次构建还需额外磁盘、下载及编译时间。

```sh
# Web + 真实 CPU 评测
docker compose up --build -d

# Web + 真实 CPU 评测 + 本地 CPU AI，选择这一组合时执行本行
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
```

打开 `http://服务器IP:8000`。注册后进入 Practice →「只累加正数」，运行公开样例，再正式提交。Web 先就绪，worker 完成隔离检查后才接受评测；`/health/` 中的 `evaluation` 应为 `available`。使用 AI 时，后续 `ps`、`logs`、`stop`、`down` 和 `up` 都沿用这两个 `-f` 参数。

首次初始化会导入示例目录；已有数据库只迁移，不重新导入。账号、会话、草稿和成绩保存在 `app-data` 卷；模型令牌另存在 `ai-credentials` 卷。`down` 保留数据，`down -v` 会删除卷。

端口/代理配置、服务管理、模型接入、备份更新及排障见 [Compose 完整操作](compose.md)。当前默认 Compose 是 SQLite/HTTP 配置，启动器拒绝 production 模式及 `DATABASE_URL`；给它添加 PostgreSQL 连接变量不能完成生产部署转换。

## 发布协调器：PostgreSQL、HTTPS 与受控升级

这一方案适合愿意维护专用主机、数据库、域名、配置密钥、备份及服务监管的部署者。当前没有对应的一键生产 Compose 文件，安装入口是 `scripts/deploy.py`。

完整顺序在 [生产部署手册](production.md)：

1. 准备经过审查的控制器及锁定 Python 环境、Caddy、专用 PostgreSQL 和网络。
2. 获得经验证的发布目录及独立确认的摘要；目录包含 `release.json`、`source.tar.gz`、`images.tar`。自行制作时再读[发布包构建](releases.md)。
3. 首次 `init` 前填写私有配置，包括域名/HTTPS、数据库凭证、应用密钥、是否开放注册及可选 AI；初始化后配置受摘要约束。
4. 启动受监管的代理，通过 `apply` 安装或升级，首次导入示例内容才加 `--initial-content`。
5. 持续监控并安排维护、异机备份和恢复演练。中断时使用同一配置、状态目录的 `status` / `recover`。

协调器在维护窗口排空任务、备份/恢复到候选库、迁移、验证真实正确与错误提交，再开放服务。升级期间会返回维护页；候选可能接收用户写入后，恢复保留当前库，避免回退旧快照丢失新写入或恢复已删除账号。

固定镜像与本地 HTTPS 升级已有验收记录；目标主机的公有证书续期、容量和服务监管仍需现场验证。提交 `2f2c9b0` 的[GitHub 应用与 WASI 工作流](ci.md)已通过，专用部署 runner 和目标站点仍需单独接入、验收；公开运营及项目许可证尚待维护者决定，范围见[需求追踪](../requirements.md)。

<a id="development"></a>

## 源码开发：修改代码与内容

在独立的 Linux x86_64 开发环境准备 uv；仓库锁定 Python 3.11 及依赖。以下初始化命令用于**新的开发数据库**：

```sh
uv sync --frozen
.venv/bin/python manage.py migrate
.venv/bin/python manage.py content_check
.venv/bin/python manage.py content_import --translations content/en.json
.venv/bin/python manage.py project_import content/projects.json
.venv/bin/python manage.py challenge_import content/challenges.json
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

打开 `http://127.0.0.1:8000`。数据库默认是仓库内的 `db.sqlite3`，与 Compose 的命名卷分开；开发服务器仅用于回环访问。已有服务使用固定虚拟环境，不对它运行 `uv sync` 或可能隐式同步依赖的命令。

默认可浏览、编辑和保存草稿。需要真实评测时按 [WASI 构建与本地判题](wasi.md)配置可信 bundle、摘要和检查记录，在同一开发数据库上启动 Web 与独立 worker。模型按 [AI 配置](ai.md)启用；单独启动开发 Web 不会自动启动这两个服务。

`content_import` 会撤回官方全量包中缺失的内容，是明确的内容发布动作；已有站点不可用示例包覆盖自有目录。示例挑战使用固定的 2026 年 UTC 时间窗口，过期不会自动延期。内容维护见[内容规范](../content.md)和[挑战指南](../challenges.md)，测试与贡献见 [CONTRIBUTING](../../CONTRIBUTING.md)。

## AI 如何选择

| 选择 | 何时使用 | 支持范围与配置位置 |
| --- | --- | --- |
| 不启用模型 | 只需要真实练习、作者提示和规则学习计划 | 默认状态，不影响正式评测 |
| Compose 内置 CPU 模型 | 想直接体验 AI，当前没有模型服务 | 选择 `compose.ai.yaml`；额外下载约 640 MB 的固定 Qwen 模型，自动生成私有令牌，不开放模型端口 |
| 已有 HTTPS 模型服务 | 已有组织服务，或需要自行选择模型及资源 | Compose 在私有 `.env` 配置；协调器在首次 `init` 前配置 `application.coaching`；源码开发使用 Web 环境变量。详见 [AI 配置](ai.md) |

本地小模型的能力有限，输出可能错误。所有 AI 提示都先预览、再由用户确认发送，源码默认不发送；AI 没有正式评分权限。`local_coaching_server.py` 是有时限的模型验收工具，不是常驻生产模型服务。

## 更新、迁移与容易混淆的地方

| 操作或疑问 | 应采用的路径 |
| --- | --- |
| Compose 重建、旧页面体验版升级 | 保持原项目名、配置及数据卷，排空、停服务、备份后重建；已有内容不重导，见 [Compose 数据与更新](compose.md#数据停止与更新) |
| 给已有 Compose 加本地 AI | 沿用原项目/卷，改用带 `compose.ai.yaml` 的组合；新增模型服务和令牌卷，共用原账号及数据 |
| 发布协调器升级 | 使用新的已验证制品、匹配的控制器以及原配置/状态，执行 `apply`，不加 `--initial-content` |
| 从 SQLite 改到 PostgreSQL | 当前没有一键跨数据库迁移工具；单独设计并验证数据迁移。源码数据库、Compose 卷和协调器代际库不会自动互相导入 |
| 只运行 `docker build` 或 `release.py load` | 分别完成镜像构建或导入；不会自动启动完整服务、迁移数据库或激活站点 |
| 运行 `*acceptance.py` | 在可销毁环境做验证，脚本会清理自有服务和数据；日常站点应使用对应安装入口 |
| 配好 Git 远端后是否还要部署 runner | 应用/WASI CI 使用托管 runner；只有自动操作发布协调器时才需专用部署 runner，见 [CI 接入](ci.md) |
| 添加 GPU 或 Actions runner 后能否评测 CUDA | 还需持续独占单卡、匹配制品、原节点绑定和每次完整启动；操作见[生产 GPU 入口](production.md#gpu-release)，环境准备见 [GPU 指南](gpu.md) |
| WASI、gVisor 是其他部署套餐吗 | 它们是代码执行后端。默认 CPU 入口使用 WASI，GPU 容器路径使用已实测的 gVisor；仅安装运行时不会开放 GPU 提交 |
| 页面能打开但不能评测 | 先看 `/health/` 的 `evaluation` 和 worker 日志，再按[排障手册](operations.md)检查探针、心跳、暂停和额度 |

## 按任务查阅

| 任务 | 操作入口 |
| --- | --- |
| Compose 的完整生命周期 | [compose.md](compose.md) |
| PostgreSQL/HTTPS 安装、发布、升级与中断恢复 | [production.md](production.md) |
| 监控、排障、数据库备份与恢复演练 | [operations.md](operations.md) |
| 制作、校验和导入不可变发布包 | [releases.md](releases.md) |
| 接入 GitHub CI、部署 runner 和检查作业等待原因 | [ci.md](ci.md) |
| 准备 GPU 评测节点、修复 rootless CPU 委派与安排实现 | [gpu.md](gpu.md)、[生产 GPU 入口](production.md#gpu-release) |
| 单独构建 WASI 或开发执行后端 | [wasi.md](wasi.md) |
| 研究尚未验收的 gVisor 后端 | [gvisor.md](gvisor.md)，不作为已交付部署方案 |
| 已有模型接入、协议限制及模型验证 | [ai.md](ai.md) |
| 重放临时 HTTPS 验收 | [validation.md](validation.md) |

实际交付结果另见 [Compose 验收](../acceptance-compose.md)和 [F 发布与升级验收](../acceptance-f.md)。历史记录保留当次版本与范围，不能代替新主机或新制品的检查。
