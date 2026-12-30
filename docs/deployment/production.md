# PostgreSQL / HTTPS 单机部署

[部署方案选择](README.md) · 适合需要 PostgreSQL、HTTPS 和维护窗口升级的单主机站点。

`scripts/deploy.py` 管理本站的 Caddy、固定镜像和各版本的 PostgreSQL 数据库。升级时，它用 `judge_admission` 暂停接收新任务，等现有任务处理完毕再切换。本机 HTTPS 测试覆盖连续五次发布、迁移失败和中断恢复，详见[验收记录](../acceptance.md)。设计见 [RFC-005](../rfcs/005-deployment-coordination.md)、[ADR-007](../adr/007-admission-coordination.md)和[ADR-008](../adr/008-deployment-generations.md)。

## 安装顺序与文件位置

这是基于 `scripts/deploy.py` 的受控部署，不使用开发服务器或默认 Compose。所有控制命令在已审查的控制器源码根目录运行。配置、状态、数据库卷和发布目录独立保存，升级时继续使用原配置与状态。

| 阶段 | 本页位置 | 必须准备或保留的东西 |
| --- | --- | --- |
| 准备制品 | [发布包准备](#发布包准备) | 三个发布文件及独立确认的清单摘要。控制器与目标版本匹配 |
| 准备主机与配置 | [部署配置](#部署配置) | PostgreSQL、两个网络、私有配置、域名/TLS、Caddy。在首次 init 前决定注册与 AI |
| 首次安装 | [启动代理与定时维护](#systemd-services) · [激活发布包](#激活发布包) | 初始化站点、启动代理、激活发布包，再启用维护定时器 |
| 日后升级 | [激活发布包](#激活发布包) | 原配置/状态及新的可信制品。不加 initial-content。预留维护窗口和备份空间 |
| 失败恢复 | [中断、失败与恢复](#中断失败与恢复) | 原状态、token 和数据库。先 status，再 recover |
| 日常维护 | [监控与备份](operations.md) | 同一实例的 maintain、数据库备份、应用密钥及部署状态 |
| 外部证书续期 | [更新已签发的证书](#external-tls-renewal) | 在原路径安装新证书链和私钥，用 `reload-tls` 核对监听端口实际提供的证书 |

## 发布包准备

已获得可信发布包的部署者无需在目标主机另行构建 WASI 或安装 Wasmtime。自行制作发布包时先按[发布包构建](releases.md)操作。默认 Compose 构建出的镜像不是协调器要求的三文件发布目录。

目标主机准备独立控制器环境：

```sh
uv sync --frozen --no-dev
.venv/bin/python scripts/release.py verify \
    --release /srv/praximesh/releases/candidate --sha256 "$RELEASE_SHA256"
```

`RELEASE_SHA256` 来自独立可信记录，不能以下载后自行计算的值代替来源验证。`apply` 会校验并导入包中的镜像。仅执行 `release.py load` 不会激活服务。以下配置中的 Caddy 可由 `scripts/fetch_caddy.py --output /absolute/path/to/caddy-2.11.7` 获取固定版本，再填写实际绝对路径。

## 部署配置

目标为专用 Linux x86_64 主机及部署账号，工具使用本账号的 Docker socket。先准备经验证的控制器源码、锁定的 Python 环境、Caddy、[发布包](releases.md)，以及专用 PostgreSQL 17 容器。数据库端口只发布到 `127.0.0.1`。容器同时接入明确命名的两个 bridge：内部 backend 网络和非内部 frontend 网络。数据库持久卷、主机磁盘/内存和服务监管由操作者配置。工具不配置共享 daemon，不接管既有数据库，不自动删除数据库、卷或备份。

在空的专用部署环境中，可按以下命令准备数据库。先把随机 owner 密码放入私有环境变量 `PRAXIMESH_PG_PASSWORD`，与后续配置中的 `owner_password` 一致。不要把真实密码写入命令或版本库。示例的内存/PID 预算需在目标负载下复验，镜像 digest 固定为当前已测版本。

```sh
docker network create --internal praximesh-backend
docker network create praximesh-frontend
docker volume create --label org.praximesh.instance=learn praximesh-postgres-data
POSTGRES_PASSWORD="$PRAXIMESH_PG_PASSWORD" docker run --detach \
    --name praximesh-postgres --restart=unless-stopped \
    --network praximesh-frontend --publish 127.0.0.1::5432 \
    --memory=1g --pids-limit=128 --env POSTGRES_PASSWORD \
    --mount type=volume,src=praximesh-postgres-data,dst=/var/lib/postgresql/data \
    postgres:17-alpine@sha256:e4cb93687b062cd25a0e8f672d85a7708235009d70d31f8a7698d9370092a9c4
docker network connect praximesh-backend praximesh-postgres
docker exec praximesh-postgres pg_isready --username postgres
```

确认 `pg_isready` 成功后再初始化协调器。保留该持久卷，禁止在升级或故障处理中用 `volume prune` 或删除卷来“重试”。控制器依赖可用 `uv sync --frozen --no-dev` 安装。WASI 运行时位于 worker 镜像，控制器无需执行学习者代码。

复制 [coordinator.json.example](../../deploy/coordinator.json.example) 为私有 `config.json`，权限设为 0600，替换全部凭证。两个应用密钥各至少 50 字符且不同。数据库 owner、Web 和 worker 凭证分开。示例的 `application.registration_open` 为 `false`，此时访客可以阅读，但注册返回 403。私有部署若需要用户自行注册，在首次 `init` 前将它设为 `true`。初始化后不能直接修改该值绕过配置摘要检查。`instance` 为本 PostgreSQL 实例内唯一的短小写标识。首次初始化产生私有站点 UUID，数据库与角色标记绑定该 UUID，另一份状态不能冒领同名实例。应用密钥与数据库凭证不会传入 WASI guest。若首次部署需要可选 AI，在 `init` 前按[AI 辅导指南](ai.md)配置 `application.coaching`。省略即保持关闭。已有实例不能直接修改配置摘要来启用服务。

例子默认只在回环 HTTP 上运行。公网使用明确的 `https://域名[:端口]` 和监听地址，验证 DNS、防火墙、证书及续期。Caddy 可管理公有证书。已有证书可设置绝对路径 `tls_cert`、`tls_key`。私有 CA 验收时另设顶层 `health_ca` 路径。生产不得关闭证书验证。状态目录及其祖先不能使用符号链接。目录 0700、文件 0600。不要把配置、数据库或状态目录提交到仓库。

```sh
# 示例路径；控制器、配置、状态与发布目录互相独立。
.venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
    --state /srv/praximesh/state init
```

<a id="systemd-services"></a>

### 用 systemd 启动代理与定时维护

在长期 Linux 站点，用专用部署账户的用户级 systemd 运行 `serve-proxy`。代理从原状态目录读取维护页或活动路由。首次安装时，在控制器源码根目录将下列模板复制到该账户的 unit 目录。已有同名 unit 的站点先比较现有配置，保留本机的路径和 socket。[代理服务](../../deploy/praximesh-proxy.service.example) · [维护服务](../../deploy/praximesh-maintain.service.example) · [维护定时器](../../deploy/praximesh-maintain.timer.example)

```sh
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$unit_dir"
for name in praximesh-proxy.service praximesh-maintain.service praximesh-maintain.timer
do
    install -m 0644 "deploy/$name.example" "$unit_dir/$name"
done
```

在两个 `.service` 文件中核对控制器、虚拟环境、配置和状态目录。模板假定 rootless Docker 的用户服务名为 `docker.service`，socket 位于 `%t/docker.sock`。使用专用 daemon 的站点将 `After=` 和 `DOCKER_HOST` 改为本站实际值。确认部署账户可以监听配置端口，然后校验文件并启动代理。

```sh
systemd-analyze --user verify "$unit_dir/praximesh-proxy.service" \
    "$unit_dir/praximesh-maintain.service" "$unit_dir/praximesh-maintain.timer"
systemctl --user daemon-reload
systemctl --user enable --now praximesh-proxy.service
systemctl --user show praximesh-proxy.service -p ActiveState -p MainPID -p NRestarts
```

首次 `init` 后按配置的地址访问 `/health/`，代理应返回维护页和 HTTP 503。接下来按[激活发布包](#激活发布包)完成首次 `apply`，再从相同地址核对 HTTP 200 与 CPU 评测状态。临时前台运行代理时，可用同一配置与状态执行 `serve-proxy`，同一站点只运行一个代理实例。Web 和 worker 由 Docker 的 `unless-stopped` 策略管理。

首次发布成功后启用维护定时器。它约每分钟调用一次当前站点的 `deploy.py maintain`。可用下一次触发时间、最近一次实际执行时间和退出码分别检查定时器与维护命令。

```sh
systemctl --user enable --now praximesh-maintain.timer
systemctl --user list-timers --all praximesh-maintain.timer
systemctl --user show praximesh-maintain.service \
    -p ExecMainStartTimestamp -p ExecMainExitTimestamp -p Result -p ExecMainStatus
journalctl --user -u praximesh-maintain.service -n 20 --no-pager
```

在首次实际执行后，`Result=success` 和 `ExecMainStatus=0` 表示该次命令成功退出。若当时正在发布，维护可能因锁被占用而退出，发布结束后再核对下一次执行。

需要开机启动且在部署账户退出登录后继续服务时，该账户可用 `loginctl show-user "$USER" -p Linger` 查看现状。例如部署账户名为 `praximesh`，管理员可按站点策略用 `loginctl enable-linger praximesh` 启用。应在目标主机实际重启后再核对代理、定时器、数据库与评测。[systemd 定时器](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) · [loginctl](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html)

<a id="external-tls-renewal"></a>

### 更新外部签发的 HTTPS 证书

配置了 `proxy.tls_cert` 和 `proxy.tls_key` 的站点，可以在提供服务或显示维护页时更新证书。由 Caddy 自动管理证书的站点沿用其自动续期机制。

1. 在私有目录保存上一份可用的证书链和私钥。在原配置路径安装新文件，PEM 证书链以站点叶证书开头，随后是中间证书。匹配的私钥须能由部署账户读取。两个路径及其上级目录都须使用实际路径。签发工具若使用符号链接，可在续期钩子中将文件复制到私有暂存文件，再分别原子替换两个目标。
2. 两份文件都安装完成后，让部署账户从控制器目录执行下列命令。私有 CA 使用站点原先配置的 `health_ca`。

   ```sh
   .venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
       --state /srv/praximesh/state reload-tls
   ```

3. 命令成功时，输出的 `certificate_sha256` 是新连接实际收到的叶证书指纹，`not_after` 是其到期时间，`proxy_mode` 是当前的 `active` 或 `maintenance`。控制器直接连接配置的监听地址并验证站点主机名。监听所有地址时走同一地址族的回环接口。若公网入口另有负载均衡或 CDN，还应从外部按实际域名核对该入口的证书。

重载前的证书链、主机名、有效期或私钥校验失败时，代理继续提供已装载的证书。修正磁盘文件后重试，确保代理下次启动也能读取有效的一对文件。若重载响应丢失或文件在操作期间又被替换，重新核对两份文件并再次执行命令。若提示持久路由与运行路由不同，先按原站的[中断恢复流程](#中断失败与恢复)处理。续期检查与数据库、评测进程独立。[验收入口](#full-deployment-validation) · [设计决策](../adr/110-manual-tls-reload.md)

## 激活发布包

```sh
# RELEASE_SHA256 必须来自可信构建记录。
.venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
    --state /srv/praximesh/state apply \
    --release /srv/praximesh/releases/candidate --sha256 "$RELEASE_SHA256" \
    --initial-content
```

`--initial-content` 仅限首次安装，明确导入初始内容。升级时去掉该选项，工具拒绝覆盖运行中的内容。升级会暂停新评测并排空，再显示全站维护页、停止旧进程并冻结旧数据库。它将完整备份恢复到新的所属数据库，逐表比较真实行、列定义和序列状态，之后才迁移。当前验证上限为 10 GiB 表数据，不支持额外 schema、无主键表、视图或 large objects。超出时关闭发布，需独立设计扩展与复验。

候选 Web/worker 来自同一固定发布包。worker 每次启动均重新执行隔离探针。协调器要求本候选 worker 在本次容器启动之后发布匹配指纹的心跳。候选验证实际运行一份正确和一份错误程序，核对执行主机、制品、策略和结果，清理自己的测试数据，再恢复入口与切换代理。

<a id="gpu-release"></a>

### 为原站点接入 GPU

公共 `apply/recover` 已接通 GPU 生命周期。已实测的安装顺序是先按本页部署 CPU/WASI 站点，再接入明确授权、持续独占的单卡。GPU 需要私有 rootless Docker、固定驱动/管理制品和[同源四镜像包](releases.md#gpu-release)。先按[原节点绑定](container-gpu-worker.md#coordinator-binding)准备并执行 `attach-gpu`，保留原配置、数据库、设备锁和私有状态。

绑定完成后，使用上面的同一条 `apply` 命令指定四镜像发布目录，升级时不加 `--initial-content`。工具按目标包和原 GPU 历史选择完整流程。Web、CPU/GPU worker、原库排空与冻结、候选队列和开放站点统一受控。每次 GPU 启动都重新完成全部检查，最长启动预算为 72 分钟，不能用旧就绪记录跳过。准备目标库和完整环境失败时不会开放 GPU 提交。

恢复始终使用原配置、原状态的 `recover`。开放站点后的用户写入保留在已开放库。需要切回 CPU 时，对同一站点 `apply` 适合原镜像存储的已核验 CPU 包，协调器先停止原 GPU worker 并安全退出配置，仍保留节点与历史。不能删除 GPU 记录或改走旧 CPU 内部函数绕过恢复。

GPU worker 就绪与题库发布是两件事。新版本的初始目录包含经过硬件验收的向量加法和矩阵乘法。已有站点保留原目录，维护者可另外审核并发布自己的完整包。[CUDA 内容检查](gpu.md#cuda-content)。临时站点的两题 API、升级、中断及公共命令范围见[实测记录](../acceptance-gpu-site.md#public-command-success)。

这是维护窗口部署：完整备份、验证、迁移和新探针期间站点返回 503。需预留候选库、备份及镜像的磁盘空间。发布进程不允许后台维护命令绕过它。定时维护必须使用同一配置/状态的 `deploy.py maintain`，它与发布共享文件锁和 PostgreSQL 会话锁。忙时维护可失败并在下个周期重试。

## 中断、失败与恢复

<a id="deployment-status"></a>

先查看原站点的部署记录。

```sh
.venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
    --state /srv/praximesh/state status
```

即使数据库暂时离线，也能用 `status` 查询。命令只读取原状态目录中的 `deployment.lock` 和 `deployment.json`，不会新建文件。它可以和其他查询同时运行。发布或维护正在持锁时，等操作结束后再试。

| 查询结果 | 维护者接下来可以做什么 |
| --- | --- |
| `initialized`，实例名正确，当前代为空 | 站点已经完成 `init`，还没有发布应用。核对维护页，再按首次安装步骤发布。 |
| `active` 或 `rolled_back` | 核对当前代和发布摘要。从站点地址检查 `/health/` 和真实提交，确认服务已经恢复。 |
| 发布进程已退出，记录仍处于切换或恢复阶段 | 保留原配置和日志。查明中断原因，使用下面的 `recover` 继续原操作。 |
| 命令失败且没有状态输出 | 先查是否有操作正在持锁，再核对原目录、挂载、文件权限和配置。已有站点不要用 `init`、另建锁或编辑记录来消除错误。 |

需要恢复时，在同一台主机上使用原配置和目录。

```sh
.venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
    --state /srv/praximesh/state recover
```

恢复命令沿用 `deployment.json` 中的操作令牌、制品和切换决定。配置摘要改变时会停止。更换凭证、迁移主机或找回丢失的记录后，先核对部署身份和数据库归属。

排空超时保留已接收任务和关闭的新入口，原站阅读/草稿仍可用。修复 worker 或等待租约回收后运行 `recover`。候选开放之前的迁移/启动失败，协调器恢复旧库及旧进程并再次验证。首次安装失败维持维护页。已冻结旧库、失败候选库及备份保留供诊断。

在任何候选代理配置可能持久保存之前，journal 先写入 `exposure_target`。此后即使代理请求超时、进程被杀或完成记录没有落盘，都按候选可能已接收用户写入处理：`recover` 仅保留当前候选库前向恢复，不能切回旧快照。需要回退应用时也必须另行验证新数据与旧代码的兼容性。备份恢复不是已公开数据库的通用回滚机制。

旧库和备份中仍有个人数据，协调器默认保留这些文件。站点维护者要明确保留期限、账号删除后如何处理旧备份，以及如何在异机恢复。请把备份复制到另一台主机，避免单盘故障同时损坏原库和备份。

## 生产设置与权限

使用 PostgreSQL，数据库连通性与并发需真实测试。数据库 owner 仅供受保护的迁移、备份恢复与部署检查，日常角色只取得必需的表/序列权限。协调器根据本页的私有配置生成服务环境。[app.env.example](../../deploy/app.env.example) 可用于对照生产设置字段。

- `PRAXIMESH_MODE=production` 会要求随机密钥、显式主机和 PostgreSQL。
- `DEBUG` 关闭、HTTPS 重定向、HSTS、Secure/HttpOnly 会话和 CSRF cookie。静态资源从容器内读取。
- 手工配置 TLS 代理时，使用 `deploy/Caddyfile.example` 与其导入的 `deploy/proxy.caddy`，将两者放在同一目录。协调器生成并管理专用 Caddy 配置。只有代理可达后端。代理覆盖 X-Forwarded-Proto 后才能设 `TRUST_TLS_PROXY=1`，并将实际连接后端的代理 IP 加入 `TRUSTED_PROXY_IPS`。缺少可信地址时应用拒绝启动。协议值必须恰为 `http` 或 `https`，逗号列表不能授权 HTTPS。Gunicorn 的 `forwarded_allow_ips` 保持空，由应用执行这项校验。
- 代理无条件重写 X-Real-IP，避免伪造或所有用户共享代理 IP 的额度。不受信来源的转发头始终忽略，额外的 CDN/多级代理需单独设计并验证信任链。IP 白名单不能替代后端网络访问控制。
- 使用新版 `gunicorn.conf.py` 且 `TRUST_TLS_PROXY=1` 时，每次响应结束后 Gunicorn 关闭与代理的 HTTP 连接。浏览器和 Caddy 之间仍可复用 TLS 连接。若网站平时能打开，提交时偶发 502，参阅[排查步骤](operations.md#post-reset)。
- 公共注册默认关。维护者确认运营策略和额度后才设 `REGISTRATION_OPEN=1`。
- `JUDGE_ENABLED=0` 时关闭执行但继续提供内容、账号、草稿。
- Web 镜像不安装 Docker 客户端，不挂载 Docker socket，不需要云基础设施凭证。

当前表/序列权限以 [deploy_database.py](../../scripts/deploy_database.py) 为准。迁移增加表时同时更新控制器，不以全表或 owner 授权规避权限错误。

## CI/CD 接入

完整的仓库选择、runner 注册、固定路径、environment、启用变量、制品传输及排障步骤统一在 [CI 与部署 runner 指南](ci.md)。应用/WASI CI 使用托管 runner。部署工作流默认禁用，启用后默认执行只读 `status`，发布和恢复须明确选择 `apply`/`recover`。

当前代码仓库公开，带站点权限的 runner 必须限制到受信部署工作流。自定义标签不能代替权限隔离。先按上述指南准备运维仓库或有效的组织访问策略，再接入实际目标主机。服务示例使用 [systemd user units](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html)，目标主机的安装与服务监管仍需验收。

## 首次升级

本节仅适用于尚未包含 `0002_admission_and_policy` 的旧实例。已包含该迁移的站点直接使用前述 `apply` 流程。

迁移 `0002_admission_and_policy` 增加暂停 token 和任务的评测指纹。旧 Web/worker 不理解它，不能直接依靠新命令协调旧进程：首次升级先停止旧 Web 入口，等待旧 worker 完成队列，停止旧 worker，备份并迁移，再启动新版本。不能同时保留旧 worker。历史完成记录不改。没有指纹的遗留待处理任务不会被新 worker 猜测重跑，按已有超时规则记为平台故障。

应用和 worker 使用同一发布包，并保持部署中的文件不可变。新任务的指纹结合 backend、解释器摘要与策略代码。worker 只领取与自身启动指纹匹配的任务。解释器不变而策略变化仍产生新指纹，必须重新探测和启动 worker。

## 后续暂停与排空

通过维护通道使用当前发布包的管理命令及数据库维护凭证。不要给 Web 页面增加维护权限，不要把 owner 凭证传入判题 guest。为一次操作产生 UUID，并在私有部署记录中保存它供重试：

```sh
export PRAXIMESH_DEPLOYMENT_TOKEN="$(python3 -c 'import uuid; print(uuid.uuid4())')"
.venv/bin/python manage.py judge_admission status
.venv/bin/python manage.py judge_admission drain \
    --token "$PRAXIMESH_DEPLOYMENT_TOKEN" --timeout 180
```

`drain` 先原子暂停新 Run/Submit，再等待所有 queued/running 任务结束。用户仍可阅读、登录、保存草稿并查看原任务结果。返回 JSON 包含暂停所有权、等待/运行数量及当前策略 worker 是否健康，不包含代码、题目测试、密码或数据库 URL。只需要关闭入口时使用 `pause`，它不等待任务结束。

同一 token 可重试，其他 token 不能夺取或解除暂停。超时、Ctrl-C 或维护进程退出后仍暂停。命令不取消任务、不伪造结果，不自动强杀 worker。先检查 worker、租约和 `incompatible_pending`，保持正常的 `maintain` 计划任务。没有健康 worker 时，排空可能超时。不能以删任务或手改结果让检查通过。

确认排空后，协调器才停止旧 worker 并处理兼容性、备份、迁移和候选验证。独立使用此命令时，不能把排空成功等同于发布成功。

## 恢复入口

管理命令或所属容器的创建、启动、停止、移除失败时，协调器在私有状态目录保存 `control-failure-<UUID>.json`，文件为 0600。其中记录命令类别、退出码和脱敏后的 stdout/stderr 尾部，每路最多 64 KiB、整个文件最多 1 MiB。常规错误只给文件名定位。恢复失败也会在原部署日志记录失败阶段与诊断文件名，保留当前数据库和恢复阶段。日志不记录命令行或环境，已知配置凭证会被替换，但它仍是仅供部署维护者读取的内部诊断，不应作为公开 CI artifact 上传。诊断无法落盘时，原有控制容器清理和恢复流程仍会执行。

已确认的 RootlessKit 端口冲突见 [G43](../acceptance-g43.md)：同容器重试可能显示 running，但没有发布端口且 HTTP 不可用。当前 `recover` 在维护、排空和停止后重建无状态 Web，沿用原代镜像、配置与数据库，重新分配内部回环端口。先记录原身份和意图，再移除/创建，保存新 ID 后才启动。未知容器、持久挂载或运行契约变化会拒绝自动处理。诊断须同时核对实际 `NetworkSettings.Ports` 和 HTTP，不能按容器运行状态判定恢复成功。组件验证见 [G44](../acceptance-g44.md)，六项 Docker/HTTP 专项见 [G58](../acceptance-g58.md)。[G59](../acceptance-g59.md) 已通过当前 CPU 制品的实际应用、数据库、HTTPS/WASI 与 worker 恢复矩阵。

候选或恢复后的版本完成实际隔离探针、健康检查和功能验证后，用原 token 恢复：

```sh
.venv/bin/python manage.py judge_admission resume \
    --token "$PRAXIMESH_DEPLOYMENT_TOKEN"
.venv/bin/python manage.py judge_admission status
```

恢复会拒绝错误 token、关闭的评测配置、失联或其他策略的 worker，以及尚存的其他策略任务。暂停本身不会让 worker 停止。不要把它当成宿主执行隔离或数据库整体只读模式。

## 复验

<a id="web-recovery-check"></a>

### Web 端口恢复专项检查

在有本地固定 CPU Web 镜像的独立验收环境执行。`PRAXIMESH_WEB_IMAGE` 使用已经核验的发布包清单中的不可变 ID，也可取自本账号已有的 Compose Web 镜像。例如，将容器名替换为自己的项目 Web：

```sh
PRAXIMESH_WEB_IMAGE=$(docker inspect --format '{{.Image}}' praximesh-web-1)
```

此查询只读取镜像身份。探针要求镜像用户为 `65532:65532`，且没有入口脚本或声明的卷。从该镜像创建从未启动的临时容器来派生固定命令，不对现有服务执行 commit、重启或重建。

```sh
.venv/bin/python scripts/deploy_web_acceptance.py \
    --image "$PRAXIMESH_WEB_IMAGE" \
    --output test-results/web-recovery
```

输出目录须尚不存在。脚本仅在本地派生固定 CPU HTTP 命令，使用自有临时容器、网络和占端口 socket，检查端口冲突、四处 SIGKILL 后继续及同名替换拒绝。结束时按原身份清理自有资源，通过 `--no-prune` 保留基镜像并重新核对。协调器/代理元数据为合成夹具，不使用数据库、学员代码或 GPU。[G58](../acceptance-g58.md) 使用已有 Compose 镜像通过六项检查。此项通过后，仍须运行下文完整发布演练，验证实际 PostgreSQL、HTTPS、WASI、数据保留和 worker 重启。不能用专项检查替代完整恢复验收。

<a id="database-validation"></a>

### 原数据库权限、冻结与复制检查

在独立验收环境执行以下命令。入口自动创建有资源上限的临时 PostgreSQL 容器和卷，使用回环端口。完整 schema 检查在额外的随机代际库运行当前真实迁移，按原 owner/marker 创建和清理角色及数据库。测试容器身份由入口自动提供，不使用已有站点数据库。

当前源码的 PostgreSQL 测试入口为整次 pytest 运行预留 3600 秒。较慢的主机可以用 `PRAXIMESH_TEST_SUITE_TIMEOUT` 指定正整数秒数。整套测试超时后，入口清理本次容器和卷并返回 124。

```sh
.venv/bin/python scripts/postgres_tests.py -q \
    tests/test_deploy_database_postgres.py \
    tests/test_deploy_gpu_config_postgres.py tests/test_deploy_gpu_freeze_postgres.py \
    tests/test_deployment_gpu_check.py tests/test_deployment_gpu_check_postgres.py \
    tests/test_gpu_admission_postgres.py tests/test_gpu_readiness_postgres.py \
    tests/test_gpu_worker_postgres.py
```

范围包括真实 `pg_dump/pg_restore`、行和序列比较、Web/worker 权限、冻结后的连接拒绝、解冻时拒绝额外列权限与转授权限，以及候选队列、暂停、就绪和原任务结算的数据库竞争。GPU 状态和成绩是合成夹具，不查询设备、不运行 CUDA，也不开放 GPU 提交。直接在 SQLite 上运行会跳过 PostgreSQL 专属检查。

当前结果见 [G57](../acceptance-g57.md)。这验证数据库组件，不替代 Web 端口专项、实际应用/worker 组合、HTTPS/WASI 发布矩阵或真实 GPU 升级验收。

从 2026 年 10 月 24 日题目反馈版（开发阶段 F）的数据库结构迁移到当前结构，使用相同的临时容器入口：

```sh
.venv/bin/python scripts/postgres_tests.py -q \
    tests/test_deploy_schema_upgrade_postgres.py
```

它先核对冻结清单中的历史迁移、内容和 Django 版本，用当前仓库中逐字节相同的历史迁移建立空库，再写入合成账号、私有记录及固定题目版本。实际冻结、复制和升级后，比较原字段数据、序列、旧写入方式和角色权限。无需导入旧镜像或访问 GPU。已通过记录见 [G60](../acceptance-g60.md)。此项没有运行旧版应用，不能替代旧应用到当前版本的整站升级演练。

<a id="full-deployment-validation"></a>

### 完整发布与数据库检查

完整演练包含浏览器操作，先在独立验收环境按 [HTTPS 验收准备](validation.md#准备与运行)配置浏览器及系统库。使用自定义 `PLAYWRIGHT_BROWSERS_PATH` 时，安装和运行须使用同一路径。它与服务容器中的依赖无关。

演练把当前控制器和已核验的包链接到临时目录。普通发布、失败迁移和恢复都从[部署 runner 的入口](ci.md#installed-runner)执行。状态查询会对照直接调用控制器的结果和私有记录。报告中的 `installed_runner.commands` 列出操作和阶段，`remote_dispatch: false` 表示工作流输入由测试提供。此过程不会注册 runner 或访问生产配置。

下方完整的 `deploy_acceptance.py` 演练还会在维护页和正常服务时各轮换一次外部证书及私钥。它用临时 CA 验证错配时仍提供旧证书，成功后新连接收到新证书，两次响应分别为 503 和 200。长期站点的签发方、域名和公网入口由维护者在现场复验。

CPU 站点已验证同一发布包的代际替换、迁移失败后的恢复、切换流量前后的中断恢复和 worker 自动重启。2026 年 10 月 24 日题目反馈版（F）的数据库结构通过了迁移检查，原版 Web 与 CPU worker 也已在临时 HTTPS 站点完成整站升级。[CPU 发布恢复](../acceptance-g59.md) · [历史数据库迁移](../acceptance-g60.md) · [题目反馈版整站升级](../acceptance-f-current.md)

独立 GPU 站点已通过协调器的 `apply` 发布和 `recover` 中断恢复验收。部署 runner 的 GitHub 远程派单、长期主机上的证书续期和备份保留仍需到目标环境核对。[GPU 发布与恢复](../acceptance-gpu-site.md#public-command-success) · [后续现场验收](../requirements.md#remaining-gates)

```sh
# PostgreSQL 并发矩阵；使用独立容器和显式数据库卷并自动清理。
.venv/bin/python scripts/postgres_tests.py -q
# 已配置真实 WASI 后，把 sandbox 回归也包含进同一次运行。
RUN_SANDBOX_TESTS=1 .venv/bin/python scripts/postgres_tests.py -q
# 最新发布包的真实排空/恢复随容器浏览器验收一起验证。
.venv/bin/python scripts/release_acceptance.py \
    --release var/releases/candidate --sha256 "$RELEASE_SHA256"
# 完整部署恢复：先构建仅供验收的真实失败迁移制品。
.venv/bin/python scripts/build_failed_migration_release.py \
    --release var/releases/candidate --sha256 "$RELEASE_SHA256" \
    --bundle "$JUDGE_WASI_BUNDLE" --bundle-sha256 "$JUDGE_WASI_SHA256" \
    --output var/releases/migration-failure
# FAILED_RELEASE_SHA256 使用上一命令输出，不得把故障制品部署到实际站点。
.venv/bin/python scripts/deploy_acceptance.py \
    --release var/releases/candidate --manifest-sha256 "$RELEASE_SHA256" \
    --failed-release var/releases/migration-failure \
    --failed-manifest-sha256 "$FAILED_RELEASE_SHA256" \
    --caddy var/tools/caddy-2.11.7
# 只复验首次 HTTPS 核心闭环、失败迁移诊断和旧库恢复时，
# 在上一条命令追加 --migration-only；此模式不运行中断/自动重启矩阵。
# 只重放自动重启期间的恢复检查时，可使用独立模式：
.venv/bin/python scripts/deploy_acceptance.py \
    --release var/releases/candidate --manifest-sha256 "$RELEASE_SHA256" \
    --caddy var/tools/caddy-2.11.7 --worker-restart-only
# 只定位已对外代际的停止/重启恢复及数据保留时：
.venv/bin/python scripts/deploy_acceptance.py \
    --release var/releases/candidate --manifest-sha256 "$RELEASE_SHA256" \
    --caddy var/tools/caddy-2.11.7 --recovery-only \
    --artifacts test-results/recovery-only
```

`--recovery-only` 使用一代独立 CPU 发布，验证真实提交、账号删除、原数据库保留及恢复后的正确提交。不注入进程故障，不验证代际替换或 schema 升级。它不能与其他专项模式混用，也不替代完整中断矩阵。验收失败时，输出目录会保留原日志所指向的有界诊断文件，权限仍为 0600。不要公开上传这些私有文件。

真实场景先提交有界的标准库函数，让 `drain --timeout 0` 确实超时。检查新提交 503、阅读和草稿可用，等待原任务实际 Accepted，拒绝错误 token，再恢复并执行另一份正确提交。测试自己的账号和数据库均清理，不使用注入的评测结果。

## 阶段 A 到 B1 的真实 schema 升级复验

已验证 `learning.0001_initial`、`community.0001_initial` 的新增表迁移、原数据保留、按实际迁移授予 Web 权限及 worker 拒绝访问。它保留旧目录，不自动发布扩充题库。新目录仍按内容审核流程显式导入。具体身份和限制见 [B1 验收](../acceptance-b1.md)。

```sh
python scripts/deploy_acceptance.py \
  --release /path/to/b1-release --manifest-sha256 TRUSTED_B1_DIGEST \
  --upgrade-only \
  --previous-release /path/to/phase-a-release \
  --previous-manifest-sha256 TRUSTED_PHASE_A_DIGEST \
  --caddy /path/to/caddy-2.11.7 \
  --artifacts test-results/deployment-upgrade
```

两个 digest 必须独立确认。上述 A→B1 调用验证该迁移组合，不能用同一版本代替，也不能与失败迁移或 worker-restart-only 模式混用。它在隔离临时实例中创建真实用户/草稿/AC，比较迁移前后的身份、数据和目录，实际检查八张新表的权限，并通过 HTTPS 多账号浏览器核验社区流程。只在全部步骤成功后记录 schema 升级通过。


## B2 到 C 的迁移与内容发布

C 增加 CPU 调用预约、博客类型、组织课程/题库和私有学习规划。B2→C 冻结制品升级已通过，证据与制品身份见 [C 验收](../acceptance-c.md)。C→D 增加挑战表的升级见 [D 验收](../acceptance-d.md)。以下保留 B2→C 的操作与复验入口。

升级前安装与 C 制品匹配、已审查的新控制器及锁定依赖，保留原配置、状态目录和站点 UUID。旧 B2 控制器的表权限白名单不包含 C 新表，不能只更换应用镜像。使用前述 `deploy.py apply` 命令和独立确认的 C 发布摘要，**不加 `--initial-content`**。协调器依次排空、备份/恢复、迁移、按实际 schema 授权并重启匹配的 Web/worker。

本次新增六项迁移：`core.0003_cpu_reservations`、`community.0002_post_blog_kind`、`organizations.0001_initial`、`organizations.0002_publication_lock`、`coaching.0001_initial`、`coaching.0002_slot_lock`。迁移保留旧提交的源码、结果和版本。既有记录成为零单位 `legacy`，不追溯扣额。新 Run/Submit 使用 `cpu-invocations-v1`，默认每账号每 UTC 日 120 单位。函数/ML/科学每个测试预约 1，完整程序预约 2，Agent 每个 episode 预约 6。这是最大调用次数预约，不是实测 CPU 秒或收费。完整资源和消费/释放规则见[专业评测设计](../rfcs/010-specialist-evaluation.md)。

C 新增 17 张表：Web 可写 10 张组织工作流表和 5 张辅导表，只读组织归属表与发布锁表。worker 不获这些新表权限。知识/题目及其他内容表仍沿用只读限制，不能通过全表授权消除权限错误。新 worker 必须在当前实例通过全部 123 项探针后才就绪，不能复用 B2 的 103 项回执。

schema 升级保留原目录，不自动发布 C 新题或改写课程、项目、题目历史版本。只有明确决定以已审查的 C 示例包整体替换本实例的官方目录时，才在独立维护窗口，用配置好**当前代 owner 数据库连接**的可信 C 代码环境执行：

```sh
.venv/bin/python manage.py content_check content/starter.json
.venv/bin/python manage.py content_import --translations content/en.json
```

这一步是显式内容发布，不是迁移的一部分。官方导入会下线其管理范围中缺失的 ID。组织包拥有的内容由归属锁保护，不受官方全量撤回影响，仍通过独立审核及 `org_package_publish` / `org_package_withdraw` 管理。自有官方目录应发布其经过审核的完整包，不要直接用示例目录覆盖。细节见[内容指南](../content.md)和[组织题库指南](../rfcs/009-organizations-and-packages.md)。

在可销毁环境中复验旧 B2→新 C，使用两个独立可信的发布摘要：

```sh
.venv/bin/python scripts/deploy_acceptance.py \
  --release /path/to/c-release --manifest-sha256 TRUSTED_C_DIGEST \
  --upgrade-only \
  --previous-release /path/to/b2-release \
  --previous-manifest-sha256 TRUSTED_B2_DIGEST \
  --caddy /path/to/caddy-2.11.7 \
  --artifacts test-results/deployment-c-upgrade
```

该演练先核对 schema 迁移、旧用户数据、旧目录和权限保留，再单独显式发布已审查 C 内容并验证新提交的真实额度预约。不能将同一发布包用于前后两代，也不能与失败迁移或 worker 重启模式混用。只有实际回执成功才算完成本次验收。

<a id="e-到-f-的版本题目反馈升级"></a>

## 从类与 API 练习版升级到题目反馈版

开发计划把类与 API 练习版编号为 E，把 2026 年 10 月 24 日交付的题目反馈版编号为 F。E → F 表示用这两个版本各自的 Web 和 CPU 判题镜像，在临时站点实测升级。新增迁移 `community.0003_problem_feedback` 将错误报告和修订建议绑定到具体题目版本。验收核对了备份恢复、原有数据、题库目录与权限，并通过 HTTPS 提交反馈和运行真实评测。[题目反馈版交付记录](../acceptance-f.md)

在可销毁环境中复验，使用各自独立确认的摘要：

```sh
.venv/bin/python scripts/deploy_acceptance.py \
  --release /path/to/f-release --manifest-sha256 TRUSTED_F_DIGEST \
  --upgrade-only \
  --previous-release /path/to/e-release \
  --previous-manifest-sha256 TRUSTED_E_DIGEST \
  --caddy /path/to/caddy-2.11.7 \
  --artifacts test-results/deployment-f-upgrade
```

实际站点使用前述 `deploy.py apply`，保留配置、状态目录与站点 UUID，并安装与 F 匹配的控制器。不加 `--initial-content`。此次演练不能替代目标主机的容量、公有证书或监管验收。

<a id="f-current-upgrade"></a>
<a id="f-到当前-cpu-版本的整站升级复验"></a>

## 从 2026 年 10 月题目反馈版升级到当前 CPU 版

使用包含 `scripts/deploy_current_acceptance.py` 和冻结 F 迁移清单的当前控制器。前代须匹配 F 的 17 项项目迁移。目标保留原文件，增加 `core.0004_gpu_resources`、`core.0005_gpu_admission_environment` 和 `showcase.0002_shared_metric_scope`。支持 NumPy 的版本还包含 `core.0006_workerhealth_numpy_ready`。控制器逐文件核对这两种已验收组合的摘要。两份制品均须为 CPU 包，经典存储使用格式 1，containerd 存储使用格式 3。Web 和 worker 的镜像配置都须变化。

```sh
.venv/bin/python scripts/deploy_acceptance.py \
  --release /path/to/current-cpu-release --manifest-sha256 TRUSTED_CURRENT_DIGEST \
  --upgrade-only \
  --previous-release /path/to/f-release \
  --previous-manifest-sha256 TRUSTED_F_DIGEST \
  --caddy /path/to/caddy-2.11.7 \
  --artifacts test-results/f-current-upgrade
```

该命令会导入两份已核验的镜像归档，并在临时 PostgreSQL、私有网络和回环 HTTPS 中运行原 F 与新站点。只在新建测试库初始导入目录。升级保留账号、草稿、正式 CPU 结果与预约、版本反馈、课程/计划、令牌、分享和目录。新增分享字段必须为原有 `sequential-v1` 范围，新增 GPU 表必须为空且 Web 只能读取。原会话、令牌重放、新提交、浏览器和账号删除均须实际通过。不执行 GPU。

为每次新尝试选择独立证据目录，并先确认上一次进程已终止。清单/组件验证和上面的历史 schema 重建均不等于此整站验收完成。2026-11-15 获维护者明确授权后，固定旧 F 与当前 CPU 目标包已通过此入口的真实升级，数据、权限和清理范围见[整站验收记录](../acceptance-f-current.md)。GPU 发布、目标站点等其余范围见[需求追踪](../requirements.md)。
