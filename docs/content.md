# 内容规范与贡献审核

完整包沿用 `content/schema.json` 版本 1。新安装的默认目录组合 CPU 基础包、两道 CUDA 题、NumPy Attention 和 CUDA 矩阵乘法优化教程与路径。内容加载器只解析数据。`content_check` 检查结构、引用和必要前置关系，参考实现与错解通过下文的隔离评测验证。当前题量和路径数见[项目首页](../README.md#可以做什么)。

## 知识组织

稳定 ID 使用小写 ASCII slug，不因标题、翻译或归属变化改 ID。Domain/Topic 表示导航，Concept 可关联多个领域/主题；tutorial 引用概念；path 用显式 steps 引用教程或题目。抽象概念避免语言前缀；题目按评测契约声明 Python、JavaScript 或 CUDA。required 关系表示必要前置，recommended 表示建议，related 表示横向关联。只检查 required 无环，相关关系允许环。重复、指向自身或同目标的矛盾关系禁止。

新增概念前搜索标题和 aliases。重复概念应先 RFC 讨论合并并保留旧 ID 的迁移，不直接删除身份或修改历史题目。标题/别名唯一性在同一包内检查。界面支持简体中文与英文；内容译文绑定同一稳定 ID 和精确源摘要（题目还绑定不可变版本），缺失译文回退中文并明确标记，不能靠复制概念翻译。导入与回退规则见[本地化指南](localization.md)。

## 一道题的完整契约

每题必须有任务、输入/输出/约束、目标、知识点、难度、语言、起始代码、参考实现、提示、公开和受保护测试、比较规则、修订说明、署名和授权来源。整个内容包最多 5 MB；用例应覆盖普通输入、声明上限、关键边界和典型错误。当前支持八种 CPU 契约，以及在独立 GPU worker 上运行的 CUDA 设备函数。

| evaluator | 语言与执行契约 | 正式测试数量 |
| --- | --- | --- |
| `python-function-v1` | Python；声明 `function`，用例为 JSON `args` 与 `expected` | 4–20 |
| `python-numpy-function-v1` | 固定 NumPy/WASI，输入为 1–8 个非空二维 float64 数组，输出为有限数矩阵；公开样例可显示形状与最大绝对误差 | 4–20 |
| `javascript-function-v1` | JavaScript；同步 JSON 函数，声明 `function`，用例为 `args` 与 `expected` | 4–20 |
| `python-stdio-v1` | Python 完整程序；声明 `output_format: "json"`，用例为 `stdin` 与 `expected`，不声明 `function` | 4–20 |
| `python-object-api-v1` | Python 类；声明 `interface`，用例为构造/方法 `operations` 与逐项 `expected`，场景内保持实例状态 | 4–20 |
| `python-ml-linear-v1` | Python 训练函数；接收训练特征/标签，返回权重与偏置，控制器在独立留出数据上计算 MSE/MAE | 2–8 |
| `python-weighted-fit-v1` | Python 拟合函数；接收 x/y/sigma，返回参数与协方差，控制器核对加权拟合与公开诊断 | 2–8 |
| `python-agent-tools-v1` | Python `act(observation, state)`；固定账本工具与资源策略，控制器验证实际动作和最终报告 | 2–8 episodes |
| `cuda-kernel-v1` | CUDA 设备函数；声明固定 `operation`、`entrypoint`，用例为有界 `inputs` 与浮点 `expected`，独立 GPU worker 执行 | 2–8，已验收两道默认题 |

所有正式题目必须同时含公开与受保护场景，测试名称不能重复。函数和完整程序用例的输入 UTF-8 JSON 最多 100,000 字节，预期结果的 ASCII 转义 JSON 最多 32,000 字节；`numeric` 必须显式声明绝对/相对容差。专业题型使用各自严格的数据、指标和资源字段，不能上传 checker 或自报分数；ML/科学数据集声明稳定 ID、revision、seed 与内容 digest。所有类型拒绝非有限数值。

完整字段和边界以 [JSON Schema](../content/schema.json)、[ML 验证器](../judge/ml.py)、[科学计算验证器](../judge/scientific.py)为准。表中的 CPU 契约都支持 WASI。`python-numpy-function-v1` 需要带 NumPy 的 format 4 WASI 运行包和已通过数值自检的 worker。CPU gVisor 后端支持 `python-function-v1`，CUDA 设备函数使用独立 GPU worker。[WASI 与 NumPy 配置](deployment/wasi.md#numpy) · [完整程序](stdio-contract.md) · [类与 API](object-api-contract.md) · [Agent](agent-contract.md) · [CUDA](cuda-contract.md) · [专业评测设计](rfcs/010-specialist-evaluation.md)

`python-function-v1` 和 `javascript-function-v1` 使用 JSON 传入参数、读取返回值，执行时禁用网络，可用标准库范围见题页。JSON 的复合类型是数组和对象，接口需要约定如何表示元组、集合或自定义对象。`exact` 要求值和类型一致，`numeric` 允许比较整数与浮点数，并检查形状、键、有限性和指定容差。NumPy 函数题使用表中的矩阵契约。

公开页面通过字段白名单生成，不包含 reference、私有测试名称/输入/输出。受保护测试每次只向沙箱提供当前输入，控制器持有预期值。**示例包在源码仓库中可见，因此其测试不是对仓库读者保密的考试数据。** 部署时不要将内容目录配置成静态目录。真正需要保密的测试包应放在私有发布源，并另行评估泄露与作弊风险。

## 修订与发布

1. 修改 JSON 包，执行 `uv run python manage.py content_check path/to/package.json`。
2. 审核知识语义、关系、文字可独立理解性、许可来源；人工核对样例。不能凭 schema 通过就标记“已审核”。
3. 在隔离的测试 worker 上运行所有参考实现和典型错误变体。内容贡献同样不可信，不允许在 Web/CI 宿主直接 `exec(reference)`。
4. 官方内容由维护者审核后运行 `content_import`，在一个事务内替换未由组织包管理的内容：该范围内缺失 ID 会下线，旧记录及题目版本保留。导入拒绝覆盖已归属组织包的 ID，并在全量撤回时排除这些 ID。
5. 已存在的 `(problem_id, revision)` 不可修改；更新题意、测试、环境契约或参考实现都增加 revision 并写 changelog。历史提交保留旧版本数据和摘要。导入旧版本不能自动回滚当前版本。

路径进度按当前题目版本正式通过的记录统计。公开样例运行和旧版本成绩保存在个人提交历史中。撤回路径或题目后仍可查阅原有记录。正式版权/许可和独立审核尚未完成前，内容包的 `LicenseRef-Pending-Maintainer-Approval` 表示内部开发状态，不能当作可再许可素材。

### 组织投稿的题库

组织的所有者或教师提交带来源和授权声明的题包。独立审核人核对投稿摘要并作出决定，可信维护者通过 `org_package_publish` 发布对应修订。发布后的题目地址为 `/problems/<组织>--<题库>--<本地题目 ID>/`。[组织角色、审核和发布命令](rfcs/009-organizations-and-packages.md)

一个题库可以引用另一个题库已发布的知识点。共享知识点撤回后，学员仍可按标题找到其他题库独立发布的练习，继续阅读教程和查看自己的记录。Learn 和 Practice 会移除指向该知识点的链接、前置关系和筛选匹配。共享知识点以原 ID 和类型重新发布后，链接自动恢复，使用它的题库无需重新投稿。

可在独立测试站点使用相同的组织命名空间、题库名和投稿内容演练。用维护者控制的测试学员账号在 Practice 搜索题目标题，先运行公开样例，再正式提交错解和参考实现。核对公开与正式测试的数量、实际判定、题目修订和源摘要。测试站点的 `org_package_withdraw` 只撤回该包拥有的内容。确认题目从题库消失后，原学员仍可在自己的提交记录中查看当时的代码和成绩。实际站点使用本次测试所对应的投稿摘要核对待发布修订。

`.venv/bin/python scripts/browser_organizations.py --local` 在关闭判题的临时库验证投稿、检索和撤回。要验证实际成绩，可运行[冻结镜像验收](deployment/releases.md#重放镜像验收)，在输出目录的 `release-advanced/organizations-browser.json` 查看投稿摘要、题目版本和逐次评测结果。

在 `bff0e2f` 的独立 SQLite 站点上，两个经审核的题库共享一个知识点。上游撤回后，中英文浏览器仍能按标题找到下游题目。对这道题，去重求和的错解通过了 2/2 个公开样例，正式提交仅通过 4/6，正确实现通过 6/6。重新发布上游后，学员仍能看到已读标记，私有导出中的一次 Run 和两次正式提交均与重新发布前逐项一致。撤回期间首页、题库及学习路径共处理 120 次 HTTPS 请求，8 个并发客户端均成功，p95 为 0.244 秒。发布、撤回和类型变更也在独立 PostgreSQL 测试库验证。可用 `.venv/bin/pytest -q tests/test_organizations.py -k 'filters_follow_published_dependencies or links_follow_withdrawal'` 重放链接和筛选回归。

经典 Docker 和 containerd 的固定安装包也已在 CPU 与单卡站点重放上述投稿、撤回和重新发布流程。[四种安装包的实际成绩](acceptance-compose-postgres.md#shared-knowledge-package)
