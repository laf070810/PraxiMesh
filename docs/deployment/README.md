# 部署指南

只想先做几道题，选默认 Compose。要在同一站点使用 CUDA、NumPy 和本地 AI，选 PostgreSQL Compose。两者都能直接用服务器 IP 访问。下面的命令默认在仓库根目录执行。

## 选哪种方式

| 场景 | 使用方式 | 怎样启动 |
| --- | --- | --- |
| 个人或小组练习，使用 CPU 评测 | [SQLite Compose](compose.md) | `docker compose up --build -d`。需要本地 AI 时加上[模型配置文件](#ai-如何选择)。 |
| 使用 PostgreSQL，按需启用单卡 CUDA 或本地 AI | [PostgreSQL Compose](compose-postgres.md) | 准备推荐包或[自己构建](releases.md#self-build)，再用 `scripts/start_compose.py` 启动。见[单卡完整示例](compose-postgres.md#full-site)。 |
| 有域名和 HTTPS，需要安排发布窗口、故障恢复和证书续期 | [PostgreSQL 与发布协调器](production.md) | 用 `scripts/deploy.py apply` 安装或升级。发布中断时用 `recover` 恢复。 |
| 开发页面、编写内容或调试评测 | [源码开发](#development) | 在独立的 uv 环境运行 Django，默认只监听本机，评测和 AI 默认关闭。 |

四种方式提供相同的账号和学习功能，各自维护独立的数据库。切换部署方式前要单独迁移数据。已有站点请从[更新和迁移](#更新迁移与容易混淆的地方)开始。

<a id="catalog-versions"></a>

## 新站能学哪些内容

如果想马上试最新的教程，可以用当前源码执行 `docker compose up --build -d`。需要可重复安装的版本时，按[评测类型和 Docker 镜像存储](../acceptance-compose-postgres.md#current-package)选固定包。

| 新站使用的版本 | 知识节点 / 学习路径 | CPU 题 / CUDA 题 | 适合的场景 |
| --- | --- | --- | --- |
| 当前源码 | 151 / 18 | 58 / 2 | 有[图像处理课程](../image-edges.md)和 13 个互动示例。导出的[双语手册](../concept-map.md#practice-book)另附公开样例、提示和起始代码 |
| PostgreSQL Compose 的 CPU 推荐包 `61692c5` | 140 / 17 | 54 / 2 | 包括[探测车](../rover.md)、[分页实验](../virtual-memory.md)和[HTTP 便签服务](../http-notes.md)。可以翻看[练习日历](../editor.md#practice-calendar)、[继续个人计划](../coaching.md#plan-progress)或导出带路径的双语手册 |
| PostgreSQL Compose 的单卡推荐包 `61692c5` | 140 / 17 | 54 / 2 | 与 CPU 版共用同一套课程，还可以提交向量加法和矩阵乘法，比较[两种 CUDA 实现的用时](../acceptance-compose-postgres.md#rover-cuda) |

题数按新安装时导入的目录统计。只用 CPU 的站点能读 CUDA 题和保存草稿。要实际提交 CUDA 代码，需启用单卡评测。已有站点保留原目录，可以在升级应用后[单独添加课程或挑战](#add-lessons)。

<a id="custom-case"></a>

### 升级到支持网页自测的版本

[网页自测](../editor.md#custom-case)随应用提供，已有 CPU 题无需重新导入。首次升级到含 `core.0007_custom_case` 的版本会给提交表增加一列。原来的提交保留空值。备份和个人导出以后也会包含学员的自测输入。

按本站原有方式备份并升级应用。Web 和 CPU 评测进程使用同版代码，重新执行[隔离检查](wasi.md#numpy)。这次共享的模型和队列代码也改变了 GPU 执行环境摘要。单卡安装请使用同一发布包的整套镜像，按[单卡指南](gpu.md)重新验证。已有单卡推荐包的功能范围以对应的发布记录为准。

## 需要哪些权限

下表按 Linux x86_64 主机说明。已安装工具、具备相应权限后，日常命令都可以用部署账号运行。首次安装 Docker、委派 CPU 和内存控制器、安装驱动或配置开机服务时，可能需要主机管理员协助。

| 方式 | 主机需要准备什么 | 哪些权限要先检查 |
| --- | --- | --- |
| SQLite Compose | Docker Engine、Compose 和构建时的网络连接 | 部署账号可用 Docker。基本启动无需主机 Python，执行备份脚本时需要 Python。 |
| PostgreSQL Compose | 独立 Python 环境、私有 rootless Docker、Compose 和匹配的发布包 | 用户级 cgroup 的 CPU、内存限制能生效。启用 CUDA 还需要相应驱动和能独占的显卡。 |
| 发布协调器 | 专用部署账号、Python、Docker、PostgreSQL 17 容器、Caddy、证书和网络配置 | 账号可访问专用 Docker socket，能写入私有状态目录、管理站点进程。数据库所有者、Web 和评测进程分别授权。 |
| 源码开发 | uv、仓库锁定的 Python 和依赖 | 只运行 Django 和 SQLite 无需 root 或 Docker。评测、浏览器和 PostgreSQL 测试各有额外要求。 |

GitHub 部署 runner 只在从 GitHub 派发部署操作时用到。日常自部署直接在主机操作。遇到评测进程（worker）启动失败，可先看[故障排查](operations.md)和 [CPU 控制器检查](operations.md#rootless-cpu)。

## 数据库和备份在哪里

Docker 的命名卷由所连接的 Docker 引擎管理。安装目录、源码目录和数据卷是三个不同的位置。仅复制仓库或站点配置不会备份卷内的数据。

| 方式 | 在线数据 | 备份放在哪里 |
| --- | --- | --- |
| SQLite Compose | `app-data` 卷中的 `/data/praximesh.sqlite3`。启用本地 AI 后另有 `ai-credentials` 卷。 | [停机备份](compose.md#sqlite-backup)示例在 `$HOME/praximesh-backup-XXXXXXXX` 新建私有目录，卷归档放在其中的 `volumes/`，另存私有配置。 |
| PostgreSQL Compose | 初装使用项目名加 `-database` 的命名卷。升级后以当前发布记录标明的卷为准。`--state` 指向安装配置和凭据。 | [每日加密备份](compose-postgres.md#scheduled-backups)写到 `--directory` 指定的目录，示例为项目下的 `var/backups/postgres/`。密钥分开保管。可以[检查缺失日期](compose-postgres.md#backup-history)、[从备份重建站点](compose-postgres.md#site-from-backup)或[单独导出物理备份](compose-postgres.md#plain-database-backup)。 |
| 发布协调器 | 由部署者指定 PostgreSQL 数据卷，手册示例为 `praximesh-postgres-data`。 | 升级时的数据库转储保存在私有状态目录的 `backups/`。另行安排[定期异机备份](operations.md#备份与恢复)，一起保留配置、密钥和发布记录。 |
| 源码开发 | 默认使用仓库根目录的 `db.sqlite3`。可通过 `SQLITE_PATH` 修改。 | [SQLite 在线备份](operations.md#备份与恢复)写到命令指定的新文件。应用密钥另存。 |

备份任务和保留周期由站点维护者安排。先在独立环境试一次恢复，再依赖这份备份。rootless Docker 的数据目录要放在能长期保留的本地磁盘上。用 `docker info --format '{{.DockerRootDir}}'` 查看实际位置。

## 只需要练习或维护 CUDA 时

本地练习可以[只检查编译](local-compiler.md)，也可以[在一张卡上运行公开样例](local-gpu.md)。给已有 PostgreSQL 站点接入专用 GPU 节点，请看[容器评测进程](container-gpu-worker.md)。维护评测器时可查阅[宿主进程](gpu.md#gpu-worker)、[单卡检查](gpu.md#validation-options)和[四镜像发布包](releases.md#gpu-release)。

查看 `/health/` 中的 `evaluation` 和 `gpu_evaluation`，对应字段为 `available` 时即可提交该类题目。[实测版本与进度](../requirements.md)

## Compose：直接做题和使用可选 AI

[PostgreSQL/GPU Compose](compose-postgres.md)另有独立数据库和固定版本准备流程。以下是默认的 SQLite 方案。两者的数据卷互不通用。

在 Linux x86_64 主机准备 Docker Engine、Docker Compose 和构建时可用的下载网络。无需宿主 Python、预先构建的 WASI 或模型服务。基础运行建议预留 3 GiB 可用内存，带本地 AI 建议 6 GiB。首次构建还需额外磁盘、下载及编译时间。

```sh
# Web + 真实 CPU 评测
docker compose up --build -d

# Web + 真实 CPU 评测 + 本地 CPU AI，选择这一组合时执行本行
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
```

打开 `http://服务器IP:8000`。注册后进入 Practice →「只累加正数」，运行公开样例，再正式提交。Web 先就绪，worker 完成隔离检查后才接受评测。`/health/` 中的 `evaluation` 应为 `available`。使用 AI 时，后续 `ps`、`logs`、`stop`、`down` 和 `up` 都沿用这两个 `-f` 参数。

首次初始化会导入示例目录。已有数据库只迁移，不重新导入。账号、会话、草稿和成绩保存在 `app-data` 卷。模型令牌另存在 `ai-credentials` 卷。`down` 保留数据，`down -v` 会删除卷。

端口/代理配置、服务管理、模型接入、备份更新及排障见 [Compose 完整操作](compose.md)。当前默认 Compose 是 SQLite/HTTP 配置，启动器拒绝 production 模式及 `DATABASE_URL`。给它添加 PostgreSQL 连接变量不能完成生产部署转换。

## 发布协调器：PostgreSQL、HTTPS 与受控升级

这一方案适合愿意维护专用主机、数据库、域名、配置密钥、备份及服务监管的部署者。当前没有对应的一键生产 Compose 文件，安装入口是 `scripts/deploy.py`。

具体命令见[生产部署手册](production.md)。

1. 准备经过审查的控制器及锁定 Python 环境、Caddy、专用 PostgreSQL 和网络。
2. 获得经验证的发布目录及独立确认的摘要。目录包含 `release.json`、`source.tar.gz`、`images.tar`。自行制作时再读[发布包构建](releases.md)。
3. 首次 `init` 前填写私有配置，包括域名/HTTPS、数据库凭证、应用密钥、是否开放注册及可选 AI。初始化后配置受摘要约束。
4. 按[用户级 systemd 服务](production.md#systemd-services)启动代理，通过 `apply` 安装或升级，首次导入示例内容才加 `--initial-content`。
5. 首次发布后启用维护定时器，安排异机备份和恢复演练。中断时使用同一配置、状态目录的 `status` / `recover`。

协调器在维护窗口排空任务、备份/恢复到候选库、迁移、分别提交正确解和错解，再开放服务。升级期间会返回维护页，一旦新站点可能已经接收写入，恢复时就沿用当前数据库，以保留新增数据和账号删除记录。

首次安装前，用 [start_compose.py packages](compose-postgres.md#选哪个包) 查本机适用的 CPU 包和单卡包。发布记录列出四种包的目录、摘要、CPU 版旧站升级结果，以及 CUDA 版在独占单卡上的评测和恢复情况。CPU 与 CUDA 的可用状态可从站点健康接口查询。[推荐版本与实测范围](../acceptance-compose-postgres.md#current-package) · [评测状态与运维指标](operations.md#problem-readiness)

GitHub 托管 runner 已运行应用与 WASI 检查。从 GitHub 操作长期站点时，还需要在受信运维仓库接入专用部署 runner，并在目标主机验证证书续期、容量及常驻服务。公开运营和项目许可证由维护者后续确定。[CI 与部署 runner](ci.md) · [长期站点待验收事项](../requirements.md#remaining-gates)

<a id="development"></a>

## 源码开发：修改代码与内容

准备好 uv 后，在独立的 Linux x86_64 开发环境中初始化**新的开发数据库**。仓库锁定了 Python 3.11 和项目依赖。

```sh
uv sync --frozen
.venv/bin/python manage.py migrate
.venv/bin/python manage.py content_check
.venv/bin/python manage.py content_import --translations content/en.json
.venv/bin/python manage.py project_import content/projects.json
.venv/bin/python manage.py challenge_import content/challenges.json
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

打开 `http://127.0.0.1:8000`。数据库默认是仓库内的 `db.sqlite3`，与 Compose 的命名卷分开。开发服务器仅用于回环访问。已有服务使用固定虚拟环境，不对它运行 `uv sync` 或可能隐式同步依赖的命令。

默认可浏览、编辑和保存草稿。需要真实评测时按 [WASI 构建与本地判题](wasi.md)配置可信 bundle、摘要和检查记录，在同一开发数据库上启动 Web 与独立 worker。模型按 [AI 配置](ai.md)启用。单独启动开发 Web 不会自动启动这两个服务。

`content_import` 会撤回官方全量包中缺失的内容。已有站点请保留自有目录。源码版示例包含 2026 年入门挑战和 [2027 年回归模型挑战](../challenges.md#first-regression)，分别按 UTC 计时。维护者可以[单独发布新活动](../challenges.md#自部署维护者发布)。内容维护见[内容规范](../content.md)，测试与贡献见 [CONTRIBUTING](../../CONTRIBUTING.md)。

## AI 如何选择

| 选择 | 何时使用 | 支持范围与配置位置 |
| --- | --- | --- |
| 不启用模型 | 只需要真实练习、作者提示和规则学习计划 | 默认状态，不影响正式评测 |
| Compose 内置 CPU 模型 | 想直接体验 AI，当前没有模型服务 | 默认 SQLite 站点选择 `compose.ai.yaml`，固定版本 PostgreSQL 站点在启动命令加 `--ai`。首次构建下载约 640 MB 的 Qwen 模型，站点自动生成私有令牌。[固定版本启动示例](compose-postgres.md#full-site) |
| 已有 HTTPS 模型服务 | 已有组织服务，或需要自行选择模型及资源 | 默认 SQLite Compose 使用私有 `.env`。HTTPS 发布协调器在首次 `init` 前配置 `application.coaching`，源码部署使用 Web 环境变量。[模型配置字段](ai.md) |

本地小模型的能力有限，输出可能错误。所有 AI 提示都先预览、再由用户确认发送，源码默认不发送。AI 没有正式评分权限。`local_coaching_server.py` 是有时限的模型验收工具，不是常驻生产模型服务。

<a id="add-lessons"></a>

## 在已有站点添加课程或挑战

应用升级保留已有题库。要把课程加到现有站点，先确认安装的应用支持哪些内容，再用 `content_extend` 预览。

| 已安装的应用 | 可以增补的内容 |
| --- | --- |
| 当前源码 | 下表全部十一项，可一次选择多项 |
| CPU 和单卡推荐包 `61692c5` | 除 `image-edges` 外的十项 |
| 旧版 CPU 和单卡包 `d4b6509` | 除 `http-notes`、`virtual-memory`、`rover` 和 `image-edges` 外的七项，含[加权拟合实验](../interactive.md#fit) |
| CPU 旧版 `bcbe7da` | `observatory`、`first-regression-2027`、`tiny-network`、`diphoton`、`mini-transformer` |
| CPU 旧版 `8d36fa2` | 观测站课程和回归挑战 |
| 单卡旧版 `7f0d408` | 尚无增补命令。先[升级应用](compose-postgres.md#apply-release)，再按升级后的版本选择课程 |

| 选择 | 新增内容 | 需要站点已有的内容 |
| --- | --- | --- |
| `image-edges` | [从像素到边缘](../image-edges.md)，新增计算机视觉领域、四道 Python 题和互动滤波实验 | 数值计算和机器学习领域，以及矩阵、向量、序列、极值选择。基础包已包含 |
| `rover` | [探测车的最后一天](../rover.md)，新增强化学习领域、三道 Python 题和有限时域规划实验 | 算法和数值计算领域，以及序列、向量、矩阵、极值选择。基础包已包含 |
| `virtual-memory` | [用 Python 写一个分页器](../virtual-memory.md)，含操作系统领域、三道题和页面置换演示 | 编程和算法领域，序列、函数、映射和对象 API 概念。29 题默认目录已包含 |
| `http-notes` | [HTTP 便签服务](../http-notes.md)，新增 Web 开发领域、四道 Python 题、双人编辑演示和四阶段项目 | 编程语言与基础领域、序列、映射和对象 API 概念。原 29 题默认目录已包含这些内容 |
| `fit-weights` | [误差条和直线拟合](../interactive.md#fit)，增加一篇双语互动教程 | 原有数值计算领域、数值建模主题、回归误差、总体统计和矩阵乘法概念。已有的加权拟合题保持原版 |
| `mini-git` | [用 Python 写一个 Mini Git](../mini-git.md)，含 11 个双语知识节点、4 道 Python 题、暂存区演示和四阶段工程项目 | 编程语言与基础领域、字典与映射知识点。原基础包已包含 |
| `mini-transformer` | [手写 Mini Transformer](../mini-transformer.md)，含 11 个双语知识节点和 4 道 Python 题，同时发布对应的四阶段工程项目 | 深度学习领域、缩放点积注意力及其基础知识。原 29 题默认目录已包含这些内容，无需 NumPy 评测进程 |
| `diphoton` | [从两束光子到一张质量谱](../diphoton.md)，含 9 个中英知识节点、3 道 Python 题和互动图 | 数值计算、向量、序列、总体统计、二分查找及原点积热身题。基础包和旧版默认目录已具备 |
| `tiny-network` | [从零训练一个小型神经网络](../tiny-network.md)，含 8 个中英知识节点和 3 道 Python 题 | 深度学习领域、原有梯度更新题及相关知识。`7f0d408` 的默认目录已包含这些内容，只有 `starter.json` 的站点缺少深度学习领域 |
| `observatory` | [观测站里的动态规划](../observatory.md)，含 8 个中英知识节点和 3 道 Python 题 | 课程引用的领域和前置知识，旧版默认目录已经具备 |
| `first-regression-2027` | [回归模型挑战](../challenges.md#first-regression)，含 3 项任务 | 误差、梯度更新和线性回归三道原题的指定版本 |

从 46 题版升级到 `61692c5` 后，下方 PostgreSQL 命令可以一次预览新加入的三门课。[升级演练](../acceptance-compose-postgres.md#rover-upgrade)保留了原会话、正式成绩和草稿。从 29 题版直接升级时，可把命令末尾的课程名称换成下方 SQLite 示例中的十项。只想加一门课时，保留对应的名称即可。

仍在使用 `d4b6509` 的站点可以从 `observatory` 选到 `fit-weights`，共七项。`bcbe7da` 只支持前五项，`8d36fa2` 只支持 `observatory first-regression-2027`。

**PostgreSQL Compose** 沿用原安装目录和初始化服务。以下命令检查安装身份、数据库权限和迁移状态，然后列出将要添加的内容。

```sh
SITE=/absolute/path/to/existing-installation
sh "$SITE/compose.sh" run --rm --no-deps -T bootstrap \
  python -m core.compose_lessons http-notes virtual-memory rover
```

**SQLite Compose** 在原项目目录运行。启用了本地 AI 时，仍用原来的 Compose 文件组合。

```sh
docker compose run --rm --no-deps -T web \
  python -m core.selfhost manage content_extend observatory first-regression-2027 tiny-network diphoton mini-transformer mini-git fit-weights http-notes virtual-memory rover
```

**源码部署** 在原数据库 owner 的管理环境执行。若只缺图像处理课，保留最后的 `image-edges` 即可。

```sh
python manage.py content_extend observatory first-regression-2027 tiny-network diphoton mini-transformer mini-git fit-weights http-notes virtual-memory rover image-edges
```

看输出里的 `mode`、`add` 和 `keep`。在 `preview` 模式下，`add` 列出准备新增的 ID，`keep` 列出已有的相同内容。**确认后在同一条命令末尾加上 `--apply`**。命令会重新核对当前目录，再一次写入所选内容。重复预览时，原来在 `add` 里的 ID 已经移到 `keep`。

如果有同名改版、已下线的内容、组织保留的 ID 或缺失的前置，整批都不会发布。可以一次预览一项，找出冲突的内容。已有条目的译文会保持原样。需要单独补译文时，按[下一节](#catalog-translations)操作。

添加 Mini Git、Mini Transformer 或 HTTP 便签服务时，预览还会在 `projects` 下列出项目 ID。四个阶段和题目一起发布。便签项目的入口是 `/projects/http-notes/` 和 `/learn/http-notes-lab/`。添加 Mini Git 后打开 `/projects/mini-git/` 和 `/learn/version-control-lab/`。解码器课程的入口是 `/projects/mini-transformer/` 和 `/learn/decoder-inference/`。已发布过同名项目且修订不同，或主动撤回过项目时，命令会取消整批操作。

其他课程发布后在 Learn 打开 `/learn/tiny-neural-network/` 或 `/learn/observatory-planning/`，切换英文查看教程。挑战页在 `/challenges/first-regression-2027/`。活动开始前也能报名和练习。[验收范围](../content.md#add-lessons)

<a id="catalog-translations"></a>

## 给已有站点补充英文内容

[新站示例目录](#catalog-versions)的知识节点和练习都有中英两种语言。固定包 `dfde1c5` 有 61 个双语节点和 29 道双语题。

已安装 `1333890` 的默认目录原含 25 个节点、11 道题的英文译文。在包含新增译文的源码目录中执行下列命令，即可为现有题目和学习路径补齐英文。完整基础目录使用 `en-paths.json`，已发布两道 CUDA 题的站点还可使用 `candidates/cuda-en.json`。请根据[文件与源内容对照](../localization.md)选择本机已有内容的译文。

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

**源码部署** 在原数据库 owner 的环境运行 `python manage.py translation_import content/en-paths.json`，已有 CUDA 内容时对 `content/candidates/cuda-en.json` 再运行一次。每个文件独立成事务。已有站点补译文只需使用这些入口。全量 `content_import` 会重新发布目录并撤回包中缺席的官方条目。

## 更新、迁移与容易混淆的地方

| 操作或疑问 | 应采用的路径 |
| --- | --- |
| SQLite Compose 重建或恢复 | 使用原卷重建见[数据与更新](compose.md#数据停止与更新)。从备份恢复已有账号、会话与历史成绩，见[停机备份与独立恢复](compose.md#sqlite-backup)。 |
| 给已有 Compose 加本地 AI | 沿用原项目/卷，改用带 `compose.ai.yaml` 的组合。新增模型服务和令牌卷，共用原账号及数据 |
| 发布协调器升级 | 使用新的已验证制品、匹配的控制器以及原配置/状态，执行 `apply`，不加 `--initial-content` |
| PostgreSQL Compose 站点换卡 | 在维护窗口用 [`switch-gpu --gpu`](compose-postgres.md#switch-gpu) 选择本机另一张空闲卡。使用当前版本和原访问地址，切换前备份，切换后重新验证评测。 |
| 网站能访问，想确认课堂要用的练习能否提交 | 用[接单检查](operations.md#check-readiness)指定 CPU、GPU 或题目。命令只读公开接口，可从另一台机器执行。 |
| 从 PostgreSQL Compose 的加密备份恢复做题 | 在独立的空引擎上[重建同版本站点](compose-postgres.md#site-from-backup)，可以重新选卡或[更换服务凭据](compose-postgres.md#rotate-secrets)。检查原账号和成绩后再切换访问入口。 |
| 共享主机的原卡被其他作业使用 | 初装可以[等待空闲](compose-postgres.md#wait-for-gpu)。已上线的站点若 GPU worker 已退出、没有 GPU 任务和预约，可[单独恢复原进程并等待站点接单](compose-postgres.md#idle-worker-restart)。仍有预约时按[原任务恢复](compose-postgres.md#gpu-worker-recovery)排查。 |
| 从 SQLite 改到 PostgreSQL | 当前没有一键跨数据库迁移工具。单独设计并验证数据迁移。源码数据库、Compose 卷和协调器代际库不会自动互相导入 |
| 只运行 `docker build` 或 `release.py load` | 分别完成镜像构建或导入。不会自动启动完整服务、迁移数据库或激活站点 |
| 运行 `*acceptance.py` | 在可销毁环境做验证，脚本会清理自有服务和数据。日常站点应使用对应安装入口 |
| 配好 Git 远端后是否还要部署 runner | 应用/WASI CI 使用托管 runner。只有自动操作发布协调器时才需专用部署 runner，见 [CI 接入](ci.md) |
| 添加 GPU 或 Actions runner 后能否评测 CUDA | 还需持续独占单卡、匹配制品、原节点绑定和每次完整启动。操作见[生产 GPU 入口](production.md#gpu-release)，环境准备见 [GPU 指南](gpu.md) |
| WASI、gVisor 是其他部署套餐吗 | 它们是代码执行后端。默认 CPU 入口使用 WASI，GPU 容器路径使用已实测的 gVisor。仅安装运行时不会开放 GPU 提交 |
| 页面能打开但不能评测 | 先看 `/health/` 的 `evaluation` 和 worker 日志，再按[排障手册](operations.md)检查探针、心跳、暂停和额度 |

## 按任务查阅

| 日常维护 | 操作入口 |
| --- | --- |
| 启动、停止或更新站点 | [SQLite Compose](compose.md) · [PostgreSQL Compose](compose-postgres.md) · [HTTPS 发布协调器](production.md) |
| 开课前确认学生能否提交 | [检查指定题目](operations.md#check-readiness) · [连续观察一堂课](operations.md#readiness-samples) |
| 查排队情况和评测自检进度 | [站点状态](operations.md#compose-status) · [CPU 空闲复查](operations.md#cpu-recheck) · [GPU 到期自检](operations.md#gpu-refresh) |
| 在共享主机运行 CUDA 评测 | [等待空闲](compose-postgres.md#wait-for-gpu) · [恢复接单](compose-postgres.md#idle-worker-restart) · [更换显卡](compose-postgres.md#switch-gpu) |
| 看学员回访、重复练习和题库审核进度 | [生成全站学习月报](operations.md#learning-report) |
| 排查服务异常 | [排障手册](operations.md) · [按时间查日志](operations.md#log-history) · [查看大小上限](operations.md#container-logs) · [验证轮换](operations.md#probe-log-rotation) |
| 定时备份 PostgreSQL | [每日加密备份](compose-postgres.md#scheduled-backups) · [另存校验值](compose-postgres.md#backup-checksums) · [检查缺失日期](compose-postgres.md#backup-history) |
| 原主机不可用或需要换机 | [在另一套引擎恢复副本](compose-postgres.md#portable-recovery) · [重建站点](compose-postgres.md#site-from-backup) · [更换服务凭据](compose-postgres.md#rotate-secrets) |
| 维护 HTTPS 服务 | [systemd 服务](production.md#systemd-services) · [证书续期](production.md#external-tls-renewal) · [发布演练](production.md#full-deployment-validation) |

| 构建和验收 | 操作入口 |
| --- | --- |
| 制作、校验或导入发布包 | [发布指南](releases.md) · [从源码构建](releases.md#self-build) · [转换为 containerd 格式](releases.md#containerd-release) |
| 接入 GitHub CI 和部署 runner | [工作流与作业排队](ci.md) · [安装和验证部署入口](ci.md#installed-runner) |
| 准备评测主机 | [显卡、驱动与 CPU 控制器](gpu.md) · [生产 GPU 入口](production.md#gpu-release) · [WASI](wasi.md) · [其他 gVisor 后端的开发记录](gvisor.md) |
| 接入已有的辅导模型 | [协议与模型验证](ai.md) |
| 比较升级前后的响应时间 | [只读访问题库、搜索和做题页](operations.md#catalog-timing) |
| 估算多人同时交作业时要等多久 | [临时 HTTPS 站点](validation.md) · [分别测量浏览、排队与评测耗时](validation.md#capacity) |

查阅已验证的版本与范围，请看 [SQLite Compose](../acceptance-compose.md)、[PostgreSQL Compose](../acceptance-compose-postgres.md#current-package) 和[历次验收记录](../verification.md)。[早期题目反馈版的升级记录](../acceptance-f.md)保留了旧版的安装和迁移步骤。
