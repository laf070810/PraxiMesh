# 部署指南：选方案、启动与维护

部署操作说明统一维护在本目录。先根据下表选择一种方式，再沿对应手册执行。所有命令默认在仓库根目录运行。

## 选哪种方式

| 你要做什么 | 选择 | 启动、数据与维护 |
| --- | --- | --- |
| 用服务器 IP 做题，尽快体验 CPU 评测或本地 AI | [默认 Docker Compose](compose.md) | 仓库根目录执行 `docker compose up --build -d`。Web 和 CPU worker 共用 SQLite 命名卷，本地 AI 使用可选覆盖文件。 |
| 在独占单卡上一起运行 CUDA、CPU 评测和本地 AI，或单独使用 PostgreSQL | [固定版本 PostgreSQL Compose](compose-postgres.md) | 取得推荐包或[从源码自建](releases.md#self-build)后，运行 `scripts/start_compose.py`，可选 `--gpu 完整UUID` 和 `--ai`。Web 默认监听 `0.0.0.0:8000`。使用独立 PostgreSQL 卷和私有安装目录。已有站点可先演练迁移，再按[维护窗口与版本切换](compose-postgres.md#apply-release)升级。 |
| 运维有域名、HTTPS、可控升级和故障恢复的长期站点 | [PostgreSQL/HTTPS 发布协调器](production.md) | Caddy、固定镜像与分权数据库。`apply` 安装或切换版本，`recover` 处理发布中断。GPU 使用原节点绑定和四镜像包，AI 可连接 HTTPS 服务。 |
| 修改页面、课程或评测代码 | [源码开发环境](#development) | 在独立 uv 环境启动 Django，默认使用回环地址和开发 SQLite 数据库。评测器、模型按开发需要配置。 |

这四种入口使用同一套账号、内容版本、学习记录和社区功能。当前源码的新安装提供 27 道 CPU 题和 2 道 CUDA 题，含 NumPy Attention。较早的冻结包保留各自的初始目录。CPU 与 GPU 分别报告可用性，可通过 `/health/` 的 `evaluation` 和 `gpu_evaluation` 查看。相应 worker 完成完整检查后，网站才接受该类评测。当前硬件、升级与 Compose 验收范围见[需求追踪](../requirements.md)。

只想在自己的编辑器里练习，可以使用[无设备 CUDA 编译](local-compiler.md)或[单卡公开样例](local-gpu.md)。给已有 PostgreSQL 站点接入专用 GPU 节点，参阅[容器 worker 手册](container-gpu-worker.md)。维护评测器时，再按改动选择[宿主 worker](gpu.md#gpu-worker)和[单卡检查](gpu.md#validation-options)。构建或分发匹配的 Web、CPU worker、GPU worker 与任务镜像，使用[冻结发布包](releases.md#gpu-release)。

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
4. 按[用户级 systemd 服务](production.md#systemd-services)启动代理，通过 `apply` 安装或升级，首次导入示例内容才加 `--initial-content`。
5. 首次发布后启用维护定时器，安排异机备份和恢复演练。中断时使用同一配置、状态目录的 `status` / `recover`。

协调器在维护窗口排空任务、备份/恢复到候选库、迁移、验证真实正确与错误提交，再开放服务。升级期间会返回维护页；候选可能接收用户写入后，恢复保留当前库，避免回退旧快照丢失新写入或恢复已删除账号。

一键启动工具按 Docker 镜像存储和所选评测类型为新站选择推荐包。发布记录列出四种包的目录、摘要、CPU 版旧站升级结果，以及 CUDA 版在真实单卡上的评测和恢复情况。CPU 与 CUDA 的可用状态可从站点健康接口查询。[推荐版本与实测范围](../acceptance-compose-postgres.md#current-package) · [评测状态与运维指标](operations.md#problem-readiness)

GitHub 托管 runner 已运行应用与 WASI 检查。从 GitHub 操作长期站点时，还需要在受信运维仓库接入专用部署 runner，并在目标主机验证证书续期、容量及常驻服务。公开运营和项目许可证由维护者后续确定。[CI 与部署 runner](ci.md) · [长期站点待验收事项](../requirements.md#remaining-gates)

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
| Compose 内置 CPU 模型 | 想直接体验 AI，当前没有模型服务 | 默认 SQLite 站点选择 `compose.ai.yaml`，固定版本 PostgreSQL 站点在启动命令加 `--ai`。首次构建下载约 640 MB 的 Qwen 模型，站点自动生成私有令牌。[固定版本启动示例](compose-postgres.md#full-site) |
| 已有 HTTPS 模型服务 | 已有组织服务，或需要自行选择模型及资源 | 默认 SQLite Compose 使用私有 `.env`。HTTPS 发布协调器在首次 `init` 前配置 `application.coaching`，源码部署使用 Web 环境变量。[模型配置字段](ai.md) |

本地小模型的能力有限，输出可能错误。所有 AI 提示都先预览、再由用户确认发送，源码默认不发送；AI 没有正式评分权限。`local_coaching_server.py` 是有时限的模型验收工具，不是常驻生产模型服务。

<a id="catalog-translations"></a>

## 给已有站点补充英文内容

当前源码和推荐包的新站点有 63 个双语知识节点和 29 道双语题，含 CUDA 矩阵乘法优化路径及分块教程。固定包 `dfde1c5` 有 61 个双语节点和同样的 29 道题。已安装 `1333890` 的默认目录原含 25 个节点、11 道题的英文译文。在包含新增译文的源码目录中执行下列命令，即可为现有题目和学习路径补齐英文。运维人员应按本机目录选择文件。完整基础目录使用 `en-paths.json`，已发布两道 CUDA 题的站点还可使用 `candidates/cuda-en.json`。[文件与源内容对照](../localization.md)

**固定版本 PostgreSQL Compose** 使用原安装的启动脚本。将 `SITE` 指向该站点的私有安装目录，在仓库根目录运行：

```sh
SITE=/absolute/path/to/existing-installation
sh "$SITE/compose.sh" run --rm --no-deps -T \
  --volume "$PWD/content:/translations:ro" bootstrap \
  python - en-paths.json candidates/cuda-en.json < scripts/compose_translations.py
```

命令通过站点原有的初始化服务检查数据库身份和权限，同一事务验证并写入所选文件，每条译文都须匹配已存在的源版本。输出 `{"nodes": 36, "problems": 18}` 表示这两个包中的全部条目已处理。任一包校验失败时整批回滚，可以修正选择后重试。服务可继续运行。浏览器切为 English 后，可在 Learn 搜索 `Indexing GPU threads`，或在 Practice 打开矩阵乘法题。

**默认 SQLite Compose** 沿用原项目和卷，每次导入一个包。若原部署启用了 AI，两条命令均使用原来的 Compose 文件组合。

```sh
docker compose run --rm --no-deps -T --volume "$PWD/content:/translations:ro" \
  web python -m core.selfhost manage translation_import /translations/en-paths.json
docker compose run --rm --no-deps -T --volume "$PWD/content:/translations:ro" \
  web python -m core.selfhost manage translation_import /translations/candidates/cuda-en.json
```

**源码部署** 在原数据库 owner 的环境运行 `python manage.py translation_import content/en-paths.json`，已有 CUDA 内容时对 `content/candidates/cuda-en.json` 再运行一次。每个文件独立成事务。已有站点补译文只需使用这些入口；全量 `content_import` 会重新发布目录并撤回包中缺席的官方条目。

## 更新、迁移与容易混淆的地方

| 操作或疑问 | 应采用的路径 |
| --- | --- |
| SQLite Compose 重建或恢复 | 使用原卷重建见[数据与更新](compose.md#数据停止与更新)。从备份恢复已有账号、会话与历史成绩，见[停机备份与独立恢复](compose.md#sqlite-backup)。 |
| 给已有 Compose 加本地 AI | 沿用原项目/卷，改用带 `compose.ai.yaml` 的组合；新增模型服务和令牌卷，共用原账号及数据 |
| 发布协调器升级 | 使用新的已验证制品、匹配的控制器以及原配置/状态，执行 `apply`，不加 `--initial-content` |
| PostgreSQL Compose 站点换卡 | 在维护窗口用 [`switch-gpu --gpu`](compose-postgres.md#switch-gpu) 选择本机另一张空闲卡。使用当前版本和原访问地址，切换前备份，切换后重新验证评测。 |
| 共享主机的原卡被其他作业使用 | 初装可以[等待空闲](compose-postgres.md#wait-for-gpu)。已上线的站点若 GPU worker 已退出、没有 GPU 任务和预约，可[只恢复原 GPU worker](compose-postgres.md#idle-worker-restart)。仍有预约时按[原任务恢复](compose-postgres.md#gpu-worker-recovery)排查。 |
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
| 原 PostgreSQL 主机不可用，在另一套 Docker 演练恢复 | [准备私有恢复文件与恢复数据库副本](compose-postgres.md#portable-recovery) |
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

实际交付结果另见 [Compose 验收](../acceptance-compose.md)和 [10 月 24 日题目反馈版的发布与升级验收](../acceptance-f.md)。历史记录保留当次版本与范围，不能代替新主机或新制品的检查。
