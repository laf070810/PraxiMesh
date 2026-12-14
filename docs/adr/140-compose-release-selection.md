# ADR-140 按评测类型推荐 PostgreSQL Compose 发布包

2026 年 12 月 14 日采纳 [RFC-078](../rfcs/078-compose-release-selection.md)，补充 [ADR-097](097-compose-postgres-bootstrap.md) 的首次启动流程。

CPU 版和单卡版可以分别更新。每种评测类型在经典 Docker 和 containerd 上使用同一份冻结源码。启动器按评测类型和镜像存储查找一对固定的目录名与清单摘要。目录缺失时提示要准备的包，不能根据本机文件列表猜测版本或改用其他评测类型。

已有安装沿用已经记录的当前版本。手动指定发布包仍须提供独立核对的摘要。站点升级和换卡继续走各自的维护流程。

发布时在[同一张表](../acceptance-compose-postgres.md#current-package)列出四个选择，按实际版本说明功能差异。单卡版的 CUDA 结论只适用于已通过设备验收的发行包。
