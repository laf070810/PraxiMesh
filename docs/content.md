# 内容规范与贡献审核

完整包沿用 `content/schema.json` 版本 1。源码新站的默认目录组合 CPU 基础包、两道 CUDA 题、NumPy Attention、CUDA 矩阵乘法优化实验、[观测站里的动态规划](observatory.md)、[小型神经网络](tiny-network.md)、[双光子质量谱](diphoton.md)、[Mini Transformer](mini-transformer.md)、[Mini Git](mini-git.md)、[加权拟合教程](interactive.md#fit)、[HTTP 便签服务](http-notes.md)、[虚拟内存](virtual-memory.md)、[探测车的最后一天](rover.md)和[从像素到边缘](image-edges.md)。内容加载器只解析数据。`content_check` 检查结构、引用和必要前置关系，参考实现与错解通过下文的隔离评测验证。当前题量和路径数见[项目首页](../README.md#可以做什么)。

## 知识组织

给每个条目分配小写 ASCII 短标识（slug）。标题、译文或所属领域改变时保留这个 ID。新增概念前，先搜索标题和 aliases，避免一词多建。同一内容包内的标题和别名应唯一。发现重复概念时，先用 RFC 讨论合并和旧 ID 的迁移方案，保留历史题目。

领域和主题用于导航。一个概念可以属于多个领域或主题。教程引用概念，学习路径通过 steps 列出教程或题目。通用概念的名称尽量不加编程语言前缀，题目本身按评测要求声明 Python、JavaScript 或 CUDA。

| 关系 | 读者会看到什么 |
| --- | --- |
| `required` | 理解当前概念所需的基础 |
| `recommended` | 遇到困难时可以回顾的知识 |
| `related` | 可继续探索的相关概念 |

必要前置关系不能成环，横向关联可以成环。不要重复声明同一条关系、引用自身或给同一目标添加相互矛盾的关系。

中英文内容共用同一个 ID。译文绑定原文摘要，题目译文还绑定具体版本。缺少译文时会显示中文并标明回退。导入方法见[本地化指南](localization.md)。

## 一道题的完整契约

将练习直接考察的知识点填入题目的 `concepts`，在各知识点的 `relations` 中分别声明必要基础或复习建议。题面只展示直接前置，每项注明使用它的概念。跨包引用跟随当前发布状态，`related` 仍只用于横向探索。详情见[题面示例](editor.md#prerequisites)。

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
3. 在隔离的测试 worker 上运行所有参考实现和典型错误变体。内容贡献同样不可信，不允许在 Web/CI 宿主直接 `exec(reference)`。组织投稿在独立站点用普通 Run 和 Submit 核对公开样例及正式结果。[官方题库复验](#reference-review) · [组织投稿](#组织投稿的题库)
4. 官方内容由维护者审核后运行 `content_import`，在一个事务内替换未由组织包管理的内容：该范围内缺失 ID 会下线，旧记录及题目版本保留。导入拒绝覆盖已归属组织包的 ID，并在全量撤回时排除这些 ID。
5. 已存在的 `(problem_id, revision)` 不可修改；更新题意、测试、环境契约或参考实现都增加 revision 并写 changelog。历史提交保留旧版本数据和摘要。导入旧版本不能自动回滚当前版本。

路径进度按当前题目版本正式通过的记录统计。公开样例运行和旧版本成绩保存在个人提交历史中。撤回路径或题目后仍可查阅原有记录。正式版权/许可和独立审核尚未完成前，内容包的 `LicenseRef-Pending-Maintainer-Approval` 表示内部开发状态，不能当作可再许可素材。

<a id="add-lessons"></a>

### 给已有目录补充课程和挑战

已有站点按[部署指南](deployment/README.md#add-lessons)预览并选择 `observatory`、`first-regression-2027`、`tiny-network`、`diphoton`、`mini-transformer`、`mini-git`、`fit-weights`、`http-notes`、`virtual-memory`、`rover` 或 `image-edges`。发布命令只使用当前应用收录的内容。新增或修订其他内容时，仍按上面的流程审核、发布。

2027 年 1 月 1 日，在独立 SQLite 数据库中还原与 `7f0d408` 摘要一致的 63 个知识节点和 29 道题。补入观测站课程、英文译文和新活动后，共有 71 个节点、32 道题和两项活动。预览前后数据库文件的 SHA-256 一致。首次发布后重复执行，文件摘要也没有再变。

另用 `scripts/browser_acceptance.py --observatory --extend-lessons` 从相同的旧题库开始。在通过 140 项启动检查的 WASI 站点上，测试账号提前报名回归挑战，打开观测站路径。运行样例和正式答错后进度都为零，随后按第三题、第一题、第二题的顺序正式通过，进度依次变为 1/3、2/3 和 3/3。

在临时 PostgreSQL 中，两名发布者同时添加相同内容，只有一方新增三道题和一项活动。改动挑战依赖的题目版本后，同时发布两项会整批回滚。另从 26 道题的基础目录验证了 Compose 初始化服务使用的安装记录、角色和管理命令，新增三道题后 Web 角色能读到原账号的资料。这里使用了实际 PostgreSQL 和当前源码，未切换常驻站点的镜像或目录。

最初的管理工具改动改变了初始化程序的文件摘要，旧站的状态查询因此被拒绝。恢复原文件后，已对照 `7f0d408` 发布清单逐项核对 10 个兼容性文件，并在原站重新读到服务和队列状态。`tests/test_compose_preparation.py` 使用该清单中的固定摘要检查兼容性。

<a id="reference-review"></a>

### 复验官方题库的参考解和错解

在独立的 Linux x86_64 开发环境中准备包含 NumPy 的 format 4 WASI 运行包，配置 `JUDGE_WASI_BUNDLE`、`JUDGE_WASI_SHA256`，并将 `JUDGE_RECEIPT` 指向本次检查的私有文件。以下命令先验证实际隔离环境，再用正式提交的评分规则重放 CPU 题。[WASI 与 NumPy 配置](deployment/wasi.md#numpy)

```sh
export JUDGE_BACKEND=wasi
.venv/bin/python manage.py sandbox_check &&
  RUN_SANDBOX_TESTS=1 .venv/bin/python -m pytest -q \
    tests/test_sandbox_integration.py::test_every_reference_and_constant_mutant \
    tests/test_sandbox_integration.py::test_targeted_mistakes_and_forged_scores \
    tests/test_numpy_attention.py::test_real_numpy_references_and_targeted_wrong_programs \
    tests/test_observatory.py::test_real_observatory_solutions \
    tests/test_tiny_network.py::test_real_network_solutions \
    tests/test_diphoton.py::test_real_diphoton_solutions \
    tests/test_mini_transformer.py::test_real_decoder_solutions \
    tests/test_mini_git.py::test_real_mini_git_solutions \
    tests/test_http_notes.py::test_real_http_notes \
    tests/test_virtual_memory.py::test_real_paging_solutions \
    tests/test_rover.py::test_real_rover_solutions \
    tests/test_image_edges.py::test_real_image_solutions
```

如果只改了一门课，可以保留启动检查和对应的测试。例如，修改灰度图样例后，运行 `tests/test_image_edges.py::test_real_image_solutions`。核对错解时要看具体判分。把滤波核翻转的程序应当得到答案错误，解释器启动失败不能算作识别出了这种错误。

下表按题库文件统计。每题有一份参考解，用例数包含公开样例。错解数只统计针对特定错误设计的程序，不含额外的固定输出检查。各链接记录了该课程单独复验时的环境和结果。

| 课程 | 题目 | 用例 | 针对性错解 |
| --- | ---: | ---: | ---: |
| [CPU 基础包](acceptance-editor.md#answer-feedback) | 26 | 187 | 69 |
| [NumPy Attention](acceptance-numpy-attention.md) | 1 | 7 | 4 |
| [观测站里的动态规划](#observatory-review) | 3 | 33 | 9 |
| [小型神经网络](#network-review) | 3 | 31 | 10 |
| [双光子质量谱](#diphoton-review) | 3 | 32 | 13 |
| [Mini Transformer](#decoder-review) | 4 | 42 | 17 |
| [Mini Git](#mini-git-review) | 4 | 44 | 19 |
| [HTTP 便签服务](#http-notes-review) | 4 | 52 | 20 |
| [虚拟内存](#paging-review) | 3 | 34 | 18 |
| [探测车](#rover-review) | 3 | 34 | 20 |
| [图像滤波](#image-edges-review) | 4 | 46 | 26 |
| [CUDA](deployment/gpu.md#cuda-content) | 2 | 12 | 6 |
| 合计 | 60 | 554 | 231 |

基础包的题目与错解分别在 `content/starter.json` 和 `tests/incorrect_solutions.json`。NumPy 题包含大分数输入，可以识别直接取指数导致的溢出。解码器练习用前一步返回的缓存继续计算。两道 CUDA 题需要独占显卡，从临时站点的普通评测接口提交。

<a id="image-edges-review"></a>

### 从一个邻域到整张特征图

[从像素到边缘](image-edges.md)包含四道 Python 题，分别有 10、12、11、13 个用例，每题公开三个。`tests/test_image_edges.py` 先补全边界，叠加九份平移后的灰度矩阵，再按步幅取点。最大值坐标按块号分组检查，最后一题的方向差分从两个相邻的一阶差分相加得到。

WASI 通过 140 项启动检查后，四份参考解在 Run 和 Submit 中都通过。26 份错解全部判为答案错误，包含翻转权重、遗漏不完整小块、丢失符号、把强度阈值写成严格大于和按坐标重排列结果。

`scripts/browser_acceptance.py --image-edges --extend-lessons` 从原来的 29 道题开始增补。在中英文页面选择特征图中的格子、改变边界和步幅，关闭脚本后仍有手算示例。公开运行和正式错解都没有增加通过题数。先做检测器，再依次完成前三题，路径和个人记录都显示四题通过。用 `--interface` 可另查在线翻页及断网实验。

<a id="rover-review"></a>

### 还剩几天，探测车该怎么走？

[探测车的最后一天](rover.md)有三道 Python 函数题，依次为 10、12 和 12 个用例，每题公开 3 个。用 `tests/test_rover.py` 把每个动作拆回四张票，逐张核对即时奖励和下一站的价值。第二题从每个起点向前传播概率，第三题用精确分数递归比较选择。一个用例中，两种方案只差 1 / 4¹¹ 分，先舍入到小数点后两位就会把它们当成并列。

2027 年 1 月 1 日，独立环境通过 140 项 WASI 启动检查。三份参考解的 Run 和 Submit 都通过，20 份典型错解均判为答案有误，包括把同一轮的新值用于另一个起点、忽略到达终点当天的分数和选错并列动作。另从题库下载这三道题并用[批量命令](local-practice.md#batch-test)检查了 9 个公开样例。

用 `scripts/browser_acceptance.py --rover --extend-lessons` 从原来的 29 道题开始。先运行一次、正式答错一次，进度仍为 0 / 3。跳到最后一题并通过后，推荐回到第一题。三次正式通过后，路径和「我的学习」都显示 3 / 3。临时 PostgreSQL 数据库另查了并发发布、新站安装和中断恢复。

用 `scripts/browser_acceptance.py --interface` 检查断网的中英文课堂。在五档爬坡成功率下，逐行核对六种剩余天数、两个起点的最佳得分。再用键盘切换起点，验证最后一天从山脊下山和还剩两天时留下观测的收益。

<a id="paging-review"></a>

### 逐次核对页面置换和写回

[分页器练习](virtual-memory.md)有三道题，各有三个公开样例，正式评测分别使用 10、12、12 个用例。`tests/test_virtual_memory.py` 用位运算拆分地址，用装入顺序核对 FIFO，从访问历史倒查最近使用过的不同页来核对 LRU。对象题再按实例记录哪些写入尚未写回，检查读命中、换出和 `flush()` 的影响。

在 WASI 下，三份参考实现都通过了样例和正式评测，18 份针对性错解均判为答案有误。用 `scripts/browser_acceptance.py --virtual-memory --extend-lessons` 在 29 道题的旧目录补入这条路径。用键盘回放访问序列、改容量、换页号，再从第三题开始完成三份正式提交。中英页面共用同一进度。

<a id="http-notes-review"></a>

### 旧草稿会覆盖新便签吗？

[HTTP 便签项目](http-notes.md)用三个函数分别处理路由、读取和条件检查，第四道题在同一对象上连续调用请求处理方法。每题有三个公开样例，正式用例依次有 16、10、12、14 个。用 `tests/test_http_notes.py` 从成功写入和删除的历史重建每一步应该返回的内容。最长的场景有 64 步。另一个场景把同名便签写进 8 个不同的实例，再倒过来依次读取。

2027 年 1 月 1 日，独立 WASI 运行包通过 140 项启动检查。四份参考实现的公开运行和正式提交都通过，52 个用例与预期一致。20 份错解全部判错，覆盖了把空白当作删除、忽略过期标签、删除后重用编号、多个名称共用编号和实例共享状态等问题。

用 `scripts/browser_acceptance.py --http-notes --extend-lessons` 在含 29 道题和传感器项目的临时站点增补课程。运行样例后交一次错解，项目和学习路径都保持 0/4。先通过集成题，再完成其余三题，两处进度均为 4/4。六次评测分别有独立的任务编号。在中英文页面和离线文件里依次保存两个草稿，第二次收到 412，读取新版后仍能查看两份文字，合并后保存成功。

在新建的 PostgreSQL 数据库里核对初装与中断恢复。加入便签项目时，目录里的 50 道题都与审核过的版本摘要相符。两个发布者同时向原目录增补课程时，Mini Transformer、Mini Git 和 HTTP 便签服务各生成一份项目修订和四个阶段。每个项目和它的题目均由同一次操作写入。

<a id="mini-git-review"></a>

### 暂存与提交到底保存了什么？

[Mini Git](mini-git.md) 用一个文件名到文本的字典表示快照。四道题各有 3 个公开样例，正式评测分别有 10、10、12、12 个用例。最后一题要求保存每次提交的独立副本。若所有历史记录都指向会继续修改的字典，连续两次提交就能看出问题。

复核时按每个路径回看最近一次暂存，再找这次暂存之前最后一次写入或删除。用这份记录独立重建每次提交，对照操作顺序、快照内容和未提交的改动。合并用例还交换了两个分支的位置，检查结果和冲突顺序是否一致。

2027 年 1 月 1 日，独立 CPU 运行包通过 140 项 WASI 启动检查。四份参考解均通过公开 Run 和正式 Submit，44 个用例的结果都与预期一致。分别针对漏掉删除、比较方向弄反、合并空文件、让新改动污染历史等问题准备了 4、4、5、6 份错解。19 份都判为答案有误。

用 `scripts/browser_acceptance.py --mini-git --extend-lessons` 在原有 29 道题和传感器项目的测试站点增补课程。打开中英文教程，依次试过暂存、清空、删除和重建同名文件。样例通过和正式答错后两处进度都为 0/4，先通过回放任务后都显示 1/4。关闭 JavaScript，在 320 像素宽的英文页面从「我的项目」返回第一阶段。完成剩余三题后两处进度都达到 4/4，六次评测分别有独立的任务编号。另在临时 PostgreSQL 数据库验证全新安装、初始化中断后恢复和两个发布者同时添加同一课程。当时新站的 46 道题和两个新增项目的阶段均按完整版本摘要核对。

<a id="decoder-review"></a>

### 整段解码和逐步推理能对上吗？

[手写 Mini Transformer](mini-transformer.md)包含 4 道题，每题 3 个公开样例。正式评测依次检查 10、10、11 和 11 个用例。因果注意力覆盖未来值改变、极端分数和不同的查询与值宽度。层归一化覆盖常量行、近常量行和单特征。后两题包含非对称投影、矩形前馈矩阵和七行旧缓存。

用 64 位有效数字的十进制运算生成预期结果。复核时用逐项更新的加权平均计算注意力，每次读到更大的分数时调整累计权重。每一行归一化用总体方差。42 个用例在绝对和相对容差 `1e-10` 下与复核结果一致。正式评测的两种容差均为 `1e-7`。

通过 140 项启动检查后，在 WASI 中运行参考解，四道题的公开运行和正式提交都通过。17 份错解均被判为答案错误，包括提前读取未来位置、用样本方差、转置输出矩阵和丢掉旧缓存。对第三题的 11 条输入序列，另从空缓存开始逐步调用第四题的参考解，共处理 41 个位置。每一步都核对了当前行分数、保留下来的旧键值和追加的新行。

在原有 29 道题和传感器项目的独立站点上，用 `scripts/browser_acceptance.py --mini-transformer --extend-lessons` 添加解码器课程。运行样例和提交错解后，学习路径和工程项目进度都为 0/4。先通过最后一题，再完成前面三个阶段，两处进度都达到 4/4，项目中的四条链接分别指向这次试做的正式成绩。

在同时包含双光子课程和解码器项目的新站，用 `scripts/browser_acceptance.py --mini-transformer` 从完整目录开始，两处进度同样达到 4/4。两次试做各产生六个任务，临时账号已删除。独立的 PostgreSQL 验收核对了 42 道题及四个解码器阶段绑定的版本，还检查了初始化中断恢复、并发增补、同名冲突和整批回滚。

<a id="diphoton-review"></a>

### 双光子质量谱的公开样本和正式评测

2027 年 1 月 1 日，[双光子课程](diphoton.md)在原有 35 道题和 11 条路径之后追加了 9 个节点和 3 道题。四动量、直方图和边带扣除分别有 11、10 和 11 个用例，每题公开 3 个。独立核对使用四动量的两种等价写法、逐箱计数以及逐箱求和的方差公式。合成样本中的 22 对光子逐行满足光子的能量动量关系，得到的质量列表、计数和两个窗口的产额与公开样例一致。

通过 140 项 WASI 启动检查后，三份参考解的公开运行和正式提交都通过了。13 份针对性错解均被判为答案有误，包括漏掉纵向动量、把末边界填进最后一箱、按箱数缩放本底和把负产额截成零。

在临时旧站运行 `scripts/browser_acceptance.py --diphoton --extend-lessons`，从 29 道题的目录只增补这门课。先通过原点积题再加入路径，进度为 1/4。运行样例和答错一次后仍为 1/4。先做最后一题，再做前两题，最终进度为 4/4。新站的同一流程也完成了四次正式通过。网站和离线课堂都在桌面和手机上下载了同一份 CSV，十种窗口组合的显示结果与独立计算一致。另用临时 PostgreSQL 检查单课发布、并发增补和中断恢复。已有站点保持原目录。[设计决定](adr/162-diphoton-spectrum.md)

在 320、361、390、540、768、1024 和 1440 像素宽度下检查了中英文页面。质量谱的每条横轴刻度都在图内。相邻标注在手机上分两行显示，质量区间、计数和区域三列的文字都在各自的单元格内。

<a id="network-review"></a>

### 从预测到第一轮更新

2027 年 1 月 1 日，[小型神经网络路径](tiny-network.md)加入默认目录。三道新题各有 3 个公开样例，正式提交依次检查 10、10 和 11 个用例。通过 140 项启动检查后，在 WASI 中运行三份参考解，公开运行和正式提交均通过。十份针对性错解都被判为答案错误，包括用更新后的权重传回误差、在 ReLU 零点取导数 1 和漏除样本数。

`tests/test_tiny_network.py` 用有理数单独复核每个参数的预期值。先按原参数确定每个样本激活了哪些单元，恰好为零的单元保持关闭。固定这些开关后，只改变一个参数，预测对它是一次函数或常数，平方损失至多是二次函数。因此把该参数加一和减一，两次损失之差除以二就能精确得到原位置的导数。若每次都重新判断开关，跨过折点时这个方法就不成立了。

用 `scripts/browser_acceptance.py --tiny-network --extend-lessons` 可以从原有的 29 道题开始。在独立站点增补这一条路径后，中文桌面和 320 像素宽的英文手机页面都能从首页打开它。两种输出权重各试了四组输入。关掉 JavaScript 后仍可阅读异或推导。

学员先通过梯度热身题，再加入路径。运行样例和提交错解后进度都保持在 1/4。先解出最后一题，再做隐藏层和预测，进度依次为 2/4、3/4、4/4。游客打开成绩会转到登录页。六次评测对应六个任务，临时账号已删除。PostgreSQL 的独立检查覆盖全新安装、初始化中断后重试，以及两名发布者同时增补内容。

<a id="observatory-review"></a>

### 观测站练习的手算与实测

2026 年 12 月 31 日，三道新题的 33 个用例分别用独立算法核对。小规模日历和预约枚举所有选择，网格枚举整条路线。长日历按可选的最多夜数计算，互相衔接的预约可以全部接受。20 × 20 的免费网格要走 38 步，选其中 19 步向下，共有 35,345,263,800 条路线。

| 练习 | 公开样例 | 正式用例总数 | 典型错解 |
| --- | ---: | ---: | --- |
| 隔一晚再观测 | 3 | 11 | 忽略冷却期、只考虑同一奇偶性的夜晚、强制选择负收益的夜晚 |
| 把镜片送上山 | 3 | 12 | 漏算起点、只数入口、把封路当作免费 |
| 把望远镜借给谁 | 3 | 10 | 拒绝相接的时段、优先最早结束、优先单场最高分 |

在通过 140 项启动检查的 WASI 环境中，三份参考解的 Run 和 Submit 全部通过，九份错解都得到答案错误。

第二篇教程还提供[互动地图](observatory.md#把镜片送上山)。在中英文页面分别用键盘切换九格地图上的六条最低成本路线。封住中心格后费用仍为 5，路线从六条降为两条。对「绕行山谷」做同样的操作，费用从 5 升至 7。全程免费时封住仓库的两个出口，结果从 `[0, 2]` 变为 `[-1, 0]`。地图只在匹配原文的教程里显示，原文改版后不会沿用旧图。

准备好同一套 WASI 运行包和 Chromium 后，可以用 `.venv/bin/python scripts/browser_acceptance.py --observatory` 重放做题过程。独立站点上，中文桌面和 320 像素宽的英文手机页面都能从首页进入路径、筛选出三道题、在教程和题目间往返。测试账号加入路径后，运行第一题样例和提交错解时进度仍为 0/3。先通过第三题，再通过第一、二题，进度依次变为 1/3、2/3 和 3/3。「我的学习」先推荐第一题，再推荐第二题。游客打开成绩链接会转到登录页。测试账号已删除。

### 组织投稿的题库

组织的所有者或教师提交带来源和授权声明的题包。独立审核人核对投稿摘要并作出决定，可信维护者通过 `org_package_publish` 发布对应修订。发布后的题目地址为 `/problems/<组织>--<题库>--<本地题目 ID>/`。[组织角色、审核和发布命令](rfcs/009-organizations-and-packages.md)

一个题库可以引用另一个题库已发布的知识点。共享知识点撤回后，学员仍可按标题找到其他题库独立发布的练习，继续阅读教程和查看自己的记录。Learn 和 Practice 会移除指向该知识点的链接、前置关系和筛选匹配。共享知识点以原 ID 和类型重新发布后，链接自动恢复，使用它的题库无需重新投稿。

可在独立测试站点使用相同的组织命名空间、题库名和投稿内容演练。用维护者控制的测试学员账号在 Practice 搜索题目标题，先运行公开样例，再正式提交错解和参考实现。核对公开与正式测试的数量、实际判定、题目修订和源摘要。测试站点的 `org_package_withdraw` 只撤回该包拥有的内容。确认题目从题库消失后，原学员仍可在自己的提交记录中查看当时的代码和成绩。实际站点使用本次测试所对应的投稿摘要核对待发布修订。

`.venv/bin/python scripts/browser_organizations.py --local` 在关闭判题的临时库验证投稿、检索和撤回。要验证实际成绩，可运行[冻结镜像验收](deployment/releases.md#重放镜像验收)，在输出目录的 `release-advanced/organizations-browser.json` 查看投稿摘要、题目版本和逐次评测结果。

在 `bff0e2f` 的独立 SQLite 站点上，两个经审核的题库共享一个知识点。上游撤回后，中英文浏览器仍能按标题找到下游题目。对这道题，去重求和的错解通过了 2/2 个公开样例，正式提交仅通过 4/6，正确实现通过 6/6。重新发布上游后，学员仍能看到已读标记，私有导出中的一次 Run 和两次正式提交均与重新发布前逐项一致。撤回期间首页、题库及学习路径共处理 120 次 HTTPS 请求，8 个并发客户端均成功，p95 为 0.244 秒。发布、撤回和类型变更也在独立 PostgreSQL 测试库验证。可用 `.venv/bin/pytest -q tests/test_organizations.py -k 'filters_follow_published_dependencies or links_follow_withdrawal'` 重放链接和筛选回归。

经典 Docker 和 containerd 的固定安装包也已在 CPU 与单卡站点重放上述投稿、撤回和重新发布流程。[四种安装包的实际成绩](acceptance-compose-postgres.md#shared-knowledge-package)
