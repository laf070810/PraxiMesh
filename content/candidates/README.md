# 内容扩展片段

新站只导入 `core.content.load_catalog` 列出的已审核片段。把文件放进这个目录不会自动发布题目。已有站点升级时保留原目录，更新内容要单独发布。

- `image-edges.json` 和 `image-edges-en.json` 提供[从像素到边缘](../../docs/image-edges.md)，包含灰度图邻域、互相关、最大池化和边缘检测。
- `rover.json` 和 `rover-en.json` 提供[探测车的最后一天](../../docs/rover.md)。用已知概率的有限时域规划练习期望、策略评估和最优决策。
- `http-notes.json` 和 `http-notes-en.json` 提供[HTTP 便签服务](../../docs/http-notes.md)的路径、四篇教程和四道 Python 题。集成题以同一对象上的连续请求检查保存冲突。
- `fit-weights.json` 和 `fit-weights-en.json` 为[加权拟合题](../../docs/interactive.md#fit)添加一篇教程。五个标定点只用于演示。
- `mini-git.json` 和 `mini-git-en.json` 用 Python 字典模拟[暂存、提交与分支合并](../../docs/adr/168-mini-git.md)。四道题可以单独练习，也能组合成一个工程项目。
- `cuda.json` 提供线程索引、向量相加和矩阵乘法。`cuda-en.json` 提供同一版本的英文知识路径、教程、题面与公开样例名称。[CUDA 内容验收](../../docs/acceptance-compose-postgres.md#default-catalog-site)
- `cuda-optimization.json` 和 `cuda-optimization-en.json` 提供中英文[矩阵乘法优化实验](../../docs/deployment/gpu.md#matrix-optimization-lab)，沿用原有的矩阵乘法题。
- `numpy-attention.json` 提供深度学习与 Attention 导航、教程、路径和矩阵练习。`numpy-attention-en.json` 的译文绑定原始内容摘要。参见[数值函数契约](../../docs/adr/103-numpy-wasi-functions.md)。
- `diphoton.json` 和 `diphoton-en.json` 提供[双光子质量谱路径](../../docs/diphoton.md)。三道题使用合成的光子四动量、质量列表和分箱计数，沿用原点积题热身。
- `tiny-network.json` 和 `tiny-network-en.json` 提供[小型神经网络路径](../../docs/tiny-network.md)。三道 Python 练习依次计算隐藏层、预测值和一次小批量更新，热身题沿用 `gradient-step`。
- `mini-transformer.json` 和 `mini-transformer-en.json` 提供[解码器的四个阶段](../../docs/adr/164-mini-transformer.md)。`tests/test_mini_transformer.py` 复核每一行分数和缓存，参考解与错解只在隔离环境中运行。
- `observatory.json` 和 `observatory-en.json` 提供[观测站里的动态规划](../../docs/observatory.md)。三道 Python 函数题共用现有的精确比较规则。参考解和典型错解的复验入口见[题库验收](../../docs/content.md#reference-review)。

新增题意、参考解、错解和公开/受保护用例的审核要求见[内容规范](../../docs/content.md)。
