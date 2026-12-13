# 容器 GPU worker：构建、配置与启动

已有 PostgreSQL，想在 Linux x86_64 主机上单独管理一张显卡时，可按本页安装 GPU worker。评测期间需要独占设备。全新站点同时需要 Web、CPU 评测和本地 AI 时，可直接使用[PostgreSQL Compose](compose-postgres.md)。需要域名、受控升级和发布恢复时，使用[生产 GPU 入口](production.md#gpu-release)。对应的实际运行记录见[协调器验收](../acceptance-gpu-site.md#public-command-success)和[独立 Compose 验收](../acceptance-compose-postgres.md#gpu-compose)。

GPU worker 继续使用站点现有的账号、题目版本、GPU 预约和队列。可信控制容器使用数据库网络和私有 Docker socket。学员任务继续在单独的无网络 gVisor guest 中运行，拿不到这些挂载或数据库凭据。启动时，worker 初始化设备、完成 24 项检查并生成本次启动的私有凭证。运行时，它还负责领取任务、处理取消请求，以及在设备异常时停止接单。

[节点绑定](#coordinator-binding) · [启动与停止](#worker-lifecycle) · [就绪检查](#readiness-observation) · [恢复评测](#worker-recovery) · [发布与回退](#whole-site-release)

## 先准备哪些条件

- 现有应用 PostgreSQL、专用 worker 登录角色和可达的数据库网络。角色沿用[生产部署](production.md)的最小权限。不能用数据库所有者、超级用户或 Web 角色代替。检查也会拒绝多余的列权限、授权转授和序列权限。
- 同一普通用户的私有 rootless Docker、cgroup v2/systemd 委派，以及实际 CPU、内存、无 swap、PID 限制。容器控制端为 1 CPU、512 MiB、128 PID。任务总预算另按原契约执行。
- 固定 runsc、NVRTC 和 Docker CLI 归档，来源及摘要见 [GPU 离线制品](gpu.md#提前保存固定镜像减少下载依赖)和[控制镜像](gpu.md#container-controller)。本机 NVIDIA open 驱动及受信系统库目录必须与制品匹配。
- 对真实设备的读取、映射与执行须已有明确授权。开始完整启动前须有独占空闲单卡。只允许非 GPU 开发时，可以运行本文最后的无设备验收，不能执行新安装的 `--initialize` 或启动 `gpu-worker`。
- 所有控制器使用同一持久私有状态和锁目录。原宿主仍有任务或预约时，先由原后端完成恢复。不要另建锁目录规避竞争。

宿主 procfs 必须递归只读且为 `rprivate`。Docker 的递归只读子挂载依赖 Linux 5.12 及以上。启动端仍检查实际挂载，条件不符会拒绝启动。[Docker 说明](https://docs.docker.com/engine/storage/bind-mounts/#recursive-mounts)

可信 GPU worker 还须使用 `pid: host`，才能完整观察外部 NVIDIA 进程。新版 Compose 已声明此项。无设备 `gpu-check` 和学员任务保留私有 PID。当前支持 rootless daemon 未启用 SELinux 容器隔离、且保留默认 seccomp 的环境。不通过关闭现有安全策略兼容其他环境。旧镜像和旧私有 PID worker 不满足新版就绪契约，不能只更改启动参数重用旧凭证。PID 命名空间的设计和旧版本兼容规则见 [ADR-086](../adr/086-gpu-observer-pid-namespace.md)。

## 构建固定镜像，不访问 GPU

调试专用 worker 时使用下方本机构建目录。需要将 Web、CPU worker 和 GPU 镜像作为同一版本保存、传递或核验时，使用[统一四镜像发布包](releases.md#gpu-release)。发布包的无设备导入验收也集中在该指南，当前不自动激活或升级 GPU 服务。

在仓库根目录和独立开发环境操作。输出目录每次使用新名称，构建不会覆盖旧包。下面同时构建可信应用 worker 和单卡任务镜像。省略最后两个归档参数时只构建应用 worker。

```sh
install -d -m 700 var/gpu-worker var/gpu-worker/docker-client
export PRAXIMESH_DOCKER_SOCKET="/run/user/$(id -u)/docker.sock"
export PRAXIMESH_GPU_BUILD="$(pwd)/var/gpu-worker/build-$(date +%Y%m%d-%H%M%S)"
export PRAXIMESH_GPU_DOCKER_CONFIG="$(pwd)/var/gpu-worker/docker-client"

.venv/bin/python scripts/build_container_worker.py \
  --docker-socket "$PRAXIMESH_DOCKER_SOCKET" \
  --docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz \
  --management-library-dir /usr/lib64 \
  --output "$PRAXIMESH_GPU_BUILD" \
  --tag praximesh-gpu-worker-local \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz
```

其他发行版使用实际受信系统库目录。此步骤只读取驱动版本文件及库文件，不查询设备、不初始化 CUDA。依赖按 `requirements.lock` 的版本和哈希安装。构建上下文、日志、镜像 ID、管理制品及任务驱动清单保留在输出目录。Docker 构建仍可能需要网络获取固定基础镜像和 Python 包。

`worker-image.json` 记录应用镜像、源码身份、完整管理清单，同时构建任务时还包含 `task_image` 和 `driver_manifest`。使用不可变 ID 运行，不能将浮动标签写入正式配置。不要提交这些本机制品、数据库配置或运行状态。

## 新安装的私有配置

先在私有位置创建一个 0600 JSON 文件，例如 `var/gpu-worker/database.json`，在本机编辑其中的连接信息：

```json
{
  "url": "postgresql://WORKER_USER:URL_ENCODED_PASSWORD@DATABASE_HOST:5432/APP_DATABASE",
  "sslmode": "verify-full"
}
```

密码中的特殊字符须做 URL 编码，URL 不接受 query 或 fragment。远程数据库使用 `verify-full` 并在状态目录放置 0600 的 `database-ca.pem`。连接会同时验证证书和主机名。`require` 仅要求 TLS。同机隔离网络内未配置 TLS 的自有测试数据库可显式使用 `disable`。不要把密码放在下面的命令参数或环境变量中。

以下初始化会读取指定 GPU 的身份和完整进程列表，但不执行内核。需要已有设备读取授权。发现外部进程时拒绝继续，不停止其他账号的进程。`PRAXIMESH_GPU_STATE` 必须是本次新安装的绝对路径。升级或已有控制器不得使用 `--initialize` 创建另一套状态。

```sh
export PRAXIMESH_GPU_STATE="$(pwd)/var/gpu-worker/control"
export PRAXIMESH_GPU_UUID='GPU-填写已授权设备的完整UUID'
export PRAXIMESH_GPU_TASK_IMAGE="$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["task_image"])' "$PRAXIMESH_GPU_BUILD/worker-image.json")"

.venv/bin/python scripts/configure_container_worker.py \
  --initialize --gpu "$PRAXIMESH_GPU_UUID" \
  --docker-socket "$PRAXIMESH_DOCKER_SOCKET" \
  --worker-image-manifest "$PRAXIMESH_GPU_BUILD/worker-image.json" \
  --state "$PRAXIMESH_GPU_STATE" --worker-id gpu-node-0 \
  --task-image "$PRAXIMESH_GPU_TASK_IMAGE" \
  --driver-manifest "$PRAXIMESH_GPU_BUILD/task/context/driver/manifest.json" \
  --database-file var/gpu-worker/database.json
```

已有完整 v4 挂载清单但尚无 `worker.json` 时，省略 `--initialize` 及其三个初始化参数。工具使用原锁，原子创建配置，不覆盖已有文件。默认 `enabled=false`，只能做只读预检。只有明确准备开始真实验收时才允许 `enabled=true`。`--enable` 可用于已有执行授权的新安装。

使用 `verify-full` 时，初始化后将可信数据库 CA 写入 `$PRAXIMESH_GPU_STATE/database-ca.pem`，权限 0600。配置工具和 worker 不迁移数据库、不发布题目、不创建账号，也不会把检查结果设为正式成绩。

<a id="coordinator-binding"></a>

## 将原节点绑定到发布协调器

此入口把原 GPU 节点绑定到 PostgreSQL/HTTPS [发布协调器](production.md#gpu-release)，与独立 Compose worker 配置二选一。节点认领后由公共 `apply/recover` 执行代际切换、完整启动、候选验证及恢复。绑定本身不开放 GPU 提交。

已有 worker、任务或预约的状态不能使用首次绑定。保留其原目录、锁和数据库，由原后端恢复。不能删除 `worker.json`、活动记录或另建锁目录来通过检查。

尚未初始化的新节点，可在已获设备读取授权、确认独占条件后，只准备原私有身份，暂不写 worker 数据库连接。沿用上文构建产生的 `PRAXIMESH_GPU_BUILD` 和原 rootless socket。这条命令会读取 GPU 元数据，**不属于无设备检查**：

```sh
.venv/bin/python scripts/configure_container_worker.py \
  --initialize --prepare-only \
  --gpu "$PRAXIMESH_GPU_UUID" \
  --docker-socket "$PRAXIMESH_DOCKER_SOCKET" \
  --worker-image-manifest "$PRAXIMESH_GPU_BUILD/worker-image.json" \
  --state "$PRAXIMESH_GPU_STATE"
```

在已初始化站点的私有部署配置中增加以下 `gpu` 对象，填实际绝对路径及规范 UUID（`GPU-` 前缀、其余十六进制字母小写），保留所有原字段和密钥：

```json
"gpu": {
  "state": "/absolute/path/to/original-gpu-state",
  "docker_socket": "/run/user/UID/docker.sock",
  "device": "GPU-填写已授权设备的完整UUID"
}
```

显式使用与 CPU 协调器相同的 daemon、配置及部署状态目录：

```sh
DOCKER_HOST="unix://$PRAXIMESH_DOCKER_SOCKET" \
  .venv/bin/python scripts/deploy.py \
  --config /absolute/path/to/deployment-config.json \
  --state /absolute/path/to/deployment-state attach-gpu
```

`attach-gpu` 本身只核对已有私有文件和 Docker 身份，不查询或映射 GPU，不启动 worker、连接数据库或切换代理。它先保存部署侧意图，再写入原节点的 `deployment-owner.json`，最后确认配置摘要。成功状态为 `gpu_attachment: attached`。不能借此修改数据库密码、网络或其他配置。绑定后独立配置工具拒绝写入该节点。

中途退出时，用完全相同的配置和路径重跑 `attach-gpu`。它只接受原意图、原锁及原安装身份。遇到其他所有权记录、未知文件或已存在的 worker 配置会保留记录并失败。绑定未确认前不执行 `apply`、`recover` 或 `maintain`。常规 `status` 仍遵守配置摘要，不能据此绕过未完成的绑定。不要手工修改摘要或认领记录。

不占 GPU 的绑定验收使用合成元数据、自有临时状态、真实 rootless daemon 和进程锁，四个实际 SIGKILL 位置覆盖意图、临时文件、所有权记录及确认。只允许 Docker `info`，不启动数据库、代理或任何容器：

```sh
.venv/bin/python scripts/deploy_gpu_acceptance.py \
  --docker-socket "$PRAXIMESH_DOCKER_SOCKET" \
  --output "test-results/gpu-attachment-$(date +%Y%m%d-%H%M%S)"
```

输出目录必须是新目录。此检查不执行上面的元数据初始化，也不证明 CUDA、GPU 队列或升级成功。设计见 [RFC-022](../rfcs/022-gpu-release-coordination.md)。

<a id="generation-configuration"></a>

### 协调器管理的代际配置

已绑定的节点要求私有 `deployment-generation.json` 与 `worker.json`、原所有权、原目录/锁和安装身份一致。代际记录还绑定数据库、worker 登录角色、发布包及 worker 镜像契约。命令会在 Django 初始化后、取得原设备锁后分别重读完整快照。配置或记录变化时停止，不进入启动探针或领取任务。

已实现身份校验、配置生成和协调器内部的双文件持久发布。发布必须持原协调器/设备锁，确认实际维护路由、原 worker 已停止且禁止自动重启、任务 journal 已清理，以及旧库与目标库都在本次暂停下排空并无物理预约。部署日志保存原目标。节点上的 `deployment-config-transition.json` 在整个切换中阻止 worker 读取，包括标记写到一半的情况。中断只可继续原意图，未知内容保留并失败。

这是公共发布命令内部使用的配置流程。容器控制组件见[下节](#worker-lifecycle)。不要手工创建代际记录、移除发布中标记、修改摘要或对已绑定节点套用独立 Compose 的启用步骤。旧独立 worker 配置保持原行为。旧四镜像包仍可核验，配置发布只接受显式声明 `worker_configuration: generation-pair-v1` 的兼容制品。

文件/配置与启动边界的无设备组件检查可运行：

```sh
.venv/bin/pytest -q tests/test_container_deployment_config.py \
  tests/test_container_worker_config.py tests/test_container_worker.py \
  tests/test_deploy_gpu.py tests/test_deploy_gpu_config.py \
  tests/test_deploy_gpu_config_database.py
```

上述检查使用实际临时文件、文件锁及 CPU 子进程中断，数据库、代理和容器状态使用显式替身。PostgreSQL 行锁、暂停归属和孤立预约检查使用一次性数据库入口：

```sh
.venv/bin/python scripts/postgres_tests.py -q tests/test_deploy_gpu_config_postgres.py
```

当前实际范围见 [G45](../acceptance-g45.md) 与 [G46](../acceptance-g46.md)。跳过的 PostgreSQL 检查不算通过，文件中断结果也不能替代真实镜像、GPU 或完整部署验收。新协议已纳入 GPU/worker 源码契约，使用时必须构建并验证新镜像，不复用旧 GPU 凭证。

<a id="worker-lifecycle"></a>
### 协调器内部的容器生命周期

`scripts/deploy_gpu_worker.py` 为公共发布命令提供固定预检和 worker 的创建、启动、停止与原意图重试。预检只读挂载私有配置并连接内部数据库网络。正式 worker 使用原状态、socket、递归只读 procfs 和所选单卡管理映射。凭证不进入参数或容器环境，Docker 客户端使用临时空配置。

创建前保存意图，核验完整运行契约后登记 ID，再允许启动。每次新启动要求本次操作的预检，且预检开始不早于上一 worker 的实际退出时间。记录启动意图后释放设备锁，由 worker 取得原锁。同一启动实例被暂停或重启时不算成功。停止只操作原 ID、契约与启动时间，不抢 worker 的设备锁、不持队列行锁等待、不清空任务或预约。原对象丢失、未知同名对象和未确认的生命周期都须保留现场，不能以删除日志或手工运行 Docker 来绕过。

新生命周期 schema 2 在创建时固定原 daemon 的实际 OOM 分数，并在每次新启动前核对原 socket/peer/出生时间与默认值。摘要只归一 OOM killer 仍启用的 `false/null` 表示，不忽略分数或其他设置。旧 schema 1 的创建摘要不改写。原操作中正常退出、且配对 worker 从未启动的旧预检可由正常恢复追加退役证明，不能据此重新启动。不要修改 daemon、原日志或容器设置来消除摘要报错，规则见 [ADR-081](../adr/081-rootless-worker-oom-contract.md)。

不访问 Docker 或设备的组件检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_worker.py tests/test_deploy_gpu_oom.py \
  tests/test_deploy_gpu_config.py tests/test_deploy_gpu_config_database.py
```

此入口使用真实私有文件、文件锁和协调器 CPU 子进程，Docker、数据库及代理使用测试模型。PostgreSQL 使用上节的一次性数据库命令。组件检查范围见 [G47](../acceptance-g47.md) 和 [ADR-063](../adr/063-durable-gpu-worker-lifecycle.md)。实际 Docker、GPU 启动、队列、发布与恢复的结果见[独立站点验收](../acceptance-gpu-site.md#public-command-success)。

<a id="readiness-observation"></a>
### 协调器内部的就绪观察

`scripts/deploy_gpu_readiness.py` 将原运行实例、配置、冻结发布环境及数据库状态一起核对。固定 runtime、runsc、NVRTC 和 Docker CLI 声明从已验证的归档字节读取，不执行归档 Python。设备须属于本代 worker，完整启动后发布的心跳仍新鲜，全部待执行任务和物理预约均已排空。同名旧启动或不同环境不能通过。

每次快照使用单条只读 SQL，环境检查后重新观察容器、心跳与数据库。等待从原容器启动时间计算完整预算，超时保留原容器及任务记录。公共 `apply` 在候选准备和开放时重新核对实际启动与队列状态。[发布与恢复操作](production.md#gpu-release)。

不调用实际 Docker 或设备的检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_readiness.py \
  tests/test_deploy_gpu_readiness_database.py
```

测试使用真实临时文件/源码归档和明确的 Docker、数据库模型，不能证明实际 worker 已就绪。数据库只读事务、其他设备孤立预约及心跳不被阻塞的检查已纳入 `tests/test_deploy_gpu_config_postgres.py`，执行入口见上节。具体结果和未执行项见 [G48](../acceptance-g48.md)。

<a id="worker-recovery"></a>
### 协调器内部的原库恢复

`scripts/deploy_gpu_recovery.py` 将原实例停止、新预检、同一容器启动及完整就绪观察串联为持久流程。输入必须匹配当前私有配置和原数据库。不能先改配置或冻结任务所属库，再去另一个库恢复。已记录开放意图时，只恢复已开放的当前代。

中断后沿原操作继续。等待中的实例保留原启动期限。已确认退出的本次启动可以在下一次恢复调用中开始新尝试，保留前次记录。最多十六次 worker 尝试，每次最多十六个失败预检，达到边界会保留现场并停止自动处理。成功仍须重新观察。未完成记录阻止配置发布，任务和物理预约只由原 worker 的真实清理协议处理。

不占 GPU 的组件及协调器进程中断检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_recovery.py \
  tests/test_deploy_gpu_worker.py tests/test_deploy_gpu_config.py
```

本专项的文件、锁和被终止进程是真实的，Docker、数据库及设备就绪是显式模型，范围见 [G49](../acceptance-g49.md)。公共 `recover` 现已按原状态选择 GPU 恢复。内部 CPU 方法仍拒绝已有 GPU 状态，不能删除记录来绕过。真实镜像、数据库、GPU 启动与整站恢复另见[站点记录](../acceptance-gpu-site.md#public-command-success)。

<a id="database-freeze"></a>
### 协调器内部的原代停机与冻结

内部 `quiesce` 现在区分 CPU 和 GPU 发布代。GPU 路径须在原操作的暂停与维护路由下，先确认所有任务和预约已排空，再停止原 GPU worker。取得原设备锁并复查容器、原启动和 journal 后，才停止 Web/CPU worker、冻结原数据库。候选失败时，残余任务必须先按[原库恢复](#worker-recovery)完成清理，不能直接冻结后换库。

GPU 数据库冻结持有排空锁，直到 runtime 连接权限撤销和现有连接终止。只在这段事务内保留本次检查的精确 owner 连接，其他 owner 或未知连接仍拒绝。事务关闭和最终身份检查结束后，目标库必须没有任何会话。中断重试重新核对原状态，失败不自动解冻或清空预约。

不使用实际 Docker、数据库或 GPU 的检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_quiescence.py tests/test_deploy_gpu_freeze.py
```

实际 PostgreSQL 检查使用自有临时数据库与角色，覆盖 CONNECT 撤销、原会话终止、行锁和失败重试：

```sh
.venv/bin/python scripts/postgres_tests.py -q tests/test_deploy_gpu_freeze_postgres.py \
  tests/test_deploy_gpu_config_postgres.py
```

本专项的模型范围见 [G51](../acceptance-g51.md)。停止/冻结已接入[整站编排](#whole-site-release)，实际公共命令结果另见[站点验收](../acceptance-gpu-site.md#public-command-success)。组件检查不替代目标主机验证。

<a id="whole-site-release"></a>
### 协调器内部的整站发布与恢复

`scripts/deploy_gpu_release.py` 为公共 `deploy.py apply/recover` 执行安装、升级和失败恢复，记录完整前代、候选代、冻结包路径与恢复尝试。维护者按[生产 GPU 入口](production.md#gpu-release)操作。不直接调用内部方法或修改私有日志绕过门槛。

| 场景 | 内部流程和数据保留 |
| --- | --- |
| 首次 GPU 安装 | 新建自有数据库、迁移、授予最小权限、暂停并验证候选。只有显式初次安装才导入内容 |
| CPU→GPU、GPU→GPU | 原库排空和冻结后复制到独立候选库。保留用户数据与内容，验证完成后保存开放决定再开放 |
| GPU→CPU | 原 GPU 库先恢复、排空、停止、冻结并退出配置。原节点、任务与验证历史保留 |
| 候选站点开放前失败 | 先在实际配置的原库完成恢复和旧轮清理，再回到前代。失败候选无需先通过同一产品检查 |
| 开放决定之后失败 | 只恢复当前库，保留开放后写入。重验和开放站点都有持久阶段，不复制旧快照 |

恢复响应丢失时继续同一尝试。原 GPU 实例仍运行时不重复重启。确认同一实例退出才重新恢复并验证。CPU 重试仅接受维护路由或已决定的原 Web 端口。缺少 owner/marker 的数据库、未知对象或未完成清理会保留现场并拒绝后续切换，不能按“没有可用库”重新初始化。

不连接实际服务或 GPU 的编排与组件检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_release.py \
  tests/test_deploy_gpu_release_components.py tests/test_deploy_gpu_candidate.py \
  tests/test_deploy_gpu_exposure.py tests/test_deploy_gpu_retirement.py \
  tests/test_deploy_database.py tests/test_deploy_gpu_recovery.py
```

早期模型、失败复现和 CPU 进程中断见 [G56](../acceptance-g56.md)，设计见 [ADR-072](../adr/072-coordinated-gpu-release-recovery.md)。完整迁移、角色/锁、冻结与复制的[数据库检查](production.md#database-validation)见 [G57](../acceptance-g57.md)。后续实际 GPU 启动、队列、升级、开放站点前后恢复及公共命令见[站点验收](../acceptance-gpu-site.md#public-command-success)。数据库辅助代码改变 worker 源码契约时须制作匹配新制品，不能改写旧包。

<a id="failed-startup-cpu-rollback"></a>
### 未开放的 GPU 候选启动失败

原站点是 CPU 版本、GPU 候选尚未开放、准备仍停在启动观察且没有候选检查轮次时，已退出为错误码 1 的原 worker 可以进入内部中止流程。`scripts/deploy_gpu_abort.py` 在原操作和锁下确认没有活动任务或物理预约，再确认停止、原子冻结候选库，最后保存单独的 `aborted` 证明。原准备和恢复记录保持原字节。

此证明只用于原配置退出及 CPU 回退，不是 ready 或 GPU 健康证据。运行中的 worker、OOM、未知退出、已开放站点、GPU 回退目标及未完成工作不适用。中止未完成时只能继续同一目标，不能手工删日志或把失败恢复标为成功。规则见 [ADR-082](../adr/082-unexposed-gpu-startup-abort.md)，实际范围见[临时站点记录](../acceptance-gpu-site.md)。

组件入口为 `tests/test_deploy_gpu_abort.py`，使用真实私有文件/锁与自有进程中断，数据库和 Docker 是模型。实际冻结边界使用 `scripts/postgres_tests.py -q tests/test_deploy_database_postgres.py tests/test_deploy_gpu_config_database.py`，沿用自有 PostgreSQL 资源。模型结果不能代替原临时站点回退。

已冻结候选的配置退出会打开自己的检查事务。此时只允许当前已验证 guard 的精确 owner backend，离开作用域后恢复零会话要求。不能扩大成允许任意 owner 连接，也不能跳过冻结检查。

<a id="configuration-retirement"></a>
### 回到 CPU 前退出原 GPU 配置

完整发布流程在回到 CPU 版本前，须先在原 GPU 库完成恢复、排空、停止与冻结，再调用内部配置退出。`scripts/deploy_gpu_retirement.py` 在原设备锁和数据库排空锁下保存退出意图，通过原过渡标记有序移除匹配的两份配置。完成后不再有有效 GPU 配置，节点锁、容器登记、数据库和任务/验证历史仍保留。

开放决定存在、原库未冻结、worker 未停止、存在任务/预约或未知文件时拒绝退出。中断只能继续同一原配置。不能手工删文件或日志来模拟完成。后续新操作发布新代时不接管退休库的旧暂停 token。此步骤不自行切换 CPU 站点，GPU→CPU 与候选失败回退由上文整站编排协调，实际结果见[站点验收](../acceptance-gpu-site.md#public-command-success)。

不访问实际服务或 GPU 的检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_retirement.py \
  tests/test_deploy_gpu_config.py tests/test_deploy_gpu_quiescence.py
```

范围与八处实际 CPU 进程中断见 [G55](../acceptance-g55.md)。数据库保护仍需上文 PostgreSQL 专项，模型结果不能替代真实排空与冻结。

<a id="candidate-preparation"></a>
### 协调器内部的连续候选准备

`scripts/deploy_gpu_candidate.py` 将配置发布、Web/CPU 服务、固定预检、GPU worker 启动、CPU/GPU 就绪和两类队列验证连接为可中断流程。候选库须已完成迁移、最小权限及本操作暂停。升级时还须先完成原库排空和冻结。每次续跑重新核验原绝对路径中的冻结制品。准备成功仍保持维护路由和准入暂停，不能直接作为开放站点的许可。

候选恢复先在原数据库恢复 CPU/GPU worker，确认原 GPU 恢复记录与新启动一致，再清理未完成的旧验证轮次，建立新的准备尝试并重验。清理失败时保留原任务和尝试，不创建新轮。历史不删除。同一操作/发布代最多 16 次准备尝试，启动与提交期限仍属于各自原实例。

不访问实际服务或 GPU 的组合检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_candidate.py tests/test_deploy_gpu_recovery.py \
  tests/test_deploy_gpu_check.py tests/test_deploy.py
```

本专项范围见 [G53](../acceptance-g53.md)。候选准备现由公共发布命令通过开放站点与整站编排调用，真实 Docker、PostgreSQL 和 GPU 结果另见[站点验收](../acceptance-gpu-site.md#public-command-success)。

<a id="durable-exposure"></a>
### 协调器内部的保存开放决定

`scripts/deploy_gpu_exposure.py` 接受已完成且仍然新鲜的原候选准备，在恢复准入前原子保存当前数据库及开放决定，然后确认正式准入、切换代理并检查外部 CPU/GPU 健康。决定绑定原验证轮次、GPU 启动、配置、owner、冻结环境和 Web 端口。响应丢失时重试保留原库，不复制旧快照、不重新提交测试或重启 worker。

开放后可能已有合法用户任务，观察会复用冻结应用的正式准入检查，不要求先清空队列。未知预约、不兼容工作或就绪变化仍拒绝继续。已确认开放后再次暂停或撤回路由，须在原库完成恢复和新的候选验证轮次，再保存新的开放记录，保留旧记录和用户数据。此流程不放宽普通准备、配置发布与启停的维护路由及原暂停保护。

不访问实际服务或 GPU 的检查：

```sh
.venv/bin/pytest -q tests/test_deploy_gpu_exposure.py \
  tests/test_deploy_gpu_exposure_database.py tests/test_deploy_gpu_candidate.py
```

实际 PostgreSQL 开放准入与预约快照检查复用上文 `tests/test_deploy_gpu_config_postgres.py` 入口，不能用 SQLite 的跳过结果代替。本专项范围见 [G54](../acceptance-g54.md)，公共 `apply/recover` 的失败回退、GPU→CPU 及真实升级结果另见[站点验收](../acceptance-gpu-site.md#public-command-success)。不手工修改私有日志开放站点。

<a id="candidate-verification"></a>
### 协调器内部的候选队列检查

GPU 发布在候选准备阶段由 `scripts/deploy_gpu_check.py` 调用冻结镜像内的 `deployment_gpu_check` 命令。固定正确/错误 CUDA 程序经正常队列执行，核对正式成绩和原启动环境。Web 与管理容器仅取得原设备的准入名单。公共命令已在独占单卡上完成这一步。[站点验收](../acceptance-gpu-site.md#public-command-success)。

每次检查保存原操作、发布代、容器启动和环境身份。观察超时保留原提交、账号和内容，重试继续相同提交，480 秒期限从最早提交计算。不能通过重新创建账号、重置阶段或删除预约来重试。成功前须确认全部队列已结束、全部设备预约为空且原设备新鲜就绪。失败后的独立清理也须等待原 worker 完成物理恢复，只删除精确识别的测试记录。

恢复后的新启动使用独立验证轮次。旧轮须已验证或清理，同一操作的同一启动不会创建第二轮。v2 协议的 `--round-id` 是协调器先持久保存的 UUID，与控制暂停的 `--token` 分开。清理继续使用原轮 UUID。已有内部 schema 1 记录不能手工删除或改写，应使用原匹配控制器处理。新冻结包须支持 v2，每个操作/发布代上限 16 轮，达到上限保留历史并拒绝继续。验证范围见 [G52](../acceptance-g52.md)。

检查命令通过后仍保留原记录。协调器先持久确认成绩，再单独清理并确认清理结果。成功确认丢失时重读原提交，清理响应丢失时只重试清理。直接使用管理命令的维护者也须保存验证结果后单独执行清理。`check` 的通过不表示已完成清理。

不访问 Docker 或 GPU 的组件检查：

```sh
.venv/bin/pytest -q tests/test_deployment_gpu_check.py \
  tests/test_deploy_gpu_check.py tests/test_deploy_gpu_recovery.py
```

原暂停不对其他提交者开放、等待不阻塞 worker 心跳的实际 PostgreSQL 检查入口：

```sh
.venv/bin/python scripts/postgres_tests.py -q tests/test_deployment_gpu_check_postgres.py
```

本专项数据库设备和成绩为合成记录，协调器中断使用自有 CPU 子进程。具体范围和跳过项见 [G50](../acceptance-g50.md)。CUDA、计时及物理恢复以[后续站点实测](../acceptance-gpu-site.md#public-command-success)为准。新命令进入 worker 源码契约时需要匹配的新冻结制品。旧包可核验不表示支持新协议。

## Compose 预检与运行

准备非敏感连接参数。数据库网络须是现有 PostgreSQL 容器所在网络。这里不会新建或改写应用数据库。`PRAXIMESH_GPU_MINOR` 从挂载清单读取物理 minor，不能用 CUDA 逻辑序号代替。

```sh
export PRAXIMESH_GPU_WORKER_IMAGE="$(cat "$PRAXIMESH_GPU_BUILD/image-id")"
export PRAXIMESH_GPU_MINOR="$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["device_observer"]["minor"])' "$PRAXIMESH_GPU_STATE/mounts.json")"
export PRAXIMESH_GPU_DB_NETWORK='填写已有数据库网络名'

docker --config "$PRAXIMESH_GPU_DOCKER_CONFIG" --host "unix://$PRAXIMESH_DOCKER_SOCKET" \
  compose -f deploy/compose.gpu-worker.yaml --profile check run --rm gpu-check
```

`gpu-check` 只挂载只读私有配置并连接数据库，不映射 GPU、Docker socket 或宿主 procfs。成功输出 `Worker image and PostgreSQL checks passed; GPU readiness was not checked.`，只证明镜像/配置、连接、当前表列和最小权限通过，不能用作 GPU receipt。

完成预检、确认独占条件及执行授权后，停止旧控制器，在本机私有 `worker.json` 中将 `enabled` 设为 `true`，再启动：

```sh
docker --config "$PRAXIMESH_GPU_DOCKER_CONFIG" --host "unix://$PRAXIMESH_DOCKER_SOCKET" \
  compose -f deploy/compose.gpu-worker.yaml --profile gpu up -d gpu-worker
docker --config "$PRAXIMESH_GPU_DOCKER_CONFIG" --host "unix://$PRAXIMESH_DOCKER_SOCKET" \
  compose -f deploy/compose.gpu-worker.yaml logs --tail 100 gpu-worker
```

该 profile 才映射所选卡、管理节点、原 socket 和递归只读宿主 procfs。正常入口为镜像内 `container_gpu_worker` 命令，没有跳过完整启动、导入凭证或模拟 GPU 的选项。日志依次记录 `gpu_startup_passed`，完整通过后才有 `gpu_worker_ready`。任何阶段失败都不开放就绪。Web 还须连接同一数据库、使用同一执行策略并明确配置 `JUDGE_GPU_DEVICES`，候选题目仍须经过真实参考解/错解验收后发布。

停止使用相同 Compose 文件执行 `stop gpu-worker`。信号处理保留原锁直到清理和隔离停用完成。状态目录是持久 bind mount，不随容器删除。配置变化需重建容器，单纯 `restart` 不重新读取 Compose 参数。程序每次启动都会重新读取私有配置并执行完整启动。

升级时保留原 locks、journal、安装身份和未完成预约，不能复制旧 receipt、删除活动记录或原地改写旧制品。专用升级/发布协调和故障恢复的部署验收仍在继续。不要把本页首次启动入口当作已完成升级验收。

## 开发时不占 GPU 的验证

```sh
.venv/bin/python scripts/postgres_tests.py -q \
  tests/test_container_worker_config.py tests/test_container_worker.py \
  tests/test_container_worker_database.py tests/test_container_readiness.py
.venv/bin/python scripts/container_worker_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz \
  --management-library-dir /usr/lib64
```

第一个命令用 PostgreSQL 和模拟的 GPU 运行时检查进程的启动与停止。第二个命令构建实际镜像，在独立的数据库和 Compose 项目上检查角色权限、配置保护、旧配置拒绝和容器重建。整个检查不访问显卡，也不会签发 GPU 运行凭证。要测试已有的四镜像包，可以[直接导入并检查](releases.md#gpu-release)。

### 测试数据库创建超时

查看 `test-results/px-container-worker-*/result.json` 和同目录的 `failure.log`。首次在新存储上创建 PostgreSQL 容器可能较慢，工具会等待 60 秒。如果 Docker 没有返回完整容器 ID，工具最多再等 30 秒查找本次测试的容器。确认身份、挂载和未启动状态后，工具会移除它，原检查仍记为失败。上述时间只适用于测试数据库。

出现 `postgres_create_unconfirmed` 时，先看 `owned_resources_removed`。值为 `true` 表示本次清理已完成，可以在空闲的测试引擎重试。若为 `false`，保留报告和临时目录，按本次的 `io.praximesh.worker.acceptance` 标签核对容器、网络和卷。仅凭同名或一次空列表无法确认创建结果。

早期实测包括[镜像与数据库权限](../acceptance-g41.md)、[共用启动流程](../acceptance-g65.md)和[本地状态互斥](../acceptance-g66.md)。
