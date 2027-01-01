# 构建、校验与导入发布制品

默认 SQLite Compose 从源码构建。PostgreSQL Compose 和 HTTPS 发布协调器使用固定版本的发布包。有现成包时，可直接按相应手册安装。自行制作、转换或校验发布包时再使用本页。[部署方案选择](README.md)

发布制品把同一源码快照、锁文件、Web 镜像和 WASI worker 镜像绑定起来。用 `load` 将镜像导入 Docker。使用发布协调器时，`deploy.py apply` 会在维护窗口内备份和恢复数据库、执行迁移、检查新版本并切换代理。设计见 [RFC-004](../rfcs/004-release-artifacts.md)、[ADR-008](../adr/008-deployment-generations.md)及[部署协调指南](production.md)。

根据目标 Docker 的镜像存储和是否启用 CUDA 选包。推荐的四个目录、清单摘要和实测范围统一列在[当前自部署制品](../acceptance-compose-postgres.md#current-package)。

| 目标 Docker 镜像存储 | CPU 评测 | CPU 和单卡 CUDA 评测 |
| --- | --- | --- |
| 经典存储 | 格式 1，Web 和 CPU worker | [格式 2](#gpu-release)，另含 GPU worker 和 GPU 任务镜像 |
| containerd 存储 | [格式 3](#containerd-release)，两个镜像 | [格式 4](#containerd-release)，四个镜像 |

<a id="containerd-release"></a>

## Docker containerd 镜像存储

在拟安装的主机用 `docker info --format '{{.Driver}} {{json .DriverStatus}}'` 检查所选 daemon。输出含 `io.containerd.snapshotter.v1` 时，可直接接收为该存储生成的发布包。手头只有经典格式 1（CPU）或 2（四镜像）的维护者，也可以在任意构建主机离线转换。目标目录须是新目录，放在原发布目录之外。

```sh
.venv/bin/python scripts/release.py for-containerd \
  --release /absolute/path/to/classic-release --sha256 TRUSTED_CLASSIC_SHA256 \
  --output /absolute/path/to/containerd-release
```

将输出目录和新打印的 `RELEASE_SHA256` 用于目标机的 `verify`、`load` 或首次 `prepare_compose.py`。新清单中的 `image_configs` 可逐项与原清单的 `images` 对照。源归档逐字节保留，格式 3 交付 Web 和 CPU worker，格式 4 另含 GPU worker 与任务镜像。两种格式继续沿用原有评测准入、设备独占和备份要求。原站点切换版本时走该站点的维护流程。[身份设计](../adr/107-containerd-release-identities.md)

<a id="self-build"></a>
<a id="构建"></a>

## 从仓库源码构建

只有 Git 克隆时可以自行生成发布包。新建构建环境，按 [WASI 运行包](wasi.md#构建)依次构建 CPython、QuickJS 和 [NumPy 扩展](wasi.md#numpy)，将最后生成的格式 4 目录和清单摘要设为 `JUDGE_WASI_BUNDLE`、`JUDGE_WASI_SHA256`。首次构建需要访问这些固定上游制品和基础镜像。CPU 站点使用下方命令，CUDA 站点使用[四镜像命令](#gpu-release)。

选择构建用的 Docker 后，`release.py build` 按其镜像存储直接生成适配的制品。经典存储生成格式 1 或 2，containerd 存储生成格式 3 或 4。构建过程中需要能存放 Docker 导出归档、最终的未压缩归档和一个展开中的镜像层。把输出的三个文件及独立记下的 `RELEASE_SHA256` 交给使用相应存储的部署机。

在可信 Linux x86_64 工作区完成质量检查，按 [WASI 指南](wasi.md)构建当前策略的解释器，然后执行：

```sh
uv sync --frozen --group judge --group browser
.venv/bin/python scripts/release.py build \
    --bundle "$JUDGE_WASI_BUNDLE" \
    --bundle-sha256 "$JUDGE_WASI_SHA256" \
    --output var/releases/candidate
```

输出目录必须不存在。工具复制允许的源码目录与文件，排除运行状态、环境凭证、私钥、数据库和缓存，拒绝符号链接。从捕获的字节构建，不让工作区后续修改影响正在构建的版本。这不是通用秘密扫描器：维护者仍须审查源码和内容，不能把凭证写进正常代码文件。

首次安装自建包时，在部署机同时指定该目录和构建时记下的清单摘要。以下命令启动 PostgreSQL 与 CPU 评测。使用四镜像包时可在同一命令增加 `--gpu 完整物理UUID --ai`。[设备准备与一键启动](compose-postgres.md#full-site) · [两种自建包的实测记录](../acceptance-compose-postgres.md#native-source-build)

```sh
.venv/bin/python scripts/start_compose.py --state "$HOME/praximesh-site" \
  --release /absolute/path/to/candidate --sha256 "$RELEASE_SHA256"
```

构建不依赖调用者的 `umask`：白名单源码的嵌套目录固定为 0755、文件为 0644，确保镜像中的非 root 用户能读取管理命令、迁移和静态资源。外层临时工作区仍为私有目录，运行配置与凭据不进入快照。不能通过放宽整个工作区权限解决镜像读权限问题。

仓库存在 `AGENTS.md` 时，源码快照同时保留这份开发指南。旧发布包可以没有它。新增指南不改变旧清单的必填文件或运行策略。

两个镜像共享固定基础镜像及依赖。默认 Docker target 仍为 Web。独立的 `worker` target 增加带 hash 的 `requirements-judge.lock` 和固定 WASI 制品。解释器摘要位于依赖安装层之后，更新制品不必重新下载应用依赖。镜像使用 UID/GID 65532，不包含运行数据库、receipt 或配置密钥。

四种格式使用相同的三个交付文件。

| 文件 | 用途 |
| --- | --- |
| `release.json` | 源码摘要、各角色的不可变镜像 ID、评测策略、解释器和文件校验值。格式 2、4 另含 GPU 契约与驱动清单，格式 3、4 也记录镜像配置摘要。 |
| `source.tar.gz` | 实际参与构建的源码快照，可审查与重建 |
| `images.tar` | CPU 包中的两个镜像或 CUDA 包中的四个镜像，以及它们的共享层。格式 3、4 包含 Docker 与 OCI 两套索引。 |

构建完成时，工具会输出 `RELEASE_SHA256`，即 `release.json` 的 SHA-256 摘要。请把它另存到可信的发布记录里。如果要说明发布包来自哪次 Git 提交，可以再做一次[源码核对](#match-commit)。

## 校验和导入

将完整目录和经可信渠道确认的 `RELEASE_SHA256` 交给目标主机。请从独立的可信渠道获取摘要。对刚下载的文件自行计算摘要只能了解文件内容，无法核实发布者身份。以下命令在预先安装、经过审查的控制器源码根目录运行。控制器依赖可用 `uv sync --frozen --no-dev` 安装。三个发布文件不包含控制器虚拟环境。目标主机的控制器应与待部署版本匹配，升级时尤其需要包含新表权限规则。

```sh
.venv/bin/python scripts/release.py verify \
    --release var/releases/candidate --sha256 "$RELEASE_SHA256"
.venv/bin/python scripts/release.py load \
    --release var/releases/candidate --sha256 "$RELEASE_SHA256"
```

`verify` 先检查可信 manifest，再检查文件白名单/大小/摘要、源码档案的路径/类型/内容、Docker archive 中的实际镜像配置及每个 layer 的 diff ID。验证不依赖本机已缓存的镜像层，不会解包到工作区或启动容器。`load` 在验证后导入镜像，并检查实际 image ID、平台、角色、用户、源码/策略标签及解释器配置。格式 2 和 4 还在导入前检查 GPU 角色与入口，拒绝覆盖可变镜像标签，其中可信 GPU worker 为原 rootless 映射的 UID 0，其余三个角色为 UID/GID 65532。后续部署应使用输出的不可变 image ID。

Web 不含 Wasmtime 或解释器，只记录匹配的制品摘要。worker 包含运行时。worker 的 `wasi_service` 入口要求显式 `JUDGE_ENABLED=1`，先在当前实例运行完整策略的真实探针，再启动 worker。E/F 策略为 129 项。失败不发布健康记录。所有 guest 代码仍只在 WASI 内执行。打包成普通容器不改变隔离策略，不引入宿主执行回退。

<a id="match-commit"></a>

### 核对发布包来自哪次提交

收到包和源码提交号时，在有该提交的仓库根目录运行。下面用 56 题版本的完整提交号演示。先从[发布记录](../acceptance-compose-postgres.md#current-package)选好包，设置 `RELEASE_DIR` 和 `RELEASE_SHA256`。

```sh
.venv/bin/python scripts/release.py verify \
  --release "$RELEASE_DIR" --sha256 "$RELEASE_SHA256" \
  --commit 61692c5c6f0d7a1be72daa1aef0024c8224d76dc
```

先校验三个交付文件，再把源码清单与指定提交的全部常规文件逐一比对。看到 `Matched 1554 files` 说明这个版本的文件名与内容全部相符。工作区未提交的修改、暂存区和 Git 的导出属性不影响比对。文件权限会在打包时统一设置，不参与比较。

请使用完整提交号。没有对应对象、缺文件、多文件、内容不同、符号链接或子模块都会让命令失败。只做常规制品检查时可省略 `--commit`，此时无需 Git。源码相同的两个构建仍可能产生不同的镜像，部署时请继续核对所选包的清单摘要。

<a id="image-entrypoint-check"></a>

### 核对已导入的 Web 镜像

如果维护命令在导入 `execute_from_command_line` 时失败，可以检查 `load` 输出的完整 Web 镜像 ID。将它设为 `WEB_IMAGE`，在对应的私有 Docker 上运行以下命令。检查无需数据库凭据或站点数据卷。

```sh
docker --host "unix://${DOCKER_SOCKET:-$XDG_RUNTIME_DIR/docker.sock}" run --rm \
  --pull=never --network=none --read-only --user 65532:65532 \
  --cap-drop=ALL --security-opt=no-new-privileges --pids-limit=24 --memory=128m \
  --entrypoint /usr/local/bin/python "$WEB_IMAGE" -IBc \
  'from django.core.management import execute_from_command_line'
```

入口可用时退出码为 0。在一次旧版升级演练中，有缓存的引擎找得到 Web 镜像，但容器内无法导入 Django 管理入口。在独立空存储导入同一发布包后，Web 镜像 ID 一致，管理入口可以执行，旧站完成了升级。[实际升级记录](../acceptance-f-current.md#project-filter-upgrade)

## 重放镜像验收

本节在独立验收环境运行。除了镜像内的 worker，它还在宿主执行公开任务的本地 CLI 测试，因此需要 browser/judge 依赖及与该 release 匹配的已验证 WASI bundle。先按 [WASI 指南](wasi.md)准备本地 bundle，设置 `JUDGE_BACKEND=wasi`、绝对路径 `JUDGE_WASI_BUNDLE` 及经可信构建记录确认的 `JUDGE_WASI_SHA256`。后者必须等于 release manifest 的 `judge.bundle_sha256`。仅执行 `verify`、`load` 或协调器部署不需要宿主安装 Wasmtime 或单独提供 bundle。不要在运行中的服务环境执行以下依赖同步。

```sh
uv sync --frozen --group judge --group browser
.venv/bin/playwright install chromium
.venv/bin/python scripts/release_acceptance.py \
    --release var/releases/candidate --sha256 "$RELEASE_SHA256"
```

脚本先执行[真实截图预检](validation.md#准备与运行)，通过后才校验、导入镜像，在独立临时 PostgreSQL 和 Docker 网络上运行 Web/worker。Web 的 HTTP 端口仅绑定回环。worker 只连接内部数据库网络。两者非 root、只读根、删除 capabilities、有内存/PID 限额、使用 init 回收进程，不挂宿主目录或 Docker socket。数据库使用独立 owner/Web/worker 角色。凭证通过选择性的运行环境传入，不进入命令行或镜像。

检查启动探针、镜像内策略一致性、Web 不含运行时、浏览器 Run→错误提交→Accepted→路径/历史→删除、真实任务的暂停/超时保持关闭/排空/恢复，以及错误解释器摘要导致启动拒绝。结束清理容器、网络和显式标记的数据库卷，另查卷是否已消失，才输出 `test-results/release-acceptance.json` 和受限日志。它检查当前协议的打包核心功能。生产设置/TLS 另按 [HTTPS 验收指南](validation.md)验证。

需要中止时，向本轮 `release_acceptance.py` 进程发送一次 `SIGTERM`，让它完成当前资源登记并清理。本次运行退出码为 143，未完成的检查不会写入通过记录。启动检查期间中止时，Web 和 worker 诊断日志保留在本次目录。若进程被强制终止或 Docker 已经不可用，请在该引擎核对本次容器、网络和数据库卷的归属，再处理可能的残留。

多次复验时使用 `--output-directory test-results/本次新目录`，目录必须尚不存在。默认输出目录中的旧成功摘要在预检开始前清除，原诊断日志不据此删除。失败的预检不能留下看似属于本次运行的旧通过记录。

新版验收工具还会核对[题库的评测状态](../challenges.md#practice-readiness)。如果发布包包含 `templates/practice_results.html`，暂停接单后「只累加正数」应移到「暂不可用」，恢复后应回到「已就绪」。通过时，报告中的 `practice_filter_followed_pause_and_resume` 为 `true`。旧包沿用原来的提交检查，这一项为 `false`，表示没有运行筛选检查。

验收脚本根据发布清单选择浏览器检查项。在本轮目录中查看相应功能的记录。

| 文件 | 需要核对的内容 |
| --- | --- |
| `release-browser.log` | 从旧页面保存、运行和提交都有冲突提示。确认替换只保存代码。 |
| `draft-conflict-en-320.png`、`draft-conflict-native-zh.png` | 320 像素宽的英文页面和关闭 JavaScript 的中文页面均能对照已保存的草稿。 |
| `wait-en-320.png`、`wait-zh-hans-1440.png` | 同一份错解的排队、处理和总用时相符。用例耗时单列。 |
| `retry-run.png`、`submitted-while-typing.png` | 运行样例时丢失确认，手动重试返回原任务。正式提交后继续编辑，原成绩可以在新标签页打开。再核对私有导出中三份任务各只有一个请求键。 |

早期版本只检查当时已有的功能。若在同一台机器上轮流检查多个版本，无需手工设置浏览器开关。部署协调器按当前已激活版本的清单选择检查项。

<a id="private-cases"></a>

### 核对编辑器中的自测

带有 `templates/self_test.html` 的发布包会用一个临时账号检查[网页自测](../editor.md#custom-case)。查看验收报告里的 `private_case_journey`。支持 NumPy 时，`jobs` 应记录 6 次自测、1 次公开运行和 1 次正式提交。其中一次自测会故意写错矩阵里的一个数，核对页面标出的行和列。只支持普通函数的运行包跳过这道 NumPy 题，自测共 5 次。

删号成功时 `account_deleted` 为 `true`。旧包没有自测入口时，`private_case_journey` 为 `null`。

## 激活与恢复

发布包通过核验后，单机 PostgreSQL Compose 新站使用一键启动入口，已有 Compose 站点在维护窗口切换版本。两种操作都核对相应发布包。[首次启动](compose-postgres.md#full-site) · [在原地址升级与恢复](compose-postgres.md#apply-release)

使用 HTTPS 发布协调器的站点先准备私有配置、PostgreSQL、Caddy 和服务监管，再执行 `deploy.py apply`。需要在新库中发布示例内容时加 `--initial-content`。升级保留原题库。排空、候选验证和故障恢复步骤见[生产部署手册](production.md)。

## 当前发布边界

更新依赖或基础镜像时，在独立构建环境调整锁文件/固定摘要，完成相关测试与依赖审计，再构建新的发布包。依赖更新可用 `uv lock --upgrade-package PACKAGE`、`uv sync --frozen`，同时按 CI 中的导出命令更新 `requirements.lock` 和 `requirements-judge.lock`。记录更新前后镜像摘要及验收，不在运行服务的虚拟环境中同步依赖，也不原地修改已有发布包。

制作支持 NumPy Attention 的 CPU 或 CUDA 发布包时，选用 WASI 运行包格式 4。它在格式 3 的 CPython、QuickJS 和标准库基础上增加数值运行库。WASI 格式描述 CPU 能评哪些题，本页开头的发布格式描述 Docker 如何保存哪些镜像。给目标主机启用评测前，用所选运行包执行启动检查。[构建与验证 NumPy 运行包](wasi.md#numpy)

从 GitHub 发起目标站点部署时，需为受保护的环境配置专用 runner，再手工触发部署工作流。长期主机的证书续期、容量和备份保留需要现场验收。公开运营及许可由维护者决定。[CI 与部署 runner](ci.md) · [自部署验收与后续事项](../requirements.md#remaining-gates)

<a id="gpu-release"></a>

## 同时制作 GPU 镜像的发布包

适合准备容器 GPU 节点及后续协调升级的维护者。从全新克隆构建时，下载[固定 Docker CLI](gpu.md#container-controller)、[完整 gVisor 归档](gpu.md#提前保存固定镜像减少下载依赖)和 [NVIDIA NVRTC 归档](https://developer.download.nvidia.com/compute/cuda/redist/cuda_nvrtc/linux-x86_64/cuda_nvrtc-linux-x86_64-13.1.115-archive.tar.xz)，放到下方命令指定的位置。构建器按内置摘要校验归档，并从构建机取得与部署节点驱动匹配的受信系统库。五个 GPU 参数必须一并提供，CPU 与 GPU 构建须指向同一个已验证的私有 rootless engine。打包阶段无需选择物理卡。[GPU worker 构建](container-gpu-worker.md#构建固定镜像不访问-gpu)

```sh
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
.venv/bin/python scripts/release.py build \
  --bundle "$JUDGE_WASI_BUNDLE" --bundle-sha256 "$JUDGE_WASI_SHA256" \
  --output var/releases/gpu-candidate \
  --gpu-docker-socket "/run/user/$(id -u)/docker.sock" \
  --gpu-docker-cli-archive var/gpu-preflight/docker-29.9.2.tgz \
  --gpu-runtime-archive var/gpu-preflight/gvisor.tar.bz2 \
  --gpu-nvrtc-archive var/gpu-preflight/nvrtc-13.1.115.tar.xz \
  --gpu-management-library-dir /usr/lib64
```

四镜像包以格式 2 或 4 保存同一冻结源码的 `web`、`worker`、`gpu_worker` 和 `gpu_task`。GPU 有序源码范围和契约来自冻结构建器。校验时从归档重新计算，不用当前源码代替旧版本，也不执行归档代码。数据库凭据、GPU UUID、私有状态与运行凭证都留在部署节点，不进入发布包。构建使用临时镜像标签，导入前按上面的 `verify` / `load` 命令核对独立可信摘要。

构建清理按完整镜像 ID 和原临时标签核对，不删除同名替代对象，也不修剪父镜像。如果相同镜像仍有容器引用，且只剩本次临时标签，保留镜像与标签，在构建日志旁的 `cleanup.json` 记录 `retained-in-use`。未确认的构建身份也保留。不能为清理缓存强制删镜像或停止已有容器。制品核验、缓存保留和实际站点部署是三个独立结果，见[真实记录](../acceptance-gpu-site.md)。

新构建的 GPU 元数据另声明 `worker_configuration: generation-pair-v1`，对应[代际配置发布](container-gpu-worker.md#generation-configuration)中遇到未完成切换即拒绝读取的协议。校验器接受未声明此字段的旧包，但不会将旧镜像视为支持内部配置发布。声明必须匹配已归档的协议源码范围。不要修改旧清单补字段。

导入后的无设备检查使用新的独立数据库和 Compose 项目。它在所选 daemon 上以 `--pull=never` 启动 PostgreSQL。首次使用新的镜像存储时，先向同一个 `DOCKER_HOST` 拉取仓库锁定摘要的 PostgreSQL 镜像。

```sh
PG_IMAGE=$(.venv/bin/python -c 'from scripts.production_acceptance import POSTGRES; print(POSTGRES)') &&
docker --host "$DOCKER_HOST" pull "$PG_IMAGE" &&
.venv/bin/python scripts/container_worker_acceptance.py \
  --docker-socket "${DOCKER_HOST#unix://}" \
  --release var/releases/gpu-candidate --sha256 "$RELEASE_SHA256" &&
.venv/bin/python scripts/release_acceptance.py \
  --release var/releases/gpu-candidate --sha256 "$RELEASE_SHA256" \
  --output-directory test-results/gpu-release-acceptance
```

第一个入口核对源码匹配、真实数据库最小权限、私有配置、默认关闭及失败拒绝，不映射 GPU、发布 ready 或执行任务。第二个入口沿用上文的浏览器/judge 依赖及匹配的本地 WASI 配置，验证包内 CPU 应用。输出目录必须是新目录。两者都不能作为 GPU 硬件验收。

公共 `deploy.py apply/recover` 已支持匹配的 format 2 与原 GPU 生命周期。先完成[原节点绑定](container-gpu-worker.md#coordinator-binding)，再按[生产 GPU 入口](production.md#gpu-release)激活。缺少原配置或绑定会在数据库操作前拒绝。构建、导入和无设备检查仍不表示设备就绪，每次 GPU 启动都执行完整检查。临时站点的两题 API、升级及公共命令范围见[真实记录](../acceptance-gpu-site.md#public-command-success)。制品设计见 [ADR-058](../adr/058-gpu-release-artifacts.md)，旧 G42 与[同源发布包记录](../acceptance-current-releases.md)保留原版本证据。
