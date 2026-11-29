# ADR-107 为 Docker containerd 存储生成按角色寻址的发布包

2026-11-29 接受。[RFC-047](../rfcs/047-containerd-release-identities.md)

经典 Docker 制品的角色 ID 是配置摘要。containerd 的单平台镜像和容器使用 OCI manifest 摘要。格式 3（CPU）及 4（四镜像）分别保存每个角色的配置摘要和可供 daemon 使用的 manifest 摘要。每个 manifest 绑定原配置及有序的未压缩层。索引精确列出所有 Linux/amd64 角色，导入过程中使用完整摘要和无标签归档。

转换先按原摘要完整验证格式 1 或 2。在独立目录生成新归档，逐个复核层、所有角色的元数据、平台、执行策略和源码。完整检查 Docker 与 OCI 两份索引、原始配置和全部元数据字节后才发布新清单，运行时继续核实实际镜像身份及角色。发布摘要随归档变化，镜像配置和冻结源码可直接与输入包对照。在测试不同应用代之间的升级时，比较角色的配置摘要。

既有安装使用其原 daemon、原状态、原镜像和原制品。新格式用于同一冻结应用在目标存储上独立安装。实际兼容范围按运行过的制品、Compose、数据库恢复和设备检查记录。[转换与导入](../deployment/releases.md#containerd-release)
