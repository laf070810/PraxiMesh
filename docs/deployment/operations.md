# 监控、排障、备份与恢复

站点已经运行时，先按下面的现象定位问题。首次安装请查看[部署方案对照](README.md)、[SQLite Compose](compose.md)、[PostgreSQL Compose](compose-postgres.md)或[发布协调器](production.md)。

## 常见问题先查这里

| 现象 | 检查与处理 |
| --- | --- |
| 在服务器上能打开网页，从局域网 IP 访问却超时 | 确认站点监听了局域网地址。在访问端用 `curl --noproxy 192.168.1.20 http://192.168.1.20:8010/health/` 测试，换成实际 IP 和端口。若直连成功而浏览器超时，把该 IP 加入浏览器的代理例外。终端启动的客户端也可把它追加到 `NO_PROXY` 和 `no_proxy`。 |
| 页面正常，运行或提交按钮不可用 | PostgreSQL Compose 先查[站点状态](#compose-status)。如果只有某一道题不能提交，再查[题目评测状态](#problem-readiness)。 |
| 退出 SSH 后站点偶尔失联 | 用[延时状态查询](#after-logout)一起查看登录会话、Linger 和评测状态。 |
| Rootless Docker 的 CPU 配额显示 `false` | 先对照[部署账号和实际 Docker 服务的控制器](#rootless-cpu)，再用断网容器验证限额。 |
| Compose 跑了一天左右，CPU 评测短暂停止 | 看上次自检通过的时间和 `worker` 日志，确认是否正在[重新检查 WASI 环境](#cpu-recheck)。 |
| 发现评测安全问题，需要立即停止接收新提交 | 暂停本站新评测，核对已有任务并停用受影响的评测器。[按部署方式操作](#incident-admission) |
| 换卡回退后，原网页已恢复，CPU 自检通过，但评测还暂停 | 如果原 GPU 进程在停站前就已经退出，按[回退时补启原进程](compose-postgres.md#resume-source-gpu)核对。 |
| PostgreSQL Compose 已开放，GPU worker 退出，GPU 没有排队、运行中的任务或预约 | 按[在线恢复](compose-postgres.md#idle-worker-restart)等待原卡空闲。用 `--wait-ready` 等到站点能接单，或在启动后自行检查 `/health/`。 |
| Slurm 显示空闲，站点却一直在等显卡 | [检查各张卡上的进程](#gpu-occupancy)，确认站点当前用的是哪一张。 |
| Docker 重启后 CPU 恢复了，GPU 命令却要求原 socket | 核对[备份来源](compose-postgres.md#backup-source)并保留最新数据。可以[在独立引擎重建站点](compose-postgres.md#site-from-backup)，重新选择空闲卡。保留旧安装和挂载记录。 |
| 主机重启后网页正常，NFS 上的安装记录却无法通过备份检查 | 核对原共享和锁文件。根据登记时是否指定 NFS 挂载点，选择[重新挂载后的备份步骤](compose-postgres.md#nfs-backup)。 |
| CUDA 提交已结束，GPU worker 退出，设备仍有预约 | 核对原容器和物理卡，按[保留设备预约时的恢复步骤](compose-postgres.md#reserved-gpu-recovery)处理。 |
| 提示额度或排队已满 | 默认每用户最多 2 个待处理任务，每 UTC 日 120 个 CPU 调用预约单位。这不是实际 CPU 秒。等待已有任务完成或额度恢复，不删除任务来绕过限制 |
| 模型不可用，评测正常 | Compose 本地模型检查 tutor 健康状态。已有服务检查 HTTPS、凭证和模型配置。模型故障不会改变正式成绩 |
| 容器重建后好像是新站点 | 先核对 Compose 项目名、原卷名和数据库路径。换目录/项目名可能创建另一组卷。不要删除旧卷或重新导入内容来修复 |
| 健康页返回 200，但登录或练习页返回 500，worker 重启时报模块缺失 | 检查实际页面及其静态资源，保全数据卷和原签名配置，按[镜像文件恢复步骤](compose.md#sqlite-image-recovery)在独立副本验证后处理原站。 |
| 从其他电脑无法访问 | 核对监听地址、实际宿主端口、允许的 Host 及网络路由。Compose 默认 HTTP 8000，协调器按配置的域名/HTTPS 访问 |
| 浏览正常，提交时偶发 502 | 先在「我的学习」查看是否已收到这次提交，再核对[代理和 Web 的连接](#post-reset)。 |
| 外部证书已续期，站点仍提供旧证书 | 协调器按原配置重载证书并返回实测指纹与到期时间。[证书更新步骤](production.md#external-tls-renewal) |
| 协调器发布中断或维持维护页 | 保留原配置、状态和数据库，读取 `status` 后执行 `recover`。不要手改 journal、切回旧快照或新建同名实例 |

Compose 使用同一组文件查看 `ps`、`logs -f worker` 或 `logs -f tutor`，完整命令见 [Compose 操作](compose.md)。协调器的状态与恢复命令见[生产部署](production.md#中断失败与恢复)。

<a id="rootless-cpu"></a>
## Rootless Docker 读不到 CPU 配额

评测需要 Docker 能限制 CPU、内存、交换空间和进程数。先选对引擎。在部署账号的终端里，默认用户服务通常用下面两个值。若站点使用独立的 Docker，请换成它的用户服务名和安装时传给 `--docker-socket` 的路径。

```sh
DOCKER_UNIT=docker.service
DOCKER_SOCKET="$XDG_RUNTIME_DIR/docker.sock"
uid=$(id -u)
systemctl show "user@${uid}.service" -p DelegateControllers -p DropInPaths
loginctl show-user "$uid" -p Linger
user_group=$(systemctl show "user@${uid}.service" -p ControlGroup --value)
docker_group=$(systemctl --user show "$DOCKER_UNIT" -p ControlGroup --value)
test -n "$user_group" && test -n "$docker_group" &&
  cat "/sys/fs/cgroup$user_group/cgroup.controllers" \
      "/sys/fs/cgroup$user_group/cgroup.subtree_control" \
      "/sys/fs/cgroup$docker_group/cgroup.controllers"
docker --host "unix://$DOCKER_SOCKET" info --format \
  '{{.CgroupDriver}} {{.CgroupVersion}} {{.MemoryLimit}} {{.SwapLimit}} {{.PidsLimit}} {{.CPUCfsQuota}}'
```

最后一行预期为 `systemd 2 true true true true`。Docker 命令模板写 `.CPUCfsQuota`，Engine API 的 JSON 字段写 `CpuCfsQuota`。若提示找不到字段，先检查大小写。

### 找到缺少 CPU 控制器的那一层

上面三行 `cat` 输出依次对应用户管理器能用的控制器、它向下开放的控制器和 Docker 服务实际能用的控制器。按顺序查找第一个缺少 `cpu` 的位置。

**第一行缺少 `cpu`。** 先检查宿主的 `/sys/fs/cgroup/cgroup.controllers` 和上级 slice。如果主机支持 CPU 控制，请管理员用部署账号的数字 UID 编辑相应服务。下面的 `uid` 沿用前面查到的值。保留其他配置，编辑完成后执行 `sudo systemctl daemon-reload`。

```sh
sudo systemctl edit "user@${uid}.service"
```

```ini
[Service]
Delegate=cpu cpuset io memory pids
```

只给部署账号配置时用带 UID 的服务名。确实要全机统一设置时，可改 `user@.service` 模板。Linger 让用户管理器在退出登录后继续运行，CPU 委派仍需单独检查。[Docker 的资源限制说明](https://docs.docker.com/engine/security/rootless/tips/#limiting-resources)

**第一行有 `cpu`，下面还缺。** 在部署账号下运行 `systemctl --user daemon-reload`，复查三行输出。用户管理器早于委派配置启动时，维护窗口内可运行 [`systemctl --user daemon-reexec`](https://man7.org/linux/man-pages/man1/systemctl.1.html) 让它保存状态并重新执行。若只有 Docker 服务缺少控制器，再检查该服务的 `Delegate=`。

**三行都有 `cpu`，Docker 仍显示 `false`。** 用 `docker --host "unix://$DOCKER_SOCKET" ps --all` 确认引擎上的全部容器。刚安装的空引擎可以用 `systemctl --user restart "$DOCKER_UNIT"` 再检查。已有站点应先安排维护和[验证备份](compose-postgres.md#scheduled-backups)。重启会影响这套引擎上的其他容器，生成的新 socket 还可能让旧的 GPU 配置[无法通过身份核对](compose-postgres.md#site-from-backup)。

### 用断网容器检查半核限制

在选定引擎上使用[备份工具](compose-postgres.md#backup-tools)所用的固定镜像。命令在容器内忙等 5 秒，退出后自动删除测试容器。空镜像存储需要先下载镜像。

```sh
PG_IMAGE=postgres:17-alpine@sha256:e4cb93687b062cd25a0e8f672d85a7708235009d70d31f8a7698d9370092a9c4
docker --host "unix://$DOCKER_SOCKET" run --rm --network none --read-only \
  --user postgres --cap-drop ALL --security-opt no-new-privileges \
  --cpus 0.5 --memory 64m --memory-swap 64m --pids-limit 16 \
  --entrypoint sh "$PG_IMAGE" -ec '
    cd /sys/fs/cgroup
    cat cpu.max memory.max memory.swap.max pids.max
    for i in 1 2; do
      cut -d " " -f 1 /proc/uptime
      grep -E "^(usage_usec|nr_throttled) " cpu.stat
      if [ "$i" = 1 ]; then timeout 5 sh -c "while :; do :; done" 2>/dev/null || test "$?" = 143; fi
    done'
```

前四行应依次给出半核配额（常见值为 `50000 100000`）、`67108864`、`0` 和 `16`。后两组数值分别是主机运行秒数、容器累计 CPU 微秒数和限流次数。空闲主机上相隔约 5 秒，CPU 用量应增加约 250 万微秒，限流次数也应增加。忙碌主机上的进程可能拿不到全部配额。站点是否可以接收提交，仍由[启动检查和健康接口](#compose-status)确认。

<a id="post-reset"></a>

## 提交时返回 502，服务器收到代码了吗

光看 502 无法判断。如果编辑器提示「还没收到确认」，保留原页面和原代码，[再次点击同一个按钮](../editor.md#submission-retry)就能找回已收到的任务。旧版网页或已经刷新过的页面请先打开「我的学习」或「我的本题提交」，按时间和代码核对任务。已有任务时从原记录查看结果。用[命令行提交](../local-practice.md#正式提交与查询)的用户可以对相同内容沿用原来的 `--request-key`。

如果短暂停顿后提交时偶尔出现 502，查看 Caddy 的错误日志。遇到 `connection reset by peer` 时，先确认该地址指向本站的 Gunicorn，再对照同一时刻的 Web 访问日志，检查有没有进程退出、超时或重启。日志里可能包含账号和请求头，排障时只摘录时间、方法、状态码和错误类别。

新版应用在 `TRUST_TLS_PROXY=1` 时关闭 Gunicorn 的空闲连接复用。已有固定镜像需要升级应用才会生效。若使用自己的启动命令，检查是否加载了 `gunicorn.conf.py`，以及是否通过 `--keep-alive` 覆盖了设置。直接提供 HTTP 的 Compose 站点维持原设置。不要为此打开代理信任，也不要让代理自动重发提交。[连接复验](../acceptance-hosted-ci.md#proxy-keepalive)

## 如何读懂维护命令的输出

- **评测进程（worker）**从队列取任务。Web 能打开时，评测进程可能还在启动。心跳表示进程最近一次向站点报到的时间，启动检查还要确认这次使用的程序和环境符合要求。
- **暂停接单**会阻止新的运行和提交。**排空**还要等已接收的任务结束。GPU 任务即使已有结果，设备清理完成前仍可能保留预约。
- **预约**指为任务预留的资源。CPU 按调用次数，GPU 按整卡秒数计。任务的运行耗时另看成绩页。处理异常时请保留原任务、设备锁和预约。
- **候选版本**是准备接替旧站的版本。升级工具先在副本上迁移和验证。新站一旦可能接收用户写入，恢复就要保留新库，以免丢失提交或恢复已经删除的账号。

## 监控与故障处置

<a id="compose-status"></a>

### PostgreSQL Compose 的评测进程启动到哪一步了

在站点主机上运行下面的命令，`SITE` 使用首次安装时的目录，即使升级过也沿用原路径。

```sh
SITE="$HOME/praximesh-site"
.venv/bin/python scripts/compose_status.py --state "$SITE"
```

命令输出一份 JSON。排查时按下面的顺序看。

| 字段 | 怎样判断 |
| --- | --- |
| `web.evaluation` 和 `web.gpu_evaluation` | 分别表示 Web 能否接受 CPU 和 GPU 评测。CPU 已经是 `available` 时，可以先做 CPU 题。 |
| `services.worker` 和 `services.gpu-worker` | 看进程是否在运行。没有启用 GPU 时，没有 `gpu-worker` 这一项。进程已退出时查看 `exit_code` 和最近的日志。 |
| `checks_logged` | 本次启动以来，最近 512 行日志里能找到的自检通过条数。GPU 开始新一轮自检时从零计数。CPU 空闲复查另行显示。日志轮换后条数可能减少。 |
| `services.worker.last_recheck` | 最近一条 [CPU 空闲复查记录](#cpu-recheck)。`started` 表示复查开始，`passed` 表示整轮通过。查看 `logged_at` 确认是哪一天的记录。 |
| `services.gpu-worker.last_refresh` | 最近一次 [GPU 到期自检](#gpu-refresh)的开始时间 `started_at` 和就绪时间 `ready_at`，均为 UTC。首次启动时这一项为 `null`。 |
| `metrics.paused` | 为 `true` 时，站点已暂停接单。先核对原维护操作。 |
| `metrics.queues` 和 `metrics.gpu_reserved` | 查看各队列中等待和运行的任务数，以及尚未释放的显卡预约。任务结束后可能还在清理设备。 |
| `release_sha256` | 当前站点的发布清单摘要。可在[发布包记录](../acceptance-compose-postgres.md#current-package)查找对应版本。 |

命令只读，退出码 0 表示查到了这次运行的状态。是否能提交要看 `web`，具体题目还取决于运行环境。无法读取健康接口、队列或日志时，对应字段为 `null`。各项数据来自先后几次读取，评测过程中数值会变化。

站点正在启动或维护时，安装锁可能被占用，稍后重试即可。若持续无法核验，确认原 Docker 服务和安装目录，查看是否有待恢复的维护操作。早期使用代理构建辅导镜像的站点还需[核对容器记录的配置来源](compose-postgres.md#proxy-source)。

如果状态命令或维护命令报告 Docker 身份变化，先保留安装目录、卷和服务。两种提示对应不同的排查步骤。

| 提示 | 先查什么 |
| --- | --- |
| `Docker engine changed` | 当前 socket 连接的引擎 ID 和安装时不同。检查用户级服务是否启动了原来的 daemon，数据目录是否挂载到原位置。 |
| `Docker socket changed` | 引擎 ID 一致，但 socket 所在设备或文件编号变了。重启后可能出现这种情况。先从原地址查 `/health/`。有[事先登记的备份来源](compose-postgres.md#backup-source)时，核对最新密文并[在独立引擎恢复](compose-postgres.md#site-from-backup)。 |

这两种情况都返回退出码 1，标准输出为空。网站、CPU 评测和定时备份可能仍在运行。不要把新的 socket 编号填回安装记录。备份来源只用于备份，不能用它接管 GPU 评测进程。[重启后的实测](../acceptance-compose-postgres.md#reboot-socket)

<a id="after-logout"></a>

### 退出 SSH 后还能交题吗？

重新登录可能启动用户级服务。想知道离开后站点是否仍在接单，可以让 systemd 在十分钟后替你查一次。用部署账号进入装有当前启动工具的仓库，设置原安装目录 `SITE`。先运行一次 `.venv/bin/python scripts/compose_status.py --state "$SITE" --user-sessions`，确认工具能读到原站。

```sh
mkdir -p var
check_dir=$(mktemp -d "$PWD/var/after-logout.XXXXXXXX") || exit 1
systemd-run --user --collect --on-active=10min --timer-property=AccuracySec=1s \
  --working-directory="$PWD" --property=UMask=0077 \
  --property="StandardOutput=file:$check_dir/status.json" \
  --property="StandardError=file:$check_dir/error.log" \
  "$PWD/.venv/bin/python" -IB "$PWD/scripts/compose_status.py" \
  --state "$SITE" --user-sessions
printf '%s\n' "$check_dir"
```

记下输出目录和计时器名称。正常退出自己的会话，等检查结束后再登录，打开 `status.json`。脚本会在读取服务状态之前和之后分别查询一次当前账号的登录情况。

- `user_sessions.before` 和 `after` 分别给出 UTC 时间、Linger 设置和已登记的会话数。正在关闭的会话也会计入。
- `empty_both_times` 为 `true` 时，两次查询都没有登记的会话。再看 `web.evaluation` 和启用了 CUDA 时的 `web.gpu_evaluation` 是否为 `available`。这次结果只能说明观察时的状态。
- `false` 表示至少一次还有会话。任一次无法查询时返回 `null`，原有的服务状态仍可单独查看。
- 没有生成报告时，检查 `error.log`、用户计时器日志和 `loginctl show-user "$USER" -p Linger`。用户管理器随最后一次注销而停止时，计时器自身也可能无法运行。

只查看站点时不用加这个选项。它不改变登录、接单或服务配置。[一次延时查询的结果](../acceptance-compose-postgres.md#session-observation)

<a id="gpu-refresh"></a>

### GPU 评测运行一天后为什么又在自检

GPU 自检记录有效期为 24 小时。剩余时间不超过 3 分钟时，评测进程会在领取下一个任务前重新自检。容器可以一直处于 `running`，这段时间 CUDA 评测会暂停。CPU 评测可独立运行。[一次单卡实测](../acceptance-compose-postgres.md#overnight-recheck)中，重新自检用了 12 分 25 秒，具体耗时取决于硬件与负载。

如果 `last_refresh` 有开始时间，`ready_at` 仍为 `null`，说明还没看到这一轮的就绪记录。间隔一两分钟再查一次，观察 `checks_logged` 是否增加。看到就绪时间后，查 `web.gpu_evaluation` 确认能否提交。若进程已退出，先[检查显卡占用](#gpu-occupancy)。

首次启动也会写入就绪记录。只有读到本轮的开始记录，命令才会显示刷新时间。日志轮换、进程重启或记录顺序无法确定时，`last_refresh` 可能为 `null`。

<a id="gpu-occupancy"></a>

### 共享主机上哪张卡正在使用

在上面的命令后加 `--gpu-occupancy`。使用 Slurm 的主机还可以加 `--slurm`。

```sh
.venv/bin/python scripts/compose_status.py --state "$SITE" --gpu-occupancy --slurm
```

看返回的 `gpu_occupancy`。只装了 CPU 评测的站点会返回 `configured: false` 和空列表，跳过设备和调度器查询。

| 字段 | 怎样判断 |
| --- | --- |
| `devices` | 每张卡一行。`index` 是本机当前序号，`selected: true` 标出站点现在用的卡。换过卡时，以这次查询为准。 |
| `occupied` | `true` 表示读到进程，可能来自本站、其他作业或图形程序。`false` 表示这次没有看到进程。 |
| `slurm_idle` | 只在加了 `--slurm` 的 GPU 站点显示。`true` 表示 Slurm 在整个节点上都没有作业和 GPU 分配。调度器之外启动的程序仍可能占用显卡。 |

读不到进程表或调度器状态时，对应字段为 `null`。如果无法核对设备序号或找不到本站的卡，整个 `devices` 为 `null`。查询期间遇到换卡、升级或容器重启，请在操作结束后重查。

查询不会预留显卡。若原卡有进程，保留正在运行的作业。可以[等原卡空闲再恢复](compose-postgres.md#idle-worker-restart)，也可以在确认另一张卡可供本站独占后[安排换卡](compose-postgres.md#switch-gpu)。判断学员能否提交 CUDA 题，仍看 `web.gpu_evaluation`。

<a id="problem-readiness"></a>

### 网站能打开，哪些题现在能交

数据库可访问时，`GET /health/` 返回 HTTP 200。响应里的 `evaluation` 表示通用 CPU 判题是否可接收任务，`gpu_evaluation` 表示 GPU 判题的可用性。要确认某一道题，`757dd04` 及后继版本还提供以下只读查询。将地址换成所运行站点的地址。

```sh
SITE_URL=http://127.0.0.1:8000
curl -fsS "$SITE_URL/health/"
curl -fsS "$SITE_URL/problems/numpy-scaled-dot-product-attention/readiness/"
curl -fsS "$SITE_URL/problems/cuda-vector-add/readiness/"
```

题目响应含当前 `version_id`、布尔值 `available` 和说明 `message`。例如 CPU 可以处理基础题时，NumPy 题仍需要具备数值运行库的 worker。已发布题目在评测暂停时返回 `available: false`，已下线的题返回 HTTP 404。查询无需登录，也不会创建提交或占用额度。做题页上的「重新检查评测状态」使用同一入口。[编辑器使用说明](../editor.md)

<a id="check-readiness"></a>

### 在监控中检查接单状态

例如，给 NumPy 课程开课前，想确认普通 CPU 和注意力练习都能评测，可以在能直接访问站点的机器上运行下面的命令。使用项目支持的 Python 版本和仓库里的脚本即可，无需安装 Django 或 Docker。

```sh
python3 scripts/check_readiness.py --server http://127.0.0.1:8000 \
  --require-cpu --problem numpy-scaled-dot-product-attention
```

需要单独监控 CUDA 时，换成单卡站点地址。两类检查分开运行，便于在显卡被占用时继续安排 CPU 练习。

```sh
python3 scripts/check_readiness.py --server http://127.0.0.1:8010 \
  --require-gpu --problem cuda-vector-add --problem cuda-matrix-product
```

`--server` 只填协议、主机和可选端口。命令直接访问该地址，不经过环境代理或登录跳转。至少指定一项要求。只关心某一道题时只用 `--problem`，后面填题目网址里 `/problems/` 后的 ID。

| 退出码 | 含义 |
| --- | --- |
| 0 | 这次查询中，指定的要求全部满足。未指定的评测类型可以离线。 |
| 1 | 有要求未满足，或无法核对。查看输出里的 `health` 和 `problems`。 |
| 2 | 参数有误，请检查地址、选项和题目 ID。 |

题目的 `available: false` 表示站点明确答复暂时无法接单。若该题对应的结果是 `null`，先核对题目是否仍在发布、ID 是否正确。若 `health` 为 `null`，这次未能核对健康接口，命令会跳过所有题目。查询按顺序进行，状态可能在两次请求之间变化。学员的个人额度仍以提交时为准。

已有监控系统可以定期执行上面的单次检查。排查持续停用时，用[站点状态命令](#compose-status)查看启动进度、维护状态和队列，再决定是否需要[恢复原 GPU 进程](compose-postgres.md#idle-worker-restart)。[查看一次恢复前后的退出码对照](../acceptance-compose-postgres.md#readiness-monitor)

<a id="readiness-samples"></a>

### 连续检查一堂课或一次维护

如果想知道评测中途有没有暂停，给命令加上 `--samples`。下例先查一次，再每两分钟查一次，共 31 次，约一小时。命令在前台运行，逐行输出 JSON。想边看边保存，可以把输出重定向到一个新文件，在另一个终端用 `tail -f` 查看。

```sh
python3 scripts/check_readiness.py --server http://127.0.0.1:8010 \
  --require-cpu --require-gpu --problem sum-positive \
  --problem numpy-scaled-dot-product-attention \
  --problem cuda-vector-add --problem cuda-matrix-product \
  --samples 31 --interval 120
```

每轮结束后立即输出一行 `sample`。`started_at` 是本轮开始的 UTC 时间，`duration_ms` 是依次查询健康接口和题目用掉的总毫秒数。题目版本见 `problems` 下各题的 `version_id`。`--interval` 是相邻两轮开始时间的最小间隔，默认为 60 秒，可填 1 到 86400 的整数。上一轮用时较长时，等它完成再开始下一轮。

最后一行 `summary` 中，`passed` 是满足全部要求的轮数。`health` 和 `problems` 分别按评测类型和题目列出三项计数。

| 计数 | 如何理解 |
| --- | --- |
| `available` | 查询时站点表示可以接单。 |
| `unavailable` | 站点明确答复暂时不能接单。 |
| `unknown` | 没能确认。健康接口无法核对时，本轮跳过的每道题都计入这一项。 |

只要求 CPU 时，未配置 GPU 不会影响退出码。只要有一轮未满足指定要求或未能核对，即使最后恢复，命令仍返回 1。按 Ctrl+C 可以提前结束，已输出的完整记录会保留，退出码为 130。没有 `summary` 时，先确认观察是否完整。两次采样之间发生的短暂停用可能没有被看到，不能直接把失败次数换算成停机时长。[暂停与恢复实测](../acceptance-compose-postgres.md#readiness-samples)

### 继续排查服务日志和心跳

`gunicorn.conf.py` 的访问日志只记录 HTTP 方法、路径、状态和耗时。worker 记录任务 UUID 和结果类型，不记录源代码、密码、测试或数据库 URL。代理示例不启用访问日志，若运营需要 IP/请求头日志，须先明确脱敏和保留政策。

遇到主机校时、虚拟机恢复或 worker 心跳异常时，分别看 `evaluation` 和 `gpu_evaluation`。CPU 准入要求当前策略的就绪心跳处于过去 30 秒至未来 5 秒之间。超出窗口时仍可阅读题面、保存草稿。校准时钟后，让原 worker 发布新心跳，再用原 token 恢复已有暂停。CUDA 调度只接受过去 30 秒内的心跳，异常时已有物理预约仍需原控制器处理。

PostgreSQL 发布及 Compose 重建还会核对 CPU 容器正在运行、启动时间和评测指纹。心跳必须晚于或等于本次启动时间，并处于同次数据库查询时刻的过去 30 秒内。暂停或重启中的容器须等它恢复运行并重新满足这些条件。

日常监控还应包括 HTTP 5xx 和延迟、数据库连通性、心跳间隔、排队数与最早任务的等待时间、平台故障率、执行节点资源和遗留容器。按本站试运行的结果设置告警阈值。

<a id="container-logs"></a>

### 容器日志能保留多少

从仓库的新版模板创建容器时，Compose 使用 Docker 的 [`local` 日志驱动](https://docs.docker.com/engine/logging/drivers/local/)。每个容器分别轮换，数量包括正在写入的文件。用 Docker 命令查看日志，内部文件由引擎管理。

| 服务 | 每个文件的轮换大小 | 保留文件数 |
| --- | ---: | ---: |
| Web、CPU 评测、数据库初始化 | 10 MiB | 2 |
| PostgreSQL、本地辅导 | 10 MiB | 3 |
| GPU 评测与预检 | 1 MiB | 1 |

**在 SQLite 站点上**，到启动时使用的项目目录运行。启用了辅导时，两条 Compose 命令都要带上原来的 `-f compose.yaml -f compose.ai.yaml`。

```sh
docker compose logs --tail 50 worker
ids=$(docker compose ps --all --quiet)
docker inspect --type container --format '{{.Name}} {{.HostConfig.LogConfig.Type}} {{index .HostConfig.LogConfig.Config "max-size"}} {{index .HostConfig.LogConfig.Config "max-file"}}' $ids
```

**在 PostgreSQL 站点上**，`SITE` 指向原安装目录。用项目的维护环境检查当前容器，升级或换卡后仍用这个目录。

```sh
.venv/bin/python scripts/compose_logs.py --state "$SITE"
sh "$SITE/compose.sh" logs --tail 50 worker
```

第一条命令只查设置。看返回的 `services.web`，如果 `driver` 是 `local`、`max_size` 为 `10m`、`max_files` 为 `2`，Web 就按上表的大小和文件数轮换。`source` 为 `compose` 表示模板指定了配置，`daemon` 表示继承了主机设置。上限为 `null` 时要另查驱动和主机默认值。第二条命令会显示 CPU 评测进程的最近 50 行日志。分享前请去掉私人信息。

SQLite 容器在按新模板重建时采用新设置。PostgreSQL Compose 保留初装时的日志配置。用 `b79ca6c` 或更早的包安装时，数据库和辅导的日志由 Docker 主机决定，更新应用不会替换这两个服务的日志策略。不要编辑安装目录里的 `compose.json`。

<a id="log-history"></a>

#### 故障发生时的日志还在吗

对已安装的 PostgreSQL Compose 站点，用新版维护脚本查询即可，站点无需重启。先看各服务能查到的时间范围。

```sh
.venv/bin/python scripts/compose_logs.py --state "$SITE" --history
```

例如，`history.web` 中的 `first_utc` 和 `last_utc` 是 Web 容器可读日志中最早和最晚的时间。`lines` 合计标准输出和错误输出的行数。`span_seconds` 是首尾相隔的整秒数。只写过一行的服务会显示 0 秒，即使这一行已经保留了好几天。

两端之间可能有很长的空白。假如北京时间 08:45 有人提交失败，可以单独查前后五分钟。起止时间需要带时区，以下查询包含 08:40:00，不含 08:50:00。

```sh
.venv/bin/python scripts/compose_logs.py --state "$SITE" \
  --window 2026-12-30T08:40:00+08:00 2026-12-30T08:50:00+08:00
```

| 服务的 `status` | 如何判断 |
| --- | --- |
| `ok` | 这段时间还有可读记录。需要看正文时，按原站点的访问权限单独查看对应服务的日志。 |
| `empty` | 读到了 0 行。先核对时区和容器是否重建过。期间没有输出、旧记录被轮换都可能得到这个结果。 |
| `limit` | 单个服务的读取超过 30 秒或 128 MiB，改查更小的时间段。 |
| `unavailable` | 读取失败或缺少可核对的时间戳。查看 Docker 状态和日志驱动。 |
| `unsupported` | 此查询支持 `local`、`json-file`。其他驱动请到对应的日志系统查询。 |

前两种状态表示读取完成。其余状态使命令返回非零退出码，失败的服务不显示行数。查询期间如果发生升级或服务重启，整份结果会被丢弃，等站点稳定后重查。

这两个命令都只读当前容器，报告不含日志正文。排查升级前的问题时还要找旧容器的归档。需要知道日常流量下能保留几天，可以在高峰前后查询同一段时间，比较可见行数。[实际查询结果](../acceptance-compose-postgres.md#site-log-history)

<a id="probe-log-rotation"></a>

#### 怎样验证引擎确实在轮换

在 PostgreSQL 站点上，所有服务的 `matches_profile` 都为 `true` 时，可以运行下面的检查。若有 `false`，先查看对应服务。驱动不同、多出自定义选项或上限不一致都会使测试在创建容器前退出。

```sh
.venv/bin/python scripts/compose_logs.py --state "$SITE" --probe-rotation
```

每组设置用一个临时容器，最多依次启动三个，写入的编号文本合计不超过 61.5 MiB。容器使用本站 Web 镜像，不联网、不挂载站点卷，也不需要显卡。写入和读回都在临时容器的日志上进行。线上服务照常运行。

退出码为 0 时，`probes` 列出每组服务、写入行数 `written`、保留行数 `retained` 和保留下来的首尾编号 `first`、`last`。编号从 0 开始。比如写入 384 行，读回连续的 243 至 383，说明前 243 行已经淘汰，最近 141 行都在。检查期间发生升级或服务重启时，等站点稳定后重试。[常驻站点的实测结果](../acceptance-compose-postgres.md#site-log-rotation)

命令会清理自己创建并核实过的容器。如果主机突然断电或命令被强行终止，在原引擎上用下面的命令查找遗留对象。`SOCKET` 为本站 Docker socket 的绝对路径。标签只用来筛选，清理前还要核对完整容器 ID、镜像和创建时间。

```sh
docker --host "unix://$SOCKET" ps --all --no-trunc --filter label=org.praximesh.log-probe \
  --format '{{.ID}} {{.Image}} {{.CreatedAt}} {{.Status}}'
```

日志的保留时长取决于写入量。排查故障时先保存必要的日志片段，再重建或移除容器。需要长期归档时，单独安排收集、脱敏和访问权限。数据库备份不含容器日志。[SQLite 站点的轮换检查](../acceptance-compose.md#log-rotation)

<a id="catalog-timing"></a>

### 比较升级前后的页面响应时间

如果站点使用默认双语题库和传感器项目，可以从能直连站点的电脑上计时。使用项目支持的 Python 版本和仓库里的脚本即可，无需安装数据库驱动。把地址换成浏览器最终访问的 HTTP 或 HTTPS 地址，省略路径和登录信息。

```sh
SITE_URL=http://127.0.0.1:8000
python3 scripts/measure_catalog.py --server "$SITE_URL"
```

命令先预热，再计时。每轮访问 9 个页面，包括首页、题库、学习路径、项目筛选、第二页、CUDA 语言筛选、矩阵乘法、Python 求和和关键词搜索。每次同时读取中文版和英文版，间隔至少两秒再开始下一对请求。默认计时 18 次，约需 18 秒。只访问公开页面和健康接口，不登录，也不提交代码。

要比较同一台主机的两次发布，可以在切换前后各跑 50 轮，每次约 15 分钟。两次都在同一台客户端上执行，选相近的负载时段，分别保存输出。

```sh
python3 scripts/measure_catalog.py --server "$SITE_URL" --rounds 50
```

- `pages_seconds` 按页面列出中位数、p95 和 p99，单位为秒。先看变慢的题目，再对照首页和题库。如果只有某道题变慢，可以检查样例生成和题面校验。
- `languages_seconds` 分开统计中英文。`health` 记录 CPU 和 GPU 可用、不可用各出现了多少次。即使关闭评测，也能测量浏览速度。
- 程序不跟随重定向。遇到 HTTP 错误、语言不符、样例目录缺失或题目数量不符会停止，并指出出错的页面。自定义过题库的站点可用访问日志对照同一批路径。

这里测量的是 HTTP 响应，浏览器渲染和评测排队另计。[常驻站点升级前后对照](../acceptance-compose-postgres.md#matrix-browsing) · [HTTPS 与提交并发验收](validation.md)

<a id="local-bursts"></a>

### 在独立测试站模拟多人同时打开题目

要观察一批学员同时进来时的响应时间，用一套独立的本机测试站，保留默认题库。将下面的端口换成它实际监听的端口。先跑一轮，确认网页和评测进程正常后再加上 `--rounds 50`，持续约 15 分钟。

```sh
python3 scripts/measure_catalog.py --server http://127.0.0.1:18080 --local-bursts
```

这个选项只接受带端口的 `127.0.0.1` 地址。每组访问 4 个页面的中英文版，共 8 个请求。两组之间至少间隔一秒。如果上一组还没结束，等它完成才发下一组。每轮 18 组，共 144 次访问。运行期间不会登录或提交代码。

要了解单个请求要等多久，看 `latency_seconds`。要了解一整组多久能全部打开，看 `bursts.duration_seconds`。`bursts.over_one_second` 是整组耗时超过一秒的组数。遇到慢请求时，可以结合各页耗时和同一时间段的[评测队列](#judge-metrics)查找原因。[查看 7,200 次访问和 6 人同时提交的实测结果](../acceptance-compose-postgres.md#catalog-capacity)

<a id="cpu-recheck"></a>

### CPU 评测运行一天后会重启吗

WASI 自检记录有效期为 24 小时。记录满 23 小时后，`wasi_service` 会在队列空闲时逐项复查。每检查完一项，进程都会先看看有没有新提交。整轮通过后，新记录从第一项复查开始计时。正常情况下，容器不用重启。

使用 PostgreSQL Compose 时，先运行[站点状态命令](#compose-status)，看 `services.worker.last_recheck`。例如，`event` 为 `started`、`checks` 为 140 表示计划检查 140 项。等 `event` 变为 `passed`，就表示这 140 项都已通过。`logged_at` 是 Docker 记录该行的 UTC 时间。这两个事件分别对应日志里的 `wasi_recheck_started` 和 `wasi_recheck_passed`。

如果看到 `null`，可能还没到复查时间，也可能进程已退出、日志轮换或最近 512 行里找不到可用记录。先看 `web.evaluation` 确认能否交题。要追查先前的复查时间，再按下面的步骤查日志。

已有固定版本如 `b79ca6c` 和 `d47db04` 会在记录到期后退出。新版如果一直有任务、来不及完成复查，或复查失败，也会停止接单。默认的 SQLite 和 PostgreSQL Compose 都会重新启动这个容器。只有一个 CPU 进程时，重新自检期间仍可读题、编辑和保存草稿。

1. 查看 `worker` 的启动时间和日志。默认站点用 `docker compose logs --since 25h worker`，固定版 PostgreSQL 站点用 `sh "$SITE/compose.sh" logs --since 25h worker`。启用 AI 的默认站点要带上启动时的两个 `-f` 参数。
2. 如果上一次通过后约 24 小时出现 `Sandbox receipt expired or does not match current runtime/policy`，随后又开始逐项输出 `PASS`，先等本轮检查结束。看到 `Real isolation probes passed` 后，再核对 `/health/` 的 `evaluation` 和[具体题目的状态](#problem-readiness)。
3. 如果启动后很快再次退出，或多次停在同一项，检查主机时钟、运行库、依赖与评测策略是否和本次发布一致。按 [WASI 指南](wasi.md)重新验证。保留原失败记录，不要复制或修改旧的自检凭据。

在[常驻 PostgreSQL 站点的一次实测](../acceptance-compose-postgres.md#cpu-recheck)中，重新通过自检用了约 3 分 14 秒。其他主机的用时取决于运行库、CPU 限额和当时的负载。

<a id="learning-report"></a>

### 学员这个月回来练习了吗？

在包含 `learning_report` 的应用中运行。当前源码和 `c6a0ce3` 推荐包都支持此命令。`61692c5` 和更早的发布包还没有。把 `2026-12` 换成要查看的 UTC 月份。在运行中的站点使用自己部署时的 Compose 文件和项目名。

| 运行方式 | 查看一个月的汇总 |
| --- | --- |
| SQLite Compose | `docker compose exec -T web python -m core.selfhost manage learning_report --month 2026-12` |
| PostgreSQL Compose | `sh "$SITE/compose.sh" exec -T web python manage.py learning_report --month 2026-12` |
| 源码或发布协调器 | 在应用环境或当前 Web 容器运行 `python manage.py learning_report --month 2026-12` |

结果是一条 JSON 记录。先看 `month_in_progress`，如果为 `true`，当月只统计到 `as_of_utc`。比例按 0 到 1 表示，没有分母时返回 `null`。

| 想了解的问题 | 怎样读结果 |
| --- | --- |
| 上个月做题的人还在练吗？ | `practice.previous_learners` 是上个月有正式成绩的账号数，`returning_learners` 是其中本月继续练习的人数。两者相除得到 `return_fraction`。例如上月有 20 人练习，本月其中 8 人回来，回访比例就是 0.4。 |
| 一道题练了几次，最后有没有做出来？ | `practice.learner_versions` 按账号和题目版本计数。`attempted` 是本月练过的组合数，`repeated` 是其中有至少两份成绩的组合数，`passed` 是至少一次通过的组合数。 |
| 第一次没做出来，后来改对了吗？ | `initially_failed` 只看本月第一批正式成绩都未通过的组合。`corrected` 要求同月同版有更晚的通过记录。两份成绩完成时间相同，无法确认谁先谁后。 |
| 评测故障影响了多少次运行？ | `evaluations` 包含当月结束的公开运行与正式提交。`internal_errors` 单独计数。平台错误和未通过证据核验的记录都不计入练习成绩。 |
| 学员指出了多少题目问题？ | `published_feedback` 统计本月创建、目前仍公开的题目反馈。 |
| 一份题库送审后通常要等多久？ | `package_reviews` 按作出决定的月份统计通过和退回。`timed_decisions` 是能找到本轮送审时间的决定数，`mean_wait_seconds` 是这些决定的平均等待秒数。退回再提交从第二次送审开始重新计时。 |

在命令末尾加上 `--paths-now`，可以多看一项 `paths_now`。一人加入两条路径算两次选课。只有当前仍公开且含练习的路径计入分母。通过全部当前练习版本即算完成，包括加入前通过的题。即使查询去年 12 月，这一项也描述**现在的选课进度**。

月报会逐条核验两个月的成绩，选课进度还会查看更早的通过记录。大站点可在访问较少时运行。命令只读数据库，不保存报表。删除账号或撤回内容后，重算结果会随之变化。报告不列出账号、代码或帖子内容，小班的数字仍可能透露个人活动，请留在管理环境中。

<a id="judge-metrics"></a>

### 查看队列、心跳和平台故障率

在包含 `judge_metrics` 的版本中，用站点当前的 Web 环境运行下列命令。输出是一条 JSON 记录，只读取数据库聚合值，适合由运维账户定期采样。

| 部署方式 | 命令 |
| --- | --- |
| 默认 SQLite Compose | `docker compose exec -T web python -m core.selfhost manage judge_metrics` |
| 固定版本 PostgreSQL Compose | `sh "$SITE/compose.sh" exec -T web python manage.py judge_metrics` |
| 发布协调器或源码站点 | 在当前 Web 容器或已连接该站点数据库的应用环境内执行 `python manage.py judge_metrics` |

- `queues.cpu` 和 `queues.gpu` 按提交时记录的资源策略分别计数。早期没有资源策略的记录进入 `unclassified`。`queued` 和 `running` 是当前任务数，`oldest_queued_seconds` 是最早排队任务的等待秒数，队列为空时为 `null`。
- 各队列的 `finished` 是过去一小时结束的 Run 和 Submit 总数，`internal_errors` 是其中的平台故障数，`internal_error_fraction` 是两者之比。没有完成记录时比值为 `null`。例如 10 次完成中有 1 次平台故障，比值为 0.1。
- `internal_errors_by_execution` 给出平台故障发生在执行过程中的哪个阶段。已采用资源预约的任务在 worker 登记开始调用前结束，计入 `before_start`。已经登记开始的任务计入 `after_start`。采用预约之前的旧记录缺少执行标记，计入 `unknown`。三项之和等于 `internal_errors`。例如 `after_start: 1` 表示有一次平台故障发生在开始调用之后，排查时可结合同次 worker 日志和 `gpu.reservations` 查看设备恢复情况。
- 顶层 `cpu` 和 `gpu` 汇总数据库中的 worker 和设备记录。`future_heartbeats` 是超出本类允许时间上界的条数。`latest_heartbeat_age_seconds` 使用其余记录中的最新时间，无可用时间时为 `null`。CPU 容许的小幅超前会显示负秒数。
- `paused` 显示准入是否暂停。`gpu.reservations` 包括仍保留的物理预约，`gpu.quarantined` 是隔离状态的设备数。各项取自本次运行中的数据库读取。当前能否提交仍查 `/health/`，实际恢复使用原部署记录。

<a id="incident-admission"></a>

### 事故期间暂停评测

默认 SQLite 和固定版本 PostgreSQL 的 Compose 启动程序都会为 Web 设置 `JUDGE_ENABLED=1`。运行中的站点通过数据库暂停新的 CPU 和 CUDA 评测。先在运维终端按实际部署选择一个命令入口。

SQLite 站点使用原项目目录、项目名和配置。启动时显式指定的 `-p`、`--env-file` 和 `-f` 选项也放在下面的 `docker compose` 后面。带本地 AI 的站点沿用 `compose.yaml` 和 `compose.ai.yaml`。

```sh
judge_admission() {
    docker compose exec -T web python -m core.selfhost manage judge_admission "$@"
}
```

固定版本 PostgreSQL 站点将 `SITE` 设为原私有安装目录。

```sh
judge_admission() {
    sh "$SITE/compose.sh" exec -T web python manage.py judge_admission "$@"
}
```

先执行 `judge_admission status`。已有暂停由持有其 UUID 的维护操作继续处理。若返回 `admission=open`，为本次事件生成一次 UUID，私密保存供重试和恢复。

```sh
PRAXIMESH_DEPLOYMENT_TOKEN=$(python3 -c 'import uuid; print(uuid.uuid4())')
judge_admission pause --token "$PRAXIMESH_DEPLOYMENT_TOKEN"
```

返回 `admission=paused` 后，新 Run 和 Submit 会被拒绝，用户仍可阅读题面和保存草稿。命令超时时，先用 `judge_admission status` 核对已保存的状态和 UUID，再用本次 UUID 重试。暂停期间的 `worker_available=true` 表示匹配当前策略的 CPU worker 仍有新鲜心跳。已入队的任务仍可被 worker 领取，执行中的任务也会继续。

若执行环境可能受影响，立即停用对应的评测器。SQLite 站点用 `docker compose stop worker`。固定版本 PostgreSQL 站点用 `sh "$SITE/compose.sh" stop worker` 停 CPU 评测器，用 `sh "$SITE/compose.sh" stop gpu-worker` 停已配置的 GPU 评测器。停止后核对原节点上的实际执行进程，以及 `status` 中的 `queued`、`running` 和 `gpu_reserved`。遗留的 GPU 预约由原设备控制器按原记录处理。[原 GPU worker 恢复](compose-postgres.md#gpu-worker-recovery)

修复并确认隔离安全后，按本站维护流程启动经验证的评测器，核对本次自检和心跳。使用 `judge_admission resume --token "$PRAXIMESH_DEPLOYMENT_TOKEN"` 恢复新评测，确认返回 `admission=open`，再查看本站 `/health/`。HTTPS 发布协调器使用该站的维护通道与部署记录。[协调器暂停与排空](production.md#后续暂停与排空)

### 定时维护

协调器部署的定时维护使用同一配置和状态目录，每分钟由可信部署账户执行：

```sh
.venv/bin/python scripts/deploy.py --config /srv/praximesh/config.json \
    --state /srv/praximesh/state maintain
```

它与发布共享文件锁和数据库会话锁，忙时可在下个周期重试。安装定时器、查看最近运行时间和退出码的命令见[代理与维护服务](production.md#systemd-services)。独立运行的默认 SQLite Compose 可调度 `docker compose exec -T web python -m core.selfhost manage maintain`（启用内置 AI 时带原两个 `-f` 参数），源码环境使用固定虚拟环境的 `manage.py maintain`。

独立 SQLite 和 PostgreSQL Compose 的新版 Web 启动后会自动检查队列，此后约每分钟检查一次。排队超过 10 分钟或执行租约到期的任务会显示平台故障。尚未使用的额度会释放，已开始执行的消耗继续保留。CUDA 物理预约由原设备控制器处理。较早的固定包（含 `a32a177`）需要评测进程或安排的维护任务处理超时。[提交超时设计](../adr/111-compose-queue-expiry.md)

新版固定 PostgreSQL Compose 站点若需清理到期会话和限流记录，可由运维定期执行下列命令。它使用本站 Web 角色处理提交及过期的 Web 数据，保留 worker 健康表的写权限给评测端。默认 SQLite Compose 可继续使用上面的 `core.selfhost manage maintain`。[固定版本的安装与升级](compose-postgres.md#apply-release)

```sh
sh "$SITE/compose.sh" exec -T web python manage.py maintain --web-only
```

协调器部署发生中断时先查看 `deploy.py status` 与私有日志，再使用相同配置的 `recover`。状态记录不是实时健康证明。独立 gVisor 实例故障处置时，先关闭评测入口、停 worker，再按 `praximesh.judge=true` 标签逐个核对和清理自己的容器，修复后重新进行隔离/功能检查。不要使用全局 prune。数据库任务因 lease token 校验不会被迟到 worker 覆写。

## 备份与恢复

备份对象与部署方式对应：

| 方式 | 备份对象与入口 |
| --- | --- |
| 默认 SQLite Compose | 排空、停机后保存应用卷和可选模型凭据卷，私有配置另存。用清单摘要恢复到空卷后核对原会话和成绩。[停机备份与独立恢复](compose.md#sqlite-backup) |
| 固定版本 PostgreSQL Compose | [每日加密备份](compose-postgres.md#scheduled-backups)包含集群、恢复文件和启用本地 AI 时的凭据。用 `check` 查看最新一份是否过期，用 `audit` [按日查漏](compose-postgres.md#backup-history)。另在接收机上演练解密和数据库恢复。保留对应发布包、宿主私有安装目录与 GPU 状态。 |
| 源码开发 | 当前 `SQLITE_PATH` 指向的数据库及使用中的应用密钥。使用下方 SQLite 在线备份命令 |
| 发布协调器 | PostgreSQL 数据、私有配置、部署状态/journal、应用密钥及仍需恢复的发布包。下方 PG 备份与[协调器恢复](production.md#中断失败与恢复)配合使用 |

源码开发的 SQLite 不能只复制正在写入的文件。使用现有固定虚拟环境及在线备份 API：

```sh
mkdir -m 700 -p /private/backup-directory
.venv/bin/python manage.py backup_sqlite /private/backup-directory/praximesh-UNIQUE.sqlite3
```

目标文件必须不存在，写入权限 0600，备份执行 SQLite integrity_check。恢复演练应设置 `SQLITE_PATH` 指向备份的独立副本，运行 `manage.py check`、核对知识/题目版本/用户/提交数量，并通过测试账号验证登录、草稿、历史。演练先保持 `JUDGE_ENABLED=0`，不得覆盖现有数据。应用停止后才能将验证过的副本切换为活动库。

生产 PostgreSQL：使用只读备份角色和私有 `PGSERVICEFILE`/`.pgpass`（0600），避免在命令行暴露密码：

```sh
pg_dump --dbname='service=praximesh-backup' --format=custom --file=/private/backups/praximesh-UNIQUE.dump
pg_restore --list /private/backups/praximesh-UNIQUE.dump
# 由维护者创建独立、空的恢复验证数据库后：
pg_restore --dbname='service=praximesh-restore-test' --no-owner --no-acl /private/backups/praximesh-UNIQUE.dump
```

验证迁移状态、计数、题目摘要与私有记录的访问控制。记下恢复耗时和实际 RPO/RTO。不要将 `pg_restore --list` 当成已完成恢复验证。本地 PostgreSQL 已完成 pg_dump/pg_restore 和恢复后内容/私有记录核对。正式生产环境与其 RPO/RTO 尚未验证。

协调器在升级时冻结旧库，将完整备份恢复到候选代际库，逐表验证行、列定义和序列。candidate-6 已实际验证该流程及恢复后新增身份的序列行为。旧库、失败候选库和备份均不会被自动删除。它们是发布恢复和诊断资料，仍含个人历史数据。开放后的恢复保留当前数据库，不能借旧快照撤销新写入或恢复已删除账户。

备份加密并保存在不同故障域，限制解密角色，定期演练。维护者在公开发布前明确保留期限、用户删除后的备份处理和恢复时重放删除的机制。对外说明以已经生效的保留政策为准。
