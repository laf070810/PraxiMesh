# ADR-109 从 containerd 构建结果生成固定发布包

2026-12-02 接受。[RFC-049](../rfcs/049-native-containerd-release-build.md)

发布构建从所选 Docker 的存储类型决定输出格式。对 containerd 上生成的每个不可变构建 ID，先用 `docker image inspect --platform=linux/amd64` 取得该角色的单平台描述符，再按相同平台导出。BuildKit 可以返回包含构建证明的索引，也可以直接返回镜像 manifest。单平台描述符可省略平台字段，实际 inspect 结果及归档内的配置都须确认为 Linux/amd64。[Docker 平台导出](https://docs.docker.com/reference/cli/docker/image/save/) · [BuildKit 构建证明](https://docs.docker.com/build/metadata/attestations/attestation-storage/)

构建器核对 OCI 根索引、各角色的 manifest 与配置、Docker 兼容索引和文件集合。有序层同时绑定描述符中存储字节的摘要、大小和配置中的 DiffID。对本项目构建产生的 gzip 或原始 tar 层逐块核验，限制解压总量，每个不同的原始层在交付包中只保存一份。最终沿用格式 3/4 的无标签规范归档，导入前完整离线验证，导入后按实际运行 ID 核对全部角色。临时构建标签的清理仍使用构建时保存的原 ID。[OCI 镜像配置](https://github.com/opencontainers/image-spec/blob/v1.1.1/config.md) · [交付包的规范身份](107-containerd-release-identities.md)

在新目录发布时，先独占创建目录，再链接已验证的归档，最后发布清单。重名输出保留给原创建者。单机启动、旧包转换、升级与设备准入继续读取各自制品的身份。[构建与启动](../deployment/releases.md#self-build)
