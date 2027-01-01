# PraxiMesh 开发指南

用户当前的指令优先。开始前检查要修改的目录里是否还有更具体的指南。

[内容和界面](#内容和界面) · [部署和迁移](#部署和迁移) · [测试环境](#环境与验证) · [GPU 评测](#gpu-评测) · [提交约定](#文档与-git-提交)

## 开始工作

- 先确认工作目录、Git 分支、暂存区和已有改动，区分用户工作与本次任务。不要覆盖、清理或重新暂存无关改动。
- 阅读 [README](README.md)、[PRD](PRD.md) 和[需求追踪](docs/requirements.md)，再查看相关模块、测试及 RFC/ADR。以当前源码和实际结果为准，历史验收只证明其明确记录的版本与范围。
- 按 PRD 的完整范围核对进度。环境不足时注明缺少的条件，继续独立可做的工作。区分模拟测试、实测和计划中的验证，保留原定验收范围。
- 重大架构、内容、评测、安全、权限或部署变化先形成 RFC，决定后维护 ADR。索引在 [docs/README.md](docs/README.md)。

## 架构与实现边界

- 应用使用 Django、服务器模板和渐进交互。本地可用 SQLite，生产使用 PostgreSQL。沿用现有用户、稳定知识 ID、题目版本与进度，不为新题型复制独立产品。
- 内容校验与导入在 `core/content.py`。执行分派在 `judge/evaluator.py`。队列、租约与资源预约在 `core/queue.py`、`core/resources.py`。正式学习证据经 `core/result_evidence.py` 校验。
- Web 不执行学员代码，不接触 Docker socket。学员提交、参考解及错误变体只能通过已配置和验证的执行隔离运行，禁止宿主 `exec`、导入学员模块或普通容器回退。
- 评测端保留受保护的预期结果，不能信任 guest 或客户端自报的 verdict。区分用户错误、资源超限和平台故障。保持 Run、正式 Submit 和成绩证据的区别。
- GPU 的短事务在 `core/gpu_control.py` 先取得更新表锁，再按设备、任务顺序取行锁。不能让部署表锁插入后再升级心跳锁，也不延长原局部超时。旧候选清理仅对已核验的旧源码对缩短数据库等待，失败保留原轮次及任务，规则见 [ADR-084](docs/adr/084-gpu-control-table-lock-order.md)。
- GPU 领取任务时，`core/gpu_resources.py` 的查询窗口上限和 `started_at` 使用同一时刻。用 `tests/test_gpu_resources.py` 的两个 PostgreSQL 连接复现读取时钟与查询之间的提交，核对下一轮领取、原额度和租约。用 `tests/test_gpu_evidence.py` 检查旧数据的时间顺序。[故障记录](docs/acceptance-g4.md#claim-time)
- 新评测语义、驱动或资源规则应核对 `judge/sandbox.py` 中的策略摘要范围，补齐相应真实探针。不能伪造 receipt、复用不匹配的策略记录或绕过健康、租约、取消与资源门槛。
- 源码、草稿、笔记、计划和非公开社区内容默认私有。新增用户数据时同步处理跨账号访问、CSRF/POST、限流、显式公开与撤回、导出和删除。AI 只作可选辅助，不能写正式成绩。
- 成绩分享由 `showcase/services.py` 每次验证并投影公开字段。新增指标必须逐条重新确认，不能扩大旧 `metric_kind` 的公开范围。GPU 只比较同版本、同完整环境的已公开正确 Submit，以显示到 0.001 ms 的分数处理并列，不公开原始采样或设备详情。核对迁移的旧写入兼容、实际数据库权限、中英确认表单和撤回。规则见[分享指南](docs/sharing.md)。

<a id="内容迁移与发布"></a>

## 内容和界面

### 题目、项目和组织课程

- [加权拟合教程](docs/adr/170-weighted-fit.md)用五个固定的合成点解释已知标准差。沿用 `weighted-line-fit` 的题目版本和评测标准。用 `tests/test_fit_weights.py` 对照解析式与评测器，`scripts/browser_acceptance.py --interface` 核对七档相对误差、两种整体尺度、图中端点和离线课堂。旧包根据 `templates/learning/fit_lab.html` 选择检查。
- [项目进度](docs/adr/165-continue-projects.md)在 `projects/progress.py` 按项目指定的题目版本核对本人首次正式通过。目录、项目详情、成绩页和「我的学习」共用下一阶段的选择规则。用 `tests/test_projects.py` 检查共享阶段、题目改版、下线和账号隔离。用 `scripts/browser_acceptance.py --project` 和 `--mini-transformer` 核对先做集成题、命令行成绩、手机键盘和中英文继续入口。旧包按 `templates/projects/progress.html` 选择检查。
- [注意力权重示例](docs/acceptance-numpy-attention.md#weights)按教程 ID 和原文摘要启用。用 `tests/test_attention_lesson.py` 检查改版、撤回与旧包。用 `scripts/browser_acceptance.py --interface` 对照两键公式，核对键盘操作、分数平移、中英手机布局及无脚本练习入口。冻结包按清单中的 `templates/learning/attention_lab.html` 选择检查。
- [回归模型挑战](docs/challenges.md#first-regression)与统计教程共用 `templates/learning/gradient_lab.html`，分别按活动修订和教程原文的摘要启用。固定的两点示例仅供演示。用 `tests/test_regression_challenge.py` 检查旧活动、报名时间、版本和下线。用 `scripts/browser_acceptance.py --interface` 检查中英文滑块、六步更新与无脚本热身题。新增默认活动时核对 `scripts/compose_acceptance.py` 的初装数量。
- 路径页、「我的学习」和成绩页共用 `learning/paths.py`。按本人通过的当前练习版本计算进度，选读教程沿用内容摘要，保留自由跳题。改动时用 `tests/test_learning.py`、`tests/test_localization.py` 和 `tests/test_organizations.py` 检查改版、撤回、译文与多路径进度。用 `scripts/browser_acceptance.py --interface` 核对手机布局和键盘跳转，用 `--judge` 验证 Run、错解与正式通过。旧发布包只运行其归档中已有功能的检查。[路径进度规则](docs/adr/119-continue-learning-paths.md)
- 已发布题目、项目、课程和挑战使用不可变版本及固定摘要。修订追加版本。不改写旧数据来让历史成绩适配新规则。保持分类、依赖关系和学习路径相互独立。
- 练习、项目阶段、挑战任务和课程单元共用 `templates/problem_learning.html`。在 `localization/presentation.py` 由 `problem_knowledge()` 读取题目版本的概念 ID 和当前发布的直接前置。保留每条关系的来源，不按题目合并必要和建议两种含义。
  修改后用 `tests/test_pinned_examples.py`、`tests/test_organizations.py` 检查改版、跨包撤回、译文和私有课程权限，再用 `scripts/browser_acceptance.py --interface` 检查中英文键盘导航与手机布局。[前置知识决策](docs/adr/118-exercise-prerequisites.md)
- 项目阶段、挑战任务和组织课程单元通过 `localized_problem_statement()` 读取固定版本，和练习页共用公开样例与评分模板。新增题型时用 `tests/test_pinned_examples.py` 检查各入口、语言、归档及撤回，保留课程成员权限。Practice 的工程项目筛选按当前公开修订的题目版本匹配，变更时核对改版、撤回和共享阶段。
  用 `scripts/browser_acceptance.py --project` 核对本人已通过的筛选、四个阶段的真实成绩链接、重复提交和另一账号的进度。[项目验收](projects/README.md#check-the-complete-learner-journey)
- 浏览题卡使用 `localized_problem(..., summary_only=True)` 读取该版本的公开元数据与译文。目录和学习路径渲染不构造执行样例。题目详情、内容发布和正式评测继续执行各自的完整校验。相关改动检查中英搜索、资源筛选以及真实 HTTPS 并发浏览。
- 题库的[评测状态](docs/adr/153-practice-readiness.md)按请求核对普通 CPU、NumPy 和 CUDA，保留原有的环境兼容性筛选。用 `tests/test_practice_readiness.py` 对照题目页、心跳过期和查询次数。用 `scripts/browser_acceptance.py --interface` 和 `--judge` 核对中英文筛选、保留搜索词及真实暂停和恢复。冻结包按清单中的 `templates/practice_results.html` 选择检查。
- [公开页面计时](docs/deployment/operations.md#catalog-timing)使用 `scripts/measure_catalog.py`，与 HTTPS 验收共用 `scripts/latency.py`。保持目录计时只依赖标准库。改动默认题库、分页或示例项目时核对路径和两种语言的页面标记。用 `tests/test_measure_catalog.py` 检查热身、分位数和错误退出，再在自己的临时站点运行默认一轮。修改公共统计代码时，另查 `tests/test_production_capacity.py` 与 `tests/test_ci_diagnostics.py` 中的计时和失败位置。浏览延迟和提交耗时分别记录。
- 新题提供独立题意、目标、约束、公开样例、受保护测试、参考实现、针对性错解、来源和授权信息。静态校验后须实际运行参考实现与错解。官方 CPU 题使用通过启动检查的 WASI 运行包，CUDA 题使用独占显卡上的普通评测接口。[内容规范与复验命令](docs/content.md#reference-review)
- 组织投稿的检索、撤回和私有成绩用 `scripts/browser_organizations.py` 验证。`--local` 覆盖关闭评测的站点，冻结镜像验收另核对同一投稿题上的公开 Run、错解、参考实现及撤回后的原代码。跨包知识链接按当前已发布的 ID 和类型解析。
  用 `tests/test_organizations.py` 检查上游撤回、重新发布和类型变更后的筛选、路径与阅读记录。[组织投稿验收](docs/content.md#组织投稿的题库)
- 题库、学习记录和辅导页按题目关联知识点明确声明的 `domains` 统计领域。调整时用数值计算专属的梯形积分和跨领域的向量点积核对题数及正式成绩。
- [学习计划](docs/adr/171-plan-progress.md)在 `coaching/plans.py` 为每个有题可选的目标保留位置。`coaching/plan_progress.py` 按创建时间、本人和题目版本核对正式提交。选题参考最近 500 次记录，当前计划的进度不受这段窗口限制。关闭的计划只回看原题单。用 `tests/test_plan_progress.py` 核对多目标、改版、跳过和跨账号访问，用 `scripts/browser_acceptance.py --numpy` 检查筛选、键盘操作、成绩页和手机布局。冻结包按 `templates/coaching/plan_progress.html` 启用 `BROWSER_PLAN_PROGRESS`。
- 辅导页的[练习回顾](docs/adr/128-practice-review.md)在 `coaching/evidence.py` 先选本人最近 500 次已完成的正式提交，再核对成绩、按版本归组和筛选。与只看当前版本的练习进度分开。修改时用 `tests/test_coaching_review.py` 检查上限、题目改版和译文撤回，用 `scripts/browser_acceptance.py --judge` 对照同版本先通过再失败的两份成绩。冻结包根据 `templates/coaching/subject_option.html` 选择对应的浏览器检查。
- [题库收藏](docs/adr/182-practice-bookmarks.md)跟随题目 ID，草稿和通过记录跟随版本。用 `tests/test_practice_bookmarks.py` 检查组合筛选、跨账号提交、翻页和译文撤回。用 `scripts/browser_acceptance.py --interface` 和 `--judge` 检查收藏确认丢失、重试、撤销输入与无脚本页面。旧包按 `templates/learning/bookmark_control.html` 启用 `BROWSER_INLINE_BOOKMARK`。
- [笔记检索](docs/adr/180-notebook-search.md)在 `learning/notebook.py` 限定本人，题目按稳定 ID 查找，显示当时的版本。搜索词和带条件的翻页只走 POST。用 `tests/test_notebook.py` 核对换版、下线、CSRF、账号隔离和译文查询次数。用 `scripts/browser_acceptance.py --interface` 检查新标签页、撤销、手机排版和无脚本搜索。冻结包按 `templates/learning/note_search.html` 选择检查。
- [全站月报](docs/adr/189-learning-report.md)只供维护者通过 `learning_report` 读取。`learning/report.py` 用 `is_formal_evidence()` 验证正式成绩。个人页面仍用 `evidence_jobs(user)` 限定账号。用 `tests/test_learning_report.py` 在 SQLite 和 PostgreSQL 检查查询字段、跨月回访、同版改对、当前路径和重新送审，月报不能包含学员标识、源码或反馈正文。
- [练习日历](docs/adr/177-practice-calendar.md)在 `learning/activity.py` 按本人和 UTC 完成月份核验正式成绩，只有当月同版的先错后对才能配对。用 `tests/test_practice_calendar.py` 检查跨日、改版、翻页和账号隔离，用 `scripts/browser_acceptance.py --numpy` 核对真实提交、中英文键盘操作和手机上的代码对比。冻结包按 `templates/learning/activity.html` 选择检查。
- [练习分布](docs/adr/194-practice-coverage.md)在 `learning/coverage.py` 对同一批当前题卡分组。最近通过与最近未通过时间相等时不推断先后。用 `tests/test_practice_coverage.py` 检查同版去重、改版、跨账号和翻页。用 `scripts/browser_acceptance.py --interface` 检查无脚本键盘和中英窄屏，用 `--judge` 检查 NumPy 改对、Python 重做未通过与两份代码的顺序，用 `--custom-cases` 核对自测不计入练习进度。冻结包按 `templates/learning/coverage.html` 启用 `BROWSER_PRACTICE_COVERAGE`。
- 个人学习统计和逐题记录共用 `learning/evidence.py`。用 `tests/test_learning.py`、`tests/test_localization.py` 检查当前版本、重复通过、答错、撤回、翻页与跨账号隔离。保留批量读取的标题和逐条校验的正式成绩。浏览器检查用 `scripts/browser_acceptance.py --judge`，冻结包按清单中是否有 `templates/learning/progress.html` 选择相应流程。[进度规则](docs/adr/122-practice-records-by-subject.md)

### 导入和发布题库

- [从像素到边缘](docs/image-edges.md)用 3 × 3 核做互相关，保留权重方向、正负号和不完整小块。用 `tests/test_image_edges.py` 独立核对平移、分块和方向差分，再在[隔离环境](docs/content.md#image-edges-review)验证四份参考解和 26 份错解。运行 `scripts/browser_acceptance.py --image-edges`，另加 `--extend-lessons` 检查已有安装。用 `--interface` 核对离线改图、菱形标记、撤销和互动教程翻页。旧包按 `templates/learning/pixels_lab.html` 选择检查。
- [探测车实验](docs/rover.md)按剩余天数做决策，固定策略和逐日选择共用转移规则。用 `tests/test_rover.py` 的概率流和分数递归核对答案，在 [WASI](docs/content.md#rover-review) 里检查参考解和 20 份错解。`scripts/browser_acceptance.py --rover --extend-lessons` 检查旧题库增补、中英文实验和跳题进度。`--interface` 另查离线课堂。旧包按 `templates/learning/rover_lab.html` 判断是否包含实验。
- [虚拟内存](docs/virtual-memory.md)的分页实验按同一串页号并排回放 FIFO 和 LRU。用 `tests/test_virtual_memory.py` 检查地址拆分、换页顺序和脏页写回，用[真实 WASI](docs/content.md#paging-review)检查三份参考解和 18 份错解。`scripts/browser_acceptance.py --virtual-memory --extend-lessons` 检查原目录增补、中英回放和三道题的进度。`--interface` 另查离线课堂与练习手册。冻结包按 `templates/learning/paging_lab.html` 选择检查。
- [HTTP 便签服务](docs/http-notes.md)的集成题使用已有对象评测。用 `tests/test_http_notes.py` 按写入历史独立核对响应，再在[真实 WASI](docs/content.md#http-notes-review)下验证四份参考解和 20 份错解。`scripts/browser_acceptance.py --http-notes --extend-lessons` 检查原目录增补、双语冲突演示和四阶段进度。`--interface` 另查离线版和题库跨页项目筛选。冻结包按 `templates/learning/notes_lab.html` 判断是否包含该课程。
- [Mini Git](docs/mini-git.md) 用 `content/candidates/mini-git.json` 和配套英文包。用 `tests/test_mini_git.py` 按路径倒查每次暂存和提交，再用[真实 WASI](docs/content.md#reference-review)核对四份参考解和 19 份错解。用 `scripts/browser_acceptance.py --mini-git --extend-lessons` 检查已有题库、跳题和两处进度。`--interface` 还会离线检查暂存区演示。空文件和删除必须能区分，未提交的编辑不进入合并预览。

- [手写 Mini Transformer](docs/mini-transformer.md)的四题同时属于学习路径和固定版本项目。修改时用 `tests/test_mini_transformer.py` 独立核对数值，在 WASI 中逐次传递真实缓存。用 `tests/test_decoder_project.py` 和 `tests/test_lesson_packs.py` 检查增补、改版、项目撤回、译文和旧成绩。课程与项目必须同时发布或同时回滚。
  用 `scripts/browser_acceptance.py --mini-transformer` 检查从最后一题开始时的四份成绩。加 `--extend-lessons` 从原有 29 题和传感器项目开始。`--interface` 对照站内及离线的因果掩码，检查新站的三个项目筛选。旧发布包沿用清单中已有内容的检查。[评测范围](docs/content.md#decoder-review)
- [双光子质量谱](docs/diphoton.md)的样本在 `static/diphoton-pairs-v1.csv`，每行一个合成事例。用 `tests/test_diphoton.py` 核对四动量、分箱边界、计数误差和数据下载。沿用点积题热身。用 `scripts/browser_acceptance.py --diphoton` 走新站学习路径，增加 `--extend-lessons` 核对旧站增补。互动图按质量密度画柱子，面积与计数成正比。用 `--interface` 检查离线下载和十种信号区。

- [小型神经网络](docs/tiny-network.md)复用原来的 `gradient-step` 热身。用 `tests/test_tiny_network.py` 核对固定激活状态下的逐参数导数，在 WASI 中运行三份参考解和十份错解。修改 `static/xor-lab.js` 或异或教程后，用 `scripts/browser_acceptance.py --tiny-network` 检查两组输出权重、四种输入和报名之前的成绩。加 `--extend-lessons` 验证在旧目录单独增补。[题库证据](docs/content.md#network-review)
- [增量发布](docs/deployment/README.md#add-lessons)由 `core/lesson_packs.py` 选择已核对的内容。只新增缺少的 ID，沿用发布锁和原角色。用 `tests/test_lesson_packs.py` 覆盖预览无写入、同名改版、下线、组织归属、译文和整批回滚。用 `scripts/postgres_tests.py` 复查并发与 `tests/test_compose_bootstrap_postgres.py` 中的现有安装。用 `scripts/browser_acceptance.py --observatory --extend-lessons` 从旧目录开始验证练习和挑战。
- [观测站里的动态规划](docs/observatory.md)使用 `content/candidates/observatory.json` 和配套英文包。`tests/test_observatory.py` 用子集枚举、路线枚举和大用例的闭式结果核对答案。修改时用[真实 WASI](docs/content.md#reference-review)检查参考解和九份典型错解，再跑 `scripts/browser_acceptance.py --observatory`，核对中英文、手机布局、跳题、正式进度与游客隔离。已有安装保留原来的题目和路径。
  互动地图由 `learning/interactive.py` 按教程 ID 和原文摘要选择。修改 `static/route-map.js` 时核对示例、最优路线的并列与封路、键盘导航和无脚本阅读。题库文件不携带页面脚本。
- 默认目录新增题目时，把核对过的题目 ID 和版本摘要加入 `tests/test_compose_bootstrap_postgres.py` 的 `reviewed_problem_digests()`。先跑普通测试核对目录，再用 `scripts/postgres_tests.py` 验证全新安装和中断恢复后的实际发布版本。
- 双账号 CUDA 验收的[中断恢复](docs/deployment/gpu.md#cuda-practice-resume)只处理已记录 ID 的 API 任务。先核对站点、原目录锁和两个账号的导出，再按原 ID 读取并验证成绩。保留旧请求键，未知写入不得自动重发。用 `tests/test_gpu_content_acceptance.py` 验证拒绝场景，在独立单卡站对照中断前后的真实任务编号和总数。
- 在独立单卡站点用[双账号验收](docs/deployment/gpu.md#cuda-practice)检查默认目录的两道 CUDA 题。运行 `tests/browser_cuda_practice.py` 后核对 13 次真实评测、私有导出、中英文进度和原生表单的字节上限。若中途退出，保留原任务并限制测试账号文件的访问。比较两种矩阵实现时另跑 `tests/browser_cuda_optimization.py --check-submission-editor`。验证网页重试时加 `--check-editor-retry`，核对直接累加内核的两次确认对应同一任务、个人导出中只有两份正式成绩，以及每份的 GPU 额度。旧包没有超时处理时省略此选项。
- CUDA 内容校验复用 `judge/gpu_contract.py`，不能放宽 CPU schema 或加入 CPU 分派。`content/candidates/` 只存候选新增内容。`content_compose` 生成完整包但不发布、不覆盖 ID。参考解/错解的真实检查使用 [GPU 指南](docs/deployment/gpu.md#cuda-content)中的正常 API 验收入口，只针对独立测试站点和合成账号。观察超时保留请求键、任务和站点，不把协议替身或静态校验当作硬件通过。
- 矩阵参考值的点积只在同一用例中复用。修改时用 `tests/test_gpu_contract.py` 对照逐项单精度运算的字节结果，包含非方阵、重复行列、正负零和预期值损坏。重建 GPU 镜像后重新验证执行摘要、自检和真实矩阵评测。[精度与性能](docs/adr/130-cuda-matrix-validation.md)
- 默认示例目录由 `core.content.load_catalog()` 组合，并校验真实内容验收时的完整摘要。保留 CPU 基础包和原 CUDA 评审输入供历史夹具及镜像核验。发布新内容先复核版本、可见性、硬件结果与摘要。显式包路径继续表示完整目录，见 [ADR-099](docs/adr/099-reviewed-default-catalog.md)。
- `content_import` 是发布动作，会撤回官方全量包中缺失的内容。只在新建或明确授权的数据库导入示例包。应用升级默认保留现有目录。不自动覆盖维护者或组织的内容。

### 翻译、搜索与知识导航

- [离线题面](docs/adr/187-handbook-examples.md)和站点共用 `translated_public_problem()`、样例和评分模板。手册直接下载的源文件取自起始代码。用 `tests/test_practice_book.py` 逐题核对 UTF-8 原文和公开用例，再用 `scripts/browser_acceptance.py --interface` 检查三种扩展名、无脚本下载、题目筛选和手机布局。
- [中英文练习手册](docs/concept-map.md#practice-book)由 `practice_book` 生成，复用知识图的公开字段和课堂渲染。[离线路径](docs/adr/185-offline-paths.md)沿用发布顺序，默认不生成站点链接。用 `tests/test_practice_book.py` 核对每一步、共享练习、译文修订和文件保护。用 `scripts/browser_acceptance.py --interface` 检查筛选后的跳转、语言切换、键盘和无脚本阅读。新增路径、练习或互动课后同步核对 `tests/browser_practice_book.py` 中的数量。
- `concept_preview` 复用在线知识图的分层、卡片和连线。限制导出字段，译文同时核对修订和源摘要。用 `tests/test_concept_preview.py` 检查内容覆盖、转义、文件保护和无数据库生成。`scripts/browser_acceptance.py --interface` 在建库前打开中英文离线文件，验证断网、后退、键盘和无脚本阅读。
- [知识图](docs/adr/173-concept-map.md)在 `learning/concept_map.py` 复用 `graph()` 过滤后的公开关系和 `problem_cards()` 的当前版本统计。只用必要前置分层，保留跨层的直接边。用 `tests/test_concept_map.py` 核对改版、跨账号、下线和缺译。`scripts/browser_acceptance.py --interface` 核对两种语言、连线、缩窄后回到文字、无脚本跳转和题面新标签页。`--numpy` 用真实提交核对进度及预选目标。冻结包用 `templates/learning/concept_map.html` 判断能否运行这些检查。

- [下载互动教程](docs/adr/167-download-lessons.md)只取当前公开的准确版本。列表复用 Learn 搜索结果，单篇在读取个人进度前返回。两种下载和命令行共用 `learning/offline.py`。用 `tests/test_download_lessons.py` 和 `tests/test_lesson_preview.py` 检查筛选、换版、撤回、转义和隐私。用 `scripts/browser_acceptance.py --interface` 验证实际下载，断网后分别操作示例和展开教程。旧包按 `learning/offline.py` 选择检查。
- [互动教程](docs/interactive.md)的入口、筛选和正文共用 `learning/interactive.py` 中的教程 ID 和摘要。更新示例时用 `tests/test_interactive_discovery.py` 检查部分目录、改版和撤回，再用 `scripts/browser_acceptance.py --interface` 检查中英文筛选和键盘跳转。普通教程仍包含所有互动教程。
- [反向传播实验](docs/tiny-network.md#batch)按本次所选的样本数计算平均损失。用 `tests/test_backward_lesson.py` 核对知识点译文撤回和页面顺序。用 `scripts/browser_acceptance.py --interface` 检查单个样本、整批、学习率、梯度和下一题。冻结包按 `templates/learning/backward_lab.html` 选择检查。
- [离线课堂](docs/interactive.md#offline)只读取源码自带的教程，模板和静态资源来自应用。维护 `lesson_preview` 时用 `tests/test_lesson_preview.py` 检查版本、文本转义、输出文件保护和无数据库运行。上述浏览器命令会在建库前断网打开两份 HTML。新增示例时同步核对离线目录、操作和站内筛选结果。

- [示例项目和挑战](docs/localization.md#activity-text)的英文说明在 `content/activities-en.json`，由 `localization/activities.py` 按完整修订匹配。更新示例时保留历史译文。用 `tests/test_activity_translations.py` 核对摘要、阶段和任务 ID、同名活动、历史报名与题目译文撤回。用 `scripts/browser_acceptance.py --interface` 检查中英筛选和手机页面，`--project` 核对四阶段成绩。冻结包按清单里是否有翻译文件选择检查。
- 手机导航的「更多」用原生 `details` 展开。语言脚本还没到时就应能操作，关闭 JavaScript 时保留全部链接。`static/app.js` 处理 Escape 和窗口宽度变化时的焦点。用 `scripts/browser_acceptance.py --interface` 核对中英文、游客与登录状态，比较脚本载入前后页头的高度。

- 界面字符串使用 Django 翻译，维护 `.po` 和编译后的 `.mo`。内容译文绑定准确的源版本。缺少译文明确回退，不能借用另一版本文本。
- 官方目录的新增译文按原始片段分包，保留已发布的翻译修订。验证默认完整目录和显式选择的旧内容包。已有安装补译文使用[独立翻译导入](docs/deployment/README.md#catalog-translations)，检查源摘要、历史成绩、错误回滚与重复导入。
- Learn 和 Practice 的中英检索只读已发布的当前知识快照与题目版本。最新译文撤回后，其关键词及标签也须撤回。原文与译文可以有不同数量的标签，按实际文本匹配。用 `scripts/browser_acceptance.py --interface` 核对组合筛选、翻页和切换语言。
- 知识页的关联练习按实际题目语言展示，保持难度/语言列对齐。缺译提示放在与该页标题相同的容器中。`browser_acceptance.py --interface` 在新默认目录验证 CUDA 路径和 JavaScript 练习，历史冻结站点只执行其版本已有的检查。

### 编辑器和页面布局

- Learn 和 Practice 共用 `.filters`。改动筛选栏或默认译文时，用 `scripts/browser_acceptance.py --interface` 检查中英文搜索提示和默认选项是否放得下。核对同排控件的上下边缘，包含刚好排成两列的 361 像素窗口。测量方法见[筛选栏检查](docs/acceptance-editor.md#filter-size)。

- 练习页题面默认占 30%，最窄 320 像素。同步核对 CSS 的无脚本布局和 `static/workspace.js` 的默认值。按[实际可见范围](docs/acceptance-editor.md#writing-space)计算行数，在 1366 × 768 下检查带三位行号的 88 列和 94 列代码。手机点「写代码」后，跳转栏应随题面滚走，工具栏能直接返回题面。分别在普通和放大模式下检查软键盘、光标与操作按钮。
- 题面与编辑器的分栏在 `templates/problem.html`、`static/app.css` 和 `static/workspace.js`。调整布局时保留同一编辑器实例。改动短窗口的工具栏或导航时，核对 `static/app.js` 的菜单断点和窗口变高、变矮时的键盘焦点。用 `scripts/browser_acceptance.py --interface` 和 `--judge` 运行 `tests/browser_workspace.py`，分别核对评测关闭与开放时的实际代码区、提交按钮、拖动与键盘调宽、放大还原、自动折行、撤销和无脚本输入。包含 900 × 540 的英文 CUDA 题和 1093 × 535 的中文长代码。[布局决策](docs/adr/129-practice-workspace.md)
- 短屏用长代码检查两种操作。写到文件末尾时缩短窗口，光标应立即可见。手动滚回文件开头再缩短窗口，应留在原处。浏览器里模拟软键盘时，分别检查整个窗口和仅 `visualViewport` 变矮的情况，另测页面缩放。[触屏检查](docs/acceptance-editor.md#short-viewport)
- 练习页在窗口宽度不足 1200 像素时使用「更多」导航，其他页面沿用手机断点。修改时一起核对 `static/app.js` 的键盘焦点切换和 `static/app.css` 的显示条件。用英文 CUDA 题检查 900 × 720 下的工具栏、字节数、额度、评测提示和底部按钮。窄屏放大后仍要能查看字节数、操作按钮和实际错误。短按钮的无障碍名称保留完整动作。

- 编辑器源码在 `frontend/`，按 [编辑器指南](docs/editor.md)更新 npm 锁文件、预构建静态资源和许可证。不能只改源码而遗留旧 bundle。保留 textarea 回退、私有草稿、异步修订保护及 CSP nonce，分析工具不得执行源码或外发代码。题目页重查评测状态复用当前题目版本的准入判断，只读取版本与可用性，保留未保存代码。从提交打开编辑器时，按登录者和当前发布版本读取原代码，GET 保留现有草稿。
  用 `scripts/browser_acceptance.py --numpy` 验证真实暂停与恢复，`--gpu-results` 验证提交与草稿切换。界面改动用 `scripts/browser_acceptance.py --interface` 验证中英、多种宽度、键盘操作与失败回退。变更报告路径时，在新克隆中分别验证默认目录和 `BROWSER_ARTIFACTS` 指定的外部目录。
- 标题、列表、表单与选项须共用页面边距。无独立页头的内容页继承 `workspace_base.html`。带 `.page-heading` 的正文使用 `.section.compact`，避免正文直接落在无边距的 main 下。布局检查应比较正文和标题的实际起点，并包含 320 像素手机页、多行标题及两种 Django 复选框结构，不能只检查横向溢出。账号说明、长笔记、连续卡片和令牌选项也要覆盖。比较栅格容器时计入其内边距，卡片间距规则不能改变多列布局。表格、卡片之后的下一节标题须留出间距，检查实际上下边界，不能仅凭左右对齐判定排版正常。
- CUDA 编辑器在构建时扩展锁定的 Lezer C++ 语法，保留上游字符串/注释解析与独立生成的 token ID。不得靠删除或改写用户文本消除误报。结构提示不能代替 NVRTC。
  修改后运行 `npm run test:editor` 及 `scripts/browser_acceptance.py --gpu-results`。后者只操作自有临时数据库，不执行 GPU。题库 CPU 调用单位与 GPU 整卡秒数分别筛选。公开 `.cu` 包不得走本地 WASI 或宿主执行回退。

- [选题下载](docs/adr/183-exercise-pack.md)按 Practice 当前页签名并核对版本。`practice_api/packs.py` 与公开 API 共用题目数据，解法文件只放起始代码。用 `tests/test_exercise_pack.py` 对照全部题型的公开字段、命令行读取、收藏筛选、跨账号和改版。`scripts/browser_acceptance.py --interface` 检查翻页后选题、中英文、键盘、无脚本与离线阅读。
- [公开讨论](docs/adr/186-community-discovery.md)在 `community/discovery.py` 从 `public_posts()` 查找。版本菜单只列当前版和有公开文章的旧版。待审评论不改变「等待回复」。用 `tests/test_public_discussions.py` 检查题名翻译撤回、未公开内容、分页和查询数，并在 PostgreSQL 上复查。用 `scripts/browser_acceptance.py` 验证新标签页、提问和回复审核，另用 `tests/browser_problem_feedback.py` 核对反馈入口。旧包按 `templates/community/exercise_ref.html` 选择 `BROWSER_PUBLIC_DISCUSSIONS`。

- [文件导入与导出](docs/adr/175-editor-files.md)由 `frontend/editor-files.js` 在浏览器里完成。保持公开包的 JSON 原文和版本检查，预览过期时保留编辑区内容。用 `npm run test:editor`、`scripts/browser_acceptance.py --interface` 和 `--project` 检查中英文、撤销、手机预览及下载后的本地运行与正式提交。旧包按 `templates/editor_files.html` 选择检查。

### 源码长度、提交和历史记录

- [提交历史筛选](docs/adr/195-submission-filters.md)在 `core/submission_history.py` 按所属账号和 UTC 提交月份查询。保留自测、样例、旧版记录与等待超时提示。筛选不影响最近草稿和正式进度。用 `tests/test_submission_filters.py` 在 SQLite 和 PostgreSQL 检查月界、并列时间、翻页、译文和账号隔离。用 `scripts/browser_acceptance.py --custom-cases` 对照个人导出，核对中英文无脚本筛选和手机布局。

- 从正式错解进入的[复查建议](docs/adr/169-review-next-step.md)在 `coaching/review_steps.py`。与练习回顾共用 `recent_versions()`，成绩页和复查页共用 `safe_result()` 与公开样例投影。用 `tests/test_review_steps.py` 核对同版通过、前置题改版、跨账号访问、译文撤回和原草稿。用 `scripts/browser_acceptance.py --numpy` 检查形状差异、热身题、对比和重新编辑。旧包按 `templates/coaching/review_steps.html` 选择检查。
- [网页自测](docs/adr/193-web-cases.md)只从题目版本读取程序入口和评测规则。`judge/custom_cases.py` 在入队、执行和读取时检查一组私有输入。用 `tests/test_custom_cases.py` 覆盖八类 CPU 题、额度、跨账号、重试、导出与删号。用 `scripts/browser_acceptance.py --custom-cases` 在真实 NumPy 运行包上核对改错预期、丢失响应后重试、中英文和无脚本手机表单。普通 Run 和正式 Submit 不能使用自测数据。改动 `core.0007` 的升级检查时核对旧版写入和冻结清单，见[检查记录](docs/acceptance-editor.md#custom-case)。
- [安装包里的网页自测](docs/deployment/releases.md#private-cases)由 `scripts/release_acceptance.py` 按包内的 `templates/self_test.html` 和本次 WASI 启动回执选择。用 `tests/test_release_self_tests.py` 检查旧包、NumPy 支持、任务数和删号结果。历史记录的筛选检查还要求包中有 `templates/submission_filters.html`。更新浏览器流程时，用实际导入的镜像复核 `private_case_journey`。
- [矩阵首处差异](docs/adr/190-matrix-feedback.md)沿用 `judge/evaluator.py` 的公开比较。`judge/numpy_arrays.py` 读取原题版本，校验单个数值、下标和最大误差。用 `tests/test_matrix_feedback.py` 核对两种容差、首处错误与最大误差的位置、隐藏用例、题目下线和普通函数题。重新运行 CPU 隔离检查后，用 `scripts/browser_acceptance.py --numpy` 对照编辑器、成绩页、无脚本手机复查、API、导出及本地自测。旧包按 `templates/answer_matrix.html` 启用 `BROWSER_MATRIX_FEEDBACK`。
- [做题页的样例结果](docs/adr/166-run-in-editor.md)只读取本人已确认的 Run。与完整成绩页共用 `safe_result()`、`localized_public_cases()` 和 `templates/answer_difference.html`。用 `tests/test_run_feedback.py` 检查跨账号、正式提交、题目撤回和公开字段。用 `scripts/browser_acceptance.py --judge` 验证刷新原任务、交错返回、继续输入、撤销和手机布局。冻结包按 `templates/run_feedback.html` 选择是否先在编辑器里查看结果。
- [私有代码对比](docs/adr/156-submission-source-comparison.md)在 `core/submission_history.py` 按本人和固定版本取两份记录。历史列表不读源码。改动 `core/source_diff.py` 时，用 `tests/test_source_diff.py` 检查换行、空白、行号、长文件、跨账号和旧版。用 `scripts/browser_acceptance.py --judge` 检查正式通过后再次答错的对比与重新编辑，用 `--gpu-results` 检查合成计时页的入口。冻结包按清单中的 `templates/source_diff.html` 选择检查。
- [继续上次练习](docs/adr/154-resume-drafts.md)和题库的未完成草稿共用 `core/drafts.py` 的 `attach_current_drafts()`。只读当前发布版本的草稿元数据，沿用正式成绩判断。用 `tests/test_continue_drafts.py` 核对空草稿、改版、撤回和跨账号访问。浏览器用 `scripts/browser_acceptance.py --interface` 检查手机与无脚本输入，用 `--judge` 跟踪运行、错解和正式通过。旧包按清单中的 `templates/continue_draft.html` 选择检查。
- 题目页的[评测状态重查](docs/editor.md#recheck)在 `templates/problem_readiness.html` 和 `static/app.js`。游客和登录用户共用公开 GET，保留输入、撤销记录和登录边界。用 `tests/test_guest_draft.py` 和 `tests/test_acceptance_harness.py` 核对匿名表单及按发布清单选择的检查，用 `scripts/browser_acceptance.py --interface` 检查断线、改版和无脚本新标签页，用 `--judge` 在真实 NumPy 暂停和恢复时验证两种身份。
- 游客登录后保存草稿在 `core/views.py` 的 `guest_draft` 和 `static/app.js`。账号确认的 GET 不读草稿内容。首次 POST 也要校验账号和题目版本，再复用原草稿冲突、限流和长度规则。用 `tests/test_guest_draft.py` 检查跨账号、改版和撤回，用 `scripts/browser_acceptance.py --interface` 和 `--judge` 检查新标签页登录、注册、超时重试和正式提交。冻结包按 `templates/guest_draft.html` 选择浏览器流程。[决定和隐私边界](docs/adr/150-guest-editor-login.md)
- 编辑器的 15 秒超时覆盖响应头和 JSON 正文。保留输入、撤销和请求键，不能自动重发、取消已入队的评测或用迟到的回复更新页面。用 `scripts/browser_acceptance.py --interface` 和 `--judge` 核对草稿、评测和按钮状态。冻结包按清单中的 `tests/browser_editor_timeout.py` 选择检查。[等待提交确认](docs/adr/145-editor-submission-retry.md)
- 网页提交在 `core/editor_submissions.py` 复用 `SubmissionRequest`。保留原 API 的请求摘要和旧表单行为。重试已送达的请求时不得重新入队、改写草稿或预留额度。用 `tests/test_editor_retry.py` 和 PostgreSQL 上的 `tests/test_gpu_admission_postgres.py` 检查并发、回滚与受限角色。用 `scripts/browser_acceptance.py --judge` 检查丢失响应后重试、继续输入、额度显示和私有导出。冻结包按清单中是否含 `core/editor_submissions.py` 选择检查。[重试规则](docs/adr/145-editor-submission-retry.md)
- 本人成绩页的排队、处理和总用时由 `core/submission_history.py` 根据任务时间戳计算。保留用例耗时和 CUDA 分数的原含义。用 `tests/test_submission_timing.py` 检查旧数据、时钟倒退和权限，再用[HTTPS 验收](docs/deployment/validation.md#capacity)对照数据库和页面，用 `scripts/browser_acceptance.py --gpu-results` 核对合成成绩的手机布局。[计时规则](docs/adr/143-submission-timing.md)
- 网页草稿在 `core/drafts.py` 核对。保留原生表单的初始标记，异步保存成功后更新标记并保留请求期间的新输入。评测准入、任务和草稿写入共用事务。用 `tests/test_draft_conflicts.py` 在 PostgreSQL 验证两个并发写入者，再用 `scripts/browser_acceptance.py --interface` 和 `--judge` 检查两处编辑、显式替换、暂停恢复及无脚本操作。[冲突规则](docs/adr/142-draft-conflicts.md)
- 带 `source_line_endings=lf` 的网页表单先恢复文本框换行。编辑器、分析 worker、格式化结果和 Django 均按 20,000 个 Unicode 码点校验。原生表单使用 multipart。
  用含非 BMP 字符的 CLI 提交核对成绩页编辑、普通表单、超限后修正及私有导出，保留旧客户端的原始字节。[跨端编辑检查](docs/acceptance-editor.md#unicode-source) 浏览器验收使用 `scripts/browser_acceptance.py --judge --interface`。CUDA 编译、准入与本地工具共用 `judge.gpu_contract.valid_source()` 的 20,000 个 UTF-8 字节上限。核对多字节文本、历史请求键、拒绝后的私人草稿和额度，并在单卡上验证合法边界的正式成绩。[行尾与长度](docs/acceptance-editor.md#multiline-limit) · [CUDA 字节限制](docs/acceptance-editor.md#cuda-source-bytes)
- [多题自测](docs/local-practice.md#batch-test)使用 `scripts/practice.py test`。先读完用户列出的目录，再通过已核验的 WASI 运行包逐题检查。单题输出和 `--cases` 保持原样。用 `tests/test_exercise_pack.py` 检查无效输入、CUDA 排除、Python 错解后继续 JavaScript 与返回码。用 `scripts/browser_acceptance.py --interface` 检查离线命令里的目录和手机显示。
- [终端简报](docs/adr/192-practice-explain.md)与 JSON 共用 `scripts/practice.py` 的 `_run_examples()`。只按这次已经读入的样例和实际结果解释差异。用 `tests/test_practice_report.py` 核对中英文、控制字符、用例顺序和退出码，再用真实 WASI 检查自定义用例、两种语言混合自测、矩阵和三类专业题。改动输出时保留原来的 JSON 格式。
- [本地自定义用例](docs/local-practice.md#custom-cases)只由 `practice.py test --cases` 读取。`copy-cases` 只把原包公开样例写入新文件。先验证原包，再沿用题型、比较方法和 WASI 隔离。`tests/test_practice_cases.py` 覆盖八类 CPU 题的数据格式与错误处理。`scripts/browser_acceptance.py --project` 检查三份解法从自测切回公开样例、正式提交和私有导出。旧包按 `tests/test_practice_cases.py` 选择检查。
- 本地工具的提交请求使用 UTF-8 JSON。修改 `scripts/practice.py` 的传输时，用 `tests/test_practice_cli.py` 核对达到字符上限的实际请求字节，再用 `tests/browser_practice.py` 核对本地公开样例、正式成绩、幂等重试与私有导出的原文。[本地练习指南](docs/local-practice.md)
- 提交结果页在 `static/app.js` 查询原任务。自动读取和手动刷新均使用 GET。修改时用 `scripts/browser_acceptance.py --gpu-results` 检查中英界面的断线恢复、连续失败、会话过期和关闭 JavaScript 后的刷新。
- 公开样例的差异由 `judge/evaluator.py` 和 `judge/object_api.py` 在判错后生成。`core/answer_feedback.py` 只按该次提交的版本、模式和停止位置核对公开行。网页、API 和个人导出使用同一份结果。修改时运行 `tests/test_answer_feedback.py`，在完成隔离自检后运行 `tests/test_answer_feedback_wasi.py`，再用 `scripts/browser_acceptance.py --judge` 核对中英文对照、键盘操作和返回编辑器。旧发布包按清单中的 `templates/answer_feedback.html` 选择相应检查。[差异提示规则](docs/adr/136-public-answer-feedback.md)
- 本题历史在 `core/submission_history.py` 按本人和题目读取。CUDA 私有比较须逐份核对正式成绩、固定版本及完整环境。比较和翻页保持只读，复用成绩页的 0.001 ms 精度。逐批计时保留原始顺序，两列用同一刻度。不要把样本放入分享字段。用 `scripts/browser_acceptance.py --gpu-results` 核对中英、键盘和无脚本页面。[私有比较](docs/adr/105-private-practice-history.md) · [计时显示](docs/adr/135-cuda-batch-times.md)
- CUDA 分块教程复用原矩阵乘法题。调整教程或验收内核时，用[真实优化实验](docs/deployment/gpu.md#matrix-optimization-lab)核对两种正确提交、计时和原代码。保留越界参与线程的块内同步，按实测报告差值。

## 部署和迁移

### 数据库、发布包和镜像

- `scripts/compose_site_services.py` 只对 containerd 上本地辅导服务的不同镜像摘要核对索引与平台清单。必须从原索引解析 Linux/amd64，比较完整描述、配置和文件层。用 `tests/test_compose_tutor_platform.py` 验证初装、固定代及拒绝场景，再在真实引擎上检查原容器、排空和备份。[镜像身份](docs/adr/134-compose-tutor-platform.md)
- 数据库结构变化追加迁移，保留已交付迁移文件。新增表/应用时核对 `scripts/deploy_database.py` 的角色权限、`scripts/release.py` 的源码范围和 `Dockerfile` 的复制范围。Web/worker 不获得全表权限来规避授权错误。
- 记录发布包对应的 Git 提交时，用 [`release.py verify --commit`](docs/deployment/releases.md#match-commit) 核对完整提交号。用 `tests/test_release_commit.py` 检查不同工作区、替换对象、归档属性和遗漏文件。保留不依赖 Git 的普通制品校验。
- 发布包不可原地改写。新控制器必须能校验需要升级的旧制品。新增开发文档不得无意变成旧清单的必填项。源码快照须独立于调用者 umask，让非 root 镜像可读管理命令、迁移和静态资源。runtime/编译/驱动镜像的追加源码也须覆盖，只归一化白名单源码的内部目录/文件权限，保留外层工作区和配置私有。schema 升级、失败恢复和内容发布分别说明验证范围。
- GPU 发布使用同一冻结源码的四镜像 format 2，默认 CPU format 1 保持兼容。构建与核验在 `scripts/release.py`、`scripts/release_gpu.py`。有序源码契约从归档字节计算，导入前核对完整镜像层、角色和入口，不能执行归档代码或借用当前工作树/daemon 缓存。
  按[发布指南](docs/deployment/releases.md#gpu-release)串行验证导入后的无设备 worker 和 CPU 应用。制品通过不代表 GPU 激活或升级通过。未接入完整 GPU 生命周期的协调器必须拒绝激活。
- 构建清理只处理原完整镜像 ID 对应的临时标签，不修剪父镜像。唯一标签仍有容器引用时保留并记录独立 `cleanup.json`。未确认身份也保留，不能强制删镜像或停止已有容器来清理缓存。发布制品身份与缓存清理结果分别核对。
- Docker containerd 的格式 3/4 由 `scripts/release_oci.py` 根据已核验配置及有序原始层生成。直接构建还经 `scripts/release_native.py` 按原构建 ID 选取 Linux/amd64 manifest，分别核对压缩层和 DiffID。覆盖带构建证明的索引和直接返回单一 manifest 的构建。两套索引、文件集合及角色均离线核验后才导入。
  部署与恢复沿用原代运行 ID，应用升级按配置摘要核对。[格式与转换](docs/adr/107-containerd-release-identities.md) · [直接构建](docs/adr/109-native-containerd-release-build.md)
- Web 基础镜像也须携带完整 GPU 执行摘要源码。新增策略文件时核对 `Dockerfile` 的复制范围，保留构建时纯文件检查，以及默认 Compose 首次启动、重建后 Web/CPU worker 与源码摘要的一致性检查。这些检查不查询 GPU，也不代表设备 ready。
- 构建和验收的镜像清理仅操作自有对象，包括失败路径的 `finally`。删除临时镜像使用 `--no-prune`，并核对原固定基镜像仍存在，避免 Docker 连带清掉未打标签的原镜像缓存。不得覆盖原发布归档或未知镜像标签。构建脚本若参与冻结源码契约，修复清理逻辑后也须重建匹配镜像，不能沿用旧身份。

### 协调器、Web 进程和证书

- 通过 TLS 代理部署时，`gunicorn.conf.py` 只在 `TRUST_TLS_PROXY=1` 关闭后端连接复用。不要为此更改可信代理范围或重试 POST。用 `tests/test_gunicorn.py` 核对直接访问与代理配置，再按[HTTPS 验收](docs/deployment/validation.md#capacity)检查真实的前后端连接和同时提交。[连接决策](docs/adr/144-proxy-upstream-connections.md)
- 协调器恢复时的无状态 Web 重建在 `scripts/deploy_web.py`。保留实际维护路由、原数据库及严格运行契约。先保存原 ID/配置摘要与意图，移除只用已核对的完整 ID，新容器保存 ID 后才启动。不能按同名认领替代，也不能将此流程套用于 worker。
  按[集中恢复检查](docs/deployment/production.md#web-recovery-check)验证真实端口和中断，再重放完整 CPU 发布矩阵。固定 HTTP 专项可使用已有自有 Compose Web 的不可变镜像 ID，仅从镜像派生测试命令。不改动运行中的容器，清理保留基镜像，结果不替代冻结发布包的完整应用验收。
- 外部证书重载持原部署锁，先核对运行与重启路由、站点信任链及私钥，再重载同一路由。成功须由原监听端口的新 TLS 握手确认。变更后用完整 CPU 发布演练核对维护页、活动站点、错配私钥及持久状态。[证书续期与验收](docs/deployment/production.md#external-tls-renewal)
- 修改协调器的用户级 systemd 模板时，在独立站点核对代理退出后的 HTTPS 路由、维护服务的实际执行结果及数据库中的过期记录。运行时 unit 使用本次专属名称，保留宿主的常驻配置。[服务监管](docs/deployment/production.md#systemd-services)

### 独立 Compose 的安装与备份

- 旧站的状态、备份与恢复会校验 `scripts/prepare_compose.py` 的 `COMPATIBLE_FILES`。改动这些文件前先查 `tests/test_compose_preparation.py` 里的推荐包清单，保留独立于工作树的旧摘要。新增维护命令优先使用独立入口。修改后用旧包复查原站状态和恢复所需的容器身份。[课程增量发布](docs/adr/157-add-lessons-to-an-existing-site.md)
- [接单检查](docs/deployment/operations.md#check-readiness)在 `scripts/check_readiness.py`，与 `scripts/measure_catalog.py` 共用 `scripts/public_site.py`。只查指定站点的公开接口，保持仅依赖 Python 标准库。用 `tests/test_check_readiness.py` 和 `tests/test_measure_catalog.py` 验证退出码、仅 CPU 或 GPU 可用、单题不可用、响应异常和重定向。在实际暂停与恢复期间对照题目页。该命令不参与部署或恢复决策。
  [连续检查](docs/deployment/operations.md#readiness-samples)逐轮输出 UTC 时间和题目版本，用单调时钟控制间隔。保留单次查询格式。用临时站点的真实暂停和恢复核对最后一轮成功时的失败退出码。另查响应长度不足、漏查题目、慢请求和用户中断。
- `scripts/compose_logs.py` 默认从原安装、当前代和实际容器核对日志上限。只有显式 `--probe-rotation` 才按相同设置分组调用 `scripts/compose_log_probe.py`。用 `tests/test_compose_logs.py`、`tests/test_compose_log_probe.py` 核对未知选项、维护冲突、重启和清理身份。在真实引擎上[验证轮换](docs/deployment/operations.md#probe-log-rotation)时只写断网临时容器，不能改动站点日志或输出驱动凭据。
- [按时间查询日志](docs/deployment/operations.md#log-history)在 `scripts/compose_log_history.py`。只处理 Docker 给每行加的时间前缀。用 `tests/test_compose_log_history.py` 和 `tests/test_compose_logs.py` 核对两路输出、分段长行、时区、起止边界、读取限额和服务替换。用断网容器对照轮换后的实际编号。原站只读，区分时段内无记录、无法读取和容器已更换。[查询规则](docs/adr/151-compose-log-history.md)
- `scripts/compose_status.py` 核对原安装和当前代，默认输出服务状态、启动检查计数、健康接口和队列汇总。只在 GPU 站点显式请求时查询[进程和 Slurm 分配](docs/deployment/operations.md#gpu-occupancy)。采样时释放安装锁，返回前重查当前代、选卡和服务身份。日志条数和显卡空闲都不能证明站点已经接单。用 `tests/test_compose_status.py` 检查缺失数据、并发替换和输出隐私，再对照启动中、正常运行和换过卡的真实站点。
- [退出登录后的状态](docs/deployment/operations.md#after-logout)用 `compose_status.py --user-sessions` 观察。查询前后只取本账号的 Linger 和会话数。用 `tests/test_compose_status.py` 核对超时、跨账号回复、关闭中会话和缺失字段。保留默认状态查询，不为验证而注销任何会话。
- [GPU 到期自检](docs/deployment/operations.md#gpu-refresh)按 Docker 的 UTC 时间戳区分轮次。标准输出和标准错误共用一次有界读取。只有明确的 `gpu_startup_refresh` 才开始新一轮。用 `tests/test_compose_status.py` 检查两路交错、首次启动、时间冲突和日志轮换。实测时对照原容器的启动时间、`gpu_worker_ready` 和 Web 接单状态，区分固定日志重放与实际自检。
- 对照 `scripts/prepare_compose.py` 中的 `REVIEWED_TEMPLATES` 核对 PostgreSQL 和辅导模板的配对。初装读取归档原文，应用升级保留原日志去向。用 `tests/test_compose_preparation.py` 检查旧包和混搭拒绝，`scripts/compose_acceptance.py` 在独立容器中写入固定日志验证实际轮换。不要用站点日志做写满测试。[日志配置](docs/adr/131-compose-log-rotation.md)
- 独立 Compose 的 Gunicorn worker 在 `core/compose_web.py`，后台线程仅复用 `expire_jobs()`，每轮关闭自己的数据库连接。修改时核对 SQLite 和受限 PostgreSQL Web 角色、任务自然超时、额度及 GPU 物理预约，另外验证协调器的原定时器。[离线队列](docs/adr/111-compose-queue-expiry.md)
- Compose 单机入口为 `core/selfhost.py`，复用 `core/preview.py` 的原子数据库初始化。默认包括真实 WASI worker，可选 `compose.ai.yaml` 启动本地模型。修改时重放 `python3 scripts/compose_acceptance.py`。
  涉及模型或界面时加上 `--ai --browsers`。在镜像内重新运行启动探针，不得使用旧 receipt 或宿主缓存代替。检查含 NumPy 在内的八种 CPU 题型、通过 IP 访问时的 CSRF 校验和 worker 离线后能否停止接单。中断初始化后再恢复，确认重建服务保留会话与成绩，已有内容不重复导入。生产发布协调器单独验收。
- 默认 SQLite Compose 从私有克隆构建时，仅归一化镜像内复制的应用源码和模型入口。现有数据库须使用原文件密钥或显式配置。冷备份工具在 `scripts/compose_sqlite_backup.py`，用原 Web 镜像中的 SQLite 检查归档副本、JSON 约束和排空状态，恢复前核对服务镜像及全部空卷。
  用 `scripts/compose_acceptance.py --ai --browsers --restore` 验证原会话、成绩和新提交。修复已有实例时，还要从原地址验证登录、练习页、编辑器资源和正式成绩。[停机备份与恢复](docs/deployment/compose.md#sqlite-backup) · [原站恢复](docs/deployment/compose.md#sqlite-image-recovery)
- PostgreSQL Compose 应用入口为 `core/postgres_selfhost.py`，只接受已经准备好的安装、数据库与角色。不迁移、不导入内容、不启动 GPU。复用本地 AI 配置与 CPU 健康检查，保留 SQLite 入口的原限制。完整站点准备与维护见 [RFC-042](docs/rfcs/042-complete-gpu-compose-site.md)。入口组件通过不能代替真实镜像、最小数据库权限和 Compose 生命周期验收。
- PostgreSQL Compose 初始化在 `core/compose_bootstrap.py`，复用 `scripts/deploy_database.py` 的原角色和授权定义。独立私有 schema 绑定配置与阶段。完成后的启动只检查，不重导内容、不重建丢失数据库、不自动升级。授权确认丢失时核对既有权限，不冻结已开放的库。
  按 `tests/test_compose_bootstrap_postgres.py` 重放真实迁移、原库保留与进程中断。初始化服务不得获得设备或 Docker socket。
- PostgreSQL Compose 准备在 `scripts/prepare_compose.py`，只接受匹配协议的核验归档及原 rootless daemon。不执行归档代码或启动服务。新站点先按发布清单的不可变 ID 核对每个角色，再生成安装身份。重放先检查原安装选项、锁和完成记录。`core/compose_bootstrap_state.py` 在原宿主私有目录中保存独立于 PG 卷的原始绑定，锁/目录/配置变化须拒绝。仅明确 `--gpu` 才初始化真实设备元数据。普通 CPU 准备与文件/数据库检查不访问设备。操作集中在 [PostgreSQL Compose](docs/deployment/compose-postgres.md)，配置与卷不能靠删标记或另建锁目录恢复。
- 固定版 Compose 的数据库备份在 `scripts/compose_postgres_backup.py`。创建时核对原安装锁、数据库操作锁、容器启动和专属集群。
  验证使用独立断网副本，保留 SHA-256、原生清单/WAL 校验及真实启动。原库接替、GPU 锁和 AI 卷恢复须独立验证。操作见[物理备份](docs/deployment/compose-postgres.md#database-backup)。
- 定时加密备份使用 `scripts/compose_encrypted_backup.py` 和 `scripts/compose_backup_archive.py`。保留明文备份入口、原安装与本地 Docker 身份校验。密钥和数据库凭据不得写进日志。用 `tests/test_compose_encrypted_backup.py` 核对归档、过期与故障，再用合成站点实际验证定时触发、未启用 AI 时的数据库单独备份和另一引擎上的解密恢复。操作见[每日备份](docs/deployment/compose-postgres.md#scheduled-backups)。
- `scripts/compose_backup_history.py` 只读密文和配对记录。`check` 检查最新文件，`audit` 按定时器时区统计指定日期的完整备份。修改时用 `tests/test_compose_backup_history.py` 核对跨日、夏令时、同日多份、历史损坏及并发替换。另用可信摘要和 `verify` 实测断网恢复。[按日核对规则](docs/adr/124-compose-backup-history.md)
- `--checksum-dir` 只在创建时另存本次已验证的摘要。检查时合并两处文件名，同时删除密文和 JSON 也应能发现。用 `tests/test_compose_encrypted_backup.py` 核对额外写入失败时原备份仍可恢复，保留非零退出码。用独立定时器试跑，再在另一引擎上按创建时另存的值恢复。[独立校验记录](docs/adr/147-compose-backup-checksums.md)
- 重启前的备份来源登记在 `scripts/compose_backup_source.py`。只有加密备份可以使用原记录和可信摘要。未登记时保留原 socket 检查。不要把三个空 DNS 列表的处理扩展到部署、GPU 或其他字段。修改后用 `tests/test_compose_backup_source.py` 检查替换与中断，再按[重启演练](docs/acceptance-compose-postgres.md#backup-docker-restart)核对实际临时引擎。
- [NFS 重新挂载后的加密备份](docs/deployment/compose-postgres.md#nfs-backup)在 `scripts/compose_backup_nfs.py` 核对本次挂载。来源记录版本 2 在原站运行时登记共享、目录和锁。版本 1 仍需额外核对可信的维护记录，两种方式不能混用。安装、升级和 GPU 仍须检查原设备号。修改时用 `tests/test_compose_backup_nfs.py` 和 `tests/test_compose_backup_source.py` 核对换卷、换锁、再次挂载和原 socket，再验证实际备份和断网恢复。

### 升级、切换和恢复

- [恢复时更换服务凭据](docs/deployment/compose-postgres.md#rotate-secrets)只在同版本的断网副本执行。三个数据库角色的密码与初始化记录在同一事务更新，核对前后的业务数据和序列。用 `tests/test_restore_compose.py` 检查新凭据与副本的绑定，用 `tests/test_compose_bootstrap_postgres.py` 实测中断回滚。跨引擎恢复时分别验证普通迁机保留会话、轮换后原会话失效，以及重新登录后能查看原草稿和成绩、继续提交。[ADR-148](docs/adr/148-restore-with-new-secrets.md)

- `stage --require-unchanged-data` 在写出副本前核对新旧应用生成的数据摘要。保留同版本异地恢复的自动核对和普通数据迁移流程。用 `tests/test_compose_upgrade.py` 检查摘要缺失、错配和副本发布，在独立 PostgreSQL 上运行 `tests/test_deploy_database_postgres.py` 检查行数相同但值或序列改变的情况。[核对范围](docs/deployment/compose-postgres.md#unchanged-data)
- 跨版本副本用 `scripts/upgrade_compose.py stage`。旧镜像核对真实迁移历史，目标镜像迁移并重授最小权限，独立重新打开产出的物理备份。容器内固定维护程序通过私有标准输入接收配置。清理须绑定原目录、锁、daemon、完整容器 ID 和恢复卷，不接管同名替代。站点曝光还须核对最终冻结快照和实际 worker。[操作与恢复](docs/deployment/compose-postgres.md#upgrade-copy)。
- 原地址切换使用 `scripts/upgrade_compose.py apply/recover`。维护记录绑定原安装锁、暂停、最终快照和两代具体容器。目标只读 GPU 配置共用原节点锁与 journal。保存开放站点的决定后恢复仅走目标卷。
  测试旧会话、评测、已删除账号和中断边界。真实 CUDA 必须得到独占卡授权。日常排空重建后的 `resume` 须检查实际 worker 启动与新鲜环境，避免用旧心跳放行。见 [ADR-102](docs/adr/102-compose-site-release.md)。
- 同卡升级时，候选 CUDA 检查在执行前异常终止后的恢复在 `scripts/compose_candidate_recovery.py`。保留原轮和预约，只有原 worker 自检通过后才可清理旧轮并重新验证。检查重启和清理响应丢失、回退方向、原服务身份及轮数上限。
  用 `scripts/postgres_tests.py` 运行 `tests/test_compose_candidate_recovery_postgres.py` 核对锁、暂停和固定提交，真实设备另验。[恢复操作](docs/deployment/compose-postgres.md#gpu-check-recovery)
- 使用 `stage --recovery-record` 时，源信息只从经核对摘要的私有文件和转移的冻结包读取。备份、集群、原初始化和选定发布须匹配。演练覆盖原目录不可用、同版本数据与序列对照、旧会话、删除记录及新正式提交。输出报告只含核对结果。[ADR-104](docs/adr/104-portable-compose-recovery.md)
- [从加密备份重建站点](docs/deployment/compose-postgres.md#site-from-backup)使用 `scripts/restore_compose.py` 和 `scripts/compose_restore_storage.py`。只向独立接收端的新卷写入。按原初始化记录绑定集群，另验接收端镜像和卷归属。调用普通准备入口前拒绝待处理提交和显卡预约。不要复制旧 socket、设备锁、任务日志或运行凭证。用 `tests/test_restore_compose.py` 核对替换、权限和中断，另在真实引擎验证原账号、草稿、旧成绩和新提交。启用辅导时检查恢复的凭据与真实提示。[ADR-125](docs/adr/125-compose-site-from-backup.md)
- 一条命令启动固定版站点使用 `scripts/start_compose.py`。新安装按实际 Docker 存储和显式 GPU UUID 选择经独立摘要确认的本地制品，已有安装取原记录中的当前代。启动只执行正常准备生成的私有 `compose.sh`，并让 Compose 子进程与 Buildx 使用同一个站点客户端目录和 socket。替换旧启动脚本时按原项目与代际核对完整字节。零值端口新建时向宿主分配，重试时取原记录。AI 构建用固定 tutor 覆盖经标准输入传递代理名称，验证运行环境、持久模型和镜像历史中的隐私边界。准备失败保留现场。更新推荐包时核对两种存储的清单及实际启动，将硬件成绩记到对应版本。
  `scripts/start_compose.py packages` 和新站共用 `recommended_packages()`。查询只用本机引擎的核验结果，不要求已有发布包，不读取站点或 GPU。用 `tests/test_start_compose.py` 按镜像存储和评测类型核对[推荐包表格](docs/acceptance-compose-postgres.md#current-package)中的四个目录名和清单摘要。缺包测试要同时放入旧版和其他三种新版，确认启动器只提示准备目标包。设置代理时只给 `build tutor` 传入额外配置，持原安装锁再用原模型启动。复验首次启动和重放的标准输出均可直接按 JSON 解析，并用 `SiteServices.inventory()` 逐项核对文件来源、容器和运行配置。[构建决策](docs/adr/132-compose-tutor-build.md)
  CPU 与单卡版可以[分别更新推荐包](docs/adr/140-compose-release-selection.md)。把上一版的目录和清单摘要留在[发布记录](docs/acceptance-compose-postgres.md)里，方便旧站核对。同一评测类型的两种 Docker 存储使用同一份冻结源码。核对缺包提示、已有安装重启和显式指定版本，不能把无设备检查记作 CUDA 通过。不同版本支持的课程不同时，同步核对[新站内容对照](docs/deployment/README.md#catalog-versions)和各版 `core.compose_lessons` 支持的名称，在升级后的临时站验证预览和重复发布。
  按原 Compose 项目、服务角色和完整 ID 核对站点服务。GPU 自检期间额外出现的任务容器须从本站原 journal 核对身份，排空后再查残留。[启动说明](docs/deployment/compose-postgres.md#full-site)
- Compose 实际模型在准备时由空白客户端和最小环境解析，私有保存为 `compose.json`。固定启动脚本显式传原项目与 daemon。不能仅依靠 `.env` 防止宿主变量覆盖镜像。模型含角色凭据，不打印完整内容。派生配置的重新生成不授权重建数据库、改设备锁或清理未知文件，见 [ADR-098](docs/adr/098-frozen-compose-model.md)。

### 选择显卡与在线恢复

[换卡回退时补启原进程](docs/adr/181-resume-source-gpu.md)使用 `scripts/resume_source_gpu.py`。保留原停机前状态及 `starts` 中的启动意图，解除暂停前复查同一次启动。用 `tests/test_resume_source_gpu.py` 检查容器替换、超时和重发，用 `tests/test_resume_source_gpu_postgres.py` 在 PostgreSQL 核对暂停与预约。模拟进程不能代替实卡启动。

用 [`switch-gpu --check-only`](docs/adr/179-gpu-switch-preflight.md) 预览目标卡。`tests/test_compose_gpu_selection.py` 核对空记录、已发布环境、中断的启动、未释放预约和预览后设备变化。预览只读，实际换卡必须在目标卡锁内重新检查。

独立 PostgreSQL Compose 的换卡入口是 [`switch-gpu --gpu`](docs/deployment/compose-postgres.md#switch-gpu)。`scripts/compose_gpu_selection.py` 在排空前把序号解析为 UUID，复用原物理锁和任务目录。新代的设备观察、文件映射、Web 准入与候选检查必须使用同一张卡，后续升级沿用当前选择。保留原安装和旧代的配置。修改后用 `tests/test_compose_gpu_selection.py` 验证占用、锁替换和跨卡记录，另在授权的空闲设备上验证完整切换和恢复。

共享节点的空闲采样在 `scripts/compose_gpu_availability.py`，在线恢复在 `scripts/compose_gpu_restart.py`。发现占用时只重计连续空闲时长。原容器最多启动一次，其他进程、任务和预约保持不变。`--wait-ready` 的进度提示只写标准错误，用 `tests/test_compose_gpu_restart.py` 核对占用、计时重置、输出耗时和两段独立期限。

在独立单卡站点用 [tests/browser_cuda_readiness.py](docs/deployment/gpu.md#cuda-readiness) 对照 GPU 离线和恢复后的双语题库。保留浏览器中的未保存代码，核对离线期间的真实 CPU Run、个人导出中的 CUDA 草稿和原容器身份。恢复接单后还需用双账号流程验证真实 CUDA 判分。

`--wait-gpu` 等设备空闲，`--wait-ready` 等原站点接受提交。两段等待分别计时，休眠时释放安装锁。报告 `ready` 前核对原发布、容器启动时间、心跳、环境和 Web 准入。用 `tests/test_compose_gpu_restart.py` 检查超时、替换和并发等待，用 PostgreSQL runner 运行 `tests/test_compose_gpu_restart_postgres.py` 检查初装空库、心跳时效、预约与只读事务。实机上分别确认启动和自检结果。[在线恢复](docs/deployment/compose-postgres.md#idle-worker-restart) · [就绪判定](docs/adr/123-compose-gpu-restart-readiness.md)

### GPU 协调器的节点与进程

- GPU 协调器节点绑定在 `scripts/deploy_gpu.py`，操作集中在[原节点绑定](docs/deployment/container-gpu-worker.md#coordinator-binding)。先保存意图再认领同一私有状态和锁，只允许 `attach-gpu` 为原配置增加 GPU 字段。
  不得借此改密钥或接管已有 worker/任务。绑定未确认前不得触及数据库或执行发布变更。`--prepare-only --initialize` 仍读取真实 GPU，需要授权。`deploy_gpu_acceptance.py` 才是合成元数据与实际文件锁/SIGKILL 的无设备检查，不生成就绪证据。
- 协调器 worker 的代际私有记录在 `judge/container_deployment_config.py` 校验，绑定原 owner、配置、数据库角色、发布及镜像契约。保留未绑定独立配置的兼容。Django 初始化、命令开始与取原锁之后比较完整配置/代际快照。不得遗漏仅元数据变化。新协议须纳入 GPU 与 worker 源码范围，旧包验证不等于支持新协议。内部持久发布在 `scripts/deploy_gpu_config.py`：原协调器/设备锁、实际维护路由、停止且不重启的原 worker、无活动 journal，以及原库/目标库的同 token 暂停、无预约检查及设备表/队列行锁必须同时成立。发布中标记阻止所有配置读取。
  恢复只继续同一目标，完整标记也要重新 fsync。不能清理未知临时文件、手工补记录或删除标记。旧制品核验不授予新协议能力。按[代际配置说明](docs/deployment/container-gpu-worker.md#generation-configuration)分别验证实际文件/SIGKILL、PostgreSQL 和完整生命周期，未通过后两者不能开放 GPU 激活。
- 协调器内部 worker 生命周期在 `scripts/deploy_gpu_worker.py`，预检与正式 worker 分别登记。先落创建意图和完整 ID，启动前持原设备锁核对并落意图，再释放锁让 worker 自行取得。停止仅操作原 ID/契约/启动时间，不持队列行锁等待，也不能删除任务记录或释放预约。已登记对象丢失或同名替代不得重建认领。
  未确认的生命周期须先恢复再发布配置。按[生命周期检查](docs/deployment/container-gpu-worker.md#worker-lifecycle)区分真实文件/进程与 Docker 模型，后者不能证明镜像、数据库或 GPU 部署成功。
- 生命周期 schema 2 的 OOM 设置在 `scripts/deploy_gpu_oom.py`：创建前绑定原 socket 的内核 peer、出生时间及有效默认分数，新启动前重查。只归一保持 killer 启用的 `false/null`，不忽略分数和其他配置。旧 schema 1 摘要不改写。正常恢复追加的原预检证明只可用于停止/退役，不能重启或发布 ready。见 [ADR-081](docs/adr/081-rootless-worker-oom-contract.md)，修改后重放生命周期及停止库存检查。
- 发布就绪观察在 `scripts/deploy_gpu_readiness.py`：固定运行时声明只从已核验归档读取字面量，不执行归档代码或借当前工作树补旧制品。核对原容器启动、完整环境、新鲜心跳及全部任务/预约。环境核验后再观察原实例和最终数据库快照，成功不能缓存为开放站点的凭据。等待不持设备/队列行锁，不延长原启动预算。超时保留原对象，检查入口见[就绪观察](docs/deployment/container-gpu-worker.md#readiness-observation)。
- 原库 worker 恢复在 `scripts/deploy_gpu_recovery.py`：只恢复当前私有配置所指向的原代，站点开放后只允许当前代。先保存意图，再停止原实例、执行新预检、启动同一容器并重查就绪。预检必须属于当前操作且开始不早于上一 worker 的实际退出时间，不能跨停止重用。未完成恢复阻止配置发布。
  不能先换库、清预约或删 journal，公共 CPU 路径不能接管 GPU 状态。按[原库恢复检查](docs/deployment/container-gpu-worker.md#worker-recovery)验证中断与重试，模型结果不算真实 GPU 恢复。

### 候选验证、排空和恢复

- GPU 候选队列检查在 `core/deployment_gpu_check.py` 和 `scripts/deploy_gpu_check.py`，固定程序只能经普通准入与原 GPU worker 执行。保存原启动/操作/指纹，超时保留原提交且不刷新期限。成绩通过后先持久确认，再单独清理，响应丢失不能重新入队。清理仅删除精确自有、全部终态且无任何物理预约的测试记录。
  不得把清理成功或持久 verified 阶段当作新启动就绪。新增应用源码会改变 worker 契约，旧包核验不授予新命令能力。按[候选检查入口](docs/deployment/container-gpu-worker.md#candidate-verification)区分实际数据库/文件/进程与合成设备、成绩及 Docker 模型。
- GPU 原代停止/冻结在 `scripts/deploy_gpu_quiescence.py`：绑定完整发布代和服务名，先排空再停止原 GPU worker。等待停止不持设备/队列行锁，确认退出后持原设备锁复查 journal 和全部登记对象，再停止 Web/CPU worker。`freeze_gpu` 须持排空事务直到 CONNECT 撤销和 runtime 会话终止，仅暂时允许本次精确 owner 后端，事务关闭后不允许任何目标库会话。重试重新检查，不缓存排空、不自动解冻或清预约。
  按[冻结检查](docs/deployment/container-gpu-worker.md#database-freeze)分别验证模型、实际文件/进程和 PostgreSQL。
- GPU 候选协议 v2 将轮次 UUID 与暂停 token 分开。新启动只可在原轮 verified/cleaned 后建立新轮，同一操作/启动不得换轮刷新预算。
  恢复清理继续用旧轮 UUID，不能以新轮跳过待恢复任务。达到上限保留历史并拒绝继续。冻结源码协议与私有 schema 必须匹配，不改写旧记录，见[轮次决策](docs/adr/068-gpu-candidate-verification-rounds.md)。
- 连续候选准备在 `scripts/deploy_gpu_candidate.py`，绑定完整代、原操作与规范归档路径，持久串接配置/服务/预检/启动和两类队列检查。恢复先处理原库 CPU/GPU 工作、核对原恢复记录，再清理旧轮和建立新尝试。
  不得先切库或跳过失败清理。verified 仍须重查 CPU/GPU 就绪以及轮次的设备/运行契约，不是开放站点的许可。检查见[候选准备](docs/deployment/container-gpu-worker.md#candidate-preparation)。

### 对外开放、回退和配置退出

- 开放 GPU 站点的流程见 `scripts/deploy_gpu_exposure.py`。恢复准入前原子保存当前库及开放站点的决定，之后不回到旧快照。逐次核对原准备轮次、配置、启动、owner、环境和端口。开放后的合法任务由冻结应用的正式准入校验，不要求清空用户队列。再次暂停或撤回路由须经原库恢复和新轮验证。历史决定保留，不能据旧记录重开新实例。普通生命周期仍要求暂停和维护路由，检查见[持久曝光](docs/deployment/container-gpu-worker.md#durable-exposure)。
- GPU 配置退出在 `scripts/deploy_gpu_retirement.py`，只允许本操作站点开放前、原库冻结与排空、全部 worker 停止及原设备锁同时成立时执行。保存原快照后经同一过渡标记有序移除匹配配置对。底层也要重查退出记录，未完成退出阻止发布。
  保留节点、锁、数据库和全部历史，不以 enabled=false 或手工删文件替代。检查见[配置退出](docs/deployment/container-gpu-worker.md#configuration-retirement)。
- 内部整站编排在 `scripts/deploy_gpu_release.py`。恢复方向取原开放站点的决定，站点开放前先处理实际配置所在原库的工作再回退，站点开放后保留当前库与新写入。保留规范归档、每次恢复阶段和所有历史。
  未知或未标记数据库不得按不存在处理。曝光响应丢失时不重启仍运行的原 worker，确认原实例退出后才重做原库恢复和验证。模型通过不解除公共 GPU 激活门槛，检查见[整站发布与恢复](docs/deployment/container-gpu-worker.md#whole-site-release)。
- 首次 GPU apply 的开放确认丢失也须覆盖：只有内外阶段均为 exposing、目标仍是原候选且无旧恢复尝试时，才按 [ADR-094](docs/adr/094-initial-gpu-exposure-acknowledgement.md) 先持久记录 expose_target，复用原曝光核对。身份失败不能退回重启。原实例退出、已捕获失败和已完成发布的显式恢复仍走各自原流程。
- 公共发布分派在 `scripts/deploy.py`，按 [ADR-095](docs/adr/095-public-gpu-deployment-dispatch.md) 共用 `needs_gpu_lifecycle()` 的历史判断。GPU 目标、GPU→CPU 及退休历史不能落入 CPU 恢复。完整归档核验和必要的原绑定检查先于数据库访问。内部 CPU 方法保留拒绝条件，未知 GPU 状态不得回退。公共入口的组件测试、命令行实测、固定发布包和硬件结果分别记录。
- 未开放 GPU 候选的有限中止在 `scripts/deploy_gpu_abort.py`：只接受原 CPU 回退目标、启动观察阶段、无候选轮次及已退出的原实例。先记录意图，保留原准备/恢复字节，确认无任务/预约后按原锁和实际冻结流程落独立证明。证明不能启动 GPU 或替代 ready。
  未完成中止阻止普通配置发布，未知状态不得接管。整站内部 `active` 也用于回退完成，后续操作须核对原 CPU 目标和已完成恢复，不能仅凭该阶段放行。见[失败启动的 CPU 回退](docs/deployment/container-gpu-worker.md#failed-startup-cpu-rollback)。

## 环境与验证

在独立开发环境使用 `uv sync --frozen`，按任务增加 `--group judge`、`--group browser`。已启动的服务使用固定虚拟环境。不要对其运行 `uv sync` 或可能隐式同步依赖的命令。

`uv.lock` 参与 CPU 和 GPU 的评测策略摘要。升级开发工具的间接依赖时，核对两份 Docker 依赖导出。使用新锁构建的镜像按新策略完成实际启动自检。

根据改动选择相应的检查。

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python manage.py content_check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/pytest -q tests/test_content.py
```

- 先复现具体失败，再修改和验证对应路径。权限测试应显式设置用作反例的目录模式。测试协调器副本的绑定身份时，先确认两边的 Unix socket 路径都在长度上限内。优先有意义的状态、权限、边界与恢复检查。无需为纯文字调整增加重复实现的测试。相关检查通过后，仅在新改动或未解决问题需要时扩大测试范围。

### 数据库测试与旧版升级

- 测试路径换成对应模块。涉及 PostgreSQL 锁、角色权限或迁移时使用 `scripts/postgres_tests.py`，例如 `.venv/bin/python scripts/postgres_tests.py -q tests/test_community.py`。它创建并清理自有临时数据库。
- 完整迁移 schema、角色权限、冻结/解冻和实际数据库复制使用 `tests/test_deploy_database_postgres.py`，沿上述 runner 提供的自有容器身份运行。它核对容器标签和回环端口，为每项检查建立随机数据库/角色，按原标记清理。最小 schema 和 SQLite 测试只覆盖各自的数据库路径。集中入口见[数据库验证](docs/deployment/production.md#database-validation)。
- 升级 2026 年 10 月 24 日题目反馈版（阶段 F）的数据库结构时，使用同一 runner 的 `tests/test_deploy_schema_upgrade_postgres.py`。冻结清单在 `tests/fixtures/f_migration_history.json`。先核对历史迁移、内容字节和 Django 版本，再用历史模型在自有空库建立合成数据，经真实复制及当前迁移逐列比较。不能改写旧迁移来满足摘要，也不能把重建的历史数据库当作旧应用镜像到新版本的整站验收。
- 从题目反馈版升级到当前 CPU 版的整站测试由 `scripts/deploy_current_acceptance.py` 接入原 `deploy_acceptance.py --upgrade-only`，操作见[集中升级检查](docs/deployment/production.md#f-current-upgrade)。只接受冻结 F 清单及已核验的后继迁移集合（三项 GPU/分享迁移，或再加 NumPy 能力列），不把校验放宽为任意后继版本。原分享字段投影须另验 `metric_kind=sequential-v1`。
  保留原 CPU 结果/预约、会话和私有数据，GPU 表保持空。组件和当前包通过不能替代实际运行原 F 应用。旧包导入及临时站点演练遵循已有明确授权，不操作原站点或改写冻结包，验收后核对清理与原服务身份。

### CPU 评测与心跳

- `scripts/compose_status.py` 从 CPU 进程本次启动的最近 512 行日志里分别读取启动计数和[最近一条复查记录](docs/deployment/operations.md#cpu-recheck)。用 `tests/test_compose_status.py` 核对两路输出的时间顺序、日志轮换、进程重启和缺失记录。核对实际站点时同时查看容器启动时间、`wasi_recheck_passed` 和 Web 接单状态。
- `wasi_service` 启动时执行全部检查，之后仅在取不到任务时逐项复查。启动和复查共用 `sandbox_check.py` 的探针及判定。调整时用 `tests/test_wasi_recheck.py` 验证任务优先、过期、失败和凭据替换。另用真实 WASI 检查两次正式提交与整轮复查，区分提前触发和自然运行满 23 小时的结果。[复查规则](docs/adr/141-wasi-idle-recheck.md)

CPU 启动观察按冻结包中的自检套件选择时限。含 NumPy 探针的版本预留 600 秒，早期版本为 300 秒。正式就绪仍须核对当前启动的完整回执、心跳和指纹。修改相关时间时同时验证发布协调器与 PostgreSQL Compose，新旧模板各按归档原文解析。规则见 [ADR-103](docs/adr/103-numpy-wasi-functions.md)。
- 数值题使用 `python-numpy-function-v1` 与 format 4 的固定 reactor。保留 format 3 原语义，新增运行库的实际探针、能力心跳及准入须匹配。只向学习者显示公开用例的数值诊断，不改旧成绩分享范围。全功能发布选用含标准库字节码的基础包，复验 Agent 的单轮与整场景时限。NFS 上独占创建输出并最后发布清单，已有目录须原样保留。
  修改后验证真实数组计算、错解、旧库升级和浏览器入口。[数值运行环境](docs/deployment/wasi.md#numpy)。
- 验证评测器时，先按 [WASI 指南](docs/deployment/wasi.md)配置可信 bundle、摘要及 `JUDGE_RECEIPT`，运行 `sandbox_check`。`RUN_SANDBOX_TESTS=1` 才启用相关集成场景。分别列出通过、失败和跳过的检查，注明跳过原因。
- CPU 应用准入、Compose 健康和候选检查共用 `fresh_cpu_workers()`。发布及重建通过 `cpu_worker_published()` 将原容器启动绑定到同次数据库采样。GPU 调度拒绝未来心跳并保留原预约。
  涉及这些逻辑时核对两类策略摘要，按[运行监控](docs/deployment/operations.md)验证时钟异常及正常恢复。 `judge_metrics` 只聚合计数和时间，使用站点 Web 角色的只读数据库会话验收。

### 浏览器、托管 CI 和部署任务

- 发布包和部署协调器的浏览器检查由 `scripts/browser_acceptance.py` 的 `frozen_browser_features()` 按已核验的源码清单选择。私有草稿冲突以 `core/drafts.py` 为准，成绩计时以首次随功能交付的 `tests/test_submission_timing.py` 为准。新增开关时，旧版和新版都要覆盖外部同名变量。运行 `tests/test_acceptance_harness.py` 和 `tests/test_deploy_acceptance.py` 后，再用[真实发布包](docs/deployment/releases.md#重放镜像验收)核对截图和任务记录。
- HTTPS 容量检查在 `scripts/production_acceptance.py`。保留默认 8 个浏览客户端和 6 个提交账号的回归目标。`--capacity` 使用另一组 12 个账号和 16 个浏览客户端。用 `tests/test_production_capacity.py` 核对采样、队列重叠和超时，再按[实测步骤](docs/deployment/validation.md#capacity)检查受限数据库角色、真实 WASI 结果和停机后的拒绝接单。容量检查只操作本次临时站点。
- HTTPS 做题检查由 `browser_journey()` 为每个子进程传递单独的失败行号文件。用 `tests/test_ci_diagnostics.py` 检查行号、退出码与隐私。模拟丢失确认时让 Chromium 发出真实 POST，沿用当前证书和会话。在阻止响应送到页面前先读完副本，避免长连接上互相等待。[复现记录](docs/acceptance-hosted-ci.md#draft-https)
- 源码浏览器和发布包检查在 `scripts/acceptance_resources.py` 登记清理动作。收到 SIGTERM 时，先登记刚创建的进程或容器，再退出。用 `tests/test_browser_cleanup.py` 和 `tests/test_acceptance_harness.py` 检查创建、测试与清理期间的信号。实际中断只针对自有的一次性验收子进程，退出后检查临时数据库和服务。
- 浏览器、HTTPS、发布包和升级用现有 `scripts/*acceptance.py` 入口。使用一次性数据库、合成账号和明确属于本次测试的容器/卷。默认使用回环地址，按用户明确要求验证直接 IP 访问时使用独立测试端口。完成后核对清理，不删除未知资源。源码浏览器通过 `BROWSER_ARTIFACTS` 分开保存每轮日志、截图和报告。旧发布包的编辑器契约由已验证的当前代清单决定，新版仍须验证 CodeMirror，不能用自动 textarea 回退掩盖加载失败。
- 无头 Chromium 统一通过 `tests/browser_runtime.py` 启动，只对浏览器子进程移除显示连接与 D-Bus 会话环境，保留调用者环境、缓存路径及原 TLS 参数。访客打开私有页面时，使用 `expect_login_redirect` 在同一浏览器核对原请求的 302、登录页与返回路径。临时 HTTPS 站点的证书公钥固定只对该 Chromium 有效。长时验收前运行 `python -m tests.browser_runtime`，实际截图成功才算渲染就绪。
  不能仅凭浏览器启动成功、延长超时或跳过截图宣称通过。发布验收的预检失败须在 Docker 操作前结束，并清除本轮入口的旧成功摘要。
- 重型 WASI/worker 验收按资源预算串行安排，避免争用造成假超时。长进程须跟踪原进程或工具句柄。观察超时不代表进程结束，不据此重复启动。
- CI 结果绑定确切提交。失败位置摘要使用 `scripts/ci_diagnostics.py`，只从该提交的原始 Git 对象解析已有测试定义，不执行源码，不采用工作区、替换对象或参数/异常正文。系统依赖诊断使用 `scripts/ci_install_diagnostics.py`，仅在内存中分类并输出固定注释，不额外上传原始安装日志。
  保留原安装和 pytest 失败状态。本地通过不能替代远端失败定位。操作和诊断统一见 [CI 指南](docs/deployment/ci.md)。
- 托管 CI、部署 runner 与 GPU 评测 worker 分别验证。接入步骤见 [CI 指南](docs/deployment/ci.md)。自定义 runner 标签不构成权限隔离，公开 PR 不能接触持有站点权限的 runner。GitHub 管理 API 查询失败不得当作 runner 不存在。部署 `status` 只验证记录读取，不证明站点健康。
- `.github/workflows/deploy.yml` 只调用预装的 `scripts/deploy_runner.py`。改变输入时用 `tests/test_deploy_runner.py` 检查大小写、动作与参数组合、目录和退出码。按[完整发布演练](docs/deployment/production.md#full-deployment-validation)核对临时站点报告中的 `installed_runner`、发布前后两处中断和真实恢复。模拟的工作流输入不能证明目标节点接单。[部署入口](docs/adr/152-installed-deployment-runner.md)
- 协调器的 [`deploy.py status`](docs/deployment/production.md#deployment-status) 只读已有部署目录和记录，使用原锁的共享读锁。更改发布阶段时同步核对 `validate_status()` 和 `tests/test_deploy_status.py`，包括首次发布尚未选定当前代的中断点。用 `scripts/deploy_acceptance.py --recovery-only` 核对实际初始化、发布和恢复，完整演练另查切换前后中断时的记录。
- 保留原始失败和修复后的结果，记录代码/策略/制品身份。结果文件放忽略目录 `test-results/`，必要的结论写入对应验收文档。隔离、GPU、模型和部署均需单独实测，报告中将模拟结果单列。
- 修改文档后，核对链接、命令参数和当前行为。设计与验收记录分别维护在[设计索引](docs/decisions.md)和[验收索引](docs/verification.md)。初始化、导入和恢复示例尽量在临时副本/数据库验证，避免改变开发者已有数据。

## GPU 评测

### 设备使用、调度与提交

- GPU 基础环境检查使用 `scripts/gpu_environment_probe.py`，按 [GPU 指南](docs/deployment/gpu.md)显式选择维护者授权的空闲单卡。检查采用固定完整 runsc 归档、临时用户服务和独立存储。
  不能以 CLI 参数代替真实父 cgroup 限额和节流检查。可选 `--nvrtc-archive` 重放审阅过的内核参考解/错解，编译也必须在隔离内进行，受保护答案留在控制器。各模式串行执行，不生成正式评测 receipt。保留制品/源码身份、失败、最终结果和清理记录。
- GPU `--fault-probes` 只用于明确授权的独占卡，客户端超时后必须确认自有容器终止及设备无残留，并重跑正确解。不能终止未知进程或自动重置 GPU。`--image-archive` 可减少下载依赖，但必须校验固定清单与完整镜像层后导入独立存储，继续实际探针。CPU 内存配额、设备堆限制和整卡显存容量不能相互替代。
- GPU 调度在 `core/gpu_resources.py`，主机设备锁在 `judge/gpu_device_lock.py`。所有控制器副本须共用私有锁目录，不能删除锁文件。设备行先于任务行加锁，拿到锁后重新核对租约。超时、账号删除及部署恢复不能自动释放设备预约，只有持锁控制器完成真实清理与恢复后才能确认可用。调度测试不替代硬件检查，CPU 调用额度与 GPU 整卡时段预约分别记账。
- GPU 网页准入在 `core/gpu_admission.py`。`JUDGE_GPU_DEVICES` 默认空。Web 只读完整启动发布的环境、当前策略与新鲜设备状态，不读私有凭证或取得设备行写锁。设备换所有者时清空发布信息，旧迁移记录不能自动启用。排空必须包括所有持久设备预约，删除账号、结束任务或移除配置不能隐藏它们。改动需重放实际 PostgreSQL 并发、最小权限、发布事务和升级检查。合成环境不能用于实际开放提交。
- GPU 交互协议与控制器比较在 `judge/gpu_session.py`、`judge/gpu.py`。`--session-probes` 复用实际会话路径。管道夹具不证明 CUDA 或性能成功。GPU 性能只能使用控制器测量，不采纳 guest 的计时字段。文件锁不隔离其他账号的 CUDA 进程，发现外部占用时停止启动并等待独占条件，不能用低利用率代替空闲证明。
- GPU 服务监督在 `judge/gpu_service.py`，短事务回调在 `core/gpu_control.py`。仅可信控制器可传入启动命令，源码/答案/密钥不得放进命令行或日志。终止前核对预约及服务调用身份，终止后核对整个 cgroup。数据库等待失败不直接释放设备。服务控制改动用 [非 GPU 控制链检查](docs/deployment/gpu.md#不占-gpu-的控制链检查)和实际 PostgreSQL 验证。固定 CPU 进程树通过不替代 CUDA 清理、设备空闲与正确性恢复。
- GPU 持久成绩在 `core/gpu_evidence.py`，复用 `core/result_evidence.py` 的私有学习入口。
  新增计时版本时，用 `tests/test_gpu_admission.py` 核对新任务只匹配当前版本。用 `tests/test_gpu_evidence.py` 和 `tests/test_container_gpu_execution.py` 检查宿主与容器的旧成绩仍可读。旧版摘要应取自对应发布包的实测记录。[准入与历史成绩](docs/adr/033-gpu-admission-and-drain.md)
  按保存的版本化配置验证历史环境和摘要，不把旧执行摘要强制改为当前代码。既有 `PROFILES` 定义不可改写。GPU 正确性全部通过后重复批次仍可能失败，正式性能必须来自完整正确 Submit 的控制器采样。页面与导出只用已验证反馈，GPU 整卡秒数不能显示为 CPU 调用单位。真实浏览器检查入口见 [GPU 成绩展示](docs/deployment/gpu.md#gpu-results)。合成数据库和计时只证明展示与状态，不能签发运行凭证或声称 GPU 性能通过。

### 任务容器的启动和监督

- 容器监督基础在 `judge/container_service.py` 和 `judge/container_entry.py`。仅可信程序可使用固定镜像，保留私有 rootless socket、空白客户端配置、最小环境、绝对期限和实际容器实例核对。不能把 runc 容器用于学员代码。
  按[集中检查入口](docs/deployment/gpu.md#container-supervision)重放固定 CPU 故障及清理。同名替换或无法确认停止时不得清空预约，不以此检查生成 GPU 凭证。
- 监督器准备好完整就绪记录后须核对原启动截止点，再排他发布。启动响应较晚时只在原任务期限内读取原实例，重试仍用最初的启动窗口。修改时分别验证实际迟启动与及时就绪后的迟读取，再用真实单卡验证正常提交。[启动观察决策](docs/adr/112-trusted-supervisor-readiness-observation.md)
- 半核工作负载的创建核验和就绪截止分别为同一起点后 5 秒和 10 秒，普通监督保持 5 秒。核对同一截止参数、故障探针剩余预算和原停止预留。变更后用 `scripts/container_supervision_acceptance.py` 重放真实迟分派、逾期创建和迟启动，再分别验证发布包及硬件。[时限决策](docs/adr/116-workload-launch-deadlines.md)
- 容器内 runsc 使用 `judge/container_runtime_service.py` 和 `judge/container_oci.py` 的独立配置及身份范围。
  按[嵌套运行时入口](docs/deployment/gpu.md#container-runtime)验证。固定 Moby 配置及七项额外调用不能改成 unconfined。完整运行时归档须先校验，外层代码和状态不得进入 guest。外层总配额与 guest 子配额必须分别说明。此开发路径不生成 GPU 凭证，未接入正式提交。
- 容器控制通信在 `judge/container_connection.py`、`judge/container_transport.py`。只对已持锁、完整配置核对后的容器 ID 启动固定桥接器，原启动握手通过前不发送任务。容器内关闭连接后须在原期限内通过 pidfd 等待原桥接进程退出，再结束主控制器。
  不能忽略 Docker exec 非零退出码或延长期限。不要加任意 exec、主机 socket 挂载或环境继承。断连不能重连续跑，关闭 CLI 不等于 guest 清理。按[通信验收入口](docs/deployment/gpu.md#container-transport)实测背压、错配、断连、取消和独立期限。不使用 GPU。

### 容器身份、创建与清理

- 持久容器身份在 `judge/container_journal.py`。先记录意图、再创建，启动前持久保存 ID。记录绑定私有安装身份、同一 daemon 和锁目录，不能靠当前 UID 或新源码认领旧任务。
  恢复只停止/移除已保存契约匹配的对象，归档前保留活动记录，不执行旧镜像、不直接释放数据库预约。修改后按[持久恢复入口](docs/deployment/gpu.md#container-journal)重放真实中断、旧制品和同名替换检查。
- 创建请求在 `judge/container_create.py` 绑定原客户端、daemon 和 socket inode。版本 4 的已发请求在空查询时保留。旧空 ID 归档由 `judge/container_create_recovery.py` 在原数据库预约或本地操作下核对，先保存原归档摘要与完整 ID 再退役。
  修改时重放迟创建、原引擎更换后的缺席、真实 PostgreSQL 和旧归档中断重试。[ADR-113](docs/adr/113-task-container-create-recovery.md)
- 同一 GPU 任务内外层重复清理时，只有第一次清理已确认的完整 ID 和原回执可进入只读复核。持原锁核对同一 daemon、原归档、活动记录及同名对象，结束时复读。缺失或变化保留原预约，核对通过后继续原异常和隔离流程。见 [ADR-108](docs/adr/108-confirm-original-task-cleanup.md)。
- 容器化可信控制端在 `judge/container_controller.py`。镜像内 UID/GID 0 必须映射到原非 root 操作者，按私有清单核对同一 socket、锁和 journal inode。不能改成宽松文件权限、挂整个用户目录或用第二套锁绕过竞争。Docker socket 只能给可信控制端，不能进入 Web、任务容器或 guest。只读 socket 挂载不限制 daemon API 权限。
  修改后按[控制端映射入口](docs/deployment/gpu.md#container-controller)重放真实 CPU 双向锁与跨容器接管，不生成 GPU 凭证。
- 数据库与容器清理绑定在 `core/gpu_container_recovery.py`，已通过可选 journal 接入宿主 worker 的启动、续检和取消恢复。先停止原对象，归档前后核对隔离状态、拥有者与原预约。DB 锁失败也保留可重试记录，不能释放额度或借用其他任务。维护身份统一由 `core/gpu_identity.py` 生成。
  修改后重放[数据库/容器联合检查](docs/deployment/gpu.md#container-database)，并验证旧宿主生命周期。CPU 清理结果不能签发 GPU receipt。

### 宿主进程与设备占用

- 容器内宿主进程归属在 `judge/container_processes.py`，只在显式挂载契约 v2/v3/v4 下启用。保留 v1 无宿主 procfs 的语义。可信控制端核对 procfs dev/inode、boot ID、递归只读和 rprivate，固定读取 stat/status/cgroup。不把 `..` cgroup 文本当作路径，不向任务或 guest 暴露挂载。归属绑定原 journal、容器 ID/启动实例、PID 1 出生时间和实际 cgroup。只允许同一活跃原进程的 OOM 标志 false→true，不改写标志或忽略其他变化。观察失败不等于设备空闲，不停止未知 PID。
  按[进程归属检查](docs/deployment/gpu.md#container-process-observer)及原控制端回归实测。CPU PID 证据不能替代 NVIDIA 进程来源与 CUDA 恢复检查。
- 容器 NVIDIA 管理查询在 `judge/container_monitor.py`、`judge/nvml_reader.py`、`judge/smi_inventory.py`。完整来源使用 v4 契约和管理制品 v2，同时固定 NVML 与 SMI。完整 XML 列表不按进程类型过滤，三类上下文必须是其子集，缺失、部分失败、来源冲突或超时不等于空闲。原 v3 仅保留上下文观察，不能自动升级为完整来源。只映射所选卡与控制字符设备。`nvidia-caps` 只能是私有 `/dev` 中的空目录。沿用同一原任务观察对象，不能重新认领 PID，也不输出原始 XML 或进程名称。
  按[只读管理检查](docs/deployment/gpu.md#container-device-observer)重放并保留旧契约兼容。没有实际 CUDA/其他/无上下文进程时记录证据缺口，不能擅自启动 GPU 程序补造证据或签发就绪凭证。
- 管理查询前须核对当前可信控制器与固定宿主 procfs 的 PID 命名空间一致，入口为 `HostProcessView.require_same_pid_namespace()`。只从固定 `self` 路径读取自身身份，不能用容器数字 PID 1 读取宿主 init。NVML/SMI 同时返回空仍可能是同一命名空间漏报。共享宿主 PID 仅限版本化契约中的可信 GPU 控制器，不扩展到 Web、无设备预检、编译、任务或 guest。旧记录仍按原参数停止/退役。背景和验证边界见 [RFC-032](docs/rfcs/032-gpu-observer-pid-namespace.md)。
- 宿主 PID 创建使用协调器 worker schema 3、本地控制器 schema 2。无设备预检不变。精确核对原安全选项，仅在 daemon 本来未启用 SELinux 容器隔离且保留默认 seccomp 时接受 Docker 自动附加的 `label=disable`。新发布从已核验归档读取 PID 协议字面量，镜像标签或旧 ready 记录不能代替。旧私有 PID worker 不能再次启动或用于曝光，但原停止、退役和本地清理保持可用。
- 活跃任务的 NVIDIA 采样通过 `OwnedProcesses.observe_owned()` 放在同一次完整前后核对内，查询后立即读取并复读全部 PID 身份。不要在采样与身份读取之间叠加容器检查，也不能以缓存、消失 PID 豁免或重新查询为空来掩盖未确认的归属。直接 PID 核对和受控终止边界保持原义，见 [ADR-087](docs/adr/087-gpu-pid-observation-order.md)。
- 当前清单中已退出但身份完整的成员可经 `read_observed()` 核对归属，仍须两次完整读取与原 cgroup。缺失、复用、部分读取和外部成员继续拒绝。原 PID 1、直接存活核对及受控终止保持严格要求，不能把已退出成员身份当作设备空闲，见 [ADR-089](docs/adr/089-exited-gpu-process-identity.md)。
- 完整来源使用 `observe_samples()` 在每个 XML 样本返回时立即核对成员，并绑定 pidfd。只在同次查询的最终核对中接受已绑定成员的明确退出。首次缺失、后续正面样本无法重新核对或身份变化仍拒绝。句柄逐次关闭，不跨查询缓存、不发信号，也不替代来源、原任务或空闲检查，见 [ADR-090](docs/adr/090-sampled-gpu-process-handles.md)。
- 新观察 schema 3 在原同一三秒期限内用两次完整 SMI XML 包围 NVML，保留两个样本，完整清单只能取 XML 列表并集，三类 NVML PID 仍须是其子集。旧 schema 1/2 语义不变。
  不能补入仅 NVML 出现的 PID、丢弃前次正面记录、循环重查为空或刷新期限。所有返回 PID 仍逐项验证原归属，见 [ADR-088](docs/adr/088-gpu-inventory-sampling-window.md)。
- 本地失败诊断只追加到原私有 journal 的 `local-failure.<nonce>.json`，并关联同 nonce 的控制器记录。仅保存固定类别、冻结平台位置及经过限定的 PID/字段。诊断不得保存错误正文、源码、配置或局部变量，不覆盖原记录，不遮盖原异常。诊断 PID 和 `ProcessDisappeared` 的附加字段不能作为归属、信号或清理依据。

### 设备映射、内核与评测结果

- 单卡任务配置在 `judge/container_devices.py`、`judge/container_gpu.py`。journal v3 保存同一 UUID、驱动、minor、UVM 注册与总预算，v1/v2 保持无设备原义。宿主/Docker/OCI 输入继续使用实际 UVM 注册，guest 节点由 `guest_nodes()` 按已审阅的 runsc 摘要单独投影，不能混用两侧 major 或接受任意 guest 编号。变更运行时须重新审阅映射并实测。
  恢复只按冻结映射停止原对象，不能把当前镜像或设备配置套给旧记录。嵌套 runtime 的节点检查不证明 CUDA 或 ioctl 隔离。[设备节点检查](docs/deployment/gpu.md#container-device-nodes)仍会映射真实设备，需要明确授权，“不占 GPU 的开发”不能自动视为允许此检查。保持只读根、私有命名空间和原 seccomp，不因挂载失败放宽权限。
- 容器内核调用在 `judge/container_execution.py`、`judge/container_kernel_flow.py`。准备身份、开始回调与原记录核对后才传源码。结果必须晚于任务 guest 清理、新 guest 正确恢复、外层原记录移除和空闲观察。原硬期限内的清理不能依赖已断开的通信回调，只能观察或删除原 guest。
  按[无设备调用链检查](docs/deployment/gpu.md#container-kernel-flow)重放 CPU 协议和取消边界。其固定 CPU 程序不编译源码，计时和结果不能作为 CUDA、正式环境、receipt 或 worker 验收。
- 源码发送前用原通道的 `check(force=True)` 完成开始回调之后的完整核对，并共享既有心跳时钟。不能仅靠尚未到期的周期检查跳过该边界，也不能叠加重复检查后延长预约。准备、编译、恢复和清理均占原绝对预算。真实参考解超时须保留原任务与时间戳，不能改写成绩或静默重发。
- 容器环境与执行适配在 `judge/container_environment.py`、`judge/container_adapter.py`，结算复用 `core/gpu_execution.py`。独立环境绑定整任务预算与镜像/驱动/管理/引擎身份。开始回调后再次核对，失败只清理原任务对象。控制镜像须携带完整 `EXECUTION_SOURCES`。历史成绩不能与当前源码比较或冒用宿主格式，不能用有效历史记录替代就绪检查。

### 容器启动检查与正式评测

- `scripts/container_worker_acceptance.py` 的无设备检查单独等待临时 PostgreSQL 容器创建。创建响应丢失时，只清理能核对身份且未启动的测试容器，不改变评测时限。用 `tests/test_container_worker_acceptance.py` 检查迟到、同名替换和超时，再用[无设备预检](docs/deployment/container-gpu-worker.md#测试数据库创建超时)核对真实容器和清理结果。
- 容器固定内核检查在 `judge/container_kernel_checks.py`，复用原 CUDA 目录和判定规则，仅接受维护目的、固定名称及随机挑战。嵌套 guest 使用独立清理报告，保存原状态与附着退出码。中断前须另行核对原 guest/附着进程活跃，事后已停止不能替代该观察。重复清理不能覆盖首次证据，私有标签不能冒充宿主容器 ID。
  修改后重放[无设备调用链检查](docs/deployment/gpu.md#container-kernel-flow)。CPU 夹具不能证明 CUDA、显存故障或完整启动通过。
- 容器资源启动检查在 `judge/container_isolation.py`，报告由 `container_isolation_protocol.py` 按原请求、目标和设备选择校验。九项检查及十七个新 guest 保留顺序、测量值与原清理证据，之后还须独立正确恢复。GPU 逻辑序号不能冒充物理 minor，任务回环不能冒充宿主回环。CPU 模式不得加载驱动或查询设备。使用同一[无设备调用链入口](docs/deployment/gpu.md#container-kernel-flow)重放资源成功和后续恢复失败。整个任务 OOM 或断连不得作为资源报告成功，也不能生成 GPU receipt。
- 容器控制器故障在 `judge/container_lifecycle.py`，固定握手与宿主共用 `controller_faults.py`。只有固定正确程序通过比较、原 guest 活跃后才能触发。独立期限只能观察，不能主动停止来造证据。完整发送触发后才可用原绑定对象观察退出，非空 NVIDIA 清单须在同次查询中绑定原任务与成员。只用本次原句柄确认退出，在原绝对期限内等待同一容器停止后重查完整空清单。未绑定成员、权限、来源冲突、替换或身份变化仍拒绝，不循环查询到空，也不缓存退出证据，见 [ADR-093](docs/adr/093-terminating-task-sampled-identities.md)。断连须保留仍活跃的原任务，再按 journal 清理。新正确恢复须换容器 ID 和 nonce，保留原锁/任务/预约和时间预算。预算边界比较原绝对期限，覆盖分数时钟与相邻浮点值，不加容差或刷新期限。 EOF 后及终止等待复用 `Channel.check()` 的原检查时钟，但每次都读取新容器状态。
  不能缓存退出证据，时钟过期仍执行完整回调，见 [ADR-091](docs/adr/091-controller-fault-observation-checkpoints.md)。按[无设备控制器故障入口](docs/deployment/gpu.md#container-controller-faults)核对主动清理前的原进程树消失、失败扣留和新恢复，不将其当作 CUDA 或完整启动凭证。
- 容器完整启动由 `core/gpu_readiness.py` 调用无数据库依赖的 `judge/container_startup_suite.py`。初始恢复在 `core/container_startup.py`，独立报告与私有身份在 `judge/container_readiness.py`。共用流程须校验调用者刚完成的原恢复，并执行全部后续检查，只返回完整证据。数据库预约、凭证与就绪事务仍由服务端负责。本地调用者不能导入旧报告跳过恢复，也不能借此获得 ready。原 journal、任务/预约和完整设备观察均须匹配。
  未完成的宿主任务不得重新标记为容器指纹。schema 2 凭证绑定实际宿主和安装身份，不能用容器 UID 0 冒充宿主 root。修改后按[容器启动组件检查](docs/deployment/gpu.md#container-startup)验证独立导入、失败/取消边界、实际 PostgreSQL 发布竞争与 Web 只读权限。测试替身和临时文件不证明 GPU 可用。
- 专用容器入口为 `container_gpu_worker`，部署统一见[容器 worker 指南](docs/deployment/container-gpu-worker.md)。固定镜像先核对完整应用源码，再从原私有状态读取配置。不继承外部 Django/数据库环境。最小权限检查复用 `scripts/deploy_database.py` 的授权定义，保留列权限和转授拒绝。`gpu-check` 不访问设备或发布 ready。
  只有正常 worker 才执行完整启动。新增应用 Python 文件须核对 worker 镜像源码范围。修改后重放实际无设备镜像/Compose/PostgreSQL 入口及原控制端恢复。`--initialize` 会查询设备元数据，需要已有授权，不能因为无设备验收通过便自行执行。

### 编译、驱动与资源配置

- 无设备 CUDA 编译与正式 runtime 共用 `gpu_runtime.compile_ptx`，只在经过验证的 gVisor guest 中处理源码。固定编译镜像使用独立契约及经过摘要校验的 NVRTC 库，不加 GPU、驱动、宿主挂载或宽松 seccomp。
  修改后重放[无设备编译检查](docs/deployment/gpu.md#container-compiler)，覆盖语义错解也能编译、错误分类及编译后清理。PTX 元数据不是正式成绩，不能据此发布题目或签发 GPU receipt。
- 容器内的可信编译调用在 `judge/container_compilation.py`，只使用原 journal 和版本化总预算。控制镜像须包含完整编译源码契约，不能借用宿主摘要或解释器。开始回调和原记录核对成功后才发送源码，结果须等原任务清理后返回。保留取消、平台故障与编译错误的区别。
  修改后重放[容器编译控制检查](docs/deployment/gpu.md#container-compilation-control)及原控制端接管。编译身份不是正式 GPU 环境，接入正式执行时须再纳入对应策略与完整启动检查。
- 本地 CUDA 驱动制品在 `judge/driver_artifacts.py`、`judge/container_driver.py` 与 `scripts/build_container_driver.py`。只从不可由普通用户改写的系统目录静态复制和检查库。清单、源码及镜像身份共同绑定，升级后重新构建。
  按[驱动制品检查](docs/deployment/gpu.md#container-driver)在无设备 guest 中验证加载、编译与清理，不在宿主加载库，不调用 CUDA 初始化，不把加载通过当作 PTX JIT、设备隔离或 GPU 就绪。四库配置不自动覆盖其他 CUDA 功能。保持原 journal 契约及编译镜像的无驱动边界。
- 容器资源配置在 `judge/container_contract.py`：`container-workload-v1` 限制整个任务，含监督器和运行时开销。不等同于 guest 子配额或 GPU 显存。原开发配置和 journal v1 保持冻结，新预算使用 journal v2。OOM 分类须观察本 cgroup 的超限事件，并先确认原 guest/进程树清理。不能只靠退出码或全局 OOM kill。固定宿主 PID 探针只在核对过的私有任务容器内运行，不接受源码或命令。
  修改后重放[任务预算检查](docs/deployment/gpu.md#container-workload)及两种记录的数据库恢复，不复用旧 GPU receipt。 私有 runsc guest 在 `container_oci.specification()` 固定 `oomScoreAdj=1000`，只提高原 sandbox/gofer 的淘汰优先级。不能降低宿主分数、改未知 PID、增大原配额或将整任务 OOM 算作通过，实际核对见 [ADR-092](docs/adr/092-nested-sandbox-oom-priority.md)。

### 本地公开样例与命令行工具

- 本地 `compile` 与 `recover-compiler` 在 `scripts/practice_cuda.py` 复用上述无设备编译调用。状态绑定原目录、锁/journal inode、安装身份和 daemon。逻辑锁 UUID 只代表编译工作区。公开包不能控制镜像、路径或设备，旧活动记录须先恢复。不得接管无标记目录或删除原记录。
  按[本地编译指南](docs/deployment/local-compiler.md)重放真实 CLI、SIGINT/SIGKILL 和原任务清理。编译成功只表示 PTX 生成，不计公开样例、正式成绩或 GPU 就绪。新模块随源码包交付，不为 Web 增加 Docker 访问。
- 本地 GPU 内部生命周期在 `judge/container_practice.py`，原物理状态绑定在 `container_practice_state.py`。初始化只接受未使用的原 v4 状态，不新建替代锁或接管服务端预约。操作先登记，再完整启动和执行公开任务，结果晚于清理、终态持久化及最后取消/身份核对。
  恢复只处理原操作的冻结任务，不使用新镜像、不发布 ready。worker 与协调器必须拒绝本地状态。按[容器启动组件检查](docs/deployment/gpu.md#container-startup)核对真实文件/SIGKILL和模型边界。外部 CLI/通信与硬件验收未通过前，不能宣称完整本地 GPU 工具交付。
- 本地固定控制入口为 `scripts/container_practice_entry.py`，协议和有界管道在 `judge/container_practice_protocol.py`、`container_practice_transport.py`。先核对原状态握手与完整环境，再发送公开源码。逐次执行完整启动，不接收客户端凭证。身份比较须区分布尔值和整数，发送源码前和返回结果前显式检查取消。
  恢复不构造执行适配器。宿主启动器还须核对原容器退出与清理，不能仅凭完成帧/EOF 返回成功。设计见 [ADR-077](docs/adr/077-local-gpu-controller-protocol.md)。
- 本地宿主状态在 `judge/container_practice_host.py`：客户端互斥只串行化命令，控制容器仍取得原物理锁。先绑定原 v4 目录、安装、socket、daemon 与标记，再持久保存外层记录。记录固定客户端锁 inode，旧记录变化时拒绝覆盖。
  恢复外层控制容器时不能先争用它持有的物理锁，不能替换缺失锁、删除内部任务或把清理当作 ready。设计见 [ADR-078](docs/adr/078-local-controller-host-ownership.md)。
- 本地原控制容器在 `judge/container_practice_controller.py` 登记。同时核对原 ID、名称、创建时间、冻结配置和启动时间。重开旧意图只能清理，不启动旧镜像。移除响应丢失也须有先前的原移除意图。
  按[宿主生命周期检查](docs/deployment/gpu.md#local-controller)重放真实 CPU 容器，测试入口和合成设备仅限验收夹具，不能加入生产无设备回退或代替固定 GPU 入口的完整协议/退出验收。
- GPU 本地公开测试使用 `execute-public`，仅接受公开用例并固定 Run。不能补造受保护样例或放宽正式 `execute`/Submit 校验。响应须带布尔 `formal_result: false`，不得带性能成绩或混用正式完成响应。结果仍晚于独立恢复及原容器清理。协议/适配器接口不替代本地完整启动、物理锁和持久任务恢复。见[公开任务决策](docs/adr/074-public-only-gpu-task-protocol.md)，修改后重放集中指南的 CPU/runsc 调用链，明确它不是 CUDA 实测。
- 本地 GPU 公开命令经 `scripts/practice.py` 和 `judge/container_practice_client.py` 调用原控制器，操作统一在[本地 GPU 指南](docs/deployment/local-gpu.md)。只有协议、原进程/容器成功退出和内部终态同时确认才返回结果。中断沿原物理状态恢复，不重放源码。
  验收同时核对正常命令退出码、完整阶段、公开结果及原状态清理。外围采样器完成或恢复成功不能替代测试命令成功。`build_local_gpu.py` 仅静态构建，`prepare-gpu`/`initialize-gpu`/`test-gpu`/`recover-gpu` 均可能访问设备，不得因“不占 GPU 的开发”而执行。CPU 管道验收与镜像构建不能证明硬件通过。

### 宿主评测进程的任务与恢复

- 私有控制器命名空间与工作目录在 `judge/gpu_namespace.py`，socket 在 `judge/gpu_transport.py`。保持环境变量白名单、完全断网、内核对端/cgroup 核对及预约身份绑定。用集中指南中的命名空间验收入口重放实际连接和终止。未停止、身份不符或仍有挂载的目录不能递归清理。此控制通道只连接受信进程，不能代替 guest 隔离、设备恢复或正式准入。
- 共用离线制品与运行环境在 `judge/gpu_artifacts.py`、`judge/gpu_environment.py`，控制命令由 `judge/gpu_command.py` 有界执行。
  修改后按集中指南重放固定 CPU 的实际 runsc 验收。CUDA 仍须显式准备单卡和编译器。输出超限时先关闭并终止附着客户端，再独立核对、终止和等待自有容器。不能把关闭管道视为 GPU 清理完成。保留私有存储、空 hook 目录、固定镜像校验和子进程独立 home，不继承操作者配置来修复启动失败。
- 异常存储回收在 `judge/gpu_recovery.py`，固定入口为 `judge/gpu_recovery_entry.py`。先持锁确认原服务停止及 cgroup 为空，再用独立回收服务核对预约、目录 inode 和 UID/GID 映射。
  不能打开旧容器数据库、根据旧 PID 发信号或执行遗留目录中的程序。保留失败现场和身份记录，按集中指南重放实际 CPU 异常恢复。文件删除成功不证明 GPU 恢复，也不能直接释放设备预约。
- GPU 执行连接在 `judge/gpu_adapter.py`、`judge/gpu_controller.py` 和 `core/gpu_execution.py`。运行时身份核对及开始执行登记之前不发送源码。结果须等待独立正确解恢复、存储和整服务清理及设备空闲。错误清理保留同一服务实例的调用身份，不重建对象绕过核对。协议/PG 替身测试和准备前的实际拒绝检查不证明 CUDA、恢复或性能成功。正式启动 receipt 和产品准入仍须真实验收。
- GPU 启动恢复在 `core/gpu_startup.py`：接管先隔离停用，保留原预约，先停止全部已知旧服务再处理目录。无任务时仍按每卡固定身份找回中断的维护服务。所有副本与升级共用原私有工作根及锁目录。维护消息不含学员输入，恢复完成仍不能直接标记 ready 或签发凭证。
  修改后重放实际 PostgreSQL 与四项 CPU 异常恢复检查。`core/gpu_resources.py` 也在 CPU 策略摘要中，更新后须使用当前策略重新执行真实 WASI 探针，不能沿用旧 receipt。

### 宿主评测进程的启动检查

- 启动资源检查在 `judge/gpu_isolation.py`，由维护协议调用，并由集中指南的 CPU/runsc 入口重放同一模块。核对完整九项检查、十七个容器清理及每次故障后的重新运行。CPU 模式不能满足 GPU 模式。PID 探针只执行 `judge/gpu_host_pids.py` 中的固定可信代码，在私有命名空间专用叶组实测宿主上限，不能代入学员输入、程序或路径，也不能把虚拟 guest 进程数等同于宿主任务数。部分结果、配置字段或单元替身不能生成就绪凭证。
- 固定 CUDA 启动用例在 `judge/gpu_kernel_checks.py`。维护请求只传已审阅用例名和随机挑战，不能增加任意源码或命令入口。核对预期 verdict、编译完成、实际容器身份和后续独立正确解恢复。编译后取消、附着客户端退出、准备故障和控制通道失联须分开。任意异常不能作为故障探针通过。CPU 管道测试不证明 CUDA 或容器清理，单项成功不签发就绪凭证。
- 整控制器故障协议在 `judge/gpu_lifecycle.py`。匹配本次就绪和触发挑战后才接受断开。硬期限必须在显式停止前观察整 cgroup 为空。失联则先观察仍存活，再监督终止。旧调用及目录清理成功前不得创建新维护调用。
  修改后重放集中指南中的[控制器故障检查](docs/deployment/gpu.md#不占-gpu-的控制器故障检查)，CPU 结果不代替 CUDA 恢复、完整总预算或凭证验收。
- 完整启动编排在 `core/gpu_readiness.py`，私有凭证在 `judge/gpu_receipt.py`。只有二十四个必需阶段和完整报告均通过，才能发布本次所有者的凭证并在行锁下确认原预约恢复。不从外部 JSON、部分报告或 CPU 结果生成运行凭证。
  保留双时钟期限、主机 boot ID、锁所有权和私有文件检查。空闲心跳核对实际设备并在同一事务内锁定身份和刷新健康。相关改动需真实 PostgreSQL 验证发布/就绪竞争。测试替身及临时文档不能作为 GPU 验收证据。
- GPU worker 生命周期在 `core/gpu_worker.py`，命令与配置统一见 [GPU 指南](docs/deployment/gpu.md#gpu-worker)。每次进程启动完整重检，领取和结算在设备身份行锁下核对当前凭证。信号处理器只设置标志。退出沿原服务实例清理、撤销就绪并保留尚未恢复的预约。取消后恢复前后均核对原预约，正常到期才可完整续检，损坏或身份变化不能当续期处理。
  修改后验证真实 PostgreSQL 竞争及自有子进程信号。不以运行时替身证明 CUDA 或容器化部署成功。

## 文档与 Git 提交

### 提交、版本与变更日志

1. 新提交遵循 [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)。标题写成 `type(scope): description`，范围可省略。新功能用 `feat`，修复用 `fix`，纯文档改动用 `docs`。不兼容变更在冒号前加 `!` 或在页脚写 `BREAKING CHANGE: ...`，说明影响与迁移办法。
2. 项目版本遵循 [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html)（SemVer）。按公开接口的兼容性选择 `MAJOR.MINOR.PATCH`。发布时核对 `pyproject.toml`、`uv.lock`、变更日志与 Git 标签。开发期的 `0.x` 规则和预发布版本对照见[贡献指南](CONTRIBUTING.md#versioning)。例如，标签 `v1.0.0-rc.1` 对应 Python 项目版本 `1.0.0rc1`。保留已发布版本、标签和制品。
3. 按 [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) 维护 [CHANGELOG.md](CHANGELOG.md)。随功能改动把对使用者有影响的变化写到 `Unreleased`，按 `Added`、`Changed`、`Deprecated`、`Removed`、`Fixed`、`Security` 分类，只写有内容的类别。发布时将对应条目移到 `## [X.Y.Z] - YYYY-MM-DD`，最新版本在前，补上版本链接。构建摘要、测试详情和操作日志留在验收文档。

### 提交前检查

- README 面向首次使用者，说明当前能力、快速体验、真实评测、自部署与开发入口。历史执行细节放对应验收文档。保持需求追踪、RFC/ADR、使用指南和 CHANGELOG 与实际行为一致。
- 部署操作统一维护在 [docs/deployment/](docs/deployment/README.md)：首页负责方案和场景选择，专页负责对应操作。README 只保留最短启动入口，旧文档路径只做跳转。新增部署选项时同步更新选择表，避免在多处复制完整步骤。
- 每完成一项可单独审阅的改动就用 **git commit** 提交。写清问题、改动和验证结果。提交前检查差异，只包含本次任务文件。未完成或未验证部分必须如实说明。用户未要求时不推送、不改写既有共享历史。
- 不使用 `git add .`、reset、clean 或 stash 来掩盖混合工作区。已经存在的用户暂存内容应保持原状。
- 按当前检出分支的实际状态提交。如果遇到早期工作区（`master` 尚无提交、`PRD.md` 已暂存），先用 `git log codex/full-product` 核对历史。此时用临时索引或隔离工作树向 `codex/full-product` 追加提交，保留用户的 HEAD 和索引。未跟踪的文件也可能有历史，勿擅自切换或重置工作区。
- 不提交 `.env`、密钥、恢复码、数据库、真实用户代码、运行凭证、缓存或测试截图。临时日志可能包含敏感内容，保存和分享前检查。

## 尚未具备的外部条件

关于 GPU 题型、托管 CI、部署目标和公开运营授权，进度以[需求追踪](docs/requirements.md)为准。没有经过验证的 GPU 隔离、资源预算和真实正确性/性能检查时，不开放 GPU 提交。不要自行修改共享 daemon、驱动、主机服务或批准项目许可证。在已有授权内完成可逆开发，新增外部运营决定由维护者明确。
