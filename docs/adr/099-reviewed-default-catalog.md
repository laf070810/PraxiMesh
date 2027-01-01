# ADR-099 新安装导入已验收的 CPU 与 CUDA 完整目录

2026-11-29 接受。[RFC-043](../rfcs/043-default-cuda-catalog.md)

无路径的 `content_check` 与 `content_import` 共用 `core.content.load_catalog()`。它显式组合 `content/starter.json` 和原始 CUDA 评审输入，按已有内容版本算法核对整包摘要 `af4c860fa8d0763d4d2837b89d9797b87edbe24c285c1b558d203aace1b719a0`。该摘要来自独立站点实际发布并完成十四项硬件 API 检查的包。原始文件继续服务已冻结的 F 迁移夹具和 GPU 镜像构建。将文件放入候选目录本身不会改变默认目录。[硬件验收记录](../acceptance-compose-postgres.md#gpu-compose)

显式路径继续表示完整的发布包，包括缺失内容的撤回语义。保留已有数据库的升级、经普通准入进入 GPU 队列、缺译回退、私有数据和版本化成绩均沿用原流程。维护者修订默认内容时须复核版本、测试和整包摘要。

## 2026 年 12 月 31 日补充

按 [RFC-043](../rfcs/043-default-cuda-catalog.md) 的补充方案，在源码默认目录末尾加入观测站片段及对应译文。保留已有 29 道题和 9 条路径的原始内容，另增一条可跳题的路径，避免改变原路径完成进度。三道练习使用现有的 Python 函数评测。新目录摘要为 `75b1cba7b5ab42ff7cc7483da4238ff645f67dd5dd796e1ad58caa0bdb6a78e6`。[参考解、错解和路径进度验收](../content.md#observatory-review)

第二篇教程的互动地图由站点提供。按教程 ID 和原文摘要加载，避免旧地图出现在改过例子的教程里。四张图只使用固定的公开示例，最大 3 × 3。网页可以列出全部同价路线供读者切换。题目正式评测只要求费用和条数，沿用原有 WASI 评测与进度规则。

## 2027 年 1 月 1 日补充

在观测站片段之后追加[小型神经网络](160-tiny-network.md)及配套译文。源码默认目录现在有 79 个知识节点、35 道题和 11 条路径。完整目录摘要为 `b90e37c7c01dbd04ece8eb816360fe110cf8962b372758d695ede0d7f4374034`。[算例与学习进度](../content.md#network-review)

## 2027 年 1 月 1 日的解码器课程

在双光子课程之后追加 [Mini Transformer](164-mini-transformer.md) 的原文和英文包。目录含 99 个知识节点、42 道题和 13 条路径，完整摘要为 `76eda130849c4b822fdd62ea0b8d35e702f234dee6357634ff7e23e9b67f011f`。第二个工程项目使用同一批题的固定版本。见[验收记录](../content.md#decoder-review)。

## 2027 年 1 月 1 日的版本管理项目

[Mini Git](168-mini-git.md) 增加软件工程领域、四道 Python 题和对应的四阶段项目。源码默认目录共有 110 个知识节点、46 道练习和 14 条路径，完整摘要为 `e6d4ec33fe4706cb0275bef4da574f9db895c3a9a5d2c94134660ef016deeda4`。[用例与错解](../content.md#mini-git-review)

[加权拟合教程](170-weighted-fit.md)追加一个双语节点，复用原有拟合题。默认目录共有 111 个双语知识节点，46 道题保持原版本。目录摘要为 `5fb3e40375e4f4ed3a85f19fb014e7dd3e37eeb947ccf4c5afbc5cae97a0a7ac`。

[HTTP 便签服务](172-http-notes.md)新增 11 个中英节点和 4 道题。目录共 122 个知识节点和 50 道题，摘要为 `49fc61abb9a79db8bf387720bfa2d8d71340771e4cc9de02e9754a355c16b100`。[运行和安装检查](../content.md#http-notes-review)

[用 Python 写一个分页器](178-virtual-memory.md)增加 9 个双语节点和 3 道题。目录共 131 个节点、16 条路径、53 道题，摘要为 `55147460ec3fb3848d729a69a6e001a466479bc27df741b5c25dbcaff203b51d`。[地址和换页过程的复核](../content.md#paging-review)

[探测车的最后一天](184-rover.md)增加 9 个双语节点和 3 道题。目录共 140 个节点、17 条路径、56 道题，摘要为 `b276d2b7669ef24b2c8cff3c55275d35d3cae944af28ac304829385a345ac318`。[期望值和动作表的复核](../content.md#rover-review)

[从像素到边缘](188-image-edges.md)增加 11 个双语节点和 4 道题。目录共 151 个节点、18 条路径和 60 道题，摘要为 `af8117fa528bbf7ef2717b4f859d765967d3783f227dcfa145dee462f6628003`。四题在 WASI 里核对了全部 46 个用例与 26 份错解。[复验方法](../content.md#image-edges-review)
