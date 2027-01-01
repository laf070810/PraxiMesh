# GitHub 托管应用与 WASI 验收

基线执行于 2026-11-02，本页更新于 2027-01-01。对应 PRD R-09、AC-07。

1 月 1 日，`b648ba0` 的[浏览器检查](https://github.com/laf070810/PraxiMesh/actions/runs/53130382150/job/164525313360)在游客浏览环节失败。公开注释只标出了启动位置和 `tests/browser_discovery.py` 的第一行，无法据此判断哪一步出错。后续 `c6a0ce3` 的[同一项检查](https://github.com/laf070810/PraxiMesh/actions/runs/53132471005/job/164531881613)通过。游客浏览脚本现沿用编辑器的报错方式，按工作流对应的 Git 提交核对出错位置。注释只显示文件和行号。

1 月 1 日，加入回归模型挑战的 `e7963d8` 已通过[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52989391907)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52989391947)。[新 CPU 包](acceptance-compose-postgres.md#lessons-package)使用的 `8d36fa2` 已通过[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/53002597497)。

12 月 31 日，加入[观测站练习](content.md#observatory-review)的 `4a98037` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52965257840)。[WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/52965257699)在 PostgreSQL 初始化和中断恢复检查中失败。本地重现时，新库有 32 道题，预期清单漏了新增的三道。补齐三个题目版本摘要后，在独立 PostgreSQL 17 容器中复查了新库、重复启动、中断恢复和路径内容，24 项通过。普通测试也会逐题比较源码目录和这份清单。

12 月 31 日，`7f0d408` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52925024039)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52925023976)。[游客重查](acceptance-editor.md#guest-readiness)在两套[独立单卡站点](acceptance-compose-postgres.md#guest-status-cuda)上另做了 CUDA 实测。

12 月 30 日，修复 GPU 自检计数的 `56156bd` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52758903689)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52758903645)。本地另有 268 项相关测试通过，包括独立测试库中的 WASI 复查和两次正式提交。次日用同一版状态命令核对了[常驻站点的两轮自然复查](acceptance-compose-postgres.md#overnight-recheck)。

12 月 30 日，`8151ba1` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52741293883)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52741293941)。该提交让新建 PostgreSQL 站点默认使用带[评测状态筛选](acceptance-editor.md#practice-readiness)的 `f0f9aa9` 发布包。显卡离线、恢复接单和中断后继续验收的结果见[两套单卡站点的测试](acceptance-compose-postgres.md#practice-cuda)。

本地按 `uv.lock` 安装了 Django 5.2.20。常规测试通过 5,531 项，另外 276 项需要补充环境。按用例名核对，258 项在配好 PostgreSQL、真实 WASI 和固定版本 Caddy 的环境中通过，余下 18 项用固定 CPU 容器和 PostgreSQL 验证了中断恢复。合并三份报告，5,807 个不同用例全部通过。

12 月 30 日，[游客写代码后登录](acceptance-editor.md#guest-draft)的 `ce4cc0f` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52634615301)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52634615304)。浏览器在导入后的发布包上检查注册、保存超时、另一处修改草稿和正式提交。旧包没有游客确认窗口时，验收程序会跳过这条流程。

本地常规测试通过 5,421 项，另有 275 项需要额外环境。按用例名核对，257 项在 PostgreSQL 和真实 WASI 环境中通过，另外 18 项在固定 CPU 容器和 PostgreSQL 上验证了中断恢复。合并三份报告，5,696 个不同用例都有通过记录。真实显卡结果单列在[单卡验收](acceptance-compose-postgres.md#guest-cuda)中。

12 月 30 日复核，以下三次推送的应用和 WASI 检查均通过。真实单卡站点另发现了[任务开始时间早于创建时间](acceptance-g4.md#claim-time)的问题。修复版增加了两个 PostgreSQL 连接并发提交和领取任务的检查。

| 提交 | 应用与内容 | 真实 WASI |
| --- | --- | --- |
| `9a6900c` 只向使用当前计时规则的评测进程派单 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52550948540) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52550948813) |
| `9dd1cfd` 每批计时前等待一个 CPU 配额周期 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52574901349) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52574901510) |
| `96bcb80` 修复领取 GPU 任务时记录的开始时间 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52583819439) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/52583819195) |

12 月 29 日，包含[恢复时更换服务凭据](acceptance-compose-postgres.md#reinstalled-host)的 `5a5f1f3` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52500177974)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52500177973)。[筛选栏修复版](acceptance-compose-postgres.md#filter-package) `55b416a` 也通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/52503995879)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/52503995806)。单卡评测和[常驻站点升级](acceptance-compose-postgres.md#filter-upgrade)在自部署环境中完成。

12 月 26 日，以下三次推送的两项检查均已通过。[日志轮换](acceptance-compose-postgres.md#site-log-rotation)和[定时备份恢复](acceptance-compose-postgres.md#scheduled-checksum-restore)在自部署主机另行验证。

| 提交 | 应用与内容 | 真实 WASI |
| --- | --- | --- |
| `ff6da87` 另存备份校验值及恢复结果 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51959270959) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51959270939) |
| `af10b22` 检查已部署站点的日志轮换 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51955736666) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51955736676) |
| `a5c7b0b` 新建单卡站点使用新版编辑器 | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51945623073) | [通过](https://github.com/laf070810/PraxiMesh/actions/runs/51945622950) |

12 月 26 日，编辑器与提交重试版 `9121be6` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51917773697)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51917773559)。[桌面和手机对照](acceptance-editor.md#writing-space)与[单卡 CUDA 评测](acceptance-compose-postgres.md#writing-cuda)在自部署环境中另外复查。

`bcdfe37` 将这份包设为新建 CPU 站点的默认版本，也通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51925334266)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51925334299)。

12 月 26 日复核，`c76e26f` 的[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51637579206)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51637579153)均已通过。这次提交把[重发原表单与评测进程离线](#retry-bursts)加入 HTTPS 验收。下文的并发数据来自本机测试。GitHub 的两个工作流都不向常驻站点发布应用。

12 月 25 日，[提交重试](acceptance-editor.md#submission-retry)所在的 `4232ef3` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51625233646)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51625233597)。两项结果都已核对完整提交号。此前出错的 [HTTPS 做题流程](#draft-https)也已通过。

[上一版发布包的源码](acceptance-compose-postgres.md#results-package) `5e01b75` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51609932739)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51609932728)。`595e585` 将新建 CPU 站点的默认版本改为这份包，也通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51618159845)。

12 月 24 日，新站默认选择 `55c42be` CPU 包的启动器 `420b43d` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51596653003)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51596652817)。已按提交号核对 HTTPS、构建与导入、迁移失败与恢复、依赖审计和制品留存步骤。

上一版 CPU 包的启动器 `a9e58e0` 也通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49311212044)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49311211951)。

维护者授权后，`main` 的 111 个本地提交于 2026-11-02 推送到 `origin/main`。以下基线验收绑定提交 `2f2c9b0f95ead9f0c02646217c6af53d813a1f9c`。两项工作流均由该次 push 触发，并在首次运行中成功结束。后续结果在本页按各自提交分别记录。

| 工作流 | 结果 | 实际覆盖范围 |
| --- | --- | --- |
| [应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/41413486972) | `success` | SQLite、PostgreSQL、编辑器构建、浏览器和容器五项 job。容器 job 包含默认 Compose 验收 |
| [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/41413486898) | `success` | 固定解释器构建、启动探针与评测测试、HTTPS/浏览器/数据库权限和容量、发布包构建与导入、迁移失败及中断恢复、依赖审计、制品上传 |

