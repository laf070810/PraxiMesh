# G54 开放 GPU 站点后如何保留新增数据

2026-11-02。对应 PRD R-09/16。[设计](rfcs/022-gpu-release-coordination.md)、[决策](adr/070-durable-gpu-exposure-decision.md)、[集中入口](deployment/container-gpu-worker.md#durable-exposure)。测试未实际使用 Docker、PostgreSQL 或 GPU 操作，没有改动既有站点服务。

## 已实现

候选版本准备完成后，协调器先保存使用哪个数据库的决定，再恢复接单、切换代理，并从站外检查 CPU 和 GPU 评测是否可用。记录包括原操作、完整发布代、归档、验证轮次、启动实例、所有者、配置、环境和 Web 端口。恢复接单或切换代理时若响应丢失，重试会先读取当前状态。此时保留新库和原 worker，也不会重复发起候选测试。

开放后的合法用户任务可以继续排队、运行。只读数据库快照核对原实例和新鲜性，并复用冻结应用的正式准入规则检查兼容任务、租约及预算。最终外部健康同时要求 CPU/GPU available。观察本身不释放预约或清理数据，普通准备与启停仍要求原暂停和维护路由。已开放后再次暂停/撤回路由须走原库恢复。完成新启动验证后建立新开放记录，保留历史及当前库。

当时公共命令尚未启用 GPU 发布和恢复。完整 apply、对外开放前的回退、开放后的整站恢复及 GPU→CPU 切换在[后续版本](acceptance-gpu-site.md#public-command-success)验证。

## 验证范围

最终 `test-results/g54-components-final.xml/.log`：**708 passed、14 skipped**。包括候选准备/轮次、开放站点、原库恢复、配置发布、worker/就绪、冻结、原 CPU 发布、Web 恢复和制品校验。14 项跳过均为实际 PostgreSQL 专项：7 项配置/快照、5 项冻结、2 项候选事务。未计入通过数。下方子集与最终结果不累计。

首轮 `test-results/g54-exposure-initial.xml/.log` 为 106 passed。随后按实际数据库字段核对预约，`g54-reservation-before.xml/.log` 复现了两项错误：有效 UUID 任务被拒绝，而整数任务 ID 可能被接受。修正后使用真实字段形状，正式租约/预算仍由应用准入校验。该失败记录保留，不能把最初的整数测试模型当作真实数据库通过。

`g54-exposure-components.xml/.log` 为 166 passed、7 skipped，覆盖开放站点、只读快照、健康响应和原 worker/就绪保护。7 项实际 PostgreSQL 检查因 SQLite 环境跳过，其中新增一项开放准入、UUID 预约保留及外来暂停拒绝。测试没有连接 PostgreSQL，也不计跳过为通过。

实际执行私有文件、文件锁、冻结源码读取和 CPU 子进程 SIGKILL。Docker、代理、数据库、设备环境、正式成绩与用户写入为明确的测试模型。七处开放过程中断点覆盖决定落盘、恢复准入但未确认、resumed、activating、代理切换但未确认、外部健康完成及最终 active 落盘。父进程核对信号并回收自有子进程，重试保留原启动和用户写入模型，不再执行 GPU 测试提交。

边界检查包括未完成/丢失准备、错误轮次和归档、CPU/GPU 就绪失效、错库/目标/路由/端口、owner/启动改变、异常或过期快照、不兼容任务和预约、非布尔可用标志、损坏日志、再次暂停及撤回路由。恢复后新轮开放站点同时覆盖 active 和 rolled_back 结尾。旧记录与当前数据库保持不变。慢环境观察须在最终身份核对后再次检查心跳，不能沿用检查前的新鲜性。

本次未更改编辑器资源、页面或内容，也未重建既有服务。README 的当前能力与最短启动入口保持准确。编辑器和页面对齐的独立结果仍见[原验收](acceptance-editor.md)，未重复浏览器验收。

Ruff、格式、无 Django 设置的独立模块导入及差异检查通过。`g54-identity-docs.json` 记录九份文档的 469 个本地链接与最终源码摘要：相对 `1185bc2`，CPU/GPU 执行策略及控制器契约未变。worker 契约因 `scripts/deploy_database.py` 的只读开放站点快照而变化，后续运行须制作匹配的新冻结制品，不改写旧发布包。未构建或导入镜像，也未签发任何运行凭证。
