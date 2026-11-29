# RFC-044 用真实 NumPy 完成 Attention 练习

2026-11-29。对应 PRD §2.2 B、§3.3、§4.4、§5.2、R-08、R-16 和 AC-03/04/08。

从 Practice 选择深度学习、Attention 与 Python，应能找到缩放点积注意力练习。在题页读懂 Q、K、V 的形状后，学习者可以直接用 NumPy 提交，或先跳转到矩阵乘法、Softmax 与注意力教程。反馈需能区分输出形状和数值误差，保护隐藏用例。已有 WASI 包只提供基础 Python 标准库与 QuickJS，现有 ML 题的线性模型契约不能执行这项练习。

## 运行方案

首先验证已发布的 NumPy WASI 制品。固定上游 wheel 及文件摘要，从 wheel 提取便携的 WASI reactor、标准库和第三方许可，在受信构建阶段用本项目锁定的 Wasmtime 从 Wasm 编译缓存。每个测试用例由独立子进程、Store 和实例运行，只有当前输入、有限标准流和只读运行库进入 guest。上游工具调用接口保持关闭。保留父进程退出、总时限、燃料、内存和输出限额。构建、运行内存、启动耗时及版本组合均须实测。[上游制品](https://pypi.org/project/wasi-python/0.1.6/)、[嵌入接口](https://claygendron.github.io/wasi-python/how-to/embed-from-other-languages/)。

沿用现有题库、账户、编辑器、Run/Submit、配额、历史与正式证据。旧包继续支持原 CPU 题。新增执行能力只在匹配的新制品通过实际启动检查、worker 发布新鲜状态时开放。冻结发布范围、正常 Compose 入口和本地公开测试须分别验证。浏览器中的计算不足以生成正式成绩。Pyodide 提供另一套 Emscripten/JavaScript 运行环境，需要另行约束其宿主能力；在当前 worker 直接安装宿主 NumPy 会改变学员代码的隔离边界。[Pyodide 运行环境](https://pyodide.org/en/stable/)。

## 验收

使用非方阵、值向量宽度与键向量宽度不同的输入、单个键、数值很大的有限 logits 核对参考实现。针对维度或 Softmax 归一化轴错误、遗漏缩放和数值不稳定的实现分别给出可复现的错误结果。公开反馈可说明本次输出的形状和容差；受保护用例只计入正式判定。核对空闲、未配置、重启、超限与实例间数据隔离，再用临时站点从正常页面/API 实测筛选、私有草稿、公开 Run、错误 Submit 和正确 Submit。已有发布题目保持不可变，新增版本和译文单独验证后进入新安装目录。
