# 需求进度

更新于 2027-01-01。项目目前提供自部署版本。默认目录含[观测站里的动态规划](observatory.md)、[从零训练一个小型神经网络](tiny-network.md)、[双光子质量谱](diphoton.md)、[手写 Mini Transformer](mini-transformer.md)、[用 Python 写一个 Mini Git](mini-git.md)、[HTTP 便签服务](http-notes.md)、[虚拟内存](virtual-memory.md)、[探测车的最后一天](rover.md)和[从像素到边缘](image-edges.md)，共 151 个双语知识节点和 60 道题。PostgreSQL Compose 的 CPU 和单卡推荐包都使用 [`c6a0ce3`](acceptance-compose-postgres.md#web-cases-package)，提供同样的 18 条路径和 13 个互动示例。[新站内容对照](deployment/README.md#catalog-versions) · [按镜像存储和评测类型选包](acceptance-compose-postgres.md#current-package)

1 月 1 日，常驻站点从 [`7f0d408`](acceptance-compose-postgres.md#guest-status-upgrade) 直接升级到 [`d4b6509` 并补齐 46 道题](acceptance-compose-postgres.md#classroom-upgrade)。CPU 和 CUDA 均通过了正确答案和错解的判分检查。升级前后的两份加密备份已在另一套引擎中恢复。此前[重装主机后的恢复](acceptance-compose-postgres.md#reinstalled-host)还验证了更换服务凭据、本地辅导、学员重新登录和继续提交。共享显卡被其他作业占用时，站点会[暂停 CUDA 评测](deployment/compose-postgres.md#idle-worker-restart)。

在独立的 PostgreSQL CPU 站点分别演练了[从 46 题升级到 56 题](acceptance-compose-postgres.md#rover-upgrade)和[从 56 题升级到 60 题](acceptance-compose-postgres.md#web-cases-upgrade)。两次都用原会话核对了正式成绩与后来另存的草稿。升级到 `c6a0ce3` 后，原题可以直接自测，图像处理课按需添加。

[产品需求](../PRD.md) · [推荐版本与实测范围](acceptance-compose-postgres.md#current-package) · [八个验收场景](#scenarios) · [待验证事项](#remaining-gates) · [历次验证](history.md) · [开发阶段对照](plan.md)

## 功能要求

| 需求 | 目标 | 已验证的结果 |
| --- | --- | --- |
| R-01–04 知识、题库、教程、路径 | 稳定身份、跨领域关系、搜索/筛选、独立访问与双向链接、自由跳转 | 可以生成[中英文练习手册](concept-map.md#practice-book)，把可筛选的题面、知识图、互动课和 18 条学习路径放进一个 ZIP。可[断网按路径阅读和跳题](acceptance-editor.md#offline-paths)，也能[查看公开样例和下载起始代码](acceptance-editor.md#handbook-examples)。Learn 支持中英文检索、跨领域与类型组合筛选及独立教程访问。源码版的[知识图](concept-map.md)按目标展开各层必要前置，单列建议前置、相关概念和后续用途。[手机和离线检查](acceptance-editor.md#concept-map)覆盖双语导航、公开题面和关闭脚本时的阅读。源码和固定版均可[下载所选的互动教程](interactive.md#offline)，断网后操作示例。Practice 支持精确标签与关键词、语言及资源条件组合。还可以按[评测状态](challenges.md#practice-readiness)选题，暂停接单时仍能读题和保存草稿。共享知识点撤回后，其他题库的教程和练习仍可独立访问。按原类型重新发布后恢复双向链接。[检索用法](challenges.md#按实际环境选题) · [跨包引用与撤回](content.md#组织投稿的题库) |
| R-05 账号与隐私 | 登录、恢复、私有数据、导出与删除 | 通过了跨账号权限、导出和删除检查。在 HTTPS 站点和数据库升级前后也核对了可见范围。 |
| R-06–07 编程练习 | 编辑、草稿、公开运行、正式提交、历史记录及故障分类 | 用[网页自测](editor.md#custom-case)试一组自己的输入和预期结果，记录仅本人可见。用[练习日历](editor.md#practice-calendar)按日查成绩，找到当月改对的代码。当前源码还可以[按方式、状态或结果和月份筛选提交历史](editor.md#submission-filters)。[提交历史检查](acceptance-editor.md#submission-filters)覆盖跨月排队、翻页和旧版题目。推荐版已包含[公开样例的错解提示](editor.md#answer-feedback)。WASI 测试覆盖 Python、JavaScript、完整程序和类练习，另有 [NumPy 结果的形状反馈](acceptance-numpy-attention.md)。拖动分隔条、放大或还原编辑区时，未保存的代码和撤销记录都保留。[桌面与手机实测](acceptance-editor.md#writing-space) |
| R-08 初始内容质量 | 每题独立契约、参考解、针对性错解、边界用例与隔离验证 | 默认目录按摘要锁定 60 道题、554 个用例和对应版本。各课程共收录 231 份针对性错解。[分课程统计与复验方法](content.md#reference-review) · [图像处理四题](content.md#image-edges-review) · [原有 CPU 题的 WASI 复验](acceptance-editor.md#answer-feedback) · [NumPy 判分](acceptance-numpy-attention.md) · [解码器缓存](content.md#decoder-review) · [单卡验收](acceptance-compose-postgres.md#results-cuda) |
| R-09 交付与运维 | 容器、锁定制品、CI/CD、TLS、健康监控、备份恢复、目标环境验收 | 已在两种 Docker 存储上验证 CPU、单卡 CUDA、本地辅导、[启动进度与排队查询](acceptance-compose-postgres.md#logs-status)。从 PostgreSQL 和 SQLite 备份恢复后，原账号都能继续做题。源码版已在[提前触发 WASI 复查](acceptance-compose-postgres.md#idle-recheck)时验证正式提交。常驻站点已完成[单卡恢复和原地址升级](acceptance-compose-postgres.md#results-upgrade)。远程部署 runner 仍待验收。[当前版本](acceptance-compose-postgres.md#current-package) · [恢复后重新判题](acceptance-compose-postgres.md#restored-site) · [托管 CI](acceptance-hosted-ci.md) |
| R-10 文档与设计 | 说明用法、设计理由和维护流程 | [文档首页](README.md)按任务导航。[部署指南](deployment/README.md)集中说明安装与维护。已验证空环境初始化、页面访问和旧发布包兼容性。 |
| R-11 学习体验 | 多条路径、丰富题库、收藏、私有笔记、领域/概念证据与复习建议 | 源码版可以[按题型和难度查看练习分布](editor.md#practice-coverage)，从本人同一版本的最近成绩[对比改动](acceptance-editor.md#practice-coverage)。支持[按评测状态、通过情况和草稿筛选收藏](acceptance-editor.md#bookmarks)，也能在题面和知识页[查自己的相关笔记](editor.md#notebook)。可以[从最近保存的草稿继续练习](editor.md#resume-drafts)，也可以在题库里筛选未完成草稿。[手机和账号权限检查](acceptance-editor.md#resume-drafts)覆盖了旧链接和关闭脚本的页面。可以[按领域或知识点查看每道练习的最近通过和错误记录](editor.md#subject-records)。推荐版本可以从[已加入的路径继续练习](editor.md#continuing-paths)。多条路径分别显示进度。学习记录、辅导页与题库按知识点标注的领域统计题目，同一领域内按题目去重。已用积分和点积的正式成绩核对中英文统计。[自部署验收](acceptance-compose-postgres.md#current-package) |
| R-12 编程语言和工程练习 | 多种语言、完整程序、库和工程项目共用同一套版本与评测规则 | [HTTP 便签服务](http-notes.md)用三个函数和一个有状态的对象组合四个阶段。[Mini Git](content.md#mini-git-review)用文件快照练习版本管理。[手写 Mini Transformer](mini-transformer.md)，从注意力和层归一化走到带缓存的推理。JavaScript 函数、Python 完整程序和传感器项目通过应用和镜像检查。[类和 API 练习](acceptance-e.md)还在 WASI、PostgreSQL、HTTPS 和固定镜像上验证过。 |
| R-13 社区、榜单与活动 | 题解、讨论、评论、按版本反馈、举报、审核、申诉、撤回、成就与挑战 | 可以[搜索公开讨论](community.md#find)、按题目版本提问和筛选未回复的问题。[审核与撤回实测](acceptance-editor.md#public-discussions)覆盖提问、评论和题解。默认活动包含[2027 回归模型挑战](challenges.md#first-regression)。[社区功能](acceptance-b1.md)、[题目反馈](acceptance-f.md)和[挑战](acceptance-d.md)均完成相应版本的检查。两道 CUDA 题用两个账号验证逐条公开、按版本和环境分榜以及撤回。中英页面各检查了四种宽度。 |
| R-14 中英体验 | 界面切换、内容翻译、缺失回退、稳定 ID 与权限一致 | 默认目录的 151 个节点与 60 道题均有精确版本英文内容。[四个工程项目和两项示例挑战](localization.md#activity-text)有对应修订的英文说明，缺少译文的自建活动仍展示原文。已覆盖中英检索、手机 CUDA 路径和题面、草稿及语言切换。 |
| R-15 工程项目和本地练习 | 分阶段记录进度，支持本地样例和带令牌的提交 | 在浏览器和命令行都能完成四阶段项目。可以[从题库选题下载](local-practice.md#exercise-pack)，再[用一条命令检查多道 CPU 题](local-practice.md#batch-test)。[下载和离线阅读检查](acceptance-editor.md#exercise-pack)覆盖中英文和禁用脚本的使用方式。也支持[在网页和本地之间传递代码](editor.md#files)，用 `test --cases` [单独检查自己的用例](local-practice.md#custom-cases)。可以从成绩页和「我的学习」[继续项目](adr/165-continue-projects.md)。同一请求重试只记录一次。[本地 CUDA 工具](local-practice.md)已验证无显卡编译、中断恢复和[单卡公开样例](acceptance-gpu0-startup.md)。正式成绩由站点评测进程判定。 |
| R-16 专业评测 | GPU、机器学习、科学计算与工具调用，记录可比较的环境和指标 | 三类 CPU 练习已在 WASI 验证指标、租约、预约和学习进度。两份 `c6a0ce3` 四镜像包各完成了[15 次单卡评测](acceptance-compose-postgres.md#web-cases-cuda)，重试返回原任务。常驻站点验证了[更换显卡](acceptance-compose-postgres.md#switch-gpu)和[同卡升级](acceptance-compose-postgres.md#django-5220-cutover)。 |
| R-17 生态 | 自愿公开主页/作品、博客、组织课程和角色、第三方题库来源/命名空间/审核/版本/撤回 | 在经典 Docker 和 containerd 的 `b72f465` CPU 包上，学员都能搜索并提交组织投稿题。同一错解公开运行通过 2/2，正式提交通过 4/6 并判错，参考实现正式通过 6/6。撤回后题库移除该题，学员仍可核对三次私有记录的源码和成绩。[组织投稿与重放](content.md#组织投稿的题库) · [课程、博客与角色验收](acceptance-c.md) |
| R-18 学习辅导 | 分层提示、诊断、复习建议、私有计划与可选 AI | [练习回顾](acceptance-editor.md#practice-review)可按学习目标、领域和知识点筛选。可以[搜索目标并继续学习计划](coaching.md#plan-progress)，按[计划创建后的正式成绩](acceptance-editor.md#plan-progress)更新进度。[复查建议](coaching.md#review-steps)能从一次错解跳转到原代码、同版对比、相关教程或前置练习。AI 默认关闭。启用[本地模型](deployment/ai.md)后，学员可在发送前核对内容。 |

<a id="scenarios"></a>

## PRD 的八个验收场景

| 场景 | 已实际验证的行为 |
| --- | --- |
| AC-01 游客导航 | 在 `7f9fa77` 的手机和桌面浏览器上，中英文访客均可从首页的数学或机器学习领域进入同一个「向量与点积」知识点，经教程打开点积练习，再返回原知识点。[学习流程](acceptance.md) · [双语目录验收](acceptance-compose-postgres.md#complete-catalog-package) |
| AC-02 自由学习路径 | 可以先做题再加入路径，也可以在路径里跳过教程。[动态规划路径](content.md#observatory-review)实测了先通过第三题，再从第一题继续。四个推荐发布包的浏览器检查覆盖了公开运行、错解、正式通过和从成绩页打开下一题。题目改版后，旧成绩保留在历史中，路径按当前版本重新计算。[路径进度规则](adr/119-continue-learning-paths.md) · [从成绩页继续学习](acceptance-editor.md#continuing-paths) |
| AC-03 直接练习 | 可以筛选 NumPy Attention，查看数值反馈，再从题目进入形状教程并返回。两种存储的 [`f0f9aa9` CPU 站点](acceptance-compose-postgres.md#practice-package)均复查了中英文筛选栏和 32 种编辑布局。在 1366 × 768 的窗口中能并排读题和写 94 列代码。手机点「写代码」可跳到通栏编辑区，普通和放大模式都能在[模拟软键盘弹出后看到当前行和操作按钮](acceptance-editor.md#writing-space)。[NumPy 做题验收](acceptance-numpy-attention.md) · [英文 CUDA 题](acceptance-editor.md#compact-cuda) |
| AC-04 真实判题 | 两种存储的 `61692c5` 站点共完成了 [30 次单卡评测](acceptance-compose-postgres.md#rover-cuda)，核对了参考解、错解、重复提交、源码字节上限和断线重试后的 GPU 用量。`6985915` 的五份 Python 程序分别判为答案错误、语法错误、运行错误、超时和通过。较早的单卡平台故障也保留了原记录，恢复后可以继续提交。[恢复后的判题结果](acceptance-compose-postgres.md#recover-gpu-ready) · [平台故障与原始成绩](acceptance-compose-postgres.md#readiness-package) |
| AC-05 账户与隐私 | 本人的代码和草稿可读回，其他账号无法读取同一提交。自愿分享另行确认，可撤回。历史提交编辑器覆盖未登录、跨账号、题目修订和下线。[编辑器隐私验收](acceptance-editor.md#submission-source) · [成绩分享与撤回](sharing.md) |
| AC-06 内容质量与迭代 | 当前目录检查了 151 个节点、60 道题的引用与必要前置关系。导入观测站内容前后的旧节点和题目版本均一致。2026-12-01 的内容、学习记录和组织题库回归共 100 项通过，包含拒绝无效修订、旧题版本保留、组织独立审核与撤回。各门课的参考解和针对性错解的验证范围见 R-08。[内容维护](content.md) · [组织题库验收](acceptance-c.md) |
| AC-07 新环境交付与维护 | 已在[重装后的主机](acceptance-compose-postgres.md#reinstalled-host)从备份重建站点、更换服务凭据、检查评测和日志轮换。临时 HTTPS 站点换证后，维护页和活动站点都能用新证书连接。GitHub 托管 CI 已运行。专用部署 runner 的远程派单、长期备份保留和公开域名下的证书续期仍待现场验收。[证书续期](deployment/production.md#external-tls-renewal) · [后续条件](#remaining-gates) |
| AC-08 扩展题型 | NumPy 数值题和 CUDA 设备函数共用原有账户、题库、提交历史和进度。数值题核对数组形状和误差。CUDA 题逐例核对结果，只在同一版本和环境下比较批次往返时间。[数值题验收](acceptance-numpy-attention.md) · [单卡计时和学习记录](acceptance-compose-postgres.md#practice-records-package) |

<a id="remaining-gates"></a>

## 自部署交付与后续验收

| 后续事项 | 已验证的部分 | 还需要的条件 |
| --- | --- | --- |
| GitHub 部署 runner 与 CD（R-09） | [预装入口](acceptance-hosted-ci.md#installed-runner)在临时 HTTPS 站点执行了 `status`、`apply` 和 `recover`。已核对初装、迁移失败、切换前后中断及评测进程重启。演练使用模拟的工作流输入。 | 在受信运维仓库配置默认分支保护和部署环境，使用专用 CPU 节点验证 GitHub 远程派发这三个操作。[接入指南](deployment/ci.md) |
| 长期目标站点（§8.2、AC-07） | [12 月 12 日至 31 日的 56 份备份](acceptance-compose-postgres.md#backup-calendar-december)覆盖 19 个日历日，28 日缺少归档。已在独立引擎上恢复 31 日的五份备份和[多个历史日期的备份](acceptance-compose-postgres.md#saved-checksums)。运行满一天后，[六个服务的升级日志](acceptance-compose-postgres.md#site-log-history)仍可读取。回环 HTTPS 站点另测了[16 人浏览、12 人同时提交](acceptance-hosted-ci.md#retry-bursts)。 | [延时查询](acceptance-compose-postgres.md#session-observation)时仍有三个会话。还需观察全部注销后的服务、长期负载、日常流量下的日志保留时长与长期备份保留。若公开运营，还需在实际域名验证证书续期。 |
| 公开运营、许可与安全联系（§13） | 维护者选择先交付自部署版本。代码、内容和第三方材料的现状见[许可说明](../LICENSES.md)与[安全联系](../SECURITY.md)。 | 维护者确定代码与内容授权、私密报告渠道及负责人。若公开运营，还需确定域名、资源、治理和隐私政策。 |

### 学习效果与反馈

按 PRD §11，维护者可用源码版生成[全站学习月报](deployment/operations.md#learning-report)。按 UTC 月份核对回访、同版重试和改对、公开题目反馈、评测故障与组织投稿审核用时。选课进度可另行统计，反映当前题库。已用合成记录核对统计口径，真实课程的学习效果还需在投入使用后观察。

### 常驻站点与临时站点

R-01–04、R-11 与 AC-01–03 的源码版提供 13 篇互动教程。[图像滤波实验](image-edges.md)可以改动一个像素，比较不同方向和步幅的响应。[探测车实验](rover.md)可以改变爬坡成功率，对照每个起点在不同剩余天数下的最优动作。[分页实验](virtual-memory.md)并排回放同一串页号，比较 FIFO 和 LRU 在不同容量下的缺页次数。[便签实验](http-notes.md)可以用两个独立草稿重现一次保存冲突，读回新版本再手动合并。[加权拟合实验](interactive.md#fit)展示单点误差和整体尺度对拟合直线及斜率标准误的不同影响。在[暂存区演示](mini-git.md)里能区分空文件和已删除的文件。读者可以从首页按关联知识点找到[反向传播示例](tiny-network.md#batch)和[因果掩码](mini-transformer.md#mask)，切换样本或遮住未来位置，再看预测怎样变化。随源码提供的教程也能[保存为离线 HTML](interactive.md#offline)。站点和离线文件共用演示代码。正式提交仍在站点完成。[实现与范围](adr/163-shared-tutorial-examples.md)

R-01–04 和 AC-01 的源码版 Learn 可以[集中浏览互动教程](interactive.md)。各站按已发布的教程版本显示可操作的示例。改版后，旧示例会从检索入口和正文一同撤下。[筛选与版本规则](adr/161-discover-interactive-tutorials.md) · [手机与桌面检查](acceptance-editor.md#interactive-tutorials)

R-01–04 的[注意力机制教程](acceptance-numpy-attention.md#weights)在源码版支持逐步查看分数、权重和输出。它沿用原教程和 NumPy 练习，游客无需登录或启动评测即可操作。

R-07 和 AC-03 的[游客评测状态重查](acceptance-editor.md#guest-readiness)已在[`7f0d408` 的四个包](acceptance-compose-postgres.md#guest-status-package)上验证。未登录时可以在原标签页确认 NumPy 或 CUDA 评测恢复，保留未保存的输入和撤销记录。常驻站点已在[升级后](acceptance-compose-postgres.md#guest-status-upgrade)检查中英文游客页面。

R-09 与 AC-07 的[接单监控](acceptance-compose-postgres.md#readiness-monitor)已在常驻站点验证。1 月 1 日在 [`7f0d408` 原站恢复单卡评测](acceptance-compose-postgres.md#guest-status-restart)，通过 24 项自检后，两道 CUDA 题短暂恢复接单。原卡上出现另一个计算进程，GPU 评测进程随后退出。复查时普通 CPU 和 NumPy 仍可提交。[连续检查](acceptance-compose-postgres.md#readiness-samples)在独立 WASI 站点上记录了中途两轮暂停，即使最后恢复，汇总仍能反映这次中断。

R-09 与 AC-07 的[常驻站点实测](acceptance-compose-postgres.md#overnight-recheck)覆盖 140 项 CPU 空闲复查和 24 项 GPU 到期自检。CPU 在 258 次采样中都能接单。CUDA 自检耗时 12 分 25 秒，随后自动恢复。另用两种 Docker 日志驱动重放了[CPU 复查记录](acceptance-compose-postgres.md#recheck-status)和 [GPU 自检进度](acceptance-compose-postgres.md#gpu-refresh-status)。

R-02、R-07 和 AC-03 的[评测状态检查](acceptance-editor.md#practice-readiness)覆盖中英文题库、NumPy 暂停与恢复，以及真实 CPU 进程离线后的题目和草稿。两个单卡站点另查了[GPU 离线时的 CPU 评测、草稿和恢复后的原编辑器](acceptance-compose-postgres.md#practice-cuda)。[常驻站点升级后](acceptance-compose-postgres.md#practice-upgrade)已核对全部 29 道题的筛选结果。

R-05、R-07 和 AC-03 的[游客登录检查](acceptance-editor.md#guest-draft)覆盖了注册、保存超时和多处编辑。[`f0f9aa9` 的四个包](acceptance-compose-postgres.md#practice-package)均验证了确认账号后保存草稿、正式提交和删除账号。

R-16 与 AC-08 的[同卡对照](acceptance-g4.md#docker-batch-cpu)在两套独立站点上各完成 10 份正确的矩阵乘法提交。`cuda-session-v2` 在每批前等待 100 毫秒，等待时间不计入成绩。旧版 `55b416a` 的正式成绩仍按 v1 读取，两种计时版本分开比较。

R-16 与 AC-04 的[队列测试](acceptance-g4.md#claim-time)用两个 PostgreSQL 连接复现了同一时间提交和领取任务时的错误。现在，创建时间晚于本轮轮询时间的提交会在下一轮领取。

R-09 与 AC-07 的[启动期间浏览检查](acceptance-compose-postgres.md#filter-browsing)覆盖了 CPU 和 GPU 自检。15 分钟内，`55b416a` 单卡站点的 900 次中英文页面读取全部成功。

R-09 与 AC-07 的[历史备份复验](acceptance-compose-postgres.md#saved-checksums)发现，服务日志轮换后，一些较早的备份只能和同目录下的记录对照。12 月 26 日晚，常驻站点启用了[单独保存校验值](deployment/compose-postgres.md#backup-checksums)。次日 03:15，CUDA 暂停接单期间的自动备份仍能在独立引擎中恢复。两处目录仍共用网络存储。

R-07、AC-04 和 AC-05 的[网页重试检查](acceptance-editor.md#submission-retry)覆盖了同一次提交的响应丢失、重复预约、另一处保存的草稿和跨账号访问。在 PostgreSQL 中，两份相同请求同时到达也只创建一个任务。[本机 HTTPS 实测](acceptance-hosted-ci.md#retry-bursts)中，18 个账号重试都取回了各自的原任务，额度和草稿保持不变。[新版 CPU 与单卡包](acceptance-compose-postgres.md#writing-package)均包含重试保护。`5e01b75` 站点断线后仍需先查提交历史。

R-07 与 R-09 的本机 HTTPS 复验覆盖了[提交时偶发 502 的修复](acceptance-hosted-ci.md#proxy-keepalive)。新配置下，16 个客户端浏览期间的网页 p95 为 564 毫秒。12 人同时提交同一道 Python 题，48.802 秒后查到了最后一份通过结果。两组共 18 个[个人成绩页](acceptance-editor.md#submission-timing)的排队与处理时间均已逐份核对。这次 HTTPS 检查使用源码版。[`5e01b75` 的 CPU 和单卡包](acceptance-compose-postgres.md#results-package)已包含相同的连接设置和结果页。已有安装需要升级才能使用。

R-09 与 AC-07 的[常驻站点浏览检查](acceptance-compose-postgres.md#gpu-offline-browsing)覆盖了显卡被占用的连续 15 分钟。中英文各 450 次页面读取全部成功，31 次健康检查均显示 CPU 评测可以接单。

R-07 与 AC-03 的[笔记本编辑布局](acceptance-editor.md#laptop)已在启用和关闭评测时分别验证。`d47db04` 修复了[窗口缩小时的导航焦点](acceptance-editor.md#navigation-resize)，[四个发布包](acceptance-compose-postgres.md#navigation-package)都通过了 CPU 评测。两个四镜像包用相同备份完成了试升级。这版没有在显卡上复验，后来在 [`5e01b75`](acceptance-compose-postgres.md#results-cuda)上做了两次独立单卡验收。

R-09 与 AC-07 的[显卡占用查询](acceptance-compose-postgres.md#gpu-occupancy)已在换过卡的常驻站点和独立 CPU 站点验证。维护者可以分别看当前选卡、各卡上的进程、Slurm 分配和 Web 接单状态。

R-07、R-09 和 AC-04 的[错解反馈候选包](acceptance-compose-postgres.md#feedback-package)已在两套 Docker 引擎上通过 CPU 评测。两次从空卷安装还核对了真实错解、改正后的正式成绩与账号删除，其中一站启用了本地辅导。这版没有在显卡上复验。

R-16 与 AC-08 的 `04d37d9` 在独立站点完成了 15 次单卡评测。浏览器逐项核对了[真实提交的每批用时](acceptance-editor.md#batch-times-device)，包括同一份代码的两次测量和不同内核的比较。另用[合成记录](acceptance-editor.md#batch-times)检查中英文、无脚本操作和分享范围。

[`d91d88e` 的四个原始发布包](acceptance-compose-postgres.md#logs-package)都保留了日志轮换设置。已用常驻站点的备份在独立引擎试升级。两个四镜像包都在 GPU 0 上跑过两道 CUDA 题。测试结束后，原容器通过运行配置检查，站点排空了队列，物理备份在隔离环境重新打开。[单卡实测和维护记录](acceptance-compose-postgres.md#logs-gpu)

12 月 14 日，[常驻站点](acceptance-compose-postgres.md#viewport-upgrade)曾升级到经典存储的 `b79ca6c` 四镜像包。升级后，CUDA 向量加法和矩阵乘法各通过 6 个用例，本地模型回答了只含公开题目信息的问题。数据库和辅导服务的日志上限由主机提供，与新安装相同。

此前 `1376ae9` 的两个四镜像包各在独立站点完成了 [15 次 CUDA 评测](acceptance-compose-postgres.md#native-cuda-replay)。该版的经典 CPU 包通过[从题目反馈版升级](acceptance-f-current.md#native-form-upgrade)。常驻站点曾先用原包 `40a084b` [恢复到新卷](acceptance-compose-postgres.md#host-handover)，再[在原地址升级](acceptance-compose-postgres.md#live-editor-upgrade)。

R-09、R-16 与 AC-07 的 PostgreSQL Compose 站点已使用独立 rootless Docker 和用户级备份定时器完成部署。维护命令 `7ff6e1e` 实测从一张 RTX 3090 切换到另一张，原会话、草稿和成绩均保留。换卡前后的手动触发备份均通过恢复校验。12 月 13 日 03:15 首次定时备份也通过了恢复与加密校验。[双卡切换记录](acceptance-compose-postgres.md#switch-gpu)

R-09 与 AC-07 的[换卡预览](adr/179-gpu-switch-preflight.md)核对显卡占用和旧设备记录。源码版会在停站前拒绝有预约或上次启动环境无法核实的目标卡。[回退时补启原 GPU 进程](adr/181-resume-source-gpu.md)已用模拟进程核对启动响应丢失和重复请求，在独立 PostgreSQL 中验证了暂停、排队和预约检查。新命令仍需在独立单卡站点走完整个回退过程。

R-09、R-16 与 AC-04 的[在线恢复命令](deployment/compose-postgres.md#idle-worker-restart)可以先等原卡空闲，再等站点恢复接单。源码版在这两段等待中分别提示原因和剩余时间。独立站点在同一容器重新启动、通过 24 项自检后返回 `ready`。常驻站点已在原进程运行时验证就绪确认。[等待、超时和恢复实测](acceptance-compose-postgres.md#recover-gpu-ready)

推荐镜像为每次评测的容器创建检查和入口就绪分别预留五秒和十秒，两项从同一时刻开始计时。早期候选包的独立站点完成了 12 次 CUDA API 评测和两次浏览器正式提交。[启动时限与空闲恢复](acceptance-compose-postgres.md#workload-launch)

两道 CUDA 题在独立站点完成了 14 项 API 检查、8 组浏览器成绩检查和评测进程丢失后的恢复。另用发布协调器的 `apply` 和 `recover` 验证了 CPU 与 GPU 站点之间的切换，以及切换过程中进程被 SIGKILL 终止后的恢复。[整站记录](acceptance-gpu-site.md#public-command-success) · [Compose 升级](acceptance-compose-postgres.md#compose-site-upgrade) · [常驻站点升级](acceptance-compose-postgres.md#django-5220-cutover)

<a id="systemd-site"></a>

2026-12-04，独立 CPU 站点用控制器 `14a48f2` 的三份用户级 systemd 模板验证了服务监管。维护页和活动站点的代理进程各被终止一次，systemd 均自动启动了新进程。原 HTTPS 地址分别返回 503 和 200，证书、路由、测试账号的草稿及已通过的成绩均可核对。部署锁被占用时维护命令退出，释放后定时器清除了到期会话并保留有效会话。CPU worker 停止后，一份经网页接口入队的提交在 606.7 秒后显示为平台故障，未使用的预约额度已释放。试验使用临时用户服务、回环 HTTPS 和独立 PostgreSQL。[安装与复查](deployment/production.md#systemd-services)

## 各模块如何配合

- **知识与练习（§2–3）**。Learn 和 Practice 各自可独立使用。知识点共享稳定 ID 和别名，分类、前置关系和学习路径各自维护。
- **题面与评测（§4–5）**。每道题应有独立的目标、任务、样例、约束、资源要求、版本和提示。成绩可追溯到评测环境。隐藏测试和其他用户的源码保持私有。
- **学习与社区（§6–7）**。学习者自己决定是否参加路径、排名和社区。能力判断要有对应的学习记录。内容默认私有，公开后可以撤回。投稿保留审核、修订和撤回记录。
- **使用与运维（§8）**。检查键盘操作、手机阅读、空白页面提示和错误信息。演练部署和恢复，检查依赖、凭据、权限、网络、资源限额和安全报告流程，按实测确定性能与成本政策。
- **设计与决策（§12–13）**。重大变更先写提案，决定后维护决策和验证记录。项目仓库公开，常驻站点在局域网使用 HTTP。公开运营和许可证由维护者决定。


### 题库、项目前置知识和固定版本

R-08、R-11、R-14 和 AC-02 的[双光子质量谱路径](diphoton.md)把点积、直方图与物理量重建连在一起。中文和英文教程都能下载同一份合成事例。三道新题使用原有的 Python 函数评测。[题库核对和增补](content.md#diphoton-review)

R-08、R-11 和 AC-02 的[小型神经网络路径](tiny-network.md)可以在普通 CPU 上完成。学员先通过已有的回归热身题，加入新路径时会看到 1/4，再做三道独立的 Python 题。[课程增补和学习过程](content.md#network-review)已在临时站点走通。

AC-06 和 AC-07 的[已有站点增量发布](content.md#add-lessons)在旧目录副本上验证了中英文课程、挑战报名和真实评测。临时 PostgreSQL 上另查了多人发布和回滚。[常驻站点](acceptance-compose-postgres.md#classroom-upgrade)已从 `7f0d408` 升级，一次发布了七项增补内容。

PRD §3.2、§4.1 与 R-01–03 的直接前置知识已进入练习、工程项目、挑战和课程任务。当前源码按各题目版本的概念 ID 展示练习目标、相关知识与必要或建议前置。一个前置涉及多个概念时，页面分别说明关系。跳过复习可直接练习。应用 `927f4f5` 已在回环 HTTPS 验证四阶段项目、中英浏览、课程与挑战任务以及评测离线时的草稿保存。[使用示例](editor.md#prerequisites) · [知识与版本边界](adr/118-exercise-prerequisites.md) · [浏览器与并发验收](acceptance-editor.md#exercise-prerequisites)

PRD §3.3、R-02 和 R-15 的推荐版本题库支持按工程项目筛选。默认传感器项目有 4 道当前阶段题，选“Python 完整程序”后只显示最终报告。中英界面和关闭 JavaScript 的键盘流程已验证。WASI 提交后，本人的“已通过”筛选从 1 题增长到 4 题，另一账号看到 0 题。[项目筛选](challenges.md#按实际环境选题) · [项目复验](../projects/README.md#check-the-complete-learner-journey) · [HTTPS 并发实测](acceptance-hosted-ci.md#project-filter-https)

四阶段传感器项目在 `36b77dc` 的独立 SQLite 站点和 `94a40b1` 的 PostgreSQL Compose 站点均完成了全程浏览器验收，CPU 评测使用WASI worker。学员先用 CLI 提交最终报告，再从项目页进入三个组件题，进度从 1/4 逐项增加到 4/4。公开 Run、错解和重复通过都保留原计数。学员可从每个阶段打开对应的正式成绩和源码，第二个账号显示 0/4，访问这四份成绩均返回 404。[项目复验命令](../projects/README.md#check-the-complete-learner-journey)

R-13、R-15、R-16 和 R-17 的固定版本任务页共用练习页的公开样例与评分条件，覆盖九种评测类型。项目、挑战及私有课程的中英文回归包括两个 CUDA 操作、新版发布后的归档阅读、撤回和课程成员权限。[工程项目说明](../projects/README.md)。

### 提交、草稿和成绩比较

R-05 至 R-07、R-15、R-16 和 AC-03 至 AC-05 的[网页自测](editor.md#custom-case)覆盖源码版 58 道 CPU 题。登录后可以修改一组数据，自测结果和输入保存在个人历史。正式成绩只采纳 Submit。[真实自测、原题复测和旧库迁移](acceptance-editor.md#custom-case)

R-07 与 R-15 的[本地自测简报](local-practice.md#explain)可用于单题、批量练习和自定义输入。真实 WASI 运行核对了 Python 错解后继续 JavaScript、自定义预期值、NumPy 行列定位，以及回归指标、拟合协方差和工具调用顺序。默认 JSON 仍保留各题的原始判定。

R-07、R-16 和 AC-03 至 AC-05 的[矩阵样例反馈](editor.md#matrix-feedback)已接入源码版。形状相符时可以核对首个超出容差的元素及其周围的预期值。题目页、复查、个人导出和本地自测使用相同的下标。[注意力和图像练习的检查](acceptance-numpy-attention.md#matrix-feedback)

R-07 和 AC-03 至 AC-05 的[样例结果](editor.md#run-in-editor)已接入源码版。运行样例后能在题目页对照公开用例的差异，继续修改或打开本次记录。只有正式提交才会更新通过进度。[做题页与项目进度检查](acceptance-editor.md#run-in-editor)

R-07、R-11 和 AC-05 的[私有代码对比](editor.md#source-diff)已在源码版接入本题历史、练习回顾和 CUDA 计时页。可以对比同一题目版本的运行与正式提交。不同环境的代码可读，CUDA 计时比较仍需核对完整环境。[验证范围](acceptance-editor.md#source-diff)

R-07、R-11 和 R-14 的[个人练习记录](acceptance-editor.md#subject-records)在 HTTPS 测试站点用六个账号核对了原成绩链接、跨账号隔离和评测离线时的访问。英文统计从 285 次 SQL 查询减到 5 次。手机上可以用键盘展开[更多导航](acceptance-editor.md#mobile-navigation)。`e1941ee` 还修复了页面加载时的跳动。早期发布包保留各自的界面。

R-07 和 R-15 支持把网页里正在写的代码连同同版公开题目[下载到本机](editor.md#files)，再从本地解法预览并替换代码。默认目录 50 份练习包均可读，三份浏览器下载的练习已在本地和临时站点运行。[编辑器与命令行联用](acceptance-editor.md#files)

R-15 的本地工具已在自部署 PostgreSQL 站点提交三份各 20,000 字符的 UTF-8 解答，覆盖 Python 函数、JavaScript 函数和 Python 完整程序。三份解答均通过本地公开样例和正式评测，私有导出逐字一致。同一份含中文注释的 Python 解答从网页和 CLI 分别提交，均通过 6/6。[本地练习与提交](local-practice.md#下载与编辑)

R-07 与 R-15 共用 20,000 个 Unicode 码点的源码上限。JavaScript 评测已覆盖从 CLI 提交、从成绩页修改后再提交，以及关闭 JavaScript 后粘贴中文源码并提交。三份源码均从私有导出逐字核对。CUDA 运行和提交另限 20,000 个 UTF-8 字节，只超出字节上限的代码可先存私有草稿。[跨端编辑与提交](acceptance-editor.md#unicode-source) · [字符与换行](acceptance-editor.md#multiline-limit) · [CUDA 字节限制](acceptance-editor.md#cuda-source-bytes)

R-03、R-07 和 R-16 的推荐版本支持题目与相关教程双向访问、查看本题历次运行与提交，以及比较自己在同版本、同评测环境下的正确 CUDA 成绩。结果页可从本人的原代码继续编辑，另存的草稿会保留到主动保存或发起新评测。双语「CUDA 矩阵乘法优化实验」引导学习者在原矩阵题上提交直接累加和共享内存分块两种实现。[使用说明](editor.md#practice-history)

R-07 的题目页可以就地复查该版本的评测状态。NumPy 和 CUDA 题分别检查对应的评测进程。当前源码支持[跨页面核对草稿](acceptance-editor.md#draft-conflicts)，也会在[关闭 JavaScript 后保留被拒绝的表单输入](acceptance-editor.md#native-rejections)。结果页能在短暂断线后继续读取原任务，也支持手动刷新。评测结束后，本人可查看[排队和处理各花了多久](acceptance-editor.md#submission-timing)。[编辑器与评测状态验收](acceptance-editor.md#readiness) · [提交状态与刷新](acceptance-editor.md#submission-polling)

### 队列与故障诊断

R-09 的运维入口可以在现有 Web 数据库权限下读取 CPU/GPU 队列深度、等待时长、最近一小时平台故障率和保留预约。心跳时钟异常、暂停保留及原 CPU worker 恢复已在独立站点用 WASI 提交验证。[运维命令与时钟检查](deployment/operations.md#judge-metrics)。

当前源码还能按开始调用之前、之后及缺少记录三种情况统计平台故障。对单卡临时站点使用 Web 角色和只读 PostgreSQL 事务核对时，一条已开始调用的 CUDA 平台故障计入 `after_start`，原有成绩及预约仍由原 worker 的恢复流程管理。[故障指标说明](deployment/operations.md#judge-metrics)

应用版本 `94a40b1` 会保留仍可能生成任务容器的 Docker 创建请求。由冻结旧控制器生成的空 ID 归档，已在 PostgreSQL 和独立 Docker 引擎上验证迟出现容器的清理、原预约保留及重复恢复。该项使用固定 CPU 容器。单卡成绩仍按正式运行的版本记录。[容器创建与恢复](adr/113-task-container-create-recovery.md)

R-07 与 R-09 的独立 Compose 源码已加入离线提交的超时检查。在较早的 `a32a177` PostgreSQL 站点，正常接收的提交在 worker 离线 672.9 秒后仍在排队，未使用的额度仍被预约。源码改动复用原有队列规则和数据库权限，实际发布包的验收按版本记录。[超时规则](adr/111-compose-queue-expiry.md) · [运行与维护](deployment/operations.md#定时维护)

### 备份、镜像与数据迁移

R-09 与 AC-07 的[跨版本数据核对](acceptance-compose-postgres.md#feedback-upgrade)使用同一份在线加密备份，在经典存储和 containerd 上分别试升级到 `4c52cb2`。两套环境算出的表数据、列定义和序列摘要一致。维护工具 `be6b82c` 提供[可选的逐表检查](deployment/compose-postgres.md#unchanged-data)。

R-09 与 AC-07 的独立 PostgreSQL 站点可以在重启 Docker 前登记备份来源。常驻主机重启后，安装目录所在的 NFS 设备号变化。结合原升级记录核对挂载后，恢复了原站备份。切换到新卷后，12 月 14 日 03:15 的自动备份在独立引擎上恢复成功。三个日历日的 11 份密文及其校验记录均匹配。[主机重启实测](acceptance-compose-postgres.md#host-reboot) · [Docker 重启演练](acceptance-compose-postgres.md#backup-docker-restart) · [按日检查](acceptance-compose-postgres.md#backup-history)

R-09、R-16 与 AC-04 的独立 GPU 站点在重启 Docker 后，Web 和 CPU 恢复，GPU 因 socket 身份变化仍离线。通过备份在空引擎重建站点后，原账号可以继续正式提交 CPU 和 CUDA 答案。原安装仍然要求原 socket。[恢复记录](acceptance-compose-postgres.md#restored-site) · [操作步骤](deployment/compose-postgres.md#site-from-backup)

R-09、AC-05 和 AC-07 的 PostgreSQL Compose 站点可按日加密备份并检查备份是否过期。两次临时定时任务均成功。通过另一套 Docker 引擎恢复的副本保留了原提交、草稿和学习路径。账号删除后的新备份也已验证，早期副本按原样保留。[配置步骤](deployment/compose-postgres.md#scheduled-backups) · [加密备份实测](acceptance-compose-postgres.md#encrypted-backup)

R-09 与 AC-07 的默认 SQLite 站点已验证从停机备份恢复到独立数据卷，原会话、草稿和成绩可读回，副本能够产生新成绩并使用恢复的本地模型凭据。私有克隆的源码权限和缺失实例密钥的启动行为均已核对。[SQLite 恢复验收](acceptance-compose.md#sqlite-cold-restore)

R-09 的源码构建已在空的 Docker 29 containerd 存储上生成 CPU 与四镜像包。另一套空引擎完成了接收、离线校验、CPU 正式评测、单卡 CUDA 评测和本地 AI 验收。[自建包及实测范围](acceptance-compose-postgres.md#native-source-build)

R-09 已在独立 Docker 29 containerd 接收端完成经典存储站点的同版恢复和跨版本数据库演练，两次均通过冻结应用核对了 14 份原始 CUDA 结果。[跨镜像存储恢复](acceptance-compose-postgres.md#portable-image-stores)

<a id="分批结果"></a>

## 历史结果

按版本和日期查阅[早期部署与分项结果](history.md)。按功能查阅[验收索引](verification.md)。早期方案见[产品设计](rfcs/006-complete-product.md)和[专业练习与辅导决策](adr/011-specialists-organizations-coaching.md)。
