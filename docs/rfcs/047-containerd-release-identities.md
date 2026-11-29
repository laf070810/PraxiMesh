# RFC-047 在 Docker containerd 镜像存储上使用冻结发布包

2026-11-29。对应 PRD §8.2、R-09 和 AC-07。

经典 Docker 存储按镜像配置摘要标识镜像。实测 Docker 29.10.1 的 containerd 存储返回单平台 OCI manifest 摘要，新建容器的 Image 字段也使用这个摘要。原发布包可以保有两个角色的配置及完整层，而其 OCI 索引只列出一个角色。仅给镜像加标签无法让旧配置摘要变成容器使用的身份。

建议提供独立的归档转换命令。先按维护者提供的摘要完整验证原包。用同一组配置和已校验的有序原始层为每个角色构造单一 Linux/amd64 OCI manifest，索引列出所有角色。所有运行引用均为不可变摘要，归档不含可变标签。输出保留原冻结源码和执行契约，另存为新目录和新发布摘要。经典 CPU/四镜像格式 1/2 继续按原语义验证；原安装继续绑定原 daemon 与制品。

导入和安装必须在完整验证源码、层、两种镜像身份及各角色入口后进行。实际 daemon 中再次检查角色、平台、镜像 ID 和容器使用的 ID。验证分为离线归档、无设备 Compose/恢复和真实单卡部署。独立 Docker 上的初次观察已确认两个无标签的测试角色都可按各自 manifest 摘要创建容器。GPU 可用性还须通过原启动检查及正常队列。[OCI Image Manifest](https://github.com/opencontainers/image-spec/blob/v1.1.1/manifest.md) · [OCI Image Layout](https://github.com/opencontainers/image-spec/blob/v1.1.1/image-layout.md)
