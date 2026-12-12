# Docker CLI

容器控制端固定使用 Linux x86_64 版 Docker CLI 29.9.2。构建时从 [Docker 官方站点](https://download.docker.com/linux/static/stable/x86_64/docker-29.9.2.tgz) 下载归档，核对完整归档后只提取 `docker/docker`。版本和 SHA-256 位于 `judge/container_controller.py`，镜像启动时会再次核对 CLI 文件。二进制归档不存入仓库。

`LICENSE` 和 `NOTICE` 保留自 [docker/cli v29.9.2](https://github.com/docker/cli/tree/v29.9.2)，并包含在控制端镜像中。平台自身的许可状态见[授权说明](../../LICENSES.md)。
