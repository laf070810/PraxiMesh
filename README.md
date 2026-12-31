# PraxiMesh

PraxiMesh 是一个可以自己部署的编程练习平台。你可以直接在浏览器里写代码、运行样例、提交答案，也可以从教程和学习路径进入题目。卡住时，题面会告诉你可以先复习哪些概念。

[部署指南](docs/deployment/README.md) · [编辑器与快捷键](docs/editor.md) · [本地做题](docs/local-practice.md) · [全部文档](docs/README.md) · [变更日志](CHANGELOG.md)

<a id="部署与运行"></a>

## 第一次运行

在装有 Docker Engine 和 Docker Compose 的 Linux x86_64 主机上，进入仓库根目录，执行下面的命令。首次构建需要联网下载并编译依赖。

```sh
docker compose up --build -d
```

如果还想在本机用 CPU 运行 AI 辅导，启动时改用下面的命令。以后查看日志、停止或重启时也要带上这两个 `-f` 参数。

```sh
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
```

1. 在本机打开 [http://localhost:8000](http://localhost:8000)。从另一台电脑访问时，把 `localhost` 换成服务器的 IP。默认监听 `0.0.0.0:8000`，请按需要限制可访问这个端口的网络。
2. 注册账号，打开 Practice，搜索「只累加正数」。写好函数后按 **Ctrl/Cmd+Enter** 运行公开样例，在[代码下方看结果](docs/editor.md#run-in-editor)。改好后点 **提交评测**，通过才计入学习进度。
3. 如果能打开页面却暂时无法运行代码，查看 [健康状态](http://localhost:8000/health/)。CPU 评测进程会先检查 WASI 隔离环境，通过后 `evaluation` 变为 `available`。若一直没有就绪，按[排查步骤](docs/deployment/operations.md#judge-metrics)查看心跳和队列。

这个配置用 SQLite 保存数据。`docker compose down` 会保留数据卷，**加上 `-v` 会删除卷里的账号、草稿和成绩**。备份方法见 [SQLite 备份与恢复](docs/deployment/compose.md#sqlite-backup)。

## 想用 CUDA 或 PostgreSQL

按 Docker 镜像存储和评测类型[选一份发布包](docs/deployment/compose-postgres.md#选哪个包)，也可以[从源码构建](docs/deployment/releases.md#self-build)。用 `scripts/start_compose.py` [启动 PostgreSQL 和 CPU 评测](docs/deployment/compose-postgres.md#启动-cpu-站点)。加上 `--gpu` 和显卡的完整 UUID 可启用 CUDA，`--ai` 可启用本地辅导。[两者可以同时启用](docs/deployment/compose-postgres.md#full-site)。CUDA 评测期间需要独占所选显卡。

已有站点重新启动时沿用当前版本。升级前先[用数据库副本试跑迁移](docs/deployment/compose-postgres.md#upgrade-copy)，再按[维护步骤](docs/deployment/compose-postgres.md#apply-release)切换。需要域名、HTTPS 和受控发布时，参阅[发布协调器](docs/deployment/production.md)。

| 维护任务 | 操作指南 |
| --- | --- |
| 选方案，确认主机要求、数据位置和备份方法 | [部署方案对照](docs/deployment/README.md) |
| 确认 CPU、GPU 或指定题目能否接单 | [开课前查一次](docs/deployment/operations.md#check-readiness) · [连续检查一堂课](docs/deployment/operations.md#readiness-samples) |
| 查看 PostgreSQL 站点的排队情况和评测自检进度 | [站点状态](docs/deployment/operations.md#compose-status) · [CPU 空闲复查](docs/deployment/operations.md#cpu-recheck) · [GPU 到期自检](docs/deployment/operations.md#gpu-refresh) |
| 排查服务异常，确认故障时的日志是否还在 | [按时间查日志](docs/deployment/operations.md#log-history) · [查看保留上限](docs/deployment/operations.md#container-logs) · [验证日志轮换](docs/deployment/operations.md#probe-log-rotation) |
| 估算多人同时交作业时要等多久 | [在临时 HTTPS 站点比较浏览、排队和评测耗时](docs/deployment/validation.md#capacity) |
| 定时备份 PostgreSQL，确认备份可以恢复 | [每日加密备份](docs/deployment/compose-postgres.md#scheduled-backups) · [另存校验值](docs/deployment/compose-postgres.md#backup-checksums) · [检查缺失日期和演练恢复](docs/deployment/compose-postgres.md#backup-history) |
| 换机器后保留账号、草稿和成绩 | [从加密备份恢复 PostgreSQL Compose 站点](docs/deployment/compose-postgres.md#site-from-backup) · [恢复时更换服务凭据](docs/deployment/compose-postgres.md#rotate-secrets) |
| 在共享主机运行 CUDA 评测 | [等待空闲](docs/deployment/compose-postgres.md#wait-for-gpu) · [恢复评测并确认可用](docs/deployment/compose-postgres.md#idle-worker-restart) · [更换显卡](docs/deployment/compose-postgres.md#switch-gpu) |
| 制作发布包或迁移 Docker 存储 | [从源码构建](docs/deployment/releases.md#self-build) · [转换已有包](docs/deployment/releases.md#containerd-release) |
| 维护 HTTPS 服务 | [systemd 服务](docs/deployment/production.md#systemd-services) · [证书续期](docs/deployment/production.md#external-tls-renewal) · [发布演练](docs/deployment/production.md#full-deployment-validation) |
| 通过 GitHub 发布到 HTTPS 站点 | [CI 与部署 runner](docs/deployment/ci.md) · [安装发布入口并验证](docs/deployment/ci.md#installed-runner) |

<a id="可以做什么"></a>

## 可以试试这些练习

在 Learn 搜「卡方」，打开[加权拟合实验](docs/interactive.md#fit)。试着把一个点的误差调大，再把所有误差同时翻倍。观察直线、斜率和标准误，读完推导后可以直接写拟合函数。

想先试一节课，点首页的[互动教程](docs/interactive.md)。试着只用一个样本训练小网络，再换成两个，看看哪些参数会改变。九个示例都可以直接操作，不用注册。源码版可以[下载离线课堂](docs/interactive.md#offline)。在教程页保存一节课，或在互动列表里筛选后一起下载。断网也能拖动滑块、查看推导。

用当前源码新建站点有 46 道中英双语题目，其中 44 道用 CPU 评测，2 道用 CUDA。Learn 中有 111 个知识节点，包含 14 条可以自由跳转的学习路径。[PostgreSQL Compose 的 CPU 推荐包](docs/deployment/README.md#catalog-versions)有 42 道题，尚未包含 Mini Git 和加权拟合互动教程。单卡 CUDA 推荐包有 29 道。已有站点升级后可以保留原题库，再[添加课程或挑战](docs/deployment/README.md#add-lessons)，也可以[单独补充译文](docs/deployment/README.md#catalog-translations)。

- 在 Learn 中打开「从 Python 基础走向数值计算」，点「加入我的路径」。在「我的学习」和正式通过后的成绩页都能找到[下一道练习和选读教程](docs/editor.md#continuing-paths)。
- 试试[从两束光子到一张质量谱](docs/diphoton.md)。用 22 个合成事例算不变质量、填直方图、扣除本底。互动图可以改变信号区，观察为什么多收了两个事例，净产额却没变。
- 打开[从零训练一个小型神经网络](docs/tiny-network.md)，在「两只开关，一盏灯」里试着点亮灯。用 Python 列表写出隐藏层和预测，再把误差传回两层，一起更新权重和偏置。
- 试试[观测站里的动态规划](docs/observatory.md)。用三道 Python 题安排观测夜晚、给运送镜片的车找最省钱的路线、决定望远镜借给哪些团队。第二篇教程里可以点地图封路，逐条查看同样便宜的路线。
- 在 Practice 选「矩阵」，再搜「交换」。不熟悉题目里的概念时，点开[题面上的知识链接](docs/editor.md#prerequisites)复习，随时都能回来继续做题。
- 在源码版的「学习规划与辅导 → 设置私有目标」里搜 `Attention`，选「缩放点积注意力」，生成[自己的练习计划](docs/coaching.md#plan-progress)。可以直接做最后一道题。正式通过后，回到「我的学习」就能看进度，接着练下一题。
- 想马上提交代码，可以在题库里把[评测状态](docs/challenges.md#practice-readiness)设为「已就绪」。GPU 离线时，仍能做 CPU 题或保存 CUDA 草稿。登录前也可以点[重新检查评测状态](docs/editor.md#recheck)，当前代码和撤销记录都会保留。
- 试做「只累加正数」。如果第一个样例返回了 `-1`，成绩页会把它和预期值 `7` [放在一起对照](docs/editor.md#answer-feedback)。点「编辑这次提交的代码」就能接着改。页面还会告诉你[等了多久、其中多久在排队](docs/editor.md#submission-timing)。
- 提交没通过时，在成绩页点[复查建议](docs/coaching.md#review-steps)。可以改这次提交的代码，也可以先读一篇相关教程或做一道热身题。已有同版通过记录时，点「对比这两份代码」查看[改了哪几行](docs/editor.md#source-diff)。更多记录见[我的练习记录](docs/editor.md#subject-records)。
- 在 Learn 搜「跟踪一次 Attention 的形状」。源码版可以[拖动两个滑块](docs/acceptance-numpy-attention.md#weights)，试试让输出从 4 靠近 6，再回到 4。接着用 NumPy 实现缩放点积注意力，对照数组形状和最大绝对误差排查问题。[NumPy 运行条件](docs/deployment/wasi.md#numpy)
- 在源码和 CPU 推荐包的[回归模型挑战](docs/challenges.md#first-regression)里，先拖动滑块，看看学习率为什么会让模型在两个值之间来回跳。再用三道 Python 题练习衡量误差、调整权重和检验预测。无需报名也能做题。
- 在「CUDA 矩阵乘法优化实验」里，先实现直接累加，再试共享内存分块。两次提交在同一题目版本和环境下通过后，可以[对比自己的计时](docs/editor.md#practice-history)。还可以逐批查看用时，看看差距是否集中在某一批。没有显卡也能读题、保存草稿和[离线编译检查](docs/deployment/local-compiler.md)。
- 在[用 Python 写一个 Mini Git](docs/mini-git.md)里，把报告暂存为 B，再改成 C。看看提交保存了哪一版，再动手写出暂存、查看改动和三方合并。最后用这三个组件重放一次完整的协作过程。
- 在[手写 Mini Transformer](docs/mini-transformer.md)项目里，用 Python 列表实现因果注意力和层归一化。先计算整段的预测分数，再带上 KV 缓存逐个词元地算，对照两次结果。
- 想把几道题串起来做，可以试试[四阶段传感器项目](projects/README.md)。你可以先交最终报告。通过后，从成绩页点进还没做的第一步。下次登录，在「我的学习」里就能[接着做项目](projects/README.md#continue-a-project)。
- 切换到英文后，源码和 CPU 推荐包里可以按 [Sensor data report](docs/localization.md#activity-text) 筛选传感器项目，读到四个阶段的英文说明。两项示例挑战也有英文规则和任务介绍。

网页编辑器支持 Python、JavaScript 和 CUDA 的语法高亮、补全、检查、格式化与查找替换。想暂时收起题面和导航，点「放大编辑器」。

- **先写代码再登录**。在支持[保留游客输入](docs/editor.md#guest-draft)的版本里，登录或注册后切回原标签页，核对账号再保存。遇到不同的旧草稿，可以先对照两份内容。
- **接着上次写**。在源码版的「我的学习」点[继续编辑](docs/editor.md#resume-drafts)，打开最近保存、还没通过的练习。点「未完成草稿」可以找回其他没做完的题。
- **在电脑上**，左边读题，右边写代码。新版编辑器默认把约七成宽度留给代码。[拖动分隔条](docs/editor.md#workspace)可以调宽任意一侧。浏览器会记住你的选择，双击分隔条就能恢复默认比例。
- **在手机上**，点「写代码」进入通栏编辑区。点左上角的「查看题目」返回题面，点「工具」检查或格式化代码。保存、运行和提交都在代码下方。

你也可以[用自己的编辑器和命令行提交](docs/local-practice.md)，从成绩页打开当时的代码。网页和命令行都接受最多 20,000 个 Unicode 码点的源码，CUDA 运行和提交还限 20,000 个 UTF-8 字节。

点击运行或提交后网络中断，等按钮恢复，就可以[在原页面用相同代码重试](docs/editor.md#submission-retry)。服务器已经收到请求时，重试会打开原任务。旧版页面没有重试提示时，请先查「我的本题提交」。

用手机访问时，可以从页首直接进入 Learn 和 Practice。在「更多」里可以找到社区、项目、组织和账号设置。关闭 JavaScript 后，菜单会直接展开。

草稿、成绩和笔记默认只有本人可见，可以随学习记录导出，也可以删除账号。[在两处编辑同一道题](docs/editor.md#draft-conflicts)时，页面会提醒你对照另一处保存的草稿。使用 AI 辅导前能预览将要发送的内容。[题解和讨论](docs/community.md)需要主动送审，[公开作品和榜单成绩](docs/sharing.md)可以撤回。

## 开发与检查

先按[源码开发指南](docs/deployment/README.md#development)创建独立环境。运行中的 Web 和评测服务使用固定依赖，请在开发环境中同步依赖、修改代码和运行检查。

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python manage.py content_check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/pytest -q
```

普通测试会自动收集静态资源，未配置的沙箱和 PostgreSQL 测试会显示为跳过。要验证数据库锁、角色权限和迁移，可以让测试脚本启动临时 PostgreSQL 容器。

```sh
.venv/bin/python scripts/postgres_tests.py -q
```

浏览器测试会启动本机服务，使用独立的临时数据库，默认关闭评测。

```sh
uv sync --frozen --group browser
.venv/bin/playwright install chromium
.venv/bin/python -m tests.browser_runtime
.venv/bin/python scripts/browser_acceptance.py
```

测试需要 Chromium 的系统依赖。CI 使用 Ubuntu。脚本结束时会清理自己创建的测试账号、进程和数据库。需要保留多轮结果时，将 `BROWSER_ARTIFACTS` 设置为独立目录，服务日志、截图和报告都会写入该目录。要在隔离环境中运行代码、检查 HTTPS 或验证发布包，请分别参阅 [WASI](docs/deployment/wasi.md)、[HTTPS 验收](docs/deployment/validation.md)和[发布指南](docs/deployment/releases.md)。

修改依赖后运行 `.venv/bin/pip-audit` 并按[贡献指南](CONTRIBUTING.md)更新锁文件。

## 代码导航

| 目录 | 职责 |
| --- | --- |
| `core/` | 知识与题目版本、账户、Web 页面、队列与资源预约 |
| `judge/` | 可信结果比较、WASI 执行器、gVisor 适配器及 GPU 执行与控制组件 |
| `learning/`, `challenges/` | 私有学习记录、实践证据、成就与固定版本挑战 |
| `community/` | 题解、讨论、博客、版本题目反馈、评论与审核申诉 |
| `organizations/` | 组织角色、版本课程、第三方题库归属和发布 |
| `coaching/` | 私有目标、版本计划、诊断与可选 AI 提示 |
| `practice_api/` | 有限用途令牌、公开任务包和本人提交 API |
| `projects/`, `showcase/` | 多阶段项目、自愿公开作品与分组榜单 |
| `localization/`, `locale/` | 精确源版本译文、中英界面与原文回退 |
| `content/` | JSON Schema、示例内容、参考实现与维护测试 |
| `templates/`, `static/` | 页面、样式和渐进交互 |
| `frontend/` | 编辑器源码与预构建资源，部署无需 Node |
| `scripts/`, `deploy/`, `.github/` | 构建验收、发布协调、服务示例与 CI/CD |
| `tests/`, `docs/` | 自动检查、RFC/ADR、维护指南与验收记录 |

<a id="贡献安全与许可"></a>

## 参与项目

[贡献指南](CONTRIBUTING.md)和[开发约定](AGENTS.md)介绍改动与测试流程。添加题目和教程请先读[内容规范](docs/content.md)。[产品需求](PRD.md)和[需求追踪](docs/requirements.md)列出各项功能及验证进度。

目前提供自部署版本。公开运营方式和项目许可证仍待维护者确定，第三方组件各自的许可见[授权说明](LICENSES.md)。如发现安全问题，请按[安全报告流程](SECURITY.md)私下联系实例维护者。[威胁模型](docs/security.md)说明了评测和数据访问的边界。
