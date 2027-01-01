# 设计提案与决策

[返回文档首页](README.md) · [产品需求](../PRD.md) · [验收索引](verification.md)

RFC 记录要解决的问题、备选方案和风险。ADR 记录最终选择及其原因。一个提案可能对应多次决策，编号各自独立。改动核心行为时，先更新提案，再追加决策并链接被替代的记录。查看当前操作请用[部署指南](deployment/README.md)。

[产品设计和知识体系](#topic-1) · [学习、课程与社区](#topic-2) · [做题、编辑器与成绩比较](#topic-3) · [CPU 评测与隔离](#topic-4) · [单机 Compose、数据库恢复与换卡](#topic-5) · [应用发布、镜像和 HTTPS](#topic-6) · [本地 CUDA 练习](#topic-7) · [GPU 评测与资源管理](#topic-8) · [容器隔离、编译和设备访问](#topic-9) · [进程归属、占用检查与退出](#topic-10) · [GPU 站点的发布和恢复](#topic-11) · [任务容器的启动和清理](#topic-12)

<a id="topic-1"></a>

## 产品设计和知识体系

- [RFC-001 阶段 A 从学习路径到第一次提交](rfcs/001-phase-a.md)
- [RFC-006 阶段 B 和 C 的学习、练习及社区功能](rfcs/006-complete-product.md)
- [RFC-043 将已验收的 CUDA 练习纳入默认教学目录](rfcs/043-default-cuda-catalog.md)
- [RFC-056 练习中的前置知识](rfcs/056-exercise-prerequisites.md)
- [RFC-057 从个人进度继续一条学习路径](rfcs/057-continue-learning-paths.md)
- [RFC-094 给已有站点添加新课程](rfcs/094-add-lessons-to-an-existing-site.md)
- [RFC-110 从一道想做的题回看需要哪些基础](rfcs/110-concept-map.md)
- [RFC-111 在没有网络的教室里选题](rfcs/111-practice-book.md)
- [RFC-122 离线练习手册也能按路径学习吗？](rfcs/122-offline-paths.md)

- [ADR-001 模块化 Django 应用与版本化内容](adr/001-application.md)
- [ADR-003 账号隐私、分层测试和发布前检查](adr/003-operations.md)
- [ADR-099 新安装导入已验收的 CPU 与 CUDA 完整目录](adr/099-reviewed-default-catalog.md)
- [ADR-118 题目版本与当前前置知识](adr/118-exercise-prerequisites.md)
- [ADR-173 按目标展示必要前置与练习](adr/173-concept-map.md)
- [ADR-174 双语练习手册](adr/174-practice-book.md)
- [ADR-185 在练习手册里按路径阅读](adr/185-offline-paths.md)
- [ADR-119 按当前题目版本继续学习路径](adr/119-continue-learning-paths.md)
- [ADR-157 已有站点按需添加课程和活动](adr/157-add-lessons-to-an-existing-site.md)

<a id="topic-2"></a>

## 学习、课程与社区

- [RFC-007 多语言练习、本地工具、中英界面与公开作品](rfcs/007-b2-practice-and-sharing.md)
- [RFC-008 个人博客沿用社区审核规则](rfcs/008-personal-blogs.md)
- [RFC-009 组织课程与第三方题库的归属](rfcs/009-organizations-and-packages.md)
- [RFC-011 根据成绩安排复习并提供可选的 AI 提示](rfcs/011-intelligent-learning.md)
- [RFC-012 挑战活动、个人成就和题库筛选](rfcs/012-challenges-achievements-and-discovery.md)
- [RFC-014 绑定版本的题目反馈](rfcs/014-versioned-problem-feedback.md)
- [RFC-123 从做题页找到对应版本的讨论](rfcs/123-community-discovery.md)
- [RFC-060 从领域或知识点查看做过的题](rfcs/060-practice-records-by-subject.md)
- [RFC-066 从学习回顾找到需要复习的题](rfcs/066-review-practice-results.md)
- [RFC-106 从一份错解回到下一步练习](rfcs/106-review-next-step.md)
- [RFC-108 学习计划里，下一题是什么？](rfcs/108-plan-progress.md)
- [RFC-114 按日期回看练习和改对的代码](rfcs/114-practice-calendar.md)
- [RFC-117 做题时怎么找回自己的笔记？](rfcs/117-notebook-search.md)
- [RFC-119 选题时直接收藏，写代码时留在原处](rfcs/119-practice-bookmarks.md)
- [RFC-090 在题库里找现在能评测的题](rfcs/090-practice-readiness.md)
- [RFC-091 从上次保存的代码继续练习](rfcs/091-resume-drafts.md)
- [RFC-092 用两条数据观察学习率](rfcs/092-regression-challenge.md)
- [RFC-093 找出两次练习改了哪些代码](rfcs/093-submission-source-comparison.md)
- [RFC-095 让英文读者看懂项目要求和挑战规则](rfcs/095-activity-translations.md)
- [RFC-096 让读者看见注意力权重如何改变输出](rfcs/096-attention-weights.md)
- [RFC-097 从线性回归到第一轮神经网络训练](rfcs/097-tiny-network.md)
- [RFC-098 不记得标题时，怎样找到可以动手试的教程？](rfcs/098-discover-interactive-tutorials.md)
- [RFC-099 用一张双光子质量谱串起三道 Python 练习](rfcs/099-diphoton-spectrum.md)
- [RFC-100 让读者在浏览器里算一轮反向传播，也能离线试课](rfcs/100-backprop-and-offline-lessons.md)
- [RFC-101 从全序列预测到逐步解码](rfcs/101-mini-transformer.md)
- [RFC-102 做完项目题后去哪儿](rfcs/102-continue-projects.md)
- [RFC-105 暂存之后又改了文件，这次会提交哪个版本？](rfcs/105-mini-git.md)
- [RFC-104 在互动教程里下载一组课](rfcs/104-download-lessons.md)
- [RFC-107 给最后一个点多大的权重？](rfcs/107-weighted-fit.md)
- [RFC-109 两个人改同一条便签，谁的内容会留下来？](rfcs/109-http-notes.md)
- [RFC-115 多一个页框，缺页次数为什么可能上升？](rfcs/115-virtual-memory.md)
- [RFC-121 最后一天，探测车还要爬坡吗？](rfcs/121-rover.md)

- [ADR-009 私有学习记录与主动公开的社区内容](adr/009-learning-community.md)
- [ADR-186 按题目版本查找公开讨论](adr/186-community-discovery.md)
- [ADR-010 多语言练习、版本项目和自愿公开成果](adr/010-practice-projects-sharing.md)
- [ADR-011 专业实践、机构内容与私有学习规划](adr/011-specialists-organizations-coaching.md)
- [ADR-012 固定版本挑战与私有实践成就](adr/012-challenges-achievements-and-discovery.md)
- [ADR-122 按当前版本展示领域和知识点的练习记录](adr/122-practice-records-by-subject.md)
- [ADR-128 学习回顾按版本筛选并链接原成绩](adr/128-practice-review.md)
- [ADR-169 从本人正式成绩选择复查步骤](adr/169-review-next-step.md)
- [ADR-171 为所选目标保留练习，按计划创建后的成绩继续](adr/171-plan-progress.md)
- [ADR-177 按评测完成时间回看自己的练习](adr/177-practice-calendar.md)
- [ADR-180 从题目和知识页找回自己的笔记](adr/180-notebook-search.md)
- [ADR-182 题库可以单独筛选收藏](adr/182-practice-bookmarks.md)
- [ADR-153 题库分别显示环境兼容性和评测状态](adr/153-practice-readiness.md)
- [ADR-154 从未完成的草稿继续练习](adr/154-resume-drafts.md)
- [ADR-155 回归模型挑战与学习率示例](adr/155-regression-challenge.md)
- [ADR-156 只对比本人同版练习的代码](adr/156-submission-source-comparison.md)
- [ADR-158 示例项目与挑战的英文说明](adr/158-activity-translations.md)
- [ADR-159 在原教程里比较两行注意力输出](adr/159-attention-weights.md)
- [ADR-160 让普通 CPU 站点也能练习完整的一步训练](adr/160-tiny-network.md)
- [ADR-161 在 Learn 中直接查找互动教程](adr/161-discover-interactive-tutorials.md)
- [ADR-162 从双光子四动量到边带扣除](adr/162-diphoton-spectrum.md)
- [ADR-163 站内和离线共用互动示例](adr/163-shared-tutorial-examples.md)
- [ADR-164 在同一组练习里对照整段推理和键值缓存](adr/164-mini-transformer.md)
- [ADR-165 按项目指定的题目版本继续练习](adr/165-continue-projects.md)
- [ADR-168 用三份文件快照练习版本管理](adr/168-mini-git.md)
- [ADR-167 从公开检索结果生成离线课堂](adr/167-download-lessons.md)
- [ADR-170 用五次测量区分相对权重和绝对误差](adr/170-weighted-fit.md)
- [ADR-172 在隔离评测中实现 HTTP 便签服务](adr/172-http-notes.md)
- [ADR-178 用可回放的访问记录讲分页](adr/178-virtual-memory.md)
- [ADR-184 用探测车讲有限时域规划](adr/184-rover.md)

<a id="topic-3"></a>

## 做题、编辑器与成绩比较

- [RFC-020 渐进增强的练习编辑器与页面对齐](rfcs/020-browser-editor.md)
- [RFC-045 从练习查看教程、历史与 CUDA 优化结果](rfcs/045-private-practice-history.md)
- [RFC-046 在同一道矩阵乘法题上练习 CUDA 优化](rfcs/046-cuda-matrix-optimization-practice.md)
- [RFC-067 给题目和代码分配可调整的空间](rfcs/067-practice-workspace.md)
- [RFC-073 看懂两次 CUDA 提交之间的时间差](rfcs/073-cuda-batch-times.md)
- [RFC-074 让学员知道公开样例错在哪里](rfcs/074-public-answer-feedback.md)
- [RFC-080 两处同时编辑一道题时怎样保留代码](rfcs/080-draft-conflicts.md)
- [RFC-081 交卷后，时间花在了哪里](rfcs/081-submission-timing.md)
- [RFC-082 提交时断网，再点一次会多交一份吗](rfcs/082-editor-submission-retry.md)
- [RFC-087 在题目页写完代码后再登录](rfcs/087-guest-editor-login.md)
- [RFC-103 在编辑器里看样例结果](rfcs/103-run-in-editor.md)
- [RFC-112 网页里的半份答案怎样带到本地？](rfcs/112-editor-files.md)
- [RFC-113 怎样在本地试自己的输入？](rfcs/113-local-cases.md)
- [RFC-120 从题库选几道题带走](rfcs/120-exercise-pack.md)

- [ADR-021 站内渐进编辑器与本地静态分析](adr/021-browser-editor.md)
- [ADR-034 CUDA 编辑、公开包与独立资源显示](adr/034-cuda-editor-and-public-tools.md)
- [ADR-036 GPU 成绩的独立公开范围与分组计时榜](adr/036-gpu-opt-in-leaderboards.md)
- [ADR-105 按题查看本人的提交与 CUDA 计时](adr/105-private-practice-history.md)
- [ADR-106 用同一矩阵乘法题完成 CUDA 优化实验](adr/106-cuda-matrix-optimization-practice.md)
- [ADR-129 做题时在原页面调整编辑区](adr/129-practice-workspace.md)
- [ADR-135 在本人成绩中保留批次顺序](adr/135-cuda-batch-times.md)
- [ADR-136 仅为判错的公开样例记录首处差异](adr/136-public-answer-feedback.md)
- [ADR-142 保存和提交前核对私有草稿](adr/142-draft-conflicts.md)
- [ADR-143 在本人结果页区分排队和处理时间](adr/143-submission-timing.md)
- [ADR-145 网页重试返回原评测任务](adr/145-editor-submission-retry.md)
- [ADR-150 登录前的代码留在原标签页](adr/150-guest-editor-login.md)
- [ADR-166 让样例结果跟随每次运行](adr/166-run-in-editor.md)
- [ADR-175 让网页和命令行共用练习目录](adr/175-editor-files.md)
- [ADR-176 用独立文件给本地练习加样例](adr/176-local-cases.md)
- [ADR-183 让题库一次下载几道练习](adr/183-exercise-pack.md)

<a id="topic-4"></a>

## CPU 评测与隔离

- [RFC-002 基础 Python 函数的 WASI 执行边界](rfcs/002-wasi-python.md)
- [RFC-010 让三类 CPU 专业练习共用评测环境](rfcs/010-specialist-evaluation.md)
- [RFC-013 有状态 Python 库/API 实践](rfcs/013-object-api-practice.md)
- [RFC-044 用 NumPy 完成 Attention 练习](rfcs/044-numpy-attention.md)
- [RFC-079 怎样减少单个 CPU 评测进程的每日停顿](rfcs/079-wasi-idle-recheck.md)

- [ADR-002 可信控制器与 gVisor 执行边界](adr/002-evaluation.md)
- [ADR-004 基础 Python 函数采用能力受限的 WASI 后端](adr/004-wasi.md)
- [ADR-013 在 WASI 内验证类实例与 API 行为](adr/013-object-api-practice.md)
- [ADR-103 数值函数的 WASI 运行环境](adr/103-numpy-wasi-functions.md)
- [ADR-141 长期运行的 WASI 服务在空闲时复查](adr/141-wasi-idle-recheck.md)

<a id="topic-5"></a>

## 单机 Compose、数据库恢复与换卡

- [RFC-015 Compose 一键本地体验](rfcs/015-compose-preview.md)
- [RFC-016 可直接做题的 Compose 单机部署](rfcs/016-compose-selfhost.md)
- [RFC-042 独立 PostgreSQL/GPU Compose 站点](rfcs/042-complete-gpu-compose-site.md)
- [RFC-078 CPU 版和单卡版要不要一起更新](rfcs/078-compose-release-selection.md)
- [RFC-058 给 PostgreSQL Compose 安排每日备份](rfcs/058-scheduled-compose-backups.md)
- [RFC-059 Docker 重启后继续备份原站](rfcs/059-compose-backup-after-restart.md)
- [RFC-062 检查每日备份是否有缺口](rfcs/062-compose-backup-history.md)
- [RFC-085 恢复 PostgreSQL 站点时怎样更换服务凭据](rfcs/085-restore-with-new-secrets.md)
- [RFC-084 轮换服务日志后怎样核对旧备份](rfcs/084-compose-backup-checksums.md)
- [RFC-063 从加密备份重建独立的练习站点](rfcs/063-compose-site-from-backup.md)
- [RFC-064 主机重启后，配置放在 NFS 上的站点怎样继续备份](rfcs/064-compose-backup-nfs.md)
- [RFC-065 在首次安装或恢复后登记 NFS 备份来源](rfcs/065-register-nfs-backup-source.md)
- [RFC-069 限制单机部署的容器日志用量](rfcs/069-compose-log-rotation.md)
- [RFC-083 检查已经部署的站点怎样保留日志](rfcs/083-compose-site-log-check.md)
- [RFC-088 故障发生时的容器日志还在吗](rfcs/088-compose-log-history.md)
- [RFC-070 构建辅导镜像后用原配置启动站点](rfcs/070-compose-tutor-build.md)
- [RFC-071 查看 PostgreSQL Compose 的启动进度](rfcs/071-compose-status.md)
- [RFC-076 共享主机上哪张卡正在使用](rfcs/076-compose-gpu-occupancy.md)
- [RFC-072 核对 containerd 构建的本地辅导镜像](rfcs/072-compose-tutor-platform.md)
- [RFC-075 升级应用时怎样确认数据库内容没有变](rfcs/075-compare-upgrade-data.md)
- [RFC-052 独立 Compose 站点换卡](rfcs/052-compose-gpu-selection.md)
- [RFC-116 能在停站前发现换卡会失败吗？](rfcs/116-gpu-switch-preflight.md)
- [RFC-118 原显卡的评测进程已退出时如何回退](rfcs/118-resume-source-gpu.md)
- [RFC-053 恢复 Compose 候选站点的 GPU 验收](rfcs/053-compose-candidate-gpu-recovery.md)
- [RFC-055 在共享主机等待空闲卡与恢复单卡评测](rfcs/055-compose-gpu-availability.md)
- [RFC-061 恢复 GPU 评测时等到站点能接单](rfcs/061-compose-gpu-restart-readiness.md)

- [ADR-014 用 Compose 启动单机站点并保留数据](adr/014-compose-preview.md)
- [ADR-015 默认 Compose 包含 CPU 评测](adr/015-compose-selfhost.md)
- [ADR-096 PostgreSQL Compose 使用独立应用入口](adr/096-postgres-compose-application-entry.md)
- [ADR-097 用独立进程初始化 Compose 数据库](adr/097-compose-postgres-bootstrap.md)
- [ADR-140 按评测类型推荐 PostgreSQL Compose 发布包](adr/140-compose-release-selection.md)
- [ADR-098 准备时固定 Compose 的实际配置](adr/098-frozen-compose-model.md)
- [ADR-100 固定版本 Compose 的 PostgreSQL 物理备份](adr/100-compose-database-backup.md)
- [ADR-101 独立 Compose 的跨版本数据库副本](adr/101-compose-upgrade-copy.md)
- [ADR-102 独立 Compose 的站点切换与恢复](adr/102-compose-site-release.md)
- [ADR-104 固定版本 Compose 的异地数据库恢复](adr/104-portable-compose-recovery.md)
- [ADR-137 给数据库升级演练增加可选的内容核对](adr/137-compare-upgrade-data.md)
- [ADR-120 在宿主机加密并核验 PostgreSQL Compose 备份](adr/120-scheduled-compose-backups.md)
- [ADR-121 为定时备份单独核对 Docker 重启前后的数据来源](adr/121-compose-backup-after-restart.md)
- [ADR-124 按站点时区核对加密备份](adr/124-compose-backup-history.md)
- [ADR-148 在断网数据库副本上更换服务凭据](adr/148-restore-with-new-secrets.md)
- [ADR-147 创建加密备份时另存校验值](adr/147-compose-backup-checksums.md)
- [ADR-125 在新安装和新卷上恢复原站点数据](adr/125-compose-site-from-backup.md)
- [ADR-126 用升级记录和原备份来源核对重新挂载的 NFS](adr/126-compose-backup-nfs.md)
- [ADR-127 在备份来源记录里保存原 NFS 挂载和锁的身份](adr/127-register-nfs-backup-source.md)
- [ADR-131 新安装按服务轮换容器日志](adr/131-compose-log-rotation.md)
- [ADR-146 分开检查站点的日志设置和引擎的轮换行为](adr/146-compose-site-log-check.md)
- [ADR-151 用 Docker 加的时间戳检查可读日志](adr/151-compose-log-history.md)
- [ADR-132 只在构建本地辅导镜像时传入代理](adr/132-compose-tutor-build.md)
- [ADR-133 由本机维护者查看 Compose 启动和接单情况](adr/133-compose-status.md)
- [ADR-138 分开显示显卡占用和 Slurm 分配](adr/138-compose-gpu-occupancy.md)
- [ADR-134 从原 OCI 索引核实辅导容器的平台清单](adr/134-compose-tutor-platform.md)
- [ADR-111 独立 Compose 的提交超时](adr/111-compose-queue-expiry.md)
- [ADR-114 按 Compose 发布代选择物理显卡](adr/114-compose-gpu-selection.md)
- [ADR-179 停站前核对目标显卡的旧记录](adr/179-gpu-switch-preflight.md)
- [ADR-181 回退时补启原显卡的评测进程](adr/181-resume-source-gpu.md)
- [ADR-115 在原候选库恢复 GPU 验收](adr/115-compose-candidate-gpu-recovery.md)
- [ADR-117 显式等待原 GPU，单次启动原容器](adr/117-compose-gpu-availability.md)
- [ADR-123 单独确认在线恢复后的 GPU 就绪状态](adr/123-compose-gpu-restart-readiness.md)

<a id="topic-6"></a>

## 应用发布、镜像和 HTTPS

- [RFC-003 HTTPS 部署验证与发布证据](rfcs/003-production-acceptance.md)
- [RFC-004 一致版本的应用与判题发布制品](rfcs/004-release-artifacts.md)
- [RFC-005 发布期间的任务排空与版本协调](rfcs/005-deployment-coordination.md)
- [RFC-017 托管 CI 与部署 runner 接入](rfcs/017-hosted-deployment-runner.md)
- [RFC-077 部署状态查询应当怎样处理空目录](rfcs/077-deployment-status-journal.md)
- [RFC-089 在发布演练中使用部署节点上的命令](rfcs/089-installed-deployment-runner.md)
- [RFC-023 恢复时重建无状态 Web 容器](rfcs/023-web-container-recovery.md)
- [RFC-047 在 Docker containerd 镜像存储上使用冻结发布包](rfcs/047-containerd-release-identities.md)
- [RFC-049 在 Docker containerd 存储上直接构建发布包](rfcs/049-native-containerd-release-build.md)

- [ADR-005 只信任站点代理并通过 HTTPS 验证部署](adr/005-production-acceptance.md)
- [ADR-006 用同一份源码构建 Web 和 WASI 评测镜像](adr/006-release-artifacts.md)
- [ADR-007 持久保存暂停状态并按评测策略领取任务](adr/007-admission-coordination.md)
- [ADR-008 维护窗口发布与保留数据的恢复](adr/008-deployment-generations.md)
- [ADR-016 部署 runner 的状态入口与权限边界](adr/016-deployment-runner.md)
- [ADR-139 只有读到部署记录才报告初始化成功](adr/139-deployment-status-journal.md)
- [ADR-152 部署节点和临时站点使用同一份发布入口](adr/152-installed-deployment-runner.md)
- [ADR-144 在 TLS 代理后逐次建立应用连接](adr/144-proxy-upstream-connections.md)
- [ADR-060 在原数据库恢复中重建无状态 Web](adr/060-web-container-recovery.md)
- [ADR-107 为 Docker containerd 存储生成按角色寻址的发布包](adr/107-containerd-release-identities.md)
- [ADR-109 从 containerd 构建结果生成固定发布包](adr/109-native-containerd-release-build.md)
- [ADR-110 外部 TLS 证书重载](adr/110-manual-tls-reload.md)

<a id="topic-7"></a>

## 本地 CUDA 练习

- [RFC-024 本地 CUDA 练习工具](rfcs/024-local-cuda-practice.md)

- [ADR-073 本地 CUDA 编译复用无设备隔离任务](adr/073-local-device-free-cuda-compilation.md)
- [ADR-074 本地公开样例使用独立 GPU 任务协议](adr/074-public-only-gpu-task-protocol.md)
- [ADR-075 复用完整容器启动检查](adr/075-shared-container-startup-suite.md)
- [ADR-076 本地 GPU 命令沿用原有设备锁和任务记录](adr/076-local-gpu-operation-lifecycle.md)
- [ADR-077 本地 GPU 使用固定控制入口与有界管道协议](adr/077-local-gpu-controller-protocol.md)
- [ADR-078 宿主命令保留原客户端与物理状态身份](adr/078-local-controller-host-ownership.md)
- [ADR-079 本地公开 GPU 命令的联合完成条件](adr/079-local-gpu-public-client.md)

<a id="topic-8"></a>

## GPU 评测与资源管理

- [RFC-018 GPU 0 的独立隔离环境验证](rfcs/018-gpu-environment-probe.md)
- [RFC-019 将 CUDA 内核题接入现有学习与评测流程](rfcs/019-gpu-kernel-evaluation.md)
- [RFC-030 GPU 控制事务与部署检查的表锁顺序](rfcs/030-gpu-database-lock-order.md)
- [RFC-068 缩短打开 CUDA 矩阵乘法题时的等待](rfcs/068-cuda-matrix-validation.md)
- [RFC-086 CUDA 批次计时与 CPU 限流](rfcs/086-cuda-batch-scheduling.md)

- [ADR-017 在已委派的用户子树中验证 GPU 基础环境](adr/017-gpu-environment-probe.md)
- [ADR-018 GPU 所有权与恢复后释放预约](adr/018-gpu-device-ownership.md)
- [ADR-019 CUDA 会话协议与控制器批次时间](adr/019-gpu-session-protocol.md)
- [ADR-149 在 CUDA 批次计时前留出一个 CPU 配额周期](adr/149-cuda-batch-pause.md)
- [ADR-020 GPU 任务服务硬期限与有界控制回调](adr/020-gpu-task-control.md)
- [ADR-022 私有控制器命名空间与预约工作目录](adr/022-gpu-controller-namespace.md)
- [ADR-023 共用离线 GPU 运行模块与容器回收](adr/023-gpu-offline-runtime.md)
- [ADR-024 异常退出后的私有存储回收](adr/024-gpu-crash-storage-recovery.md)
- [ADR-025 GPU 执行适配器与结算边界](adr/025-gpu-execution-adapter.md)
- [ADR-026 GPU 启动接管与维护恢复](adr/026-gpu-startup-recovery.md)
- [ADR-027 共用启动资源检查](adr/027-gpu-startup-resource-checks.md)
- [ADR-028 固定 CUDA 启动用例与中断检查](adr/028-gpu-startup-kernel-checks.md)
- [ADR-029 整控制器故障与独立恢复检查](adr/029-gpu-controller-lifecycle-checks.md)
- [ADR-030 完整 GPU 启动、私有凭证与就绪事务](adr/030-gpu-complete-startup-and-receipts.md)
- [ADR-031 GPU worker 生命周期与当前凭证](adr/031-gpu-worker-lifecycle.md)
- [ADR-032 保存 GPU 成绩并按题目版本记录学习进度](adr/032-gpu-persisted-evidence.md)
- [ADR-033 检查 GPU 可用性、单独计算额度和排空预约](adr/033-gpu-admission-and-drain.md)
- [ADR-035 CUDA 内容校验、候选组合与正常队列验收](adr/035-cuda-content-and-review.md)
- [ADR-084 GPU 控制事务先取得更新表锁](adr/084-gpu-control-table-lock-order.md)
- [ADR-130 在同一矩阵用例中复用相同点积](adr/130-cuda-matrix-validation.md)

<a id="topic-9"></a>

## 容器隔离、编译和设备访问

- [RFC-021 GPU 容器部署的独立任务监督](rfcs/021-gpu-container-supervision.md)
- [RFC-025 区分宿主与 nvproxy guest 的设备编号](rfcs/025-nvproxy-guest-device-identity.md)
- [RFC-027 rootless worker 的启动 OOM 配置](rfcs/027-rootless-worker-oom-contract.md)

- [ADR-037 先验证可信容器的独立监督与接管](adr/037-trusted-container-supervision.md)
- [ADR-038 用独立配置验证容器内的直接 OCI runsc](adr/038-nested-runsc-container.md)
- [ADR-039 通过固定容器身份建立受信控制通道](adr/039-container-control-transport.md)
- [ADR-040 持久容器身份与仅清理旧调用的恢复](adr/040-durable-container-ownership.md)
- [ADR-041 可信控制端容器与共用宿主身份](adr/041-containerized-control-identity.md)
- [ADR-042 容器恢复与数据库预约绑定](adr/042-container-recovery-database-fence.md)
- [ADR-043 容器内无设备 CUDA 编译](adr/043-device-free-container-compilation.md)
- [ADR-044 容器任务的版本化总预算](adr/044-container-workload-budget.md)
- [ADR-045 在可信控制容器内发起隔离编译](adr/045-containerized-compilation-control.md)
- [ADR-046 本地 CUDA 驱动制品与无设备检查](adr/046-local-cuda-driver-artifacts.md)
- [ADR-050 单卡容器任务与持久设备记录](adr/050-single-card-container-task.md)
- [ADR-051 容器任务的完整内核调用](adr/051-container-kernel-execution.md)
- [ADR-052 容器 GPU 环境与任务结算](adr/052-container-gpu-environment.md)
- [ADR-053 容器内固定内核启动检查](adr/053-container-kernel-startup-checks.md)
- [ADR-054 容器资源与隔离启动检查](adr/054-container-resource-startup-checks.md)
- [ADR-055 容器控制器故障与新实例恢复](adr/055-container-controller-faults.md)
- [ADR-056 容器完整启动、私有凭证与就绪发布](adr/056-container-complete-startup.md)
- [ADR-057 容器 worker 镜像、私有配置与 PostgreSQL 入口](adr/057-container-worker-deployment.md)
- [ADR-058 用同一份源码构建四个 GPU 站点镜像](adr/058-gpu-release-artifacts.md)
- [ADR-080 guest UVM 编号绑定固定 runsc](adr/080-nvproxy-guest-device-identity.md)
- [ADR-081 固定 rootless worker 的有效 OOM 设置](adr/081-rootless-worker-oom-contract.md)

<a id="topic-10"></a>

## 进程归属、占用检查与退出

- [RFC-029 控制器故障中的原任务退出观察](rfcs/029-controller-termination-observation.md)
- [RFC-031 GPU 源码发送前的通道检查点](rfcs/031-gpu-preparation-checkpoints.md)
- [RFC-032 GPU 管理查询的进程命名空间](rfcs/032-gpu-observer-pid-namespace.md)
- [RFC-033 GPU PID 采样与归属核对的顺序](rfcs/033-gpu-pid-observation-order.md)
- [RFC-034 在 NVML 采样前后各做一次完整 SMI 查询](rfcs/034-gpu-inventory-sampling-window.md)
- [RFC-035 已退出但仍可完整读取的 GPU 成员身份](rfcs/035-exited-gpu-process-identity.md)
- [RFC-036 查询窗口内绑定 GPU 进程句柄](rfcs/036-sampled-gpu-process-handles.md)
- [RFC-037 控制器退出观察共享检查时钟](rfcs/037-controller-fault-observation-checkpoints.md)
- [RFC-038 嵌套 sandbox 的 OOM 淘汰优先级](rfcs/038-nested-sandbox-oom-priority.md)
- [RFC-039 退出期间的当前查询身份](rfcs/039-terminating-task-sampled-identities.md)

- [ADR-047 控制容器中的宿主进程归属](adr/047-container-host-process-observation.md)
- [ADR-048 容器内 NVIDIA 管理观察](adr/048-container-nvml-observation.md)
- [ADR-049 核对 GPU 上全部进程的来源](adr/049-container-full-device-inventory.md)
- [ADR-083 控制器故障后确认任务是否退出](adr/083-controller-termination-observation.md)
- [ADR-085 源码发送前强制检查共享通道时钟](adr/085-gpu-preparation-checkpoints.md)
- [ADR-086 管理查询必须证明完整宿主 PID 视野](adr/086-gpu-observer-pid-namespace.md)
- [ADR-087 完整 PID 采样处于同一次归属核对内](adr/087-gpu-pid-observation-order.md)
- [ADR-088 保存包围 NVML 的两次完整 XML 样本](adr/088-gpu-inventory-sampling-window.md)
- [ADR-089 完整已退出成员身份与存活检查分开](adr/089-exited-gpu-process-identity.md)
- [ADR-090 以查询内进程句柄确认采样成员的退出](adr/090-sampled-gpu-process-handles.md)
- [ADR-091 EOF 后共享检查时钟并读取新状态](adr/091-controller-fault-observation-checkpoints.md)
- [ADR-092 优先淘汰原嵌套 sandbox](adr/092-nested-sandbox-oom-priority.md)
- [ADR-093 受控退出也使用同次查询身份](adr/093-terminating-task-sampled-identities.md)

<a id="topic-11"></a>

## GPU 站点的发布和恢复

- [RFC-022 发布 GPU 站点并在原数据库上恢复服务](rfcs/022-gpu-release-coordination.md)
- [RFC-026 在独立临时站点验证 GPU 发布和恢复](rfcs/026-gpu-site-hardware-rehearsal.md)
- [RFC-028 未开放 GPU 候选启动失败后的 CPU 回退](rfcs/028-failed-gpu-startup-cpu-rollback.md)
- [RFC-040 首次开放 GPU 站点时没有收到确认怎么办](rfcs/040-initial-gpu-exposure-acknowledgement.md)
- [RFC-041 统一 CPU/GPU 发布命令](rfcs/041-public-gpu-deployment-entry.md)

- [ADR-059 GPU 协调器绑定原节点身份](adr/059-gpu-deployment-attachment.md)
- [ADR-061 协调器 worker 配置绑定原节点与发布代](adr/061-generation-bound-worker-config.md)
- [ADR-062 GPU 私有配置的有序持久发布](adr/062-durable-gpu-configuration-publication.md)
- [ADR-063 GPU worker 容器的原实例生命周期](adr/063-durable-gpu-worker-lifecycle.md)
- [ADR-064 核对发布环境和原 GPU 评测进程的就绪状态](adr/064-gpu-release-readiness-observation.md)
- [ADR-065 在原数据库上恢复原 GPU worker](adr/065-original-database-gpu-worker-recovery.md)
- [ADR-066 固定 CUDA 候选检查与原提交保留](adr/066-gpu-candidate-queue-verification.md)
- [ADR-067 排空 GPU 任务后冻结数据库](adr/067-gpu-drained-database-freeze.md)
- [ADR-068 候选验证按原启动实例分轮](adr/068-gpu-candidate-verification-rounds.md)
- [ADR-069 准备 GPU 候选站点并在中断后继续](adr/069-recoverable-gpu-candidate-preparation.md)
- [ADR-070 先记录选用的数据库，再开放 GPU 站点](adr/070-durable-gpu-exposure-decision.md)
- [ADR-071 排空任务并冻结原库后移除 GPU 配置](adr/071-durable-gpu-configuration-retirement.md)
- [ADR-072 根据站点是否开放选择 GPU 发布恢复步骤](adr/072-coordinated-gpu-release-recovery.md)
- [ADR-082 未开放 GPU 候选的有界 CPU 回退](adr/082-unexposed-gpu-startup-abort.md)
- [ADR-094 首次开放 GPU 站点后未收到确认时复用原实例](adr/094-initial-gpu-exposure-acknowledgement.md)
- [ADR-095 在同一发布命令中选择 CPU 或 GPU 恢复流程](adr/095-public-gpu-deployment-dispatch.md)

<a id="topic-12"></a>

## 任务容器的启动和清理

- [RFC-048 GPU 任务异常后的重复清理核对](rfcs/048-confirm-original-task-cleanup.md)
- [RFC-050 受信任务容器的启动时限与首次就绪读取](rfcs/050-trusted-supervisor-readiness-observation.md)
- [RFC-051 Docker 创建响应超时后的任务容器恢复](rfcs/051-delayed-task-container-creation.md)
- [RFC-054 半核任务容器的创建和就绪时限](rfcs/054-workload-launch-deadlines.md)

- [ADR-108 在 GPU 任务异常后核对已经移除的原容器](adr/108-confirm-original-task-cleanup.md)
- [ADR-112 受信监督器先确认启动时限，再发布完整就绪记录](adr/112-trusted-supervisor-readiness-observation.md)
- [ADR-113 保留尚未确认的 Docker 创建请求](adr/113-task-container-create-recovery.md)
- [ADR-116 创建检查和受信进程就绪共用起点](adr/116-workload-launch-deadlines.md)
