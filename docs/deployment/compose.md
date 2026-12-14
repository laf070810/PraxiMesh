# Docker Compose 单机部署

个人或小组想直接用服务器 IP 做题，可以用这套 SQLite 配置。它会构建 Web 和 CPU/WASI 评测进程，支持含 NumPy 在内的八种 CPU 题型。账号和学习记录、项目、社区、组织、挑战以及中英文界面都能使用。需要本地 AI 时，加上 `compose.ai.yaml`。

需要 CUDA 评测时，请看[单卡 PostgreSQL Compose](compose-postgres.md#full-site)。[部署方案对照](README.md) · [各项功能进度](../requirements.md)

## 启动与使用

需要 Linux x86_64 的 Docker Engine、Docker Compose 和可访问固定依赖来源的构建网络。宿主无需 Python、WASI、模型服务或 Docker socket 挂载。首次从源码构建 NumPy 运行库建议至少留出 4 GiB 可用内存，基础运行建议留出 3 GiB 可用内存，带 AI 建议 6 GiB。首次构建还需编译工具链、约数 GB 磁盘与下载时间，后续复用 Docker 构建缓存。构建继承宿主的 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`、`NO_PROXY`，不将代理写进运行镜像。代理必须能从构建容器访问。

```sh
# Web + 真实评测
docker compose up --build -d

# 同时使用本地 CPU AI 辅导（首次额外下载约 640 MB 模型）
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
```

打开 `http://服务器IP:8000`，注册后进入 Practice →「只累加正数」，运行样例，再提交正确或错误代码查看结果。AI 入口在题目页：先预览发送内容，再明确确认。组织、社区及学习功能共用原账号。管理命令使用 `docker compose exec web python -m core.selfhost manage COMMAND`，例如 `createsuperuser`。

Web 初始化后即可阅读。worker 首次启动需要完成全部隔离探针。`healthy` 后才接受提交。查看：

```sh
docker compose ps
docker compose logs -f worker
curl http://127.0.0.1:8000/health/
```

要查看各服务的日志大小限制和保留文件数，请看[容器日志](operations.md#container-logs)。

就绪响应包含 `"evaluation": "available"`。NumPy 题还会检查 worker 的数值运行库与独立自检结果。旧版格式 3 运行包可继续处理原 CPU 题。探针失败会保留不可用状态并输出具体失败。不跳过检查、不生成假记录，也不在宿主直接运行学员代码。worker 无网络，解释器只通过 WASI 能力接口执行，平台保留预期结果。每次重启重新检查。24 小时 receipt 过期后 worker 退出，Compose 重启并重跑检查，期间新提交关闭。

默认绑定 `0.0.0.0:8000`。端口可用 `PRAXIMESH_PORT=8001` 调整。仅本机使用可设 `PRAXIMESH_BIND=127.0.0.1`。显式设置 `APP_ALLOWED_HOSTS` 时，保留 `127.0.0.1` 供健康检查。部署配置写入本机 `.env`，不要提交。基础配置关闭 Django 调试详情。

常用配置如下。设置后用原来的 Compose 文件组合重新创建服务：

| 配置 | 默认值 | 作用 |
| --- | --- | --- |
| `PRAXIMESH_BIND` | `0.0.0.0` | 宿主监听地址。同机开发可改为 `127.0.0.1` |
| `PRAXIMESH_PORT` | `8000` | 宿主端口，容器内始终为 8000 |
| `APP_ALLOWED_HOSTS` | `*` | 可选的逗号分隔主机/IP 白名单，包含健康检查使用的 `127.0.0.1` |
| `JUDGE_DAILY_CPU_UNITS` | `120` | 每账号每 UTC 日的最大调用预约单位，不是实际 CPU 秒 |
| `COACHING_DAILY_LIMIT` | `5` | 启用 AI 后的每日请求次数 |

选择内置 AI 时，例如查看状态与模型日志：

```sh
docker compose -f compose.yaml -f compose.ai.yaml ps
docker compose -f compose.yaml -f compose.ai.yaml logs -f tutor
```

## 数据、停止与更新

既有 `app-data` 卷及 `preview-secret.key` 文件名保持，原页面体验版可直接升级。账号、会话、草稿、目录和历史不重置。新数据库自动导入完整示例。旧数据库仅迁移，不重导内容。不要使用 `down -v` 日常停止。

保持创建实例时的 Compose 项目名与 `.env`。换仓库目录或改变 `-p` 项目名可能选择另一组卷，看起来像新站点。原卷的数据不会自动搬过去。

| 数据 | 容器位置 | 需要保留的内容 |
| --- | --- | --- |
| 应用数据卷 `app-data` | Web/worker 的 `/data` | `praximesh.sqlite3`、`preview-secret.key` 及卷内完整状态 |
| 内置模型凭证卷 `ai-credentials` | Web/tutor 的 `/ai` | 自动生成的私有模型令牌。不授予 worker |
| 操作者配置 | 宿主私有 `.env` | 原端口/主机配置，以及显式应用密钥或外部模型凭证（若有） |

默认自动生成的实例密钥文件为 `0600`。若显式提供 `APP_SECRET_KEY`，继续使用并私密备份该原值。它未必保存在卷内文件中。不可通过换密钥“恢复”数据库，否则原会话会失效。已有库缺少某些译文、项目或挑战时，由维护者审查后显式发布，不能靠删除数据库重新初始化补齐。

```sh
docker compose down
docker compose up -d
```

使用 AI 时，后续启动、停止和日志命令都带 `-f compose.yaml -f compose.ai.yaml`，模型令牌在独立 `ai-credentials` 卷中保留。模型容器没有数据库卷。worker 没有模型令牌。模型只监听 Web 所在网络命名空间的 `127.0.0.1:8081`，不向宿主发布端口。已固定的模型和 llama.cpp 源码在构建时检查摘要，运行不下载新权重。

更新按以下顺序操作：

1. 用原 Compose 文件组合构建新镜像。此时旧容器继续运行。
2. 安排维护窗口，通过 `python -m core.selfhost manage judge_admission drain --token UUID --timeout 180` 暂停新评测并等待已有任务结束。该命令在 Web 容器中执行。先生成并私密保存本次操作的 UUID，超时后仍保持暂停，不能换 token 重试。
3. 停止整套服务，保存应用卷、启用时的模型凭据卷和原私有配置。具体命令见[停机备份与独立恢复](#sqlite-backup)。
4. 用原项目名、配置和卷运行 `up --build -d`，等待 worker 真实自检完成，核对账号、目录、草稿和历史。
5. 用同一 UUID 执行 `python -m core.selfhost manage judge_admission resume --token UUID`，确认 `/health/` 的 `evaluation` 为 `available`。旧页面体验版原本没有评测任务，首次启用 worker 时无需暂停/恢复步骤。

`UUID` 是本次操作生成并保存的值，不是直接照抄的字符串。暂停只关闭评测，直到停止 Web 前仍可能有草稿等写入。一致备份须在服务停止后完成。恢复演练使用独立项目和空卷，保留容器文件的 UID/GID `65532:65532`、数据库及密钥的私有权限，再核对真实数据。日常恢复不删除原卷。

上述步骤由操作者执行，Compose 不自动完成排空、备份或失败回滚。需要自动协调 PostgreSQL、HTTPS 和受控升级时，选择[发布协调器](production.md)。通用备份与故障处理见[运维手册](operations.md)。

<a id="sqlite-backup"></a>

## 停机备份与独立恢复

这套流程适用于本页的 SQLite Compose。操作终端使用 Bash、Docker Compose 和 Python 标准库。从原仓库目录操作，用 `docker compose ls` 确认源项目名。选择原来的 Compose 文件组合和私有配置。下例包含本地 AI，纯 CPU 项目将 `COMPOSE_FILE` 设为 `compose.yaml`。同一个维护窗口由一位操作者管理，期间保持卷没有其他写入者。

### 备份原站点

```bash
set -eu
umask 077
source_project=praximesh
export COMPOSE_FILE=compose.yaml:compose.ai.yaml
window=$(mktemp -d "$HOME/praximesh-backup-XXXXXXXX")
printf 'Maintenance directory: %s\n' "$window"
cat /proc/sys/kernel/random/uuid > "$window/pause-token"
if test -f .env; then install -m 600 .env "$window/site.env"; else touch "$window/site.env"; fi
source_site() { docker compose -p "$source_project" --env-file "$window/site.env" "$@"; }
source_site exec -T web python -m core.selfhost manage judge_admission drain \
  --token "$(cat "$window/pause-token")" --timeout 180 > /dev/null
source_site stop
receipt=$(python3 scripts/compose_sqlite_backup.py backup "$source_project" "$window/volumes")
backup_sha=${receipt#BACKUP_SHA256=}
printf 'Backup directory: %s\nBackup manifest SHA-256: %s\n' "$window" "$backup_sha"
source_site up --no-build --no-recreate --pull never -d --wait --wait-timeout 900
source_site exec -T web python -m core.selfhost manage judge_admission resume \
  --token "$(cat "$window/pause-token")" > /dev/null
```

若原站使用其他环境文件，用该文件替换示例中的 `.env`。通过 shell 或密钥管理器提供的 `APP_SECRET_KEY`、外部模型配置等，也要保留原值。自动生成的应用密钥和内置模型令牌随卷备份。排空超时后，保留本次暂停令牌并核对剩余任务，使用同一令牌重试。

工具检查源容器已停止、卷归属正确且没有运行中的使用者。它保留根目录、权限和数值 UID/GID，再用原 Web 镜像的 SQLite 检查归档中的数据库、外键、暂停状态和待处理任务。检查在独立临时容器内进行，临时卷需要能容纳数据库和日志。所有检查通过才发布 `backup.json`。将整个私有备份、暂停令牌和所需配置保存到受保护的存储，把打印的清单 SHA-256 另行保管。备份含私人源码与凭据。失败留下的目录可用于诊断，下次备份使用新目录。

若备份失败后要先恢复原站服务，执行上面的 `source_site up --no-build --no-recreate` 完整命令，再用本次令牌恢复评测。

### 在新项目演练恢复

准备原配置和镜像。以下命令适用于同一 Docker 引擎，备份清单可作为 Compose 覆盖文件，固定原 Web、worker 和可选 tutor 的镜像 ID。换到其他主机时，先准备匹配的镜像和相应版本的仓库。演练用新的项目名和回环端口。若在新终端操作，先设置 `window`、受信的 `backup_sha` 和原来的 `COMPOSE_FILE`。

```bash
set -eu
printf '%s  %s\n' "$backup_sha" "$window/volumes/backup.json" | sha256sum -c -
restore_project="praximesh-restore-$(cat /proc/sys/kernel/random/uuid)"
choose_restore_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}
restore_port=$(choose_restore_port)
printf 'Restore project: %s\nLoopback port: %s\n' "$restore_project" "$restore_port"
restore_site() {
  PRAXIMESH_BIND=127.0.0.1 PRAXIMESH_PORT="$restore_port" \
    COMPOSE_FILE="$COMPOSE_FILE:$window/volumes/backup.json" \
    docker compose -p "$restore_project" --env-file "$window/site.env" "$@"
}
restore_site create --no-build --pull never
python3 scripts/compose_sqlite_backup.py restore "$restore_project" "$window/volumes" --sha256 "$backup_sha"
restore_site up --no-build --no-recreate --pull never -d --wait --wait-timeout 900
restore_site port web 8000
```

复制前会核对清单、全部归档、原服务镜像、签名密钥配置，并确认目标卷均为空。目标容器须从未启动。复制后工具逐个核对文件内容、所有者和权限。若在复制过程中断开，保留未启动的目标，换一个新项目从原备份重新演练。相同目标同时只能有一个恢复操作。

如果卷已经核对成功，而启动 Web 时提示端口被占用，保留上面打印的项目名和原卷。在同一终端执行 `restore_port=$(choose_restore_port)`，再执行 `restore_site up --no-build -d --wait --wait-timeout 900`。Compose 会用新端口重建 Web 并挂载刚刚恢复的卷。用 `restore_site port web 8000` 查看实际地址，然后继续核对账号。

工具异常退出可能留下用于互斥的空容器。用 `docker ps -a --filter label=org.praximesh.sqlite-restore.web` 查找它，核对标签中的原 Web 完整 ID 与恢复进程已终止，再按标记容器自己的完整 ID 进行清理。

在输出的地址核对原账号、会话、草稿与成绩。worker 健康后，副本仍沿用备份中的暂停状态，也保留了每个账号当日已使用的 CPU 配额。完成检查后执行以下命令，用当日额度足够的账号在副本正式提交一道题，并确认原站仍保留自己的记录。

```bash
restore_site exec -T web python -m core.selfhost manage judge_admission resume \
  --token "$(cat "$window/pause-token")" > /dev/null
```

已有数据库若缺少原 `preview-secret.key` 且也未提供 `APP_SECRET_KEY`，Web 会在迁移前退出。补回原卷中的密钥，或按原配置显式提供正确的值，再启动同一项目。保留副本做进一步核对时用 `restore_site stop`。决定退役副本后，复核 `restore_project` 和 `restore_site ps --all`，再用 `restore_site down --volumes` 删除该演练项目。

<a id="sqlite-image-recovery"></a>

### 镜像文件缺失时恢复原站

如果 worker 重启时报应用模块缺失，即使 `/health/` 仍返回 200，也要实际打开 `/accounts/login/`、`/practice/` 和一道题，检查浏览器能否加载页面引用的 CSS 与 JavaScript。健康响应中的 `evaluation` 表示 CPU 评测能否接受提交。

备份清单记录每个服务的镜像 ID。需要离线恢复时，在镜像完好时用 `docker image save` 将这些镜像单独归档，记录归档的 SHA-256，并将它与私有卷备份保存在 Docker 存储之外。在接收端用 `docker image load` 导入后，逐一核对清单中的镜像 ID。可用 `docker info --format '{{.DockerRootDir}}'` 查看数据根目录。若路径位于按龄清理的临时目录，由主机管理员核对其保留策略。使用 containerd 镜像存储时，还要核对实际的镜像和快照目录。[Docker 数据目录](https://docs.docker.com/engine/daemon/#daemon-data-directory)

源镜像已经无法完整导出时，先保存一致的 SQLite 备份和原密钥，在无公开端口的独立副本上验证恢复镜像。用原应用版本、WASI 制品与评测策略核对新 worker 的真实自检，再用测试账号正式提交一份正解和一份错解。准备切换时按上面的步骤排空原站，用最新停机副本逐表核对数据。保留原项目名、原卷和端口重建服务。本地 AI 与 Web 共用网络命名空间，Web 替换后须确认 tutor 已接入新 Web。重新开放评测时核对本次启动的回执和心跳，再从原地址登录、打开编辑器并验证实际成绩。[恢复验收记录](../acceptance-compose.md#sqlite-image-repair)

## 使用已有模型服务

不使用 `compose.ai.yaml`，在私有 `.env` 中设置：

```dotenv
COACHING_ENABLED=1
COACHING_ENDPOINT=https://your-tutor.example/v1/chat/completions
COACHING_MODEL=your-model
COACHING_TOKEN=your-private-service-token
COACHING_PROVIDER_DESCRIPTION=填写实际服务方、发送范围和数据保留说明
```

运行基础 Compose 命令重新创建 Web。仅 Web 接收这些配置，worker 不接收。私有 CA 可用 `COACHING_CA_PEM`。配额、并发和响应上限沿用[AI 辅导指南](ai.md)。外部端点必须 HTTPS，本地回环例外仅用于已选择的模型覆盖文件。AI 故障不影响正式评测。未配置 AI 时仍有作者提示、规则计划和学习证据。

本地小模型只用于辅助体验，可能给出错误建议。不能据它改写正式成绩。模型使用既有固定的 Qwen3-0.6B-Q8_0 来源和 llama.cpp 版本，身份与质量限制见[模型指南](ai.md)。

## 验证

开发环境可使用独立项目重放，不操作当前实例的数据卷：

```sh
.venv/bin/python scripts/compose_acceptance.py
.venv/bin/python scripts/compose_acceptance.py --ai --browsers
.venv/bin/python scripts/compose_acceptance.py --ai --browsers --restore
```

第二条需要独立开发环境的 judge/browser 依赖组及 Chromium。可用 `.venv/bin/playwright install chromium` 安装，若已有独立缓存则设置 `PLAYWRIGHT_BROWSERS_PATH` 指向它。脚本先确认浏览器能启动再创建测试服务。`--ai` 会自动包含浏览器检查。验收覆盖真实正确/错误提交、Run/Submit、全部 CPU 评测器、worker 离线关闭提交、重建后的数据与历史保留。浏览器检查包括注册、私有草稿、社区、项目、中英界面、类/API 和真实 AI 提示。结果在忽略目录 `test-results/px-compose-*/`，测试结束清理其自有容器、卷及网络。

当前结果、原始失败与修复以及验证范围见 [Compose 验收记录](../acceptance-compose.md)。

GitHub 的 Compose 检查在启动时报错时，查看检查摘要中的 `Compose image build` 或 `Compose startup`。前者可按 BuildKit 指出的 Dockerfile 行号定位构建步骤。后者可提示端口冲突或服务不健康。完整输出保存在该运行 `compose-selfhost` 制品的编号日志中。
