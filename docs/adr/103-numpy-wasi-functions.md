# ADR-103 数值函数的 WASI 运行环境

2026-11-29 接受。[NumPy Attention 需求与验收](../rfcs/044-numpy-attention.md)。

启动时校验完整制品，每次数值调用再次校验数值运行库。普通 Python 及 Agent 工具调用逐次校验自己的基础运行库和 Wasmtime。Agent 独立驱动只启动标准库 Python。原有的每回合 5 秒与每场景 20 秒限制继续生效。

CPU 与 GPU 同时冷启动时，原 CPU 容器在 321.8 秒完成全部 140 项检查。发布工具按冻结源码识别包含数值探针的 CPU 套件，给启动观察和新 PostgreSQL Compose 的健康检查预留 10 分钟。此前的 CPU 套件沿用 5 分钟。每次开放仍要求本次启动的完整回执和新鲜心跳。每道题的执行时限、GPU 的启动时限和 GPU 提交预约独立计算。

在原 CPU 发布包基础上增加 format 4。基础 CPython 3.14.9 和 QuickJS 继续执行原有练习；数值函数由单独的 CPython 3.15.2 / NumPy 2.5.4 reactor 执行。两者使用同一个锁定的 Wasmtime 50.0.1。构建器校验 PyPI 的 wasi-python 0.1.6 wheel、便携模块、库、上游清单与整份第三方许可，使用本机构建的 native cache。Web 镜像只需要发布标识。旧 format 3 可在同一应用上继续运行基础题。[上游发行文件](https://pypi.org/project/wasi-python/0.1.6/)、[上游 reactor ABI](https://claygendron.github.io/wasi-python/how-to/embed-from-other-languages/)。

每个用例创建独立的宿主子进程和 WASI 实例，只读映射固定运行库与传入当前参数。唯一额外的宿主导入直接返回“无工具”状态。沿用 128 MiB 实际线性内存、燃料、宿主 CPU、墙钟及输出限制。样本构建所需峰值约 3 GiB；实际矩阵计算仅占约 53 MiB 线性内存。显式 NumPy ABI 把输入转为二维 float64 数组，结果仍由控制器逐元素比较。仅公开样例返回形状和最大绝对误差。NumPy 的正确性证据单独检查版本、环境、正式 Submit 和已消费的预约；原成绩分享的授权范围保持原语义。

worker 在原有就绪记录上发布数值能力。新增列仅在该制品通过包含数值探针的实际启动检查后为真。数据库默认值允许旧版写入，并使迁移前的心跳保持原能力。准入还要求匹配的制品与策略指纹、未暂停和新鲜的心跳。旧 worker 保持原训练队列行为。题库筛选、私有草稿、练习包、翻译及学习进度均沿用原产品入口。
