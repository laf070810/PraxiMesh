# GPU 评测：现状与接入准备

要搭建 CUDA 练习站点，请根据是否需要 HTTPS 和受控升级，选择对应的安装手册。下文主要介绍如何检查 GPU 执行环境。

常用入口包括[部署方案选择](README.md)、[PostgreSQL Compose](compose-postgres.md)和[生产 GPU 部署](production.md#gpu-release)。

[排查 CPU 配额](#其他主机遇到-cpu-配额缺失时) · [选择检查项目](#validation-options) · [评测准入](#gpu-admission) · [新增 CUDA 题](#cuda-content) · [矩阵乘法实验](#matrix-optimization-lab)

<a id="本机当前状态"></a>

## 本机实测范围

测试主机的 rootless Docker 已通过 CPU、内存、swap 与 PID 控制检查。RTX 3090 的容器 worker 已完成 24 阶段启动，向量加法与矩阵乘法经正式队列完成参考解、错解、控制器计时与故障恢复。协调器的 CPU/GPU 切换、发布中断和新写入保留另有实测记录。[CPU 配额检查](../acceptance-g14.md)、[站点实测](../acceptance-gpu-site.md#public-command-success)和[独立 Compose 记录](../acceptance-compose-postgres.md#gpu-compose)。

当前默认教学目录包含 CUDA 学习路径和两道练习。用户可在网页编辑、下载公开任务，在就绪的服务器提交，并选择公开可比计时。源码部署默认设备允许列表为空，启用时需要指定独占设备并验证当前 worker。[CUDA 内容](../cuda-contract.md)、[编辑器](../editor.md)、[本地练习](../local-practice.md)和[成绩分享](../sharing.md)。

所有控制器副本和升级必须共用原来的私有工作根与设备锁目录，不能换路径避开旧进程、存储或预约。调度组件使用 `gpu-slot-seconds-v1`：Run 90 秒、Submit 180 秒的整卡时段，默认每日 `JUDGE_DAILY_GPU_SECONDS=1800`，与 CPU 调用单位分开。这些数值表示预留的时间。实际耗时见评测结果。额度配置本身不能启用评测，也不允许手动清空预约。

<a id="validation-options"></a>

## 按改动选择检查入口

独立诊断工具在 `test-results/` 下为每次运行建立私有报告目录。在全新工作区单独运行容器运行时、驱动或编译器诊断前，可在仓库根目录执行 `mkdir -p -m 700 test-results`。`94a40b1` 冻结源码中的数据库预约恢复检查也使用这个父目录，当前源码的该命令会按需创建它。

| 要验证的改动 | 对应入口 |
| --- | --- |
| 用户服务、命名空间、控制连接 | [控制链检查](#不占-gpu-的控制链检查) |
| 固定镜像、隔离和资源限额 | [离线容器检查](#不占-gpu-的离线容器检查) |
| 崩溃后的存储回收、旧预约和就绪事务 | [异常恢复及 PostgreSQL 检查](#不占-gpu-的异常恢复检查) |
| 整控制器退出、通道失联和独立硬期限 | [控制器故障检查](#不占-gpu-的控制器故障检查) |
| 已获授权的空闲单卡与 CUDA 环境 | [单卡环境检查](#重放单卡环境检查)，再按需执行内核和故障检查 |
| 完整启动、长期领取、取消与退出流程 | [宿主 worker](#gpu-worker)，需要独占卡。非 GPU 状态检查使用下方 PostgreSQL 测试 |
| 历史 GPU 成绩、私有进度、中英反馈与布局 | [成绩展示检查](#gpu-results)，不使用 GPU |
| 源码部署的 GPU 准入配置、额度与排空 | [准入条件](#gpu-admission)与[容器硬件验收](../acceptance-gpu-site.md) |
| CUDA 候选合并、静态检查和参考解/错解 | [内容准备与验收](#cuda-content)。静态检查不占 GPU，API 验收需要独占卡 |
| 容器监督的独立期限、进程树与接管 | [可信容器监督检查](#container-supervision)。仅固定 CPU 基础设施，不是 GPU 部署入口 |
| 容器内 runsc、会话故障和整树终止 | [嵌套运行时检查](#container-runtime)。固定 CPU guest，尚无 GPU 或正式准入 |
| 容器控制连接、启动身份与断连恢复 | [受信通信检查](#container-transport)。真实 CPU guest，不生成 GPU 凭证 |
| 持久容器身份、创建中断及旧制品清理 | [持久恢复检查](#container-journal)。固定 CPU，不释放数据库 GPU 预约 |
| 容器化控制端的 UID、共用锁与重启接管 | [控制端映射检查](#container-controller)。固定 CPU，不连接应用数据库或 GPU |
| 本地宿主命令的原容器登记、中断与移除 | [本地宿主生命周期检查](#local-controller)。固定 CPU 夹具，不是 GPU 运行入口 |
| 持久容器记录与数据库预约、锁超时和重试 | [数据库/容器联合检查](#container-database)。一次性 PostgreSQL 与固定 CPU guest，不开放 GPU |
| 固定 CUDA 编译器、候选语法和编译后清理 | [无设备编译检查](#container-compiler)。真实 NVRTC 在 gVisor guest 中运行，不占 GPU、不判题 |
| 任务总预算、CPU/内存/PID/存储上限和故障恢复 | [任务预算检查](#container-workload)。整个任务容器含运行时开销，不等同于 guest 独占资源或 GPU 显存 |
| 控制容器内发起编译、取消和退出接管 | [容器编译控制检查](#container-compilation-control)。同一安装身份下的新任务恢复，不是 GPU 部署入口 |
| 本机驱动快照、库依赖、精确 runsc 版本匹配 | [驱动制品检查](#container-driver)。无设备加载与编译，不初始化 CUDA 或证明硬件可用 |
| 控制容器辨认宿主 PID、任务归属与失效记录 | [进程归属检查](#container-process-observer)。只读 CPU 进程观察，不查询 GPU |
| 控制容器的 NVIDIA 身份、完整进程来源与占用拒绝 | [只读管理检查](#container-device-observer)。读取明确选定卡的管理元数据，不创建 CUDA 上下文或运行内核 |
| 单卡设备传入任务/guest、新版记录与控制器中断恢复 | [设备节点检查](#container-device-nodes)。需要明确授权映射真实设备。固定 CPU guest 只读节点元信息，修复后实测待重放 |
| 容器内核协议、固定启动/资源检查、结果扣留与独立恢复 | [无设备调用链检查](#container-kernel-flow)。固定 CPU 夹具，不编译学员源码，不接入 GPU |
| 控制器退出、通信断开、独立硬期限及新实例恢复 | [无设备控制器故障检查](#container-controller-faults)。固定 CPU 正确性准备与新恢复，不执行 GPU |
| 容器完整启动、私有凭证与就绪/领取事务 | [容器启动组件检查](#container-startup)。实际数据库配合 GPU 运行时替身，不是 GPU 部署入口 |
| 构建应用 worker、配置 PostgreSQL 和独立 Compose | [容器 worker 部署](container-gpu-worker.md)。含无设备只读预检，在授权的空闲卡上启动时，仍要运行完整自检 |

<a id="container-startup"></a>

## 容器完整启动的组件检查

适用于修改启动次序、原预约恢复、凭证身份、发布事务或网页准入。服务端入口 `core.gpu_readiness.initialize_controller` 按精确适配器类型选择后端。容器使用原 `ContainerController` 和私有 journal。启动共 24 个阶段。第一阶段恢复原任务，接着调用 `judge.container_startup_suite` 检查资源（一个阶段内含九项检查），再依次运行 19 项内核检查和 3 项控制器故障检查。这个套件可以脱离数据库运行。全部通过后，仍须由服务端核对原预约并发布凭证与环境。不能导入旧报告或从外部直接设置 ready。

[本地 GPU 命令](local-gpu.md)也会执行同一套检查，单卡结果见[本地实测记录](../acceptance-gpu0-startup.md)。以下开发测试无需显卡。

```sh
.venv/bin/pytest -q tests/test_container_startup_suite.py \
  tests/test_container_readiness.py tests/test_gpu_readiness.py tests/test_gpu_receipt.py
.venv/bin/pytest -q tests/test_container_practice.py \
  tests/test_container_practice_protocol.py tests/test_container_practice_entry.py \
  tests/test_container_practice_host.py tests/test_container_practice_controller.py \
  tests/test_container_worker_config.py tests/test_deploy_gpu.py
.venv/bin/python scripts/postgres_tests.py -q \
  tests/test_container_readiness.py tests/test_gpu_readiness_postgres.py \
  tests/test_gpu_admission_postgres.py tests/test_gpu_container_recovery.py
```

第一条还验证共用流程在未加载 Django 的独立进程中导入，以及每阶段失败、取消、环境变化和清理未完成时扣留结果。第二条验证开发中的本地生命周期、实际私有文件/锁、管道与信号、进程 SIGKILL 及服务端/协调器互斥。GPU 和容器执行为模型，不是本地 GPU 运行入口。第三条创建并清理自有 PostgreSQL 容器和卷，检查宿主与容器的发布竞争、预约保留以及 Web 只读权限。GPU 方法仍是测试替身。不得将临时测试文档复制到实际 receipt 目录。实际无设备控制镜像依赖与锁/恢复重放沿用[控制端映射入口](#container-controller)，应用镜像/Compose 预检见[容器 worker 指南](container-gpu-worker.md#开发时不占-gpu-的验证)。原始就绪验证见 [G40](../acceptance-g40.md)，共用流程见 [G65](../acceptance-g65.md)，本地生命周期与互斥复验见 [G66](../acceptance-g66.md)。

本地工具的固定入口已连接原生命周期，使用握手、完整环境和有界管道控制源码发送，见 [ADR-077](../adr/077-local-gpu-controller-protocol.md)及 [G67](../acceptance-g67.md)。宿主原状态、客户端互斥与控制容器登记/清理组件见 [ADR-078](../adr/078-local-controller-host-ownership.md)。完整管道调用、成功退出与内部终态的联合核对，以及公开 CLI 仍须接入。现有 `compile`/`test` 用途保持不变。

宿主到容器的切换必须先由原宿主控制器完成恢复并停止，留下无预约的已恢复状态。不能让容器清理 systemd 服务或把未完成的宿主任务改成容器指纹。已有容器升级继续使用同一私有锁和 journal，由冻结的原记录识别旧实例。

容器凭证采用独立 schema，绑定宿主 boot ID、映射操作者、原安装/daemon/挂载和全部环境身份。专用 `container_gpu_worker` 命令、镜像和独立 Compose 的配置统一见[容器 worker 部署](container-gpu-worker.md)。不能通过旧 receipt 或手工修改数据库状态开放提交。整站启动和正式提交的结果见[独立站点记录](../acceptance-gpu-site.md)。

<a id="local-controller"></a>

## 不占 GPU 的本地宿主生命周期检查

修改本地宿主记录、容器创建/启动意图或原实例清理时，先运行上方 `test_container_practice_host.py` 和 `test_container_practice_controller.py`，再运行实际容器检查。输出目录必须不存在，CLI 归档使用[控制端映射检查](#container-controller)的固定版本与摘要。

```sh
.venv/bin/python scripts/local_controller_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --docker-cli-archive /absolute/path/to/docker-29.9.2.tgz \
  --out /absolute/path/to/new-local-controller-check
```

该工具构建独立测试镜像，在测试进程内使用固定 CPU 入口并移除全部设备参数。设备声明为合成数据，不查询 NVIDIA、加载管理库或运行 CUDA。检查实际 UID/cgroup/procfs、原物理文件锁、创建后清理、附着后停止、改名拒绝、真实移除后的响应丢失，以及宿主客户端 SIGKILL 后的原容器恢复。结果、构建日志写入输出目录。只清理精确自有容器、临时状态与测试标签。

这个入口验证外层宿主组件。新客户端的联合管道/退出检查见[本地 GPU 开发检查](local-gpu.md#不访问-gpu-的开发检查)。两者均不能代替真实 GPU 执行或硬件验收。它不签发凭证，也不改站点配置。CPU 夹具不会成为生产命令的回退。

<a id="container-controller-faults"></a>

## 不接入 GPU 的控制器故障检查

适用于修改控制器异常退出、通道关闭、监督期限或故障后的新实例恢复。需要私有 rootless Docker 和[固定 runsc 归档](#提前保存固定镜像减少下载依赖)，不需要 NVIDIA 查询、驱动库或设备映射：

```sh
.venv/bin/python scripts/container_lifecycle_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

预期五组场景、十五个自有任务实例：控制器退出、通信断开、独立硬期限，以及准备错误和后续恢复错误。固定 CPU guest 在故障准备前先通过可信数值比较。独立退出/超时必须在主动清理前确认原进程树消失，断连场景则先确认原实例仍运行，再按原记录清理。每组随后使用新容器和 nonce 验证恢复，并再次运行新正确调用。

CPU 专项给故障任务 45 秒预算，其中监督器硬期限为 40 秒。生产适配器为故障与新恢复各预留最多 90 秒。CUDA 任务的时间预算需要在硬件上另测。报告在 `test-results/px-container-lifecycle-*/result.json`。核对原 ID、nonce、独立退出状态、进程、归档、临时目录和镜像标签清理。规则见 [ADR-055](../adr/055-container-controller-faults.md)。此入口不连接应用数据库、签发凭证或部署常驻 GPU worker。

GPU 观察在故障触发消息完整发送后才进入原任务退出分支，正常执行继续要求原 PID 1 活跃。非空清单不能按“正在退出”忽略。空清单也必须由原启动实例确认退出并再次查询完整 NVIDIA 来源，见 [ADR-083](../adr/083-controller-termination-observation.md)。修改该边界还须重放[宿主进程归属](#container-process-observer)及真实 GPU 完整启动。CPU 故障通过不证明 NVIDIA 退出时序已通过。

涉及资源 OOM 与进程观察时，还须运行下面的 `--resources-only` 检查。成功报告的 `resource_outer_observations` 保留同一活跃原容器/PID 身份和 false→true 的 OOM 标志变化，不能用整个任务被杀死代替该观察。宿主 cgroup 文本只作归属和摘要比较，不作为路径使用。资源错误、后续恢复和清理仍分别核对。

五组实际故障、正常调用回归和对应验证范围见 [G39 验收](../acceptance-g39.md)。

<a id="container-kernel-flow"></a>

## 不接入 GPU 的容器内核调用链检查

适用于修改内核任务消息、源码发送门槛、可信数值比较、错误分类、取消或清理顺序。使用私有 rootless Docker 和下方[固定 runsc 归档](#提前保存固定镜像减少下载依赖)，不需要 CUDA 驱动库、GPU UUID 或设备映射。

```sh
.venv/bin/python scripts/container_kernel_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

此入口构建独立无设备镜像，在真实 runsc 中运行固定 CPU 程序。输入源码仅作为协议数据，不编译或执行。它复用实际可信任务流程和结果校验，检查保护答案不进入 guest、Run/Submit 差异、错解及错误分类、恢复失败与取消后的结果扣留、维护调用和后续新调用。CPU 产生的计时字段只用于检查协议，不能公开为 GPU 性能或写正式成绩。

独立 `execute-public` 协议增加九个场景：公开正确/错误、语法/运行错误、恢复失败、取消、混入受保护测试或 Submit 的拒绝，以及后续新调用。公开完成响应必须标记非正式结果，并保留原 guest、独立恢复和外层任务清理。此接口现由[本地 GPU 命令](local-gpu.md)调用，仍须完成全部启动检查。两道题的硬件结果见[本地单卡实测](../acceptance-gpu0-startup.md)。协议决策见 [ADR-074](../adr/074-public-only-gpu-task-protocol.md)。

固定启动检查也经该入口重放：命名维护请求、编译后取消与附着进程退出、非预期结果和恢复失败。核对报告挑战、中断前原 guest/附着进程活跃观察、实际清理状态与退出码，以及新正确 guest 的独立恢复。这里运行的是 CPU 向量程序。19 项 CUDA 检查需要在显卡上运行。报告格式与语义见 [ADR-053](../adr/053-container-kernel-startup-checks.md)。

该入口还重放同一资源维护流程，连同公开任务预期总计二十七个场景。资源请求的九项检查涵盖只读根/私有文件/外层回环/权限、输出、超时、取消、附着退出，以及 CPU、存储、OOM 和 PID 上限。每项之后验证新 guest，共检查十七个原 guest 的清理记录。任务总预算包含监督器，CPU/PID/内存来自实际 cgroup 计数，不能当作显存证据。完整资源检查后再运行固定正确恢复。另一个场景故意让恢复失败，确认成功报告被扣留。语义见 [ADR-054](../adr/054-container-resource-startup-checks.md)。

定位资源问题时可加 `--resources-only`，只执行资源成功、恢复失败及后续新调用三个场景。此专项通过不代表完整二十七项矩阵通过。保留各次报告及源码身份，修复后重放完整入口。OOM 后先终止原附着进程，再独立核对 guest、运行时及完整进程树清理。仅有 OOM 计数或 CLI 退出均不足以判定通过。

原十八项调用链、九项资源实测和控制镜像结果见 [G38 验收](../acceptance-g38.md)，包含原始失败及修正范围。新增公开任务后的完整矩阵结果见 [G64](../acceptance-g64.md)。

每个场景按原 journal 恢复并核对进程退出。临时数据保存在自有目录，待恢复记录存在时保留现场。原报告在 `test-results/px-container-kernel-*/result.json`。这里不执行 [G34 设备节点检查](#container-device-nodes)，也不替代真实 CUDA、完整启动凭证或 GPU Compose 验收。

容器调用现在也有独立环境身份，并接入原有任务结算和历史成绩校验，设计见 [ADR-052](../adr/052-container-gpu-environment.md)。完整控制镜像包含 GPU 策略所需的全部源码，[控制端映射检查](#container-controller)会在镜像内计算策略并核对实际 Docker 引擎身份。固定内核、资源、控制器故障与[完整启动组件](#container-startup)已连接。宿主 `gpu_worker` 与[专用容器命令](container-gpu-worker.md)分别构造对应适配器。容器路径的硬件结果见[单卡实测](../acceptance-compose-postgres.md#gpu-compose)。

<a id="container-device-nodes"></a>

## 不运行 CUDA 的单卡设备节点检查

适用于开发容器 GPU worker 的设备映射与持久恢复，四项真实节点与恢复检查已通过，见 [GPU 0 记录](../acceptance-gpu0-startup.md)。首次只读挂载失败保留在 [G34](../acceptance-g34.md)。此入口会把真实设备映射给任务，必须取得维护者对此操作的明确授权。只有“不占 GPU 的开发”授权时，不执行下面命令。先按[只读管理检查](#container-device-observer)核对完整 UUID，并设定 `PRAXIMESH_OBSERVE_GPU_UUID`。要求对应卡没有外部进程、UVM 已由主机正常注册、私有 rootless Docker 和当前驱动/管理库可用。工具不会加载主机模块、重置设备或停止其他账号进程。

```sh
.venv/bin/python scripts/container_gpu_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --device "$PRAXIMESH_OBSERVE_GPU_UUID" \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz \
  --driver-library-dir /usr/lib64
```

固定归档的准备见下方[控制镜像](#container-controller)与[离线归档](#提前保存固定镜像减少下载依赖)。其他发行版选择实际受信系统库目录。它构建独立任务镜像与完整管理控制镜像。控制端仍只映射管理所需节点，任务才获得所选卡、`nvidiactl` 与 `nvidia-uvm`。UVM major 从内核注册表读取，不按其他主机的编号猜测。

宿主与 guest 的字符设备编号属于不同命名空间。固定 runsc 的当前单卡配置将 guest UVM 映射为 `254:0`，宿主、Docker、OCI 输入和原 journal 继续保留内核实际注册号。资源检查和节点探针分别核对各自预期，未知 runsc 摘要拒绝复用此映射。不得手工把宿主配置改为 254。依据与失败定位见 [RFC-025](../rfcs/025-nvproxy-guest-device-identity.md)。

固定 CPU guest 在 gVisor 内仅对节点执行 `stat`，同时检查只读根及看不到外层监督状态。它不打开 NVIDIA 设备、加载 CUDA 库、执行参考解或测量 GPU 性能。四项场景为正常节点传递、错误 UVM 注册拒绝、控制器异常退出、由新控制器按原记录恢复后再次检查。Docker 设备映射、原 PID 1/cgroup、完整进程来源及停止后的空列表均需核对。

任务总预算保持 0.5 CPU、512 MiB、无 swap 和 256 个宿主任务，包含监督器和运行时开销。不是 GPU 显存上限。新增 journal v3 保存单卡配置，旧 v1/v2 仍表示无设备任务。恢复按旧记录停止/移除，不重新执行旧镜像，也不发布就绪或释放数据库预约。

报告在 `test-results/px-container-gpu-*/result.json`。失败保留原始任务诊断与状态副本。核对自有容器、进程、镜像标签和临时目录清理。此入口检查设备信息和原任务的生命周期。CUDA 正确性、资源限制与恢复、完整启动凭证及 GPU Compose 的检查见[整站实测](../acceptance-compose-postgres.md#gpu-compose)。

<a id="container-driver"></a>

## 不占 GPU 的本地驱动制品检查

适用于为容器 GPU 任务准备本机驱动库，或核对驱动升级后是否需要重建。需要 Linux x86_64 的 NVIDIA open 驱动、`/usr/bin/readelf`、前述私有 rootless Docker，以及[固定 runsc/NVRTC 归档](#提前保存固定镜像减少下载依赖)。初始 CUDA/PTX 配置要求同版本的 `libcuda`、`libnvidia-ptxjitcompiler`、`libnvidia-nvvm`、`libnvidia-gpucomp`。当前本机目录为 `/usr/lib64`，其他发行版应选择实际的系统库目录。

```sh
.venv/bin/python scripts/container_driver_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --driver-library-dir /usr/lib64
```

命令只读取宿主驱动版本和库文件，检查 ELF/SONAME 后生成带 SHA-256 清单的独立镜像。普通用户可写的源文件、缺少依赖、架构不符或构建期间发生驱动升级会导致失败。镜像身份同时包含源码和驱动清单。它不能用于要求“无驱动”的编译接口，也不从浮动标签启动任务。

实际检查在 0.5 CPU、512 MiB、无 swap、256 个宿主任务的总预算中运行：固定 runsc 精确版本支持列表、gVisor guest 中的库加载、两道候选的 NVRTC 编译、语法错误后新会话，以及整任务终止后原记录清理和新调用。测试没有任何 NVIDIA 设备，不调用 `cuInit`、不执行 PTX 或测量 GPU 性能。它不需要空闲卡，也不会修改主机驱动或 daemon。

结果、构建日志和本地驱动快照保存在忽略目录 `test-results/px-container-driver-*/`。工具清理自有容器、镜像标签和临时运行目录。快照包含本机安装的 NVIDIA 库，只用于本机自部署准备，不提交到 Git 或随源码发布。源目录和内核驱动变化后必须重新构建。完整设备接入与 GPU 启动检查通过前，不能据此开放提交。

<a id="container-compiler"></a>
<a id="container-workload"></a>

## 不占 GPU 的 CUDA 编译与任务预算检查

在自己的编辑器中做题，只需要本地编译反馈时，使用[本地 CUDA 编译工具](local-compiler.md)。下面入口供修改编译器或资源策略后做底层验收。

适用于准备容器执行镜像、修改 NVRTC 编译逻辑、检查两道 CUDA 候选能否编译或验证任务资源上限。需要同一私有 rootless Docker、固定 runsc 及 NVRTC 离线归档。归档来源见[固定离线制品](#提前保存固定镜像减少下载依赖)。在仓库根目录执行：

```sh
.venv/bin/python scripts/container_compiler_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --resource-profile container-workload-v1 \
  --resource-probes
```

工具构建独立的固定编译镜像，使用真实 gVisor guest 与 NVRTC 13.1.115。不挂载 GPU 或 CUDA 驱动，不连接数据库。编译目标固定为 compute 8.6，这是编译参数，不是硬件检测结果。它检查候选参考实现、六份语义错解、编译错误、非法请求和平台配置错误，并在编译后断连、独立期限及清理之后重新编译正确语法的代码。源码不在宿主或可信外层执行。

上面的模式在 0.5 CPU、512 MiB 宿主内存、无 swap、256 个宿主任务的固定总预算中执行全部编译场景，并增加四项资源探针及各自的新容器编译恢复，预期共 26 项。预算包括监督器、runsc 和 guest，不代表 guest 独占这些资源。guest `/tmp` 上限为 32 MiB。内存检查须有内核 OOM 或原容器 OOM 状态证据，PID 检查只运行固定可信的 fork 探针。原开发预算为 `container-supervision-v1`（2 CPU、2 GiB、512 个宿主任务）。去掉最后两个参数可单独重放该预算下的 18 项编译检查。

报告为 `test-results/px-container-compiler-*/result.json`，构建输出为同目录 `build.log`。须检查总 `passed`、逐场景状态、预算标识、原进程树清理、镜像标签和临时目录清理。清理失败时保留 `retained_storage` 指定的原 journal，排查后按同一身份恢复，不能删除未知对象。编译状态 `compiled` 只表示生成 PTX，语义错解也应能编译。本检查不证明入口加载、CUDA 正确性、性能或 GPU 就绪，不发布候选题目。设计见 [ADR-043](../adr/043-device-free-container-compilation.md)和 [ADR-044](../adr/044-container-workload-budget.md)。

<a id="container-compilation-control"></a>

## 不占 GPU 的容器编译控制检查

适用于修改可信控制镜像的源码打包、编译调用或取消恢复。控制镜像须能独立计算完整编译契约。任务使用同一私有安装、设备锁和 journal，每次新建任务与预约身份。使用上面的 runsc/NVRTC 归档及[控制端入口](#container-controller)说明的固定 Docker CLI 归档：

```sh
.venv/bin/python scripts/controller_compiler_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz
```

入口构建固定编译镜像和可信控制镜像，预期十四项场景：两份参考解、语法/架构错误、非法请求/错误镜像拒绝、发送源码前与编译后取消、控制器退出/终止，以及各故障后的新编译。源码只交给测试自有私有目录中的可信控制端，再经有界通信进入另一任务容器的 gVisor guest。不在宿主或控制容器中编译，不挂载 GPU 或驱动。

结果为 `test-results/px-controller-compiler-*/result.json`，两个镜像的构建日志位于各自子目录。核对原实际预算、v2 记录、调用开始顺序、同一安装身份、原进程树和所有容器/标签/临时目录清理。失败且无法确认清理时保留 `retained_storage`，不能删除记录来重新开始。此入口没有应用数据库或正式成绩。生产 GPU worker 仍需完整设备与启动验收。设计见 [ADR-045](../adr/045-containerized-compilation-control.md)，实际结果见 [G29](../acceptance-g29.md)。

<a id="container-process-observer"></a>

### 控制容器中的宿主进程归属

修改容器 GPU 占用监测的进程归属接口时，在上面的同一命令末尾增加 `--process-observer`。该模式预期十八项场景：保留十四项编译/取消/恢复检查，另加 proc 挂载缺失、身份错误、boot ID 错误及可写挂载拒绝。实际编译期间核对任务 PID 1 和其他成员，拒绝控制端自身与宿主 PID 1，并在任务清理后拒绝复用原观察对象。

仅可信控制端使用挂载契约 v2，增加 `/proc` 到固定 `/run/praximesh-host-proc` 的递归只读、rprivate 挂载，仍保留私有 PID/cgroup、无额外能力及只读根。普通编译模式继续使用不含此挂载的 v1。需要 Docker 支持 `bind-recursive=readonly` 和对应内核能力。不支持时检查失败，不回退到可写挂载或 host PID 模式，不修改共享 daemon。

procfs 只读并不限制所有魔术链接的目标。该视图只能交给本就拥有专用 rootless Docker socket 的可信控制端。观察代码只读取有界的 stat/status/cgroup，不读取环境、命令行或进程内存，不执行学员代码或停止未知 PID。任务容器和 guest 均不获得此挂载。cgroup 文本按读取者命名空间比较，不作为宿主文件路径使用。

此模式只验证真实 CPU 进程归属和原记录生命周期，不查询 NVIDIA 进程、不建立 CUDA 上下文、不签发 GPU 就绪凭证。NVIDIA 元数据使用[只读管理检查](#container-device-observer)。实际 CUDA 进程对应、任务单卡注入、正式环境及完整启动/部署仍需后续连接与验收。

<a id="container-database"></a>

## 不占 GPU 的数据库与容器恢复联合检查

适用于修改 worker 的启动、续检、取消和崩溃恢复，以及排查数据库预约与 journal 不一致。使用下方相同的私有 rootless Docker 和固定 runsc 归档：

```sh
.venv/bin/python scripts/container_database_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

工具构建固定任务镜像，再调用现有 PostgreSQL 测试入口创建自有数据库和卷。它只使用合成的隔离预约及固定 CPU guest，在原 v1 开发预算与新 v2 任务预算下分别检查运行/创建中断、保留已消费或未消费额度、删除账号、预约错配、数据库锁超时、归档失败重试、换锁拥有者及归档后的数据库变化，同时检查已有宿主 worker 生命周期。

报告在 `test-results/px-container-database-*/result.json`，SQL 及组件输出在同目录 `postgres.log`/`postgres.xml`。逐场景报告区分正式恢复动作与测试结束时清理自有对象。若记录不匹配，即便已经清理测试资源，也要另行核查生产预约。只有场景、组件、原进程树和测试资源清理全部完成才有 `passed: true`。检查不连接已有站点数据库，不生成 GPU receipt，也不授予设备就绪状态。

恢复设计见 [ADR-042](../adr/042-container-recovery-database-fence.md)。需要宿主 worker 同时处理已记录容器时，按下方[可选恢复配置](#worker-container-recovery)接入。这仍不构成完整 GPU Compose。

<a id="container-controller"></a>

## 不占 GPU 的容器化控制端检查

适用于开发 GPU 容器部署、确认控制端与宿主是否共用同一把锁及恢复记录。它构建固定的可信控制镜像，连接下方检查使用的私有 rootless Docker。需要 Linux x86_64、固定完整 runsc 归档和 Docker CLI 29.9.2 官方归档。CLI 不安装到宿主，只校验并复制进测试镜像：

```sh
mkdir -p var/gpu-preflight
curl --fail --location \
  https://download.docker.com/linux/static/stable/x86_64/docker-29.9.2.tgz \
  --output var/gpu-preflight/docker-29.9.2.tgz
.venv/bin/python scripts/container_controller_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz
```

构建工具核对整个 CLI 归档和二进制的固定 SHA-256。源码、基础镜像和运行时也固定身份。控制端只挂本次临时私有目录与精确 socket 文件，不挂整个用户目录，不依赖宿主 Python 或用户服务。镜像内 UID/GID 0 必须实际映射到宿主非 root 操作者。宿主、两个控制容器通过同一锁 inode 竞争。改变 UID、锁目录或 socket 身份应在创建任务前拒绝。

随后运行真实 CPU guest，终止其可信控制容器，由另一容器或宿主读取原 journal 清理，并验证宿主创建的新预算任务（journal v2）可以被容器接管，其余场景继续覆盖原开发预算和 v1 记录。新调用使用新的实例和 nonce。任务容器继续无宿主挂载、无网络、无设备，使用独立期限。控制端拥有所选 daemon 的控制权。只读 socket 挂载不是 API 权限隔离，生产必须使用专用可信执行环境。

当前无设备模式共十项，还包括固定本地入口的初始化、公开执行和恢复对旧 v1 状态的三项拒绝。拒绝发生在创建本地标记和任务之前。真实公开样例的完整启动和 GPU 执行另有[单卡验收记录](../acceptance-gpu0-startup.md)。

结果保存在 `test-results/px-container-controller-*/result.json`。核对每项检查、原进程树消失、任务和控制容器清理、镜像标签及临时存储移除。失败时保留原始报告。无法确认清理时保留恢复目录，不能手动清空记录来绕过身份检查。资源与权限决策见 [ADR-041](../adr/041-containerized-control-identity.md)，初次及当前预算兼容检查分别见 [G25](../acceptance-g25.md)和 [G28](../acceptance-g28.md)，镜像内完整策略核对见 [G36](../acceptance-g36.md)，固定入口复验见 [G67](../acceptance-g67.md)。此工具不部署常驻 GPU worker、不连接应用数据库、不生成 receipt。完整 worker 与 Compose 的当前状态见[容器部署](container-gpu-worker.md)，本工具通过不替代真实 GPU 验收。

<a id="container-device-observer"></a>

### 可选：控制容器的只读 NVIDIA 管理查询

适用于开发容器 worker 的设备身份和持续占用监测。需要已安装的 NVIDIA 管理库、同版本 `/usr/bin/nvidia-smi` 与明确选定的卡。本模式只读取管理元数据，不创建 CUDA 上下文、不运行内核，也不停止显卡上的进程。因此可以在维护者允许只读观察、暂不允许计算验收时使用。

先用 `nvidia-smi -i 0 --query-gpu=uuid --format=csv,noheader` 读取并核对指定卡的完整 UUID，将它设为 `PRAXIMESH_OBSERVE_GPU_UUID`。这里的 `0` 按维护者授权的卡选择。在上面原控制端检查命令末尾追加：

```sh
  --observe-device "$PRAXIMESH_OBSERVE_GPU_UUID" \
  --nvml-library-dir /usr/lib64 \
  --full-device-inventory
```

Debian/Ubuntu 的库目录通常为 `/usr/lib/x86_64-linux-gnu`。构建只从受信系统目录静态复制当前版本的 `libnvidia-ml` 与固定查询工具，校验 ELF、SONAME、内核版本、大小和摘要。不改宿主驱动、不从学员输入选择文件，也不把本机驱动快照作为源码发布。管理制品与四库 CUDA/PTX 任务镜像不同。管理镜像没有 CUDA 库时，版本输出中的 `CUDA Version: N/A` 是允许的非身份信息。工具与驱动版本仍须精确匹配。

完整来源模式采用显式 v4 挂载契约和管理制品 v2，当前预期共二十二项：十项配置拒绝、实际完整查询与无设备 CPU 任务、v2 进程视图兼容、原七组 v1 控制端检查及新增的三项本地入口拒绝。仅向可信控制端映射所选卡和 `nvidiactl`，保持私有 PID/cgroup、只读宿主 procfs 及原控制预算。NVML 自建的 `nvidia-caps` 只允许为私有空目录。任何额外文件、设备、链接或可写共享目录均拒绝。任务容器与 CPU guest 不获得 NVIDIA 设备。

计算、图形、MPS 及完整 XML 查询都必须成功。完整进程列表不按类型过滤，包含 `O`、组合类型及未知类型。三个上下文列表必须是它的子集。权限不足、不支持、缺失/重复字段、部分结果、来源不一致、数量超限、版本变化和超时不能视为空闲。原始 XML 和进程名称不写入普通报告。

报告中的 `real_external_gpu_processes_observed` 表示本次是否实际看到了外部 GPU 进程。为 false 时，只证明身份/空列表读取和原任务生命周期，不证明实际 CUDA、其他或无上下文 PID 的来源与归属。不得为补造此项证据擅自运行 GPU 程序。完整列表也不授予排他访问，正式执行仍需持续监测和硬件验收。

去掉 `--full-device-inventory` 可重放原 v3 的三类 NVML 上下文检查，加上本地入口拒绝，当前预期二十项。两种模式均须核对报告中的清理与原任务停止。正式启动需要完整进程来源，站点另有真实设备执行和恢复记录。[完整来源](../adr/049-container-full-device-inventory.md)、[G33](../acceptance-g33.md)、[原接口](../adr/048-container-nvml-observation.md)、[G32](../acceptance-g32.md)、[整站验收](../acceptance-gpu-site.md)。

<a id="container-journal"></a>

## 不占 GPU 的容器持久恢复检查

沿用下方容器检查的 rootless Docker 与固定完整 runsc 归档。存储还需支持原子重命名、文件/目录同步及文件锁。本工具在自己的结果目录验证这些操作，不修改已有站点状态：

```sh
.venv/bin/python scripts/container_journal_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

它依次在意图写入后、创建后但 ID 未记录、ID 已记录、真实 CPU guest 运行中及归档后中断控制器。由新进程读取原记录清理，再通过新调用运行固定 CPU guest。升级场景从源码副本执行改变摘要后的恢复控制器，确认新执行拒绝旧契约，而仅清理路径可以处理原对象。另实测拒绝停止同名替换容器。

源码版另有 `late-create` 场景。原控制器退出时，固定客户端已获创建许可，Docker 中仍查不到容器。复验会确认原记录保留，随后让该客户端完成真实创建，并核对归档中的完整 ID。专属引擎重启后的空请求复核和旧控制器生成的归档由独立检查覆盖。[创建请求与兼容范围](../adr/113-task-container-create-recovery.md)

记录在 `test-results/px-container-journal-*/result.json`，应检查每项中断位置、原调用清理、归档、新调用及最终 `passed`。各场景的 `recovery.log` 保留恢复子进程输出。持久记录不是启动 receipt，恢复结果为 `ready: false`。后续生产 worker 仍须完成设备和数据库恢复。该入口不部署常驻 worker。设计见 [ADR-040](../adr/040-durable-container-ownership.md)，初次及当前预算兼容检查分别见 [G24](../acceptance-g24.md)和 [G28](../acceptance-g28.md)。

在 `f663a89` 单卡站点，一次矩阵错解在源码发出前遇到平台故障。原容器已按完整 ID 移除，外层清理再次查找活动记录，遮住了最初异常。初始触发条件仍未知。在同一站点重启原 worker 后，24 项启动检查通过，设备预约经正常恢复释放。原提交保留 `internal_error`，重新提交的错解取得 `wrong_answer`。原始记录与恢复结果分别在 `test-results/cuda-optimization-2026-11-29/hardware/`、`resume1/`。

含修复的 worker 在重复清理时只读核对同一调用的归档、完整容器 ID 和名称，然后继续原异常处理。2026-11-30 的 260 项组件回归、53 项 PostgreSQL 检查通过。真实 CPU 容器的七种中断或恢复场景均复核了原归档，其中一次在同名容器运行时拒绝确认，并在该容器正常清理后重新核对通过。完整记录在 `test-results/px-container-journal-cfb8d46e6dcf/result.json`，其中 `gpu_executed` 为 `false`。修复后的镜像和硬件验收按各自提交记录。[恢复决策](../adr/108-confirm-original-task-cleanup.md)

同一冻结应用在 containerd 的一次正确向量 Submit 也在执行前遇到平台错误。将原归档中的单调时钟启动期限与同一容器的 Docker 网络接入事件比较，经典存储的 9 次已记录启动还剩 1.745–2.158 秒，该次失败还剩 0.416 秒。containerd 的 13 次已记录启动还剩 2.122–2.415 秒，该次失败已超出 0.433 秒。两条原提交均保留为平台错误。记录在 `test-results/gpu-repeat-cleanup-2026-11-30/network-start-headroom.json`。

<a id="container-transport"></a>

## 不占 GPU 的容器控制通信检查

使用与下方容器内 runsc 检查相同的 rootless Docker 环境和固定归档。内核需要 Linux 5.3+ 的 pidfd 支持。固定镜像中的控制器以原进程句柄确认桥接器退出，接口缺失时拒绝运行。

```sh
.venv/bin/python scripts/container_transport_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

此入口核对固定容器身份及启动握手，再经过真实控制连接驱动固定 CPU guest。检查包括 1 MiB 消息双向传输、guest 不可见通信路径、身份错配、超长帧、断连、客户端退出、取消、额外输入、独立期限及新调用恢复。它不接受任意程序输入，不创建应用数据库，也不会开放 GPU 提交。

报告在 `test-results/px-container-transport-*/result.json`。只有全部检查和自有容器、镜像标签清理成功才有 `passed: true`。断连或 CLI 退出不是清理完成，报告还需有 guest 清理或外层独立停止及进程身份消失的证据。机制与边界见 [ADR-039](../adr/039-container-control-transport.md)，实测结果见 [G23](../acceptance-g23.md) 与[退出同步修复](../acceptance-g70.md)。

<a id="container-runtime"></a>

## 不占 GPU 的容器内 runsc 检查

在具备下方监督检查条件的同一用户环境，使用已下载的固定完整 runsc 归档：

```sh
.venv/bin/python scripts/container_runtime_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

归档准备与摘要见[单卡环境检查](#重放单卡环境检查)的制品说明。此命令本身不读显卡、不调用 CUDA，也不需要编译器归档。它使用自有构建目录、镜像标签、容器和合成锁身份，不导入应用数据库。构建仅传递固定源码契约摘要，客户端不继承代理或应用凭据。

新镜像使用专门审阅的 syscall 配置，让固定 runsc 在可信外层中创建私有命名空间。不修改 daemon，不使用 privileged/unconfined。直接 OCI guest 使用虚拟 UID 0、空能力、只读根、断网和有限临时目录。外层仍为非 root UID 65532，**2 CPU、2 GiB、512 任务是整个监督容器的总上限，不是独立 guest 配额**。

工具检查私有控制文件与网络不可见、输出/时间超限、临时存储、附着客户端退出及每次故障后的新 guest 恢复。另检查可信控制器退出和独立期限下的整棵进程树。结果保存在 `test-results/px-container-runtime-*/result.json`，只有检查和自有资源清理全部成功才标记 `passed: true`。失败报告保留，不表示 GPU 可用。设计及限制见 [ADR-038](../adr/038-nested-runsc-container.md)和 [G22](../acceptance-g22.md)。

<a id="container-supervision"></a>

## 不占 GPU 的可信容器监督检查

此入口用固定 CPU 程序验证任务监督、原容器接管和期限处理。需要当前用户的 rootless Docker、systemd/cgroup v2 和可用的 CPU、内存、swap、PID 限额。实际 CUDA 提交使用单卡站点的[题库验收入口](#cuda-content)。

明确选择自己的私有 Unix socket，在仓库根目录执行：

```sh
.venv/bin/python scripts/container_supervision_acceptance.py \
  --docker-socket /run/user/$(id -u)/docker.sock
```

工具从固定 Python 基础镜像构建独立监督目标，使用空白 Docker 客户端配置和最小环境。不继承代理或应用凭证。首次构建需要能取得固定镜像元数据，构建失败会保留日志，不会启动 GPU 或调整网络配置。

预期 `test-results/px-container-supervision-*/result.json` 中有十一项通过。核对 `passed: true`、`gpu_executed: false`、十二个自有容器清理记录及 `owned_image_tag_removed: true`。普通监督项包含 `delayed-start-observation`、`deadline-busy`、`parent-exit`、`owner-exit`、`takeover`、`replacement`、`foreign-label` 和 `late-start`。首次创建者退出后，容器仍须按原截止时间停止。

半核任务另有三项检查，观测值在 `workload_timing`。从创建前的同一时刻起算，`workload-delayed-dispatch` 在约 2.5 秒返回创建结果，在约 5.25 秒实际分派启动，核对完整状态和原停止预留。`workload-late-create` 在 5.25 秒才返回创建结果，容器不得启动。`workload-late-start` 在 10.25 秒才实际分派，PID 1 应拒绝并以 70 退出。前后两种失败都要核对原容器的清理。[创建与就绪时限](../adr/116-workload-launch-deadlines.md)

迟观察一项先从真实容器读到就绪记录，再延迟 Docker 启动调用返回。报告中的 `ready_before_cutoff_seconds` 是读到记录时剩余的启动时间，`response_after_cutoff_seconds` 是启动调用返回时超过截止点的时间。worker 的 `supervisor_ready_observed_after_start_cutoff` 日志表示首次观察开始时已超过启动截止点，`delay_ms` 为相差的毫秒数。在同一五秒窗口下，`late-start` 让实际迟启动的容器退出。[启动与首次观察](../adr/112-trusted-supervisor-readiness-observation.md)

全部进程只运行固定的可信 CPU 探针。合成设备 UUID 仅命名临时文件锁，不读显卡、不创建正式设备行或凭证。失败时保留私有报告与已知身份。不能删除未知容器、重置 GPU，或把该结果当作学员 guest 隔离通过。设计与范围见 [RFC-021](../rfcs/021-gpu-container-supervision.md)、[G21](../acceptance-g21.md)。

<a id="gpu-admission"></a>

## GPU 准入配置与部署排空

本节对应源码 Web 与控制命令。[PostgreSQL Compose](compose-postgres.md) 通过准备时的 `--gpu` 配置设备。[发布协调器](production.md#gpu-release)通过原节点绑定和经过验证的发布包配置设备。CPU 站点保留默认的空名单。

在自行配置的站点，Web 和控制命令使用 `JUDGE_GPU_DEVICES` 指定允许的设备，取值为逗号分隔的完整 UUID，最多十六个，不接受 `0`、`all`、通配符或重复设备。每个 worker 用显式 `--gpu` 参数选择单卡，通过完整启动并发布新鲜设备状态后，Web 才能接受该卡的提交。`JUDGE_ENABLED=1` 是总开关，`JUDGE_DAILY_GPU_SECONDS` 默认 1800，独立于 CPU 调用额度。

迁移 `core.0005_gpu_admission_environment` 为设备增加启动环境，旧记录保持原预约且环境为空。Web 只接受同一 UUID、指纹、当前执行策略和新鲜心跳。忙碌设备还须持有有效原任务租约。新 worker 完成全套检查后在同一事务发布环境与 ready。Web 不需要设备表写权限或私有凭证目录。不要手动填环境 JSON 来绕过启动。代码、环境或所有者变化后须由 worker 重新验证。

`/health/` 的 `evaluation` 仍表示 CPU/WASI，新增 `gpu_evaluation` 独立表示 GPU 是否接受新任务。`judge_admission status` 保留原字段，增加 `gpu_configured`、`gpu_worker_available`、`gpu_reserved` 和 `incompatible_gpu_reservations`。`drain` 同时等待任务和物理预约。超时保持暂停，不清空设备。即使账号或任务被删除、设备移出配置，残留预约仍须由原持锁恢复流程处理。`resume` 要求当前 CPU worker、已配置 GPU 池的健康容量及兼容待处理任务。失效的物理预约阻止恢复。

非 GPU 检查使用 `tests/test_gpu_admission.py`、`tests/test_gpu_admission_settings.py`，实际锁/角色/迁移检查使用下方既有 PostgreSQL 入口执行 `tests/test_gpu_admission_postgres.py`。测试只在自有临时数据库建立合成身份。详见 [G17](../acceptance-g17.md)。

<a id="gpu-results"></a>

## 不占 GPU 的成绩展示检查

在独立开发环境准备浏览器依赖及 Chromium 后执行：

```sh
.venv/bin/python scripts/browser_acceptance.py --gpu-results
```

它通过现有验收入口创建一次性 SQLite、合成账号和回环 Web 服务，关闭评测，只写入明确的合成成绩。不连接 GPU worker，也不创建设备行或运行凭证。Chromium 检查中英、390/768/1440 像素，以及正确 Submit、重复批次失败、公开 Run 和损坏记录共二十四组。另有六组做题页预算/关闭按钮检查，并验证其他账号不能查看私有源码与成绩。结果在 `test-results/px-gpu-results-*/result.json`。须有 `passed: true`、`other_account_denied: true`、`gpu_executed: false`，记录的临时数据库在入口退出后应不存在。

修改结果或预约展示时，同时按开发指南运行 `scripts/browser_acceptance.py --interface`，核对现有编辑器和列表布局。成绩一致性与私有课程/挑战可用 `tests/test_gpu_evidence.py` 在 SQLite 和[临时 PostgreSQL](#不占-gpu-的异常恢复检查)上验证。这些合成计时不是 GPU 性能证据。正式结果仍须来自经过完整启动检查的真实执行路径。

<a id="gpu-worker"></a>

## 宿主 worker：供独占硬件验收

适用于完成节点准备、已获得空闲独占卡、准备重放完整 CUDA 路径的开发维护者。当前阶段尚未执行该命令的完整硬件验收。维护者要求暂不占 GPU 时，继续使用下文 CPU 和数据库检查。此入口不注册网站题型，也不提供 Compose GPU 容器。

使用 Linux 宿主的固定项目 Python 环境和普通用户 systemd 管理器。需要下文列出的 cgroup v2、RootlessKit、Podman/runsc、NVIDIA 依赖与三个[固定离线归档](#提前保存固定镜像减少下载依赖)。连接与应用相同的数据库：源码开发沿用 `SQLITE_PATH`，PostgreSQL 使用专用 worker 角色的 `DATABASE_URL` 和对应 TLS 配置，具体见[生产指南](production.md)。凭据放私密环境中，不写进命令行。所有副本与升级保持同一工作根、锁目录和凭证目录。

先用 `nvidia-smi --query-gpu=index,uuid,name --format=csv` 查到被分配设备的完整 UUID，并设置 `PRAXIMESH_GPU_UUID`。命令拒绝数字索引和 `all`，不因设备重新编号而换卡。示例对应本机 Podman `5.8.2`。其他节点填实际固定版本，并重新完整验收。准备私有目录后，在仓库根目录运行：

```sh
install -d -m 700 var/gpu-worker var/gpu-worker/jobs var/gpu-worker/receipts
JUDGE_ENABLED=1 .venv/bin/python manage.py gpu_worker \
  --gpu "$PRAXIMESH_GPU_UUID" --worker-id gpu-node-0 \
  --runtime-archive "$PWD/var/gpu-preflight/gvisor.tar.bz2" \
  --image-archive "$PWD/var/gpu-preflight/python-image-20261030.oci.tar" \
  --nvrtc-archive "$PWD/var/gpu-preflight/nvrtc-13.1.115.tar.xz" \
  --podman-version 5.8.2 \
  --directory "$PWD/var/gpu-worker/jobs" \
  --lock-directory "/run/user/$(id -u)/praximesh-gpu-locks" \
  --receipt-directory "$PWD/var/gpu-worker/receipts"
```

每次启动先恢复旧预约，然后执行全部二十四阶段，单阶段最多 180 秒、总预算最多 4320 秒。日志依次出现 `gpu_startup_passed stage=...`，全部通过后才出现 `gpu_worker_ready`。没有跳过 GPU 启动检查、导入报告或复用旧进程凭证的参数。Django 自带的 `--skip-checks` 仅影响应用配置检查。`--once` 仍执行完整启动，只尝试领取一次。退出后撤销就绪，不能用于给另一进程预先“认证”。

凭证最长有效 24 小时，空闲时不足完整任务余量会停用并重跑全部检查。文件缺失、时钟回拨、代码/主机/所有者变化会退出。运行中凭证失效丢弃结果并保留预约。取消、删除或租约丢失时，先核对原服务已停止，再独立恢复并核对相同预约，成功后才可领取下一任务。发现外部 GPU 进程只停止自有执行，不终止其他账号的工作。

用前台 Ctrl-C 或向该 worker 进程发送 SIGTERM 停止。处理器只设置标志，常规回调负责清理、撤销本次凭证和停用设备。中断任务的预约保留到下一次完整启动恢复。数据库网络失联时不能保证 Python 立即返回，实际任务服务仍有独立硬期限。不要删除锁文件、手动释放预约或换工作根绕过故障。日志只包含固定阶段、任务 ID 和错误类别，保留最后成功阶段用于定位。

<a id="worker-container-recovery"></a>

### 可选：启动时恢复原容器记录

仅在这张卡已有持久容器 journal、需要由宿主 worker 接管清理时使用。在上方 `gpu_worker` 命令保留所有原参数，并同时追加：

```sh
  --container-journal "$PRAXIMESH_CONTAINER_JOURNAL" \
  --docker-socket /run/user/$(id -u)/docker.sock
```

`PRAXIMESH_CONTAINER_JOURNAL` 必须指向原先初始化的私有目录绝对路径，其中含 `installation.json`。继续使用创建该记录时的设备锁目录和同一私有 daemon。不要新建空目录或使用验收报告副本替代原状态。命令检查这两个参数成对出现，并核对安装身份、持锁设备与原实例。未配置时，宿主 worker 不连接 Docker。

恢复先停止原容器，归档前后再核对数据库的隔离状态、拥有者和原预约。行锁超时也尝试停止已记录实例，但保留活动记录与预约。错配时先查原 journal 和数据库状态，不手工释放或换目录重试。归档失败可在故障排除后通过同一入口重试。清理只返回 `ready: false`，后续独立 GPU 恢复、全部二十四阶段和就绪事务仍必须通过。

这两个参数只接入旧容器清理，当前任务仍由原宿主执行路径处理。它们不把 worker 转为容器执行后端，也不替代完整 GPU Compose。数据库与固定 CPU 容器的验证入口见[联合检查](#container-database)。

<a id="cuda-content"></a>

## CUDA 内容准备与真实验收

默认题库包含向量加法和矩阵乘法。要从浏览器验证一套新站，可直接使用下面的双账号检查。要单独复验一题或检查自己准备的内容包，请用[令牌和评审包](#cuda-review-package)。

<a id="cuda-practice"></a>

### 在临时站点检查做题、成绩和账号隔离

准备一个只用于测试的[单卡站点](compose-postgres.md#full-site)，导入默认题库。确认显卡可独占，`/health/` 中的 `evaluation` 和 `gpu_evaluation` 都是 `available`。在已安装浏览器依赖和 Chromium 的开发环境里，把下面的端口改为测试站的 Web 端口。这个命令会创建两个账号、申请令牌并实际运行 CUDA 代码。

```sh
mkdir -p test-results
.venv/bin/python tests/browser_cuda_practice.py \
  --server http://127.0.0.1:8019 --allow-local-http \
  --isolated-test-site --output test-results/cuda-practice
```

每个账号检查一道题。先运行公开样例，再依次正式提交参考解、三份错解和参考解。学习记录应显示五次正式成绩，其中两次通过。脚本还检查中英文进度页面、账号导出的原始代码、游客和另一账号的访问权限。

站点支持[逐批计时](../editor.md#practice-history)时，可加 `--check-batch-times`。浏览器用 320 像素宽的窗口比较两次参考解，检查页面是否标出了相同源码。每一批的数字、顺序和刻度都要与本人通过 API 读到的成绩一致。另一账号打开同一比较链接应收到 404。这些检查不增加提交次数。

向量题另有一次正式提交。脚本在手机窗口保存包含中文和表情符号的 20,001 字节草稿，在关闭 JavaScript 的表单中确认超限提示，再删去一个字节提交。共执行 13 次评测。按默认额度，向量题账号需要 1,170 整卡秒，矩阵题账号需要 990 整卡秒。

每轮选择新的输出目录。通过时 `result.json` 的 `passed` 为 `true`，两名测试用户已删除。中途退出时保留原站和输出目录。`accounts.private.json` 含测试账号密码，请勿上传。先核对报告中最后一次请求或提交，再从该账号查看题目历史。不确定任务是否已运行时，不要重复提交。想比较两种矩阵实现，可继续运行[优化实验](#matrix-optimization-lab)。

<a id="cuda-review-package"></a>

### 使用令牌和评审包

先从原始评审输入生成供检查工具读取的完整包。此步骤仅读取本地文件。[CUDA 内容契约](../cuda-contract.md)。

```sh
mkdir -p test-results
.venv/bin/python manage.py content_compose \
  --base content/starter.json --append content/candidates/cuda.json \
  --output test-results/cuda-review.json
.venv/bin/python manage.py content_check test-results/cuda-review.json
```

输出为 56 个知识节点、28 道题，权限为 0600，已存在的输出文件不会覆盖。需要重新生成时选择一个新文件名。可以重复 `--append` 加入其他全新 ID。该命令不用于修改已有版本。包包含参考实现和受保护数据，不要放到网站静态目录。

仅查看候选页面时，可以在新建临时 SQLite 库中导入并关闭评测。不要向正在使用的开发或部署数据库导入示例全量包：

```sh
PRAXIMESH_CUDA_REVIEW_DIR=$(mktemp -d /tmp/praximesh-cuda-review.XXXXXX)
env -u DATABASE_URL SQLITE_PATH="$PRAXIMESH_CUDA_REVIEW_DIR/review.sqlite3" \
  .venv/bin/python manage.py migrate --noinput
env -u DATABASE_URL SQLITE_PATH="$PRAXIMESH_CUDA_REVIEW_DIR/review.sqlite3" \
  .venv/bin/python manage.py content_import test-results/cuda-review.json
env -u DATABASE_URL SQLITE_PATH="$PRAXIMESH_CUDA_REVIEW_DIR/review.sqlite3" JUDGE_ENABLED=0 \
  .venv/bin/python manage.py runserver 127.0.0.1:8019 --noreload
```

此时可阅读题意、编辑和保存草稿，不能执行 GPU 评测。停止该测试 Web 后才能删除自己创建的临时库。生产发布仍按原全量内容审核流程处理，不使用此示例覆盖既有目录。

真实内容验收使用独占单卡、独立测试站点和合成账号。Web 与专用 GPU worker 连接同一测试库，配置允许的设备并等待完整启动。两题曾通过实际队列完成参考解与错解检查。[准入配置](#gpu-admission)和[硬件验收记录](../acceptance-compose-postgres.md#gpu-compose)。

每题运行一次公开参考 Run、一次正式参考 Submit、三次错解 Submit 和一次恢复参考 Submit，预约 990 整卡秒。使用默认每日 1800 秒额度时，每个合成账号验一道题。为各账号分别准备含提交及读取结果权限的令牌，将当前账号令牌放在 `PRAXIMESH_API_TOKEN` 中。[令牌与 API](../local-practice.md)。

```sh
.venv/bin/python scripts/gpu_content_acceptance.py \
  --package test-results/cuda-review.json \
  --incorrect tests/cuda_incorrect_solutions.json \
  --server http://127.0.0.1:8019 --allow-local-http \
  --isolated-test-site --problem cuda-vector-add --output test-results/cuda-vector-review
```

换用第二个测试账号的令牌，以 `--problem cuda-matrix-product --output test-results/cuda-matrix-review` 运行另一题。省略 `--problem` 会为同一账号检查全部 CUDA 题，此包共需 1980 整卡秒。

外部测试站点使用 HTTPS，私有 CA 用 `--ca-file` 指定。不支持跳过证书检查、代理转发或重定向。命令会先比对所有题目摘要，正式结果须来自同一运行环境。每项报告保留源码摘要、请求键、任务 ID、公开结果及计时，不保存令牌或源代码。报告目录和文件分别为 0700/0600，不覆盖已有目录。

观察期限默认为每题每次任务 600 秒，可用 `--timeout` 调整。它不终止任务。连接中断、平台错误、额度不足、版本变化或结果不匹配均使报告失败，并停止后续提交。保留报告和测试站点，根据任务 ID（或尚未得到 ID 时的幂等请求键）检查已提交任务。不要换请求键重复发送。确认 worker 已恢复设备、没有未结束任务或物理预约后，再关闭自己的测试服务和数据库。报告是内容验收记录，不是 `JUDGE_RECEIPT`，不能用于绕过完整启动。

验收进程中断后，若 `result.json` 的某条记录已有 `submission_id`，可用原测试账号查询服务器保存的结果。将下方的 `SUBMISSION_ID` 换成这条记录的 UUID。令牌过期时，登录同一账号签发带读取结果权限的新令牌，在本机更新 `PRAXIMESH_API_TOKEN`。

```sh
.venv/bin/python scripts/practice.py \
  --server http://127.0.0.1:8019 --allow-local-http status SUBMISSION_ID
```

服务器可能已将报告中仍标为 `waiting` 的提交判完。此命令只读，返回任务状态、题目版本和评测指纹。跨 UTC 日期查询时，`resource_reservation.day` 保留原任务的预约日，`gpu_budget.day` 是查询时的额度日期。[结果字段与额度](../local-practice.md#submission-budgets)

<a id="matrix-optimization-lab"></a>

### 在网页上比较直接累加与分块矩阵乘法

在已初始化优化路径、单卡 worker 就绪的独立测试站点运行下列命令。浏览器创建合成账号，从教程进入矩阵乘法题，在编辑器中提交两份不同的源码。每次正式提交预约 180 整卡秒，共需 360 秒额度。报告核对正确性、题目版本、环境指纹、控制器计时及每条记录的原代码，并保存私有比较页截图。

```sh
.venv/bin/python tests/browser_cuda_optimization.py \
  --server http://127.0.0.1:8019 --allow-local-http \
  --isolated-test-site --output test-results/cuda-matrix-optimization
```

为每轮选择新的输出目录。成功后测试删除自己的账号。观察失败时保留原站点、任务及目录内的 `account.private.json`，可用合成账号在本题历史中核对已创建的任务。该文件含密码，应与其他私有部署文件一起保管。两次计时和差值都按本次运行报告。[教学设计](../adr/106-cuda-matrix-optimization-practice.md)

要同时验收「编辑这次提交的代码」，在支持该功能的站点给上述命令加 `--check-submission-editor`。浏览器从比较页打开第一次提交的内核，逐字核对后返回题目，再核对第二次提交留下的草稿。这一步只读取现有的两次提交。[提交与草稿](../editor.md#practice-history)

加上 `--check-batch-times` 可以核对两份内核各自的五批用时，以及并排比较时的共同刻度。两份源码不同，页面上不应出现代码相同的提示。开启此项检查后，测试账号的逐批测量值会保存在本次私有报告里。旧版缺少计时表时省略这个选项。

在支持[提交确认超时](../editor.md#submission-retry)的版本上，加 `--check-editor-retry` 可以检查重试会不会重复占用 GPU 额度。第一次提交直接累加内核时，浏览器收到 202 后暂时不把完整回复交给编辑器。等按钮恢复后，脚本用原代码、原请求键再点一次提交，应返回 200 和原任务 ID。分块内核照常提交。最后对照个人导出和两份正式成绩，确认只有两个任务、两笔各 180 秒的用量，草稿还是第二份代码。测试账号的请求键和任务 ID 会留在私有报告里。没有收到第一份响应时，脚本会停下，保留现场。

如果旧脚本在 `Response.json` 报错，先用保留的测试账号核对本题历史和个人导出。浏览器跳到成绩页后，Playwright 可能已经读不到提交响应。新版脚本会先核对回复里的任务 ID，再让编辑器打开成绩页。

## 不占 GPU 的控制链检查

可信控制程序有时先关闭标准输出和错误管道，再退出。控制器读完两路管道后会等待原来的子进程退出，继续按原期限处理取消、退出码与清理。每组 30 次本机样本中，固定 Python 命令的 p90 从 63.4 ms 降至 13.8 ms，主动关管道后等待 6 ms 的固定命令中位数从 61.8 ms 降至 26.2 ms。Docker 查询没有出现空管道等待，中位数约 65 ms。这组检查衡量进程等待。真实任务的启动时间按对应镜像和硬件另行验收。219 项回归及两组原始计时在 `test-results/gpu-repeat-cleanup-2026-11-30/`。

适用于显卡暂被占用时开发、检查 worker 控制链，或在目标 Linux 主机核对用户服务管理器及 CPU/内存/PID 委派。需要项目 Python 环境、可用的普通用户 systemd 管理器和 cgroup v2。不需要显卡、驱动或 CUDA 制品。不要用 sudo，也不在普通 Web/CPU worker 容器内执行。

```sh
.venv/bin/python scripts/gpu_control_acceptance.py
```

脚本只启动固定 CPU 休眠进程树，创建本次独有的临时服务与合成锁身份，依次验证硬期限、主进程退出、控制器退出后的接管，以及拒绝停止身份不符的服务。结束后检查全部自有服务已停止、cgroup 无进程。原始记录保留在 `test-results/px-gpu-control-*/result.json`，须有 `passed: true` 和四项 `checks`、四项成功 `cleanup`。

实际读取服务父 cgroup 的 2 核、2 GiB、零 swap 和 512 PID 限制。这不是 GPU 或显存验收，也不创建启动 receipt。配合开发测试使用现有 [PostgreSQL 验证入口](../../README.md#开发与检查)检查 `tests/test_gpu_control.py`、`tests/test_gpu_resources.py`。正式 worker 仍须在运行时验证设备占用与恢复，不能手工把数据库设备状态设为 ready。

要继续检查外层控制器与私有命名空间的连接，再准备 RootlessKit、可用的 subuid/subgid 映射及 iproute 工具，并执行：

```sh
.venv/bin/python scripts/gpu_namespace_acceptance.py
```

这一步也不需要显卡、驱动或 CUDA 制品。它使用完全断网的独立命名空间和固定 CPU 进程，验证大消息传输、断连、额外消息拒绝、独立期限及同 UID 的错误 cgroup 拒绝。检查环境变量白名单、实际父组限额与工作目录清理。结果在 `test-results/px-gpu-namespace-*/result.json`，应有五项成功 `checks`，每项 `cleanup.cgroup_empty`、`workspace_removed` 为 `true`，总 `passed` 和 `temporary_directory_removed` 为 `true`。

该脚本只运行控制进程，没有运行 Podman guest、CUDA 或 GPU 恢复探针。启动失败时保留失败结果，先核对 RootlessKit 与 `ip` 是否位于系统路径。不要通过继承整套 worker 环境变量修复，也不要把残留目录或设备预约直接删除。

修改运行适配器或控制器入口后，还可在同样的非 GPU 环境验证实际加载和错误顺序拒绝：

```sh
.venv/bin/python scripts/gpu_controller_acceptance.py
```

它不接收设备或学员源码参数，不需要 CUDA 制品。只在私有服务中启动可信入口，核对对端后发送顺序错误的请求，确认在准备运行时之前失败并退出。结果位于 `test-results/px-gpu-controller-*/result.json`。`passed`、`rejected_before_runtime_preparation`、`cleanup.cgroup_empty`、`workspace_removed`、`temporary_directory_removed` 均应为 `true`。该入口不验证 CUDA 执行或 GPU 恢复。

## 不占 GPU 的离线容器检查

适用于继续验证真实隔离容器启动、管道、资源限制和回收。除上述用户服务及命名空间依赖，还需 Podman、fuse-overlayfs、固定完整 runsc 归档和 Python OCI 归档。不需要 NVIDIA 驱动、Toolkit 或 NVRTC。本机已有这两个归档。新环境先按[固定制品准备](#提前保存固定镜像减少下载依赖)下载：

```sh
.venv/bin/python scripts/gpu_runtime_acceptance.py \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --image-archive var/gpu-preflight/python-image-20261030.oci.tar
```

检查不接受学员源码，明确关闭 nvproxy，不映射 GPU。固定 runsc guest 验证只读根文件系统、私有文件/宿主回环网络/设备隔离、输出限制、超时、取消、附着客户端异常退出、实际 CPU 节流、512 MiB 内存和 32 MiB 临时存储边界。宿主 PID 限额由私有控制器命名空间中的固定可信原生探针验证：在专用叶组实际触及父组 256 个任务的上限，再清理全部自有子进程。不会在共享主机 cgroup 中运行该探针。每个场景后启动新隔离容器检查重新运行。

结果在 `test-results/px-gpu-runtime-*/result.json`。总 `passed` 和 `controller.passed` 应为 `true`，有九项成功 `controller.checks` 和十七项 `controller.cleanup`。`controller.private_store_removed`、`service_cleanup.cgroup_empty`、`workspace_removed`、`temporary_directory_removed` 均应为 `true`。PID 检查的 `details` 应记录 255 个子进程、至少一次内核拒绝及零剩余任务。探针自身计入第 256 个任务。任一失败保留原始记录，先修正原因再重放，不手动把设备标为可用。

这个入口不会修改共享 Docker/Podman 存储或用户配置，也不生成 GPU receipt。容器正常退出和 CPU 重新运行成功，不证明 CUDA 设备已恢复。正式 GPU 提交仍关闭。

## 不占 GPU 的异常恢复检查

适用于验证控制器被强制终止后，替代进程能否回收映射 UID 的私有存储。使用与上节相同的用户服务、命名空间及离线制品依赖，串行执行：

```sh
.venv/bin/python scripts/gpu_recovery_acceptance.py \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --image-archive var/gpu-preflight/python-image-20261030.oci.tar
```

脚本在固定 CPU guest 确实运行后，分别触发任务控制器立即退出、整服务终止、独立硬期限，以及维护控制器立即退出。确认原进程树停止，再用持久身份启动新的回收服务。还验证活动任务不能回收，以及回收服务在删除前中断后的接管。它只创建并处理本次独有服务、锁和目录，不访问 GPU、不修改共享容器存储。

结果在 `test-results/px-gpu-recovery-*/result.json`，应有四项成功 `checks`。每项 `all_task_processes_stopped`、`recovery.workspace_removed`、`service_cleanup.cgroup_empty` 为 `true`，总 `passed` 和 `temporary_directory_removed` 为 `true`。回收过程核对原 UID/GID 映射及目录身份。错误、映射变化或残留挂载会保留现场。不要手工删除未知目录、调整 subuid/subgid 来绕过核对，或据此释放设备预约。下一步真实 CUDA 恢复与正式准入仍需独占卡。

启动状态与接管边界可使用一次性 PostgreSQL 检查：

```sh
.venv/bin/python scripts/postgres_tests.py -q \
  tests/test_gpu_worker.py tests/test_gpu_worker_postgres.py \
  tests/test_gpu_readiness.py tests/test_gpu_readiness_postgres.py \
  tests/test_gpu_startup.py tests/test_gpu_execution.py \
  tests/test_gpu_control.py tests/test_gpu_resources.py
```

这组检查会自动清理自有数据库容器和卷，覆盖 worker 循环、真实进程信号和领取/结算竞争。GPU 执行使用明确的测试替身，不能作为真实设备恢复证据。不要直接调用数据库的恢复转换来绕过就绪检查。

## 不占 GPU 的控制器故障检查

适用于修改维护协议的握手、控制器退出、通道失联、服务硬期限或后续新调用恢复。复用上面的离线制品与用户服务依赖，串行运行：

```sh
.venv/bin/python scripts/gpu_lifecycle_acceptance.py \
  --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --image-archive var/gpu-preflight/python-image-20261030.oci.tar
```

它在真实 CPU/runsc 容器存活后，执行与 GPU 控制器共用的固定故障握手和终止观察。退出与硬期限须先独立停止。失联须由外层清理仍存活的服务。随后处理映射存储，以同一持久维护身份的新调用、新容器执行固定 CPU 检查。

结果在 `test-results/px-gpu-lifecycle-*/result.json`，应有三个 `passed: true` 的 `checks`。每项 `fault` 与 `recovery` 的 `service_cleanup.cgroup_empty` 和 `workspace_removed` 均为 `true`，两者 `invocation` 及 `runtime.container_id` 不同。总 `passed` 与 `temporary_directory_removed` 也须为 `true`。此入口不映射 GPU、不调用 CUDA、不生成凭证，不证明正式 GPU 路径的恢复或总时限。

## 重放单卡环境检查

适用于准备 GPU 执行环境和排障。它不安装常驻 worker、不生成评测 receipt，也不会开放网站提交。需要维护者明确分配一张空闲 GPU。脚本拒绝 `all`，发现已有计算任务就退出。

所有模式共用每卡主机锁，默认目录为 `/run/user/UID/praximesh-gpu-locks`，也可显式传 `--lock-directory`。同一平台的全部控制器必须共用该私有目录。目录权限为 0700，锁文件保留，不随测试清理。它不能阻止其他账号运行 CUDA。即使 GPU 利用率为零，发现已有计算进程仍须协调释放，不能直接终止未知任务。

本机已具备：普通用户可用的 systemd 管理器及委派的 cgroup v2 控制器、RootlessKit 3.3、Podman 5.8、slirp4netns、fuse-overlayfs、NVIDIA Container Toolkit 和受固定 runsc 支持的驱动。使用项目 Python 3.11+ 环境。不要使用 sudo。其他机器先准备这些依赖与权限，并允许拉取固定的 NVIDIA 样例镜像。

本机归档已在 `var/gpu-preflight/gvisor.tar.bz2`。新环境先按[固定制品准备](#提前保存固定镜像减少下载依赖)下载完整 runsc 归档，确认单卡授权与空闲后执行：

```sh
.venv/bin/python scripts/gpu_environment_probe.py \
  --gpu 0 --runtime-archive var/gpu-preflight/gvisor.tar.bz2
```

`--gpu` 也接受完整 GPU UUID。只能指定已授权设备。整个试验有 360 秒服务时限、2 核/2 GiB/512 PID 总预算。串行工作负载的父 cgroup 限制为 0.5 核、512 MiB、零 swap、256 PID。这些 PID 包括 gofer、sentry 和驱动辅助程序开销。

脚本依次验证单卡可见性、厂商 CUDA 正确性和实际 CPU 节流，结束后删除专属容器、存储和临时服务。命令退出码须为 0。输出目录 `test-results/px-gpu-cgns-*/` 中，`result.json` 应有 `passed: true` 且无清理错误，`outer.json` 的两个 `temporary_*_removed` 应为 true。`service.log` 和 `runsc/` 保留失败细节。固定公开镜像使用临时空认证文件拉取，不继承或改写用户的 registry 凭证。

如果停在镜像拉取阶段，先检查仓库及代理连通性。下载超时不表示 GPU 不可用。本次曾出现继承代理的下载超时，直连重放成功。仅当目标网络允许直连时，可为单次命令去掉代理环境后重试，不必改动正在运行的 Docker 服务。

## 重放内核正确性检查

在上述依赖和单卡授权基础上，增加固定 NVRTC 13.1.115 归档。不需要在宿主执行 CUDA 编译器。本机已保存 `var/gpu-preflight/nvrtc-13.1.115.tar.xz`，可以直接执行第二条命令。新环境先下载：

```sh
curl --fail --location --retry 3 \
  --output var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  https://developer.download.nvidia.com/compute/cuda/redist/cuda_nvrtc/linux-x86_64/cuda_nvrtc-linux-x86_64-13.1.115-archive.tar.xz

.venv/bin/python scripts/gpu_environment_probe.py \
  --gpu 0 --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz
```

脚本在解包前验证固定 SHA-256，再校验动态库。只将最小受信驱动和编译库只读挂载进固定 Python 镜像。向量加法、矩阵乘法的参考解和针对性错解均在 gVisor 内编译和执行，预期值留在控制器。`result.json` 还应包含 7 个通过的 `kernel_probes`。此模式同样检查单卡、实际 CPU 限额和清理。

各模式串行执行，不接受任意学员源码、不生成正式 receipt，也不开放网站提交。正常内核成功不能代替非法访存、显存耗尽、超时、设备恢复和可信性能验收。实现与未完成门槛见 [RFC-019](../rfcs/019-gpu-kernel-evaluation.md)和 [G1 记录](../acceptance-g1.md)。

## 重放设备故障与恢复检查

仅在维护者专门分配的空闲单卡执行，不能与科研任务或其他评测并行。沿用上述两个固定归档，增加 `--fault-probes`：

```sh
.venv/bin/python scripts/gpu_environment_probe.py \
  --gpu 0 --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --fault-probes
```

此模式测试设备输出不能伪造协议、设备堆的小额成功/超额失败、非法访存、超过本卡容量的模块分配、非法 PTX、长运行内核终止及后续正确解恢复。必须出现 9 个通过的 `kernel_probes`，并有目标设备空闲记录和 `kernel-timeout_termination`。控制器在 8 秒期限后只终止本次创建的容器，等待实际退出。CLI 超时本身不算清理成功。

每次结束后还通过宿主 `nvidia-smi` 检查目标卡无计算进程，未知进程不会被终止，设备不会被重置。仍有计算进程时检查失败，不把设备视为可用。超出整卡容量的分配失败不证明本卡支持任意较小显存配额。当前设备堆限制为 8 MiB，模块、驱动和整卡预算仍须在正式 worker 策略中单独定义。

该入口仍是组件检查，不包括队列取消、worker 失联、租约争用或正式成绩。历史结果与尚未完成项见 [G2 记录](../acceptance-g2.md)。

## 提前保存固定镜像，减少下载依赖

离线 CPU 检查与 GPU 组件共用完整 runsc 归档。内核、故障和离线 CPU 模式还共用固定 Python OCI 归档。本机已准备下列两个文件，无需再次下载。新环境先下载完整 runsc。程序会核对内置 SHA-512 和 runsc 摘要，并保留 sidecar 二进制：

```sh
mkdir -p var/gpu-preflight
curl --fail --location --retry 3 \
  --output var/gpu-preflight/gvisor.tar.bz2 \
  https://storage.googleapis.com/gvisor/releases/release/20261026.0/x86_64/gvisor.tar.bz2
```

需要 `skopeo` 才能制作 Python 镜像归档，重放只需归档本身。保存到尚不存在的目标文件：

```sh
GODEBUG=http2client=0 GOMAXPROCS=2 skopeo \
  --override-os=linux --override-arch=amd64 --command-timeout=180s \
  copy --preserve-digests --src-no-creds --retry-times=2 \
  --image-parallel-copies=1 \
  docker://docker.io/library/python@sha256:77923445c077d8eb971b14b2b114a1d9cd4a87edb4c75654820ca4832ee8cb15 \
  oci-archive:var/gpu-preflight/python-image-20261030.oci.tar
```

使用归档重放全部设备故障检查。去掉 `--fault-probes` 即为参考解/错解模式：

```sh
.venv/bin/python scripts/gpu_environment_probe.py \
  --gpu 0 --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --image-archive var/gpu-preflight/python-image-20261030.oci.tar \
  --fault-probes
```

探针先复制归档到自有临时目录，验证固定清单及所有配置/镜像层的摘要、大小和平台，拒绝多余文件、重复成员及链接，再导入独立存储并核对实际镜像 ID。它继续运行全部真实隔离、正确性或故障检查，不复用 receipt。归档保留用于后续重放，导入后的临时存储仍会清理。

<a id="交互执行与批次计时检查待真实验收"></a>

## 交互执行与批次计时检查

要了解同一段代码重复运行时的波动，可以在一张空闲、可独占的显卡上做这项检查。示例选用 GPU 0。它会启动独立的 Podman 和 runsc 会话，控制器负责比较预期结果。

```sh
.venv/bin/python scripts/gpu_environment_probe.py \
  --gpu 0 --runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --image-archive var/gpu-preflight/python-image-20261030.oci.tar \
  --session-probes
```

命令会检查参考解、错解、编译与入口错误、最大输入、公开 Run、批次采样、资源超限、取消、客户端异常退出和故障后的恢复。它会关闭 runsc 和 NVRTC 的详细诊断日志。请把 `--fault-probes` 留给单独的一次运行。

1. 确认命令正常退出，`outer.json` 中的 `temporary_cgroup_removed` 和 `result.json` 中的 `passed` 都为真。逐项核对 `session_cleanup` 里的容器退出和设备空闲记录。
2. 在 `session_probes` 里找到 `maximum-matrix` 到 `maximum-matrix-5`。五次会话使用相同代码和输入，各自重新编译和预热。`result.performance.samples_ms` 依次列出五批测量值。
3. 对照每项检查的 `batch_cpu`。其中的 `roundtrip_ms` 与同一批的成绩一致。其余三项取自本次私有工作负载组的 `cpu.stat`，分别是消耗的 CPU 时间 `usage_usec`、限流次数 `nr_throttled` 和累计限流时间 `throttled_usec` 的增量。两个时间计数器都用微秒。读数间隔还包括请求编码和响应解码，不能把限流时间直接从成绩里减掉。[实测示例](../acceptance-g4.md#batch-cpu)

采样条件固定为同一输入、每批 16 次、2 批预热和 5 批测量。取控制器发送请求到收到结果的批次墙钟中位数，包含通信、分配及同步成本。若要测量单个 CUDA 内核的执行时间，需要单独计时。此命令只检查会话组件。站点仍需完成启动、核对本次凭证并通过正常队列提交。参阅[公开计时榜](../sharing.md)和[单卡计时结果](../acceptance-gpu-site.md)。

## CPU 委派问题的原因

在测试主机上，Docker 有内存限制却没有 CPU 配额。沿 cgroup 层级检查后，发现 CPU 控制器没有委派给用户服务。

- 内核启用 `CONFIG_CGROUPS`、`CONFIG_CGROUP_SCHED` 和 `CONFIG_CFS_BANDWIDTH`。
- 系统 cgroup v2 包含 `cpu`，但 `user@2031.service` 只获委派 `memory pids`，其 cgroup 中没有 `cpu.max`。
- rootless Docker 服务自身的 `Delegate=yes` 不能弥补上层用户管理器没有获得的 CPU 控制器。

这类问题应检查实际 Docker context 和用户服务，不能据此认定整台主机不支持 CPU 配额。Docker 官方说明了 [rootless 控制器委派要求](https://docs.docker.com/engine/security/rootless/tips/#limiting-resources)。

## 其他主机遇到 CPU 配额缺失时

优先在专用、可销毁的执行节点准备运行时和固定 GPU 设备。部署控制器、数据库凭证和科研任务不放进这个执行环境。若沿用现有共享主机，先确定专用执行账户、设备和维护窗口，系统配置由主机管理员处理。

请管理员核对目标用户管理器的 systemd 覆盖配置。测试主机的部署账号对应 `user@2031.service`。在其他主机上，先用 `id -u` 确认部署账号的 UID，再为对应实例配置控制器，避免影响其他账号。

```ini
[Service]
Delegate=cpu cpuset io memory pids
```

应先保留已有覆盖配置，再重载 systemd，并在维护窗口使目标用户服务及 Docker 获得新委派。是否需要重启用户管理器/daemon 由实际生效情况决定。这可能影响当前 Compose 及该用户其他容器，本项目不会自动执行主机改动。单独写入配置或 `daemon-reload` 不等于运行中的服务已经获得 CPU 控制器。

修复后用目标账户和**实际执行节点所使用的 Docker context**复核：

```sh
docker context inspect --format '{{json .Endpoints.docker.Host}}'
docker info --format '{{json .SecurityOptions}}'
docker info --format '{{json .CgroupDriver}} {{json .CgroupVersion}}'
docker info --format '{{json .MemoryLimit}} {{json .SwapLimit}} {{json .PidsLimit}} {{json .CPUCfsQuota}}'
```

Docker CLI 的 Go 模板使用 `.CPUCfsQuota`。Engine API/JSON 的字段名则是 `CpuCfsQuota`。两者大小写不同。若看到 `can't evaluate field CpuCfsQuota in type system.dockerInfo`，应修正检查命令，不能据此判断控制器委派失败。本机已复现这个命令错误，修正后输出为 `true true true true`。

四项资源能力必须全部为布尔值 `true`，随后还要用受限真实任务验证 CPU、内存和 PID 上限确实生效。不能删除 `judge/sandbox.py` 的配额检查，也不能以普通容器或可由学员程序解除的 `ulimit` 替代隔离门槛。

## GPU 隔离还需要什么

现有 [gVisor 适配器](gvisor.md)只支持 Python JSON 函数。GPU 路径需要单独实现、定义策略摘要并运行相应探针。候选方案为固定版本 gVisor `runsc` 与 `nvproxy`，需逐项验证：

1. **运行时与驱动匹配**：固定 `runsc` 的来源、版本和摘要，用 `runsc nvproxy list-supported-drivers` 核对宿主驱动的精确版本，再核对 CUDA/编译器及镜像。不能只比较驱动主版本，也不能用允许未支持驱动/强制 ABI 的开关代替验收。
2. **设备兼容性**：gVisor 官方列出的已支持设备不含 RTX 3090。文档指出相同架构的消费卡可能工作，但仍需要实际试验，不能承诺安装后可用。[官方 GPU 兼容性与边界](https://gvisor.dev/docs/user_guide/gpu/)
3. **执行边界**：只暴露被预约的 GPU，限制网络、挂载、进程和输出。数据库与发布凭证留在可信控制器。`nvproxy` 仍依赖宿主 NVIDIA 驱动，驱动在信任边界内。rootless、设备注入与所选运行时的组合必须单独验证。
4. **故障回收**：验证超时、取消、worker 失联、显存耗尽、非法访问与残留任务清理。无法确认设备已恢复时停止领取任务，不能把故障设备立即分配给下一位学习者。

首轮可只验证一张独占 GPU、一次一个任务。多张卡用于增加容量之前，先记录设备身份、驱动/编译器/镜像及性能基准条件。独占整卡是资源分配策略，不自动证明显存预算或故障隔离已成立。

## 可以继续实现的产品部分

| 工作 | 完成标准 |
| --- | --- |
| GPU 题型与内容契约 | 明确接口、容差、公开样例、受保护用例和预算。准备正确实现与针对性错解，沿用现有题目不可变版本 |
| 编译与执行后端 | 编译器和学员程序都在已验证隔离内运行。可信端保留答案，不能信任 guest 自报通过或耗时 |
| 设备预约与队列 | GPU 能力和设备身份进入路由、租约、预约、取消、健康与故障关闭逻辑。CPU/WASI worker 不领取 GPU 任务 |
| 正式结果与可比性 | 正确性和性能分别记录。只比较同题版本、硬件、运行时和基准条件的结果。禁止将 guest 日志当正式性能证据 |
| 页面与学习证据 | 沿用现有 Run/Submit、历史、隐私、进度和分享规则。未验收 GPU 环境时关闭提交 |
| 完整验收 | 参考解、错解、资源超限、恢复、真实队列与浏览器全部实测，记录运行时/策略/设备身份 |

这些实现可以在环境准备期间推进。静态和模拟检查只能验证契约、调度与拒绝行为。真实 GPU 正确性、性能、隔离及回收必须在选定设备上完成。第一道 CUDA 题建议先覆盖简单算子和明确边界，随后再增加优化级别与性能比较。

## 与部署 runner 的关系

GPU worker 不需要注册为 GitHub runner 才能接收学员任务。部署 runner 也不需要 GPU。它只操作预置发布包。将 GPU 隔离测试接入 Actions 时，使用独立、可销毁且不持有生产凭证的验收节点，并仅运行已审查代码。现有 `praximesh-judge` 标签和 `sandbox.yml` 不是 GPU 功能的交付证明。

注册和发布顺序见 [CI 与 runner 指南](ci.md)。完整未完成项见[需求追踪](../requirements.md)。
