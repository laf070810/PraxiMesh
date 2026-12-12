# PraxiMesh

通过真实编程练习学习计算知识：用结构化知识导航找到学习方向，也可以直接筛题、写代码、运行和提交。

当前以自部署交付。默认 Docker Compose 提供真实 CPU/WASI 评测，可选本地 AI。要在同一个站点使用 CUDA、NumPy 和本地 AI，请看固定版本 PostgreSQL Compose 的启动示例。新站点提供 27 道 CPU 题和 2 道 CUDA 题。部署选择、访问地址和运行条件集中在一处。[部署方案选择](docs/deployment/README.md) · [选择空闲显卡启动完整站点](docs/deployment/compose-postgres.md#full-site)。

同卷重建、PostgreSQL 备份恢复、跨版本切换及中断恢复均有对应版本的实测记录。长期 HTTPS 站点可用发布协调器升级、恢复和更新外部签发的证书。公开运营和项目许可证待维护者决定。[整站验收](docs/acceptance-compose-postgres.md#current-package) · [发布协调器](docs/deployment/production.md) · [证书续期](docs/deployment/production.md#external-tls-renewal) · [产品需求](PRD.md) · [需求追踪](docs/requirements.md)。

## 可以做什么

- **学习与练习**：当前源码有 29 道题、63 个知识节点、9 条自由跳转的学习路径，以及一个四阶段工程项目。在 Learn 按名称或别名搜索知识，再选领域和内容类型。在 Practice 可把标签与关键词组合，例如选择“矩阵”并搜索“交换”。
- **按需复习**。当前源码的练习、项目阶段、挑战任务和课程单元会列出练习目标，并说明每个知识点的必要前置和建议前置。可以直接做题，遇到困难时再[从题面回到知识点](docs/editor.md#prerequisites)。
- **项目、挑战与课程**。在 Practice 中，可以筛选某个工程项目的阶段练习，再按语言或题型缩小范围。任务页可直接阅读所绑定题目版本的公开样例和评分规则。例如，机器学习题显示训练集和留出集，CUDA 题显示输入数组、预期输出和数值容差。私有课程仅对本组织的授权成员开放。[题库筛选](docs/challenges.md#按实际环境选题)
- **真实评测**：Python/JavaScript 函数、Python 完整程序、有状态类/API、线性模型训练、加权拟合和受控工具 Agent。公开 Run 与正式 Submit 分开，成绩由可信评测端产生。
- **做题与复盘**。从题目页可打开相关教程和本题提交历史。推荐版本支持从某次提交的原代码继续编辑，返回题目仍能读到后来保存的草稿。两次 CUDA 正式提交在同一题目版本和评测环境通过后，可以私下比较计时。排队或评测中还可以手动刷新原提交，关闭 JavaScript 后也可使用。[使用说明](docs/editor.md#practice-history)
- **私有学习记录**。可以在学习记录里查看某个领域通过了多少道题，再去题库按同一领域和“已通过”找到这些题。草稿、提交历史、收藏、笔记、阅读标记、学习计划、实践证据、成就与挑战进度均支持本人导出和账号删除。使用可选 AI 辅导时，可以先预览发送给模型的内容，再决定是否发送。
- **浏览器编辑器**支持 Python、JavaScript 和 CUDA 的高亮、补全、本地检查、格式化、查找替换和常用快捷键。从成绩页可打开本站或 CLI 提交的原代码继续编辑。网页与 CLI 都按 20,000 个 Unicode 字符计数，CUDA 另显示实际 UTF-8 字节数。题目页可重查评测状态，等待期间保留正在编辑的文字。[使用说明](docs/editor.md)
- **NumPy 深度学习练习**。在 Practice 选择「深度学习」「注意力机制」和 NumPy，即可用二维数组实现缩放点积注意力。公开样例显示预期形状、实际形状与元素最大绝对误差。新 CPU 镜像自带数值运行库。[运行条件](docs/deployment/wasi.md#numpy)。
- **CUDA 学习**。从题库可直接打开向量加法和矩阵乘法。当前源码还提供「CUDA 矩阵乘法优化实验」，从线程索引到共享内存分块，再比较自己的两次正确提交。CPU 站点支持阅读和保存草稿。[CUDA 内容与评测契约](docs/cuda-contract.md)。
- **社区与协作**：主动送审的题解、讨论、博客、评论和绑定版本的题目反馈；可撤回的[公开成果与分组榜单](docs/sharing.md)；组织角色、版本课程及第三方题库审核发布。GPU 计时榜已有两题真实成绩与撤回验收。
- **中英体验**。当前源码的默认目录中，63 个知识节点（含 9 条学习路径）和 29 道题均可用中英文阅读。已安装的固定版本可[单独补充英文题面和教程](docs/deployment/README.md#catalog-translations)。手机可浏览题库、学习路径、私有笔记和账号设置，桌面端适合编写代码。

## 部署与运行

**统一入口：[部署指南：方案选择、启动与维护](docs/deployment/README.md)。** 指南比较 Compose 单机自部署、PostgreSQL/HTTPS 发布协调器和源码开发，说明各自的适用场景、数据位置、AI 选择及升级方式。

需要 CUDA 评测时，按[GPU、CPU 与本地 AI 一起启动](docs/deployment/compose-postgres.md#full-site)选择冻结包和独占显卡。下方命令启动默认 SQLite/CPU 方案。

固定版本 PostgreSQL 站点可用一条命令启动。放好发布包后，`scripts/start_compose.py` 根据 Docker 存储为新站选包。同时传入 `--gpu 完整UUID --ai` 即可启用单卡 CUDA 评测和本地辅导。推荐包包含 63 个双语知识节点、29 道题和矩阵分块优化实验。[完整启动命令](docs/deployment/compose-postgres.md#full-site) · [推荐版本、文件与实测范围](docs/acceptance-compose-postgres.md#current-package)

已有 PostgreSQL Compose 站点继续使用安装时选定的版本。应用 [Django 5.2.20 更新](docs/acceptance-compose-postgres.md#django-5220-package)时，先[演练数据库迁移](docs/deployment/compose-postgres.md#upgrade-copy)，再安排维护窗口，按[原地址升级与恢复](docs/deployment/compose-postgres.md#apply-release)操作。需要给已有 CUDA 站点[更换显卡](docs/deployment/compose-postgres.md#switch-gpu)时，指定目标卡的序号或 UUID。

在共享主机上可以[等待选定显卡空闲](docs/deployment/compose-postgres.md#wait-for-gpu)。外部作业占用设备造成评测退出时，若没有待处理的 GPU 工作，可以[只恢复原 GPU worker](docs/deployment/compose-postgres.md#idle-worker-restart)，Web 和 CPU 评测继续在线。

默认 SQLite 站点可以在维护窗口备份应用卷和本地 AI 凭据卷，恢复到独立项目后，用原会话检查草稿与成绩。[SQLite 停机备份与恢复](docs/deployment/compose.md#sqlite-backup) · [镜像损坏时恢复原站](docs/deployment/compose.md#sqlite-image-recovery)

只有仓库源码时，可以在 Docker 29 的 containerd 存储上直接构建 CPU 或四镜像发布包。已有经典包也可以离线转换。[从源码构建](docs/deployment/releases.md#self-build) · [转换已有包](docs/deployment/releases.md#containerd-release)

PostgreSQL/HTTPS 协调器支持由 systemd 监管代理及定时维护。CPU 站点已通过完整发布、中断恢复和从 2026 年 10 月 24 日题目反馈版升级的演练。[服务安装与检查](docs/deployment/production.md#systemd-services) · [生产部署检查](docs/deployment/production.md#full-deployment-validation) · [旧站升级记录](docs/acceptance-f-current.md) · [托管 CI 与部署 runner](docs/deployment/ci.md)

想直接做题，在 Linux x86_64 主机准备 Docker Engine 和 Docker Compose，于仓库根目录执行：

```sh
docker compose up --build -d
```

需要同时启动本地 CPU AI：

```sh
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
```

打开 `http://服务器IP:8000`。首次启动会构建解释器、初始化新数据库，并在 CPU worker 通过隔离检查后开放评测。默认监听 `0.0.0.0:8000`。即使 worker 中途退出，默认 SQLite 和新推荐的 PostgreSQL Compose 站点也会结束已超时的提交，并在结果页提示平台故障。使用 AI 时，后续命令也带这两个 `-f` 参数。[部署指南](docs/deployment/README.md) · [超时与维护](docs/deployment/operations.md#定时维护)

| 其他任务 | 入口 |
| --- | --- |
| 用 Python 修改代码或内容 | [源码开发环境](docs/deployment/README.md#development) |
| 排查评测等待或平台故障 | [队列时长、worker 心跳与 GPU 预约](docs/deployment/operations.md#judge-metrics) |
| 接入 GitHub CI 或准备 GPU 节点 | [CI 与部署 runner](docs/deployment/ci.md)、[GPU 方案与检查入口](docs/deployment/gpu.md#validation-options)、[容器 worker 及协调器开发状态](docs/deployment/container-gpu-worker.md) |
| 在自己的编辑器中做题 | 用 Python 3.11 标准库即可下载题目和提交 UTF-8 源码。[本地练习与提交](docs/local-practice.md) · [无显卡时隔离编译 CUDA](docs/deployment/local-compiler.md) · [在独占显卡运行公开样例](docs/deployment/local-gpu.md) |
| 新增题目、课程或学习路径 | [内容规范](docs/content.md)、[组织题库投稿、跨包引用与撤回](docs/content.md#组织投稿的题库)、[工程项目](projects/README.md)、[组织课程与角色](docs/rfcs/009-organizations-and-packages.md) |
| 贡献代码或查看设计 | [贡献指南](CONTRIBUTING.md)、[AGENTS.md](AGENTS.md)、[设计索引](docs/README.md) |

## 开发与检查

在独立开发环境中按改动范围运行检查：

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python manage.py content_check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/pytest -q
```

普通测试自动收集静态资源；真实沙箱和 PostgreSQL 专属场景会在条件不足时跳过。跳过不表示通过。需要验证数据库锁、权限或迁移时，可使用一次性 PostgreSQL 容器：

```sh
.venv/bin/python scripts/postgres_tests.py -q
```

浏览器体验检查使用独立临时数据库和回环服务，评测默认关闭：

```sh
uv sync --frozen --group browser
.venv/bin/playwright install chromium
.venv/bin/python -m tests.browser_runtime
.venv/bin/python scripts/browser_acceptance.py
```

浏览器还需要相应系统依赖，CI 使用受支持的 Ubuntu。验收脚本创建并删除合成账号，结束时清理自有进程和数据库。需要保留多轮结果时，将 `BROWSER_ARTIFACTS` 设置为独立目录，服务日志、截图和报告都会写入该目录。真实沙箱、HTTPS、发布制品检查分别按 [WASI](docs/deployment/wasi.md)、[HTTPS 验收](docs/deployment/validation.md)和[发布指南](docs/deployment/releases.md)执行。

修改依赖后运行 `.venv/bin/pip-audit` 并按[贡献指南](CONTRIBUTING.md)更新锁文件。不要在正在运行的 Web/worker 环境中执行会增删依赖的 `uv sync`；服务使用固定环境，更新在独立环境准备。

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
| `frontend/` | 编辑器源码；构建资源随站点交付，部署无需 Node |
| `scripts/`, `deploy/`, `.github/` | 构建验收、发布协调、服务示例与 CI/CD |
| `tests/`, `docs/` | 自动检查、RFC/ADR、维护指南与验收记录 |

## 贡献、安全与许可

开发前阅读[贡献指南](CONTRIBUTING.md)；开发代理还应遵循 [AGENTS.md](AGENTS.md)，随实现维护文档并提交可审阅的增量。题目内容和版本规则见[内容规范](docs/content.md)，反馈与审核见[社区指南](docs/community.md)。

安全问题按 [SECURITY.md](SECURITY.md)处理，执行与隐私边界见[威胁模型](docs/security.md)。代码、原创内容和投稿的公开许可尚未确定，详见 [LICENSES.md](LICENSES.md)；依赖与运行时仍遵循各自许可证。
