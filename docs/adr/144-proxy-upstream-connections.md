# ADR-144 在 TLS 代理后逐次建立应用连接

2026 年 12 月 24 日采纳 [RFC-003 的连接方案](../rfcs/003-production-acceptance.md)，补充 [ADR-005](005-production-acceptance.md)。

本站的 Gunicorn 23.0.0 使用两个线程，默认保留空闲连接 2 秒。[Caddy 的 HTTP 传输设置](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#the-http-transport)默认保留 2 分钟。两者在同一时刻复用和关闭连接，可能导致 POST 返回 502。参见 [Gunicorn 的 keepalive 设置](https://gunicorn.org/reference/settings/#keepalive)。

设置 `TRUST_TLS_PROXY=1` 时，随应用发布的 `gunicorn.conf.py` 把 `keepalive` 设为 0。Gunicorn 响应完成后关闭这条内部 HTTP 连接。浏览器到 Caddy 的 TLS 连接仍可继续使用。直接提供 HTTP 的 Compose 站点沿用原来的连接设置。

选择在应用端处理，手工部署与发布协调器可以共用同一个行为。保留代理路由、证书、重启文件及原校验。已有固定镜像需要正常升级才会带上新设置。代理不会为了这项改动重试 POST。

在独立 HTTPS 验收中检查两段连接。直连私有端口时验证响应后关闭连接，再通过原 TLS 连接连续取两份响应。保留默认的网页响应目标和评测时限，用十二人同时提交复核代理与评测结果。
