# 验收索引

[返回文档首页](README.md) · [需求进度](requirements.md) · [设计与决策](decisions.md)

排查某个站点时，先核对应用版本、镜像和运行环境。下列记录按主题归类。每篇的检查范围、未通过项和后续复验对应文中注明的版本。

新增学习路径见[观测站里的动态规划](observatory.md)，三道题的[答案核对、错解和真实浏览器进度](content.md#observatory-review)可独立复验。

## 安装、升级与日常维护

- [常驻站点从 29 题升级到 46 题，实测停站时间和两份备份](acceptance-compose-postgres.md#classroom-upgrade)
- [46 道题、9 个互动示例和两种存储的实卡成绩](acceptance-compose-postgres.md#classroom-package)
- [42 道题的新站、旧题库增补和两种存储的升级检查](acceptance-compose-postgres.md#project-classroom)
- [连续检查 CPU、GPU 和指定题目，区分中途暂停、题目下线和连接异常](acceptance-compose-postgres.md#readiness-samples)
- [常驻站点升级到 `7f0d408`，实测停机时间、编辑器和升级前后的备份恢复](acceptance-compose-postgres.md#guest-status-upgrade)
- [`7f0d408` 四个发布包的验收，含游客查询 CUDA 状态和数据库试升级](acceptance-compose-postgres.md#guest-status-package)
- [GPU 进程因设备占用退出，检查 CPU、NumPy 和 CUDA 接单状态](acceptance-compose-postgres.md#readiness-monitor)
- [常驻站点升级到 `f0f9aa9`，检查按评测状态筛题和两次备份恢复](acceptance-compose-postgres.md#practice-upgrade)
- [运行满一天，CPU 与 GPU 自检期间能否提交和编辑](acceptance-compose-postgres.md#overnight-recheck)
- [在两种 Docker 存储上安装 CPU 与单卡站点](acceptance-compose-postgres.md#practice-package) · [GPU 离线期间保存草稿，恢复后继续评测](acceptance-compose-postgres.md#practice-cuda)
- [部署 runner 的命令、失败迁移和切换前后中断恢复](acceptance-hosted-ci.md#installed-runner)
- [PostgreSQL Compose 的发布包、单卡检查、备份和升级](acceptance-compose-postgres.md)
- [在四个新站点上保存游客代码](acceptance-compose-postgres.md#guest-package) · [两种存储的 30 次单卡评测](acceptance-compose-postgres.md#guest-cuda)
- [安装 `96bcb80`](acceptance-compose-postgres.md#claim-package) · [GPU 提交通过却未计入进度](acceptance-g4.md#claim-time) · [修复后的 30 次评测及批次用时](acceptance-compose-postgres.md#claim-cuda)
- [常驻站点升级、停站时长和备份恢复](acceptance-compose-postgres.md#guest-upgrade) · [12 月的备份覆盖和缺失日期](acceptance-compose-postgres.md#backup-calendar-december) · [上一次升级记录](acceptance-compose-postgres.md#claim-upgrade)
- [筛选栏修复版的安装与布局检查](acceptance-compose-postgres.md#filter-package) · [评测启动时浏览题库](acceptance-compose-postgres.md#filter-browsing) · [恢复后的常驻站点升级](acceptance-compose-postgres.md#filter-upgrade)
- [旧版计时的 30 次单卡评测和矩阵乘法重复测量](acceptance-compose-postgres.md#filter-cuda)
- [矩阵乘法的慢批次、CPU 限流与中断后的设备预约](acceptance-g4.md#docker-batch-cpu)
- [主机重装后更换服务凭据，恢复学习记录并重新评测](acceptance-compose-postgres.md#reinstalled-host)
- [按故障时间查询六个服务的日志](acceptance-compose-postgres.md#site-log-history) · [在站点的 Docker 引擎上验证三组轮换设置](acceptance-compose-postgres.md#site-log-rotation)
- [恢复六个历史日期的定时备份，验证单独保存的摘要](acceptance-compose-postgres.md#saved-checksums)
- [共享显卡占用期间的页面、接单与凌晨自动备份恢复](acceptance-compose-postgres.md#scheduled-checksum-restore)
- [编辑区加宽后的升级、评测和浏览检查](acceptance-compose-postgres.md#writing-upgrade) · [同一站点的五种窗口对照](acceptance-editor.md#writing-live)
- [两种 Docker 存储上的 CUDA 评测、启动重试与矩阵优化](acceptance-compose-postgres.md#results-cuda)
- [跨页面草稿保护、成绩计时与两种存储的升级演练](acceptance-compose-postgres.md#results-package)
- [常驻站点升级后保留原会话和成绩](acceptance-compose-postgres.md#results-upgrade) · [五种尺寸的代码区对比](acceptance-editor.md#live-workspace)
- [新版编辑区的固定发布包与升级演练](acceptance-compose-postgres.md#editor-package)
- [WASI 空闲复查期间和完成后的两次正式提交](acceptance-compose-postgres.md#idle-recheck)
- [CPU 复查状态](acceptance-compose-postgres.md#recheck-status) · [GPU 首次启动、两路日志交错和轮换](acceptance-compose-postgres.md#gpu-refresh-status)
- [Docker 重启后的状态查询、连续 13 天的备份和独立恢复](acceptance-compose-postgres.md#reboot-socket)
- [在原地址恢复服务、检查连续 15 天的备份并复验两个定时恢复点](acceptance-compose-postgres.md#december-recovery)
- [修复导航焦点后，两个 CPU 站点的安装和编辑器复测](acceptance-compose-postgres.md#navigation-package)
- [一键安装 CPU 站点、再次启动和保留原版本](acceptance-compose-postgres.md#default-cpu-start)
- [笔记本编辑布局和错解提示的发布包](acceptance-compose-postgres.md#laptop-package)
- [首次提供公开样例差异的版本及本地辅导](acceptance-compose-postgres.md#feedback-package)
- [在临时 GPU 站点复验做题、成绩和账号隔离](deployment/gpu.md#cuda-practice)
- [经典存储与 containerd 的单卡启动时间、站点状态和镜像核对](acceptance-compose-postgres.md#logs-gpu)
- [GPU 在线恢复、等待超时和就绪确认](acceptance-compose-postgres.md#recover-gpu-ready)
- [常驻站点的加密备份、按日检查与断网恢复](acceptance-compose-postgres.md#backup-history)
- [从备份恢复可做题的站点，跨引擎保留 CPU 和 CUDA 成绩](acceptance-compose-postgres.md#restored-site)
- [SQLite Compose 的安装、离线队列和恢复](acceptance-compose.md)
- [单机容器的日志轮换和旧安装兼容性](acceptance-compose.md#log-rotation)
- [GPU 站点的整站发布与中断恢复](acceptance-gpu-site.md)
- [单卡启动故障和修复](acceptance-gpu0-startup.md)
- [GitHub Actions 与 HTTPS 并发检查](acceptance-hosted-ci.md)
- [本机 HTTPS 实测，6 人和 12 人同时提交时的排队与处理时间](acceptance-hosted-ci.md#local-capacity)
- [提交偶发 502 时的代理连接复验](acceptance-hosted-ci.md#proxy-keepalive)
- [部署状态查询、错误路径与实际 HTTPS 恢复](acceptance-hosted-ci.md#deployment-status)
- [11 月 13 日至 15 日的 CPU 和四镜像发布包](acceptance-current-releases.md)
- [构建目录权限和非 root 镜像](acceptance-image-staging.md)
- [旧站升级前的 CPU 发布包检查](acceptance-upgrade-preparation.md)
- [从 10 月 24 日的题目反馈版升级 CPU 站点](acceptance-f-current.md)

## 做题体验和早期版本

- [编辑器、手机排版、键盘操作和知识导航](acceptance-editor.md)
- [按日期对比改对前后的代码，从题面查找私人笔记](acceptance-editor.md#notebook-and-calendar)
- [在离线手册里按题目 ID 找练习](acceptance-editor.md#practice-book)
- [在原编辑器里看样例结果，区分查询重试和再次运行](acceptance-editor.md#run-in-editor)
- [按评测状态找题，暂停接单和进程离线后的列表与草稿](acceptance-editor.md#practice-readiness) · [未登录时查询本题是否恢复](acceptance-editor.md#guest-readiness)
- [游客写代码后登录、确认账号和处理草稿冲突](acceptance-editor.md#guest-draft)
- [两个页面同时保存，或从旧页面发起评测](acceptance-editor.md#draft-conflicts)
- [网页交卷断线后的重试、额度和继续编辑](acceptance-editor.md#submission-retry)
- [个人成绩页的排队与处理时间](acceptance-editor.md#submission-timing)
- [默认分栏和手机编辑区能看见多少行代码](acceptance-editor.md#visible-code)
- [公开样例答错后的反馈和隐藏用例检查](acceptance-editor.md#answer-feedback)
- [从错解找到热身题、教程和同版通过记录](acceptance-editor.md#review-steps)
- [NumPy 注意力机制练习](acceptance-numpy-attention.md)
- [A 从教程到第一次正式提交](acceptance.md)
- [B1 学习记录与社区](acceptance-b1.md)
- [B2 多语言练习、项目与公开作品](acceptance-b2.md)
- [C 专业练习、组织与学习辅导](acceptance-c.md)
- [D 题库筛选、挑战与成就](acceptance-d.md)
- [D3 Docker 资源检查修正](acceptance-d3.md)
- [E 有状态 Python 类与 API](acceptance-e.md)
- [F 按题目版本反馈和升级](acceptance-f.md)

## GPU 开发期间的分项检查

G1 至 G71 是开发期间的检查编号。部分检查只需要 CPU、文件锁或临时数据库。想确认哪些路径在显卡上运行过，可从[整站发布](acceptance-gpu-site.md#public-command-success)和[单卡实测](acceptance-compose-postgres.md#current-package)开始。

### 内核、设备和执行流程

- [G1 CUDA 内核契约与真实正确性基础](acceptance-g1.md)
- [G2 GPU 设备故障、终止与恢复组件检查](acceptance-g2.md)
- [G3 GPU 预约、所有权与租约组件](acceptance-g3.md)
- [G4 GPU 交互执行与计时实现进度](acceptance-g4.md)
- [G5 不占 GPU 的任务控制链验证](acceptance-g5.md)
- [G6 GPU 控制连接与占用监测组件](acceptance-g6.md)
- [G7 离线运行环境与容器回收](acceptance-g7.md)
- [G8 异常退出后的私有存储回收](acceptance-g8.md)
- [G9 执行适配器与数据库结算连接](acceptance-g9.md)

### 恢复、启动和成绩

- [G10 启动接管与维护恢复](acceptance-g10.md)
- [G11 启动资源检查](acceptance-g11.md)
- [G12 固定 CUDA 启动检查的协议与中断边界](acceptance-g12.md)
- [G13 控制器故障、独立终止与新调用恢复](acceptance-g13.md)
- [G14 完整启动编排、私有凭证与就绪事务](acceptance-g14.md)
- [G15 宿主 GPU worker 生命周期](acceptance-g15.md)
- [G16 GPU 持久成绩与私有反馈](acceptance-g16.md)
- [G17 GPU 健康准入与部署排空](acceptance-g17.md)

### 编辑器、内容与榜单

- [G18 CUDA 编辑、公开题目包与资源筛选](acceptance-g18.md)
- [G19 CUDA 内容校验与候选验收工具](acceptance-g19.md)
- [G20 GPU 分享、分组计时榜与表单布局](acceptance-g20.md)

### 隔离、容器控制与编译

- [G21 可信容器监督基础的 CPU 验证](acceptance-g21.md)
- [G22 容器内 runsc 的 CPU 验证](acceptance-g22.md)
- [G23 容器控制通信与 CPU 恢复](acceptance-g23.md)
- [G24 持久容器身份与升级清理](acceptance-g24.md)
- [G25 容器化可信控制端、UID 与跨容器恢复](acceptance-g25.md)
- [G26 数据库预约与持久容器恢复](acceptance-g26.md)
- [G27 容器内 CUDA 编译与无设备验证](acceptance-g27.md)
- [G28 容器任务预算与内存超限恢复](acceptance-g28.md)
- [G29 容器内编译控制与故障恢复](acceptance-g29.md)

### 驱动、设备和容器启动

- [G30 本地驱动制品与无设备容器验证](acceptance-g30.md)
- [G31 可信控制容器的宿主进程观察](acceptance-g31.md)
- [G32 控制容器的 NVIDIA 管理查询](acceptance-g32.md)
- [G33 容器完整设备进程来源](acceptance-g33.md)
- [G34 单卡设备配置与持久恢复边界](acceptance-g34.md)
- [G35 容器内核调用与取消清理](acceptance-g35.md)
- [G36 容器环境身份与任务结算](acceptance-g36.md)
- [G37 容器内固定内核启动检查](acceptance-g37.md)
- [G38 容器资源与隔离启动检查](acceptance-g38.md)
- [G39 容器控制器故障与新实例恢复](acceptance-g39.md)
- [G40 容器完整启动与就绪发布](acceptance-g40.md)
- [G41 容器 worker 命令、镜像与数据库部署](acceptance-g41.md)

### 发布包与评测进程

- [G42 四镜像 GPU 发布制品](acceptance-g42.md)
- [G43 GPU 发布协调的原节点绑定](acceptance-g43.md)
- [G44 无状态 Web 的持久重建与恢复](acceptance-g44.md)
- [G45 GPU worker 的发布代配置身份](acceptance-g45.md)
- [G46 GPU 配置持久发布与进程中断恢复](acceptance-g46.md)
- [G47 GPU worker 生命周期与协调器中断恢复](acceptance-g47.md)
- [G48 核对发布环境和 GPU 评测进程的就绪状态](acceptance-g48.md)
- [G49 在原数据库上恢复 GPU 评测进程](acceptance-g49.md)

### 候选站点和数据库切换

- [G50 GPU 候选队列检查与原任务清理](acceptance-g50.md)
- [G51 GPU 原代停机与数据库冻结](acceptance-g51.md)
- [G52 GPU 恢复后的独立候选验证轮次](acceptance-g52.md)
- [G53 准备候选站点并从原库恢复](acceptance-g53.md)
- [G54 开放 GPU 站点后如何保留新增数据](acceptance-g54.md)
- [G55 GPU 配置退出与后续发布](acceptance-g55.md)
- [G56 整站发布中断后如何选择恢复方向](acceptance-g56.md)

### 数据库、Web 和旧站迁移

- [G57 PostgreSQL 权限、冻结与复制验证](acceptance-g57.md)
- [G58 Web 端口恢复与中断续跑](acceptance-g58.md)
- [G59 当前 CPU 发布制品与完整恢复演练](acceptance-g59.md)
- [G60 从题目反馈版（F）迁移数据库结构](acceptance-g60.md)
- [G61 无头浏览器绘制环境与发布包复验](acceptance-g61.md)
- [G62 完整应用双数据库回归](acceptance-g62.md)

### 本地练习工具与 Compose

- [G63 本地 CUDA 无设备编译与恢复](acceptance-g63.md)
- [G64 GPU 公开任务协议与 CPU 调用链](acceptance-g64.md)
- [G65 独立容器启动流程与无设备部署复验](acceptance-g65.md)
- [G66 本地 GPU 内部生命周期与原状态恢复](acceptance-g66.md)
- [G67 本地固定入口、管道与当前镜像检查](acceptance-g67.md)
- [G68 本地宿主状态与原控制容器生命周期](acceptance-g68.md)
- [G69 本地 GPU 公开命令与实际 CPU 管道验证](acceptance-g69.md)
- [G70 父镜像清理、桥接退出同步与无设备工具验证](acceptance-g70.md)
- [G71 当前默认 Compose 的完整重放](acceptance-g71.md)
