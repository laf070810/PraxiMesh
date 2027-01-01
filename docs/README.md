# PraxiMesh 文档

第一次使用可以从[启动站点和提交第一份答案](../README.md#第一次运行)开始。已有站点需要升级或排查问题时，请按[部署指南](deployment/README.md)找到自己的安装方式。

## 学习和做题

| 我想做什么 | 读哪一页 |
| --- | --- |
| 给同学发一份能离线按路径阅读、找题和操作示例的资料 | [导出中英文练习手册](concept-map.md#practice-book) |
| 找出应该先练哪些基础，再挑一道题开始写 | [从目标看知识图](concept-map.md) · [学习计划](coaching.md#plan-progress) |
| 试试反向传播、注意力和路线选择，或把教程带到没有网络的教室 | [互动教程](interactive.md) · [生成离线课堂](interactive.md#offline) |
| 看懂一张特征图，写出边缘检测程序 | [从像素到边缘](image-edges.md) |
| 从强化学习入门，用剩余时间和成功率判断下一步 | [探测车的最后一天](rover.md) |
| 比较页面置换策略，写一个支持脏页写回的类 | [用 Python 写一个分页器](virtual-memory.md) |
| 试着用旧版本保存便签，再实现能识别冲突的服务 | [HTTP 便签项目](http-notes.md) |
| 学会暂存、提交和三方合并，再动手写一个版本管理工具 | [用 Python 写一个 Mini Git](mini-git.md) |
| 找合适的题，参加挑战，或做一个完整项目 | [题库筛选与挑战](challenges.md) · [工程项目](../projects/README.md) |
| 加入学习路径，查看进度或接着做下一题 | [继续学习路径](editor.md#continuing-paths) |
| 用三道 Python 练习学习动态规划 | [观测站里的动态规划](observatory.md) |
| 实现一个解码器并对照整段推理与 KV 缓存 | [从零实现 Mini Transformer](mini-transformer.md) |
| 用双光子事例练习重建质量、分箱和估计本底 | [从两束光子到一张质量谱](diphoton.md) |
| 用 Python 列表手写预测和反向传播 | [从零训练一个小型神经网络](tiny-network.md) |
| 用网页编辑器写代码，找回上次提交的答案 | [编辑器与快捷键](editor.md) · [运行样例](editor.md#run-in-editor) · [用自己的输入自测](editor.md#custom-case) · [历史提交和计时比较](editor.md#practice-history) |
| 在本机做题，提交到自己的站点 | [从题库选题下载](local-practice.md#exercise-pack) · [命令行练习](local-practice.md) · [检查 CUDA 编译](deployment/local-compiler.md) · [在显卡上运行公开样例](deployment/local-gpu.md) |
| 从收藏里挑一道现在就能提交的题 | [筛选收藏](editor.md#bookmarks) |
| 在做题时写笔记，按关键词查找以前的思路 | [使用私人笔记](editor.md#notebook) |
| 找回上个月的一次自测，或者检查还在排队的任务 | [筛选提交历史](editor.md#submission-filters) |
| 想换一种题型，或找出重做时又出错的题 | [按题型和难度查看练习分布](editor.md#practice-coverage) |
| 找到上周改对的一道题，比较前后两份代码 | [练习日历](editor.md#practice-calendar) · [逐行对比](editor.md#source-diff) |
| 修改错解，挑选练习，了解 AI 能看到哪些信息 | [复查建议](coaching.md#review-steps) · [制订计划与继续练习](coaching.md#plan-progress) · [学习计划与辅导](coaching.md) |
| 分享成绩、写题解或报告题目错误 | [查找讨论和提问](community.md#find) · [反馈和审核](community.md#feedback) · [作品和榜单](sharing.md) |

## 部署和维护

- [选部署方式](deployment/README.md)时，先确认主机、权限、数据库和备份要求。若需要单卡评测与本地模型，直接看[完整站点示例](deployment/compose-postgres.md#full-site)。
- [构建发布包](deployment/releases.md#self-build)前先确认 Docker 存储方式。已有经典包时可[转换为 containerd 格式](deployment/releases.md#containerd-release)。
- 生成[学习月报](deployment/operations.md#learning-report)，查看回访、重复练习和投稿审核用时。
- 查看[队列和评测状态](deployment/operations.md)，或按[发布协调器手册](deployment/production.md)维护 HTTPS 站点。
- 核对[推荐版本与测试结果](acceptance-compose-postgres.md#current-package)、[GPU 站点升级和恢复](acceptance-gpu-site.md#public-command-success)以及[仍待现场验证的项目](requirements.md#remaining-gates)。

## 开发和出题

[贡献指南](../CONTRIBUTING.md) · [开发约定](../AGENTS.md) · [威胁模型](security.md) · [报告安全问题](../SECURITY.md) · [许可说明](../LICENSES.md)

- [内容规范](content.md)说明题目、教程、路径和组织题库的编写与发布流程。添加译文请参阅[界面与内容翻译](localization.md)。
- 题型规则分别见[标准输入输出](stdio-contract.md)、[类与 API](object-api-contract.md)、[机器学习](../judge/ml_protocol.md)、[科学计算](../judge/scientific_protocol.md)、[工具调用](agent-contract.md)和 [CUDA](cuda-contract.md)。

## 查一项功能的来历

| 想了解的问题 | 记录 |
| --- | --- |
| 需求是什么，已做到哪一步？ | [产品需求](../PRD.md) · [逐项进度](requirements.md) · [历次检查](history.md) |
| 为什么选这个方案，还有哪些考虑？ | [设计提案与决策索引](decisions.md) |
| 哪个版本在什么环境测过，结果如何？ | [验收索引](verification.md) · [变更日志](../CHANGELOG.md) · [早期开发记录](changelog-history.md) |
| 旧文档里的 A、F 和 G 等编号指什么？ | [开发阶段对照](plan.md) |
