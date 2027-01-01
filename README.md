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

<a id="可以做什么"></a>

## 可以试试这些练习

在首页打开[互动教程](docs/interactive.md)，搜「卡方」，不用注册就能开始。把「标准差之比」从 1 调到 2，观察拟合直线怎样移动。再勾选「把所有标准差都翻倍」。这次直线没动，为什么斜率的标准误却变了？[对照推导](docs/interactive.md#fit)

新站默认有 60 道中英双语题目、151 个知识节点和 18 条学习路径。13 个互动示例都可以[下载到本地](docs/interactive.md#offline)。在教程页保存一节课，或在列表里筛选后一起下载，断网也能操作。

在源码目录运行 `python manage.py practice_book --output practice.zip`，即可生成[中英文练习手册](docs/concept-map.md#practice-book)。解压后打开 `index.html`，可以按语言、难度和关键词找题，或点「按路径学习」跟着 18 条路径读教程、做实验。展开题面可以看公开样例、逐条读提示或下载起始代码。遇到陌生概念，可以在[知识图](docs/concept-map.md#offline)里复习前置知识。

| 想试什么 | 从这里开始 |
| --- | --- |
| 想学 Attention，先练什么 | 在 Learn 打开[知识图](docs/concept-map.md)，选「缩放点积注意力」。沿矩阵乘法和 Softmax 两条线往回看，找到它们共用的基础。 |
| 刚学 Python | 加入「从 Python 基础走向数值计算」。通过一道题后，在「我的学习」找[下一道练习和选读教程](docs/editor.md#continuing-paths)。 |
| 计算机视觉 | 打开[从像素到边缘](docs/image-edges.md)，把一个暗点改亮。点特征图上的菱形，看看哪些响应变了。 |
| 强化学习 | 帮[探测车](docs/rover.md)选下一步。今天爬坡会损失 1 分，明天有机会拿 8 分。只剩一天时，你还会爬吗？ |
| 动态规划 | 在[观测站地图](docs/observatory.md)上封掉一格，算算还剩几条最省钱的路线。 |
| 数据分析 | 用[两个光子重建质量谱](docs/diphoton.md)。扩大信号区，多收了两个事例，净产额为什么没变？ |
| 机器学习 | 在[回归模型挑战](docs/challenges.md#first-regression)里试试不同的学习率，再给[两层神经网络](docs/tiny-network.md)写反向传播。 |
| 版本管理 | 在 [Mini Git](docs/mini-git.md) 里暂存版本 B，再把文件改成 C。提交时会保存哪一版？ |
| 操作系统 | 在[分页实验](docs/virtual-memory.md)里把页框从三个加到四个，看看为什么 FIFO 反而多缺了一次页。 |
| Web 开发 | 在 [HTTP 便签服务](docs/http-notes.md)里让两位同学同时修改值班表，再用 Python 写出能防止旧草稿覆盖新内容的服务。 |
| 模型推理 | 先[看注意力权重如何变化](docs/acceptance-numpy-attention.md#weights)，再用 Python 列表[写一个带 KV 缓存的 Mini Transformer](docs/mini-transformer.md)。 |
| CUDA 优化 | 分别用直接累加和共享内存分块实现矩阵乘法。在相同环境下提交两份正确解，[逐批比较计时](docs/editor.md#practice-history)。 |

可以先做[传感器项目](projects/README.md)的最终报告。通过后，从成绩页回到第一阶段，或下次从「我的学习」[接着做](projects/README.md#continue-a-project)。切换到英文后，按 [Sensor data report](docs/localization.md#activity-text) 查找同一个项目。

在「学习规划与辅导 → 设置私有目标」里搜 `Attention`，选「缩放点积注意力」，生成[自己的练习计划](docs/coaching.md#plan-progress)。可以直接做最后一道题。正式通过后，回到「我的学习」就能看进度，接着练下一题。

## 写代码，查看结果

编辑器支持 Python、JavaScript 和 CUDA 的高亮、补全、检查、格式化与查找替换。电脑上默认把约七成宽度留给代码。可以[拖动分隔条或放大编辑器](docs/editor.md#workspace)，双击分隔条恢复默认宽度。手机上点「写代码」进入通栏编辑区，点左上角的「查看题目」返回。

- **一次带走几道练习**。在 Practice 筛选 Mini Git 项目，点[选题下载](docs/local-practice.md#exercise-pack)，勾选四个阶段。解压后打开 `index.html`，每道题都有自己的起始代码。写完后可以[用一条命令检查四题的公开样例](docs/local-practice.md#batch-test)。
- **换到本地接着写**。点[「文件」](docs/editor.md#files)把正在写的代码和同版公开样例一起下载。改好后再选中解法文件，预览并替换网页里的代码。游客也能用。在本地自测命令末尾加上 [`--explain zh-hans`](docs/local-practice.md#explain)，可以查看每道题的第一个失败样例。用命令行[试自己的输入](docs/local-practice.md#custom-cases)时，可以从空列表和全负数开始。
- **先试一遍**。在「只累加正数」里写 `return sum(values)` 并运行样例。对照[预期值 7 和实际值 4](docs/editor.md#answer-feedback)，想想 `-3` 应该怎样处理。要复习列表或函数，打开[题面上的知识链接](docs/editor.md#prerequisites)。
- **接着写**。[登录后回到原标签页](docs/editor.md#guest-draft)，保存后能在「我的学习」里[找回未完成的草稿](docs/editor.md#resume-drafts)。也可以[用自己的编辑器和命令行提交](docs/local-practice.md)。
- **用自己的数据试一次**。登录后点题目标题下的[自测](docs/editor.md#custom-case)，填入参数和预期返回值，在代码下方看差异。可以从提交历史重新打开同一组输入。自测适用于 CPU 题，不影响正式成绩。
- **看矩阵里哪个数算错了**。运行 NumPy 注意力题的样例。形状正确但数值有误时，点[「查看这个位置附近的预期值」](docs/editor.md#matrix-feedback)，可以对照出错的行、列和允许的误差。
- **找回一次自测**。在「我的学习」点[跳到提交历史](docs/editor.md#submission-filters)，方式选「自测」。点题目标题就能看到当时的输入、代码和结果。
- **找下一道题**。登录后在「我的学习」打开[练习分布](docs/editor.md#practice-coverage)。点 Python 函数这一行的「基础」，再选「尝试中」，就能接着做还没通过的题。
- **找出问题**。正式提交后，成绩页会显示[排队和处理用时](docs/editor.md#submission-timing)。没通过时可以看[复查建议](docs/coaching.md#review-steps)，或与自己通过的版本[逐行比较](docs/editor.md#source-diff)。记得是哪天改对的，可以直接翻[练习日历](docs/editor.md#practice-calendar)。也可以[按知识点回顾练习](docs/editor.md#subject-records)。
- **暂时不能提交**。先[重查本题状态](docs/editor.md#recheck)，也可以在题库里[只看已就绪的题](docs/challenges.md#practice-readiness)。提交途中断网，按[原页面的重试提示](docs/editor.md#submission-retry)继续。没有显卡也可以[离线检查 CUDA 编译](docs/deployment/local-compiler.md)。
- **留到下次做**。点题目旁的书签。下次在题库里同时选[「只看收藏」和「未完成草稿」](docs/editor.md#bookmarks)，就能从上次保存的代码接着写。
- **找同一版题的讨论**。点题面里的[相关讨论与题解](docs/community.md#find)，可以搜关键词、提问，或只看还在等回复的问题。原标签页里的代码会保留。
- **回看思路**。从题面打开[本题笔记](docs/editor.md#notebook)，搜一个变量名或一段报错。笔记在新标签页打开，刚才写的代码还留在原处。

草稿、成绩和笔记默认只有本人可见，可以随学习记录导出，也可以删除账号。[在两处编辑同一道题](docs/editor.md#draft-conflicts)时，页面会提醒你对照另一处保存的草稿。使用 AI 辅导前能预览将要发送的内容。[题解和讨论](docs/community.md)需要主动送审，[公开作品和榜单成绩](docs/sharing.md)可以撤回。

## 想用 CUDA 或 PostgreSQL

在部署主机运行 `python scripts/start_compose.py packages`，查看[适用的安装包和存放目录](docs/deployment/compose-postgres.md#选哪个包)。也可以[从源码构建](docs/deployment/releases.md#self-build)。用 `scripts/start_compose.py` [启动 PostgreSQL 和 CPU 评测](docs/deployment/compose-postgres.md#启动-cpu-站点)。加上 `--gpu` 和显卡的完整 UUID 可启用 CUDA，`--ai` 可启用本地辅导。[两者可以同时启用](docs/deployment/compose-postgres.md#full-site)。CUDA 评测期间需要独占所选显卡。

已有站点重启时沿用当前版本。升级前先[用数据库副本试跑迁移](docs/deployment/compose-postgres.md#upgrade-copy)，再[在原地址切换版本](docs/deployment/compose-postgres.md#apply-release)。应用升级保留原题库，可以另选要[增补的课程](docs/deployment/README.md#add-lessons)或[英文译文](docs/deployment/README.md#catalog-translations)。

[PostgreSQL 推荐包](docs/deployment/README.md#catalog-versions)使用 `c6a0ce3`。CPU 版可提交 58 道题，单卡版还可提交两道 CUDA 题。两版都带有[图像处理课](docs/image-edges.md)和[网页自测](docs/editor.md#custom-case)。提交历史筛选和练习分布在这个版本之后加入，想试这两项功能可用当前源码启动。

[各安装包包含的课程](docs/deployment/README.md#catalog-versions) · [日常维护、备份和换卡](docs/deployment/README.md#按任务查阅) · [域名、HTTPS 和受控发布](docs/deployment/production.md) · [NumPy 运行条件](docs/deployment/wasi.md#numpy)

维护者可以用当前源码生成[全站学习月报](docs/deployment/operations.md#learning-report)，了解学员是否回来练习、错题能否改对，以及新题库送审后需要等多久。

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
