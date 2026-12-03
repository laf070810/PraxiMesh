# ADR-111 独立 Compose 的提交超时

2026-12-04 采用。独立 Compose 的 Web 需要在所有评测进程退出后继续更新超时提交。应用版本 `a32a177` 的临时 PostgreSQL 站点上，一份通过普通接口接收的提交在 672.9 秒后仍为排队中，额度仍处于预约状态。该站点用 Web 角色运行完整的维护命令时，队列更新已提交，随后因缺少 worker 健康表的更新权限而报错。

SQLite 和 PostgreSQL 的独立 Compose Web 入口共用 Gunicorn 启动参数，选用现有线程 worker 的子类。在 WSGI 应用加载、服务进程已 fork 后启动一个后台线程，第一次立即检查，此后约每分钟复用 `expire_jobs()`。数据库操作使用既有的局部 SQL 等待上限，失败后在下一轮重试，每轮都关闭线程自己的连接。停止服务进程也会结束这个线程。[Gunicorn worker 生命周期](https://github.com/benoitc/gunicorn/blob/23.0.0/gunicorn/workers/base.py#L124-L132)

排队超过十分钟或执行租约已过期的任务沿用已有的平台故障、额度和物理预约规则。后台检查只更新超时的提交。学员代码执行、评测成绩和设备就绪记录由评测端负责。发布协调器沿用原定时器和部署锁。固定 PostgreSQL Compose 如需清理到期会话或限流记录，运维可用已有的 Web 数据库角色运行 `maintain --web-only`。[单机设计](../rfcs/016-compose-selfhost.md) · [运行与维护](../deployment/operations.md#定时维护)