应用工作流于 2026-11-02 08:42 UTC 完成，WASI 工作流于 09:29 UTC 完成。2026-11-11 的 GitHub API 复核确认，两项工作流的 `head_sha`、`run_attempt=1`、终态及 WASI 全部步骤仍与原记录一致。工作流成功不将其内部按条件跳过的用例自动计作通过。本记录不借用其他版本或本地运行的用例数量。

<a id="draft-https"></a>

## 草稿检查在 HTTPS 下遇到的证书问题

启动器 `595e585` 的 [WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/51618159876/job/159547020160)在 HTTPS 站点的浏览器检查中退出。公开注释指向 `scripts/production_acceptance.py` 第 925 行和 `tests/browser_smoke.py` 文件开头。能确认失败的步骤，单凭注释无法确定是哪条断言。

这一版在浏览器流程中新增了[两个页面同时编辑草稿](acceptance-editor.md#draft-conflicts)的检查。为了在保存期间继续输入，旧脚本用 Playwright 的 `route.fetch()` 代发请求。临时站点的证书只在这次启动的 Chromium 中按公钥核验，代发请求没有使用这份配置。

12 月 25 日，在回环地址上使用固定 JSON 响应，分别检查 HTTP 和带临时证书的 HTTPS。下表统计服务端收到的 POST 次数。这个实验单独验证了本机能复现的证书问题。

| 等待保存响应的方式 | HTTP | HTTPS |
| --- | ---: | ---: |
| Playwright 代发请求 | 1 | 0，证书校验失败 |
| Chromium 发出请求，延迟交给编辑器 | 1 | 1 |

`4232ef3` 的测试让 Chromium 沿用原会话和证书配置，读取一份响应副本后再延迟或丢弃对编辑器的确认。测试结束后不保留证书。后续的 HTTPS 检查还会为做题和 NumPy 两个脚本分别记录失败行号。注释只显示经当前提交核对的源码位置。

<a id="retry-bursts"></a>

## 多人同时提交后再发一次原表单

12 月 25 日，在本机回环 HTTPS 站点运行 `scripts/production_acceptance.py --capacity`。应用含 `4232ef3` 的重试改动，使用 Caddy 2.11.7、两个 Gunicorn 进程（各两个线程）、PostgreSQL 和一个通过 140 项启动检查的 WASI 评测进程。

每组学员同时提交「只累加正数」。计时从这一组发出请求开始，到客户端读到最后一份通过结果为止。计时结束后，每人重发一次原表单，保留原来的请求键和草稿版本。评测期间，两组浏览者分别发出 160 和 320 次请求，均未出错。

| 同时浏览人数 | 提交人数 | 正式通过 | 查到最后一份成绩 | 重试取回原任务 |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 6 | 6 | 23.976 秒 | 6 |
| 16 | 12 | 12 | 48.071 秒 | 12 |

逐份核对了成绩页的排队时间和处理时间。两组重试前后，数据库中的任务、请求键、额度记录、草稿内容和保存时间均相同。关停评测进程并等心跳过期后，再发原表单仍返回 HTTP 200 和原任务。改用新请求键或旧版无键表单提交均返回 503，没有新增任务。此时仍能看成绩和保存草稿。

以上是本机源码版的复验。固定发布包 `5e01b75` 尚无这项重试保护。[浏览器断线检查](acceptance-editor.md#submission-retry) · [复验步骤](deployment/validation.md)

<a id="installed-runner"></a>

## 发布入口怎样处理切换中断

2026 年 12 月 30 日，在独立的 rootless Docker 引擎上，用 [`ce4cc0f` CPU 包](acceptance-compose-postgres.md#current-package)和[预装的部署入口](deployment/ci.md#installed-runner)演练了发布与恢复。工作流输入由测试提供，站点使用回环 HTTPS、独立 PostgreSQL、合成账号和真实 WASI 评测。

完整演练从入口执行了三次 `apply`、三次 `recover`。另有八次成功的 `status`，分别与直接查询和部署记录核对。初始化前查询会报错，状态目录仍不存在。

| 场景 | 核对结果 |
| --- | --- |
| 首次发布和再次发布 | 只在首次发布时导入示例题库。换到新数据库后，学员记录不变，新账号得到新的 ID。 |
| 数据库迁移建表后主动报错 | 发布命令返回失败。事务回退后，测试表和迁移记录都不存在。原版本重新接单，原学员能继续提交。 |
| 切换前中断，查询结果为 `validating` | 恢复到原数据库，状态为 `rolled_back`，未切换的候选进程已停止。 |
| 切换后中断，查询结果为 `exposing` | 新站已收到一次注册和一次删除。恢复保留新数据库，新账号仍在，被删除的账号没有恢复。 |
| 评测进程意外退出，自动重启时仍在自检 | 恢复后保持原发布代、原数据库和学员记录，评测进程再次就绪。 |

另用空数据库单独运行了 `--recovery-only`。首次发布后注册两个账号，删除其中一个，再恢复同一发布代。保留的账号可以通过 HTTPS 提交新答案并获得正式通过，已删除账号没有重新出现。两轮测试的临时数据库卷、容器、网络和本地进程均已清理。

另外在断网容器内按工作流指定的 `/srv/praximesh/` 路径运行原始命令，使用只读的初始化样本。默认查询成功。分支或开关大小写不符、摘要含大写字符、恢复时勾选导入题库、查询时误填摘要，这五种情况都在执行控制器前被拒绝。样本文件未改变。

这些检查没有向生产节点派发任务。受信仓库的分支保护、审批和目标 runner 接单仍须[在目标环境验证](deployment/ci.md#注册与首次接单)。

<a id="deployment-status"></a>

## 部署 runner 默认命令的本地验收

2026 年 12 月 14 日，使用独立的私有目录复现了错误路径下的误报。控制器 `7f450bc` 创建了目录和锁，显示 `initialized`，实例名却为空。改用 `c8ea857` 后，同一检查返回退出码 1，没有创建文件，也没有输出状态正文。[部署主机上的查询步骤](deployment/production.md#deployment-status)

在独立的 rootless Docker 引擎上，用新控制器和 [`4c52cb2` 的经典 CPU 包](acceptance-compose-postgres.md#feedback-package)执行 `deploy_acceptance.py --recovery-only`。每次查询都与真实部署记录逐项对照，并确认查询前后文件内容一致。

| 时机 | 查询结果 |
| --- | --- |
| 尚未执行 `init` | 查询失败，原路径仍不存在 |
| 完成 `init` | 显示正确实例名和 `initialized`，当前代与发布摘要为空 |
| 发布到回环 HTTPS 地址 | 显示 `active`，当前代和发布摘要与实际部署相符 |
| 恢复当前代后 | 仍为 `active`，当前代、发布摘要和数据库保持不变 |

恢复后，既有账号的记录完整，之前删除的账号没有重新出现。保留的账号通过 HTTPS 提交了新答案，WASI 评测通过。临时进程、容器、卷和网络均已清理。

另外 35 项查询测试覆盖了读锁并发、维护冲突、文件替换、权限、损坏记录和输出字段。切换中断阶段使用构造的记录验证。这里实测的是主机上的控制器命令，GitHub 向专用部署 runner 派单仍需在目标环境验收。

## 笔记本编辑布局

2026 年 12 月 14 日，`6a6fd96` 的[浏览器检查](https://github.com/laf070810/PraxiMesh/actions/runs/49294634321/job/151670678935)在关闭评测的流程中失败。任务注释指向 `tests/browser_workspace.py` 第 173 行，窗口刚变矮时，Tab 没有移到菜单的第一个链接。本地复现了[窗口变化时菜单意外收起](acceptance-editor.md#navigation-resize)的情况。

修复后的 `d47db04` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49298006535)，包括原来失败的浏览器任务、编辑器构建、SQLite、PostgreSQL 和容器检查。[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49298006565)也已通过，覆盖发布包导入、部署、迁移失败和中断恢复。

2026 年 12 月 14 日，`cbf8618` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49275351372)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49275351395)。浏览器任务检查了关闭评测时的做题流程、CUDA 编辑器和私有成绩页。自部署主机另行测量了[不同窗口下能看见的代码行数](acceptance-editor.md#laptop)，并核对了[两种镜像存储对应的发布包](acceptance-compose-postgres.md#laptop-package)。

## 公开样例的错解反馈

2026 年 12 月 14 日，应用 `4c52cb2` 的[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49257203924)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49257204049)均通过。后者包括 HTTPS 站点、发布包导入、迁移失败和中断恢复。该工作流运行在 GitHub 的 CPU 主机上。单卡站点的硬件验收范围见[自部署包记录](acceptance-compose-postgres.md#feedback-package)。

## 单卡站点状态与 CUDA 计时

逐批查看 CUDA 成绩的 `04d37d9` 通过了[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49238393440)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49238393447)。应用检查包括编辑器构建、浏览器、SQLite、PostgreSQL 和容器。自部署主机另外核对了[四个候选包](acceptance-compose-postgres.md#batch-package)，并在经典存储的单卡站点上逐批对照浏览器和评测接口的结果。

2026 年 12 月 14 日，加入站点状态查询和单卡练习检查的 `789eac2` 通过了[五项应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/49233931714)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49233931653)。后者覆盖了部署、迁移失败后的恢复和中断重试。真实显卡的[两套站点验收](acceptance-compose-postgres.md#logs-gpu)在自部署主机上完成。

## 容器日志配置和浏览器报错位置

2026 年 12 月 14 日，选择新版发布包并修复代理构建的 `097d51f` 通过了[五项应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49222914825)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49222914924)。后者还实测了 HTTPS 做题、发布包导入、部署失败与中断恢复，完成依赖审计并上传了制品。

12 月 14 日，`d91d88e` 的[五项应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49212714954)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49212714992)均通过。后者包括导入发布包、部署、迁移失败与中断恢复、依赖审计和制品上传。自部署主机另行核对了[容器日志轮换](acceptance-compose.md#log-rotation)。

此前，`3556948` 的[浏览器任务](https://github.com/laf070810/PraxiMesh/actions/runs/49209130586/job/151384452041)在关闭评测的本地练习流程中退出，公开记录只有退出码 1。用该提交的干净副本重跑完整流程，又重复了 32 次手机窗口检查，均未复现。原始原因仍不确定。`d91d88e` 为这条流程和编辑器检查补上了[失败位置提示](deployment/ci.md)，原断言和超时不变。

## 编辑器、浏览响应和矩阵校验

2026 年 12 月 14 日核对了下面四个提交。每个提交的六个任务均通过。应用工作流检查编辑器、浏览器、容器、SQLite 和 PostgreSQL。WASI 工作流完成了隔离评测、HTTPS 做题、数据库角色与并发、发布包导入、迁移失败与中断恢复、依赖审计和制品上传。

| 提交 | 应用与内容 | 真实 WASI |
| --- | --- | --- |
| `b79ca6c`，短屏输入与本机并发浏览 | [49201446113](https://github.com/laf070810/PraxiMesh/actions/runs/49201446113) | [49201446129](https://github.com/laf070810/PraxiMesh/actions/runs/49201446129) |
| `b232c5e`，题库响应时间检查与操作说明 | [49198722670](https://github.com/laf070810/PraxiMesh/actions/runs/49198722670) | [49198722702](https://github.com/laf070810/PraxiMesh/actions/runs/49198722702) |
| `6985915`，窄屏编辑器与矩阵校验 | [49188436961](https://github.com/laf070810/PraxiMesh/actions/runs/49188436961) | [49188436976](https://github.com/laf070810/PraxiMesh/actions/runs/49188436976) |
| `8228656`，此前的启动器和文档更新 | [49186063553](https://github.com/laf070810/PraxiMesh/actions/runs/49186063553) | [49186063500](https://github.com/laf070810/PraxiMesh/actions/runs/49186063500) |

自部署主机另行验证了 `b79ca6c` 在[两种存储上的启动](acceptance-compose-postgres.md#viewport-package)，以及[单卡 CUDA 与站点升级](acceptance-compose-postgres.md#viewport-upgrade)。

## 可调编辑器和练习回顾

2026 年 12 月 14 日，`1679534` 的[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49179848476)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49179848434)均通过。前者核对了编辑器构建、浏览器、容器、SQLite 和 PostgreSQL。后者完成了真实评测、HTTPS 练习流程、发布包导入、迁移失败与中断恢复、依赖审计和制品上传。

在自部署主机上，还测量了[中英文桌面和手机布局](acceptance-editor.md#workspace)，并用同一个账号验证了[升级前后的草稿、正式成绩、单卡 CUDA 和本地辅导](acceptance-compose-postgres.md#workspace-upgrade)。

## CUDA 编辑器和私有成绩页的失败定位

2026 年 12 月 14 日，`d84b8fa` 的[浏览器任务](https://github.com/laf070810/PraxiMesh/actions/runs/49152408918/job/151202089455)在 CUDA 编辑器和私有成绩页这一步退出。该步骤把报告写到运行机的临时目录。后续上传只检查了仓库里的 `test-results/`，公开注释没有给出失败行号。

在同一提交的干净源码副本上，限制为两个 CPU 核，连续三次指定独立的外部目录运行 `--gpu-results`，全部通过。原任务的具体失败原因仍未确定。[浏览器诊断](deployment/ci.md)会在后续失败时标出可核对的源码位置，另行报告缺失或重复的结果文件。

增加诊断的提交 `28180c9` 通过了[五项应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49155680358)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49155680336)，其中浏览器任务也已通过。

## 主机重启后的备份

12 月 14 日核对了 `dea3dc6` 的两条工作流。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49128191339)的五个任务全部通过。[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49128191415)也通过了隔离评测、HTTPS、发布包导入、迁移失败与中断恢复、依赖审计和制品上传。主机上的 NFS 重新挂载、加密备份和独立恢复另见[常驻站点实测](acceptance-compose-postgres.md#host-reboot)。

## 评测暂停时保留代码

2026 年 12 月 13 日，`1376ae9` 的[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49098290729)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49098290725)均通过。两个工作流共六个任务。WASI 任务完成了隔离检查、参考解和错解、HTTPS 浏览、发布包导入、迁移失败与中断恢复、依赖审计及制品上传。三个仅在失败时标注测试位置的步骤跳过。关闭 JavaScript 后提交被拒的操作另在[独立站点验证](acceptance-editor.md#native-rejections)。

## 每日备份和历史检查

2026-12-13，`main` 的 `64f282a` 通过[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49081520117)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49081519980)。已逐项核对 SQLite、PostgreSQL、浏览器、编辑器、容器、发布包导入、迁移失败与中断恢复、依赖审计和制品上传。常驻引擎的备份与独立恢复结果见[按日检查记录](acceptance-compose-postgres.md#backup-history)。

## GPU 恢复工具与部署文档

2026-12-13，`main` 的 `cfc2db7` 通过了两项托管工作流。

- [应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49073822019)用时 20 分 46 秒，SQLite、PostgreSQL、浏览器、编辑器和容器五个任务全部通过。
- [真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/49073822017)用时 1 小时 13 分 5 秒。隔离与判题、HTTPS 浏览器流程、发布包构建与导入、迁移失败和中断恢复、依赖审计及制品上传均通过。23 个步骤成功，只跳过了测试失败时才运行的位置报告。

GPU 进程的实际退出、重新启动和恢复后的提交在[独立单卡站点](acceptance-compose-postgres.md#recover-gpu-ready)验证。

<a id="practice-records"></a>

## 练习记录与手机导航

2026-12-13，[第一次手机导航改动](https://github.com/laf070810/PraxiMesh/actions/runs/49045799339)和[修复页头跳动后](https://github.com/laf070810/PraxiMesh/actions/runs/49047050860)的 WASI 工作流都在挑战活动的 HTTPS 检查中失败。GitHub 的错误标注指向 `tests/browser_challenges.py`。在独立站点[复现并修正清理步骤](acceptance-editor.md#mobile-navigation)后，`main` 上的 `8e1f669` 首次运行通过了两条工作流。

- [应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49048149260)通过了 SQLite、PostgreSQL、浏览器、编辑器和容器五项任务。
- [真实 WASI 与部署恢复](https://github.com/laf070810/PraxiMesh/actions/runs/49048149165)通过了解释器构建、隔离与参考解检查、HTTPS 浏览器流程、发布包构建与导入、失败迁移和中断恢复、评测依赖审计。工作流保存了本次构建的 CPU 包。

两条工作流都在 GitHub 托管环境运行。自部署包和单卡实测见 [PostgreSQL Compose 验收](acceptance-compose-postgres.md)。生产环境的远程派单仍需[独立的部署 runner](deployment/ci.md)。

## 学习路径与账号导出

2026-12-13，`main` 上的 `c2e2d82`（[从成绩页继续学习](acceptance-editor.md#continuing-paths)）首次运行就通过了两条工作流。

- [应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49025174790)的 SQLite、PostgreSQL、浏览器、编辑器和容器五项任务均成功。
- [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/49025174781)完成了真实隔离测试、回环 HTTPS、打包和导入、失败迁移与中断恢复、依赖审计和制品上传。只有在测试失败时才运行的诊断步骤跳过了。

两次运行都在 GitHub 托管的临时机器上执行。远程生产发布另需[受信运维仓库与专用 runner](deployment/ci.md)。

## 题面中的前置知识

应用 `927f4f5` 的[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/49003163226)和 [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/49003163229)均已通过。前一次提交 `b3f4a87` 的[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/49002169748)和 [WASI 检查](https://github.com/laf070810/PraxiMesh/actions/runs/49002169738)均失败。英文标题的本地复现、修复和回环 HTTPS 复验见[练习与项目记录](acceptance-editor.md#exercise-prerequisites)。

## 候选包的启动时限

受信入口时限调整对应的应用源码 `d0d3254` 已通过[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/48991524013)及[WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/48991524062)。共享主机的物理显卡与容器启动测试在自部署主机单独执行，结果见[启动时限与空闲恢复](acceptance-compose-postgres.md#workload-launch)。

## Django 安全更新版

Django 安全更新版由 `40a084b` 构建。该提交的 5 项应用检查和独立 WASI 工作流均已通过，覆盖实际隔离、HTTPS、打包应用、失败迁移及中断恢复。Django 补丁前后的差异见[开发依赖审计](#开发依赖审计)。独立 Compose 的实机 CUDA 验收单独记录。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/48976432824) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/48976432669) · [自部署制品](acceptance-compose-postgres.md#django-5220-package)

前一版 `7f9fa77` 的 SQLite、PostgreSQL、容器、浏览器、编辑器和 WASI 六项作业均通过。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/48602964631) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/48602964651)

容器作业从仅部署账号可读的源码启动默认 SQLite Compose，再将冷备份恢复到新卷。原会话、草稿和成绩可读回，恢复后的账号取得了新成绩。[源码安装与冷备份恢复作业](https://github.com/laf070810/PraxiMesh/actions/runs/48602964631/job/149354119734)

工程项目筛选版 `9810d6a` 的五项应用检查和独立 WASI 作业均通过。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/48595976472) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/48595976452)

首个候选 `6f40e7d` 的 SQLite 作业报告了登录限流测试失败。本机使用两组受控时钟复验，旧测试在单一窗口内通过，跨窗口时仍要求沿用原额度。`9810d6a` 将单窗口断言固定在同一时刻，并单独检查窗口切换。[原 SQLite 作业](https://github.com/laf070810/PraxiMesh/actions/runs/48588888713/job/149302939279)

上一版 `94a40b1` 的五项应用检查和 WASI 作业均在 GitHub 完成并通过。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/48285463434) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/48285463555)

较早的依赖修正 `36b77dc` 和启动观察修正 `424bd29` 各通过六项托管作业。[依赖修正的应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/48234143974) · [依赖修正的 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/48234143943) · [启动观察的应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/48265543136) · [启动观察的 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/48265543015)

创建恢复的功能提交 `59c73c0` 在两种数据库的测试中暴露了旧夹具的两处假设。监测夹具需要先记录实际启动，未完成的本地练习还需要查询原任务容器。版本 `94a40b1` 补齐了这两项，另调整了独立验收脚本观察迟创建容器的时机。这三份文件均位于评测运行契约之外。[原应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/48281087838)

同一应用提交在自部署验收机上的 SQLite 回归通过 4,678 项，按环境跳过 220 项。PostgreSQL 使用 WASI 运行包，通过 140 项启动检查后按七组执行，通过 4,878 项，按环境跳过 20 项。两套均收集 4,898 项。

PostgreSQL 回归中跳过的 20 项随后在各自所需的环境中通过。18 项用 PostgreSQL 与固定 CPU 容器验证中断、预约保留和清理，两种资源配置各 9 项。该专项共通过 211 项，使用了与原镜像 ID 核对一致的本地基础镜像。另两项分别使用固定版本 Caddy 和 SQLite 连接。[数据库预约恢复检查](deployment/gpu.md#container-database)

维护脚本提交 `35f81ba` 在同一验收机上用一次 pytest 运行完成 PostgreSQL 与 WASI 回归，耗时 39 分 30 秒，通过 4,878 项，跳过 20 项。将整套测试时限设为 1 秒时，脚本返回 124，专用数据库容器与卷均已清理。[整套测试的时限](deployment/production.md#database-validation)

<a id="开发依赖审计"></a>
<a id="sqlparse-audit"></a>

## 依赖审计

12 月 24 日，`c325614` 的 [SQLite](https://github.com/laf070810/PraxiMesh/actions/runs/51584348353/job/159433921043) 和 [PostgreSQL](https://github.com/laf070810/PraxiMesh/actions/runs/51584348353/job/159433921045) 作业均在 `pip-audit` 步骤退出。用相同的锁文件新建开发环境，审计报告了 sqlparse 0.6.0 的 [CVE-2026-112307](https://github.com/andialbrecht/sqlparse/security/advisories/GHSA-xmww-55xg-h3vc)。评测镜像的依赖清单也包含这个版本。公告涉及 PHP 代码生成，在项目源码中未找到该用法。

只更新 sqlparse 到 0.6.1，重新导出 Web 和评测镜像的锁文件。复查覆盖 Web 的 18 个依赖、评测镜像的 19 个依赖、默认开发环境的 50 个包，以及安装评测和浏览器工具后的 54 个包。四组都未报告已知漏洞。CPU 评测策略和 GPU 执行摘要随锁文件变化，发布时需要重新构建镜像并在目标环境完成自检。

修复后的 `55c42be` 通过了 [GitHub 应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/51588298738)和[真实 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/51588298587)。应用检查涵盖 SQLite 和 PostgreSQL 两组测试与审计、编辑器构建、浏览器和容器检查。[固定发布包的复验](acceptance-compose-postgres.md#editor-package)

12 月 12 日，提交 `7ff6e1e` 的两个数据库作业均在 `pip-audit` 失败。按该提交的 `uv.lock` 重新创建开发环境，发现 Django 5.2.18 的 9 条公告。提交 `40a084b` 把 Django 更新到 5.2.20，同步生产和评测镜像清单。默认开发环境、包含评测和浏览器工具的环境均通过审计。补丁提交的应用工作流共 5 项作业，全部成功。[原应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/48974043834) · [修复后的应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/48976432824) · [发布包验收](acceptance-compose-postgres.md#django-5220-package)

12 月 9 日，提交 `0f7277e` 和 `b2f633c` 的应用工作流在 `pip-audit` 步骤返回 1。用同一份锁文件新建开发环境后，审计对 `filelock 4.2.4` 报告了 30 条公告。它由 `pip-audit` 的 CacheControl 文件缓存引入。将这个锁定项更新到 4.4.1 后，开发环境的 50 个包和包含评测、浏览器工具的 54 个包分别通过审计。两份 Docker 运行依赖的导出文件均与此前逐字节一致。新锁文件会改变评测策略摘要，采用它的发布包需要重新生成启动回执。[应用检查 0f7277e](https://github.com/laf070810/PraxiMesh/actions/runs/48228582315) · [应用检查 b2f633c](https://github.com/laf070810/PraxiMesh/actions/runs/48231731002) · [filelock 4.4.1](https://pypi.org/project/filelock/4.4.1/)

## 已关闭的验收缺口

独立 Compose 队列超时修复 `672f80a` 的两项主分支工作流均在首次运行通过。12 月 9 日复核了全部六项作业的终态，涵盖 SQLite、PostgreSQL、编辑器、浏览器、容器和 WASI。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/47181653768) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/47181653733)

证书重载提交 `14a48f2` 的 SQLite、PostgreSQL、浏览器、编辑器、容器与 WASI 六项作业均在首次运行成功。WASI 作业实际完成了失败迁移、中断恢复及 CPU 发布包上传。12 月 4 日复核时，运行页面列出的 `immutable-release` 到期时间为 2026-12-10 17:53 UTC。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/47156793529) · [WASI 验收及制品](https://github.com/laf070810/PraxiMesh/actions/runs/47156793632)

containerd 直接构建提交 `ce00d6a` 的五项应用作业与独立 WASI 作业均在首次运行通过。两种 Docker 存储的实际构建及自部署接收端另有[现场记录](acceptance-compose-postgres.md#native-source-build)。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46803024308) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46803024310)

CUDA 源码字节准入提交 `e8c1ee3` 的五项应用作业和 WASI 作业均在首次运行成功。应用作业覆盖两种数据库、浏览器、编辑器与容器，WASI 作业覆盖实际隔离、发布包、失败迁移和中断恢复。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46760033916) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46760034008)

编辑器换行修复及组织投稿题的浏览器验收随 `b72f465` 推送。SQLite、PostgreSQL、编辑器、浏览器和容器五项作业，以及独立的 WASI 作业均在首次运行成功。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46726289479) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46726289415)

领域学习记录修复版 `e743a95` 的两个 push 工作流均已成功。应用工作流的 SQLite、PostgreSQL、浏览器、编辑器和容器五项作业全部通过。WASI 作业完成隔离评测、发布包导入、迁移失败和中断恢复检查。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46685216942) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46685216766)

提交 `2f2c9b0` 的应用与 CPU/WASI 托管验收已完成，发布包导入步骤也已实际成功。旧提交 `d2c6560` 的[失败工作流](https://github.com/laf070810/PraxiMesh/actions/runs/41002028143)保留为历史记录。没有取得其完整日志，仍不能认定它与 [G61](acceptance-g61.md) 的本地浏览器问题同因。

## 制品与部署范围

CUDA 矩阵优化实验的发布源码 `f663a89` 已完成五项应用 job 和完整 WASI 工作流，均为主分支首次 push 运行。GPU 实测来自独立单卡站点。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46276016763) · [WASI、发布与恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46276016760) · [本机制品](acceptance-compose-postgres.md#cuda-optimization-package)

2026-11-30，两项运行也已在异地恢复提交 `0d1bc32` 和 GPU 异常清理提交 `e04ea44` 通过。异地恢复的记录见[应用与内容](https://github.com/laf070810/PraxiMesh/actions/runs/46280623685) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46280623632)。异常清理的记录见[应用与内容](https://github.com/laf070810/PraxiMesh/actions/runs/46284087646) · [WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46284087728)。

支持 containerd 发布包的提交 `99f0989` 通过了[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46279047067)与[WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46279047043)。单命令启动器的提交 `7ff3345` 也通过了这两项托管工作流。[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46286260950) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46286261060)

可信控制器等待原进程退出的修复 `8225ea6`，以及本地 AI 构建代理和宿主端口的修复 `a68a7ab`，均通过五项应用 job 和完整 WASI job。[进程等待的应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46290400001) · [进程等待的 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/46290400023) · [启动器的应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46292025595) · [启动器的 WASI 验收](https://github.com/laf070810/PraxiMesh/actions/runs/46292025586)

支持做题页重查评测状态的提交 `757dd04` 已通过两项主分支托管工作流。实际单卡启动与草稿保留另有原站点上的浏览器记录。[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46296214743) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46296214760) · [CUDA 草稿验收](acceptance-editor.md#readiness)

2026-12-01 核对了从历史提交重开编辑器的提交 `5330085`。五项应用检查和 WASI 工作流均已成功结束。从结果页打开原代码、返回较新草稿的浏览器验证另见编辑器验收。[五项应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46307010905) · [WASI、发布和恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46307010888) · [原代码与草稿](acceptance-editor.md#submission-source)

历史成绩比较的浏览器检查在 `6a9dd8f` 恢复了对旧站点的兼容。该提交在主分支首次运行的五项应用 job 和 WASI job 均成功。[应用、编辑器和容器检查](https://github.com/laf070810/PraxiMesh/actions/runs/46639100795) · [WASI、发布和恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46639100760)

编辑器发布源码 `a5fd667` 的两项推送工作流也均在首次运行成功。应用工作流完成 SQLite、PostgreSQL、浏览器、编辑器和容器五项检查，WASI 工作流完成发布和恢复验收。[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46642942266) · [WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46642941861)

`f535dc4` 将 CUDA 编辑器和私有成绩页加入托管浏览器 job。新增步骤在 GitHub 上用 39 秒通过，覆盖合成成绩的编辑器、历史代码、跨账号访问和仓库外报告目录。该次推送的五项应用 job 均成功。[浏览器 job 第 9 步](https://github.com/laf070810/PraxiMesh/actions/runs/46658116304/job/142679985797#step:9:1) · [应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46658116304)

同日通过 GitHub API 核对，本公开仓库的 `deploy.yml` 和 `sandbox.yml` 均有 0 次手工派单记录。runner 库存接口对匿名查询返回 401，无法据此确定注册数量。部署目标仍需在其受信运维仓库实际接收并完成发布操作。[部署 runner 接入](deployment/ci.md)

完整双语目录的提交 `ff970a1` 已通过[应用及内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46261085471)和[WASI 实测](https://github.com/laf070810/PraxiMesh/actions/runs/46261085503)。该次自部署包固定在 `dfde1c5`，其 GitHub 记录分别见[应用及内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46265403415)和[WASI、发布与中断恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46265403445)。设备选择、两题 CUDA 提交和在独立 Docker 中恢复 GPU 成绩的实测见[该次自部署制品](acceptance-compose-postgres.md#complete-catalog-package)。

固定版本题面提交 `3ec38fb` 与评测监控提交 `1333890` 的应用及内容检查已通过。后者的包内验收会用 Web 角色的只读数据库会话核对排空、恢复和删除账号后的队列指标。本机同提交的冻结包已实际完成旧 F 升级和 PostgreSQL Compose 安装。可按提交分别查看[题面应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46249691091)、[题面 WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/46249691078)、[评测监控应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46251625245)、[评测监控 WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/46251625216)和[本机制品验收](acceptance-compose-postgres.md#worker-observation-package)。

2026-11-29，NumPy Attention 自部署交付的主分支提交 `9efa7b7001c354dc21abe4256a4e98ffe3006de4` 已通过[应用与内容检查](https://github.com/laf070810/PraxiMesh/actions/runs/46230959468)及[WASI、发布与恢复验收](https://github.com/laf070810/PraxiMesh/actions/runs/46230959478)。后者完成 HTTPS 浏览器流程、冻结 CPU 包构建与导入、迁移失败和中断恢复。本机四镜像 GPU 与旧 F 升级的制品身份见[自部署验收](acceptance-compose-postgres.md#attention-selfhost-package)。

中英检索提交 `f16d707` 的[五项应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46236850903)均通过。[同提交的 WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/46236850898)通过隔离与评测回归，随后在 HTTPS 的 NumPy 浏览器脚本失败。该次注释只定位到测试模块。本机用相同提交重放完整 HTTPS 流程成功，包含公开 Run、数值错解、正式通过和本地公开测试。首次托管失败的具体断言仍未确认。`16b2543` 补充了受版本校验的子进程失败行定位，[托管复测](https://github.com/laf070810/PraxiMesh/actions/runs/46240175527)已通过该 HTTPS 步骤。

`immutable-release` 按工作流配置保留七天。2026-11-11 查询时，它已不在该次运行的制品列表中。`real-wasi-acceptance` 报告仍列出。历史成功记录不能替代实际部署所需的完整发布包和独立确认的 manifest 摘要。需要部署时，应准备仍可取得且完成验证的制品，按[发布指南](deployment/releases.md)操作。

这些工作流运行在一次性 GitHub 托管节点。独占 GPU 和从题目反馈版（F）升级已在独立站点完成实测。专用部署 runner 的访问限制、目标站点发布、恢复与长期运维仍需要目标环境。[需求追踪](requirements.md)。

<a id="proxy-keepalive"></a>

## 为什么连续读题正常，停一下再提交却可能遇到 502

2026 年 12 月 24 日，给[容量检查](#local-capacity)加上逐份核对成绩页计时的步骤后，第二轮运行在十二人组中断。Caddy 约 4 毫秒后对一份 POST 返回了 502，错误类别为 `connection reset by peer`。同一批次在 Gunicorn 只有 11 条返回 202 的提交记录。保留这次失败，没有重发请求。

另在本机启动 Caddy 2.11.7 和 Gunicorn 23.0.0，用一个只回报连接端口的临时应用替代 Django。12 个客户端各自保留到 Caddy 的 TLS 连接。先一起发 GET，等一段时间，再一起发 POST。每组做 18 轮，间隔从 0.05 秒到 2.10 秒，大部分靠近 Gunicorn 的 2 秒空闲期限。根据每轮两批请求的上游端口交集统计复用数。

| Gunicorn 连接设置 | POST 成功 | POST 返回 502 | 复用的上游连接 | 保留的客户端 TLS 连接 |
| --- | ---: | ---: | ---: | ---: |
| 原配置 | 135 | 81 | 107 | 216 |
| 实验参数 `--keep-alive 0` | 216 | 0 | 0 | 216 |
| 去掉实验参数，加载新版配置并设置 `TRUST_TLS_PROXY=1` | 216 | 0 | 0 | 216 |

原配置下，第一批出现故障的请求间隔为 1.94 秒。81 次失败中，44 次记录为连接重置，另外 37 次在写入时连接已关闭或管道断开。测试集中在连接即将关闭的时刻，这个比例不能推算成平日的提交失败率。[设计取舍](adr/144-proxy-upstream-connections.md) · [遇到 502 时先查什么](deployment/operations.md#post-reset)

### 新配置下的完整复验

在包含 `f860443` 成绩页的应用中启用新连接设置，重新运行 [`--capacity`](deployment/validation.md#capacity)。实际 Gunicorn 在响应后关闭了内部连接，客户端沿用同一条 TLS 连接读到健康状态和题库。临时站点用受限 PostgreSQL 角色通过了 140 项 WASI 启动检查。代理日志中没有 502。

| 并发浏览 | 同时提交 | 空闲时网页 p95 | 评测期间网页 p95 | 最长排队 | 查到最后一份成绩 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 人 | 6 人 | 334 毫秒 | 281 毫秒 | 20.998 秒 | 24.625 秒 |
| 16 人 | 12 人 | 571 毫秒 | 564 毫秒 | 45.176 秒 | 48.802 秒 |

18 份正式提交全部通过。每份[个人成绩页](acceptance-editor.md#submission-timing)都按任务编号与数据库的时间戳核对，排队、处理和合计值一致。960 次公开访问和 108 次私人学习记录访问通过。最后停止评测进程，确认新提交收到预期的 503，没有新增任务，仍可读题、查成绩和保存草稿。以下是第一次成功运行的记录，两次的主机负载不同。

<a id="local-capacity"></a>

## 同时交卷的人数翻倍，要多等多久

2026 年 12 月 24 日，用 `498b117` 的应用和 `cd5a281` 的[两组容量检查](deployment/validation.md#capacity)在本机搭建临时 HTTPS 站点。Caddy 使用临时证书和 TLS 1.3，Gunicorn 有两个进程，每进程两个线程。PostgreSQL 17 限制为 512 MiB。一个 WASI 评测进程通过了 140 项启动检查。

同一站点先后接收了两组正式提交，各账号提交相同的「只累加正数」答案。18 份程序都通过了 6 个用例，草稿与代码一致，每笔预约都已结算。

| 同时交卷 | 排队中位数 | 最长排队 | 领取到完成的中位数 | 查到最后一份成绩 |
| --- | ---: | ---: | ---: | ---: |
| 6 人 | 9.661 秒 | 22.492 秒 | 3.300 秒 | 26.432 秒 |
| 12 人 | 22.896 秒 | 48.653 秒 | 3.278 秒 | 53.048 秒 |

这次多等的时间主要花在排队上。两组各只跑了一批，且都用同一道题。不同机器、长时间连续交卷或换成 NumPy 题时，需要重新测量。

| 并发浏览 | 每轮访问 | 空闲时 p95 | 评测期间 p95 | 浏览前后尚未完成的任务 |
| --- | ---: | ---: | ---: | ---: |
| 8 人 | 160 次 | 324 毫秒 | 328 毫秒 | 6 → 6 |
| 16 人 | 320 次 | 603 毫秒 | 661 毫秒 | 12 → 10 |

四轮访问共 960 次，覆盖首页、题库、学习路径和工程项目筛选。评测期间两组每秒都完成了约 39 次访问。再用这 18 个账号打开中英文学习记录，108 次请求均返回了本人页面，跨账号查成绩返回 404。停掉临时评测进程并等待心跳过期后，新提交返回 503，任务总数仍是 18，读题、查看学习记录和保存草稿正常。验收结束后已清理临时服务、数据库和证书。

<a id="project-filter-https"></a>

## 工程项目筛选的 HTTPS 浏览性能

2026-12-11，应用 `6f40e7d` 在本机的独立 PostgreSQL 和回环 HTTPS 站点完成两轮浏览测试。Web 使用两个进程，每进程两个线程，评测由一个 WASI worker 执行。每轮由 8 个客户端访问首页、题库、学习路径和工程项目筛选页，各 40 次。每次筛选传感器项目和“Python 完整程序”，均准确返回唯一的最终报告题。

| 负载 | 成功请求 | 全部页面 p95 | 项目筛选页 p95 |
| --- | ---: | ---: | ---: |
| 评测空闲 | 160/160 | 239 毫秒 | 275 毫秒 |
| 6 个账号同时提交 | 160/160 | 233 毫秒 | 243 毫秒 |

6 份正式提交均通过了全部 6 个用例，从入队到完成最长 23.28 秒。实际浏览器还在中英文和 320、1440 像素两种宽度下核对了 4 道阶段题及其项目链接。复验使用锁定的数值 WASI 运行包和 `scripts/production_acceptance.py`。[部署验收入口](deployment/production.md) · [项目筛选说明](challenges.md#按实际环境选题)

应用 `9810d6a` 在另一套独立 HTTPS 临时站点重放了同样的两轮负载。320 次请求全部成功，工程项目筛选页在空闲、同时评测时的 p95 分别为 256 和 280 毫秒。

## 默认 CUDA 目录与 HTTPS 浏览性能

`185b86b` 的[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46186263504)通过，[WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/46186263509)暴露了三个 PostgreSQL 初始化测试仍按 26 道题断言。改为比较原 CPU 题及两道 CUDA 题的版本摘要后，17 项实际 PostgreSQL 初始化及恢复用例通过。

`7a12f93` 的[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46189779227)通过，[WASI 工作流](https://github.com/laf070810/PraxiMesh/actions/runs/46189779242)完成真实评测测试，随后在 HTTPS、浏览器及容量步骤失败。`fa6f7ca` 的[同一步骤](https://github.com/laf070810/PraxiMesh/actions/runs/46191998548)也失败。公开注释只给出退出码。提交 `7ccce21` 为后续运行增加了经提交源码核对的检查位置。

在本机从干净的 `7a12f93` 重放原 HTTPS 步骤，浏览器流程已完成，随后八客户端的 120 次空闲浏览全部返回成功，但 p95 为 1.2603 秒，触发原有的 1 秒门槛。单请求剖析显示题库和学习路径都会为题卡调用 12 次 CUDA 参考值计算。提交 `d95a8bc` 让卡片只读取公开展示字段，保留详情、执行包和正式评测的校验。使用同一临时数据库，中文题库单请求中位数从 271 毫秒降至 24 毫秒，中文学习路径从 265 毫秒降至 20 毫秒。中英文六种页面的渲染字节数分别一致。故障现场和剖析结果在 `test-results/compose-resume-2026-11-29/production-replay-7a12f93/` 和 `discovery-profile/`。

修复版本重放同一 HTTPS 步骤用时 388.219 秒，全部通过。八客户端空闲浏览与评测期间浏览各 120 次，均为零错误，p95 分别为 0.1768 秒、0.1637 秒。六账号并发提交均获 accepted，停止 worker 后新提交返回 503，阅读与草稿保留。涉及题卡、译文、Web 及 CUDA 内容的 133 项回归通过。源码报告在 `test-results/compose-resume-2026-11-29/production-replay-d95a8bc/`。

`7ccce21` 的[托管 HTTPS 步骤](https://github.com/laf070810/PraxiMesh/actions/runs/46194993200)首次通过新注释定位到 `Client.submit` 解码响应的第 230 行。该次公开记录未提供响应状态或内容类型。本机确实复现了浏览延迟超标。这一云端记录另外表明提交收到无法解析为 JSON 的响应。

2026-11-29 核对了自部署制品的源提交 `d95a8bc491da774058731926c1d073565689e85f`。它的五项应用 job 和完整 WASI job 在 GitHub 托管节点均通过，包括 HTTPS 并发提交、冻结包导入、迁移失败及中断恢复。两项均为首次运行。[应用检查](https://github.com/laf070810/PraxiMesh/actions/runs/46196211341)、[实际 WASI 与发布恢复](https://github.com/laf070810/PraxiMesh/actions/runs/46196211318)。

<a id="later-runs"></a>

## 后续提交与故障定位

2026-11-11 至 13 日核对后续 push。以下结果独立于 `2f2c9b0` 的成功记录。

| 提交 | 应用工作流 | WASI 工作流 |
| --- | --- | --- |
| `853b526` | [43031396429](https://github.com/laf070810/PraxiMesh/actions/runs/43031396429)：SQLite 测试失败，PostgreSQL 被取消。编辑器、浏览器、容器通过 | [43031396286](https://github.com/laf070810/PraxiMesh/actions/runs/43031396286)：成功 |
| `fc59265` | [43043838329](https://github.com/laf070810/PraxiMesh/actions/runs/43043838329)：SQLite 测试和 Chromium 安装失败，PostgreSQL 被取消，最后一次可用查询时容器 job 尚在运行 | [43043837878](https://github.com/laf070810/PraxiMesh/actions/runs/43043837878)：Chromium 安装失败 |
| `10242e5` | [43058131760](https://github.com/laf070810/PraxiMesh/actions/runs/43058131760)：SQLite、PostgreSQL、编辑器、容器通过。浏览器系统依赖安装失败 | [43058132599](https://github.com/laf070810/PraxiMesh/actions/runs/43058132599)：系统依赖安装失败 |
| `369a881` | [43058725539](https://github.com/laf070810/PraxiMesh/actions/runs/43058725539)：SQLite、PostgreSQL、编辑器、容器通过。浏览器系统依赖安装失败 | [43058725571](https://github.com/laf070810/PraxiMesh/actions/runs/43058725571)：系统依赖安装失败 |
| `f89a480` | [43063191247](https://github.com/laf070810/PraxiMesh/actions/runs/43063191247)：PostgreSQL、编辑器、浏览器、容器通过。SQLite 的一个测试函数失败，已取得位置注释 | [43063191233](https://github.com/laf070810/PraxiMesh/actions/runs/43063191233)：成功，包含真实评测、HTTPS、发布包和迁移失败/中断恢复 |
| `a5d96c7` | [43071071772](https://github.com/laf070810/PraxiMesh/actions/runs/43071071772)：两种数据库、编辑器、浏览器和容器全部通过 | [43071071748](https://github.com/laf070810/PraxiMesh/actions/runs/43071071748)：成功，包含真实评测、HTTPS、发布包和迁移失败/中断恢复 |
| `3cdfff2` | [43076789097](https://github.com/laf070810/PraxiMesh/actions/runs/43076789097)：全部通过。此提交只更新文档 | [43076788801](https://github.com/laf070810/PraxiMesh/actions/runs/43076788801)：成功。本地同源冻结包也已通过独立验收 |
| `95b24e4` | [43084734133](https://github.com/laf070810/PraxiMesh/actions/runs/43084734133)：两种数据库、编辑器、浏览器和容器全部通过 | [43084734130](https://github.com/laf070810/PraxiMesh/actions/runs/43084734130)：成功 |
| `fa58c7a` | [43261015099](https://github.com/laf070810/PraxiMesh/actions/runs/43261015099)：两种数据库、编辑器、浏览器和容器全部通过 | [43261015054](https://github.com/laf070810/PraxiMesh/actions/runs/43261015054)：成功，包含真实评测、HTTPS、发布包及迁移失败/中断恢复 |
| `0b9a69c` | [43264181883](https://github.com/laf070810/PraxiMesh/actions/runs/43264181883)：全部通过。本地两种格式发布包的源提交 | [43264181559](https://github.com/laf070810/PraxiMesh/actions/runs/43264181559)：成功，包含完整 WASI 与发布恢复流程 |

早期失败注释只有退出码。日志接口返回 403，后续匿名 API 查询也遇到限流。没有取得完整失败文本，不能确认早期 SQLite 或安装失败的原因。Node 弃用警告不作为失败原因。

从 `git archive 853b526` 创建独立源码和环境，使用冻结依赖、Python 3.11.15 与 uv 0.11.8，本地 SQLite 全套为 **4023 passed / 195 skipped**，未复现远端错误。临时环境已经删除。宿主与 GitHub Ubuntu runner 不同，跳过项也未计作通过。相关记录为 `sqlite-reproduction.json`、`sqlite-reproduction.xml`。主服务虚拟环境没有同步依赖。

提交 `10242e5` 增加只公布固定提交测试位置的失败摘要，保留原失败。两种数据库取消联动，并拆分系统依赖安装与浏览器下载。诊断模块的十七项检查通过，覆盖真实 Git 对象、替换对象和私有参数边界。工作流 YAML、内嵌命令及失败条件通过校验。对应远端结果已列在上表。当前 CPU 包的本地实际评测、浏览器等待调整及范围另见[升级准备](acceptance-upgrade-preparation.md)。

11 月 12 日进一步核对确认，两个后续提交的两种数据库均已通过。这不能还原此前 SQLite 失败的具体原因。安装失败发生在 `install-deps chromium`，尚未执行浏览器下载、截图或 WASI 验收。锁定 Playwright 的该入口依次调用 `apt-get update` 与安装，公开注释仍只有退出码，尚不能确定具体 APT 错误。

本次增加内存中的安装错误分类，保留原命令、job 输出和退出状态。原始日志制品方案因可能外发内部地址等元数据被自动审批拒绝，已改为不生成日志文件、只输出固定类别。十一项新检查与原十七项诊断检查共 **28 passed**，包括实际固定子进程的正常/非零/信号退出、无新增文件及诊断容量边界。没有在开发主机运行 APT。这些结果不证明远端安装故障已经解决。分类规则和运行方式见 [CI 指南](deployment/ci.md)。

<a id="fractional-clock"></a>

## SQLite 失败位置与分数时钟复现

`f89a480` 的安装步骤和浏览器完整检查已通过，安装调用及版本没有改变，不能据此确定此前 APT 失败的原因。其 SQLite job 的真实注释定位到 `tests/test_container_practice.py::test_late_startup_change_prevents_sending_learner_source`。参数值和异常正文没有公开。

在原本地环境直接重放该函数，五种状态变化均通过。将冻结时钟固定为 `934.0000000000003` 后，五种变化均在初始恢复的夹具预算断言处失败：构造的期限为 `1114.0000000000005`，相减得到 `180.0000000000001`，误判超过 180 秒。这发生在预期的启动后身份/取消检查之前。

仅修正夹具后，相关三个模块为 99 passed / 5 failed，分数时钟继续在生产适配器的维护预算判断处被拒绝。进一步独立验证同类故障预算和完整启动总预算。完整启动使用 `3872.0000000000027` 构造 4320 秒期限时，相减得到 `4320.000000000001`，也会被误拒绝。

三个生产入口及对应夹具改为比较原绝对期限与 `now + 原预算`，保持原 90/180/4320 秒常量、严格最小预算、类型及有限值检查，不加容差或刷新期限。回归覆盖取消、环境、私有标记、操作记录和期限变化，并断言完整启动确实已走到最后阶段、源码仍未发送。紧邻上界的下一个浮点值继续被拒绝。独立启动夹具也补齐了真实任务构造器已有的清理状态字段，避免模型异常掩盖原失败。

三个文件已在执行源码契约中，故障模块也在运行时源码契约中。本次会改变环境/镜像摘要，需要匹配制品重新验收。当前没有取得远端异常正文，因此本地确定性复现不能证明所有历史 SQLite 失败都同因。预算决定见 [RFC-021](rfcs/021-gpu-container-supervision.md#监督契约)及 [ADR-055](adr/055-container-controller-faults.md)。

修复已提交并推送为 `a5d96c740355e20933f979626f5aef934c11cf53`。六个相关模块 **225 passed / 0 skipped**，包括新增数值边界、全部启动后变化、独立恢复拒绝、真实私有文件/锁和进程中断。结果为 `deadline-components-final.xml`。源码契约已按实际文件摘要核对。

该提交随后完成以下本地实际检查，按资源预算串行运行：

- 自有 PostgreSQL 的启动、凭证、就绪竞争、准入与预约恢复：**128 passed / 0 skipped**。
- 重建匹配运行时的五组 CPU/gVisor 故障、准备/恢复失败和新正确调用：**全部通过，十五个原容器实例完成清理**。独立超时仍在主动清理前观察退出。
- 当前 worker 镜像、Compose 与 PostgreSQL 只读预检：**十项通过，十一个自有容器及相关网络、卷、临时存储清理完成**。没有查询、映射或执行 GPU。
- 原 Web、CPU worker 和 tutor 的容器 ID、镜像、启动时间均未变，健康状态正常。

这些检查的汇总在 `test-results/deadline-bounds-2026-11-12/`，包括 `postgres-summary.json`、`lifecycle-process.json`、`worker-confirmation.json` 和 `final-resource-audit.json`。原始实际报告分别为 `test-results/px-container-lifecycle-cb2a8e188ab8/result.json` 与 `test-results/px-container-worker-e1b55b4536db/result.json`。测试镜像标签已经清理，不作为现成部署制品交付。正式使用须按新源码构建匹配镜像并完成真实硬件启动。

`a5d96c7` 的应用五项 job 与完整 WASI 工作流均已通过。WASI 于 2026-11-11 18:35 UTC 成功结束，23 个步骤成功，失败位置摘要按条件跳过。工作流内的测试跳过项仍未计入通过数。最终步骤复核在 `final-wasi-verification.json`。此前安装失败和旧 SQLite 失败的完整异常仍未取得，本次成功不将历史原因全部归结为同一问题。随后从仅更新文档的 `3cdfff2` 构建并实测了[包含预算修复的 CPU 目标包](acceptance-upgrade-preparation.md#budget-target)，供题目反馈版（F）整站升级获许可后使用。

原始证据包括 `f89a480-sqlite-annotations.json`、`late-startup-original.xml`、`late-startup-fractional-before.xml`、`late-startup-regression-before.xml`、`late-startup-components-after.xml`、`production-deadline-boundaries-before.xml`、`startup-total-boundary-before.xml` 和 `deadline-source-contracts.json`，均位于下述忽略目录。这些检查使用真实临时文件/锁与明确的设备模型，没有访问 GPU。

## 原始证据

首次推送和运行期间的公开 API、运行页面、job 页面及最终步骤记录保存在忽略目录 `test-results/github-main-2f2c9b0/`。后续复核与诊断在 `test-results/hosted-ci-2026-11-11/`，包含工作流、job、制品列表、本地复现和查询摘要。对 `2f2c9b0` 的复核没有重跑其工作流或部署站点。

2026-11-13 复核 `3cdfff2` 与 `95b24e4` 的两项工作流均为成功终态。后者五个应用 job 与一个完整 WASI job 的公开状态保存在 `test-results/current-tool-images-2026-11-13/hosted-ci.json`。随后发现的镜像暂存权限问题及其独立验证见[镜像权限记录](acceptance-image-staging.md)。上述 CI 结果仍只对应各自提交。

`fa58c7a` 的初次 API 记录和随后公开 Actions 页面复核保存在同目录的 `implementation-ci-first.json` 与 `implementation-ci-final-observation.json`。中途匿名 API 返回限流 403，因此改读公开页面并按完整提交链接匹配。这些早期观察保留原状态。

2026-11-13 继续核对：`fa58c7a` 与发布包源提交 `0b9a69c` 的五项应用 job 均成功，完整 WASI job 分别于 11 月 12 日 17:40、17:46 UTC 成功结束。每个 WASI job 有 23 个成功步骤，失败位置摘要按条件跳过。真实隔离、HTTPS、发布包、迁移失败/中断恢复、依赖审计和制品留存均逐项确认成功，测试中的跳过项仍未计入通过数。

确切 job/提交和阶段结果保存在 `test-results/hosted-main-a6d2435-2026-11-13/` 的 `application-success.json`、`implementation-wasi-completed.json`、`release-source-wasi-completed.json` 和 `release-source-summary.json`。本地[同源 CPU/四镜像包](acceptance-current-releases.md)另有独立制品身份与实际应用结果。这些托管成功记录不替代旧 F 跨版本升级、目标站点或 GPU 硬件验收。
