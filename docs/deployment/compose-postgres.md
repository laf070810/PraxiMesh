# PostgreSQL 与 GPU Compose

这套配置在一台主机上分别运行 PostgreSQL、Web 和 CPU/WASI 评测进程。可按需启用单卡 CUDA 评测和本地 CPU 辅导。Web 默认通过 HTTP 监听 `0.0.0.0:8000`。

| 要做的事 | 从哪里开始 |
| --- | --- |
| 安装新站 | [准备环境和发布包](#首次准备) · [同时启用 CUDA 和 AI](#full-site) |
| 显卡正忙，或评测进程已退出 | [首次等待](#wait-for-gpu) · [恢复原进程](#gpu-worker-recovery) · [在 Slurm 节点预留显卡](#slurm-gpu) |
| 调整已有站点 | [换卡](#switch-gpu) · [重建同一版本](#maintenance) · [升级版本](#apply-release) |
| 排查日志增长 | [查看当前容器的日志和轮换设置](operations.md#container-logs) |
| 原主机或 Docker 环境不可用 | [从加密备份重建站点](#site-from-backup) · [仅恢复数据库副本](#portable-recovery) |
| 备份和演练 | [每日加密备份](#scheduled-backups) · [Docker 重启后继续备份](#backup-source) · [检查缺失日期](#backup-history) · [物理备份](#plain-database-backup) · [在副本上试升级](#upgrade-copy) · [异机恢复](#portable-recovery) |

需要域名、HTTPS 和统一的发布窗口时，可以选择[发布协调器](production.md)。[部署方式对照](README.md) · [各版本实测记录](../acceptance-compose-postgres.md)

## 首次准备

1. 准备独立的 Python 环境、私有 rootless Docker 和 Compose。[检查 CPU 和内存限额](operations.md#rootless-cpu)，确认所选引擎能执行资源限制。
2. 为安装目录选择一个新的绝对路径。路径不能包含符号链接或冒号。配置和 Docker 数据都需要长期保留。运行 `docker info --format '{{.DockerRootDir}}'` 可以查到当前引擎存放镜像和卷的目录。
3. 只用 CPU 时准备 CPU 包。需要 CUDA 时准备[四镜像包](releases.md#gpu-release)，核对主机驱动，并确认有权在评测期间独占一张卡。

在新的仓库克隆中，用 `uv sync --frozen --no-dev` 安装启动工具的锁定依赖。站点的 Web、评测器和模型均在容器内运行。

### 选哪个包

在部署主机上进入当前仓库的根目录。使用这里的启动器查询，发布包中保留的是构建时的源码。

```sh
.venv/bin/python scripts/start_compose.py packages
```

默认查询 `$XDG_RUNTIME_DIR/docker.sock`。如果站点使用独立引擎，把 `DOCKER_SOCKET` 设为它的 socket 绝对路径，在 `packages` 后加 `--docker-socket "$DOCKER_SOCKET"`，启动时也指定这个路径。查询只读取 Docker 信息，机器上暂时没有安装包或显卡也能用。

1. 看 `image_store`，它会显示 `classic` 或 `containerd`。只用 CPU 选 `cpu`，需要单卡评测选 `cuda`。两种包都能启用本地辅导。
2. 在所选项中查看 `release` 指定的目标目录，向维护者获取对应的包。将其中的 `release.json`、`source.tar.gz` 和 `images.tar` 放进该目录。目录名与 `sha256` 可对照[发布记录](../acceptance-compose-postgres.md#current-package)。
3. 按下方命令启动，启动器会检查实际文件的摘要。查询结果只用于选择新站的包，已有站点重启时仍用原版本。

只有仓库源码时，可以在自己的构建机制作 CPU 或四镜像包。首次安装要使用自建包或其他已核对的版本，同时传入 `--release` 和独立确认的 `--sha256`。启动器找不到推荐包时会提示缺少的目录和摘要，不会自动改用其他版本。[从仓库源码构建](releases.md#self-build)

首次使用空 Docker 存储时，Compose 还会按固定摘要拉取 PostgreSQL 17 镜像，需要该 daemon 能访问镜像仓库。Web、CPU 评测器和数值运行库随发布包一起交付。[空存储首次安装实测](../acceptance-compose-postgres.md#fresh-operator-install)

### 启动 CPU 站点

在本机默认的 rootless Docker 上，一条命令即可准备并启动 PostgreSQL、Web 和 CPU 评测。

```sh
SITE="$HOME/praximesh-cpu-site"
.venv/bin/python scripts/start_compose.py --state "$SITE"
```

使用其他私有引擎时加 `--docker-socket "$DOCKER_SOCKET"`。自建包同时指定 `--release /absolute/path/to/release --sha256 可信清单摘要`。重复启动会沿用站点的当前版本、配置和端口。已有站点升级时，先[在副本上试跑](#upgrade-copy)，再[在原地址升级](#apply-release)。

可以在启动命令中组合这些选项。

| 选项 | 作用 |
| --- | --- |
| `--ai` | 启动本地 CPU 辅导模型。 |
| `--gpu GPU-完整物理UUID` | 选择一张已确认空闲的显卡。准备时会读取设备信息，创建私有锁和任务目录。 |
| `--port` | 指定 Web 端口。 |
| `--bind 127.0.0.1` | 只允许本机访问。 |
| `--empty` | 只创建数据库结构，稍后由维护者发布内容。 |

新库默认导入发布包自带的题库。CPU 和单卡推荐包都使用 `c6a0ce3` 的 [60 题目录](README.md#catalog-versions)。已有站点升级应用会保留原目录，随后可以[增补课程和挑战](README.md#add-lessons)。

首次使用 `--ai` 会编译固定版本的 llama.cpp，并下载约 640 MB 的 Qwen 模型。若网络需要代理，在运行启动命令的终端导出 `HTTPS_PROXY`，按需设置 `HTTP_PROXY`、`ALL_PROXY`、`NO_PROXY` 或对应小写变量。一键入口只把已设置的变量名交给 tutor 的构建步骤，Docker 在构建时取值。运行容器和私有 Compose 模型均不保存这些值。代理地址需要能从构建容器访问。[Docker 构建代理说明](https://docs.docker.com/build/building/variables/#proxy-arguments)

请从当前仓库运行 `scripts/start_compose.py`。使用代理时，启动器先构建辅导镜像，成功后再按原配置启动服务。构建与启动进度写到标准错误，成功时标准输出是一行 JSON。脚本可以直接读取其中的 `health_url`，不需要从构建日志中查找地址。

<a id="proxy-source"></a>

如果旧站点能正常访问，维护命令却提示 `A Compose service differs from its prepared runtime contract`，可以检查 Docker 记录的配置来源。把 `SITE` 和 `SOCKET` 分别设为原安装目录和该站点的 Docker socket 路径。

```sh
ids=$(sh "$SITE/compose.sh" ps --all --quiet)
docker --host "unix://$SOCKET" inspect --type container --format '{{.Name}} {{index .Config.Labels "com.docker.compose.project.config_files"}}' $ids
```

旧启动器若把构建配置带进了启动步骤，文件名末尾会多出 `,-`。这项标签随容器创建，更新仓库或重启原容器都不会改写。先保留原站、配置和卷，核对可恢复的备份，再安排维护。不要放宽配置检查或直接删卷重装。[构建和启动为什么要分开](../adr/132-compose-tutor-build.md)

<a id="tutor-platform"></a>

如果文件名正确，站点使用 containerd 且启用了本地辅导，检查工具是否来自当前仓库。Docker 可能保存了辅导镜像的索引摘要，而 Compose 使用索引里 Linux/amd64 镜像的摘要。使用当前工具重新查询即可核对两者的关系，无需重建容器。若仍然失败，请保留原镜像与安装目录，检查原构建标签、镜像配置和文件层。[核对规则](../adr/134-compose-tutor-platform.md)

构建本地 AI 时，如果拉取公开的 Python 基础镜像报错 `401 Unauthorized: personal access token is expired`，使用当前仓库的 `start_compose.py`，对原安装目录重复原启动命令。准备工具会核对旧启动脚本的完整内容，再为同一站点更新脚本。Compose 及其调用的 Buildx 使用站点自己的 Docker 客户端目录和 socket。维护者原有的 Docker 登录与其他站点可以继续使用。[Docker 客户端配置](https://docs.docker.com/reference/cli/docker/) · [Buildx 配置与构建器选择](https://docs.docker.com/build/building/variables/)

如需先准备再启动，使用 `scripts/prepare_compose.py` 并显式提供发布目录、摘要、状态目录和 Docker socket。它核对完整归档、镜像角色、原 daemon 与配置协议，生成私有凭据及固定项目的 `compose.sh`。返回的 `start_command` 可在准备后单独执行。解析后的私有 `compose.json` 包含凭据，不要公开提交或打印其完整内容。

<a id="full-site"></a>
### 在一张空闲 GPU 上启动 CUDA、CPU 与本地 AI

在主机运行 `nvidia-smi -L` 查看各张卡的索引与 UUID，然后用 `nvidia-smi -i 索引 -q -d PIDS` 查看候选卡的完整进程列表。选择本次可独占、进程列表为空的一张。共享计算节点还应按[Slurm 单卡分配](#slurm-gpu)核对设备归属。示例使用 `8010`，给可能已在 `8000` 运行的站点留出端口。PostgreSQL 的 `15432` 端口只监听回环地址。若端口已被使用，在首次准备时换成空闲端口。

```sh
SITE="$HOME/praximesh-site"
GPU_INDEX=1  # 换成刚确认空闲的物理卡索引
GPU_UUID=$(nvidia-smi -i "$GPU_INDEX" --query-gpu=uuid --format=csv,noheader) &&
.venv/bin/python scripts/start_compose.py --state "$SITE" \
  --port 8010 --postgres-port 15432 --gpu "$GPU_UUID" --ai
```

浏览器访问 `http://服务器IP:8010/`。程序输出 Docker 实际发布的健康检查地址，指定 `--port 0` 时也可据此找到自动分配的端口。在 `/health/` 查看 `evaluation` 和 `gpu_evaluation`，各自变为 `available` 后即可提交对应题目。在测试用的 RTX 3090 上，单卡启动检查约需 14 分钟。

用 `.venv/bin/python scripts/compose_status.py --state "$SITE"` 查看[自检进度、接单情况和队列](operations.md#compose-status)。一次性初始化服务 `bootstrap` 成功后会退出，退出码为 0。GPU 自检期间，`docker ps` 还可能列出临时任务容器，它们会随各项检查结束而退出并清理。要看最近的自检日志，用 `sh "$SITE/compose.sh" logs --tail 30 gpu-worker`。

站点按完整 UUID 使用所选显卡。重启会复查该卡的占用、隔离和正确性。需要更换显卡时，使用[换卡命令](#switch-gpu)。需要同时运行第二个独立站点时，指定另一张卡和不同的安装目录、数据库及端口。

<a id="wait-for-gpu"></a>
#### 共享主机的首次启动

首次启动或继续未完成的准备时，可在 `start_compose.py` 或 `prepare_compose.py` 的原命令末尾添加 `--wait-gpu 600`。工具在前台等同一 UUID 空闲，最多等 600 秒。默认只观察一次，支持 0 至 86400 秒。已有安装文件时沿用原目录、设备和端口参数。这个等待只覆盖初始化前的空闲观察，后续镜像准备、启动自检和评测仍使用自己的期限。站点已完成准备后，去掉首次启动的等待选项。只恢复退出的 worker 时使用[在线恢复](#idle-worker-restart)。

如果同一批作业之间有短暂间隙，可以加 `--idle-for 90`，要求连续 90 秒的采样均为空闲。每次检查后最多等 5 秒再次采样。发现进程或调度占用会重新计算空闲时长，600 秒的总等待上限保持不变。`--idle-for` 默认是 0，正值须小于 `--wait-gpu`。

共享 Slurm 主机可额外指定 `--slurm-idle`，要求本机短主机名对应的节点报告 `GresUsed=gpu:0`，且 `squeue` 显示整节点没有作业。此保守模式也会等待只使用 CPU 的调度作业。仅支持能报告这种计数的节点。无法确认本机或调度信息时会停止。这些选项都要求明确选择 GPU。调度记录为空时仍会核对设备的完整进程清单。采样可能错过两次检查间的进程，也不能阻止后来派发的任务，长期运行需要[安排设备独占](#slurm-gpu)。

两项均为 `available` 后，登录新站点，在 `/problems/cuda-vector-add/` 打开向量加法。用 Ctrl+Space 查看补全，Shift+Alt+F 格式化，运行公开样例后再正式提交。CPU 题可从 `/problems/sum-positive/` 开始。[编辑器按键](../editor.md)。

使用一键入口新建站点时，PostgreSQL 默认由宿主内核选取一个空闲回环端口。Web 默认使用 8000，也可用 `--port 0` 让宿主分配。两个实际端口写入私有安装记录，重复同一命令会沿用它们。使用固定端口可指定 `--port 8010 --postgres-port 15432`。Web 在容器网络内部连接 PostgreSQL。

通过只准备命令创建的安装，以及较早以零值保存的端口，继续使用原 Docker 动态映射。在同一主机上运行多个 rootless daemon 时，它们可能为不同站点选到同一个宿主端口。遇到 `RootlessKit PortManager.AddPort` 和 `address already in use` 时，核对原容器的状态及已监听端口，再通过原安装的 `compose.sh start web` 或 `compose.sh start postgres` 重试对应服务。

<a id="image-store"></a>
### 准备时找不到已导入的镜像 ID

若准备命令报告 `could not inspect an imported image by its release ID`，先查看所选 socket 的镜像存储类型。

```sh
docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" \
  info --format '{{.Driver}} {{json .DriverStatus}}'
```

Docker Engine 29 的全新安装默认使用 containerd 镜像存储，输出会包含 `io.containerd.snapshotter.v1`。切换运行中 daemon 的存储后端会使原后端中的镜像和容器暂时不可见。[Docker 镜像存储说明](https://docs.docker.com/engine/storage/containerd/)。

在实测的 rootless Docker 29.10.1 上，containerd 按 OCI manifest 摘要寻址，经典包记录的是配置摘要。新建安装可接收对应的格式 3 或 4 发布包，或先将现有经典包[离线转换为 containerd 发布包](releases.md#containerd-release)。首次准备使用新目录、新发布摘要和目标 daemon 的原 socket。已有站点继续使用原 daemon、原私有目录和数据卷。

需要继续使用经典制品的主机也可为新站点单独运行经典 `fuse-overlayfs` daemon，配置为 `"storage-driver": "fuse-overlayfs"` 和 `"features": {"containerd-snapshotter": false}`。

若这台 Linux 主机已有 rootless Docker、`fuse-overlayfs` 和用户级 systemd 委派，可以按下面的方式为**新安装**启动一套独立 daemon。将 `DOCKER_STORE` 改为有足够空间且长期保留的本地磁盘路径，其父目录应已存在。Docker 的数据目录应放在本地文件系统。[Docker rootless 目录与服务说明](https://docs.docker.com/engine/security/rootless/tips/)。

```sh
DOCKER_STORE=/absolute/persistent/local/disk/praximesh-docker
DOCKER_RUN="$XDG_RUNTIME_DIR/praximesh-docker"
DOCKER_SOCKET="$DOCKER_RUN/docker.sock"
mkdir -m 700 "$DOCKER_STORE" "$DOCKER_RUN" &&
printf '%s\n' '{"storage-driver":"fuse-overlayfs","features":{"containerd-snapshotter":false}}' > "$DOCKER_STORE/daemon.json" &&
systemd-run --user --unit=praximesh-docker -p Delegate=yes \
  --setenv="DOCKERD_ROOTLESS_ROOTLESSKIT_STATE_DIR=$DOCKER_RUN/rootlesskit" \
  "$(command -v dockerd-rootless.sh)" --config-file="$DOCKER_STORE/daemon.json" \
  --host="unix://$DOCKER_SOCKET" --data-root="$DOCKER_STORE/data" \
  --exec-root="$DOCKER_RUN/exec" --pidfile="$DOCKER_RUN/docker.pid" \
  --exec-opt=native.cgroupdriver=systemd
```

用 `docker --host "unix://$DOCKER_SOCKET" info` 核对实际数据目录、`fuse-overlayfs`、systemd 与 cgroup v2，再在首次准备命令中使用 `--docker-socket "$DOCKER_SOCKET"`。这组命令创建当前用户的临时 systemd 服务，适合独立安装验收。长期运行时需要持久的服务配置、数据保留和重启恢复演练。原 daemon 继续管理原有站点。

若这台主机需要代理访问镜像仓库，终端能下载但新 daemon 拉取报 `i/o timeout`，检查用户服务是否继承了终端的代理。在已设置并导出相应变量的终端，可在上面的 `systemd-run` 加 `--setenv=HTTP_PROXY --setenv=HTTPS_PROXY`。本机恢复演练用这一方式拉取了固定摘要的 PostgreSQL 镜像。

<a id="backup-tools"></a>
### 在选定的 Docker 上检查备份工具

准备长期保留数据的新站点时，可先用固定 PostgreSQL 镜像运行下列命令。它只创建一次性容器，无需数据库凭据或 GPU。

```sh
PG_IMAGE=$(.venv/bin/python -c 'from scripts.production_acceptance import POSTGRES; print(POSTGRES)') &&
docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" run --rm \
  --network none --read-only --user postgres --cap-drop=ALL --security-opt=no-new-privileges \
  --entrypoint sh "$PG_IMAGE" -ec '
    for tool in timeout tar sha256sum pg_basebackup pg_verifybackup pg_waldump pg_ctl psql; do
      command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
    done
    pg_basebackup --version
    pg_verifybackup --version'
```

若报 `Missing`，记录所选 socket 和缺失程序。实测中两个存储返回同一镜像 ID，只有其中一个具备全部工具。新安装可使用上面的独立存储，检查通过再准备站点。运行中的站点沿用原数据库与 daemon，备份步骤见[数据库备份与恢复](#database-backup)。

若 PostgreSQL 容器在创建时提示找不到 `docker-entrypoint.sh`，即使 `docker image inspect` 能列出镜像，也可以用上述命令检查容器能否启动 `sh`。一次临时 containerd 存储中，固定摘要的镜像连 `/bin/sh` 都无法启动。在新的独立空存储重新拉取同一摘要后，PostgreSQL 17.11 正常启动，入口和上列八个工具均可读取。新站可以按此方法复查所选存储，已有数据的站点按[备份恢复演练](#database-backup)验证数据库副本。

## 启动与同版本管理

含 NumPy 的新版 CPU worker 需要通过 140 项自检。新模板为 CPU 启动预留 10 分钟，进度可用 `sh "$SITE/compose.sh" logs -f worker` 查看。GPU 的 24 项自检独立进行。Web 的 `/health/` 分别报告两类评测的可用性。[实际启动时间与运行契约](../adr/103-numpy-wasi-functions.md)。

例如安装目录为 `/absolute/path/to/new-installation`：

```sh
sh /absolute/path/to/new-installation/compose.sh up --build -d
```

该脚本调用真实 Docker Compose，已选择相应 GPU/AI 组合并固定镜像与配置。宿主同名环境变量不会覆盖它们。打开 `http://服务器IP:8000`。数据库初始化成功后才启动应用和 worker。CPU 与 GPU 各自完成完整检查并发布新鲜状态后才接受相应提交。Web 可访问不表示 GPU 已就绪。

沿用同一命令前缀，将末尾替换为 `ps`、`logs --tail 100`、`stop` 或 `up -d`。同版本重启保留原数据库与凭据，不重新导入目录。查看 `http://服务器IP:8000/health/`：`evaluation` 和 `gpu_evaluation` 分别说明 CPU 与 GPU 的当前可用性。GPU worker 使用原配置和任务记录，每次重新启动仍需完整检查。失败保留原状态，不能删除锁或任务记录来强行启动。

安装目录保存私有角色配置、独立初始化标记、冻结源码和可选 GPU 状态。PostgreSQL 数据与 AI 凭据使用带安装标识的命名卷。全部需要纳入备份。`down` 保留卷。`down -v` 会删除数据卷，后续初始化将因原绑定缺失而拒绝新建，不能用它作为恢复方式。

已有目录需要英文题面与教程时，可在站点运行期间[按源版本补充译文](README.md#catalog-translations)。

<a id="gpu-worker-recovery"></a>

### GPU worker 退出后怎样恢复评测

在原安装目录查看 worker 状态、最后的日志和数据库预约。以下命令只读取站点状态。

```sh
sh "$SITE/compose.sh" ps --all gpu-worker
sh "$SITE/compose.sh" logs --tail 50 gpu-worker
sh "$SITE/compose.sh" exec -T web python manage.py judge_metrics
```

<a id="idle-worker-restart"></a>
#### 在线站点没有 GPU 排队任务和预约

如果其他进程占用显卡，GPU worker 可能退出。此时 Web、CPU 和数据库可以继续服务。先[核对本站当前选用的显卡和占用情况](operations.md#gpu-occupancy)。确认原卡已允许本站使用后，把 `WINDOW` 指向最近一次成功升级或换卡的维护输出目录。以下示例恢复原来的 GPU 1，等到站点可以接收 CUDA 提交再返回。非 Slurm 主机去掉 `--slurm-idle`。

```sh
.venv/bin/python scripts/upgrade_compose.py recover-gpu \
  --state "$SITE" --gpu 1 --release-record "$WINDOW/release.json" \
  --wait-gpu 600 --idle-for 90 --slurm-idle --wait-ready 1800
```

尚未换卡或升级的首次安装没有上述记录。首次正常启动时使用 `sh "$SITE/compose.sh" ps --all --quiet gpu-worker` 留存原始完整容器 ID。恢复时用 `--worker-id "$ORIGINAL_GPU_WORKER_ID"` 替换 `--release-record "$WINDOW/release.json"`。若原容器丢失或同名替代，保留现场，不能把新查到的替代 ID 当作原记录。

两段等待分开计时。

1. **等原卡空闲。** `--wait-gpu 600 --idle-for 90` 最多等 10 分钟，要求连续 90 秒采样都空闲。期间又有作业时，重新计算这 90 秒，总期限不变。只有原容器已退出、设备处于隔离状态、站点允许提交且没有待处理的 GPU 工作时，命令才会启动一次原容器。
2. **等站点接单。** `--wait-ready 1800` 从确认容器运行时起再等最多 30 分钟。容器原本就在运行时直接进入这一步。自检期间可以用另一个终端访问 `/health/`。等 `gpu_evaluation` 变为 `available`，工具还会复核本次启动、评测环境、心跳和 Web 准入。如果已有学员在这张卡上运行代码，就等卡空闲再确认。

命令在前台运行，等待时释放安装锁。核对发布包、启动容器和完成正在执行的检查也需要时间。进度写到标准错误，成功时标准输出是一行 JSON。

用当前源码运行并设置正数 `--wait-ready` 时，状态变化就会打印一行。等待超过一分钟时，每隔约一分钟再提示一次。行末的秒数是这一段还可以等多久。

- `Slurm has not confirmed an idle node` 表示节点还有调度任务或 GPU 分配，此时尚未检查物理卡。
- `The selected GPU has external processes` 表示显卡上仍有其他进程。看到 `Checking that the GPU stays idle for 90s` 时才开始连续空闲计时。期间再有占用，需要从头计满 90 秒，原来的总等待期限不变。
- `Web is not accepting GPU submissions yet` 表示容器已经运行，网页暂时还不能接单。可以用[站点状态命令](operations.md#compose-status)查看自检进度。即使网页已显示可用，命令仍要核对原评测进程和设备状态。

| 结果 | 含义与下一步 |
| --- | --- |
| `phase=ready` | 原站点已确认可接收 GPU 提交。`initial_phase` 表示本次启动了容器（`started`）还是它原本就在运行（`running`）。 |
| `phase=started` 或 `phase=running` | 省略 `--wait-ready` 或设为 0 时，命令只确认容器运行。请另查 `/health/`，或加上 `--wait-ready` 再运行同一条命令。 |
| 就绪等待超时 | 原 worker 可能仍在自检。先查看原容器的日志和 `/health/`，无需为超时重启服务。 |
| 进程退出或站点发生变化 | 命令返回非零退出码。先查原卡是否被占用，确认当前部署和退出原因，再决定是否重试。 |

`--wait-ready` 接受 0 至 86400 的整数秒。改变这段等待时间只影响前台命令，评测器仍按原有时限自检。命令不会在后台重启服务、清理预约或终止其他作业。

正在升级时按[候选站点恢复](#gpu-check-recovery)继续原操作。当前代有 GPU 预约或未完成任务时，先按下方记录排查。

<a id="reserved-gpu-recovery"></a>

#### 原任务或设备仍有未完成工作

如果任务在 Docker 创建阶段遇到平台错误，先保留原安装目录、任务记录和设备预约。在含创建恢复修复的版本上，原 worker 会查找迟出现的任务容器，核对原命令与资源配置后按完整 ID 清理。任务仍未出现时，反复查询会保留这份预约。原运行用户、引擎、锁或挂载身份发生变化，需要按原安装记录核对。对应版本和实测条件见[创建请求恢复](../adr/113-task-container-create-recovery.md)。

启动检查中的 `ProcessDisappeared` 若带有 `field=directory`，表示设备清单刚列出的 PID 在读取宿主进程目录时已经消失，worker 无法确认它属于哪项任务。本次启动会退出，`/health/` 中的 `gpu_evaluation` 继续显示 `unavailable`。这也可能发生在第一份提交之前，此时数据库可以同时显示零任务、零设备预约。先核对原容器和退出时间，用调度器分配记录及完整设备进程列表确认原卡已空闲，再启动原 worker。[共享节点的单卡检查](#slurm-gpu)

设备管理库 NVML 与 `nvidia-smi` 的完整进程清单出现冲突时，worker 也会退出。先确认调度器未分配原卡，且两种物理查询均成功并显示空闲，再按下面的命令启动原 worker。[实际恢复记录](../acceptance-compose-postgres.md#unicode-editor-package)

即使用户的提交已经结束、额度也已退还，`gpu.reservations` 仍可能为 1。这个数字表示设备还需要原评测进程核对和清理。遇到这种情况，请保留原提交、锁和任务日志。[一次矩阵乘法提交的实际例子](../acceptance-compose-postgres.md#native-cuda)

先核对原容器 ID，确认进程已退出。再按[共享节点的单卡分配](#slurm-gpu)检查调度器和物理卡。等其他作业释放原卡、确认本站可以独占后，执行 `sh "$SITE/compose.sh" start gpu-worker`。Compose 可能先运行初始化容器，完成数据库和权限核对后再启动 GPU worker。[原站点重启实测](../acceptance-compose-postgres.md#discovery-package)

观察本次启动的 24 项自检及 `/health/` 中的 `gpu_evaluation`。恢复后，它应为 `available`。队列空闲时，运维指标应显示设备预约已释放。学习者可以回到「我的本题提交」查看原结果，确认上次提交已结束后再发起新的提交。原平台故障和已经核对的成绩都会保留。[评测状态与运维指标](operations.md#judge-metrics)

<a id="slurm-gpu"></a>
### 在 Slurm 共享节点留出一张卡

先在宿主机确定物理卡的 UUID，再核对调度器记录的请求和实际启用的任务插件。下面的命令只读取配置与队列。

```sh
NODE=$(hostname -s)
nvidia-smi --query-gpu=index,uuid --format=csv
scontrol show node "$NODE" -d -o
squeue -w "$NODE" -o '%.14i %.10T %b'
scontrol show config | rg '^[[:space:]]*(TaskPlugin|ConstrainDevices)[[:space:]]*='
```

详细节点信息中的 `GresUsed` 显示 Slurm 已分配给作业的设备。按本节点的 GRES 设备文件映射核对物理卡，再用 `nvidia-smi -i GPU-完整UUID -q -d PIDS` 查该卡的进程。给新站选择一张本次获准独占且进程列表为空的卡。启用自动探测的节点可用 `slurmd -G` 查看设备顺序。[Slurm 节点字段](https://slurm.schedmd.com/scontrol.html#OPT_GresUsed) · [GRES 设备编号](https://slurm.schedmd.com/gres.html)

如果设备上已有进程，而节点的 `AllocTRES` 没有 GPU、相应作业的 GRES 显示 `N/A`，仅看调度器会漏掉占用。设备文件的限制由 `task/cgroup` 执行。当前只启用 `task/affinity` 时，单独写入 `ConstrainDevices=yes` 仍无法提供这层隔离。作业内部的 CUDA 序号也可能被重新编号，应以宿主机 UUID 确认评测卡。[Slurm GRES](https://slurm.schedmd.com/gres.html) · [任务设备约束](https://slurm.schedmd.com/cgroup.conf.html)

临时验收可与作业方约定一个覆盖完整启动和提交的独占窗口。长期站点可使用独立 GPU 主机，或由管理员在维护窗口给科研作业划定可分配的设备文件，启用 `task/cgroup` 和设备约束，单独保留评测卡。让一个无 GPU 配额的普通作业和一个分到其他卡的作业分别验证设备边界后，再开放站点评测。[Slurm 设备文件分配](https://slurm.schedmd.com/gres.conf.html)

<a id="switch-gpu"></a>
### 给已有站点更换显卡

适用于已经启用 GPU 的 PostgreSQL Compose 站点。先按[共享节点单卡分配](#slurm-gpu)确认目标卡空闲且可独占。**换卡会暂时停止整个站点**，请预留数据库备份、恢复和完整评测自检的时间及空间。

在仓库根目录运行。示例选择宿主机的 1 号卡，换卡时只改 `--gpu` 后的序号，也可以用完整的 `GPU-…` UUID。默认安装目录是仓库的 `var/site`。安装在其他位置时，两条命令都加上 `--state "$SITE"`，传入原绝对路径。

使用当前源码，先检查目标卡。这一步不暂停接单。

```sh
.venv/bin/python scripts/upgrade_compose.py switch-gpu --gpu 1 --check-only
```

- `phase=checked` 表示此刻目标卡没有进程，设备记录也允许继续。预览不会预留显卡。
- `phase=unchanged` 表示已经在用这张卡。若评测进程已退出，按[在线恢复](#idle-worker-restart)处理。
- 如果提示目标卡上次启动未完成且环境不同，换一张卡检查，或在原环境查明中断原因。即使 `nvidia-smi` 显示空闲，也要保留原来的设备记录和任务日志。

确认可以停站后，先记下**原**显卡的 UUID 和原 GPU 容器的完整 ID。容器已经退出时也能查到。保留这两项，以便换卡失败时回退。

```sh
ORIGINAL_GPU_WORKER_ID=$(sh "$SITE/compose.sh" ps --all --quiet gpu-worker)
```

去掉 `--check-only` 后，工具会重新检查目标卡。

```sh
.venv/bin/python scripts/upgrade_compose.py switch-gpu --gpu 1
```

选中当前卡时返回 `unchanged`。选择另一张卡时，工具记录 UUID，暂停并排空提交，备份原数据库，在独立数据卷中用当前版本验证 CPU 和新卡的正确、错误提交，再通过原地址开放服务。已有运维暂停时传原 `--paused-token`，完成后保留该暂停。正常完成时返回 `active`、所选 GPU、健康状态和私有维护目录。换卡结果自动用于后续启动和升级。

换卡成功后，保留维护目录中的 `release.json`，以后[在线恢复 GPU](#idle-worker-restart)要用它。如果定时备份登记过来源，记得[重新登记新卷和容器](#backup-source)，再用更新后的定时任务做一次备份。

日常启停继续用原目录的 `compose.sh`。重新运行准备或启动工具时，`--gpu` 使用当前完整 UUID。完成换卡或版本切换后，启动工具沿用已经核验的辅导镜像 ID，即使宿主机设置了下载代理也会跳过镜像构建。

维护目录是原安装目录旁的 `gpu-switch-*`，包含私有快照及操作记录。保留该目录、原卷和已登记的锁。中断后可以重试同一个换卡命令。序号对应关系发生变化时使用原目标 UUID。需要恢复时执行下列命令，已提交切换决定的站点继续新代，决定之前的站点恢复原代。

```sh
.venv/bin/python scripts/upgrade_compose.py recover --state "$SITE"
```

<a id="resume-source-gpu"></a>
#### 回退时，原 GPU 进程在停站前就已退出

如果原网页已能访问、CPU 自检已通过，执行 `recover` 却仍不能恢复接单，先查维护时原 GPU 进程是否已经退出。通常的回退只重启本次维护停止的进程。站点启用了 GPU，就要等原卡也通过自检才能重新接单。

下面的命令只用于已经选回原站、候选服务已停止、原站还处于本次维护暂停的情况。使用当前源码里的维护命令。把 `WINDOW` 设为这次换卡的 `gpu-switch-*` 目录绝对路径，`ORIGINAL_GPU` 设为**原卡**的完整 UUID，`ORIGINAL_GPU_WORKER_ID` 使用换卡前保存的完整 ID。保留原安装目录和两个数据库卷。

```sh
.venv/bin/python scripts/resume_source_gpu.py \
  --state "$SITE" --output "$WINDOW" \
  --gpu "$ORIGINAL_GPU" --worker-id "$ORIGINAL_GPU_WORKER_ID" \
  --wait-gpu 600 --idle-for 90 --slurm-idle --start
```

- 先看能否启动时，去掉 `--start`。返回 `idle` 表示这次检查通过，显卡仍可被其他进程使用。非 Slurm 主机去掉 `--slurm-idle`。
- 返回 `workers-ready` 后，执行 `.venv/bin/python scripts/upgrade_compose.py recover --state "$SITE"`。确认 `admission` 为 `open`，再查看 `/health/` 中 CPU 和 GPU 的状态。
- 如果启动响应中断，用原来的 `--start` 命令检查已记录的启动。无法确认是否启动时保留现场。只有上次启动已经确认、同一容器随后又退出时，才在原命令末尾加 `--retry-exited`。这会重新核对原卡、队列和预约。

<a id="maintenance"></a>
### 排空后重建同一版本

先通知用户维护时间。在宿主保存本次维护 UUID，从原 Web 服务暂停新评测并等待现有队列、物理预约全部结束。中途退出可以从同一个 `TOKEN_FILE` 继续。

```sh
TOKEN_FILE=$(mktemp "$SITE/maintenance-XXXXXXXX") &&
.venv/bin/python -c 'import uuid; print(uuid.uuid4())' > "$TOKEN_FILE" &&
sh "$SITE/compose.sh" exec -T web python manage.py judge_admission drain \
  --token "$(cat "$TOKEN_FILE")" --timeout 180
```

确认返回 `admission=paused`，且 `queued`、`running`、`gpu_reserved` 均为零后，保留原卷重建。暂停评测期间，用户仍可修改草稿，直至 Web 停止。

```sh
sh "$SITE/compose.sh" down && sh "$SITE/compose.sh" up -d
sh "$SITE/compose.sh" ps
```

待 Web 启动后，使用 `sh "$SITE/compose.sh" exec -T web python manage.py judge_admission status` 查看状态。原暂停仍生效，`/health/` 会显示评测暂不可用。使用下列命令核对新容器的真实启动、心跳和评测环境，并用原 UUID 恢复。短时间内重建时，旧容器最后一次心跳可能仍在新鲜期内，核对实际启动可避免提前放开队列。

```sh
.venv/bin/python scripts/upgrade_compose.py resume --state "$SITE" \
  --token "$(cat "$TOKEN_FILE")"
```

确认 `admission=open`，并在 `/health/` 核对启用的评测器已为 `available`。排空超时或 worker 启动失败时保留原 token、任务和安装，查看具体 worker 日志。

<a id="database-backup"></a>
## 备份数据库和演练恢复

日常备份建议用下面的加密归档。只需要 PostgreSQL 原始备份做迁移演练时，可以直接[创建物理备份](#plain-database-backup)。两种方式都能在站点在线时使用。

<a id="scheduled-backups"></a>
### 每日加密备份

在运行站点的主机上，用管理这套 rootless Docker 的账号操作。需要 GnuPG、部署控制器的 Python 环境和[带备份工具的 PostgreSQL 镜像](#backup-tools)。进入项目目录，先指定原安装目录和三个独立的存储位置。

| 变量 | 用途 |
| --- | --- |
| `SITE` | 现有安装目录，包含 `installation.json` |
| `BACKUPS` | 每个站点单独使用的目录。保存密文和校验文件，可放在项目的 `var/` 下 |
| `KEY_DIR` | 备份密钥。另存一份到安全位置，恢复时需要原密钥 |
| `WORK` | 加密和恢复期间暂存明文。选空间充足的本地私有目录，预留几份完整数据库副本的空间 |

下面假设项目位于 `$HOME/PraxiMesh`。如果家目录在 NFS 上，请把 `WORK` 改成本机磁盘上的路径。所有目录使用绝对路径，避开符号链接。

```sh
SITE="$PWD/var/site"
BACKUPS="$PWD/var/backups/postgres"
KEY_DIR="$HOME/.config/praximesh"
WORK="$HOME/.local/state/praximesh/backup-work"
install -d -m 700 "$BACKUPS" "$KEY_DIR" "$WORK"
KEY="$KEY_DIR/backup.key"
TOOL=scripts/compose_encrypted_backup.py
```

首次配置时生成密钥。已有密钥时直接用原文件，工具不会覆盖它。

```sh
.venv/bin/python "$TOOL" generate-key --key-file "$KEY"
.venv/bin/python "$TOOL" create --state "$SITE" --directory "$BACKUPS" \
  --key-file "$KEY" --work-dir "$WORK"
```

成功后会得到 `praximesh-日期T时间Z.tar.gpg` 和同名的 `.json` 校验文件。文件名使用 UTC。记下输出的 `file` 和 `sha256`，或[自动另存摘要](#backup-checksums)。将密文和对应的发布包复制到另一处存储，密钥分开保管。

归档包含物理备份和 `recovery.json`。启用本地 AI 时还包含 `preview-secret.key`，此时原 Web 容器要能读取凭据卷。未启用 AI 时，只要原数据库可用，Web 和评测进程都可以离线。工具通过[标准输入向 GnuPG 传入密钥](https://www.gnupg.org/documentation/manuals/gnupg/GPG-Esoteric-Options.html)，解密后核对文件摘要，再从中启动断网数据库副本。只有副本通过清单、WAL 和站点身份检查后才发布密文。

<a id="backup-source"></a>
### Docker 重启后继续备份

Docker 重启时会在同一路径重新创建 socket。网页可能已经恢复访问，但普通备份命令仍会报 `The original Docker daemon and socket are required.`。想让定时备份跨过这种重启，请在**原 Docker 仍然运行时**登记一次备份来源。下列变量沿用上面的加密备份示例。

建议在完整的项目目录里登记。若把维护工具单独复制到主机上，请按原路径保留 `scripts/prepare_compose.py` 中 `COMPATIBLE_FILES` 列出的文件。启用本地辅导时，缺少仓库根目录的 `compose.ai.yaml` 会导致登记时报 `Backup pin-source failed (FileNotFoundError)`。

根据安装目录 `$SITE` 的位置选择下面一条命令。刚装好或从备份恢复的站点也可以立即登记。

**本地盘**上的安装目录只需登记 Docker 来源。

```sh
SOURCE_RECORD="$KEY_DIR/backup-source-$(date -u +%Y%m%dT%H%M%SZ).json"
.venv/bin/python "$TOOL" pin-source --state "$SITE" --output "$SOURCE_RECORD"
```

**NFS** 上的安装目录还要登记挂载点和共享目录。Docker 和数据库卷仍放在本地盘上。先用 `findmnt -T "$SITE"` 对照主机挂载配置。下面假设将 `storage:/projects` 挂载到本机 `/projects`，请换成自己站点的值。

```sh
SOURCE_RECORD="$KEY_DIR/backup-source-$(date -u +%Y%m%dT%H%M%SZ).json"
.venv/bin/python "$TOOL" pin-source --state "$SITE" --output "$SOURCE_RECORD" \
  --nfs-mount /projects --nfs-source storage:/projects
```

这条命令会生成版本 2 的来源记录，保存共享路径、安装和初始化目录及各自锁文件的身份。只在登记时指定这两个 NFS 参数。已按旧方式登记的站点可以趁原 Docker 还在运行时生成新记录，成功验证一份新备份后再更新定时任务。

两种登记方式都会返回 `source_sha256`。把它另存到可信位置，设置为 `SOURCE_SHA256`。以后创建备份时同时提供原记录和这个摘要。

```sh
.venv/bin/python "$TOOL" create --state "$SITE" --directory "$BACKUPS" \
  --key-file "$KEY" --work-dir "$WORK" \
  --source-record "$SOURCE_RECORD" --source-sha256 "$SOURCE_SHA256"
```

重启后先确认原 PostgreSQL 容器已正常运行。启用本地 AI 的站点还要等原 Web 容器启动。命令会核对主机和 Docker 程序、数据目录、当前发布、数据库集群、容器完整 ID 和卷的身份。传入了来源记录时，即使 socket 没变也要通过这些检查。没有传入记录的备份仍要求原 socket。

升级站点、换卡或重建容器都可能使旧记录失效。趁原 socket 仍可核对时重新登记，并同步更新定时任务中的路径和摘要。如果已经重启且没有有效记录，请保留原卷、安装目录与已有备份，先在隔离环境中[验证上一次备份](#portable-recovery)。不要修改安装文件中的 socket 编号或用现场文件临时算出新摘要替代原记录。

这份登记只用于备份。它不会改动安装身份或重启任何容器。GPU 评测和版本切换仍有各自的身份检查。[实际重启演练](../acceptance-compose-postgres.md#backup-docker-restart)

如果网页和 CPU 已经恢复，`recover-gpu` 却提示需要原来的 Docker socket，先保留原安装、任务记录和卷。可以用已登记的来源备份最新数据，再[在独立引擎恢复站点](#site-from-backup)。不要把新 socket 的编号填进旧安装或 GPU 挂载记录。

<a id="nfs-backup"></a>
### 主机重启后，安装目录所在的 NFS 设备号变了

这适用于**安装配置在 NFS、Docker 和数据库卷在本地盘**的 Linux 站点。主机重启后，同一份 NFS 共享可能获得新的设备号。此时网页和 CPU 评测可以正常运行，备份却可能在核对当前版本时报告 `Invalid active Compose generation or installation binding`。

先从主机挂载配置确认原服务器、导出路径和挂载点，用 `findmnt -T "$SITE"` 对照当前挂载。根据**重启前**的登记方式选择下一步。

| 原登记方式 | 现在怎样备份 |
| --- | --- |
| 登记时提供了 NFS 挂载点和共享目录，来源记录为版本 2 | 继续用[原加密备份命令](#backup-source)。只需原来源记录和摘要。挂载点、共享、目录和锁文件都要匹配。 |
| 只登记了 Docker 来源，记录为版本 1，站点还做过升级或换卡 | 使用下方的两份记录复核原安装。 |
| 只有版本 1 的来源记录，没有维护记录，或缺少其他可信记录 | 保留原安装及卷，先[验证已有的备份](#portable-recovery)，核对备份后的提交及账号变更。 |

**版本 1 的补充检查**需要以下两份记录及另存的 SHA-256。

- 上一节登记的 `SOURCE_RECORD` 和 `SOURCE_SHA256`。
- 最近一次成功升级或换卡的维护目录中的 `release.json` 和它的摘要。这里用的是**维护记录**，发布包里的同名清单不能代替它。

下面以挂载在 `/projects` 的 `storage:/projects` 为例。替换示例路径和服务器，沿用[每日加密备份](#scheduled-backups)的其他变量。

```sh
NFS_MOUNT=/projects
NFS_SOURCE=storage:/projects
RELEASE_RECORD="$PWD/var/upgrade-example/release.json"
.venv/bin/python "$TOOL" create --state "$SITE" --directory "$BACKUPS" \
  --key-file "$KEY" --work-dir "$WORK" \
  --source-record "$SOURCE_RECORD" --source-sha256 "$SOURCE_SHA256" \
  --nfs-mount "$NFS_MOUNT" --nfs-source "$NFS_SOURCE" \
  --release-record "$RELEASE_RECORD" \
  --release-record-sha256 "${RELEASE_RECORD_SHA256:?请填写重启前另存的维护记录摘要}"
```

确认输出中的 `verified` 为 `true` 后，给定时任务配置同样的参数，再手动触发一次。命令会核对原目录和锁、当前版本、容器、卷及集群，并在断网副本上检查新备份。它不会修改原来的设备号。GPU 或升级仍报身份不符时，按[重建站点](#site-from-backup)准备恢复。

尚未升级或换卡的站点没有这份维护记录。不要用故障发生后现算的摘要补登记。完成新安装后，可按上面的[版本 2 登记方式](#backup-source)提前保存挂载信息。

### 设置用户级定时器

若站点已有定时任务，先核对它的时间和输出目录，避免重复运行。新站可以复制[服务样例](../../deploy/praximesh-compose-backup.service.example)和[定时器样例](../../deploy/praximesh-compose-backup.timer.example)。在两份文件中把 `ConditionHost` 改为运行站点的主机名。服务文件中的 `%h` 表示家目录，按上一步实际使用的项目、Python、站点、密钥和备份路径修改各项。

```sh
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"
cp -n deploy/praximesh-compose-backup.service.example "$UNIT_DIR/praximesh-compose-backup.service"
cp -n deploy/praximesh-compose-backup.timer.example "$UNIT_DIR/praximesh-compose-backup.timer"
hostname
```

如果已经登记来源，在服务的 `ExecStart` 最后一行追加 `--source-record /绝对路径/backup-source.json --source-sha256 登记时的摘要`，换成实际路径和摘要。要自动另存校验值，再追加 [`--checksum-dir` 和目录的绝对路径](#backup-checksums)。这里不填备份密钥的内容。修改完两个文件后，先手动运行服务并确认有新备份，再启用定时器。

```sh
systemd-analyze --user verify "$UNIT_DIR/praximesh-compose-backup.service" \
  "$UNIT_DIR/praximesh-compose-backup.timer"
systemctl --user daemon-reload
systemctl --user start praximesh-compose-backup.service
journalctl --user -u praximesh-compose-backup.service -n 20 --no-pager
systemctl --user enable --now praximesh-compose-backup.timer
systemctl --user list-timers praximesh-compose-backup.timer
```

样例按主机本地时间每天 03:15 运行。用户级服务管理器重新启动时，[Persistent](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) 会为错过的计划补跑一次。长期无人登录的主机还要确认用户服务与 Docker 引擎在注销和重启后仍然可用。

<a id="backup-checksums"></a>

### 服务日志轮换后怎样找到原来的校验值

创建时加上 `--checksum-dir`，工具会把本次核验过的 SHA-256 和密文文件名写入单独的目录。每站使用一个私有目录，权限为 `0700`，放在密文、密钥、站点和明文工作目录之外。例如，首次配置时运行下面的命令。已登记备份来源的站点保留原来的 `--source-record` 等参数。

```sh
CHECKSUMS="$HOME/.local/state/praximesh/backup-checksums"
install -d -m 700 "$CHECKSUMS"
.venv/bin/python "$TOOL" create --state "$SITE" --directory "$BACKUPS" \
  --key-file "$KEY" --work-dir "$WORK" --checksum-dir "$CHECKSUMS"
```

例如，备份 `praximesh-20261212T191504Z.tar.gpg` 对应 `$CHECKSUMS/praximesh-20261212T191504Z.tar.gpg.sha256`。文件第一列是恢复时需要的摘要，第二列是密文文件名。另存一份到可信位置。两处目录如果在同一块磁盘上，磁盘损坏可能同时丢失两份记录。

如果看到 `Separate checksum not confirmed`，本次密文和配对的 JSON 已经保存，但命令会返回失败。先把本次输出的摘要和文件名另存到可信位置，再检查目录权限、空间及同名文件。工具不会覆盖旧记录。不要用事后重算的值补作原始记录。

<a id="检查备份和演练恢复"></a>
<a id="backup-history"></a>

### 检查最近的备份和缺失日期

下面两项检查只需要读取[备份目录](#scheduled-backups)中的密文和配对的 `.json` 文件。每个站点使用独立目录。检查时无需提供密钥或连接 Docker，也不会删除旧备份。

**最近一次备份是什么时候？** 例如，希望最新一份备份在 36 小时以内，可以把以下命令放进日常监控。没有备份、最新文件不完整、校验失败、已过期或时间在未来，命令都会返回非零退出码。

```sh
.venv/bin/python "$TOOL" check --directory "$BACKUPS" --max-age-hours 36
```

**过去一周每天都有备份吗？** 用 `audit` 检查连续几个日历日。时区按定时任务所在的地区设置。下例查北京时间截至昨天的七天，不会因为今天的任务还没开始而报警。

```sh
.venv/bin/python "$TOOL" audit --directory "$BACKUPS" --days 7 --timezone Asia/Shanghai
```

省略 `--timezone` 时使用 UTC。要核对指定时段，可加 `--through YYYY-MM-DD`。例如 `--days 2 --through 2026-12-13` 检查 12 月 12 日和 13 日。结束日期可以是今天，此时只能检查已经写好的文件。

| JSON 字段 | 如何看结果 |
| --- | --- |
| `covered_days`、`valid_backups` | 分别是有有效备份的天数和通过校验的文件数。同一天的三份备份只能覆盖一天。 |
| `missing_days` | 当天找不到任何通过校验的备份。先查定时器运行记录、磁盘空间和目录清理记录。 |
| `issues` | 逐一列出缺少密文或配对记录、权限或格式异常、摘要不匹配的文件。即使当天还有一份好备份，也会报告坏文件。 |
| `complete` | 每天都有备份且所有文件校验通过时为 `true`，退出码为 0。发现缺口或坏文件时为 `false`，退出码为 1。 |

使用了[独立校验目录](#backup-checksums)时，给 `check` 或 `audit` 加上同一个 `--checksum-dir`。这样能发现密文和 JSON 同时被替换或删除的情况。下面第一条检查最新备份，第二条适用于已连续另存满七个日历日的站点。

```sh
.venv/bin/python "$TOOL" check --directory "$BACKUPS" --max-age-hours 36 --checksum-dir "$CHECKSUMS"
.venv/bin/python "$TOOL" audit --directory "$BACKUPS" --days 7 --timezone Asia/Shanghai \
  --checksum-dir "$CHECKSUMS"
```

检查时段内的每份备份都要有对应的 `.sha256`，手动备份也算在内。缺失、格式或权限不符、内容不匹配时分别报告 `missing_checksum`、`invalid_checksum` 或 `separate_checksum_mismatch`。启用前的历史区间仍按原命令核对。

`audit` 会读取所选时段的全部密文，大量备份适合错峰检查。若检查期间文件变动，等备份写完再运行。日期来自文件名。要确认定时任务是否成功，查看服务日志。要确认数据能恢复，继续做下面的演练。

安装锁被占用时，等维护操作结束后再执行 `create`。强制关机后，检查 `WORK` 中残留的私有临时目录，确认对应任务已经结束再处理。

### 演练恢复

定期在恢复机上实际演练。将 `FILE`、`SHA256` 设为创建时另存的文件名和摘要，`BACKUPS`、`KEY` 和 `WORK` 改为接收端的私有路径。密钥和密文都需要 `0600` 权限。省略 `--extract-to` 时，只验证并清理临时副本。需要继续迁移时，指定私有父目录下尚不存在的目标目录。

```sh
DEST_SOCKET="${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}"
TRANSFER="$WORK/recovered-$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python "$TOOL" verify --archive "$BACKUPS/$FILE" --sha256 "$SHA256" \
  --key-file "$KEY" --work-dir "$WORK" --docker-socket "$DEST_SOCKET" \
  --extract-to "$TRANSFER"
```

成功后核对 `release_sha256`，把输出的 `record_sha256` 和 `backup_sha256` 分别作为下文的 `RECORD_SHA256` 和 `BACKUP_SHA256`，按[异地恢复演练](#portable-recovery)继续。导出目录里的明文包含数据库密码和应用密钥。已有归档不会自动删除。管理员需要按保留政策处理旧副本，切换前还要核对备份时点之后的新增数据和账号删除记录。

<a id="plain-database-backup"></a>
### 创建物理备份

在宿主机将 `SITE` 设为原私有安装目录。使用一个新的文件名，备份目录由当前用户所有、权限为 `0700`。这一操作可以在站点在线时运行，保存应用库、角色、安装记录和必要的 WAL。归档含账号及私有学习数据，文件权限为 `0600`。

```sh
BACKUPS="$HOME/praximesh-backups"
install -d -m 700 "$BACKUPS"
BACKUP="$BACKUPS/cluster-$(date -u +%Y%m%dT%H%M%SZ).tar"
.venv/bin/python scripts/compose_postgres_backup.py create \
  --state "$SITE" --output "$BACKUP"
```

妥善保存成功输出里的 `sha256`、`system_identifier` 和 `site`。将该摘要赋给 `BACKUP_SHA256`。验证主机需要正常的私有 rootless Docker 和安装所用的固定 PostgreSQL 17 镜像。全新的验证环境可先执行[备份工具检查](#backup-tools)，它会取得固定镜像。将备份以当前用户所有、权限 `0600` 的普通文件保存，并把 `DOCKER_SOCKET` 指向验证环境。恢复演练会临时用到归档和解包数据的空间。

```sh
.venv/bin/python scripts/compose_postgres_backup.py verify \
  --docker-socket "${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" \
  --backup "$BACKUP" --sha256 "$BACKUP_SHA256"
```

命令在临时匿名卷核对归档、PostgreSQL 清单及 WAL，实际启动断网的数据库副本，并以只读事务核对原安装记录、角色和应用表。结果应为 `verified: true`，集群和站点标识应对应创建时的记录。检查完成后容器及匿名卷自动清理。[PostgreSQL 备份核验](https://www.postgresql.org/docs/17/app-pgverifybackup.html)。

需要保留数据用于调查或迁移演练时，在同一 `verify` 命令末尾加 `--keep-copy`。成功输出包含已正常停止的完整容器 ID（`container`）、独立数据卷（`volume`）和卷内数据库目录（`pgdata`）。原站点继续使用原卷。下面的命令以同一 socket 将该副本挂到新的断网检查容器，读取已关闭集群的标识和状态。将输出中的完整容器 ID 赋给 `RECOVERY_CONTAINER`。

```sh
PG_IMAGE=postgres:17-alpine@sha256:e4cb93687b062cd25a0e8f672d85a7708235009d70d31f8a7698d9370092a9c4
docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" run --rm \
  --pull=never --network=none --read-only --user=postgres --cap-drop=ALL \
  --security-opt=no-new-privileges --volumes-from "$RECOVERY_CONTAINER:ro" \
  --entrypoint=pg_controldata "$PG_IMAGE" /var/lib/postgresql/data/cluster
```

应保留该停止容器对匿名卷的引用。确认演练结束、不再需要副本时，执行 `docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" container rm --volumes "$RECOVERY_CONTAINER"`，仅使用这次返回的完整 ID。

若报告镜像缺少备份或验证工具，可在安装所属的 PostgreSQL 容器检查 `sh "$SITE/compose.sh" exec -T postgres pg_basebackup --version`。验证端还需同一固定镜像中的 `pg_verifybackup` 和 `pg_waldump`。一次中断可能留下私有 `.partial` 文件，成功的创建操作会拒绝覆盖已有备份。宿主私有安装目录、可选 GPU 状态及 AI 凭据卷应另行保留。将副本接替现有站点前，还须处理备份之后的新增数据和账号删除。[独立演练结果](../acceptance-compose-postgres.md#physical-backup)。

<a id="upgrade-copy"></a>
## 在数据库副本上演练升级

要在升级前检查旧数据、Django 迁移和数据库权限，准备原安装目录、原安装记录所指的发布包、原备份及摘要，以及目标发布包和独立确认的摘要。选用能按发布清单镜像 ID 加载制品的私有 rootless Docker，备好固定的 PostgreSQL 镜像。原站点可以继续使用或保持关闭，演练不需要显卡。

```sh
STAGE="$HOME/praximesh-upgrade-$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python scripts/upgrade_compose.py stage \
  --state "$SITE" --backup "$BACKUP" --backup-sha256 "$BACKUP_SHA256" \
  --release "$TARGET_RELEASE" --sha256 "$TARGET_SHA256" \
  --docker-socket "${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" --output "$STAGE"
```

成功后，`$STAGE/cluster.tar` 是已迁移的私有 PostgreSQL 备份，`$STAGE/result.json` 记录其 SHA-256、两个发布摘要、实际新增的迁移和保留的数据量。命令先让旧 Web 镜像核对原迁移，再让目标 Web 镜像迁移副本并按目标版本重新授权。产出的归档经 PostgreSQL 原生校验和独立启动后才发布。即使目标发布没有新增迁移，两代应用和实际权限也会检查。可沿用上面的 `verify` 命令再次读取结果。

每次传入新的输出目录。命令异常退出时保留原目录，可执行下面的清理命令，再用新的目录重试。清理核对原目录、文件锁、daemon、容器 ID 和卷引用。遇到无法确认的对象会报告错误。

```sh
.venv/bin/python scripts/upgrade_compose.py cleanup --output "$STAGE"
```

演练归档只包含源备份时点的数据。当前站点后续发生的提交、草稿修改和账号删除仍在原库，站点切换需要维护窗口内的最终快照。[真实升级与故障验收](../acceptance-compose-postgres.md#upgrade-copy)。

<a id="unchanged-data"></a>

### 升级后应当保留每一条数据时

如果新版只调整了页面或评测逻辑，预期数据库内容完全相同，可以在上面的 `stage` 命令后加 `--require-unchanged-data`。使用[私有恢复文件](#portable-recovery)在另一台机器演练时也能加这个选项。

两版应用分别在隔离副本上按主键顺序读取业务表，比较每行内容、列名、类型、非空约束、主键和序列定义及当前状态。即使记录数相同，一份草稿被改写或一个序列多走了一步，也会导致核对失败。成功后，`result.json` 中的 `data_sha256` 是应用数据的摘要。要核对物理备份文件本身，请使用 `sha256`。

预期会新增表、调整列或转换数据时，沿用普通的 `stage`，按发布说明核对迁移结果。逐表核对需要额外读取数据，当前每次读取上限为 10 GiB，时间上限为 900 秒。检查超限或内容不一致时，这次演练不会发布新的 `cluster.tar`。原始备份仍可使用。[核对范围](../adr/137-compare-upgrade-data.md) · [两种镜像存储的恢复实测](../acceptance-compose-postgres.md#feedback-upgrade)

<a id="portable-recovery"></a>
## 从转移到恢复机的文件演练

要在原主机或原安装目录不可用时恢复数据库，在备份时同时保存私有恢复文件。下例从正在运行的固定版本 Compose 站点取在线备份。`SITE` 是原安装目录，`BACKUP` 是原站点之外的新私有目录。

```sh
BACKUP="$HOME/praximesh-backup-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -m 700 "$BACKUP"
.venv/bin/python scripts/compose_postgres_backup.py create \
  --state "$SITE" --output "$BACKUP/cluster.tar" \
  --recovery-record "$BACKUP/recovery.json"
```

需要停机切换前的最终数据时，改在下节的 `freeze` 命令添加 `--recovery-record "$WINDOW/recovery.json"`。它还会保存原库业务表和序列的冻结摘要。维护窗口中可以用相同参数重试。若在线备份中断在两个文件发布之间，保留已有的物理备份，用两个新文件名重新取一组。在线备份保存备份时点的数据，之后发生的修改和账号删除要在恢复计划中另行处理。

将物理备份、同一次操作的 `recovery.json` 和原发布目录中的 `release.json`、`source.tar.gz`、`images.tar` 保存到独立故障域。另行记录命令输出中的备份摘要和 `recovery_record.sha256`，以及目标发布清单的可信摘要。`recovery.json` 含数据库角色密码与应用密钥，应与备份一起加密保管。恢复机上使用私有目录和 `0600` 文件。准备一个私有 rootless Docker，并备好原固定的 PostgreSQL 镜像。

在恢复机上，从包含恢复命令的源码目录执行。各路径均可与原机不同。若恢复机使用另一种 Docker 镜像存储，`SOURCE` 仍指向私有恢复文件所绑定的原始发布包。只更换存储时，令 `TARGET` 指向同一应用在新存储上的包，使用该包自己的摘要。命令核对两包的冻结源码、源码归档、角色配置、评测策略及 GPU 契约，然后在目标机逐表逐序列比较数据。[获得等价发布包](releases.md#containerd-release)

```sh
TRANSFER=/absolute/private/recovery-inputs
SOURCE="$TRANSFER/source-release"
TARGET="$SOURCE"  # 同版本、同存储恢复。更换存储或升级时填对应的目标包。
DEST_SOCKET="$XDG_RUNTIME_DIR/docker.sock"
.venv/bin/python scripts/upgrade_compose.py stage \
  --recovery-record "$TRANSFER/recovery.json" --record-sha256 "$RECORD_SHA256" \
  --source-release "$SOURCE" --backup "$TRANSFER/cluster.tar" --backup-sha256 "$BACKUP_SHA256" \
  --release "$TARGET" --sha256 "$TARGET_SHA256" --docker-socket "$DEST_SOCKET" \
  --output "$HOME/praximesh-restored-copy"
```

同时更换存储和升级应用时，在上述命令追加 `--source-runtime-release /absolute/path/to/source-for-destination --source-runtime-sha256 "$SOURCE_RUNTIME_SHA256"`。它指定原应用在目标存储上的等价包，用于核对旧库。目标应用照常由 `--release` 指定。

输出目录须尚未存在。`result.json` 记录源和目标版本、迁移、业务计数及已复验的 `cluster.tar`。换存储时另记 `source_runtime_release`。恢复同一冻结应用时自动核对并报告 `data_sha256`。跨版本时也可以[要求数据库内容保持不变](#unchanged-data)。

可以用上文的 `verify --keep-copy` 将输出备份打开为独立卷。原始输入会保留，日常站点继续使用自己的数据库、设备和路由。永久接替服务还需核对最后写入点、域名、节点和可选服务的配置。[恢复设计](../adr/104-portable-compose-recovery.md)

<a id="site-from-backup"></a>
## 从加密备份重建站点

需要在新机器上继续做题，或者原 Docker 已经更换了 socket，可以用 `scripts/restore_compose.py` 恢复一套独立站点。只想知道备份是否可读时，用上面的 [`verify`](#演练恢复)。需要在原地址升级时，按[升级步骤](#apply-release)操作。

### 准备接收环境

使用符合[首次安装要求](#首次准备)的独立 rootless Docker。接收端可以预先缓存镜像。先确认引擎里没有容器、数据卷或自建网络，再备好[带恢复工具的 PostgreSQL 镜像](#backup-tools)。准备密文、另存的密文 SHA-256、密钥以及备份时所用的完整发布包。安装目录必须是新路径。临时工作目录和存放密文、密钥的目录权限为 `0700`，密文和密钥的权限为 `0600`。

下例在回环地址的 8019 端口恢复 CPU 评测。将 `ARCHIVE`、`ARCHIVE_SHA256`、`KEY`、`WORK`、`SOURCE` 和 `DEST_SOCKET` 设为接收端实际使用的值。路径都使用绝对路径。

```sh
RESTORED="$HOME/praximesh-restored-$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="$SOURCE"
# TARGET_SHA256 是接收端 release.json 的可信 SHA-256
.venv/bin/python scripts/restore_compose.py \
  --archive "$ARCHIVE" --archive-sha256 "$ARCHIVE_SHA256" \
  --key-file "$KEY" --work-dir "$WORK" --state "$RESTORED" \
  --source-release "$SOURCE" --release "$TARGET" --sha256 "$TARGET_SHA256" \
  --docker-socket "$DEST_SOCKET" --port 8019
```

| 需要恢复的能力 | 准备时的选项 |
| --- | --- |
| 换用另一种 Docker 镜像存储 | 把 `TARGET` 改成同一应用在接收端的[等价发布包](releases.md#containerd-release)，使用它的摘要。`SOURCE` 仍指向原包。先恢复同一版本，再单独升级。 |
| 单卡 CUDA | 原包和接收包都须包含 GPU 镜像。加 `--gpu GPU-完整物理UUID` 指定接收端已获准独占的空闲卡。要复用原卡，先确认原站已经停止使用它。可加[空闲采样选项](#wait-for-gpu)。新站重新建立设备锁和任务目录，自检通过后才能提交。 |
| 本地辅导 | 加 `--ai`。备份中须有原辅导凭据。模型镜像另按[首次安装步骤](#首次准备)准备。 |
| 更换服务凭据 | 在恢复命令末尾加 [`--rotate-secrets`](#rotate-secrets)。学员需要重新登录。 |

准备时会在断网副本上核对原集群、角色权限和迁移记录，逐表比较业务数据及序列，再写入专用新卷。备份中如有排队、运行中的提交或设备预约，工具会在创建新卷前停止。能访问原站时，先核对[评测状态](operations.md#judge-metrics)，等任务完成或按原记录恢复后重新备份。不要为迁移手工清空预约。

<a id="rotate-secrets"></a>
### 恢复时要不要换密钥

**普通迁机**可以省略 `--rotate-secrets`。服务沿用原凭据，在原地址访问时，未过期的登录会话可以继续使用。

**旧主机可能泄露了凭据时**，先在可信的接收机上，从独立保存的记录核对事发前的备份和发布包。用原备份密钥解密，在上面的 `restore_compose.py` 命令末尾加 `--rotate-secrets`。不要先启动旧站。这个选项只作用于同一应用版本的新副本。

1. 检查输出里的 `rotated_secrets=true`。工具在断网副本更换 PostgreSQL 管理员、Web 和评测角色的密码，以及初始化、Web、评测进程的应用密钥。带 `--ai` 时也会更换本地辅导凭据。业务表和序列要和原备份逐一相符。
2. 新站启动后，确认旧浏览器会话要求重新登录。用原密码登录，检查草稿、历史成绩和新提交。**个人密码、恢复码和 API 令牌仍然保留**。若这些凭据也可能泄露，请在重新开放访问前另行处置。只换服务密钥无法判断备份内容是否可信。
3. [另建备份密钥](#scheduled-backups)时，把 `generate-key --key-file` 指向一个新文件。更新备份任务的密钥路径和来源记录，再用新密钥实际恢复一次。保留旧密钥供读取历史备份。

关于旧会话的行为，参阅 [Django 的密钥说明](https://docs.djangoproject.com/en/5.2/ref/settings/#secret-key)和[恢复决策](../adr/148-restore-with-new-secrets.md)。

### 确认数据后再启动

成功输出包含 `prepared=true`、`services_started=false`、`counts` 和 `data_sha256`。先确认账号、草稿、提交和题目数，再启动新站。

```sh
sh "$RESTORED/compose.sh" up --build -d
curl --noproxy '*' http://127.0.0.1:8019/health/
```

如果备份时已暂停接单，新站会保留这个状态。网页此时可以访问，健康接口仍可能显示评测不可用。先看新进程的自检日志，再用暂停时保留的原 UUID 执行 `resume`。下面的 `TOKEN_FILE` 指向原来的私有文件。命令会核对新进程的启动时间、心跳和评测环境。

```sh
sh "$RESTORED/compose.sh" logs --tail 30 worker
.venv/bin/python scripts/upgrade_compose.py resume --state "$RESTORED" \
  --token "$(cat "$TOKEN_FILE")"
```

启用 GPU 的站点还要核对 `gpu-worker` 的日志，保存新容器的完整 ID。接单恢复后，检查 `evaluation` 和已启用的 `gpu_evaluation` 是否为 `available`。用原账号查看历史代码和成绩，再提交一次已知正确的答案。

### 切换到恢复后的站点

- 将日常运维命令的 `--state` 和 `compose.sh` 路径换成新安装目录。[重新启动 GPU 进程](#idle-worker-restart)时使用新容器的 `--worker-id`。在这套安装上完成升级或换卡后，改用新操作的 `--release-record`。
- 趁接收端的原 socket 仍然可用，[重新登记备份来源](#backup-source)。同步更新备份任务中的安装目录、来源记录和可信摘要。先手动运行一次，再检查下一次定时备份，并在独立引擎[验证新密文](#portable-recovery)。
- 保留原卷和恢复所用的发布包。新站接收写入后，直接退回旧卷会丢失后来的提交、草稿及账号删除记录。参阅[常驻站点原地址切换实测](../acceptance-compose-postgres.md#host-handover)。

默认绑定 `127.0.0.1`。回环地址也可由同一台主机上的其他用户访问，真实用户数据应在受控的接收机上恢复。原备份中仍有旧密钥和账号信息。切换访问入口前，核对备份时间之后的提交、数据修改和账号删除，停止原站写入，避免两套站点同时接收业务。

**准备中断时**，保留原备份和接收端安装目录。`restore-intent.json` 记录本次操作编号，Docker 卷标签 `org.praximesh.restore` 可用于比对。失败后可能留下含用户数据的卷、私有备份或临时文件。工具不会接管已有目录或同名卷。先查清失败阶段和数据归属，再用空引擎和新目录重试。

<a id="freeze-source"></a>
## 维护窗口内冻结原站点

需要取得包含所有已提交写入的最终快照时，先通知用户维护时间。下列操作会暂停评测、排空任务和 GPU 预约，停止该安装的 Web、worker 及可选辅导服务，并撤销两个运行角色对原数据库的连接。PostgreSQL 保持运行。此时网站进入停机维护。

```sh
WINDOW="$HOME/praximesh-maintenance-$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python scripts/upgrade_compose.py freeze --state "$SITE" --output "$WINDOW"
```

`$WINDOW` 须为新的绝对路径，位于安装目录之外。`source.json` 给出最终备份文件、可信 SHA-256、原集群、源发布和冻结数据摘要。命令从备份实际启动断网副本，同时两次核对原库数据。写入中断后用同一目录重试会保留此前尝试。若评测已由你暂停，在命令中加 `--paused-token "$TOKEN"`，使用原 UUID。恢复后该暂停仍生效。

冻结期间，原站点的 `compose.sh` 会拒绝普通启停操作。要重新开放原站点，执行下面的命令。它只启动本次维护停止的原容器，CPU 与已配置的 GPU worker 须针对原实例重新发布健康状态。

```sh
.venv/bin/python scripts/upgrade_compose.py recover --state "$SITE"
```

确认输出中的健康状态和浏览器中的原地址。冻结前已存在的暂停仍由原操作者用同一 token 恢复。原库重开后会继续接收写入，较早快照留作恢复与升级演练。

<a id="apply-release"></a>
## 在原地址升级已有站点

准备正在使用的私有安装目录、原发布包、经独立核对摘要的目标发布包，以及能容纳两个物理备份和一个新数据卷的空间。先在[在线备份副本上演练](#upgrade-copy)，再安排停机窗口。GPU 站点须使用匹配原节点的四镜像包，并为完整启动自检、正确与错误提交留足独占时间。

在[一次单卡站点升级](../acceptance-compose-postgres.md#results-upgrade)中，网页停机约 18 分钟。实际时间取决于数据量、存储速度和评测环境。可以在升级前用测试账号提交一道题，再另存一份不同的草稿。保留浏览器登录状态，方便切换后核对。

```sh
SITE=/absolute/private/installation
WINDOW=/absolute/private/version-change
TARGET=/absolute/path/to/new-release
TARGET_SHA256=目标发布清单的可信SHA256
.venv/bin/python scripts/upgrade_compose.py apply \
  --state "$SITE" --output "$WINDOW" --release "$TARGET" --sha256 "$TARGET_SHA256"
```

`apply` 可以从运行的站点开始，也可以接续同一目录的 `freeze`。已有运维暂停时须同时提供原 `--paused-token "$TOKEN"`。工具停止原服务、撤销运行角色连接并取得最终快照，在独立副本上迁移和重授权限，然后在原地址启动新代。应用版本升级保留原目录内容、会话、成绩、草稿及可选的本地 AI 凭据。维护期间原地址会暂时断开。GPU 和 CPU 候选使用正常队列验证正确及错误提交，再开放 Web。

切换成功后，用原会话打开上次的成绩页和题目编辑器，分别核对提交时的代码与后来保存的草稿。再试一次正式提交。保留 `$WINDOW/release.json`。如果定时备份登记过来源，请趁当前 Docker socket 仍可核对时[重新登记](#backup-source)，更新任务中的记录路径和摘要。手动触发一次备份，在独立引擎[验证新密文](#portable-recovery)。

命令中断后，使用完全相同的 `apply` 参数继续该次升级。需要回退且候选任务及预约已排空时，可执行 `.venv/bin/python scripts/upgrade_compose.py recover --state "$SITE"`。在选择新卷前，`recover` 恢复原版本。选定新卷后，`recover` 继续该版本，新 Web 接收的写入和删除会保留。端点开放后可检查原 URL 的 `/health/`，再用原账号核对历史及私有草稿。原先由运维人员暂停的评测继续保持暂停。运行命令须保留已登记的原容器身份。遇到丢失或同名替代时，保留操作目录和两个卷供核查。

`$WINDOW/source.json` 标识最终备份，`$WINDOW/release.json` 记录实际生效的版本、端口和验证结果。日常启停继续用同一条 `sh "$SITE/compose.sh" ...`。保留安装目录中各代的配置、原发布包、旧数据库卷、新卷及其停止的恢复容器。它们分别用于核对数据和服务身份。新代运行中的数据库可继续通过[正常备份入口](#database-backup)导出。

<a id="gpu-check-recovery"></a>
### 候选站点验证 CUDA 提交时 worker 退出

同卡升级期间，若候选 worker 在隔离服务启动时异常退出并留下预约，站点会维持停机。如果第一份正确解已通过，等待第二份错解的租约到期。如果第一份就遇到平台错误，等待第二份在队列中自然超时，排队时限为十分钟。等原命令退出，确认[该卡没有其他作业或计算进程](#slurm-gpu)，再用原来的 `SITE`、`WINDOW`、`TARGET` 和 `TARGET_SHA256` 重跑上方的 `apply` 命令。保留原有的暂停参数。为重新执行整套 GPU 启动检查及两份正式提交预留时间。

工具只允许在原库仍冻结、候选 Web 未启动、CPU 验收仍有效、两份固定提交均结束、唯一预约属于本轮在执行前失败的任务且任务容器已移除时，重启原 GPU 容器。原 worker 完成物理恢复后，工具确认旧轮已清理，再分配新轮次。若清理响应丢失，重试仍核对原轮。整个操作最多 16 轮。成功记录在 `$WINDOW/release.json` 的 `transition.gpu_recoveries` 中。

恢复启动在自检期间中断时，保留两个卷、维护目录和原预约。确认卡空闲后，仍用同一条 `apply` 命令。工具会核对上一次启动和退出时间、原镜像、已清理的维护任务及尚未就绪的设备，再从头执行自检。每轮最多尝试 16 次恢复启动。没有匹配记录、存在其他预约或原容器身份不符时应保留现场供排查。不要手工重启候选容器、删除日志或修改预约。恢复途中工具会阻止过早回退。[恢复条件与限制](../adr/115-compose-candidate-gpu-recovery.md)

## 新库初始化失败时

先查看本次安装的 `sh "$SITE/compose.sh" logs --tail 50 bootstrap postgres`。若第一步迁移报告 `auth_user` 不存在，核对实际使用的 Web 镜像。以下检查使用已校验的发布目录、其中的不可变 Web 镜像 ID，以及这次安装所用的 Docker socket。

```sh
WEB_IMAGE=$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["web"])' "$RELEASE/release.json") &&
docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" run --rm --pull=never \
  --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  "$WEB_IMAGE" python -c 'import django,sys; from pathlib import Path; p=Path(django.__file__).parent/"contrib"; missing=[app for app in ("auth","contenttypes","sessions") if not (p/app/"migrations"/"__init__.py").is_file()]; print("Missing Django migration packages:", missing); sys.exit(bool(missing))'
```

若输出了缺失项，应保留原库和安装目录，检查该 daemon 的实际数据目录及文件保留策略。在独立、健康的私有镜像存储中重新导入经校验的完整发布包，可以验证新安装。已有站点恢复仍需其原绑定和数据。[实际缓存故障记录](../acceptance-compose-postgres.md)。

## 版本变化与恢复边界

准备命令绑定原安装。升级后重新准备时使用当前发布包、当前设备 UUID、原目录和原安装选项。设备通过[换卡命令](#switch-gpu)更换，变更密钥、daemon 或目录需要单独的迁移安排。不要手工编辑生成的 `.env`、`installation.json` 或初始化标记来绕过检查。数据库元数据和宿主标记共同区分新安装与已绑定安装，丢失原库不能自动重建为空站点。

原 Docker 和数据卷仍可用时，先[用副本演练迁移](#upgrade-copy)，再[在原地址升级](#apply-release)。原卷无法使用时，可从加密备份在[独立引擎重建站点](#site-from-backup)。[恢复演练](../acceptance-compose-postgres.md#restored-site)在同一台主机上使用了两套独立的 Docker，恢复后原账号能继续做题。跨主机接替、域名切换和真实故障后的数据核对仍需在目标环境验证。
