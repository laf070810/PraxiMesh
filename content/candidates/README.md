# 内容扩展片段

默认目录由 `core.content.load_catalog` 明确列出的已审核片段组合。新增其他文件不会自动发布；已有站点保留原有目录，发布新内容使用原内容流程。

- `cuda.json` 提供线程索引、向量相加和矩阵乘法。`cuda-en.json` 提供同一版本的英文知识路径、教程、题面与公开样例名称。[CUDA 内容验收](../../docs/acceptance-compose-postgres.md#default-catalog-site)
- `numpy-attention.json` 提供深度学习与 Attention 导航、教程、路径和矩阵练习。`numpy-attention-en.json` 的译文绑定原始内容摘要。参见[数值函数契约](../../docs/adr/103-numpy-wasi-functions.md)。

新增题意、参考解、错解和公开/受保护用例的审核要求见[内容规范](../../docs/content.md)。
