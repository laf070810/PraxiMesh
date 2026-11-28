# ADR-099 新安装导入已验收的 CPU 与 CUDA 完整目录

2026-11-29 接受。[RFC-043](../rfcs/043-default-cuda-catalog.md)

无路径的 `content_check` 与 `content_import` 共用 `core.content.load_catalog()`。它显式组合 `content/starter.json` 和原始 CUDA 评审输入，按已有内容版本算法核对整包摘要 `af4c860fa8d0763d4d2837b89d9797b87edbe24c285c1b558d203aace1b719a0`。该摘要来自独立站点实际发布并完成十四项硬件 API 检查的包。原始文件继续服务已冻结的 F 迁移夹具和 GPU 镜像构建。将文件放入候选目录本身不会改变默认目录。[硬件验收记录](../acceptance-compose-postgres.md#gpu-compose)

显式路径继续表示完整的发布包，包括缺失内容的撤回语义。保留已有数据库的升级、经普通准入进入 GPU 队列、缺译回退、私有数据和版本化成绩均沿用原流程。维护者修订默认内容时须复核版本、测试和整包摘要。
