# PostgreSQL Compose 的独立验收

更新于 2026-12-14。[当前自部署制品](#current-package)包含 27 道 CPU 题和 2 道 CUDA 题。GPU、CPU、本地 AI、同卷重建与 PostgreSQL 备份恢复分别记录到实际运行的版本。既有站点也有独立的[跨版本切换和中断恢复记录](#compose-site-upgrade)。[运行手册](deployment/compose-postgres.md)。

<a id="current-package"></a>
<a id="native-form-package"></a>

## 当前推荐的四个发布包

新站默认使用 `1376ae9`。启动器根据 Docker 的存储方式和是否启用 CUDA 选择下表中的一个包。已有站点保留原版本。[安装与升级](deployment/compose-postgres.md)

这版修复了普通表单在提交被拒后丢失输入的问题。即使关闭 JavaScript，遇到评测暂停或额度不足时也能[继续编辑刚才输入的代码](acceptance-editor.md#native-rejections)。已有草稿保留到学员主动保存或成功发起评测。

| 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-13-editor-1376ae9-cpu` | `7b06d9fce04dd552bba1be1508af8ff0628caf4ef48a0e97d384819654f85fa2` |
| 经典 | CPU 和单卡 CUDA | `2026-12-13-editor-1376ae9-four-image` | `34b4fcc544aa65bcb052d576a48642e625259fcf4b8514a5f47064abdd7e7813` |
| containerd | CPU | `2026-12-13-editor-1376ae9-cpu-oci` | `3e6f7e7d07d6340eed3d4f7f1579dc082f5cac5444672715a118ce864a8d561b` |
| containerd | CPU 和单卡 CUDA | `2026-12-13-editor-1376ae9-four-image-oci` | `5161a5d389a72c0310a61809880d089c95608eafea9fb837c2122589ee763051` |

### CPU 评测和数据库

2026 年 12 月 13 日构建的四个包包含相同的 1,192 个源码文件，均与 `1376ae9` 一致。与上一版 `e1941ee` 相比，题库、数据库迁移和 WASI 评测策略不变，GPU 评测进程的源码摘要有变化。

每个包都导入了对应的 Docker 引擎，通过 140 项 WASI 启动检查。测试账号运行公开样例，提交错解和正确答案，确认个人进度后删除账号。另有 11 组浏览器检查覆盖了双语题库、本地提交、专业题型、组织课程等功能。暂停入队期间，既有任务正常完成，恢复后可以接收新提交。经典 CPU 包还完成了[从题目反馈版升级](acceptance-f-current.md#native-form-upgrade)。

### 四镜像包的无设备检查

首次在 containerd 上运行时，测试工具在创建 PostgreSQL 容器 4 秒后超时。Docker 稍后才列出该容器。核对完整 ID、测试标签、镜像、挂载和未启动状态后，清理了该容器及本次的卷、网络和私有配置。

换用 `a160f73` 的[检查工具](deployment/container-gpu-worker.md#测试数据库创建超时)后，两个四镜像包各通过 10 项检查。另在两套引擎上分别将真实测试容器的创建推迟 5 秒，工具均找到了正确的容器并按完整 ID 清理，过程中没有启动它。检查工具的变更未改变包内程序或评测策略。这里的检查不访问显卡。

<a id="native-cuda"></a>

### 关闭 JavaScript 后在单卡站点提交

在使用 containerd 的独立站点上，第一次启动 GPU 评测进程时，其他作业在第 9 项自检后占用了显卡。原卡空闲后，原容器重新通过 24 项检查。两道 CUDA 题都能接单，CPU 也通过了 140 项自检。另用本地 CPU 模型生成了一条辅导提示，原有正式成绩保持不变。

学员在 320 像素宽的英文页面保存了一份旧草稿，然后输入刚好 20,000 个 UTF-8 字节的 CUDA 向量加法代码。暂停接单后，提交返回 503。文本框仍有新代码，导出的草稿、提交和两类额度都没有变化。学员手动保存、恢复接单后，正式提交一次就通过了 6 个用例。导出中的源码与输入逐字一致。另一个账号完成了向量加法的公开运行、正式提交、三份针对性错解和最后一次正确提交，六次结果都符合预期。

### 矩阵乘法遇到外部占卡

矩阵乘法的公开运行和第一次正式提交均通过，三份错解均判为答案错误。第六次提交时，其他作业占用了显卡。学员看到「评测服务故障，请稍后重试」。账号导出保留了这次故障和原代码。前五次共计入 810 整卡秒，最后一次在执行前失败，原先预约的 180 秒已退还。

此时运维指标显示 GPU 队列为空，设备仍有一条预约。核对数据库后确认，它属于第六次提交。学员的额度已经退还，但设备仍需由原进程确认清理完毕。处置步骤见[原任务或设备仍有未完成工作](deployment/compose-postgres.md#reserved-gpu-recovery)。

主机随后重启，原测试引擎停止运行。中断时的账号、预约和数据卷均已保留。下面的整组检查使用全新的测试站点，原任务的恢复仍需另行确认。

<a id="native-cuda-replay"></a>

### 在独立站点重跑两道 CUDA 题

12 月 13 日和 14 日，经典存储和 containerd 两个四镜像包先后在 GPU 0 上完成整组检查。每个站点都通过 24 项 GPU 和 140 项 CPU 自检。浏览器取得了本地模型生成的提示，正式成绩保持不变。

每个站点都完成了以下 15 次 CUDA 评测。

- 矩阵乘法和向量加法各做了 6 次。公开运行和第一次正式提交通过，三份错解均判为答案错误，最后一次正确提交通过。每题的学习记录都显示 5 次正式提交、2 次通过。用中文桌面和英文手机页面核对了领域及知识点下的记录。
- 关闭 JavaScript 后，评测暂停时输入的 20,000 字节代码仍可手动保存。恢复接单后，正式提交通过 6 个用例。账号导出中的代码与输入一致。
- 两份矩阵乘法实现各通过 6 个用例。重新打开第一份代码时，第二份草稿保持原样。

下表是成绩页显示的批次往返时间中位数。每一行的两份提交来自同一评测环境。

| 镜像存储 | 直接累加 | 共享内存分块 |
| --- | --- | --- |
| 经典 | 11.270 ms | 11.319 ms |
| containerd | 11.980 ms | 11.326 ms |

删除合成账号后，两个测试站的账号、草稿、提交和设备预约均为零。每站清理了 6 个容器、2 个网络和 2 个卷。重启前那次中断的测试站单独保留。

<a id="practice-records-package"></a>

## 按领域查看练习记录的版本

`e1941ee` 增加了[按领域或知识点查看练习记录](editor.md#subject-records)的入口，修复了手机页头加载时的跳动。与学习路径版相比，题库、数据库迁移和 WASI 评测策略保持不变，GPU 评测进程的源码摘要有变化。已有站点继续使用安装时选定的包。[安装与升级](deployment/compose-postgres.md)

| 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-13-evidence-cpu-2` | `11bfc91b77b264872fbf81d849fd894393066babbd3c85cf58e4dba93627807c` |
| 经典 | CPU 和单卡 CUDA | `2026-12-13-evidence-four-image-2` | `99cd3fbd141303d96a180ebef8c8217ea16d711b626f862d1c60fd8364d028cb` |
| containerd | CPU | `2026-12-13-evidence-cpu-oci-2` | `970454227c50035236f90252e103795726712344cc2755030740ddb92d3be16e` |
| containerd | CPU 和单卡 CUDA | `2026-12-13-evidence-four-image-oci-2` | `393c83f9537324427618220054606abc924016ac8dbda7e48959741d2d9bad81` |

四套包都来自同一份源码快照，共 1,180 个文件。每套包都导入了对应的 Docker 存储，分别通过 140 项 WASI 启动检查，验证了浏览器提交、历史记录、账号删除、暂停入队和队列恢复。两个四镜像包另通过 10 项无设备预检。经典 CPU 包经过[题目反馈版升级演练](acceptance-f-current.md#practice-records-upgrade)。

验证这些镜像时使用了 `8e1f669` 的验收工具。与 `e1941ee` 相比，只有 `tests/browser_community.py` 不同。它会在手机上打开「更多」再核对登录账号。[问题复现与托管检查](acceptance-hosted-ci.md#practice-records)

### 单卡评测与练习记录

两套独立站点各用一张 RTX 3090，分别通过 24 项启动检查和 14 次 CUDA 评测。向量加法和矩阵乘法各运行一次公开样例、正式提交两次正确解和三次错解。每题的中英文领域页和两个知识点页都显示五次正式结果、两次通过，链接指向最近一次通过和最近一次未通过的提交。

另外两次矩阵乘法通过浏览器提交，每次都通过 6 个用例。打开第一份提交后，仍能回到第二份草稿。下表是评测控制器记录的批次往返时间中位数，每行的两次提交使用同一环境。两站使用不同的物理卡，只在同一行内比较两份代码。

| 镜像存储 | 直接累加 | 共享内存分块 |
| --- | --- | --- |
| 经典 | 11.022 ms | 11.425 ms |
| containerd | 12.211 ms | 15.459 ms |

containerd 站点第一次启动时，显卡在第 23 项检查后被其他进程占用。原评测进程退出，数据库没有待处理任务和设备预约。等到显卡持续空闲后，用[原容器 ID 恢复](deployment/compose-postgres.md#idle-worker-restart)，重新通过了全部 24 项检查。

两站均使用本地 CPU 模型生成了提示。正式成绩保持不变。删除测试账号后，各站的用户、提交和显卡预约数均为零。临时容器、网络、数据库卷和测试引擎均已清理或停止。

<a id="recover-gpu-ready"></a>

### 从启动 GPU 到接受提交

2026 年 12 月 13 日，用维护工具 `c190d2f` 的 [`recover-gpu --wait-ready`](deployment/compose-postgres.md#idle-worker-restart) 检查了两个站点。新参数由主机上的维护工具解析，站点继续使用各自的镜像。

| 场景 | 实测结果 |
| --- | --- |
| 常驻站点已升级，原容器正在运行 | 在 `40a084b` 站点按升级记录核对原容器。测试禁用了启动分支，返回 `initial_phase=running` 和 `phase=ready`。所有服务的容器 ID 和启动时间都保持不变。 |
| 临时站点仍在自检 | 在 `e1941ee` 经典四镜像包的独立站点，把等待时间设成 7 秒。到期后命令返回 1，标准输出为空，原进程继续自检。算上安装和发布包核验，命令共用时约 19 秒。 |
| 等待期间原进程退出 | 确认临时站点没有账号、提交或设备预约后，正常停止测试用的 GPU 进程。它已通过前三项检查。观察命令报告进程退出，返回 1，未发起第二次启动。 |
| 按首次安装记录恢复 | 使用原容器完整 ID，等 GPU 2 和 Slurm 连续 90 秒采样空闲后启动一次。24 项自检全部通过。自容器启动到返回 `phase=ready` 用了 14 分 51 秒，含空闲采样和安装核验共 16 分 49 秒。Web、CPU 和 PostgreSQL 的启动时间保持不变。 |

返回 `ready` 后，在临时站点注册一个测试账号，通过正常提交入口检查了两道题。

- **CUDA 向量加法**的参考解先通过公开运行和正式提交，随后三份错解均判为答案错误。再次正式提交参考解，结果通过。六次评测使用同一次启动的 GPU 进程，环境指纹一致。
- **只累加正数**的五份 Python 程序经过 WASI 评测，依次得到答案错误、语法错误、运行错误、超时和通过。网页状态与 API 返回的正式结果逐份一致。

删除测试账号后，临时库里的账号、提交和显卡预约数均为零。另有 260 项 Compose 测试覆盖初装、发布、备份、恢复和命令超时。21 项 PostgreSQL 测试核对了只读事务、原进程心跳、暂停和预约。

<a id="restored-site"></a>

### Docker 重启后，在另一套引擎继续做题

2026 年 12 月 13 日，在同一台主机的两套独立 rootless Docker 上，使用 `e1941ee` 的两种四镜像包验证了[从加密备份重建站点](deployment/compose-postgres.md#site-from-backup)。站点只监听回环地址，使用合成账号。

1. **重启前**，使用经典存储的站点在 GPU 2 上通过了 24 项自检。学员正式通过「只累加正数」和 CUDA 向量加法。确认没有待处理任务、设备预约或活动日志后，正常停止测试用的 GPU 进程，重启这套临时 Docker。
2. **重启后**，引擎 ID、数据目录、卷和五个容器的 ID 保持不变，socket 的文件身份变了。原账号仍可读到两份成绩。CPU 重新自检后，新提交也通过了。原 GPU 进程保持退出，`recover-gpu` 在启动前拒绝了已更换的 socket。登记过的备份来源仍可用于创建加密备份。没有改写安装或挂载记录。
3. **恢复到 containerd 时**，用同一应用的 containerd 包核对了 36 项迁移、业务数据和序列。原账号能登录，原 API 令牌能读取三份成绩。新站使用 GPU 3，通过全部 24 项自检。再次提交 Python 和 CUDA 答案都通过，两张卡的环境指纹不同。
4. **回到经典存储时**，在空引擎恢复含五份成绩的备份，只启用 CPU。两份 CUDA 成绩保留了各自的原始环境。五份历史结果都能打开，新的 Python 提交也通过。GPU 健康状态为 `unavailable`，符合这次配置。

| 备份或恢复时点 | 账号 | 草稿 | 正式提交 | 题数 |
| --- | ---: | ---: | ---: | ---: |
| 原站重启并再次提交后 | 1 | 2 | 3 | 29 |
| containerd 站点两次新提交后 | 1 | 2 | 5 | 29 |
| 仅启用 CPU 的站点再次提交后 | 1 | 2 | 6 | 29 |

开发中，第一次恢复写完数据库卷后，因误用空站初始化参数而中止。此时还没有启动入口。修正后从原备份读取初始化设置，重新创建接收目录和卷。

另一次在 GPU 提交运行时备份。工具可以核验这份备份，但拒绝把任务和预约带到另一套控制器。最初是在写入新卷时拒绝，后来把检查提前到断网预检，并保留写入时的复核。用同一份密文复测时，接收端没有留下安装目录、容器或卷。任务结束后取得的新备份通过了恢复。

### 恢复本地辅导和完整站点

用另一套独立的 CPU 站点验证了两个新卷的恢复。原辅导凭据和恢复后的摘要一致。浏览器通过 Web 实际请求了本地模型，检查了私有学习计划和提示，正式成绩没有变化。模型镜像由接收端单独准备。

最后用已提交的 `e485d90` 工具，在空引擎上恢复一份带辅导凭据的备份，同时选择 `--ai` 和 GPU 2。应用使用 `e1941ee` 的经典四镜像包。准备结束时有两个新卷，尚未启动站点。随后启动 PostgreSQL、初始化服务、Web、CPU 评测、GPU 评测和本地辅导。GPU 通过 24 项检查，同一站点的 Python 和 CUDA 正式提交均通过，浏览器收到了本地模型的提示，正式成绩保持不变。

本地 373 项回归测试全部通过。各次演练结束后均核对了测试账号和设备预约，清理了临时容器、卷和合成备份，停止了两套测试引擎。常驻站点的 Docker 和主机均未重启。这里验证的是在独立引擎恢复站点，原安装更换 socket 后的 GPU 原地重启仍不可用。

<a id="continuing-paths-package"></a>

## 继续学习路径版

`c2e2d82` 开始支持从成绩页继续学习。加入学习路径后，学员可以从「我的学习」和成绩页[继续做下一题](editor.md#continuing-paths)。旧版 WASI 成绩即使没有记录解释器版本，也可以查看和导出。已安装的站点继续使用当前版本。[安装与升级](deployment/compose-postgres.md)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-13-paths-cpu-1` | `d750c235842d02e57a57549c2fe98c22411b3f5607d388eae1b2d167852245d8` |
| 经典 | CPU 和单卡 CUDA | `2026-12-13-paths-four-image-1` | `41fefc4e7caf53838432b150d4522d411a8a6d03ad89814fcdb0025ef59148c1` |
| containerd | CPU | `2026-12-13-paths-cpu-oci-1` | `3357e2cc238417e2458a156e808211e5e16d2f6fd9d6da8cc8cc5aaba263d545` |
| containerd | CPU 和单卡 CUDA | `2026-12-13-paths-four-image-oci-1` | `ec56f41d0ebfaa53ac1ea88a932b9d06b603df8fcf2c66eb04831361c204ac03` |

四个包来自同一份源码快照，共 1,166 个文件。与[前置知识版](#prerequisite-package)相比，题目数据和数据库迁移保持不变。CPU 评测策略和 GPU 评测进程的源码摘要有变，已在新镜像上重新验证。每个包分别通过 140 项 WASI 启动检查，浏览器核对了公开运行、错解、正式通过、进度、账号导出和删除，还覆盖了 4 组练习与检索流程、7 组专项流程。经典 CPU 包另做了[从 10 月题目反馈版升级的演练](acceptance-f-current.md#continuing-paths-upgrade)。

### 两次单卡实测

两个四镜像包分别通过 10 项不使用 GPU 的预检。随后在两套独立的 PostgreSQL Compose 临时站点上，每次使用一张空闲 RTX 3090，运行 Web、PostgreSQL、初始化、CPU 评测、GPU 评测和本地辅导六个服务。两站均完成 24 项 GPU 启动检查，再通过普通账号执行 14 次 CUDA 评测。

- 向量加法和矩阵乘法各检查一次公开运行、一次正确的正式提交、三次典型错解，再提交一次正确解。六个错解都得到“答案错误”，再次提交正确解都通过。
- 在浏览器里另做两次矩阵乘法。每次都通过 6 个用例。学员能在自己的历史里比较计时，打开第一份代码后仍可取回第二份草稿。

| 镜像存储 | 直接累加 | 共享内存分块 |
| --- | --- | --- |
| 经典 | 11.446 ms | 11.947 ms |
| containerd | 11.092 ms | 11.932 ms |

表中数值是评测控制器记录的批次往返时间中位数，含通信和同步开销。每行的两个结果来自同一题目版本和评测环境。两次实验中分块实现都稍慢。两站使用不同显卡，不能据此比较两种镜像存储的速度。

两站均用本地 CPU 模型实际生成了提示，发送前默认不含源码，正式成绩在辅导前后保持一致。结束时各站均无测试账号、提交和设备预约，临时容器、网络和卷已清理。常驻站点仍运行[上次升级的版本](#django-5220-cutover)。

<a id="prerequisite-package"></a>

## 练习前置知识版

这一版的应用为 `927f4f5`，包含[练习前置知识](acceptance-editor.md#exercise-prerequisites)、Django 5.2.20 和[修订后的 GPU 启动时限](#workload-launch)。四个包使用同一份源码快照，共 1,157 个文件。两种 Docker 存储下，相同角色的镜像配置摘要一致。已有站点按自己的安装记录选包，更新启动脚本不会改变运行中的版本。[安装步骤](deployment/compose-postgres.md#首次准备) · [版本切换](deployment/compose-postgres.md#apply-release)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-13-links-cpu-1` | `eb760448b50902bcbe5b939cd86e941ef5fee1bdcece492a544bfbbe68997edd` |
| 经典 | CPU 和单卡 CUDA | `2026-12-13-links-four-image-1` | `96f971d87f065951664891165024891578535eb0fd228dc27b6e2e5c32270297` |
| containerd | CPU | `2026-12-13-links-cpu-oci-1` | `ecd8f445e89566d43d517c2a1fec4cc4adc39ce9d1dcd53ef4e4adeb79847dfb` |
| containerd | CPU 和单卡 CUDA | `2026-12-13-links-four-image-oci-1` | `dc698fa82e2bd6bbbc4d11eb38838ca473328db8c966693e54bb4b94d4c7a93d` |

### CPU 评测和旧站升级

四个包分别在对应的独立 Docker 引擎上导入，每个包都通过 140 项 WASI 启动检查、4 组练习和检索流程、7 组进阶浏览器检查。测试包括公开运行、错解、正式提交、暂停接单、排空和恢复。项目、组织课程和挑战页都核对了题目版本及对应的知识链接。两个纯 CPU 包的首轮进程在浏览器检查期间中断，未生成最终报告。核对并清理临时资源后，两次从头重跑均通过。

经典 CPU 包还完成了[从 10 月题目反馈版升级](acceptance-f-current.md#prerequisite-upgrade)。演练比较了 58 张表、553 行记录和 33 个序列。常驻的 PostgreSQL Compose 站点继续使用[原有版本](#django-5220-cutover)。

### CUDA 和本地辅导

两个四镜像包各通过 10 项无需显卡的预检。随后，两套独立的 PostgreSQL Compose 站点先后使用同一张空闲 RTX 3090。两站都用 `prepare_compose.py` 准备，随后通过 `compose.sh up --no-build --pull never -d` 启动六个服务。测试复用了已核对源码、模型文件和许可的本地模型镜像。两次浏览器测试都收到了模型回复，核对了私有计划、正式成绩不变和账号删除。

每个站点都完成了 24 项 GPU 启动检查。containerd 站点的日志采集进程在第 17 项后中断。核对容器 ID 和原启动时间后重新读取完整日志，评测进程一直在运行。两站分别验证了 14 次评测，站内每次评测都使用同一环境。

- 向量加法和矩阵乘法各运行一次公开样例，提交一次参考解、三次典型错解，再提交一次参考解。每道题的六次结果依次为通过、通过、三次答案错误、通过。
- 在浏览器中分别提交直接累加和共享内存分块的矩阵乘法，两种写法都通过 6 个用例。打开第一份提交的源码后，第二份草稿仍可读回。

| 镜像存储 | 直接累加 | 共享内存分块 |
| --- | --- | --- |
| 经典 | 11.265 ms | 11.233 ms |
| containerd | 10.905 ms | 11.398 ms |

表中是批量调用往返时间的中位数，包含通信和同步开销。每个站点只比较了这两份提交，无法据此判断存储方式对速度的影响。[计时方法](deployment/gpu.md#matrix-optimization-lab)

测试结束时，两站的测试账号、提交和设备预约均为零。临时容器、网络和数据卷已清理。

两个 Docker 引擎上分别验证了 CPU 和 CUDA 选包。常驻站点的选包结果仍与上一次升级清单一致。`current-release.json` 的 `sha256` 用于核对部署配置，配置中的 `release_sha256` 才对应上表的发布清单。分别核对两个文件后，摘要均匹配。首轮端口预留测试因缺少创建回环套接字的权限而失败。允许绑定回环地址后重跑，158 项回归检查全部通过。

<a id="workload-launch"></a>
## 共享主机的启动时限与空闲恢复

在常驻站点的旧启动规则下，曾观察到 Docker 的启动事件晚于五秒截止点约 0.25 秒。用固定 CPU 程序让创建响应在 2.50 秒返回、启动调用在 5.25 秒发出，两次复现了原规则下的启动失败。这个实验隔离了时间条件，实际主机发生延迟的原因仍未确定。

`d0d3254` 保留五秒创建检查，半核任务容器从同一起点计算十秒的受信入口就绪时限。固定 CPU 程序在真实 Docker 上通过 11 项监督检查，清理了 12 个自有容器。上述 5.25 秒的分派成功，创建响应延迟至 5.25 秒或启动调用延迟至 10.25 秒均被拒绝。原任务期限和五秒停止预留均保留。[时限定义](adr/116-workload-launch-deadlines.md)

经典四镜像候选包与 `d0d3254` 的 1,146 个文件逐一核对。离线转换的 containerd 包拥有相同的源码归档、四个镜像的配置摘要和 GPU 评测契约。常驻站点使用的[旧版镜像](#django-5220-package)保留原启动规则。

| 候选包 | `release.json` SHA-256 |
| --- | --- |
| 经典 Docker 四镜像 | `d5689ef0358c52d745c3c22ac9a5ac9d52ef43f88320833cb65531d92aed1b9c` |
| containerd 四镜像 | `27b4e0fc5c9b8d6894b94fef5f45770733074c176446cdaf443ea3a4685d1eae` |

两个包在对应引擎的独立 PostgreSQL 上各通过 10 项无设备 worker 检查。两个 CPU 站点各通过 140 项启动探针、4 组浏览器练习与检索流程及 7 组进阶功能检查，包含 Run、错解、正式提交、暂停与排空，辅导功能关闭。临时 CPU 数据库卷均已清理。

在共享节点上，Slurm 报告零分配时仍多次观测到设备有其他账号的进程。常驻站点与独立候选站点分别用当前发布记录和初装容器完整 ID 重新启动了原 GPU worker。两次独立站点自检分别在通过 8 项和 1 项后遇到外部进程，均在接受用户任务前退出。

维护工具 `2d2e747` 增加了可选的连续空闲采样。实测原卡空闲 90 秒后，重新核对发布包时又出现外部作业，启动前的设备复查拒绝了本次操作。`57e99c4` 可在遇到这种情况时释放锁，用原有等待期限继续观察。采样无法保证自检及后续评测期间独占设备。[在线恢复命令](deployment/compose-postgres.md#idle-worker-restart)

本地 191 项相关检查覆盖未完成初装的原密钥与文件锁、设备身份变化、等待中途重新占用和启动回执丢失。另有 32 项 PostgreSQL 检查覆盖初装空库、其他设备预约和升级恢复。

12 月 13 日在常驻站点使用 `57e99c4`，以原升级记录、`--slurm-idle` 和 `--idle-for 90` 启动原 GPU 1 容器。约 14 分 20 秒后观察到全部 24 项检查通过。健康接口同时报告 CPU 和 GPU 评测可用，GPU 心跳正常，排队任务、运行中任务和设备预约均为零。Web、CPU worker、数据库与本地辅导的容器 ID 和启动时间均与原部署一致。此站点仍运行 `40a084b` 的经典四镜像包。

同日，GPU 1 再次被其他进程占用，评测进程退出。两次恢复分别在通过 5 项和 13 项检查后遇到新的外部作业。再次确认没有排队任务、运行中任务或设备预约后，工具等待 300 秒连续空闲并启动原容器。约 14 分 13 秒后，24 项检查通过。原地址的 CPU 和 GPU 评测均恢复可用，Web、CPU 评测进程、数据库和本地模型的启动时间保持不变。空闲等待只检查过去一段时间的占用情况，无法阻止外部作业随后使用同一张卡。

### 候选包的 CUDA 提交

独立回环站点用经典 Docker 候选包和 GPU 2 继续验收。原容器通过 24 项自检，同一次启动和同一环境下完成了 14 次评测。通过普通 API 运行的两道题结果如下。每题的最后一次正式提交紧接三份错解，用来检查评测能否恢复正常。[参考解与错解复验](deployment/gpu.md#cuda-content)

| 题目 | 公开 Run | 正式参考解 | 三份错解通过的用例数 | 再次提交参考解 |
| --- | --- | --- | --- | --- |
| 向量加法 | 2/2 | 6/6 | 1/6、4/6、1/6 | 6/6 |
| 矩阵乘法 | 2/2 | 6/6 | 1/6、3/6、3/6 | 6/6 |

其余两次正式提交通过浏览器完成。矩阵乘法的直接实现和共享内存分块实现均通过 6/6，显示的批次中位时间分别为 61.484 ms 与 62.194 ms。本次分块慢 0.710 ms，差值仅适用于此次比较。从第一份成绩重新打开代码后，第二份草稿仍然存在。未登录的访客可以在 320 像素宽的英文页面阅读教程，无法访问私人比较。[矩阵优化实验](deployment/gpu.md#matrix-optimization-lab)

根据控制器记录和 Docker 的启动时刻估算，这 14 个任务容器从创建前计时到启动用了约 2.65 至 3.10 秒。超过五秒的分派由上面的固定 CPU 程序验证。三名测试用户均已删除。确认任务表为空、设备预约为零后，清理了原测试容器、网络和数据库卷，并停止了两个临时验收引擎。常驻站点仍可接受 CPU 和 GPU 评测。此轮真实显卡验收只覆盖经典 Docker 候选包。

<a id="switch-gpu"></a>
## 在原地址更换物理显卡

2026 年 12 月 12 日，使用 `7ff6e1e` 的维护命令和 `7f9fa77` 的经典四镜像包。在独立 rootless Docker 上启动 PostgreSQL、CPU 和 GPU 评测及本地模型。首次模型下载的摘要不匹配，构建中止。通过固定摘要逐一核对缓存的 llama.cpp 归档、模型和许可证后，用这些文件在断网构建步骤中重编译。首轮 GPU 0 启动在矩阵检查期间连接提前断开。确认原任务已经清理、设备空闲后，同一 worker 重启通过 24 项自检，真实 CUDA 向量加法正式提交通过。

指定当前序号时返回 `unchanged`。改选 GPU 1 后，命令从开始到恢复访问共用 18 分 33 秒，其中包含停站前的操作。维护期间验证了最终备份、独立数据库卷、原设备锁和新卡映射。GPU 1 完成 24 项自检。候选的 CPU、GPU 正误提交均分别得到 `accepted` 和 `wrong_answer` 并完成清理。

原登录会话可读回换卡前的私有草稿、CPU 及 CUDA 成绩，新卡再次接受正式 CUDA 提交。换卡前后均经浏览器取得本地 AI 回复，核对跨账号权限并删除合成账号。新卷完成在线备份、断网恢复验证和加密往返核对，最终队列与设备预约均为空。此前的版本切换中断验收另见[站点升级](#compose-site-upgrade)。[换卡操作](deployment/compose-postgres.md#switch-gpu)

<a id="django-5220-package"></a>
## Django 5.2.20 安全更新

这次更新使用提交 `40a084b` 的 1,139 个源码文件。两份 Docker 依赖清单都从同一份锁文件导出。四个包逐一通过离线校验并导入相应存储的独立 Docker 引擎，Web、CPU worker 和包含 GPU worker 的包均在对应容器里核对了 Django 5.2.20。安装时使用下表的清单摘要。[选择发布包](deployment/compose-postgres.md#首次准备)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-12-django-5220-cpu-1` | `3a6b4b8f6c352ba23c3d2cadf90795ee6d52cb6e10e24c9ee10fc82b8e5aa541` |
| 经典 | CPU 和单卡 CUDA | `2026-12-12-django-5220-four-image-1` | `5ef9f8fabc0dad31315e2dac048ece1e1d110e7307b62be74037f088a433e698` |
| containerd | CPU | `2026-12-12-django-5220-cpu-oci-1` | `55515ad4ce0fd884d2aa82573c22f4f841a99bbcb578405c4ab17dd891e47d62` |
| containerd | CPU 和单卡 CUDA | `2026-12-12-django-5220-four-image-oci-1` | `0896e9ae100ac799f49124908d831bce825e37b3d1b24796c636e1ffe8bf36be` |

在按照原锁文件重建的开发环境里，审计对 Django 5.2.18 报告了 9 条公告。升级到 5.2.20 后，默认开发组和包含评测及浏览器工具的环境均通过审计。历史数据库测试继续用原应用迁移和内容摘要，还比对了 Django 的认证、内容类型和会话应用使用的 18 个迁移文件。PostgreSQL 迁移、权限、复制和 Compose 检查共通过 64 项。正式切换前，在临时引擎上使用 `7f9fa77` 运行中站点的备份完成了升级演练。[数据库副本演练](deployment/compose-postgres.md#upgrade-copy)

两个 CPU 包分别在独立的经典 Docker 和 containerd 引擎上运行。首次在经典引擎上验证时，宿主没有传入命令行练习所需的 WASI 清单摘要，工具在本地练习检查前停止。核对本机 NumPy 运行包与两份发布清单的摘要一致后，使用新目录重新验收。两次完整验收各通过 140 项启动探针，验证了浏览器运行、错解、正式通过、学习记录、删除账号、本地练习与中英文项目筛选。还检查了专业题型、博客、题目反馈、组织、辅导关闭时的行为、挑战和类与 API 题。暂停、排空和恢复、只读监控及错误运行库拒绝启动均符合预期。两个临时数据库卷均已清理。[镜像复验方法](deployment/releases.md#重放镜像验收)

<a id="django-5220-cutover"></a>
### 在换卡后的原站点升级

12 月 12 日从 `7f9fa77` 升级到上表的经典四镜像包。站点沿用先前选择的 GPU 1、原 Web 地址和本地辅导配置。旧 Web 停止到新 Web 启动相隔 1 小时 46 分 11 秒，其中包括故障排查和多次完整自检。最后一次继续升级从命令开始到确认开放用时 19 分 48 秒。维护窗口应为失败后的恢复另留时间。

前三轮正式 CUDA 检查中，第一轮和第三轮的正确解通过，错解容器未能及时就绪。第二轮的正确解在执行前失败，未被领取的错解在十分钟后自然超时。一次恢复启动还在资源自检中中断。容器退出后保留了原设备预约和两个数据库卷。维护工具依次加入了原轮次恢复、未领取任务自然到期检查及自检中断恢复。最后一次使用 `ed7fcbe` 的维护逻辑，仍是原操作、原数据库副本和同一个 GPU worker 容器。操作记录包含三份旧轮清理确认和一次自检中断记录。[恢复条件和操作](deployment/compose-postgres.md#gpu-check-recovery)

最后一次启动通过 24 项 GPU 自检。CPU 和 GPU 均经正式队列分别得到 `accepted` 和 `wrong_answer`。最后两份 CUDA 验收容器约在 3.18 秒和 3.39 秒启动，仍遵守原有的 5 秒启动窗口。此前一次失败的容器启动时只剩约 0.15 秒。时间差的根因尚未确认，这次通过不能保证后续每次启动都成功。

开放后逐个确认 Web、CPU 和 GPU worker 中的 Django 为 5.2.20。用原登录会话读回私有草稿、原 CPU 和 CUDA 成绩，新提交的 CPU 正数求和与 CUDA 向量加法均通过。浏览器收到本地模型的实际回复，权限与正式成绩检查通过。删除合成账号后，待处理任务和物理预约均为零。新卷的在线备份通过断网副本恢复校验，另对加密归档解密核对了数据库、恢复配置、模型凭据和当前发布摘要。此次单卡结果适用于经典四镜像包。containerd 四镜像包已核对镜像版本和无设备预检，未在本次重放硬件验收。

<a id="host-reboot"></a>

## 常驻主机重启后恢复了哪些服务

2026 年 12 月 13 日 22:32:31（北京时间），运行 `40a084b` 的主机重启。22:33:26，用户级 Docker 服务自动启动。约一秒后，原 PostgreSQL、Web、CPU 评测和本地辅导容器启动。22:36:49，CPU 评测进程通过 140 项检查。复查时，首页、题库和健康接口均返回 200，CPU 可以接单。原 SQLite 站点的健康接口也显示 CPU 可用。

**GPU 未自动恢复。** 其他作业占用设备后，原 GPU 评测进程已于 20:44:05 退出。重启后，Docker 的引擎 ID 和本地数据目录与原记录一致，socket 文件的身份变了。维护命令在启动服务前拒绝了这次连接。常驻站点没有排队或运行中的提交，也没有 GPU 预约。次日[恢复到新卷后](#host-handover)，CUDA 评测重新开放。

**备份已恢复。** 安装配置所在的 NFS 设备号从 57 变为 56，原命令在核对版本时退出。安装目录、安装锁、初始化目录和发布目录的 inode 均未变化。使用 `862df44` 的[备份工具](deployment/compose-postgres.md#nfs-backup)核对原挂载、维护记录和备份来源后，23:25 创建了第一份新备份。23:26 手动触发原用户级备份服务，第二份也通过了校验。

两份新密文均在另一套独立引擎上解密，断网数据库副本通过清单、WAL 和集群检查，发布版本和辅导凭据也已核对。两次验证后均无遗留测试容器或新增数据卷。原站各容器的启动时间保持不变，安装和维护记录的摘要也没变。按北京时间核对，12 月 12 日和 13 日共七份备份的密文及其校验文件均匹配。后续切换和备份见[常驻站点恢复记录](#host-handover)。

<a id="host-reboot-rehearsal"></a>

### 用常驻站点的版本演练恢复

12 月 14 日又用一套空的 containerd 引擎检查了 23:26 的常驻站点备份。断网副本中没有排队或运行中的提交，也没有显卡预约。该副本验证后随即清理，未对外启动 Web。

整站演练另用合成账号，使用与常驻站点相同的 [`40a084b` 应用](#django-5220-cutover)。学员在 containerd 站点通过「只累加正数」，再把内容不同的草稿保存到同一道题。创建加密备份并删除测试账号、退役这套临时站点后，用另一套空的经典 Docker 引擎[恢复站点](deployment/compose-postgres.md#site-from-backup)。

两套发布包的镜像配置、应用源码和评测规则一致。数据库迁移各有 36 条，业务数据和序列比对通过。接收端恢复了 1 个账号、1 份草稿、1 条成绩及 29 道题，沿用应用密钥和本地辅导凭据。

恢复前的会话能读回原成绩和源码，草稿仍是学员后来保存的版本。CPU 评测通过 140 项检查，新提交的 Python 答案通过。浏览器收到本地模型回复，正式成绩保持不变。GPU 0 通过 24 项启动检查，原账号提交 CUDA 向量加法也通过，设备预约随即释放。最后清理了演练账号、两个站点的容器、网络、数据卷和合成备份。

本次从开始恢复到新 GPU 进程就绪约 18 分钟。实际切换还要留出停止写入、核对最终备份和恢复访问的时间。

<a id="host-handover"></a>

### 在原地址恢复常驻站点

2026 年 12 月 14 日凌晨，常驻站点在同一台主机上换用独立的新 Docker 存储。应用仍为 `40a084b`，显卡仍是 GPU 1。旧引擎已停止，原安装和数据卷保留。另一套 SQLite 站点保持运行。

| 北京时间 | 验证结果 |
| --- | --- |
| 02:31:19 | 暂停接单，确认没有排队任务、运行中的提交或显卡预约，停止原 CPU 评测进程。 |
| 02:31:35–02:31:51 | 暂时阻止业务表写入。加密备份通过断网恢复检查后，停止原 Web 和辅导服务。再次核对数据，确认没有新写入。 |
| 02:35:27 | 新卷上的 59 张表和 33 个序列与最终快照一致。数据库权限、应用密钥、集群身份和暂停记录全部匹配。 |
| 02:35:48 | 网页在原端口重新启动。登录页和题库可以访问，提交仍暂停。 |
| 02:49:48 | CPU 通过 140 项检查，GPU 通过 24 项检查。核对启动时间、心跳和运行环境后恢复接单。 |

从暂停到恢复接单相隔 18 分 29 秒，网页停机约 4 分钟。维护账号在原地址正式提交 Python 正数求和和 CUDA 向量加法，两题都通过，后者通过了 6 个用例。浏览器里的两份成绩都显示「通过」，私有导出中的两份代码均与提交一致。辅导页用恢复的凭据取得了本地模型的回复，正式成绩未变。删除测试账号后，账号、草稿、提交和题目总数与最终快照相同，队列和设备预约均为空。

接收端重新登记了备份来源，02:51 手动触发的备份来自新卷。03:15:00 原定时器自动触发，03:15:10 备份成功。切换时的最终备份、新卷的手动备份和定时备份都在另一套空引擎上解密并启动了断网 PostgreSQL 副本。按北京时间核对，12 月 12 日至 14 日共 11 份密文及其校验记录全部匹配。

03:17 再次从局域网访问，CPU 和两道 CUDA 题均可接单，队列和显卡预约为空。共享主机上的其他作业仍可能占用显卡。详见[恢复后的维护步骤](deployment/compose-postgres.md#切换到恢复后的站点)。

<a id="nfs-source"></a>

### 新装和恢复的站点如何在重启前登记备份来源

刚恢复的站点没有升级或换卡记录。为避免下次 NFS 设备号变化时无法备份，12 月 14 日用 `76f36fc` 的维护工具[登记了原共享、安装目录和锁文件](deployment/compose-postgres.md#backup-source)。两种环境分别做了以下检查。

| 环境 | 验证结果 |
| --- | --- |
| 新装的 `1376ae9` CPU 站点，配置在 NFS 上，未启用辅导 | 重启独立的 Docker 后，socket 变了，四个容器 ID 和数据库卷没变。未登记的备份和事后补登记都被拒绝。原会话可以查看草稿和成绩。CPU 再次通过 140 项自检后，同一账号的新提交也通过了。用户级定时器按新记录生成了备份，在另一套空引擎上解密并启动了断网数据库。 |
| 恢复后的 `40a084b` 常驻站点，启用本地辅导 | 新旧记录指向同一集群。先用新入口备份并在独立引擎恢复，再切换入口。05:14 手动启动原备份服务，第二份备份也通过了独立恢复，两次均核对了辅导凭据。六个服务的启动时间和每日 03:15 的定时设置均未改变。 |

此次实际重启的是测试站点的 Docker。NFS 设备号变化、操作中重新挂载及替换锁文件由自动化测试模拟，PostgreSQL 和 Compose 回归共通过 477 项。上一次主机重启后实际观察到的设备号变化及旧版恢复步骤见[主机重启记录](#host-reboot)。

截至 05:14，12 月 12 日至 14 日共 13 份常驻站点备份的密文与校验文件逐一匹配。当天 03:15 自动触发的任务使用旧登记，切换后的两份备份均为手动触发。

<a id="cpu-recheck"></a>

## 常驻站点的 CPU 进程自动重检

`40a084b` 的 PostgreSQL Compose 站点于 2026 年 12 月 12 日 21:03:19 通过启动检查。北京时间次日 21:03:19，CPU 评测进程报告自检记录已过期或环境不匹配。两条消息相隔 86,400.072 秒，与凭据的有效期一致。原容器自动重启，于 21:06:33 重新通过全部 140 项检查。

从报错到检查通过相隔 194 秒。复查时，健康接口显示 CPU 可接单，过去一小时 CPU 队列没有记录到平台故障。此次测量来自容器日志，未逐秒测量用户请求被拒的时间。[查看重检进度](deployment/operations.md#cpu-recheck)

<a id="backup-docker-restart"></a>

## Docker 重启后的备份

2026-12-13，使用独立 rootless Docker 和 `c2e2d82` CPU 包启动临时站点，启用本地 AI。合成账号通过一道题后，先备份和[登记来源](deployment/compose-postgres.md#backup-source)，再重启这套 Docker 服务。引擎 ID、数据目录、容器 ID 和卷都没有变化，但 socket 的 inode 变了。没有来源记录的命令拒绝备份。

第一次用登记记录备份也失败了。对照另一套空站点，发现 Docker 重启后把三个未设置的 DNS 选项从 `null` 改成了 `[]`。按[备份来源规则](adr/121-compose-backup-after-restart.md)处理这三项后，五个原容器的运行配置摘要全部匹配。用新备份启动断网副本后，核对了原集群标识、一个账号、一份草稿、一份正式提交和本地辅导凭据。07:47，用户级定时器成功生成第三份备份，前两份密文保持不变。

重启后 CPU 评测进程重新通过 140 项启动检查。原账号能查看旧成绩并再次提交正确解。同一道题重复通过后，学习路径仍为 1 / 8。错误摘要、跨站点复用、重启后补登记以及替换成同名 Web 容器的尝试都被拒绝。

PostgreSQL 回归测试通过了 354 项。演练结束后清理了两个测试站点的 9 个容器、4 个卷、临时定时器、测试密钥和解密副本，并停止了临时引擎。

常驻站点另行登记了当前来源，并只读比对了 Web 与存储身份。演练只重启了测试引擎，没有重启主机、常驻 Docker 或 GPU 评测进程，也未修改常驻定时器。

<a id="encrypted-backup"></a>

## 定时加密备份与跨存储恢复

2026-12-13，在同一台主机上使用两套独立的 rootless Docker 引擎验证了[每日加密备份](deployment/compose-postgres.md#scheduled-backups)。源站使用经典 Docker 的 `c2e2d82` CPU 包，启用本地 AI。合成账号加入学习路径，保存草稿，再由 WASI 评测器正式通过「只累加正数」，进度为 1 / 8。

用 `systemd-analyze --user verify` 检查了替换为测试路径的服务和定时器样例。随后用两个一次性用户级定时器调用同一备份命令，分别在 07:13 和 07:18 触发，两次均成功退出。第二轮检查了创建备份和启动验证副本是否使用原 Docker 引擎。安装锁被占用时，再次执行备份会失败，原文件保持不变。两轮均检查了最新密文的摘要和时间。

接收端用 containerd 的 PostgreSQL 容器分别打开两份加密备份。第一次还用同一应用的 containerd 包演练迁移，核对 36 项迁移记录、数据库权限、业务数据和序列。恢复后有 29 道题、1 个账号、1 份草稿和 1 次提交。另从断网副本只读核对了原提交编号、源码摘要、草稿、已加入的路径和 6/6 成绩。恢复文件里的应用配置和本地辅导凭据与源站一致。

删除测试账号后再备份，新副本仍有 29 道题，账号、草稿和提交数均为零。前两份密文没有改写。未启用 AI 的另一套安装只启动数据库和初始化服务，也完成了加密备份与恢复验证。

故障测试发现，导出的数据库文件即使被截断，最初的命令仍会报告成功。现在逐个读回目标文件并核对摘要，确认无误后才写清单。Compose 和运维相关的 PostgreSQL 回归共 331 项通过，另一次安装、发布和备份回归 231 项通过。两组检查有重叠。测试定时器、服务、容器、卷和临时密钥均已清理。跨主机转移、长期保留和重启后的定时触发仍要在目标环境验证。

<a id="scheduled-backup"></a>

### 首次定时备份

2026-12-13 03:15（北京时间），常驻站点的用户级 systemd 定时器自动触发备份，服务于 03:15:06 正常退出。备份程序在隔离副本中恢复数据库，核对站点、集群和数据库标识，再将归档加密。解密后重新计算的摘要与原归档一致。另行核对了加密文件的访问权限和 SHA-256。下次运行时间为 12 月 14 日 03:15。

这项定时任务由站点维护者单独配置。12 月 13 日 07:26，新工具的 `check` 命令读到了 03:15 的原有加密备份，年龄和密文校验均正常。这次检查未读取解密密钥或更改在用的定时器。新安装可按[定时备份手册](deployment/compose-postgres.md#scheduled-backups)配置仓库提供的服务与定时器。

<a id="backup-history"></a>

### 常驻站点的备份切换和按日检查

2026 年 12 月 13 日，先用凌晨定时任务另存的 SHA-256，在同一主机的独立 Docker 引擎上解密并恢复 03:15 的备份。断网副本通过了 PostgreSQL 检查，恢复文件与站点和发布记录相符，归档包含本地辅导凭据。

核对[登记的备份来源](deployment/compose-postgres.md#backup-source)和数据库集群后，保留原脚本，将同一服务的备份入口切换到固定版本 `cfc2db7`。15:14 手动触发服务，创建了第五份备份。新备份在独立引擎上再次通过断网恢复检查，前四份密文的摘要没有变化。验证用的副本已清理，临时引擎已停止。原定时器仍安排在每天北京时间 03:15。

用 `49866e5` 的 [`audit` 命令](deployment/compose-postgres.md#backup-history) 按北京时间核对了备份目录。

| 日期范围 | 核对结果 |
| --- | --- |
| 12 月 12 日 | 三份备份均通过校验。 |
| 12 月 12 日至 13 日 | 五份备份覆盖两天，退出码为 0。 |
| 12 月 11 日至 13 日 | 仍有五份备份，报告缺少 12 月 11 日，退出码为 1。该日期早于此次备份记录。 |

备份、发布和恢复相关测试共 280 项通过，覆盖了夏令时、旧文件损坏、同日多份和读取期间替换文件。本次没有重启常驻引擎或主机。两天的检查无法验证更长时间的保留情况。

<a id="practice-count-package"></a>

## 双语题库的工程项目筛选

应用 `7f9fa77` 支持按工程项目、语言、题型及本人学习状态筛选练习。英文题库统一显示匹配题数，例如 `Matching exercises (1)`。四个发布包各有 1,135 个源码文件与此提交逐字节核对。[一键启动](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-11-practice-count-cpu-1` | `04be22be1ccb9ce271e6a46f79e4f4cbdc8287803f0c1e05c3d10ef540c34cd7` |
| 经典 | CPU 和单卡 CUDA | `2026-12-11-practice-count-four-image-1` | `1ef0c017728befb17a0fb09875439f560941660f7f4fec0f80044fdfe037eced` |
| containerd | CPU | `2026-12-11-practice-count-cpu-oci-1` | `c764a5c37028ec1daf124d05eee054ce0fb53d6a91ab2761319745c0c53f6a0c` |
| containerd | CPU 和单卡 CUDA | `2026-12-11-practice-count-four-image-oci-1` | `66a71ebb26c8fb2f2c593a005a3aee86b2baa3d804fae898fad4014a75c84a02` |

四个新站均核对了中英文题库在匹配 0、1 和 4 道题时的计数。传感器分析项目有 4 道阶段练习，选中 Python 完整程序后剩下 1 道最终报告题。手机和桌面浏览器都能从题库打开项目。各站 CPU worker 分别通过了 140 项启动检查，并实际评测了从本地提交的解答。[项目练习与进度](../projects/README.md#check-the-complete-learner-journey)

经典 Docker 和 containerd 的两个完整站点各通过 24 项 GPU 启动检查。每站的向量加法与矩阵乘法共得到 2 次公开运行通过、6 次正式提交通过和 6 份错解判错，均可查看中英文成绩页。本地 AI 在两个站点均返回了真实辅导答复。10 月题目反馈版也通过了本版经典 CPU 包的 HTTPS 升级。[旧站升级](acceptance-f-current.md#practice-count-upgrade)

本版相对 `9810d6a` 只修改了英文翻译源文件和编译后的消息文件。前一版已实测 worker 离线时的排队超时、GPU worker 清理迟创建的任务，以及从 SQLite 冷备份恢复站点。[前一版恢复与评测](#project-filter-package)

<a id="project-filter-package"></a>

## 工程项目筛选版

应用 `9810d6a` 在 Practice 中支持按工程项目及其阶段筛题。下列四个包各含 1,135 个与该提交逐字节核对的源码文件。安装器按 Docker 镜像存储和评测类型选包。[完整安装](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-11-project-discovery-cpu-2` | `eb48bc0e036050ee9bfa7c69556dcb39a03bda7ef1f3683cbb8a42e6bfe63918` |
| 经典 | CPU 和单卡 CUDA | `2026-12-11-project-discovery-four-image-2` | `884a1059394d2df9318a68e9d11808458c6baec766449544403137a962a7d19c` |
| containerd | CPU | `2026-12-11-project-discovery-cpu-oci-2` | `071d5b591edbd5274588b7575fc87948823865f8d7879ea84425bda9b892c230` |
| containerd | CPU 和单卡 CUDA | `2026-12-11-project-discovery-four-image-oci-2` | `7eedd8d74db7b0ca48fce9ecc1cb74775e4589ce9306058ccf109422a2f93052` |

经典站点在 CPU 已就绪、GPU 仍在启动时，仍可从中英文题库打开项目和 CUDA 编辑器。四个新站均从中英文题库找到 4 道工程项目阶段题，用“Python 完整程序”缩小范围后只显示最终报告题。经典存储站点通过 CLI 和网页逐项完成四个阶段，公开 Run、错解和重复提交都保留原计数。另一账号的“已通过”筛选为 0 道题。[学习者复验](../projects/README.md#check-the-complete-learner-journey) · [HTTPS 并发实测](acceptance-hosted-ci.md#project-filter-https)

四个 CPU worker 分别通过 140 项启动检查。经典存储在 GPU 0 上、containerd 在 GPU 1 上分别完成 24 项启动检查。两站均运行向量加法和矩阵乘法，每站得到 2 次公开运行通过、6 次正式提交通过、6 份错解判错，以及本地 AI 的实际答复。经典站点重启同一 GPU worker 后读回原 14 份结果，新提交也通过。

两套纯 CPU 站点分别在 worker 离线 618.1 秒和 644.2 秒后结束超时提交，退还未用额度。SQLite 站点在独立卷读回原会话、草稿、10 份成绩和 118 个已用 CPU 单位，并由原账号取得新成绩。10 月题目反馈版也在独立 HTTPS 站点升级到了本版经典 CPU 包。[SQLite 冷备份](acceptance-compose.md#sqlite-cold-restore) · [旧站升级](acceptance-f-current.md#project-filter-upgrade) · [托管 CI](acceptance-hosted-ci.md)

<a id="matrix-late-create-recovery"></a>

containerd 站点首次验收矩阵乘法时，有一份提交在 Docker 创建请求尚未取得完整容器 ID 时结束。该提交记为平台故障，学员代码尚未开始执行，未用额度已退还，物理预约继续保留。随后查到原请求对应的容器，状态为已创建、从未启动。同一个 GPU worker 重新启动后按完整 ID 清理了它，并再次通过 24 项启动检查。原 11 份结果均可读回，包括这次平台故障。恢复后在原站点重跑两道 CUDA 题，取得上面列出的 14 份预期结果。[原 worker 恢复步骤](deployment/compose-postgres.md#gpu-worker-recovery) · [创建请求的恢复规则](adr/113-task-container-create-recovery.md)

<a id="create-recovery-package"></a>

## 任务容器创建恢复与结果页刷新

应用版本 `94a40b1` 的四份包各含 1,134 个与该提交逐字节核对的源码文件。安装器按 Docker 镜像存储和是否启用 CUDA 选包。[完整安装](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-09-create-recovery-cpu-2` | `eeea5e5589bb2d338f8a944b77e1b40b95e49c266cece785521da33bd8aae959` |
| 经典 | CPU 和单卡 CUDA | `2026-12-09-create-recovery-four-image-2` | `ca9bba2acd92c41b6b369d4bd06987275874e945ff807ab19b9d9f6012bbb6b1` |
| containerd | CPU | `2026-12-09-create-recovery-cpu-oci-2` | `59e5102d75ffa9c034a34ed3b124aeeffe24b025c9375445c61dcd6cf3078ce0` |
| containerd | CPU 和单卡 CUDA | `2026-12-09-create-recovery-four-image-oci-2` | `a421cabd0413eb7dc23e262fdba83002919603421b921b29420f6b9823377ce1` |

经典存储站点使用 GPU 0，containerd 站点使用 GPU 1。两站各通过 24 项 GPU 启动检查，第一次向量加法公开运行即通过。向量加法与矩阵乘法在每站合计 2 次公开运行通过、6 次正式提交通过、6 份错解判错。每站各用中英文读回 4 份正式提交的结果页，共检查 8 页。本地 AI 也返回了辅导答复。两站各有 14 份任务的创建请求与原容器的完整 ID 和最终清理记录对应。

经典站点随后在队列排空时停止并重新启动同一个 GPU worker。它在原卡上再次完成 24 项启动检查。之前的 14 份结果全部可读回，恢复后的第一份正式向量加法提交也通过。[原 worker 恢复](deployment/compose-postgres.md#gpu-worker-recovery)

在此前的应用版本 `36b77dc` 上，真实的 Docker 创建请求曾在客户端超时后才产生容器。原任务保留为平台错误，未用额度已退还。新版的恢复检查用冻结旧控制器生成了同格式的原始归档，在独立 PostgreSQL 和 Docker 上验证了迟创建清理及重复恢复。[故障经过](rfcs/051-delayed-task-container-creation.md) · [创建与恢复边界](adr/113-task-container-create-recovery.md)

四个站点的 CPU worker 各通过 140 项启动检查。两个 CPU 站点里，已有提交在 worker 离线时仍可从中英文结果页手动刷新。经典与 containerd 存储分别在 646.9 秒和 650.6 秒后结束排队并退还未用额度。原草稿与成绩可读回，worker 恢复后新提交通过。经典 PostgreSQL 站点还完成了四阶段传感器项目，另一账号显示 0/4，访问四份成绩均返回 404。[提交状态](acceptance-editor.md#submission-polling) · [项目复验](../projects/README.md#check-the-complete-learner-journey)

同一源码的默认 SQLite 站点经 Compose 重建、停机备份并恢复到独立卷。原会话和草稿可继续使用，10 份成绩与已用的 118 个 CPU 额度单位核对一致，恢复后再次提交通过。旧 PostgreSQL 站点另经临时 HTTPS 环境完成升级。[SQLite 恢复](deployment/compose.md#sqlite-backup) · [旧站升级记录](acceptance-f-current.md#create-recovery-upgrade)

<a id="offline-queue-package"></a>

## 评测进程离线后能结束超时提交的版本

应用版本 `672f80a` 的四份发布包各自包含 1,127 个与该提交逐字节核对过的源码文件。按 Docker 镜像存储和是否启用 CUDA 选包。[安装指南](deployment/compose-postgres.md#full-site) · [队列超时与维护](deployment/operations.md#定时维护)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-04-compose-expiry-cpu-1` | `21ab3df116e5df376223349814d5872bd5c7453937cfa9488ad6469d400461fc` |
| 经典 | CPU 和单卡 CUDA | `2026-12-04-compose-expiry-four-image-1` | `223118cb5c6954fdb4f60e6e40ed59cd7c176d1e0df3682390adb54bf549335a` |
| containerd | CPU | `2026-12-04-compose-expiry-cpu-oci-1` | `f2f97e28446dbcda0eddaeeda50a1804115f4cfa87fb61f9810e7ab79ea133ef` |
| containerd | CPU 和单卡 CUDA | `2026-12-04-compose-expiry-four-image-oci-1` | `e1d5cb68db39d4de61a81bd390b93057d6dc95b8893bcb557dc0db560ac65682` |

在两个独立的 CPU 站点，正常接收的提交在唯一 worker 退出后经历了完整的十分钟期限。经典存储站点在 645.3 秒后、containerd 站点在 652.3 秒后显示平台故障并释放未使用的预约。学员在这段时间保存的草稿和之前的通过成绩仍可读回。原 worker 重启后，新提交再次通过。两个站点的 Web 数据库角色均可执行 `maintain --web-only`，清理过期会话及限流记录并保留有效会话。

四个站点各通过 140 项 CPU 启动检查和实际提交。两个单卡站点各通过 24 项 GPU 启动检查、两道 CUDA 题共 14 份实际结果和本地 AI 提示。经典 CPU 包还完成了从 10 月题目反馈版的升级。[升级记录](acceptance-f-current.md#offline-queue-upgrade) · [默认 SQLite 站点](acceptance-compose.md#offline-queue)

containerd 站点在首次公开运行时另记录了一次平台故障。控制器在启动检查中未取得该容器的就绪记录，学员代码尚未执行。Web 释放了未用额度，原物理预约保留到同一 GPU worker 在原卡上完成恢复。恢复前后的六个站点容器 ID 与镜像一致。原故障结果仍可读回，之后重新运行的 14 份 CUDA 程序得到预期结果。[GPU worker 恢复操作](deployment/compose-postgres.md#gpu-worker-recovery)

<a id="shared-knowledge-package"></a>

## 撤回共享知识点后仍可做题的版本

应用版本 `a32a177` 修复了一个题库撤回知识点时，另一个已发布题库的搜索及教程页面报错的问题。下列四份包各自的 1,121 个源码文件均与该提交逐字节核对。[一键安装](deployment/compose-postgres.md#full-site) · [组织题库的引用规则](content.md#组织投稿的题库)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-03-shared-knowledge-cpu-1` | `c8a24b452586c2d3939df2803694562b29a9ea47922aef9843a40496f85d468f` |
| 经典 | CPU 和单卡 CUDA | `2026-12-03-shared-knowledge-four-image-1` | `ed3fd55bee46f4ab137da66048ebe799bdaf54064bbcab8f69fab4d9ccfa9226` |
| containerd | CPU | `2026-12-03-shared-knowledge-cpu-oci-1` | `4ecc1b9f8002c79fb0da771dc5e2e25b1c2993c85b8e01f196eebbd49456f7d5` |
| containerd | CPU 和单卡 CUDA | `2026-12-03-shared-knowledge-four-image-oci-1` | `74233b22b1ce0abd2db95156190de3b91b2aebf29781736bf46229a03e471fa2` |

在经典 Docker 和 containerd 上，CPU 站点及启用单卡 CUDA 与本地 AI 的站点都经普通安装入口启动。在这四个独立站点，学员均能在共享知识点撤回后搜索并提交下游题目。中英文教程继续可读，同一份错解公开运行通过 2/2，正式提交通过 4/6 并判错，正确程序通过 6/6。重新发布知识点后，教程链接恢复，已读状态和原有三条私有记录均核对通过。

四个站点的 CPU worker 各通过 140 项真实自检。两个单卡站点各通过 24 项 GPU 启动检查、两题共 14 份实际 CUDA 结果和本地 AI 提示。经典存储的 CPU 包也完成了从 2026 年 10 月题目反馈版的 HTTPS 升级。[升级记录](acceptance-f-current.md#shared-knowledge-upgrade)

<a id="unicode-editor-package"></a>

## CLI 与网页源码可往返编辑的版本

应用提交 `1373a4f` 统一了 CLI、网页编辑器和普通表单的 Unicode 字符计数。四种包各自的 1,118 个源码文件均与该提交逐字节核对。新建站点时把所选包放到下列目录，启动器会验证清单摘要。[一键安装](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-02-editor-unicode-cpu-1` | `ab6b2a66eb676e8518e17f004d2ab4fc50c9e749294dfa88e7f70f2b0dd3b9da` |
| 经典 | CPU 和单卡 CUDA | `2026-12-02-editor-unicode-four-image-1` | `33510ae30f7a6417612ce1a857d6288d3836b363703e7379618ddd7110291968` |
| containerd | CPU | `2026-12-02-editor-unicode-cpu-oci-1` | `f52d65264174532735e9056edf8150f358f71f8012fdbc0175668980b7127f0d` |
| containerd | CPU 和单卡 CUDA | `2026-12-02-editor-unicode-four-image-oci-1` | `cf4ea0aafea367aedee6a47c2510a2abeb5b44e53ea4300199766dbb2f4f754c` |

在经典 Docker 和 containerd 的独立 PostgreSQL 安装中，学习者均用 CLI 提交三份各 20,000 字符的解答。三份正确程序均通过，三份错解得到预期判定。从网页成绩打开原 JavaScript 解答，改动一个字符并正式提交后，私有导出完整保留两次源码。containerd 的独立 CPU 站点还在关闭 JavaScript 后提交了中文注释解答，实际请求体为 60,151 字节，判题通过。[字符与表单验收](acceptance-editor.md#unicode-source)

经典 Docker 使用 GPU 1，containerd 使用 GPU 0。两站各自启动六个服务，CPU 与 GPU 分别通过 140 项和 24 项启动检查。向量加法和矩阵乘法每站共完成 2 次通过的公开运行、6 份正式通过的提交和 6 份预期错解。两站的本地 AI 均实际返回答复。

containerd 站点的 GPU worker 首次在第三项启动检查通过后退出，两种 NVIDIA 进程清单不一致。此时有一张卡处于隔离状态，任务和设备预约均为零。确认原卡空闲后，用安装目录的 Compose 命令启动同一个 worker。原库、六个容器 ID 和已有任务记录均保留，worker 重新完成全部启动检查后才恢复评测。[GPU worker 恢复步骤](deployment/compose-postgres.md#gpu-worker-recovery)

在经典 Docker 的独立 HTTPS 站点，先运行 2026 年 10 月 24 日题目反馈版的原 Web 和 CPU worker，再升级到这份 CPU 包。旧会话、令牌重放、草稿等私有导出、原分享范围及既有内容均通过核对。临时服务已清理，原站点三个服务的容器、启动时间和健康状态与演练前一致。完整记录在 `test-results/editor-unicode-20261202/audit.json`。[旧版升级步骤](deployment/production.md#f-current-upgrade)

<a id="cuda-source-size-package"></a>

## CUDA 源码在入队前校验的版本

应用提交 `e8c1ee3` 让网页、令牌 API 和本地练习工具按 UTF-8 字节数校验 CUDA 源码。四个发布包的 1,113 个源码文件已逐一与该提交比对。新建站点如需指定这个历史版本，使用 `--release` 传入包目录，`--sha256` 传入下表对应的清单摘要。[一键安装](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-02-cuda-source-bytes-cpu-1` | `068def08d3f828f1db37acc87acf19fa288d797888d892d3c29180b02f970641` |
| 经典 | CPU 和单卡 CUDA | `2026-12-02-cuda-source-bytes-four-image-1` | `df2abbad289eee0bfc719b8b04c468bec141d7c3e0b867cab360451682509b7f` |
| containerd | CPU | `2026-12-02-cuda-source-bytes-cpu-oci-1` | `f62cee2d272a9f12644c2255f6318ef8c80b8d5eaeef261019b3e1a936139b1e` |
| containerd | CPU 和单卡 CUDA | `2026-12-02-cuda-source-bytes-four-image-oci-1` | `7bf8b798f7c929aee21329d75b43550f3a3d5bf16aa1c90b9268efa2ae1a1f05` |

经典 Docker 的 GPU 0 和 containerd 的 GPU 1 分别启动了 CPU、CUDA 与本地 AI 全部六个服务。两站各通过 140 项 CPU 和 24 项 GPU 启动检查。包含中文注释的 20,001 字节内核在预约前返回 400，学员仍可保存这份草稿。改短一个字节后，本地工具提交的公开运行均通过 2/2，重放原请求键得到同一任务。增强编辑器和无 JavaScript 表单各有一份正式提交通过 6/6，导出源码的摘要与输入一致。[输入与成绩的核对过程](acceptance-editor.md#cuda-source-bytes)

两站的常规 CUDA API 验收另各产生 14 份预期结果，两题合计 2 次正确公开运行、6 次正确正式提交和 6 次预期错解。私有结果的访问控制及本地模型请求通过。两台完整站点和一个独立 CPU 站点都提交了 20,000 字符、20,008 字节的点积与梯形积分程序，两道题均通过 7/7。经典 Docker 的 CPU 包另完成了 10 月题目反馈版的 HTTPS 升级。[旧站升级](acceptance-f-current.md#cuda-source-size-upgrade)

验收后已排空临时站点，清理容器、网络和卷，释放两个设备锁并停止测试 daemon。原 8000 站点的三个容器 ID、镜像、启动时间、重启次数及健康状态均与验收前一致。综合报告位于 `test-results/cuda-source-admission-20261202/audit.json`。

<a id="native-source-build"></a>

## 从源码直接构建 containerd 发布包

在空的 rootless Docker 29.10.1 存储上，旧工具能构建 Web 和 CPU worker，但在核对 gzip 镜像层时退出。提交 `ce00d6a` 在相同的两个构建结果上分别核对存储字节和解压后的 DiffID，生成了可离线核验的归档。带构建证明的索引、直接返回单一 manifest 的构建和 145 项发布与启动回归均已验证。[构建方法](deployment/releases.md#self-build) · [归档身份](adr/109-native-containerd-release-build.md)

从固定上游输入重新构建了 CPython、QuickJS 和 NumPy 运行库，并下载 Docker CLI、gVisor 和 NVRTC 的指定归档。两份自建包的 1,117 个源文件都与提交 `ce00d6a` 逐字节一致。用 `--release` 和 `--sha256` 可显式安装下列包。

| 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CPU，格式 3 | `2026-12-02-native-build-cpu-1` | `e3600013d385a8f5d48f73f93abaa7a808b2fba5f5acd71d0142b2630433b494` |
| CPU 与单卡 CUDA，格式 4 | `2026-12-02-native-build-four-image-1` | `0ad810aa1eb2c9c5847fa04423b047bcfbfd69d1834f700c85468c4209f48f59` |

接收端使用同一主机上的第二套空 Docker 存储。每个包的三个交付文件复制到独立目录后，接收端按构建时记下的摘要完成离线校验。首次启动另按固定摘要拉取 PostgreSQL。CPU 站点通过 140 项启动检查，三道题的正确解与错解均取得预期正式成绩。四镜像包导入后，首次运行无设备预检在创建报告目录时退出。检查工具 `71cc00d` 在新的干净克隆中自行创建私有目录，同一份包通过全部 10 项无设备检查。

四镜像包在 GPU 0 上启动了 PostgreSQL、初始化、Web、CPU worker、GPU worker 和本地辅导六个 Compose 服务。CPU、GPU 分别通过 140 和 24 项启动检查。向量加法与矩阵乘法的 14 个任务中，2 次公开运行通过，6 次正式提交通过，6 个错解按预期判错。匿名和其他账号读取私有成绩分别返回 401 和 404。真实本地模型回复、合成账号删除、排空和设备锁释放均已核对。

经典 Docker 也用同一源码和运行库生成了格式 1 与 2，两个构建端的四镜像包具有相同的 GPU 执行契约。用新转换器重放先前两份经典推荐包，所得 OCI 包与原推荐包的清单及载荷摘要逐项相同。

两个临时站点均已退役。原 8000 站点三个服务的容器、镜像、启动时间、重启次数和健康结果与验收前一致。综合记录位于 `test-results/native-release-build-20261202/audit.json`。

<a id="editor-line-endings-package"></a>

## 支持写满 20,000 字符的编辑器版本

应用提交 `b72f465` 修复了网页提交多行源码时的换行计数。四个包来自同一个 Git 提交，归档中的 1,113 个文件已逐一核对。首次安装时，启动器按 Docker 的镜像存储和是否启用 CUDA 选择目录，并校验清单摘要。[安装命令](deployment/compose-postgres.md#首次准备) · [编辑器用法](editor.md)

| Docker 镜像存储 | 评测类型 | `var/releases/` 下的目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-02-editor-line-endings-cpu-1` | `e52642b0e613c53813d882b3160653b95e836349a13f7f79cd457fcbe323d3e9` |
| 经典 | CPU 和单卡 CUDA | `2026-12-02-editor-line-endings-four-image-1` | `67d5b76997fbee3564002954699b4d68bf2c3dc863bb814bd416f7b05c425220` |
| containerd | CPU | `2026-12-02-editor-line-endings-cpu-oci-1` | `1b02441c720ac3e78dd769b40b895d8d848f707a250d373e0ce47d9e9f868ba9` |
| containerd | CPU 和单卡 CUDA | `2026-12-02-editor-line-endings-four-image-oci-1` | `3f632a2f6ed4de28bcc2cc630bc2fc24160792b25225deb3d8d00b185c0cb93a` |

在 containerd 的独立 CPU 站点，学员用增强编辑器保存 20,000 字符的梯形积分程序，公开运行通过 2/2，正式提交通过 7/7。关闭 JavaScript 后，同一账号用普通文本框提交 20,000 字符的点积程序，通过 7/7。每次都核对了私有导出中草稿和提交的完整源码，包括末尾换行。[编辑器验收](acceptance-editor.md#multiline-limit)

经典 Docker 和 containerd 的六服务站点分别使用空闲的 GPU 0 和 GPU 1。两站都完成了上述 CPU 操作，并各通过 140 项 CPU 和 24 项 GPU 启动检查。用增强编辑器和无 JavaScript 文本框分别提交 20,000 个 ASCII 字符的向量加法内核，均通过 6/6，私有导出与输入相同。CUDA 编译按 UTF-8 字节数限制源码，该内核恰好达到 20,000 字节上限。[源码长度说明](editor.md)

每个完整站点还通过普通 API 核验了两道 CUDA 题的 14 次结果，包括 2 次正确公开运行、6 次正确正式提交和 6 次预期错解。未登录读取私有结果返回 401，其他账号读取返回 404。两站都完成了真实本地模型请求。两种存储的 CPU 应用均验证了学员搜索、提交组织投稿题和撤回后的私有历史。[组织题库与提交](content.md#组织投稿的题库)

containerd 的首次启动命令成功后，验收脚本因同一 daemon 中多出 GPU 自检任务容器而中断。按原 journal 核对临时容器的完整 ID、镜像、设备与启动时间，并核验六个站点服务均来自同一次启动。原 worker 在原定时限内通过自检，随后在同一数据库完成上述提交。两站排空后，测试容器、卷和网络均已清理，设备锁已释放，两套测试 daemon 已停止。原 8000 站点三个服务的容器 ID、镜像、启动时间、重启次数及健康状态均与验收开始时一致。综合报告位于 `test-results/editor-text-20261202/audit.json`。[查看本站服务](deployment/compose-postgres.md#full-site)

经典 Docker 的 CPU 包也完成了从 10 月 24 日题目反馈版的 HTTPS 升级，核对 58 张表、553 条记录和 33 个序列。[旧站升级记录](acceptance-f-current.md#editor-line-endings-upgrade)

<a id="domain-evidence-package"></a>

## 领域学习记录修复版

应用提交 `e743a95` 统一了题库、学习记录和辅导页的领域统计。新安装使用默认目录时，机器学习有 16 道题，数值计算有 17 道题。四个发布包均含同一份源码，归档中的 1,113 个文件已逐个与 Git 提交核对。该版启动器已按所选 Docker 和评测类型核对下表的摘要。[安装说明](deployment/compose-postgres.md#首次准备)

| Docker 镜像存储 | 评测类型 | 本机目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-02-domain-evidence-cpu-1` | `3f5440d0e9641e211bf4691f44ab9fb27fbee6d9aae0ded5f9a6477c78f80e6b` |
| 经典 | CPU 和单卡 CUDA | `2026-12-02-domain-evidence-four-image-1` | `6a28989196e29c02916223ee46c034a2a4c2e742c429fe310a60b4bac0f3f8ff` |
| containerd | CPU | `2026-12-02-domain-evidence-cpu-oci-1` | `d14e2cc7aa830012eba89c5f99c55eb71b9479a07dc6cac13e7a970a8419301c` |
| containerd | CPU 和单卡 CUDA | `2026-12-02-domain-evidence-four-image-oci-1` | `69dafb081a6973cc024f5cea2f93d0dbbc2c485d14d6b5a958f93cad585bbc38` |

在 containerd 上用默认选包命令启动独立 PostgreSQL 与 CPU 评测器。合成账号通过普通提交入口完成梯形积分和向量点积两道题。在中文和英文界面，机器学习题库有 16 道，已通过筛选只列出点积。数值计算有 17 道，已通过筛选列出两题。各领域知识页列出的练习与题库一致，学习记录与辅导页也分别显示通过 1 道和 2 道。完成核对后已删除账号并清理测试容器、网络和卷。[领域统计规则](adr/009-learning-community.md)

另在经典 Docker 的 GPU 0 和 containerd 的 GPU 1 上先后启动六服务站点。两次均由一键命令选择默认四镜像包，分别通过 140 项 CPU 启动检查和 24 项 CUDA 启动检查。每站的两道 CUDA 题合计得到 2 次正确公开运行、6 次正确正式提交和 6 次预期错解。两站均完成本地 AI 请求，并以独立账号重验两道 CPU 题的中英文领域记录。验收结束后排空站点，清理临时容器、卷和网络，释放自有设备锁，停止两套测试 daemon。原 8000 站点的三个容器 ID、镜像、启动时间和健康状态与检查开始时相同。综合报告位于 `test-results/domain-evidence-2026-12-01/audit.json`。

经典 Docker 的 CPU 包已从实际运行的 10 月题目反馈版完成 HTTPS 升级。原库的 58 张表、550 条记录和 33 个序列通过比对。[旧站升级与清理](acceptance-f-current.md#domain-evidence-upgrade)

<a id="submission-editor-package"></a>

## 支持打开历史提交源码的版本

应用版本 `a5fd667` 支持在提交结果页打开那次运行的原代码，返回题目时仍能读到后来保存的草稿。四个包来自同一个 Git 提交，归档中的 1,113 个源码文件均已逐个核对。[一键启动](deployment/compose-postgres.md#full-site) · [编辑器用法](editor.md#practice-history)

| Docker 镜像存储 | 评测类型 | 本机目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-12-01-submission-editor-cpu-1` | `4935721a9ed26abbfaddf8c61f187af556407f79e0982dc9f887095692c34b85` |
| 经典 | CPU 和单卡 CUDA | `2026-12-01-submission-editor-four-image-1` | `add15d494d72e2d45655b40a8f90111da3992d5d6e4219d50dc88f8a0912a3b2` |
| containerd | CPU | `2026-12-01-submission-editor-cpu-oci-1` | `605f633d8061bc24d9ae1d2918da11611dbb390a96991918bf973d2c5d9a1777` |
| containerd | CPU 和单卡 CUDA | `2026-12-01-submission-editor-four-image-oci-1` | `030ef900ca3b65b44b612d3009a4d32f766a93891ef8f2ac409e7e528c2ce99e` |

12 月 1 日，在同一主机的两套独立 Docker 上使用一键命令自动选包并启动六个服务。两道 CUDA 题在每站得到 2 次正确公开运行、6 次正确正式提交和 6 次预期错解。未登录读取私有结果返回 401，其他账号读取返回 404。两个站点的 CPU 正式提交和本地 AI 请求均成功。用只读 Web 数据库会话查看运维指标时，每站均有 14 条近期 GPU 结果、零平台错误和零遗留预约。

| 临时站点 | 通过 24 项检查的启动耗时 | 直接累加的批次中位数 | 共享内存分块的批次中位数 |
| --- | ---: | ---: | ---: |
| 经典 Docker，RTX 3090 GPU 1 | 14 分 00 秒 | 11.056 ms | 11.093 ms |
| containerd，RTX 3090 GPU 0，原 worker 重启 | 13 分 39 秒 | 11.146 ms | 10.983 ms |

每站另用浏览器正式提交两种矩阵实现，每种均通过 6 个用例。计时包含控制端与执行端的批次往返。每对结果只在本站相同评测环境内比较。两份源码都按摘要与实际提交核对，并从第一份提交重开原代码、返回第二份草稿。两个站点完成排空、测试容器和卷清理，以及原设备锁释放。[编辑器及 232 组布局检查](acceptance-editor.md#submission-source)

GPU 0 初次通过 23 项检查后，在最后的服务时限检查中遇到 `ProcessDisappeared`。读取设备清单中的 PID 目录时该目录已消失，进程归属未能确认。原数据库中有零提交、零预约，原设备进入隔离。重新确认设备空闲后，通过原安装启动同一 worker，六个容器 ID 和镜像保持一致。上表记录这次完整启动。原账号在恢复期间重新打开题面，未保存的输入在就绪后逐字保留。[原设备恢复操作](deployment/compose-postgres.md#gpu-worker-recovery)

两套冻结 CPU 应用各通过 140 项启动检查和浏览器流程。两个 CPU 包从 10 月题目反馈版升级时各核对了 58 张表和 33 个序列，详情见[旧站升级记录](acceptance-f-current.md#submission-editor-upgrade)。测试期间，原 8000 站点的 CPU worker 在记录回执过期或不匹配后自动重启一次。三个原服务的容器 ID、镜像及最终健康状态一致。四包、两站、原始成绩与恢复的综合报告位于 `test-results/verified-editor-2026-12-01/audit.json`。

<a id="fresh-operator-install"></a>

### 从远端克隆和空 Docker 存储首次安装

在同一主机新建临时目录，从远端克隆 `7be4167`，用空缓存执行 `uv sync --frozen --no-dev`。启动器所在的 Python 环境只安装运行依赖。新建的 rootless Docker 29.10.1 使用默认 containerd 存储，开始时没有镜像、容器或卷。第一次执行启动命令时，启动器给出 CPU 包的目录和摘要，未创建站点。复制该包的三个文件后，重复原命令，Compose 拉取固定的 PostgreSQL 镜像，自动启动数据库、初始化服务、Web 和 CPU 评测器。演练使用临时回环端口。

容器内的数值运行库通过 140 项启动检查。登录用户在 NumPy Attention 题上先提交错解，再提交正确解，两次均得到预期的正式成绩。再次执行相同启动命令后，四个容器 ID 和两个端口一致，原会话可以查看两次成绩、打开第一次提交的原代码，并回到后来保存的正确草稿。最后删除合成账号，排空站点并清理容器、卷、镜像、daemon 和两个私有临时目录。复验记录在 `test-results/clean-operator-2026-12-01/`。[首次准备](deployment/compose-postgres.md#首次准备)

<a id="readiness-package"></a>

## 支持在做题页重新检查评测状态的版本

这一版的应用提交为 `757dd04`。学习者可以在 CUDA 或 NumPy 评测器启动时编写代码，等服务就绪后直接在题目页重新检查并提交。四个包来自同一份源码快照，其中 1,113 个文件已逐一与 Git 提交核对。[编辑器使用](editor.md)

| Docker 镜像存储 | 评测类型 | 本机目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-11-30-readiness-cpu-1` | `14bedf79336af20a0bc3f40e58655b4e21556bac8ca38cd07874459b3c5cfa1e` |
| 经典 | CPU 和单卡 CUDA | `2026-11-30-readiness-four-image-1` | `514be5c20d98b6e53f4f7a7a21b86919c1d3f2a8520db7a0f4fc3e987f32ac7e` |
| containerd | CPU | `2026-11-30-readiness-cpu-oci-1` | `6063ff12fe2f7e8f6b2abc2f106aa857b85cb7a7caafe64095ab2e3141b1a70b` |
| containerd | CPU 和单卡 CUDA | `2026-11-30-readiness-four-image-oci-1` | `cfa91b8056829a308366252c934d8ea836f5ac8d82df187f6dff6b4fb90b8bd0` |

在 Docker 29 containerd 的独立站点，使用指定摘要的四镜像包完成了六服务验收。首次从空缓存构建本地 AI 时，Buildx 选用了过期的 Docker 登录。控制器 `a200e34` 修正了构建客户端的选择，原安装使用同一发布包、端口、数据库和物理 GPU 0 启动。浏览器在 CUDA 尚未就绪时输入代码，worker 通过全部 24 项检查后，就地复查状态并读回保存的草稿。[构建故障处置](deployment/compose-postgres.md#首次准备) · [编辑器实测](acceptance-editor.md#readiness)

向量和矩阵两题先完成 12 项参考解和错解检查。随后一次跨账号矩阵提交在 worker 登记开始调用后遇到 Docker 控制命令超时。原任务保留平台错误、已消耗的额度和一条物理预约。原 worker 再次通过 24 项检查后，预约释放，之前 12 份结果逐项核对一致。同一用户重新提交矩阵程序，另一账号提交向量程序，两次均通过。最终 14 份预期结果含 2 次正确公开运行、6 次正确正式提交和 6 次错解正式提交，首次平台错误单独保留。日志可确认控制命令超过四秒，具体超时的 Docker 操作仍未知。[原评测器恢复步骤](deployment/compose-postgres.md#gpu-worker-recovery)

浏览器另外提交直接累加和共享内存分块两种矩阵实现，每种均通过 6 个用例，同一评测环境的批次中位数分别为 11.586 和 11.130 ms。CPU 正式提交、实际本地 AI 请求及私有成绩访问检查通过。排空后已回收六服务站点及设备锁。原始失败、恢复和终态报告位于 `test-results/readiness-release-2026-11-30/native-hardware/`、`native-hardware-resume1/` 和 `native-hardware-resume2/`。两种 CPU 包从 10 月题目反馈版升级的演练另有[独立记录](acceptance-f-current.md#readiness-upgrade)。

经典存储的临时站点通过一键命令自动选包并启动六个服务。人工暂停验收前已发出的 8 个 CUDA 请求全部判完，末次矩阵提交保持正式通过。GPU 0 后来出现外部进程，空闲的 worker 检测到占用后退出。12 月 1 日重新确认独占，原容器通过全部 24 项启动检查，原库 9 条任务的状态、成绩和时间戳一致。用原账号读回 8 份成绩后，只发出其余 6 个请求，最终得到两次正确公开运行、六次正确正式提交和六次预期错解。

矩阵实验第一份源码通过后，浏览器的结果页自动刷新与验收端跳转同时发生。保留第一份成绩，实际提交第二份内核后，两种实现各通过 6 个用例，批次中位数分别为 10.707 和 11.470 ms。私有比较、本地 AI 答复、站点排空、容器与卷清理和显卡锁释放均通过。两轮观测之间，原 8000 站点有一个服务记录了一次重启，三个服务的镜像和容器 ID 一致。本次恢复前后再次核对，三个服务的启动时间及健康一致。综合核验在 `test-results/retained-classic-2026-12-01/audit.json`。[恢复流程](deployment/compose-postgres.md#gpu-worker-recovery) · [两种 CPU 包的旧站升级](acceptance-f-current.md#readiness-upgrade)

<a id="task-cleanup-package"></a>

## 修正 GPU 任务清理的自部署包

该版的应用提交为 `e04ea44`。新站包含 63 个双语知识节点、9 条路径、27 道 CPU 题和 2 道 CUDA 题。这个版本修复了 GPU 任务已经清理、再次处理错误时可能遮盖最初故障的问题。四个发布包使用相同的 1,111 个源码文件。该版启动器已按本机 Docker 存储及所选评测类型匹配下表的摘要。[一键启动](deployment/compose-postgres.md#full-site) · [任务清理与恢复](deployment/gpu.md#container-journal)

| Docker 镜像存储 | 评测类型 | 本机目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-11-30-task-cleanup-cpu-1` | `a262582a61117148f3d78d46730bfbec20107168fffada23b696464cb2c21883` |
| 经典 | CPU 和单卡 CUDA | `2026-11-30-task-cleanup-four-image-1` | `039759fb1c4469f821152e0421b1ee1a93e8bca67d3b9a472499b4295c0634c8` |
| containerd | CPU | `2026-11-30-task-cleanup-cpu-oci-1` | `b547de54fef8013ccba20963027c7317f60b959db9d02fb6e006573fc4205afb` |
| containerd | CPU 和单卡 CUDA | `2026-11-30-task-cleanup-four-image-oci-1` | `7950e5051419c635de6408ab14a823cdde0b5ae82b8b93bd6fba47192d5efbe9` |

在经典 Docker 上，使用 `start_compose.py --gpu … --ai` 和上表的四镜像包一次启动了 PostgreSQL、Web、CPU worker、GPU worker、初始化服务和本地 tutor。GPU 0 完成 24 项启动检查。向量与矩阵两题完成 2 次正确公开 Run、6 次正确 Submit 和 6 次错解 Submit，匿名读取私有结果返回 401，其他账号读取返回 404。学习者另行提交的直接累加与分块矩阵乘法各通过 6 个用例，批次中位数分别为 11.320 和 11.031 ms。CPU 提交、本地模型答复及排空后回收站点资源均通过。

在 Docker 29 containerd 上，公开发布命令激活 GPU 1 并恢复原 worker，两次均完成 24 项检查。切回 CPU 后，两个账号的原有数据和成绩保留，新 CPU 提交判定正确。两种存储还各自通过 140 项 WASI 启动检查、10 项无设备预检和从 10 月 24 日题目反馈版升级的独立演练。原 8000 站点的三个服务经前后核对一致。原始结果在 `test-results/gpu-repeat-cleanup-release-2026-11-30/promotion-proof.json` 及同目录各项报告。[单卡恢复实测](acceptance-gpu-site.md#containerd-recovery) · [旧站升级](acceptance-f-current.md#task-cleanup-upgrade)

<a id="cuda-optimization-package"></a>

## 含 CUDA 矩阵优化实验的自部署包

应用提交 `f663a89` 提供 63 个双语知识节点、9 条路径、27 道 CPU 题和 2 道 CUDA 题。经典 CPU 和四镜像归档的 1,106 个源码文件均与该 Git 提交逐一核对。containerd 包由控制器 `99f0989` 离线转换，保留每个角色的配置及原始镜像层。下列目录均位于 `var/releases/`。[初次安装](deployment/compose-postgres.md#full-site)

| Docker 镜像存储 | 评测类型 | 本机目录 | `release.json` SHA-256 |
| --- | --- | --- | --- |
| 经典 | CPU | `2026-11-29-cuda-optimization-cpu-1` | `16023070bb9d4f46a469f5499e54567bcccf03c6ad12b2673ba4f56cbc31df9f` |
| 经典 | CPU 和单卡 CUDA | `2026-11-29-cuda-optimization-four-image-1` | `ac602e3a61d9bb564d83ef16294cb2b00985dea4c78ea547451c82440c2d569d` |
| containerd | CPU | `2026-11-29-cuda-optimization-cpu-oci-1` | `f5b6bb0b67ec5b159e4811c0169b8b63bbc2ee54552c791c9324a0c983701068` |
| containerd | CPU 和单卡 CUDA | `2026-11-29-cuda-optimization-four-image-oci-1` | `fe9352d36d4af643b6dd0c97e892e71aa56d1e0670a4cd4124b14efc10f5b7bd` |

两个镜像存储均通过四角色完整导入、10 项无设备 GPU worker 检查、140 项 WASI 启动检查、浏览器做题，以及从 10 月 24 日题目反馈版到该 CPU 版本的 HTTPS 升级。[两个存储的升级记录](acceptance-f-current.md#cuda-optimization-upgrade)

在经典存储的 GPU 1 站点，一次矩阵错解在执行源码前遇到平台故障。原 worker 重启后通过 24 项检查并释放预约，原提交保留 `internal_error`。恢复后，向量和矩阵两题的 14 份正式 API 验收响应包括 2 次正确公开 Run、6 次正确 Submit 和 6 次错误 Submit。匿名与其他账号读取私有成绩分别得到 401 和 404。浏览器从教程进入原题，提交直接累加和 16 × 16 分块实现，两次均通过 6 个测试。同一环境下批次中位数分别为 13.340 和 11.941 ms。该样本只能用于这一对提交的比较。[做题方法](cuda-contract.md#matrix-optimization) · [原失败与清理修复](deployment/gpu.md#container-journal)

同一站点还通过 NumPy、本地 AI、双语浏览器及停用评测后的准入检查。恢复的备份含 2 个账号、7 份草稿和 27 条提交，包括最初矩阵尝试的四条记录。临时站点容器与卷已清理，原 8000 站点的三个服务身份、启动及健康与验收前一致。记录位于 `test-results/cuda-optimization-2026-11-29/resume1/` 和该目录上层的 `audit.json`。

Docker 29 containerd 的格式 4 也已在 GPU 1 完成整站验收。两题的 12 项内容检查与首次跨账号正确提交通过，第二个账号的向量 Submit 在源码执行前返回 `internal_error`。正常启动原 worker 后，24 项启动检查通过并释放原预约。验收逐条复核之前的 13 份成绩，按正常入口单独重试了这一份向量程序。两种矩阵实现在同一评测环境下均通过 6 项测试，批次中位数分别为 58.847 和 10.927 ms。实际模型请求、NumPy、CPU/GPU 离线准入与独立备份恢复通过。备份保留 2 个账号、7 份草稿、24 条提交及原平台错误。原 8000 服务身份与健康核对通过，临时站点资源已清理。原始故障、各次续验和最后审计均保存在 `test-results/containerd-release-2026-11-29/`。

在另一套空白 Docker 29 containerd 上，用 `scripts/start_compose.py` 首次启动 CPU 站点，实际提交正确程序并读回终态。再次执行相同命令后，Web、CPU worker、PostgreSQL 的完整容器 ID 和启动时间一致，两份私有成绩逐行比对一致，跨账号读取返回 404。最初的验收客户端误在只返回状态和 verdict 的接口读取 ID，随后在原站点按已记录的提交 ID 完成核对。结果在 `test-results/gpu-repeat-cleanup-release-2026-11-30/one-command-native/closure.json`。

带本地 AI 的一键启动在经典 Docker 上实际编译了固定的 llama.cpp。首次构建未取到终端代理，下载模型时报网络不可达。修复后，同一安装通过构建代理下载并校验了模型和许可证。Web 自动端口随后遇到共用主机上的其他服务。重试按原五个容器成功启动，原私有文件一致。浏览器通过显式输入预览、真实模型推理、正式成绩保留与删除测试账号。构建代理值未出现在存储的 Compose 模型、容器环境和最终镜像历史中。该次现场记录为 `test-results/gpu-repeat-cleanup-release-2026-11-30/local-tutor-build-finish/result.json`。

在同一主机并行运行多个 rootless daemon 时，旧动态端口映射先后与正在监听的 32768–32770 冲突。两套原安装分别在 32771、32772 继续运行，容器 ID 和数据库保持一致。随后的新站在首次准备时向宿主分配端口，Web 实际发布在 56677，PostgreSQL 在 35661。原地址可读取真实评测健康和题面，第二次启动保留两个端口及原容器。77 项组件与真实套接字测试还检查了准备期间的端口占用、显式端口和旧零值安装。原始记录在 `test-results/gpu-repeat-cleanup-release-2026-11-30/automatic-host-ports/result.json`。

<a id="portable-image-stores"></a>

## 在 Docker 29 默认存储恢复经典发布包的数据

2026-11-29 将经典存储上 `dfde1c5` 合成站点的物理备份和私有恢复文件复制到独立的 rootless Docker 29.10.1 接收端。接收端启用 containerd 镜像存储，两套 Docker 位于同一台物理机。原包、等价的源版本 OCI 包及目标包均先按独立摘要核验。

同版恢复逐表、逐序列比对通过，数据摘要为 `e4ae8ed5d05b8ec8f59cccd5212152273a647a3f63e98b3094955e87cf235187`。另一轮在同一目标存储上用原版核对数据库，再升级到 `f663a89`。两个输出备份均重新打开，各保留 2 个账号、7 份草稿、23 条提交和原有目录。通过对应冻结应用的 Web 角色读取 14 份历史 CUDA 结果，逐份与原站点访问私有 API 得到的题目版本、环境、正式成绩和性能字段一致。恢复过程未映射 GPU。

不同源码的包冒充原版，以及跨版本换存储时缺少等价原版的输入，都在创建阶段目录前被拒绝。接收端的测试卷、容器和专用 daemon 已清理。结果在 `test-results/containerd-release-2026-11-29/portable-cross-store/result.json`。[恢复步骤](deployment/compose-postgres.md#portable-recovery)

## 11 月 29 日复查

原测试站点的六个容器与两个卷仍可按原 ID 和标签核对，数据库记录的物理预约、未完成提交均为零。原安装位于 `/tmp`，复查时私有安装文件、bootstrap 绑定、GPU 配置及原设备锁已缺失。保留原容器、卷与历史结果。该站点无法提供原安装重启的成功记录。

在持久目录新建独立站点时，同一镜像 ID 的本机缓存缺失 Django 的 `auth`、`contenttypes`、`sessions` 三个 migrations 包的 `__init__.py`，导致新库的 `core.0001_initial` 迁移因 `auth_user` 不存在而回滚。宿主与容器看到的原目录身份一致，数据库 journal 保留在 `initializing` 的第一步。另建私有 rootless Docker 存储并从完整冻结归档导入后，883 个 Django Python 文件与发行包 RECORD 的 SHA-256 全部一致。该新存储使用经典 fuse-overlayfs 镜像存储，固定 PostgreSQL 以空白客户端配置匿名拉取。本地 tutor 先核对原镜像 ID 和全部归档层，再导入新 daemon。记录在 `test-results/compose-resume-2026-11-29/`。

多个 rootless daemon 同时分配随机宿主端口时，本次新站点的第一次 PostgreSQL 启动因 `127.0.0.1:32768` 已占用而失败，六个服务均处于尚未启动的 created 状态。正常 Compose 重试沿用六个原容器，随后原库迁移成功。新增可选 `--postgres-port` 后，独立 CPU 安装通过私有模型解析、指定回环端口的实际 SQL 连接、同参数重放、错配拒绝及自有资源清理。旧准备工具生成的安装再经新工具准备后，原配置和绑定字节一致。对应 22 项组件检查及 `test-results/compose-resume-2026-11-29/postgres-port/result.json`。

<a id="gpu-recreation"></a>

## 单卡整站的保留数据重建

新站点 `c8bcf5c0bb8e4051b3e56041824bc78a` 使用 11 月 16 日的同一四镜像包、控制器 `9c1668c` 和预先核验全部镜像层的本地 CPU tutor。GPU 0 的首个 worker `5938a19152fa` 完成 24 阶段。七类 CPU 正式正确解、一个错解及公开 Run 按预期完成。两道 CUDA 题与跨账号检查合计八个 accepted、六个 wrong_answer，匿名和跨账号访问私有成绩分别返回 401、404。本地 AI 浏览器检查也通过。

保留原卷执行 `down` 和 `up` 后，新 worker `47d47f37c1ec` 再次完成 24 阶段。原会话无需重新登录即可读取私有草稿，下架练习继续保持下架。两个时点之间 55 张业务表的 575 条记录摘要相同，33 个序列未回退。原账号的 CPU Submit `3200f8f2-933c-4e9c-9648-fcd3895bf529` 和 GPU Submit `a44c22ad-7af5-43ae-b95b-524242e771b8` 均获 accepted。

分别停止原 CPU/GPU worker 后，对应正式提交均返回 HTTP 503。验收项目的容器、网络和两个卷已清理。2026-11-28 21:02 UTC 的独立审计复核了 15 份 GPU 终态响应、业务表与序列、零活动 journal、GPU 0 空闲及原三个服务的身份和健康。报告位于 `test-results/compose-resume-2026-11-29/site-2-retry/` 和 `site-2-final-audit.json`。该应用版本在合成站点显式导入已评审的两题，较新源码已将同一摘要接入默认目录。

<a id="complete-catalog-package"></a>

## 默认双语目录与可转移的恢复文件

`dfde1c5` 的两种发布格式由同一个 Git 提交构建，1,093 个归档文件均与该提交的内容逐一一致。新建目录含 61 个双语知识节点和 29 道双语练习。已有站点升级时保留原目录，可以单独选取匹配的译文。

| 格式 | 本机发布目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CPU | `var/releases/2026-11-29-complete-catalog-cpu-1` | `eebb6878a7b8c2a74a27b6bc634dd08a95de103d11e2b3557a57ee0660c0299d` |
| 四镜像 | `var/releases/2026-11-29-complete-catalog-four-image-1` | `60a1fa334095f3c0d7d8aea19791bbf06e0bee2f07f292f0d9bceb7b0838f8cb` |

四镜像已通过完整导入与十项无设备预检。包内 CPU worker 通过 140 项 WASI 探针，浏览器完成双语目录、英文正式提交、项目、检索和本地练习工具流程。由 10 月 24 日题目反馈版升级到此 CPU 包的临时 HTTPS 站点保留了原会话、私有数据与真实成绩。[升级记录](acceptance-f-current.md#complete-catalog-upgrade)

在经完整进程清单与 NVML 核对后选定的物理 GPU 1 上，全功能 Compose 站点完成 24 个 GPU 启动阶段。向量加法及矩阵乘法产生 14 份终态响应，两次公开 Run 和六次正式 Submit 获接受，六次正式错解得到 wrong_answer。匿名和跨账号查询私有成绩分别返回 401 和 404。两种语言的浏览器、NumPy 提交、本地模型请求和停止两类 worker 后的准入关闭通过。

物理备份与同次生成的私有恢复文件被复制到另一套独立 Docker。来源 daemon 停止后，新的恢复卷重新打开，核对了 2 个用户、7 份草稿和 23 份提交。其中全部 14 份 CUDA 结果的任务、源码摘要、评测环境和 verdict 均与原响应相符，物理预约为零，默认英文内容仍有 61 个节点和 29 道题。恢复端未映射显卡，两套 Docker 位于同一物理主机。通过冻结应用的 Web 数据库角色重建 14 份本人可见的结果，题目版本、正式成绩标记和性能字段逐份与原来需要认证的 API 响应一致。

原 8000 站点的三个容器和镜像 ID 一致，Web 和辅导服务的启动时间未变。CPU worker 的重启次数从 9 增到 10，21:19（北京时间）记录到 WASI 凭证过期或不匹配的诊断，复查时已正常提供评测。最初要求三个启动时间均相同的检查报告了这一差异，原始结果已保留。验收记录保存在 `test-results/complete-catalog-release-2026-11-29/`，操作见[完整站点启动](deployment/compose-postgres.md#full-site)和[异地恢复](deployment/compose-postgres.md#portable-recovery)。

<a id="worker-observation-package"></a>

## 评测心跳、运维指标与固定版本题面

应用提交 `1333890` 的两个发布包包含相同的 1,087 个源码文件，每个文件均已同 Git 对象逐字节核对。两个包使用相同的 Web 和 CPU worker 镜像，保留 27 道 CPU 题和 2 道 CUDA 题。项目、挑战和私有课程采用固定题目版本的样例与评分规则。使用新心跳判断的 worker 在启动时重新验证评测策略。

| 格式 | 本机发布目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CPU | `var/releases/2026-11-29-worker-observation-cpu-1` | `074b25c5b40951d9a03f2cc9cff445fdf242e87be89588633d619fe7e9dc005a` |
| 四镜像 | `var/releases/2026-11-29-worker-observation-four-image-1` | `71e4fcacea9ec6ed002514724dd132d6300d0fbac8d248ffc182028d096e8ed3` |

在独立数据库和 WASI worker 上，向未来偏移一小时的 CPU 心跳使评测返回 503，提交数保持为零。使用原 worker 发布新心跳并恢复原暂停后，普通题正确与错误 Submit、NumPy 正确 Submit 均得到预期结果。监控命令已在受限 Web 数据库角色的 PostgreSQL 只读会话运行。十万条合成历史的本机样本中，预热之后连续 20 次采集的中位耗时为 23.4 ms，p95 为 25.7 ms。[指标定义](deployment/operations.md#judge-metrics)。

四镜像已完成归档核验、导入和十项无设备预检。首次预检所用的新 daemon 尚无固定 PostgreSQL 镜像，创建测试数据库时停止，自有资源已回收。向原 daemon 拉取仓库锁定的镜像后，同一发布包的预检通过。同一四镜像随后在物理 GPU 1（RTX 3090）通过真实验收，结果见下节。

从该归档启动独立 Web、CPU worker 和 PostgreSQL 后，140 项 WASI 启动检查、公开 Run、正式错解与正确解、浏览器学习流程均通过。Web 容器以只读数据库会话执行监控命令，在排空暂停、恢复和删除合成账号后分别读到 1、2、0 项已完成 CPU 任务。测试使用的数据库卷已清理。

另用 CPU 包按[首次准备](deployment/compose-postgres.md#首次准备)创建新 PostgreSQL Compose 站点，从生成的 `compose.sh` 启动。监控命令先读到空队列中的零份成绩，两个正式提交分别得到通过和答案错误。排空后读取到两份成绩、零项平台故障，暂停时提交返回 503。恢复后删除合成账号，成绩数回到零。自有项目容器及卷已清理，独立 daemon 已停止。[原 F 到此 CPU 包的 HTTPS 升级](acceptance-f-current.md#worker-observation-upgrade)。

<a id="worker-observation-gpu"></a>

### 物理 GPU 1 的完整站点

持宿主设备锁，在两次完整 NVIDIA 进程清单之间核对 NVML 的计算、图形和 MPS 上下文后，选中空闲的 GPU 1。原来绑定 GPU 0 的站点继续使用其原数据库和资源。GPU 1 新站点以 `1333890` 四镜像包启动，在约 14 分 19 秒后完成 24 个 GPU 启动阶段。CPU worker 完成 140 项 WASI 检查，随后九项 CPU 任务得到预期结果。

通过普通 API 验收向量加法和矩阵乘法。14 份独立终态响应包含两次获接受的公开 Run、六次获接受的正式 Submit 和六次被判错的正式 Submit，全部可追溯到同一真实评测环境。匿名读取和跨账号读取私有成绩分别返回 401、404。中英检索、NumPy 浏览器练习和本地 AI 辅导也通过。物理备份在独立 PostgreSQL 副本重开，核对了 2 个用户、7 份草稿和 23 份提交。

分别停止 CPU 和 GPU worker 后，相应提交被拒绝，CUDA Submit 返回 503。验收站点的容器、网络和卷已清理，GPU 1 完整进程清单为空，专属测试 daemon 已停止。原 8000 站点三个服务的容器、镜像、启动时间和重启次数一致。逐项响应与复核保存在 `test-results/any-gpu-2026-11-29/`。

<a id="portable-application-recovery"></a>

### 在另一套 Docker 恢复应用数据

从冻结 CPU 包 `1333890` 创建合成账号、私有草稿和一份真实 accepted，删除第二个账号后，分别制作在线备份和维护窗口中的最终备份。停止来源站点全部服务并移开原安装目录。接收端使用另一套新建的 rootless Docker、独立数据目录、另存的发布包和两组转移文件。两套 Docker 位于同一物理主机。

使用[异地恢复命令](deployment/compose-postgres.md#portable-recovery)，两份备份分别通过集群身份、36 项迁移、角色权限和同版本完整数据核对。最终备份的 59 张业务表、607 行和 33 个序列与来源冻结时相同。错误的恢复文件摘要、备份摘要、集群身份和冻结数据摘要均被拒绝，失败操作使用的容器和卷已清理。

在恢复出的最终卷上，经内部网络启动原版本 Web 和 CPU worker。140 项 WASI 检查完成后，原会话能读原草稿和成绩，匿名访问受到限制，已删除账号仍缺席。随后修改草稿，并通过正常 HTTP 入口得到新的正式 accepted。接收端的容器、数据卷和测试 daemon 已清理。

恢复原测试目录后，既有的 `stage --state` 入口也完成了真实副本迁移。为模拟来源故障，演练曾从维护命令之外重启原 PostgreSQL 容器。原站点的 `recover` 按启动身份检查拒绝开放。冻结库与原完整数据摘要一致，接收端的新增写入仅在副本中。来源合成站点经逐个身份核实后退役。两端的证据位于 `test-results/portable-compose-2026-11-29/`。生产路由接替和异机常驻服务仍待现场验收。

<a id="discovery-package"></a>

## 支持中英检索的自部署制品

应用提交 `f16d707` 的 CPU 包和四镜像包使用同一份源码。两个归档各有 1,082 个文件，已逐一与该提交的 Git 对象核对。CPU 和 Web 镜像在两个包中相同。四镜像制品已通过全部镜像层校验、导入和十项无设备 worker 预检。[安装与启动](deployment/compose-postgres.md#首次准备)。

| 制品 | 本机发布目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CPU | `var/releases/2026-11-29-discovery-cpu-1/` | `8b87f7e218ed6b6e3ea193815e5bfed6dc897dfeb865cc59a32e08df4e65af53` |
| 四镜像 | `var/releases/2026-11-29-discovery-four-image-1/` | `a9a31c50c926708a8f832c6f6fbdc0488da734dd9c6a6b99caa5a316416b1314` |

从归档启动独立 PostgreSQL、Web 和 CPU worker 后，140 项 WASI 启动检查、真实提交与排空恢复通过。中文和英文访客在 320 和 1440 像素宽度下用键盘检索、按领域与类型筛选、翻页并直接打开教程。题库切换语言后保留精确标签和关键词。浏览器关闭 JavaScript 运行了这四组流程。独立 Caddy HTTPS 站点也通过同样的检索旅程及 NumPy 正误提交。8 个并发客户端各轮访问 120 次，空闲与评测运行期间的浏览 p95 分别为 0.1998、0.2211 秒。[原 F 应用升级](acceptance-f-current.md#discovery-upgrade)。

同一四镜像在独立 PostgreSQL、CPU、GPU 和本地 AI 站点完成 140 项 CPU 与 24 项 GPU 启动检查。九项普通 CPU 任务得到预期结果。正式 CUDA API 验收开始前，设备完整进程表出现其他 Slurm 作业，GPU worker 隔离退出。暂停时已有 9 项提交、0 项未完成、0 个物理预约。该站点的中英文检索、NumPy 公开 Run 与正式正误提交、真实 CPU 辅导均已通过。8 并发的 120 次组合检索 p95 为 0.2768 秒。[共享节点分配](deployment/compose-postgres.md#slurm-gpu)

GPU 0 空闲后，原 worker 重新通过 24 项启动检查。向量和矩阵两题共得到 2 次正确公开 Run、6 次正确 Submit、6 次错解 Submit。独立恢复的 PostgreSQL 备份保留了 2 个账号、7 份草稿和 23 条提交。停用评测后，CPU 和 GPU 拒绝新任务，队列与物理预约均清空。

收尾检查最初要求一次性初始化服务也保留首次启动时间。Compose 重启原 GPU worker 时会先运行其初始化依赖。这次仍是原容器，原命令正常退出，随后才启动 GPU worker。复查核对了六个容器的完整身份、启动记录与备份摘要，随后清理了临时容器、卷和网络，停用专用 Docker，并确认原 8000 站点的三个服务健康。最初的断言结果和独立复查分别在 `test-results/discovery-2026-11-29/hardware/resumed-result.json` 与 `terminal-closure-20261130/result.json`。

<a id="attention-selfhost-package"></a>

## 含 NumPy Attention 的自部署制品

交付源码为 `e20d5f356a2c3f68ff2775eb139d8a6f4159a203`。CPU 与四镜像包中的 1,080 个源码文件逐一对应 Git，源码 ID 为 `36ac9006e7b13699ffe7ba2568d844982626eab89d1847065facda10f64acd4e`。两包使用相同的 Web、CPU worker 及 WASI 运行库。该版发布目录和摘要如下。[部署操作](deployment/compose-postgres.md)。

| 制品 | 本机发布目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CPU | `var/releases/2026-11-29-attention-selfhost-cpu-1/` | `87c7987b5ef66ab34d75526825011316aa69a03870250e6db910ecbceaf73ecb` |
| 四镜像 | `var/releases/2026-11-29-attention-selfhost-four-image-1/` | `5f1ce326aee5340c78adda4bddb3372258ac118280239dd9c5db68619e301886` |

交付运行库含 558 个基础标准库模块及其字节码，数值题使用独立的 CPython 3.15.2 与 NumPy 2.5.4。140 项真实启动检查与 63 项 Agent、数值练习回归通过。四镜像包还通过 10 项无设备 worker 检查。[Attention 做题流程](acceptance-numpy-attention.md)。

在独立 rootless Docker 上新建空 PostgreSQL 站点，导入这份四镜像包和已核验的本地辅导镜像。`compose.sh up --no-build --detach --wait` 首次成功。原 CPU worker 在 193.8 秒内完成 140 项检查，重启次数为 0。GPU 0 的 RTX 3090 在约 13 分 30 秒完成 24 项启动检查。向量加法、矩阵乘法各完成 6 项公开 API 检查，两个账号又分别提交了另一道题的正确解。匿名和跨账号读取私有成绩分别返回 401、404。

同站的 NumPy Run、错误与正确 Submit、从形状错误跳转教程再回题目，以及本地 AI 预览、确认发送、返回提示均通过。AI 流程完成前后的正式成绩一致。54,417,920 字节的 PostgreSQL 物理备份在断网副本上实际恢复，读到 2 个合成账号、7 份草稿和 23 项提交。

CPU 和 GPU worker 停止后，对应提交均返回 503。临时验收脚本在最后一次 GPU 请求前遇到变量名错误。沿原会话和原六个服务补验后，提交仍为 23 项，排队、运行及物理预约均为 0。按原身份清理测试服务与卷后，主机完整进程清单显示 GPU 0 空闲，既有 8000 站点的三个服务保持原启动实例。[旧 F 到本版的整站升级](acceptance-f-current.md#attention-upgrade)。

同一目录的首轮整站演练使用 `1b003d2`。RTX 3090 在重建前后各完成 24 项启动检查。两道 CUDA 题共有 12 项公开接口检查和 2 次跨账号正式提交。CPU、NumPy 浏览器、本地 AI 和备份恢复通过。原卷重建后，55 张业务表、33 个序列、私有会话、草稿及下架记录保留。再次通过原账号的 CPU 和 CUDA 提交，随后停止相应 worker，提交均返回 503。清理后 GPU 0 完整进程清单为空。

<a id="catalog-performance-package"></a>

## 题库性能修复后的自部署制品

此前的制品来自 `d95a8bc491da774058731926c1d073565689e85f`。1,052 个归档文件逐字节匹配 Git，source ID 为 `ef021effa584c71670de100e232acdd529201ff4331342c9921085e95dcf4bc0`。该版本修正题库与学习路径渲染时重复计算 CUDA 参考结果的问题。[HTTPS 并发验收](acceptance-hosted-ci.md)。

| 新建站点所需的服务 | 本机发布目录 | `release.json` SHA-256 |
| --- | --- | --- |
| CUDA、CPU，可选本地 AI | `var/releases/2026-11-29-catalog-performance-four-image-1/` | `d63cb9852d6a75b783c0e515f5f2357d4d20c1b6f40e11d4f1497f405ac7d997` |
| CPU，可选本地 AI | `var/releases/2026-11-29-catalog-performance-cpu-1/` | `dd83a29a2c51a68badb4286c17f8f3778bedb2af58bfc3920f4a51e50fc8ef17` |

两包的 Web、CPU worker、WASI 和完整源码身份相同。与上一对制品相比，GPU 执行、任务与控制器契约一致，GPU worker 契约和镜像发生变化。制品构建、两次导入、十项无设备 worker 预检及 452.264 秒的完整 CPU 应用检查通过。

在常用 rootless socket 另建的 CPU 临时安装成功初始化 56 个知识节点、7 条路径和 28 道题，883 个 Django 源文件逐一匹配发行记录，两道 CUDA 题摘要正确且 GPU 设备表为空。该 socket 的十项无设备预检也通过。首次报告误用了旧提交简称。独立审计由原安装、冻结清单和实际 Compose 模型确认使用的新 Web 镜像为 `sha256:feeda5c0b677f9ce62867d85d6e2ebbc0d556e824f7fd4bed99b373d8c3c09e9`。记录在 `test-results/compose-resume-2026-11-29/catalog-performance-releases/` 和 `shared-performance-release/result-identity-audit.json`。

在独立、健康的 rootless 镜像存储上，GPU 0 首轮 worker `ac986037483a` 和原卷重建后的 `4bd4289f81bc` 各自完成全部 24 项检查，分别约 14 分 5 秒和 14 分 4 秒。七类 CPU 题型、公开 Run、正式错解、两道 CUDA 题的 14 个正常 API 请求及实际本地 AI 浏览器流程通过。两次公开 Run 和六次正确 Submit 已接受，六次错误 Submit 被判错。匿名及跨账号读取私有结果分别返回 401、404。

从原 Web 角色排空后，在线物理备份经断网副本实际恢复，读到两个账号、七份草稿和 23 项提交。同版本重建保留原暂停、会话、草稿、目录，以及 55 张业务表的 575 条记录和 33 个序列。原 UUID 恢复准入后，CPU Submit `3252cacf-8c3d-4df3-bbba-7f057410bc7d`、CUDA Submit `aa6eea29-0af5-4762-9911-c7f59e3819cb` 均获 accepted。分别停止 worker 后对应 Submit 均返回 503。

2026-11-28 23:20 UTC 的独立审计复核了 15 份原 GPU 终态响应、零活动任务记录及预约、GPU 0 空闲、临时 Compose 项目清理，以及三个原服务的容器、启动时间和健康。报告在 `test-results/compose-resume-2026-11-29/catalog-performance-site/` 和 `catalog-performance-site-final-audit.json`。

关闭源 Docker 后，在同一物理主机上用另一套初始为空的 rootless Docker（containerd 镜像存储）恢复了该站点的 54,302,208 字节备份。验证环境只取得固定 PostgreSQL 镜像和归档。断网打开副本后，55 张业务表、575 条记录的逐表摘要与 33 个序列均与原站点快照一致，含两个账号、七份草稿和 23 项提交。随后清理了恢复卷、容器及临时 daemon。报告在 `test-results/compose-resume-2026-11-29/portable-backup/`。这覆盖本机独立 Docker 存储之间的数据库恢复，异机整站接替仍待验收。

<a id="compose-site-upgrade"></a>

## 原站点维护与跨版本切换

独立临时 PostgreSQL 站点通过实际维护窗口验证。CPU 站点排空后两个运行角色的连接均被 PostgreSQL 拒绝，原 HTTP 端口关闭。复制中对维护命令发送 SIGKILL 后，重试保留中断记录并从仍冻结的原库取得最终备份。恢复重启相同完整 ID 的服务，原先由维护者设置的暂停保留。原会话仍可读取草稿与历史成绩，新的 WASI Submit 通过。

另一套 PostgreSQL、CPU、GPU 与本地辅导站点使用冻结应用 `7a12f93`。首次启动与原库恢复各完成 24 项真实 GPU 自检。正常会话在维护前提交的 CPU、CUDA 向量相加和维护后提交的 CPU、CUDA 矩阵乘法全部通过。GPU 插槽、文件锁与历史 journal 沿用原安装。最终物理快照实际重新打开，恢复前自有活动 journal 为零。

在单独的 CPU 站点，公开 `apply` 已把旧版本切换到含真实新增索引的冻结验收版本。使用最终备份、新数据卷和原地址完成目标 worker 正确/错误程序验证，原会话仍能读取旧成绩和草稿，新提交通过。故障调查中另一次较早候选在 Docker 首次启动修改有效 OOM 设置时拒绝继续，当时未开放该候选 Web。随后版本在创建前记录同一 daemon 的有效默认值。操作见[已有站点升级](deployment/compose-postgres.md#apply-release)。

公开 `apply` 和 `recover` 随后在 GPU 0 的同一全功能站点上完成两个不同四镜像发布包的原地址切换。源包对应 `7a12f93`，目标包对应 `d95a8bc`。原站点在维护前有 1 个账号、1 份草稿、4 次提交和 28 道题。两版均有 35 项迁移。目标实际启动同一块卡、原设备锁与 journal，CPU 和 GPU 的候选正确解均为 accepted，针对性错解均为 wrong_answer，测试记录按原轮次清理。新 worker 完成 24 项自检，原会话可读旧成绩与私有草稿，并获得新的 CPU 和 CUDA 矩阵乘法正式成绩。

第一次 SIGKILL 发生在候选自检期间。重试保留同一 GPU worker 完整 ID 与启动时间。第二次发生在新站点已开放、原测试账号实际删除、升级命令尚未确认完成时。公开 `recover` 继续选定的新卷，实际数据库中该账号仍不存在，CPU 和 GPU 均可用。使用独立测试账号从页面预览并确认发送后，原本地辅导镜像返回了非空回答，正式提交数为零。两代共 12 个临时服务容器及 3 个卷按身份核对后移除，最终物理备份保留，释放设备锁前完整 GPU 进程清单为空。

CPU 故障站点运行了包含故意失败 DDL 的冻结目标包。迁移失败时原站点保持冻结，`recover` 重新开放原版本。原浏览器会话读到此前记录的草稿，并在原地址获得新 accepted。实现中另一次开放站点时遇到 Docker 为共享网络的辅导容器继承 Web 主机名，经断网容器实测后，恢复逐项核对原 Web 完整 ID 和主机名，继续同一目标卷。私有验收文件位于 `test-results/compose-upgrade-2026-11-29/`。

升级后的 CPU 站点可用目标包再次准备，也可用同一组 `apply` 参数读取原完成结果。普通备份入口成功导出并独立打开数据库，实际新增索引有效，迁移记录为 36 项。按手册暂停后保卷重建，4 个服务均换为新容器，原端口和集群身份保留。错误 token 被拒绝，正确 token 等待新 CPU worker 的实际启动约 150 秒后开放，原会话读写草稿并获新 accepted。一次额外的快速启停曾在上一 worker 的心跳仍有效时接收任务。观察脚本过早结束，随后核对同一任务确已通过。集中手册现使用 `upgrade_compose.py resume` 检查本次启动。Compose、候选身份、配置和就绪的 176 项定向测试通过。

<a id="upgrade-copy"></a>

## 跨版本数据库副本

正式 `upgrade_compose.py stage` 接受原站点的物理备份，在独立 rootless Docker 恢复，用来源和目标冻结 Web 镜像核对及迁移，再导出并重新打开新备份。以 `7a12f93` 整站的合成数据迁移到 `d95a8bc`，两个账号、七份草稿、23 项提交和 28 道题保留。重新从产出的归档启动后，55 张表的 575 条记录摘要和 33 个序列与来源一致。最小权限 Web 使用原会话读取原私有草稿，正常 POST 可保存修改，匿名无法读取。

用标准发布工具从同一冻结源码构建了两份验收专用制品。第一份新增一个实际 PostgreSQL 索引，迁移数从 35 变为 36。重新恢复后索引有效，原迁移行、全部业务行及序列逐项比对通过，新增迁移的序列按预期增加一次。第二份在原子迁移内建表后触发数据库错误，命令退出且没有发布候选归档。另一个站点的有效备份也被拒绝。四次操作后均核对源备份摘要以及临时容器和卷清理。本节没有使用 GPU 或切换原站点。原始结果位于 `test-results/compose-upgrade-2026-11-29/`。[操作手册](deployment/compose-postgres.md#upgrade-copy)。

目标迁移容器运行期间实际向宿主迁移进程发送 SIGKILL。复制操作目录后运行清理被拒绝，四个原容器仍在。用新容器占用原目标名称时，原清理命令拒绝操作替代对象。移除验收自建的替代对象后，正常清理成功，最终没有测试容器、卷或已发布归档。结果为同目录 `interrupt-audit.json`。

<a id="default-catalog-site"></a>

## 默认题库、完整 GPU 站点与维护暂停

2026-11-29 从提交 `7a12f938a6bff00abb8d2b0d0ae93aa207e50a34` 构建并导入两个发布包。1,049 个归档文件逐字节匹配 Git，source ID 为 `d00cc036e5af35d89918a85e152c35bb7114ce3c6c5f375dba0279b20664e23a`。两者的 Web、CPU worker 和 WASI 身份相同。十项无设备 worker 检查及 461.052 秒的完整 PostgreSQL/WASI/浏览器应用检查通过。

| 制品 | 自部署主机上的目录 | `release.json` SHA-256 |
| --- | --- | --- |
| 四镜像，支持 GPU＋CPU＋AI Compose | `var/releases/2026-11-29-default-catalog-four-image-1/` | `d462091d5e4a38a4fc570a81e12269c20716249eee7cd09aebf617208b69ba91` |
| CPU | `var/releases/2026-11-29-default-catalog-cpu-1/` | `7a2740996e1885ae5f5ef3340d46ac7a5faf29d33858e9f64f81685536c95fd8` |

在独占的 RTX 3090 上以独立 PostgreSQL、固定回环端口、CPU/GPU worker 和本地 CPU tutor 启动新站点。原 bootstrap 自动发布 56 个知识节点、7 条路径和 28 道题，已核对两道 CUDA 题的版本摘要。七类 CPU 题型的正式正确解、一个错解和一个公开 Run 按预期完成。两道 CUDA 题分别经公开验收 CLI 测试，再交换两个账号各做一次正确 Submit。合计 2 个公开 Run 和 6 个正确 Submit 获 accepted，6 个错解 Submit 获 wrong_answer。匿名和跨账号私有成绩查询分别返回 401、404。本地模型的实际浏览器请求、账号导出与删除均通过。

从原 Web 角色排空评测后，同版本保留卷重建。首轮 worker `e74f7f3682b3` 和新 worker `b77447dbebc7` 各自完成 24 个阶段，启动到观察就绪分别约 13 分 50 秒和 14 分 4 秒。重启期间对外准入保持暂停。两个 worker 均有新鲜状态后，原 UUID 成功恢复准入。两次快照的 55 张业务表、575 条记录一致，33 个序列未回退。原会话、私有草稿及已下架题目均保留。重建后的普通 CPU 提交 `6f5c355f-beed-4b9d-a622-1d70bf1f1ad8` 和 CUDA 提交 `7442b73f-4025-40da-b1ed-720672ced3f3` 均获 accepted。

两类 worker 分别停止后，对应 Submit 均返回 503。独立审计核对 15 份 GPU 终态响应、零活动任务记录和预约、GPU 0 的空清单及容器/网络/卷清理。检查开始时的三个原服务仍为原实例且健康。记录在 `test-results/compose-resume-2026-11-29/default-catalog-releases/`、`catalog-site/` 和 `catalog-site-final-audit.json`。[同版本维护步骤](deployment/compose-postgres.md#maintenance)。

<a id="physical-backup"></a>

## PostgreSQL 物理备份与隔离副本

在独立 CPU 站点创建包含 28 道题、35 项迁移、一个合成账号及一份私有草稿的 PostgreSQL 集群。公开 `create` 命令保存了 53,447,680 字节的物理备份。公开 `verify` 命令在临时匿名卷核对 PostgreSQL 文件清单和 WAL，随后启动断网副本并读出相同的集群、数据库、站点标记和业务数量。Web 与 worker 对账号表的权限差异也经副本查询核对。

错误的外部 SHA-256 被拒绝。另一份副本人为改变一个数据库文件字节，传入该副本自己正确的 SHA-256，PostgreSQL 内部清单核验仍拒绝。原数据库上的草稿正文保留，重复创建未覆盖备份。测试项目容器、网络和卷均清理，原始报告在 `test-results/compose-resume-2026-11-29/database-backup-clean-store/`。该演练覆盖数据库，站点接替、宿主安装身份和可选 AI 卷的恢复需另外验证。

随后在完整 GPU＋AI 临时站点的原准入暂停期间在线执行相同备份。54,318,592 字节的归档在断网副本中通过原生核验并实际启动，读到 2 个账号、7 份草稿和 23 项提交。对原库和恢复副本分别查询，55 张业务表的 575 条记录逐表摘要相同，33 个序列的 `last_value` 和 `is_called` 均相同。该备份含两道 CUDA 题的真实成绩，验证副本未连接设备或 worker。原报告在 `test-results/compose-resume-2026-11-29/catalog-database-backup/`。

使用 `verify --keep-copy` 正常关闭并保留这一备份的恢复副本。另一个断网 PostgreSQL 实例重新打开该卷，55 张业务表与 33 个序列再次逐项匹配原库，结束后按原容器 ID 清理。错误摘要的保留请求也实测清理了本次新建的容器和匿名卷。报告在 `test-results/compose-resume-2026-11-29/retained-db-copy/result.json`。

在单独的内部网络中，以 `d95a8bc` 的冻结 Web 镜像对 `7a12f93` 的恢复副本执行了真实 `migrate`，随后用原 Web 最小角色启动候选应用。两版的 20 个项目迁移文件完全相同。迁移后核对 55 张业务表、575 条记录及 33 个序列，原会话能打开原私有草稿，也能通过正常 HTTP 请求保存新的草稿。匿名请求看不到草稿，CPU/GPU 准入关闭，原备份摘要保持相同。所有副本容器、内部网络和恢复卷均已清理。此演练只覆盖同 schema 的隔离副本。原站点切换与新增 schema 迁移有各自的验收要求。报告为 `test-results/compose-resume-2026-11-29/offline-version-upgrade/result.json`。

首次在常用 daemon 的另一合成数据库尝试时，原生程序以 127 退出。相同的固定 PostgreSQL 镜像 ID 在该存储缺少 `pg_basebackup`、`pg_verifybackup` 和 `pg_waldump`，而在独立存储均可执行。原失败、私有部分文件和已停止的测试数据库卷保留在原安装，测试没有修改该 daemon 的镜像缓存。

## 组件与制品

独立应用入口、初始化阶段、数据库最小权限和原宿主安装标记已实现。27 项 PostgreSQL 检查覆盖迁移、四步初始化响应丢失、两处实际子进程 SIGKILL、授权确认丢失时保留连接/新写入，以及原数据库或 PostgreSQL 元数据丢失后的拒绝重建。46 项文件与配置检查通过，原文件锁、目录 inode、角色凭据和 SQLite 入口保持原范围。

源提交 `7b4fb252e4605614c970f918fb114e5f265f0db6` 的 1045 个冻结文件与 Git 逐字节一致，source ID 为 `e31f84817273afea845d608527f00ba01389bd7cc4bf95a4b8eb6db3c1e301ec`。

| 制品 | 不可变目录 | release.json SHA-256 |
| --- | --- | --- |
| CPU | `var/releases/2026-11-16-cpu-upgrade-target-20/` | `296973de28af8d015d473d0ffd2cfaa6da05a53dff42ea39b173faea0733018b` |
| 四镜像 | `var/releases/2026-11-16-compose-preparation-four-image-1/` | `223c807012581d8a7404ae9c8371d501ab58eb049b0990c0e80fffe7845c0a48` |

两包完成构建和导入。Web/CPU 镜像、源码与 WASI 身份相同。十项无设备 worker 检查及 435.574 秒完整 CPU 应用验收通过，包含真实隔离、浏览器、排空和恢复。临时容器与数据库卷已清理。源码与命令证据在 `test-results/compose-preparation-releases-2026-11-16/`。此前 `7e1aff0` 的冻结包及 434.090 秒应用验收保留在 `test-results/compose-bootstrap-releases-2026-11-16/`，不覆盖新增宿主标记。

## 实际 PostgreSQL、CPU 与 AI 组合

在新的私有安装目录执行公开准备命令，两次相同准备均成功且未启动服务。随后用其返回的真实 Compose 命令启动 PostgreSQL、一次性 bootstrap、Web、CPU worker 和本地 CPU tutor。首次启动至健康用时 170.724 秒。Web/worker 保持最小数据库角色，只有初始化服务持有所有者凭据，应用及初始化均没有设备或 Docker socket。

正常注册账号完成七种题型的正式正确 Submit、一个错解和一个公开 Run，结果为八项 accepted、一项 wrong_answer。实际浏览器另建合成账号，完成私有计划、显式输入预览、一次真实本地模型请求、跨账号拒绝、导出和删除。这些浏览器账号均已删除。截图另行查看，标题、说明、输入与模型回复的起点一致。模型流程验证传输和界面，不替代回答质量审查。

保存私有草稿、学习路径和原会话，并在此合成目录下撤回一道题目后，执行保留卷的 `down` 和原参数 `up`。重建至健康用时 163.892 秒。前后 55 张业务表摘要一致，33 个序列不回退，原会话和草稿可继续使用，下架题目没有被重新发布。重建后又有一项正常正确 Submit 通过。

最后停止原 CPU worker，健康状态变为 unavailable，正常提交返回 HTTP 503。核对原项目资源归属后删除本次自有容器、网络和两个命名卷。私有安装目录及报告保留。原数据卷已经清理，不能直接用该验收目录启动一个替代空站点。证据在 `test-results/postgres-compose-2026-11-16/attempt-1/`，结束于 2026-11-15 18:03:54 UTC，全程未访问 GPU。

## 配置解析问题与后续范围

环境文件的反斜杠重复转义曾在固定 CPU 容器实际复现，原失败保留。改为 Compose 双引号字符串及显式美元符转义后，六种引号、反斜杠、美元符和中文值在容器内逐字相同。四种 CPU/GPU/AI 配置组合另行经实际 Compose 解析。证据为 `compose-dotenv-before-2026-11-16.json`、`compose-dotenv-after-2026-11-16.json` 和 `compose-preparation-parser-2026-11-16.json`，均在 `test-results/`。

随后只读复现宿主变量覆盖准备镜像的问题，按 [ADR-098](adr/098-frozen-compose-model.md) 固定解析后的私有 Compose 模型。53 项文件、配置和拒绝检查通过，实际解析往返、冲突宿主变量、特殊字符路径和独立 `gpu-check` profile 均通过。这批 GPU 配置为未挂载的合成输入，不证明设备成功。

第二轮独立新站点使用 `503c7de` 的公开准备入口和生成的 `compose.sh`，在调用者设有冲突镜像、端口、项目、文件和 profile 环境变量时运行完整 CPU/AI 流程。实际使用的仍是原固定模型：首次健康 173.304 秒、真实 AI 浏览器 16.841 秒、原卷重建 163.886 秒。七题型、Run/错解、55 表/33 序列、原会话/私有草稿、撤回目录、重建后正确提交及离线 HTTP 503 均通过。自有容器、网络和两个卷已清理。记录在 `test-results/postgres-compose-2026-11-16/attempt-2/`，结束于 2026-11-15 18:53:40 UTC，全程未访问 GPU。原第一轮记录保留。

<a id="gpu-compose"></a>

## 实际 PostgreSQL、GPU 与 AI 组合

同一应用包与准备工具另建独立站点 `72a824e0640d4f888cda4c025357d055`，只使用获授权的 RTX 3090 / GPU 0。准备两次分别为 10.279 秒和 9.128 秒，未启动服务。一次 Compose 命令启动 PostgreSQL、初始化服务、Web、CPU worker、GPU worker 和本地 CPU tutor。冲突调用者环境没有改变固定镜像或启动独立检查 profile。

首个 GPU worker `22f630b01bb38341f18848a6ab1add6f99b96829c3423fc853f296edabf332d2` 使用冻结镜像 `sha256:3e522f8eab430aab506c3597e0d4b04a9add72296e8ab5b07edd9fb67000828c`，从 2026-11-15 19:18:54 UTC 启动，到 19:33:14 UTC 观察到全部 24 阶段通过及新鲜就绪。该镜像的执行策略、控制器与任务镜像沿用之前已验收版本。应用和 bootstrap 增量经这次实际硬件完整检查。

仅在这个新建合成站点发布包含两道 CUDA 候选题的完整内容包，固定管理容器没有设备或 Docker socket。七种 CPU 题型、Run/错解通过。向量加法和矩阵乘法经正常版本化 API 共完成十四项任务：八项 accepted、六项针对性 wrong_answer，含两次跨账号正确 Submit。每个账号预约 1170 秒，默认额度未放宽。匿名读取私有结果为 401，另一个账号为 404。实际本地 AI 浏览器流程也通过，合成浏览器账号已删除。发布只影响此测试站点，仓库默认目录仍为 26 道 CPU 题。

随后保留原卷执行 `down` / `up`。初始化容器确认原数据库而未重新导入。PostgreSQL、Web、CPU worker 和 tutor 均健康。但 GPU 0 出现 UID 2048 的外部交互进程，原重建 worker `462da02819a7ae5926bc6a88eee17bcffd1e8264f04811e0509eb4c3c8718d35` 以 `SandboxUnavailable` 退出，未停止外部进程。原尝试保持失败状态。未把首次启动或数据保留当作 GPU 重建成功。

19:56:12 UTC 的独立只读审计确认，重建前后 55 张业务表的 575 条记录摘要一致，33 个序列不回退。GPU 设备为 quarantined，没有物理预约、活动 journal 或未完成提交，CPU 仍可用。保留原站点、私有配置、数据卷和这个已退出的 worker，等待设备空闲后从同一对象恢复。完整请求/结果、首次启动及原失败在 `test-results/gpu-compose-2026-11-16/attempt-1/`，数据审计为 `busy-recreation-audit.json`。不公开其中的账号、令牌、配置与受保护测试文件。
