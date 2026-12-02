# RFC-049 在 Docker containerd 存储上直接构建发布包

2026-12-02。对应 PRD §8.2、R-09 和 AC-07。

在空的 Docker 29.10.1 containerd 存储上，从干净源码构建 Web 和 CPU worker 均成功。打包时原校验器用配置中的 DiffID 校验 gzip 文件，构建因此退出。Docker 的构建 ID 还可以指向同时包含平台镜像和构建证明的索引。已有[经典包的离线转换](047-containerd-release-identities.md)需要先取得经典制品。

建议让 `release.py build` 根据构建 daemon 的实际存储生成现有格式。对本次产生的每个完整构建 ID 查询 Linux/amd64 描述符，再由同一 daemon 保存该平台。按这些描述符逐项核对归档索引、配置和有序层，分别验证存储字节的摘要和解压后字节的 DiffID。限制压缩及解压后的数据量。最终交付现有格式 3 或 4，沿用无标签的单平台归档、完整离线核验和实际导入后的角色核对。经典存储继续构建格式 1 或 2。[Docker 平台导出](https://docs.docker.com/reference/cli/docker/image/save/) · [OCI 配置及 DiffID](https://github.com/opencontainers/image-spec/blob/v1.1.1/config.md)

验收包括实际双镜像及四镜像构建、独立存储的重新导入和 Compose 提交，也要核对错误描述符、层次序、损坏的压缩数据及既有输出目录。部署节点的设备独占和 worker 启动检查仍由原有站点流程验证。
