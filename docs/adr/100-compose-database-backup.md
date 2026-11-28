# ADR-100 固定版本 Compose 的 PostgreSQL 物理备份

2026-11-29 接受。[RFC-042](../rfcs/042-complete-gpu-compose-site.md)

PostgreSQL 保存应用库、角色授权，以及 `postgres` 库中的私有初始化记录。固定版本 Compose 在原专用集群内调用镜像自带的 `pg_basebackup`，以单个 tar 保存整个集群、恢复所需 WAL 和 SHA-256 文件清单。宿主入口核对原安装标记、数据库归属、daemon、容器启动及数据卷，以完整容器 ID 执行备份，成功后才发布私有文件。备份可以与正常读写并行。[PostgreSQL 17 物理备份](https://www.postgresql.org/docs/17/app-pgbasebackup.html)。

演练使用独立卷，先验证清单，再启动副本，核对原集群、业务数据、权限及安装元数据。演练副本始终与 Web 和所有 worker 隔离。安装目录内的密钥、原宿主绑定和 GPU 状态以及可选 AI 卷需要单独保留。恢复到服务使用的数据库涉及备份时点之后的新写入和删除，须纳入经验证的站点恢复流程。
