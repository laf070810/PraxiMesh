# NumPy Attention 的做题与评测验收

2026-11-29，提交 `1b003d2`。新安装的题库包含 29 道题、61 个知识节点和 8 条路径。Attention 题可以从题库直接进入，也可以从形状教程和学习路径进入。[题面与用例](../content/candidates/numpy-attention.json)。

## 从筛题到正式提交

| 操作 | 实际结果 |
| --- | --- |
| 在题库选择深度学习、注意力机制、Python 和 NumPy | 命中缩放点积注意力题。无需先访问 Learn。320 像素宽的访客浏览器显示英文题面。 |
| 在编辑器保存答案并运行公开样例 | 两例均通过。重新打开题目保留草稿，访客无法读取草稿和私有提交。 |
| 提交错误维度 | 首例预期为 `2 × 1`，实际为 `2 × 2`。页面显示两种形状，结果 API 只返回公开用例的诊断。 |
| 提交正确的矩阵计算 | 正式结果为 7/7，题目出现在已完成筛选中。从题目可跳转到介绍维度与数值稳定性的教程。 |
| 下载题目并用本地 CLI 测试 | 同一隔离运行契约通过两例公开样例。结果标记为本地试跑。 |

独立开发站点和 SQLite Compose 站点分别完成了上述浏览器流程。每轮都通过账号页面删除了合成用户。两例公开、五例受保护测试按元素比较，绝对和相对容差均为 `1e-9`。参考解通过全部七例。返回注意力权重、沿错误轴归一化、遗漏缩放三种实现得到答案错误。未减去逐行最大值的实现通过前三例，在大分数用例发生数值溢出。[错解样本](../tests/numpy_incorrect_solutions.json)。

## 执行环境与复验

交付制品 `e20d5f3` 的 PostgreSQL/GPU/AI 站点重放了同一流程。浏览器从错误提交页回到题目、打开关联概念、进入形状教程，再通过教程里的练习链接回到原题。中英编辑器与标题、列表和表单对齐还覆盖 320、390、768、1440 像素四种宽度，共 232 组页面布局。[整站结果和发行制品](acceptance-compose-postgres.md#attention-selfhost-package)。

独立 Caddy HTTPS 站点也通过了这组浏览器和 CLI 检查。下载客户端使用临时站点的 CA，匿名浏览器通过已固定证书的连接访问私有结果，实际收到 302 并到达登录页。旧 format 3 和交付 format 4 的回执分别覆盖对应探针，实际 PostgreSQL 初始化和中断恢复亦逐题核对新版目录。

数值题在 Wasmtime 50.0.1 中运行 CPython 3.15.2 和 NumPy 2.5.4。本机一个非方阵用例使用 52.6 MiB 线性内存，每用例限额为 128 MiB。format 4 通过全部 140 项启动检查，原 format 3 通过原有 129 项。新增能力列默认关闭，配有旧包的 worker 仍能处理原题。PostgreSQL 的旧 schema、角色权限与数值专项检查共通过 42 项。[运行契约](adr/103-numpy-wasi-functions.md)。

配置好 format 4 的 `JUDGE_WASI_BUNDLE` 和 `JUDGE_WASI_SHA256` 后，使用下列命令建立临时数据库和真实 worker，重放浏览器流程。运行包的构建、校验和常驻服务配置统一见 [WASI 部署指南](deployment/wasi.md#numpy)。

```sh
JUDGE_BACKEND=wasi .venv/bin/python scripts/browser_acceptance.py --numpy
```
