# 内容扩展片段

新站只导入 `core.content.load_catalog` 列出的已审核片段。把文件放进这个目录不会自动发布题目。已有站点升级时保留原目录，更新内容要单独发布。

- `cuda.json` 提供线程索引、向量相加和矩阵乘法。`cuda-en.json` 提供同一版本的英文知识路径、教程、题面与公开样例名称。[CUDA 内容验收](../../docs/acceptance-compose-postgres.md#default-catalog-site)
- `cuda-optimization.json` 和 `cuda-optimization-en.json` 提供中英文[矩阵乘法优化实验](../../docs/deployment/gpu.md#matrix-optimization-lab)，沿用原有的矩阵乘法题。
- `numpy-attention.json` 提供深度学习与 Attention 导航、教程、路径和矩阵练习。`numpy-attention-en.json` 的译文绑定原始内容摘要。参见[数值函数契约](../../docs/adr/103-numpy-wasi-functions.md)。

新增题意、参考解、错解和公开/受保护用例的审核要求见[内容规范](../../docs/content.md)。
