# Changelog

这里记录影响学习者、内容作者和站点维护者的变化。项目使用 [语义化版本](https://semver.org/spec/v2.0.0.html)，按 [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) 组织条目。首个版本标签之前的构建细节保存在[按日期归档的开发记录](docs/changelog-history.md)。

## [Unreleased]

### Added

- [提交历史](docs/editor.md#submission-filters)可以按方式、状态或结果、提交月份组合筛选。能单独找出一次自测、排队中的任务或旧版题目的提交。
- 「我的学习」新增[练习分布](docs/editor.md#practice-coverage)。可以按题型和难度找题，也能筛出后来改对或重做未通过的练习，对比两次提交的代码。
- [站点状态查询](docs/deployment/operations.md#after-logout)加上 `--user-sessions`，可以同时查看部署账号的 Linger 和会话数量，排查退出 SSH 后站点失联的问题。
- [发布包校验](docs/deployment/releases.md#match-commit)可以指定完整的 Git 提交号，逐一核对包内源码文件的名称和内容。
- 维护者可按月生成[全站学习报告](docs/deployment/operations.md#learning-report)，查看学员回访、重复练习、改对情况、题目反馈、评测故障和投稿审核用时。加上 `--paths-now` 可以核对当前选课进度。
- [网页自测](docs/editor.md#custom-case)支持在 CPU 练习里改一组输入和预期结果。函数题可分项填写或编辑 JSON。自测保存在私有提交历史中，随时可以回看，不计入正式成绩。
- 本地自测支持[中英文简报](docs/local-practice.md#explain)。在 `test` 后加 `--explain zh-hans` 或 `--explain en`，可以逐题查看通过数、首个失败样例和差异。默认仍输出 JSON。
- NumPy 公开样例答错时，形状一致的矩阵会指出[第一个超出容差的位置](docs/editor.md#matrix-feedback)。可以在做题页、成绩页或复查建议里展开附近的预期值。普通函数题的二维数值差异也支持这张表。
- 增加计算机视觉课程[从像素到边缘](docs/image-edges.md)。在互动教程里改一个像素，比较前后的特征图，再做四道 Python 题。已有安装可单独增补 `image-edges`。
- 互动教程翻页后直接定位到结果列表。跨页下载会标明包含的总课数。
- [中英文练习手册](docs/concept-map.md#practice-book)支持按路径阅读、操作离线实验和切换到共享同一道题的其他路径。断网也能查看公开样例、评分规则和分步提示，下载 Python、JavaScript 或 CUDA 起始代码。
- 新增强化学习入门路径[探测车的最后一天](docs/rover.md)。在互动实验里试试什么时候值得爬坡，再用三道 Python 练习算出每一步的最佳选择。已有题库可以单独增补 `rover`。
- 换卡失败后，如果原 GPU 评测进程在维护前就已退出，可以[单独恢复这个进程](docs/deployment/compose-postgres.md#resume-source-gpu)，再由原回退流程检查两类评测是否就绪。
- 从练习页打开[同一版题目的讨论](docs/community.md#find)，可以搜索公开文章、按版本提问、查找还没有公开回复的问题。题解标题在混合列表中默认收起，正文和评论保留代码缩进。
- 在题库里直接[收藏题目](docs/editor.md#bookmarks)，按评测状态、通过情况和草稿筛选收藏。在题面点收藏后，仍可继续写代码或撤销上一步输入。
- [私人笔记](docs/editor.md#notebook)可以搜索标题和正文。做题时在新标签页写笔记、查同一道题的旧笔记，回来后仍能继续编辑和撤销。
- Practice 支持[勾选多道题一起下载](docs/local-practice.md#exercise-pack)。解压后可以离线读题、看公开样例，在每题的起始文件里写代码。命令行 `test` 可以[一次检查多道 CPU 题](docs/local-practice.md#batch-test)，逐题列出首个失败样例。
- 新增[用 Python 写一个分页器](docs/virtual-memory.md)。在浏览器里逐步对照 FIFO 和 LRU，换一串页号再试。三道练习从地址转换讲到脏页写回，已有题库可单独增补。
- 在「我的学习」打开[练习日历](docs/editor.md#practice-calendar)，按日期查自己的正式成绩，直接对比同一版本改对前后的代码。
- 命令行 `copy-cases` 可以把公开样例另存为 JSON。改好后用 `test --cases` [只跑自己的用例](docs/local-practice.md#custom-cases)。用例保存在本机，去掉参数即可再跑公开样例。
- 编辑器可以[下载当前代码或整份练习包](docs/editor.md#files)，也可以预览并导入本地解法。练习包带有同一版本的题面和公开样例，解压后可直接交给命令行工具。
- 新增 [`practice_book`](docs/concept-map.md#practice-book) 命令，一次导出中英文练习目录、知识图和互动课堂。离线也能搜索题面，生成时可选填在线做题的站点地址。
- [知识图](docs/concept-map.md)从一个学习目标展开必要前置。可以沿不同分支找教程、挑练习，查看自己的通过记录，或把当前知识点选作学习计划的目标。新命令 `concept_preview` 可以[生成中英文离线知识图](docs/concept-map.md#offline)，断网也能阅读教程和题面。
- 新增中英文课程和工程项目[用 Python 写一个 HTTP 便签服务](docs/http-notes.md)。先在两个草稿窗口体验保存冲突，再分四步实现路由、读取、条件写入和连续请求。已有站点可以单独添加 `http-notes`。
- [学习计划](docs/coaching.md#plan-progress)支持搜索目标，在「我的学习」和成绩页继续下一题。计划里能打开通过记录，也能从错解回到复查建议。
- 增加[加权直线拟合实验](docs/interactive.md#fit)。可以调节最后一个点的误差，也可以把全部标准差翻倍，比较拟合直线、斜率标准误和卡方。支持中英离线下载，已有站点可单独添加 `fit-weights`。
- 在成绩页和练习记录中打开[复查建议](docs/coaching.md#review-steps)，看公开样例的差异、回到这次提交的代码，或先做一道相关练习。有同版通过记录时可以直接对比两份代码。无需配置 AI。
- 新增中英文课程和工程项目[用 Python 写一个 Mini Git](docs/mini-git.md)。先在网页上试试暂存后再编辑，用四道题实现暂存、比较、三方合并和提交记录回放。已有站点升级后可以单独添加 `mini-git`。

- 可以在浏览器里[下载一节互动教程或整组筛选结果](docs/interactive.md#offline)。保存为一个 HTML 文件，断网后也能操作示例和阅读推导。
- 在做题页[查看公开样例结果](docs/editor.md#run-in-editor)。运行时可以继续写代码，答错时直接对照差异。点「完整结果」能在新标签页查看这次运行的代码和记录。
- 通过项目题后，成绩页会显示[还可以做哪个阶段](projects/README.md#continue-a-project)。下次登录，在「我的学习」里就能接着做。全部完成后可以回看集成任务的代码和成绩。
- 新增[手写 Mini Transformer](docs/mini-transformer.md)双语路径和工程项目。四道 Python 题从因果注意力、层归一化讲到解码块和 KV 缓存。网页和离线课堂都可以切换因果掩码。已有站点可用 `mini-transformer` 单独增补这门课和项目。
- 新增双语课程[从两束光子到一张质量谱](docs/diphoton.md)。三道 Python 题共用 22 个合成事例，可以下载 CSV、改变信号区，查看本底和统计误差。已有站点升级后可以单独添加 `diphoton`。
- [反向传播实验](docs/tiny-network.md#batch)可以切换训练样本、逐项查看四个参数的梯度，并比较不同学习率下的预测和均方误差。
- 首页和 Learn 可以直接打开[互动教程](docs/interactive.md)，按领域和关联知识点查找示例。从互动列表进入时先显示操作区，从学习路径进入时先读正文。
- 用 [`lesson_preview`](docs/interactive.md#offline) 可以把随源码提供的六个互动示例和教程保存成一个 HTML 文件，断网后也能操作。
- 新增双语路径[从零训练一个小型神经网络](docs/tiny-network.md)。在网页上拨动两只开关，观察 ReLU 和输出权重怎样影响预测，再用三道 Python 题完成一轮训练。普通 CPU 站点也能做。
- 「跟踪一次 Attention 的形状」教程可以[调整查询向量](docs/acceptance-numpy-attention.md#weights)，观察权重和输出，逐步检查为什么给一行分数同时加上 1000 不会改变结果。
- [传感器项目和两项示例挑战](docs/localization.md#activity-text)新增英文版。题库筛选、阶段要求、任务说明和报名规则都能随界面切换语言。
- 维护者可以在已有站点[预览并添加课程或挑战](docs/deployment/README.md#add-lessons)。首次支持观测站动态规划和 2027 回归模型挑战，保留已有题目、译文和学习记录。
- 登录后可以[逐行对比同一题目版本的两份代码](docs/editor.md#source-diff)。在本题历史里任选两次运行或提交，也能从「通过后又失败」或 CUDA 计时页直接查看差异。页面可以标出空格和制表符，用 `CR`、`LF` 和 `CRLF` 区分行尾。
- 新建示例站点包含[2027 回归模型挑战](docs/challenges.md#first-regression)。活动页和「从描述数据到更新参数」教程都可以调整学习率，逐步查看权重、MAE 和 MSE。活动列表优先显示进行中的挑战。
- 「我的学习」可以[直接打开上次没做完的练习](docs/editor.md#resume-drafts)，也能查看这道题最近一次运行或提交。题库新增「未完成草稿」筛选，最近保存的排在前面。
- 新增[观测站里的动态规划](docs/observatory.md)。三道 Python 练习和三篇中英文教程从隔夜观测讲到网格路线计数和带权区间调度。可在地图上封路、切换最优路线，查看每格的最低运费和路线数。
- 评测暂停时，游客也可以在编辑器里[重新检查评测状态](docs/editor.md#recheck)，无需刷新页面。关闭 JavaScript 后可另开标签页查看，代码留在原页。
- 可以用 [`scripts/check_readiness.py`](docs/deployment/operations.md#check-readiness) 检查 CPU、GPU 或指定练习是否能接单。加上 [`--samples`](docs/deployment/operations.md#readiness-samples) 可连续检查，分别统计可用、暂不可用和无法确认的次数。
- PostgreSQL Compose 的[站点状态命令](docs/deployment/operations.md#cpu-recheck)会显示最近一次 CPU 空闲复查的开始或通过时间，方便确认评测进程是否按时完成复查。
- [双账号 CUDA 验收](docs/deployment/gpu.md#cuda-practice-resume)支持用 `--resume` 继续已确认任务编号的检查。工具会先从原账号读回成绩，只提交余下的用例。
- 练习题库可以按[评测状态](docs/challenges.md#practice-readiness)筛选。点「取消评测状态筛选」可以保留关键词、标签和其他条件，继续查看暂时无法评测的题。
- PostgreSQL Compose 维护者可以[按时间查日志](docs/deployment/operations.md#log-history)。`--history` 显示每个服务最早和最晚的可读记录，`--window` 统计指定时段的行数，两者都不显示日志正文。
- 在练习页先写代码再登录时，可以[在原标签页确认账号并保存草稿](docs/editor.md#guest-draft)。遇到不同的已保存版本，可以先查看内容，再决定是否替换。
- 从加密备份恢复 PostgreSQL Compose 站点时，可以用 [`--rotate-secrets`](docs/deployment/compose-postgres.md#rotate-secrets) 更换数据库、应用和本地辅导凭据。学员需要用原密码重新登录。普通迁机默认保留会话。
- PostgreSQL Compose 的加密备份支持[把 SHA-256 另存到单独的目录](docs/deployment/compose-postgres.md#backup-checksums)。服务日志轮换后，仍能用原来的记录核对最新备份或指定日期的历史备份。
- 在已部署的 PostgreSQL Compose 站点上，可以查看各服务的[日志设置来源和实际容量上限](docs/deployment/operations.md#container-logs)，也可以用断网临时容器验证旧记录会按预期淘汰。
- 维护者可以在临时 HTTPS 站点[对比 6 人和 12 人同时交作业](docs/deployment/validation.md#capacity)时的网页响应、排队时间和最后一份成绩的等待时间。
- PostgreSQL Compose 升级演练可以用 [`stage --require-unchanged-data`](docs/deployment/compose-postgres.md#unchanged-data) 核对每一行数据、列定义和序列，适用于预计数据库内容不变的版本。
- 公开样例答错时，可以在[成绩页对照预期和实际结果](docs/editor.md#answer-feedback)。Python 和 JavaScript 函数、Python 完整程序能标出首处差异，类练习能定位到具体调用。本人查询成绩或导出数据时也能读到这些提示。
- 正确的 CUDA 正式提交可以[逐批查看用时](docs/editor.md#practice-history)。比较两次成绩时，两列使用同一刻度，代码完全相同会有提示。各批用时只有本人能查看。
- 新建单卡测试站后，可以用[双账号检查](docs/deployment/gpu.md#cuda-practice)复验 CUDA 正误判定、学习记录、私有代码和手机草稿。命令会实际运行 13 次评测。
- PostgreSQL Compose 增加[站点状态命令](docs/deployment/operations.md#compose-status)。一次查询即可查看各服务的运行状态、CPU 和 GPU 自检记录、接单情况和队列长度。共享主机还可以[查看本站选用的显卡、各卡上的进程占用和 Slurm 分配](docs/deployment/operations.md#gpu-occupancy)。
- 自部署站点可以用[只读浏览检查](docs/deployment/operations.md#catalog-timing)比较升级前后的页面响应时间，分别查看各页面和两种语言的统计。在独立的本机测试站，还可以[模拟 8 人同时打开题目](docs/deployment/operations.md#local-bursts)。
- [做题页](docs/editor.md#workspace)可以拖动分隔条调整宽度、放大编辑器和切换自动换行。手机上能直接在题面与代码之间跳转。
- [练习回顾](docs/coaching.md#practice-review)可以按学习目标、领域或知识点筛选，找出通过后又失败、超过 30 天未练或已经改版的题目，直接打开当时的代码和成绩。
- 初次安装或从备份恢复的 PostgreSQL Compose 站点可以提前[登记 NFS 上的配置目录](docs/deployment/compose-postgres.md#backup-source)。主机重启后，定时任务能核对重新挂载的共享并继续备份，无需先升级或换卡。
- 登录后可以从领域、知识点或个人学习统计打开[我的练习记录](docs/editor.md#subject-records)，按当前版本的进度筛题，查看最近一次通过和未通过的提交。
- PostgreSQL Compose 支持[每日加密备份](docs/deployment/compose-postgres.md#scheduled-backups)。维护者可以检查最新备份是否过期、[按站点时区查找缺失日期和损坏文件](docs/deployment/compose-postgres.md#backup-history)，或在另一套 Docker 引擎上解密并启动数据库副本。提前[登记备份来源](docs/deployment/compose-postgres.md#backup-source)后，原站点重启 Docker 也能继续备份。已有站点需自行启用定时器。
- Learn 和 Practice 提供中英文知识导航、教程、学习路径和题库筛选。练习、项目、挑战和课程可以从题面打开[前置知识](docs/editor.md#prerequisites)。
- 加入[学习路径](docs/editor.md#continuing-paths)后，可以从「我的学习」或正式通过后的成绩页继续做下一题，也可以先读相关教程。手机上的提交历史按条显示，题目、结果和时间都可以直接查看。
- [浏览器编辑器](docs/editor.md)支持 Python、JavaScript 和 CUDA 的语法高亮、补全、格式化、检查和快捷键。也可以[在本机编辑和提交](docs/local-practice.md)。
- CPU 评测支持函数、完整程序、类与 API、模型训练、加权拟合、工具调用和 NumPy 数值练习。启用单卡 CUDA 后，可提交向量加法和矩阵乘法，并比较两次正确提交的计时。
- 支持私有草稿与笔记、学习计划、可选 AI 辅导、社区审核、组织课程、工程项目和限时挑战。用户可以逐条公开或撤回作品与成绩。
- 在部署主机运行 [`start_compose.py packages`](docs/deployment/compose-postgres.md#选哪个包)，可直接查到适用的 CPU 包和单卡包、存放目录和清单校验值。
- 提供 SQLite Compose、PostgreSQL Compose 和 HTTPS 发布协调器。PostgreSQL Compose 可以[更换显卡](docs/deployment/compose-postgres.md#switch-gpu)、等待设备空闲，或在 Web 和 CPU 继续服务时[恢复原 GPU 评测进程](docs/deployment/compose-postgres.md#idle-worker-restart)。
- PostgreSQL Compose 的 `recover-gpu` 新增可选参数 `--wait-ready 秒数`。需要确认站点能接收 CUDA 提交时使用。省略它仍会在确认容器运行后立即返回。
- 支持[从加密备份重建 PostgreSQL Compose 站点](docs/deployment/compose-postgres.md#site-from-backup)。在空引擎上保留原有账号、草稿与成绩，可以更换镜像存储或为接收端重新选择显卡。

### Changed

- [更换显卡](docs/deployment/compose-postgres.md#switch-gpu)前，可用 `switch-gpu --gpu 1 --check-only` 检查占用和旧设备记录。遇到无法接续的旧环境，换卡命令会在停站前返回原因。
- [在线恢复 GPU 评测](docs/deployment/compose-postgres.md#idle-worker-restart)时，`--wait-ready` 会显示正在等待调度器、显卡空闲还是网页接单，以及当前阶段的剩余时间。
- PostgreSQL Compose 的 CPU 和单卡推荐包更新到 `c6a0ce3`。新站有 60 道题、18 条学习路径和 13 个互动示例。升级后，原有 CPU 题就能用网页自测。使用 56 题目录的站点可以[单独补上图像处理课](docs/deployment/README.md#add-lessons)。
- [目录计时](docs/deployment/operations.md#catalog-timing)只依赖 Python 标准库。可以从另一台电脑运行，无需安装 PostgreSQL 驱动和部署工具。
- 使用 GitHub 部署工作流时，先在部署主机[更新控制器和发布入口](docs/deployment/ci.md#installed-runner)。新版会逐字核对默认分支与启用开关，`status` 和 `recover` 误填发布摘要或勾选初始题库时会停止。直接操作主机和使用 Compose 的站点无需更改配置。
- [CUDA 批次计时](docs/editor.md#practice-history)采用 `cuda-session-v2`。每批计时前等待 100 毫秒，减少 CPU 限流引起的波动。一次正确提交共增加约 0.7 秒等待。旧成绩按原规则保留，新旧版本分别比较和排名。
- [做题页](docs/editor.md#workspace)在电脑上默认用约七成宽度显示代码。宽屏把额度和提交按钮放在同一栏，手机把「查看题目」放进编辑工具栏，减少上下滚动。保留已有的分栏偏好，双击分隔条即可使用新比例。
- 持续运行的 WASI 评测服务会在[空闲时逐项复查](docs/deployment/operations.md#cpu-recheck)。在记录到期前完成全部检查，站点就不用每天为自检暂停 CPU 评测。
- **部署脚本兼容性变更**。协调器的 [`deploy.py status`](docs/deployment/production.md#deployment-status) 遇到缺失的状态目录、锁或部署记录时返回非零退出码，查询不会创建文件。原先用空目录检查 runner 的脚本，请改为查询已初始化的独立测试站。
- SQLite Compose 的 Web、CPU 评测和本地辅导，以及使用新版模板初装的 PostgreSQL 与辅导服务，都有明确的[容器日志轮换上限](docs/deployment/operations.md#container-logs)。已有 PostgreSQL 站点升级应用时保留初装配置。
- 打开 CUDA 矩阵乘法题时，同一个测试用例中相同的行列组合只计算一次。所有预期值仍会逐项核对。
- 小窗口做题时，社区和项目等入口收进「更多」。英文手机页面用较短的 Run 和 Submit 按钮，给代码多留一行空间。放大编辑器后仍可查看 CUDA 字节数和可用额度。
- 手机上保留 Learn、Practice 和「我的学习」或「登录」，其他入口放在「更多」里。菜单无需等待语言脚本加载，关闭 JavaScript 后所有入口直接显示。
- 学习统计一次读取同类译文，打开页面时无需逐题生成样例。手机上按行展示领域和知识点的进度。
- 默认 Compose 在 `0.0.0.0:8000` 提供服务。只允许本机访问时，设置 `PRAXIMESH_BIND=127.0.0.1`。
- 新构建的半核评测容器须在五秒内完成创建检查、十秒内确认入口就绪，两项时限从同一时刻开始计算。已安装的旧镜像沿用原时限。
- [部署指南](docs/deployment/README.md)集中说明各方案的主机要求、权限、数据库和备份位置。[文档首页](docs/README.md)将使用指南、设计决定和验收记录分别编排。

### Fixed

- 在发布包验收期间正常终止进程时，工具会清理本轮的测试容器、网络和数据库卷，保留已生成的诊断日志。
- 在 320 像素宽的英文做题页，运行「只累加正数」的错解后，可以直接看全[预期值、返回值和样例说明](docs/acceptance-editor.md#run-in-editor)。
- [离线练习手册](docs/concept-map.md#practice-book)可以直接搜命令行使用的题目 ID，中英文题面都能复制同一个 ID。

- 目标关联的练习超过 24 道时，热身题可能挤掉目标题。新计划会先为每个有合适练习的目标留出位置，已有题单保持原样。
- 双光子课程的质量谱在手机上错开相邻的刻度。英文表头可以换行，避免质量区间和计数两列挤在一起。
- 恢复已有 PostgreSQL Compose 站点的管理工具兼容性。添加课程的命令独立传递预览结果，保留原站初始化程序的文件摘要。
- [接单检查](docs/deployment/operations.md#check-readiness)和[目录计时](docs/deployment/operations.md#catalog-timing)会核对服务器声明的响应长度。即使收到的部分恰好能解析，也不会把提前断开的响应计为成功。
- 修复 PostgreSQL Compose [站点状态](docs/deployment/operations.md#gpu-refresh)在两路日志交错时漏计 GPU 自检进度的问题。现在还可以查看最近一轮到期自检的开始和就绪时间。
- 修复 CUDA 提交偶尔通过所有用例却没有计入学习进度的问题。评测器查队列时，刚创建的任务可能晚于本轮记录的开始时间。现在这类任务会留到下一轮领取。[故障和复验](docs/acceptance-g4.md#claim-time)
- CUDA 新任务只交给使用当前计时规则的评测进程。[旧成绩](docs/adr/033-gpu-admission-and-drain.md)仍按提交时的规则读取。
- Learn 和 Practice 的搜索框与同排下拉框上下对齐。搜索框能显示完整提示，英文题库的默认筛选项在窄屏上也能读全。
- 网页保存草稿、运行样例或提交评测时，如果等了 15 秒还没收到完整确认，按钮会恢复可用。继续输入的内容不会丢失，迟到的回复也不会让页面突然跳转。
- 网页运行样例或提交评测后没收到响应，可以用原代码在原页面[重试同一次操作](docs/editor.md#submission-retry)，不会重复预留额度。等待期间继续输入时，可以在新标签页查看刚才的结果。
- 修复 TLS 代理后短暂空闲再提交时可能出现的 [HTTP 502](docs/deployment/operations.md#post-reset)。更新后的 Web 服务在响应后关闭与代理的内部连接，浏览器仍可复用 HTTPS 连接。
- [个人成绩页](docs/editor.md#submission-timing)分别显示排队、评测处理和入队到完成的时间。修正了 CPU 题把用例累计耗时标成总等待时间的错误。
- 从旧标签页保存、运行或提交时，遇到另一处保存的新草稿会先[提示对照两份代码](docs/editor.md#draft-conflicts)。可以继续编辑并确认替换。冲突不会占用评测额度。
- PostgreSQL Compose 查询和维护命令会分别提示 Docker 引擎或 socket 变化，方便在重启后[定位问题](docs/deployment/operations.md#compose-status)。
- 窗口变窄或变矮时，刚打开的「更多」菜单会保持展开。按 Tab 可以进入第一个链接。
- 修复笔记本上浏览器可用高度较小时，做题页底部按钮落到窗口外的问题。[在较矮的窗口中](docs/acceptance-editor.md#laptop)，可以从「工具」展开编辑命令，看到更多代码。
- 成绩页只显示一次最终评测结论，保留排队超时的说明。手机上 CUDA 计时的数值和单位会显示在同一行。
- [使用 containerd 的本地辅导服务](docs/deployment/compose-postgres.md#tutor-platform)在 Docker 记录的是镜像索引、Compose 记录的是平台清单时，也能核对原镜像并继续维护。已有站点无需为此重建容器。
- PostgreSQL Compose 使用代理构建本地 AI 时，新建容器只登记站点自己的配置文件，便于后续维护。启动结果可以直接按 JSON 读取。[旧站点的检查方法](docs/deployment/compose-postgres.md#proxy-source)
- 在[放大的编辑器](docs/editor.md#workspace)里写长代码时，窗口变矮后仍能看到当前行。手动滚去读其他行时，编辑器也会保留阅读位置。
- 使用 NFS 保存安装配置的 PostgreSQL Compose 站点，在主机重启、挂载设备号变化后，可以凭[原维护记录和备份登记](docs/deployment/compose-postgres.md#nfs-backup)继续创建加密备份。
- [GPU 镜像的无设备检查](docs/deployment/container-gpu-worker.md#测试数据库创建超时)会为首次创建 PostgreSQL 测试容器预留更多时间。即使创建响应丢失，也能核对并清理稍后才出现的容器。
- 关闭 JavaScript 后，遇到评测暂停、额度不足或操作过于频繁时，编辑框会保留刚输入的代码。题目改版或下线时可以复制[尚未保存的代码](docs/editor.md#评测或编辑器暂时不可用时)。
- 缺少解释器版本号的旧 WASI 成绩现在可以打开和导出。结果页只显示原记录中能找到的版本信息和运行包摘要。
- 从历史提交打开原代码时保留后来保存的草稿。网页和命令行提交多行代码时保留换行，CUDA 在提交前检查 UTF-8 字节数。
- 结果页短暂断线后可以继续查询原任务。独立 Compose 的评测进程离线时，已超时的任务也能结束并显示平台故障。
- 英文题库只有一道匹配题目时显示正确的数量。工程项目页继续使用原有的英文评分标题。

### Security

- 将 Django 使用的 sqlparse 从 0.6.0 更新到 0.6.1。[上游公告](https://github.com/andialbrecht/sqlparse/security/advisories/GHSA-xmww-55xg-h3vc)涉及 PHP 代码生成。PraxiMesh 源码中未发现对该功能的调用。已有安装随[应用升级](docs/deployment/compose-postgres.md#apply-release)更新依赖。
- Django 升级至 5.2.20。使用旧发布包的站点需要[安排升级](docs/deployment/compose-postgres.md#apply-release)。详见[依赖审计和升级记录](docs/acceptance-compose-postgres.md#django-5220-package)。

[Unreleased]: https://github.com/laf070810/PraxiMesh/commits/main/
