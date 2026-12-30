# 重放生产设置的 HTTPS 验收

这套测试会在本机临时搭建 HTTPS 站点，结束时清理自己的服务和数据。要安装长期运行的站点，请看[生产部署手册](production.md)。其他部署方式见[方案对照](README.md)。

在 Linux x86_64 上，Caddy 将请求转发给 Gunicorn（2 个进程，每个进程 2 个线程）。应用使用 PostgreSQL，另有 1 个 WASI 评测进程。全部端口只监听回环地址，数据库和账号均为合成测试数据。它不修改系统证书、共享 Docker daemon 或任何已有服务。设计依据见 [RFC-003](../rfcs/003-production-acceptance.md)。

## 准备与运行

需要 Docker、OpenSSL、Python 3.11、uv，以及 Chromium 所需系统库。Docker 只运行可信 PostgreSQL，不运行学习者代码。先按 [WASI 指南](wasi.md)在当前机器构建制品，并配置该次可信构建产生的 `JUDGE_BACKEND=wasi`、`JUDGE_WASI_BUNDLE` 和 `JUDGE_WASI_SHA256`。

```sh
uv sync --frozen --group judge --group browser
.venv/bin/playwright install chromium
.venv/bin/python -m tests.browser_runtime
.venv/bin/python scripts/fetch_caddy.py --output var/tools/caddy-2.11.7
.venv/bin/python scripts/production_acceptance.py --caddy var/tools/caddy-2.11.7
```

下载器只获取固定摘要的官方 Caddy 2.11.7，并保留其 LICENSE。目标已存在时拒绝覆盖。已下载的可信版本可直接重用。Docker 按固定 digest 获取 PostgreSQL 17。需要离线运行时先准备这些工具、浏览器、数据库镜像和 WASI 制品。使用 rootless Docker 时，由调用环境设置已有 daemon 的 `DOCKER_HOST`，脚本不会修改 daemon 或登录配置。

如果浏览器安装时设置过 `PLAYWRIGHT_BROWSERS_PATH`，验收进程也必须继承同一路径，否则 Playwright 会去默认缓存查找，可能在应用启动后才报浏览器不存在。上面的预检实际生成一张 640×480 的 PNG，再关闭 Chromium。仅能启动浏览器不代表截图可以完成。不要为此同步正在运行的服务环境。

在 GitHub Actions 的检查摘要中，`Chromium rendering preflight` 标注会指向本次提交中实际失败的调用。可据此区分浏览器启动、截图和 PNG 尺寸检查，再查看对应步骤的日志。

所有无头验收浏览器共用 `tests/browser_runtime.py`，仅在浏览器子进程中移除 `DISPLAY`、`WAYLAND_DISPLAY` 和 `DBUS_SESSION_BUS_ADDRESS`，不修改调用者的桌面会话或系统服务。若字体已加载但截图仍超时，先重放这个最小预检，再检查原日志，不跳过截图或提高正常验收期限。[G61](../acceptance-g61.md)记录了当前桌面环境导致空白 HTML 也无法绘制的复现及修复。原缓存和锁定依赖均未更换。

## 验收内容

- 数据库所有者负责迁移、收集静态资源、导入内容和管理测试数据。Web 与 worker 分别使用受限角色。检查 Web 不可创建表、worker 不可读取账号表。
- 本机的浏览器都从同一地址访问。基础练习结束后，脚本在临时数据库中清空限流计数，再用新账号开始社区测试。各专项测试也分别计数。单个流程内的注册、导出、删除始终受正常限流约束。独立的限流检查连续发送 65 次请求，期间保留全部计数。
- `PRAXIMESH_MODE=production`、真实 `check --deploy --fail-level WARNING`、关闭 DEBUG。独立临时静态目录。
- 临时私有 CA 签名的 HTTPS：Python 客户端验证证书链和主机名，拒绝错误 CA/主机名。HTTP 重定向、HSTS、CSP、请求体上限、404 页面和 Host 检查。
- 实际代理覆盖伪造的协议/IP 头。来自非信任连接地址的 HTTPS 头不能绕过后端重定向。Gunicorn 不从其他代理头独立推断 HTTPS。
- 检查两段连接。直连临时 Gunicorn 并请求保持连接时，它仍在响应后关闭连接。再通过同一条 TLS 连接连续访问 Caddy 的健康检查和题库，两次都要成功。报告中的 `tls.upstream_connection_closed` 和 `tls.client_tls_connection_reused` 应同时为真。
- 评测进程先完成当前运行库的 WASI 自检。随后用浏览器经 HTTPS 注册、保存私有草稿、运行公开样例、提交错解和正确解，再核对学习路径、逐题记录、手机布局和账号删除。会话和 CSRF cookie 均须设置 Secure。
- 8 个并发客户端在空闲时和评测期间各发出 160 次请求，访问首页、题库、学习路径和工程项目筛选结果。另用 6 个账号同时提交正确函数，分别统计排队、执行和总等待时间。
- 6 个账号各自登录后，用中文和英文打开学习统计、编程领域和函数知识点的记录，共 36 次请求。检查结果链接是否指向本人的提交、页面中是否混入其他账号的提交编号、响应是否禁止缓存。各页耗时见报告的 `judge_burst.practice_records`。
- 停止临时评测进程，等心跳失效后重新打开题库。「只累加正数」应从「已就绪」转到「暂不可用」，结果与题目页一致。核对报告中的 `worker_outage.practice_filter_followed_heartbeat_expiry`。
- 这时发起新提交应返回 503，队列没有新增任务。学员仍能浏览题库、保存草稿和查看已通过的练习记录。另检查伪造的 X-Real-IP 是否会影响账号限流。

