# Compose 单机部署验收

<a id="log-rotation"></a>

## 单机容器日志能否按配置轮换

2026 年 12 月 14 日，用默认日志驱动为 `json-file` 的独立 Docker 引擎解析了两种部署。使用 `b79ca6c` 的模板时，SQLite 的 Web、评测和辅导服务，以及 PostgreSQL 的数据库和辅导服务都依赖主机的日志设置。新版模板为这五处明确配置了 `local` 驱动、文件大小和保留数量。[设置与查看命令](deployment/operations.md#container-logs)

用已验证的 Web 镜像启动三个临时容器，分别复现三种设置。它们都没有接入网络、挂载站点卷或使用 GPU。每条记录含行号和填充字符，连换行共 4,096 字节，序号从 0 开始。超过配置容量后，`docker logs` 返回的记录从第一条到最后一条连续，末尾和写入的最后一条相符。

| 文件大小与数量 | 写入条数 | 读回条数 | 最早的序号 | 最后的序号 |
| --- | ---: | ---: | ---: | ---: |
| 10 MiB，2 个文件 | 6,400 | 3,975 | 2,425 | 6,399 |
| 10 MiB，3 个文件 | 8,960 | 6,535 | 2,425 | 8,959 |
| 1 MiB，1 个文件 | 384 | 141 | 243 | 383 |

在 SQLite 站点运行 `python3 scripts/compose_acceptance.py --ai --browsers --restore`。首次启动、重建容器和从冷备份恢复后，Web 和 CPU 评测各保留两个 10 MiB 的文件，本地辅导保留三个。八种 CPU 题型分别提交了正确解，另有一次错解和一次公开样例运行。恢复后，原会话能读回全部 10 条记录，已用额度仍为 118 个 CPU 单位，新提交也通过了评测。六组浏览器检查包括向本地模型请求提示。

常驻 PostgreSQL 站点使用早期模板。通过安装目录中的启动脚本找到原服务，按[运维手册](deployment/operations.md#container-logs)核对了 6 个容器的实际设置。数据库和辅导服务的限制来自该主机的 Docker 配置。控制器可以打开原安装和当前发布，确认原 GPU 进程仍在接单。检查期间没有重建容器或向站点写入测试日志。

<a id="offline-queue"></a>

## CPU 评测进程离线时的提交结果

12 月 4 日，使用提交 `672f80a` 的默认 SQLite Compose 站点，从网页接口正式提交了一份正确程序。取得通过成绩后，测试停止唯一的 CPU worker，并在最后一次心跳仍有效时提交第二份程序。它没有开始执行。数据库记录显示，从入队到 Web 将其标记为平台故障共 643.4 秒，未使用的 CPU 额度已释放。期间保存的私有草稿仍可读回，原 worker 重启后，第三份正式提交通过。[队列时限与维护](deployment/operations.md#定时维护)

同一提交的另一次完整 Compose 演练覆盖了八种 CPU 题型。停机备份恢复到独立卷后，原会话、草稿、10 条运行与提交记录、预约和已用的 118 个 CPU 单位均保留，副本也能接受新的正确提交。[SQLite 备份与恢复](deployment/compose.md#sqlite-backup)

<a id="sqlite-cold-restore"></a>

## SQLite 冷备份与独立恢复

2026-12-03，在独立的 rootless containerd 引擎上，用 `umask 077` 解开 `32c424a` 的 Git 归档，按 CI 同一命令运行 `scripts/compose_acceptance.py --restore`。源码文件权限为 `0600`，目录为 `0700`。测试使用该引擎已有的构建缓存，worker 通过 140 项 WASI 自检，八种 CPU 题型均完成真实评测。冷备份恢复了原会话、草稿、10 条运行与提交记录、预约和已用的 118 个 CPU 单位。副本重新接受提交后，新解答通过。测试容器、卷与自建网络均已清理。

2026-12-02。在主机的独立测试项目中，浏览器先正式提交一份正确解，再保存另一份私有草稿。排空并停止源站后，应用卷和内置模型凭据卷各自导出为标准 tar。恢复项目使用新卷和独立端口。源站和副本重新启动时都保持原有暂停状态，两个 CPU worker 各自重新通过 140 项 WASI 自检。

使用原会话访问两个站点均成功，同一账号在两站的私有导出都逐字保留了草稿和原成绩源码。仅恢复副本的准入后，新提交实际通过，源站仍只有原成绩和原草稿。副本上的本地模型实际返回了提示。错清单摘要、第二卷归档损坏、密钥配置不匹配及非空目标都在写入前被拒绝。两个同时指向同一空目标的恢复只有一次成功。实测记录在 `test-results/sqlite-compose-restore-20261202/`。[维护与复验步骤](deployment/compose.md#sqlite-backup)

另一个纯 CPU 项目从私有环境文件取得 `APP_SECRET_KEY`，卷内没有密钥文件。正常停机但未排空时，工具拒绝发布清单。排空后得到的备份只含应用卷，归档和清单均不含显式密钥原文。目标缺少原配置时保持空卷，补回原配置后，原会话可读回草稿，同一账号在副本获得了一份新的正式通过成绩。

同次检查发现两种启动故障。旧版 `61f1b15` 在已有数据库缺少密钥时生成了新密钥，旧登录会话转到登录页。修复后会在迁移前退出，数据库字节保持原样，补回原密钥后同一会话恢复。另一次干净克隆使用 `umask 077`，旧镜像的非 root Web 用户读不到 `/app/core/__init__.py`。镜像内归一化应用权限后，宿主源码仍为 `0600/0700`，Web、CPU 评测器和本地模型均正常启动。

经典存储和 containerd 的两次演练都遇到 rootless Docker 为副本选中已占用的宿主端口 `32768`。经典存储的恢复项目在原卷上换用空闲回环端口，原会话、草稿、旧成绩、新提交和模型提示全部通过。原 Web 镜像内的 SQLite 3.40.1 也通过了真实数据库的完整性检查，并分别拒绝了未排空的数据、违反 JSON 约束的行和失去外键关联的行。两项记录为 `docs-port-failure.json` 与 `sqlite-image-check.json`。

<a id="sqlite-image-repair"></a>

### 已有站点的镜像修复

2026-12-03，一处既有 SQLite 部署的健康页仍可访问，但登录页、练习目录及样式文件返回 500，CPU worker 重启后无法导入应用。隔离副本从备份恢复，逐表比对数据库，使用匹配历史版本的 WASI 制品完成 129 项启动自检，正式提交正解和错解得到预期结果。

切换时再次排空并冷备份原站，在原数据卷和端口上启动恢复镜像。开放评测前，只有 worker 心跳表发生变化。浏览器通过服务器 IP 登录并使用编辑器正式提交，成绩分别为 Accepted 和 Wrong Answer。测试账号已删除，原用户、草稿、成绩与原会话逐表比对一致。交接用的最终冷备份也通过正式恢复命令在独立空卷重放，原暂停令牌、CPU 评测和本地模型健康均得到验证。[原站恢复步骤](deployment/compose.md#sqlite-image-recovery)

## 2026 年 10 月的验收

2026-10-30。范围为 [RFC-016](rfcs/016-compose-selfhost.md) 的 Web、CPU/WASI worker 与可选本地 CPU 模型，使用 Linux x86_64、Docker Engine 29.9.2 和 Compose 5.6.1。基础组合与带模型组合均已通过完整容器验收。使用方法见 [Compose 指南](deployment/compose.md)。

2026-10-31 编辑器和排版更新后，带 CPU AI 的完整组合再次通过：新增镜像内编辑器浏览器流程，覆盖五组浏览器、129 个隔离探针、七类评测、直接 IP/CSRF、离线准入和重建保留。最终记录为 `test-results/px-compose-f5b1318868df/result.json`，测试资源已清理。首次发现的复选框回归与修复记录见 [编辑器验收](acceptance-editor.md)。

## 已验证结果

- 70 项初始化、服务配置、下载失败处理及发布兼容性检查通过，无跳过。证据为 `test-results/compose-full-unit.xml`。
- 基础组合由镜像构建可信解释器，不读取宿主 `var/` 制品。worker 首次启动通过全部 129 个探针，无失败重启。七种评测器的参考程序经 HTTP 正式提交全部 Accepted，错误程序为 Wrong Answer，公开 Run 也通过。
- 默认绑定 `0.0.0.0`，通过独立测试端口的服务器 IP 访问页面、静态资源、注册及练习入口。同源保存草稿成功，错误 Origin 被 CSRF 拒绝。Django 调试详情关闭。
- Web 不包含 Wasmtime 或 Docker socket。worker 无网络且不接收模型配置。容器使用非 root、只读根文件系统及内存/PID 限制。
- 停止 worker 后，心跳失效使新提交返回 503，阅读仍可用。重建后重新运行真实探针，账号、会话、密钥、私有草稿、正式成绩、自定义知识点及撤回状态均保留。
- 基础组合结果为 `test-results/px-compose-982730abd361/result.json`。`passed` 与 `owned_resources_removed` 均为 true。测试容器、网络与卷均已清理。
- AI 组合中的四组浏览器流程已通过：注册、草稿、Run/Submit、私有笔记与社区。四个项目阶段阅读及英文回退。类/API 的本地 CLI、幂等正式提交与公开撤回。真实模型提示、输入预览、源码默认不发送、跨账号隔离、导出删除和正式成绩不受 AI 影响。合成账号完成删除。
- AI 组合也通过 129 个启动探针、七种正式提交、错误提交、公开 Run、离线关闭及重建后的数据/会话/历史保留。模型健康启动且无失败重启，只挂载只读凭证卷，不挂数据库或发布端口。结果为 `test-results/px-compose-e8bf0f80f8d9/result.json`，四组浏览器结果位于同目录。`passed` 与 `owned_resources_removed` 均为 true。

真实模型对“零是否应计入正数和”的公开问题返回了逐步累加与严格正值判断的建议。该次只证明真实请求、界面与隐私流程完成，不代表提示质量或模型准确率通过评测。历史错误建议和小模型限制仍保留在模型指南中。

镜像内联合 WASI bundle 的 SHA-256 为 `ad9edfbe0cc8a4996789175f8fcb42feee618c8b4b21a8618858f5bf1fdd595d`，策略摘要为 `f7a955218ed9b662a2f878949f11014ed77bc84faefae9e6dfac6c6b9db5608a`。解释器为 CPython 3.14.9、QuickJS 2026-06-04、Wasmtime 50.0.1。完整源码身份与探针 suite 摘要保存在结果文件中。模型和 llama.cpp 的固定来源见 [AI 指南](deployment/ai.md)。

## 原始失败与修复

1. 首次下载因构建未继承宿主代理而超时。补充 Docker 预定义代理参数及有界、校验后发布的下载。CPython 交叉编译随后因缺少 Git 失败，补齐工具后构建成功。日志依次为 `compose-full-build.log`、`compose-full-build-retry1.log`、`compose-full-build-retry2.log`。
2. 初次真实隔离检查中，Agent 正确程序触及单轮 CPU 限制。相同容器中的新旧 bundle 均复现，冻结 F 镜像也接近边界。保持原策略和题目预算，使用同版可信 CPython 在构建时缓存标准库字节码。优化后连续五次真实 Agent 运行通过，再通过完整探针和题型验收。失败项目为 `px-compose-7931940ae7da`，诊断日志为 `compose-agent-diagnosis.log` 和 `compose-agent-bytecode-diagnosis.log`，最终构建日志为 `compose-full-build-bytecode.log`。
3. 首次 AI 组合因下载文件权限使非 root 模型进程无法读取权重而失败。仅将镜像中公开权重及许可证设置为 `0444`，私有模型令牌权限不变。失败项目为 `px-compose-9671e03fc9a5`，直接诊断日志为 `compose-tutor-diagnosis.log`。修复后的完整组合验收通过。
4. 权限修正后的模型健康启动、129 个探针通过，随后宿主浏览器因未指定已安装的 Chromium 缓存而启动失败。保留 `px-compose-0675076a3b3a` 结果，设置 `PLAYWRIGHT_BROWSERS_PATH` 后实际验证 Chromium 启动。验收入口增加浏览器前置检查，避免在长时间构建与隔离检查后才暴露此类环境缺失。

上述日志与项目目录均位于忽略的 `test-results/`。失败测试的自有容器、网络与卷也已清理。所有重放使用独立数据库，没有改写冻结 F 制品或操作用户数据库。

## 既有实例升级

完整验收后，将原 `core.preview` 实例升级到 `cf19b50` 的 Web、worker 与本地 CPU 模型组合。先在旧服务可用时准备镜像，停止旧 Web 后备份整个 `app-data` 卷，并通过 SQLite 完整性与外键检查。备份目录权限为 `0700`、文件为 `0600`，位于本机忽略目录 `var/backups/compose-20261030T015502Z-e17708d5/`。

升级复用 `praximesh_app-data`，未重导内容。逐表比较升级前后记录摘要，全部既有行与实例密钥保留。没有在用户库创建合成测试账号或提交。新 worker 在自身容器内通过完整真实探针，三个服务均健康、重启计数为零。回环及直接 IP 访问通过，`/health/` 返回 `evaluation: available`。升级结果、原镜像及新镜像身份见 `test-results/compose-live-20261030T015502Z-e17708d5/result.json`。该次升级只改变部署方式，未改变数据库结构。

## 验证范围

本次为单机 SQLite/HTTP 入口的真实容器验证，不替代生产 PostgreSQL/HTTPS 发布协调器、目标站点持续容量或托管 CI 的验收。没有改动已发布题目、迁移或评测策略，也没有重新执行整个历史全回归矩阵。GPU 评测、公开运营和项目许可证决定仍按[需求追踪](requirements.md)保留。
