# 从 2026 年 10 月的题目反馈版升级到当前 CPU 版本

阶段 F 是[开发计划](plan.md)给 2026 年 10 月 24 日交付的编号。这一版新增了针对具体题目版本的错误报告和修订建议，因此也称「题目反馈版」。下文的 F 整站指用当时冻结的 Web 和 CPU 判题镜像、PostgreSQL 启动的完整站点。F → 当前版表示在这个旧站已有账号、草稿和成绩后，升级并核对它们是否保留。[题目反馈版交付记录](acceptance-f.md)

首次验收为 2026-11-15，最新一次为 2026-12-13（Asia/Shanghai）。对应 PRD R-09、AC-07。以下升级均在独立临时站点进行。[生产部署指南](deployment/production.md#f-current-upgrade)

升级演练使用独立 PostgreSQL、回环 HTTPS、WASI 评测器和合成账号。下文列出各次升级实际保留的数据和验证结果。[首次演练的准备工作](acceptance-upgrade-preparation.md)

<a id="native-form-upgrade"></a>

## 题目反馈版升级到 `1376ae9`

2026 年 12 月 13 日，从 10 月 24 日的原始 Web 和 CPU 镜像启动独立站点，再升级到[保留表单输入的 CPU 包](acceptance-compose-postgres.md#native-form-package)。恢复副本逐项核对了 58 张表、550 行数据和 33 个序列。随后应用了四项迁移，保留了旧站题库。

原登录会话和 API 令牌仍然有效，重复发送同一请求返回原提交。私有课程、学习计划、题目反馈和 CPU 预约均保留，先前公开的成绩只显示原来确认过的指标。浏览器还核对了反馈和删除账号，GPU 设备表保持为空。结束后临时进程、容器、卷和网络均已清理。

本次验证的是从原始镜像升级。迁移失败和中断恢复见同一提交的[托管验收](acceptance-hosted-ci.md#评测暂停时保留代码)。

<a id="practice-records-upgrade"></a>

## 题目反馈版升级到 `e1941ee`

2026-12-13，经典 Docker 临时站点从 2026 年 10 月的题目反馈版升级到包含[个人练习记录](editor.md#subject-records)的 CPU 包。旧站以原始 Web 和评测镜像启动，升级前后比对了 58 张表、550 行数据和 33 个序列。应用了四项迁移，涉及 GPU 预约、设备环境、NumPy 评测能力和成绩分享范围。

升级后，原登录会话和令牌仍有效，用原请求键重试会取回同一次提交。旧题库、CPU 预约、私有课程、学习计划、题目反馈和已确认的分享字段都保留了下来。GPU 设备表为空。用 `8e1f669` 的浏览器检查验证了中英文练习记录、题目反馈、旧账号导出和删除。结束后核对了临时容器、网络、数据库卷和本地进程的清理结果。

这次使用 `--upgrade-only`。失败迁移和中断恢复另见[托管工作流](acceptance-hosted-ci.md#practice-records)。

<a id="continuing-paths-upgrade"></a>

## 题目反馈版升级到 `c2e2d82`

2026-12-13，在独立的经典 Docker 引擎上，从 10 月 24 日的原始镜像启动旧站，再升级到[学习路径版](acceptance-compose-postgres.md#continuing-paths-package)的纯 CPU 包。备份恢复核对了 **58 张表、552 行记录和 33 个序列**。升级应用了四项迁移，涉及 GPU 预约与设备环境、NumPy 评测能力和成绩分享范围。原题库保持不变。

使用原会话和令牌可以继续访问本人数据。用相同请求键重试时，站点返回先前的提交。私有课程、学习计划、题目反馈和 CPU 预约都还在，历史成绩只展示原来确认过的指标。浏览器还核对了中英文的[路径进度和下一题入口](acceptance-editor.md#continuing-paths)。

此次演练通过了数据库角色权限、旧账号导出和删除检查。新建的 GPU 设备表为空。演练结束后，临时的网络、容器、数据库卷和本地进程均已清理。失败迁移与中断恢复由[同一提交的托管工作流](acceptance-hosted-ci.md#学习路径与账号导出)另行验证。

<a id="prerequisite-upgrade"></a>

## 题目反馈版升级到 `927f4f5`

2026-12-13，在独立的经典 Docker 引擎上运行 10 月 24 日的 Web 和 CPU 评测镜像，建立带有私有学习记录的旧站点。随后通过回环 HTTPS 升级至 `927f4f5` 的 CPU 包。新版本在题目页增加了[前置知识导航](acceptance-editor.md#exercise-prerequisites)。

升级时比对了 **58 张表、553 行记录和 33 个序列**，并应用了四项迁移，涉及 GPU 预约、设备环境、NumPy 评测能力和成绩分享范围。旧站的题库、会话、私有课程、计划、题目反馈、成绩与 CPU 预约均保留。原令牌重试返回同一条提交，旧成绩仍只公开原先确认的指标。

新版通过了浏览器题目反馈、账号导出和删除、数据库角色权限检查。新增 GPU 设备表为空。演练结束后，临时容器、网络、数据库卷和本地进程均已清理。本次只做 CPU 跨版本升级，失败迁移回退和进程自动重启见[单独的恢复测试](acceptance-g59.md)。

<a id="practice-count-upgrade"></a>

## 题目反馈版升级到 `7f9fa77`

独立站点从 10 月 24 日冻结的 Web 和 CPU 评测器启动，经 HTTPS 升级至 `7f9fa77` 的经典 CPU 包。数据库备份恢复核对了 58 张表、550 条记录和 33 个序列。原会话、令牌重试、私有课程与计划、题目反馈、成绩及资源预约保留，既有成绩的公开范围也经原账号核对。[对应发布包](acceptance-compose-postgres.md#practice-count-package)

<a id="project-filter-upgrade"></a>

## 题目反馈版升级到 `9810d6a`

独立站点先启动 10 月 24 日冻结的原 Web、PostgreSQL 和 CPU 评测器，再迁移至应用 `9810d6a` 的经典 CPU 包。数据库副本核对了 58 张表、550 条记录和 33 个序列，原会话、令牌重试、课程、计划、题目反馈、成绩与预约均保留。原账号在新版取得了新成绩，公开成绩保留原分享范围。[对应发布包](acceptance-compose-postgres.md#project-filter-package)

第一次演练在有旧镜像缓存的临时引擎上结束。旧 Web 镜像能按原完整 ID 查到，但容器内的 Django 管理入口无法导入，新版本迁移尚未开始。首次演练清理后，在一套独立的空存储重新导入同一冻结包，镜像 ID 相同，管理入口可以正常执行，上述升级完成。[检查导入后的 Web 镜像](deployment/releases.md#image-entrypoint-check)

<a id="create-recovery-upgrade"></a>

## 题目反馈版升级到 `94a40b1`

独立 HTTPS 站点先运行 2026 年 10 月 24 日的原应用，再升级到当时推荐的 CPU 包。数据库副本核对了 58 张表、552 条记录和 33 个序列。旧会话、令牌重放、私有课程与计划、题目反馈、正式成绩和预约均保留。旧成绩的分享范围、原站内容目录、升级后的实际提交与账号删除也通过核对。[推荐制品与整站实测](acceptance-compose-postgres.md#create-recovery-package)

<a id="offline-queue-upgrade"></a>

## 升级到支持独立 Compose 队列超时的 CPU 发布包

12 月 9 日首次重跑时，旧版 CPU worker 的 Agent 自检 `agent/loop-turn-budget` 返回 `time_limit`，预期为 `wrong_answer`。部署在迁移前结束，临时容器和测试卷已清理。下列升级使用同一对发布包和原时限。

从 2026 年 10 月的题目反馈版升级到 `672f80a` 的经典 CPU 包时，协调器在临时 HTTPS 站点备份、恢复并核对了 58 张表、553 条记录和 33 个序列。原会话、令牌幂等、私有课程与计划、反馈、正式成绩及其预约均保留。原账号在新版本完成了真实提交和删除，GPU 表为空。[制品清单与独立 Compose 验收](acceptance-compose-postgres.md#offline-queue-package)

<a id="shared-knowledge-upgrade"></a>

## 升级到支持跨题库撤回的 CPU 版本

2026 年 10 月的题目反馈版在独立 PostgreSQL 与 HTTPS 站点升级到 `a32a177`。数据库副本核对了 58 张表、552 条记录与 33 个序列。旧账号的私有课程、计划、反馈与预约均保留，旧成绩的公开字段范围和站点原目录也核对通过。升级演练已清理自有服务及数据库卷。[该次发布包](acceptance-compose-postgres.md#shared-knowledge-package)

<a id="cuda-source-size-upgrade"></a>

## 升级到按字节校验 CUDA 源码的版本

12 月 2 日，实际运行的 10 月 24 日题目反馈版在经典 Docker 临时站点升级到 `e8c1ee3` 的 CPU 包。冻结复制核对了 58 张表、550 条记录和 33 个序列，随后执行四项新增迁移。旧会话、令牌、成绩、课程、计划、反馈和预约均保留。通过 HTTPS 验证了题目反馈，并核对私有导出、原分享范围和数据库角色权限。临时服务和数据库卷均已清理。原始报告位于 `test-results/cuda-source-admission-20261202/classic/feedback-upgrade/deployment-acceptance.json`。[该次发布包](acceptance-compose-postgres.md#cuda-source-size-package)

<a id="editor-line-endings-upgrade"></a>

## 升级到修复编辑器多行源码的版本

12 月 2 日，在经典 Docker 的临时站点先运行 10 月 24 日题目反馈版，再升级到 `b72f465` 的 CPU 包。冻结复制时比对了 58 张表、553 条记录和 33 个序列，随后执行四项新增迁移。学员的既有会话、令牌、私有课程与计划、成绩、题目反馈和预约均保留。升级后经 HTTPS 提交题目反馈，核对了私有导出与原成绩分享范围，并验证 Web 和 worker 的数据库权限。测试卷、容器和进程均已清理。原始报告位于 `test-results/editor-text-20261202/classic/feedback-upgrade/deployment-acceptance.json`。[该版 CPU 包](acceptance-compose-postgres.md#editor-line-endings-package)

<a id="domain-evidence-upgrade"></a>

## 升级到按知识点归属统计领域的版本

12 月 2 日，经典 Docker 上的站点从 10 月 24 日题目反馈版升级到 `e743a95` 的 CPU 包。数据库副本中的 58 张表、550 条业务记录和 33 个序列均通过比对，随后执行四项新增迁移。旧会话、正式成绩、私有课程及计划、题目反馈和预约均保留。升级后的 HTTPS 题目反馈、CPU 提交、分享字段范围及数据库角色权限通过检查。临时容器、数据库卷和自有进程均已清理。报告位于 `test-results/domain-evidence-2026-12-01/classic/feedback-upgrade/deployment-acceptance.json`。

<a id="submission-editor-upgrade"></a>

## 升级到能从历史提交继续编辑的 CPU 版本

12 月 1 日，经典 Docker 和 containerd 上的两个独立站点都从 10 月 24 日题目反馈版升级到 `a5fd667`。每个站点核对了 58 张表和 33 个序列，分别保留 553 条和 550 条业务记录，随后执行相同的四项新增迁移。原会话、令牌、草稿、成绩、题目反馈和已分享字段的范围均保留，升级后通过 HTTPS 提交反馈、继续判题和删除测试账号。原目录保留，GPU 设备表为空，临时资源已清理。containerd 的结果位于 `test-results/verified-editor-2026-12-01/native-package/feedback-upgrade/`。

经典存储第一次安装旧版时，Agent 错解自检 `agent/incorrect-report` 返回 `time_limit`，当次演练在迁移前结束。临时容器和数据库卷已清理。独立重试使用同一对发布包和原时限完成了升级，第一次超时的具体原因尚未确定。两次记录分别位于 `test-results/verified-editor-2026-12-01/f-upgrade/` 和同级的 `feedback-upgrade-repeat/`。

<a id="readiness-upgrade"></a>

## 升级到支持做题页状态重查的 CPU 版本

11 月 30 日，两个独立临时站点从 10 月题目反馈版升级到 `757dd04`。经典 Docker 与 containerd 各复制 58 张表和 33 个序列，分别核对 551 条和 552 条原有业务记录。两个站点均执行四项新增迁移，保留题库目录、原会话、令牌重放、题目反馈、私有记录、成绩与分享范围。升级后的 HTTPS 反馈和 CPU 判题通过，GPU 设备表保持空，测试资源清理通过。原始报告位于 `test-results/readiness-release-2026-11-30/f-upgrade/` 及同目录下的 `native-package/feedback-upgrade/`。

<a id="task-cleanup-upgrade"></a>

## 升级到评测任务清理修复版

`e04ea44` 的两个 CPU 包分别在经典 Docker 和 containerd 存储上，从实际运行的 10 月 24 日题目反馈版升级。两个独立站点各复制 58 张表和 33 个序列，经典存储有 550 条业务记录，containerd 有 553 条。升级执行了 GPU 资源、GPU 环境、NumPy worker 能力和成绩分享范围四项迁移。原会话、令牌幂等重放、私有导出、题目反馈和正式成绩均保留，GPU 设备表为空。HTTPS 浏览器和升级后的 CPU 提交通过，测试资源已清理。报告位于 `test-results/gpu-repeat-cleanup-release-2026-11-30/f-upgrade/` 和 `native-package/feedback-upgrade/`。

<a id="cuda-optimization-upgrade"></a>

## 升级到含 CUDA 优化课程的 CPU 版

2026-11-29 在两个各自独立的临时 HTTPS 站点启动 10 月 24 日题目反馈版，写入合成账号、草稿、课程和真实 CPU 成绩，再升级到 `f663a89`。经典 Docker 使用两代格式 1 包，containerd 使用两代格式 3 包。各自复制了 58 张表和 33 个序列，两个合成站点分别有 551 和 552 条业务记录。升级执行四项新增迁移，保留原会话、令牌、题目反馈、成绩及分享范围，随后再次提交、浏览器反馈和临时资源清理均通过。两个站点的原目录都得到保留。报告位于 `test-results/cuda-optimization-2026-11-29/f-upgrade/` 和 `test-results/containerd-release-2026-11-29/feedback-upgrade/`。[两种存储的制品](acceptance-compose-postgres.md#cuda-optimization-package)

<a id="complete-catalog-upgrade"></a>

## 题目反馈版升级到完整双语目录版本

在临时 HTTPS 站点启动 2026 年 10 月 24 日的原始 Web 和判题镜像，写入合成账号、私有草稿、版本反馈及真实成绩，再升级到 `dfde1c5` 的 CPU 发布包。数据库复制核对了 58 张业务表、550 行和 33 个序列，随后运行四项新增迁移。原会话、私有导出、令牌、正式成绩和分享范围保留，升级后可以继续提交。已有站点沿用原目录。完整的 61 个英文节点和 29 道英文题由新建站点的初始化单独验证。演练进程已退出，自有容器和数据库卷已清理。报告位于 `test-results/complete-catalog-release-2026-11-29/f-upgrade/deployment-acceptance.json`。

<a id="worker-observation-upgrade"></a>

## 题目反馈版升级到支持评测心跳与运维指标的版本

在独立的回环 HTTPS 站点实际运行冻结 F Web 和 worker 后，协调器通过 `apply` 升级到 `1333890` 的 CPU 包。复制核对了 58 张业务表、552 条记录和 33 个序列，随后执行两项 GPU 迁移、NumPy worker 字段迁移及分享指标迁移。原账号会话、令牌幂等重放、课程与学习计划、草稿、题目反馈、公开分享的原范围及 CPU 成绩与预约均保留。升级后的正式提交、浏览器反馈流程、删除账号和测试资源清理通过。原目录保留，GPU 设备表为空。[该版制品](acceptance-compose-postgres.md#worker-observation-package)。

<a id="discovery-upgrade"></a>

## 题目反馈版升级到支持中英文检索的版本

冻结的 F Web 和 worker 在新建的临时站点实际运行后，协调器将站点升级到 `f16d707` 的 CPU 包。完整验收核对了 58 张表、550 条记录和 33 个序列，并执行四项新增迁移。原会话、私有课程和笔记、题目反馈、CPU 成绩、令牌重放和已分享字段的范围均保留。升级沿用原目录，GPU 设备表为空。新提交、HTTPS 浏览器流程、删除账号以及测试资源清理均通过。[该版制品与摘要](acceptance-compose-postgres.md#discovery-package)。

首次尝试的外层验收进程收到了终止信号。原协调器随后完成切换，目标站点经 HTTPS 可用，复制记录为 58 张表、552 条记录和 33 个序列。已保留该临时数据库的冷备份并清理其服务。上述完整验收使用独立的新站点，在同一用户服务中从建立原会话一直运行到清理结束。

<a id="attention-upgrade"></a>

## 题目反馈版升级到支持 NumPy 的版本

2026-11-29 在独立临时站点运行了冻结的 F Web 和 worker，随后通过公开发布命令升级到 `e20d5f3` 的 CPU 包。原 F 清单为 `896e1c1b605025376ed30786ea4e79d3fde008c97e7d114bf91febd86cc62482`。目标目录和摘要见[该版制品](acceptance-compose-postgres.md#attention-selfhost-package)。

复制核对覆盖 58 张表、553 条记录和 33 个序列。目标实际执行 GPU 资源、GPU 准入环境、NumPy worker 能力、成绩分享范围四项新增迁移。原会话、私有课程与计划、题目反馈、CPU 成绩与预约、令牌幂等重放及 `sequential-v1` 分享范围均保留。升级沿用原目录，GPU 设备表为空。通过 HTTPS 浏览器检查、新正式提交和账号删除后，临时数据库卷、网络与进程均已清理。

早期一次并行演练在候选 CPU 启动超时后正常回退。另一次使用原 F 时，Agent 自检达到限额，启动被拒绝。上述通过记录来自单独运行的完整升级，沿用原 F 镜像、启动自检和执行限额。[运行命令](deployment/production.md#f-current-upgrade)。

<a id="runner-upgrade"></a>

## 11 月 29 日交付包与部署 runner 命令

原 F 清单摘要为 `896e1c1b605025376ed30786ea4e79d3fde008c97e7d114bf91febd86cc62482`。目标为源提交 `d95a8bc` 的 CPU 包，清单摘要为 `dd83a29a2c51a68badb4286c17f8f3778bedb2af58bfc3920f4a51e50fc8ef17`。两代应用使用各自的原镜像、PostgreSQL、HTTPS 代理及 WASI worker。[发布目录](acceptance-compose-postgres.md#catalog-performance-package)。

在临时挂载命名空间中准备工作流指定的 `/srv/praximesh/` 路径，按 `deploy.yml` 中的原始 shell 依次执行 `status`、首次 `apply`、升级 `apply`、`status`、`recover` 和最后的 `status`。首次安装发布旧 F 目录，升级保留该目录。预检也实际拒绝了无效操作与无效发布摘要。此次由本机执行命令，GitHub 远程派单要在注册后的目标节点另行验收。[部署 runner 手册](deployment/ci.md)。

| 环节 | 实际结果 |
| --- | --- |
| 旧 F → 新 CPU | 两代分别为 `24e02151b98c` 和 `7d16dc90bd22`。冻结复制核对 58 张表、552 条记录、33 个序列，新增下文列出的三项迁移。 |
| 应用与权限 | 原会话、令牌、草稿、正式成绩、课程及分享字段保留。HTTPS 浏览器、新提交和删除账号通过，GPU 设备表为空。 |
| 恢复当前代 | `recover` 回到相同数据库与代，55 张业务表的 524 条记录逐表摘要相同，回环 HTTPS 返回 200，CPU 评测可用。 |

整次演练用时 676.847 秒。清理完成后独立核对了原站点三个服务的容器 ID、镜像、启动、重启次数和健康状态，也核对了临时卷、网络、容器和进程均已清理。原报告在 `test-results/compose-resume-2026-11-29/f-performance/deployment-acceptance.json`、`namespace-process.json` 和 `f-performance-final-audit.json`。

## 11 月 29 日默认 CUDA 题库对应的 CPU 发布包

用同一原 F 制品升级到源提交 `7a12f93` 的 CPU 包。目标为 `var/releases/2026-11-29-default-catalog-cpu-1/`，清单 SHA-256 为 `7a2740996e1885ae5f5ef3340d46ac7a5faf29d33858e9f64f81685536c95fd8`。[同源制品](acceptance-compose-postgres.md#default-catalog-site)。

两代应用 `f5b9debe67c6` 和 `3944b475e823` 均从各自的原 Web/worker 镜像实际启动。冻结复制核对 58 张表、550 条记录及 33 个序列。目标只增加 `core.0004_gpu_resources`、`core.0005_gpu_admission_environment` 和 `showcase.0002_shared_metric_scope`。原会话、草稿、CPU 正式成绩和预约、私有课程与计划、版本反馈、令牌重放及分享字段保留。原目录保持原发布状态，旧站升级不会自动发布新安装已有的两道 CUDA 题，GPU 表为空。

回环 HTTPS 浏览器、新正确提交及删除账号通过。2026-11-28 22:07 UTC 完成，两代临时应用、数据库卷、网络及本地进程均清理。独立复核确认三个原服务的镜像、容器 ID、启动和健康状态与检查开始时一致。报告为 `test-results/compose-resume-2026-11-29/f-current/deployment-acceptance.json` 和 `f-current-final-audit.json`。这次升级走发布协调器。固定版本 Compose 的同版本维护另有[实际验收](acceptance-compose-postgres.md#default-catalog-site)。

## 11 月 15 日固定输入

验收调用者为干净提交 `a8a3457b93e3a0159f882d1ca78e921ff238feb2`。发布包沿用原归档，未重新打包或修改历史迁移。

| 输入 | 目录与身份 |
| --- | --- |
| 旧 F | `var/releases/2026-10-24-f-candidate-1/`。manifest SHA-256 `896e1c1b605025376ed30786ea4e79d3fde008c97e7d114bf91febd86cc62482` |
| 当前 CPU | `var/releases/2026-11-13-cpu-upgrade-target-4/`。manifest SHA-256 `767551ab285abe431a5e0ca692d0a34631a122227dd80510ca2a97e24e4e0741` |
| 当前源码 | `0b9a69c6c8d7a700c62a3c9e4e579a129616de14`。981 个文件及镜像身份见[同源发布包](acceptance-current-releases.md) |
| WASI bundle | SHA-256 `ad9edfbe0cc8a4996789175f8fcb42feee618c8b4b21a8618858f5bf1fdd595d` |
| Caddy | 固定 2.11.7，官方归档经脚本校验。二进制 SHA-256 `678ade3bfc088749c81a681adc603333ee0bb023b6a6cfe3c0f58bef8ff854e9` |

使用 `scripts/deploy_acceptance.py --upgrade-only`，分别传入上述原包与新包、各自摘要及新证据目录。浏览器预检实际生成截图。整站命令退出码为 0，耗时 475.595 秒，报告为 `passed: true`、`phase: complete`，共两代应用。

## 同日第二轮：当前 GPU 修复源码对应的 CPU 包

从干净提交 `75e2762841dec735eecd6e313df0c9a8a1ec39c3` 制作的 CPU 目标包为 `var/releases/2026-11-15-cpu-upgrade-target-5/`，manifest SHA-256 `b29d6cbd8f5f5a3a6e32954ff31106ed43a9f997c59004cc82c1abc4ecd82f61`。988 个源码文件逐字节匹配 Git。它与同批四镜像包的源码、Web/CPU 镜像和评测配置相同，详见[当前包记录](acceptance-current-releases.md#uvm-release)。

再次使用原 F 包、同一固定 Caddy 和全新临时站点执行完整 `--upgrade-only`，退出码 0，耗时 **477.745 秒**，报告 `passed: true`、`phase: complete`。下述三项实际迁移、原数据/角色/会话/分享范围、HTTPS/WASI、浏览器及清理检查重新通过。仍不访问 GPU。证据在 `test-results/uvm-releases-2026-11-15/upgrade-process.json` 和 `f-current-upgrade-1/deployment-acceptance.json`，不覆盖第一轮报告。

## 实际验证范围

- 运行旧 F 应用后建立 CPU 提交历史及预约、账号、会话、草稿和私有学习数据，经数据库复制和新应用迁移比较保留结果。升级不会自动发布或覆盖目录。
- 实际新增 `core.0004_gpu_resources`、`core.0005_gpu_admission_environment` 和 `showcase.0002_shared_metric_scope`。旧迁移保持原字节。GPU 设备表为空。
- 核对新资源表与学习/社区表的实际角色权限。Web 对设备表仅可读。worker 可读、插入和更新设备记录，不能删除或取得额外表权限。
- 升级后验证真实评测、会话、令牌、请求幂等性、私有导出，以及 HTTPS 浏览器中的版本题目反馈。原分享继续使用 `sequential-v1` 字段范围。
- 验证保留账号的 Web 角色删除与级联。备份恢复比较覆盖 58 张表、33 个序列和 550 行数据。

本次成功升级不包含跨版本失败迁移回滚或 worker 自动重启专项。当前版本的完整故障恢复矩阵另见 [G59](acceptance-g59.md)。回环证书不证明公网证书或系统信任。本次升级未访问 GPU，不证明 CUDA 执行、GPU 队列或 GPU 发布升级成功。

## 清理与原站点

验收报告确认清理通过，无残留自有资源、数据库命名卷已删除、本地进程均终止，独立 Docker 客户端目录也已删除。再次只读核对原 Web、CPU worker、tutor 的完整容器 ID、镜像、启动时间和健康状态，均与本次开始前一致。旧 F 的两份不可变镜像缓存已恢复，原发布归档保留。

原始私有证据位于忽略目录 `test-results/f-current-authorized-2026-11-15/`：

- `preflight.json`、`browser-preflight.json`：授权范围、固定输入和实际截图预检。
- `upgrade-1-process.json`、`upgrade-1.log`：原命令、进程、终态及耗时。
- `upgrade-1/deployment-acceptance.json`：数据、权限、迁移、浏览器及清理结果。
- `upgrade-resource-observation.json`：原服务和旧镜像缓存的最终核对。

同日维护者也重新授权使用 GPU 0。设备身份和初步完整 SMI 空列表观察单独保留，不并入本页 CPU 升级通过结论。GPU 硬件、专用部署 runner、目标站点及公开运营政策仍按[需求追踪](requirements.md)分别完成。