浏览器只对本次临时服务器公钥的 SPKI 设置证书例外，脚本限制为 HTTPS 回环 URL。不全局忽略证书错误，不安装系统 CA。证书链与主机名由独立的 Python HTTPS 检查验证。错误 CA 必须产生证书验证错误，未知 SNI 也可在 Caddy 选择证书前直接拒绝握手，摘要分别记录异常类型。数据库 TLS 在这个临时回环测试中关闭。生产远程数据库仍须使用 `verify-full` 并另行验收。

<a id="capacity"></a>

## 学员同时交作业时，瓶颈在哪里

按上面的步骤备好 WASI、Caddy 和浏览器。要比较不同人数的等待时间，运行下面的命令。它包含前面的完整验收，只需要执行一次。

```sh
.venv/bin/python scripts/production_acceptance.py --caddy var/tools/caddy-2.11.7 --capacity
```

脚本只向自己创建的临时 HTTPS 站点发送请求。两组共用同一套进程，使用不同的测试账号。每个账号都从做题页取得当前版本和草稿标记，提交同一份「只累加正数」的正确答案。浏览和查询成绩同时进行。最后核对每个账号保存的代码、正式成绩、额度和中英文学习记录。

| 负载 | 并发浏览 | 空闲时访问 | 评测期间访问 | 同时提交 | 成绩查询时限 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 默认组 | 8 | 160 次 | 160 次 | 6 人 | 60 秒 |
| 追加组 | 16 | 320 次 | 320 次 | 12 人 | 120 秒 |

打开 `test-results/production-acceptance.json`。默认组在顶层，追加组在 `capacity` 下。两组用同一套字段。

- **打开题库变慢**。对照 `browse_idle` 和 `browse_during_judge` 里的 `latency_seconds.p95`。每组都有四分之一的访问带工程项目筛选，可以单看 `project_filter`。如果没有评测时也慢，先查 Web 和数据库。
- **提交后很久才出成绩**。打开 `judge_burst`。如果 `execution_seconds` 相近、`queue_seconds` 增长，主要是等待评测进程空闲。前者从进程领取任务算起，后者从任务入队算到领取。`total_seconds` 逐份计算入队到完成的耗时，再统计分位数。
- **成绩页上的时间是否准确**。`private_timings_verified` 是已逐份对照 PostgreSQL 时间戳的[个人成绩页](../editor.md#submission-timing)数量。默认组应为 6，追加组应为 12。任一页面上的毫秒数不符，验收会失败。
- **重试会不会重复扣额度**。计时结束后，每个账号再发一次原表单。`editor_retries_verified` 统计返回原任务、额度和草稿均保持不变的请求数。默认组应为 6，追加组应为 12。评测进程离线后，重试仍应返回 200，新提交应返回 503。
- **最后一人等了多久**。`last_result_seconds` 记录从发起整批提交到客户端查到最后一个通过结果的时间，包括网络往返和轮询间隔。它可能比数据库里最长的任务耗时多几秒。
- **网页计时与评测有没有重叠**。`browse_during_judge.unfinished_before` 和 `unfinished_after` 只统计本组排队或执行中的任务。如果开始前队列就已清空，检查会失败。结束时还有任务，说明整段浏览都处在评测负载下。

默认组保留浏览 p95 小于 1 秒的回归目标。追加组报告实际浏览耗时，方便比较。两组的成绩查询时限都从发起提交开始计算。12 个样本的 p95 和 p99 都等于该组最大值。[两组实测结果](../acceptance-hosted-ci.md#local-capacity)可以用来了解单次集中交卷的影响。要测较长时间内的连续访问，请另跑[本机并发浏览](operations.md#local-bursts)。

## 输出与限制

成功时输出 `test-results/production-acceptance.json`，以及服务日志、探针记录、浏览器截图。JSON 记录样本量、并发、分位数算法、真实制品摘要和全部检查结果，不包含密码、私钥或学习者源码。任何检查失败都会使命令非零退出。已启动的服务、临时数据库、凭证和证书仍会清理。新运行开始会删除旧的成功摘要，避免把旧结果误当成当前通过。

开发回归目标是本地浏览 p95 < 1 秒、6 个账号的一次提交突发在 60 秒内全部结束。每道题的测试数量、CPU/磁盘、数据库网络和恶意超时提交都会影响容量。这些小样本不能证明持续峰值、公网 SLO 或全局 100 个排队任务的可接受等待时间。默认每用户最多 2 个待处理任务，队列上限和超时策略见[运维手册](operations.md)。

`.github/workflows/wasi.yml` 在临时托管 runner 构建 WASI 后执行同一部署验收。工作流定义和本地执行不能代替托管 CI 的成功记录。公有域名、ACME 签发/续期、远程数据库 TLS、目标主机 systemd/cgroup、独立安全复核与运营政策仍属于生产发布验收。
