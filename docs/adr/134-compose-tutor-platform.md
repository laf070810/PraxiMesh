# ADR-134 从原 OCI 索引核实辅导容器的平台清单

2026 年 12 月 14 日采纳 [RFC-072](../rfcs/072-compose-tutor-platform.md)。保留原来的完整镜像 ID 和 [Compose 模型检查](098-frozen-compose-model.md)。

只有本地辅导服务在 containerd 上出现两个不同摘要时，才额外解析索引。要求原容器的镜像 ID 等于原引擎返回的 OCI 索引摘要。用这个 ID 和 `--platform=linux/amd64` 查询引擎，得到的完整清单描述必须与容器的 `ImageManifestDescriptor` 一致。清单 ID 必须与 Compose 的镜像标签相同。原镜像与平台镜像的运行配置、系统、架构和文件层也必须一致。无法确认时停止维护。

初装仍检查原构建标签指向的镜像，升级后仍检查固定的镜像引用。其他服务继续逐字比对原 ID。此规则不接受其他配置文件、不更换容器，也不改变发布包的镜像验证方式。
