# RFC-003 HTTPS 部署验证与发布证据

2026-10-23 采纳。隔离部署实测通过。关联：PRD R-09 / AC-05 / AC-07。决策见 [ADR-005](../adr/005-production-acceptance.md)，重放见[部署验收指南](../deployment/validation.md)。

本地开发服务器的成功不能证明生产设置、代理、TLS 或数据库角色可用。本次建立一次性的真实部署验收：Caddy TLS → Gunicorn（生产设置）→ PostgreSQL，并接入实际 WASI worker。所有端口只绑定回环地址。不安装系统证书、不使用公开域名、不改共享 Docker 配置。

## 边界与选择

生产代理继续采用标准 Caddy。应用只接受显式可信连接地址提供的单值 X-Forwarded-Proto 和有效单值 X-Real-IP。最前面的中间件在 Django 的 HTTPS/CSRF 判断前清理不可信协议头。Gunicorn 不再独立从其他代理头推断 scheme，避免两套信任规则不一致。后端仍必须限制为代理可访问，不能靠请求头当作网络认证。

验收使用临时私有 CA 签发的服务器证书。Python HTTPS 客户端必须验证证书链、主机名、TLS 协议和错误 CA 拒绝。浏览器仅为本次测试的 SPKI 公钥设置例外，禁止全局忽略证书错误。此浏览器例外限回环 URL，与私有 CA 校验分开记录，不替代生产公有证书、DNS 或续期测试。

PostgreSQL 在独立临时容器内。迁移/导入用临时 owner，Web 用业务表白名单角色（内容与健康记录只读），worker 用已约定的题目/任务/健康记录白名单。实测 worker 不能读账号，Web 不能创建 schema 对象或修改题目/健康记录。TLS、Cookie/CSRF、代理头、生产错误页、真实判题和容量检查均不连接用户生产库。

## 性能与发布

对同一真实部署记录并发浏览的延迟分位数，以及多个账号真实提交的排队/执行/总等待时间。记录样本量、并发数、进程数和环境，给出小规模教学实例的开发回归目标。不将本地样本外推为公网 SLO。耗尽配额、worker 失联时仍须有准确反馈。

验收脚本已进入 WASI CI 定义，实际本地运行输出不含凭证/源码的摘要。缺少 Git 远端、镜像仓库、域名或部署主机时，可以先验证本地自动化。托管 CI/CD 和公开部署需要在相应环境中另测。当前数字与边界见[验收记录](../acceptance.md)。

## 2026 年 12 月 24 日补充 · 同一台服务器能同时接收多少份作业

以往分别测过匿名目录和六个账号一起交作业。要判断增加学员后慢在哪里，还要在同一套临时 HTTPS 服务上对照两组数据。直接向常驻站点提交会写入学习记录，占用正常用户的评测时间。只增加匿名访问又测不到排队。

建议保留现有的 8 个读者、6 人提交和原来的回归目标。按需再用 16 个读者、12 个新账号重放同一道题。对照空闲与有评测任务时的页面响应，区分排队、执行和等到最后一份结果的时间。核对入队数、评测期间的待处理数、成绩归属、草稿和额度。继续使用单个独立 WASI 进程、原权限和原限流。输出只含汇总数据。

## 2026 年 12 月 24 日补充 · 空闲后再次提交时的 502

十二人同时提交时出现一次 502，Caddy 记录了后端连接重置。用只回报连接端口的临时应用复测，先并发读取，再等接近两秒一起发 POST，可以重复触发。此处要解决的是请求传输。代理没有收到答复时，不能确定应用是否已经创建了任务，重发可能重复占用额度。

可以缩短 Caddy 的后端连接保留时间，或在 Gunicorn 响应后关闭后端连接。前者需要同时修改手工配置和发布协调器生成的配置，还要考虑旧站点的重启文件。后者可以随应用版本生效，代价是代理每次都要新建一条本地连接。对照时检查浏览器到代理的 TLS 连接能否保留，再核对原来的页面延迟目标和实际提交。决策见 [ADR-144](../adr/144-proxy-upstream-connections.md)。

## 官方依据

- [Django 5.2 代理 HTTPS 配置](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)。
- [Caddy TLS](https://caddyserver.com/docs/caddyfile/directives/tls)、[反向代理](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)、[请求体限制](https://caddyserver.com/docs/caddyfile/directives/request_body)。
- [Chromium 的 SPKI 例外定义](https://chromium.googlesource.com/chromium/src/+/main/services/network/public/cpp/network_switches.cc)。例外仅供隔离测试浏览器，使用正常证书的部署不需要该设置。
