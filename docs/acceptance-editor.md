# 浏览器编辑器与页面对齐验收

浏览器编辑器最初于 2026-10-31 验收。使用和构建说明见[编辑器指南](editor.md)，设计见 [RFC-020](rfcs/020-browser-editor.md) 与 [ADR-021](adr/021-browser-editor.md)。

<a id="unicode-source"></a>

## 从 CLI 到网页编辑 20,000 个 Unicode 字符

2026-12-02，用 CLI 正式提交一份含 `🧮` 注释的 JavaScript 解答，真实 WASI 评测通过 7/7。源码有 20,000 个码点、39,762 个 UTF-16 单元、79,294 个 UTF-8 字节。在旧版 `3f11299`，从成绩页打开它再按退格键会被编辑器拒绝。关闭 JavaScript 后，普通文本框粘贴同一份代码只留下 10,118 个码点。另一份 20,000 个字符的中文注释解答经普通表单编码后，请求体达到 178,399 字节，服务器返回 400。

修复后的 Chromium 从原成绩打开代码，修改末尾一个字符并通过正式评测。普通文本框也能完整粘贴前一份代码。中文注释解答通过原生 multipart 表单提交，请求体为 60,151 字节，正式评测通过。三次提交的原文及最后的草稿均从账号私有导出逐字核对。两次独立测试站点各自通过 140 项 WASI 启动检查。复现记录在 `test-results/editor-unicode-20261202/{before,after}/result.json`。

SQLite 上 171 项、PostgreSQL 上 180 项相关回归通过。浏览器实际验证了格式化超限时保留原文、超限的普通表单保留输入、编辑器恢复后逐键改短，以及中英界面在四种宽度下的 232 组布局。由锁文件重新构建的六个前端文件与交付文件逐字节一致。[复验命令](editor.md#维护前端资源) · [自部署安装包中的同一做题流程](acceptance-compose-postgres.md#unicode-editor-package)

<a id="cuda-source-bytes"></a>

## CUDA 的 UTF-8 字节数与私有草稿

2026-12-02，在独立测试库用带中文注释的代码核对入队。修复前，19,993 个字符编码为 20,001 字节时，网页 Run、普通表单 Submit 和令牌 API 都创建了任务。修复后，三个入口均返回 400。原草稿、已预约 GPU 时段和请求键均可核对。学员仍可显式保存超限草稿，删去一个 ASCII 字符后即可提交。历史请求键仍返回原记录。

SQLite 上的 174 项相关测试和 PostgreSQL 上含并发准入的 183 项均通过。中英文 Chromium 分别核对了编辑时的实际字节数、超过编译上限后保存和重载草稿，以及关闭 JavaScript 后的上限提示。这些检查使用独立测试库，设备成绩另按发布包记录。[CUDA 准入规则](adr/033-gpu-admission-and-drain.md)

在 `e8c1ee3` 的两套六服务站点，网页和 API 拒绝 20,001 字节时，测试账号的已消耗、已预约时间均为 0，剩余 1,800 秒。网页保留正在编辑的文字和此前私有草稿，本地命令保留原 `.cu` 文件。改为 19,992 字符、20,000 个 UTF-8 字节后，同一请求键完成一笔 90 秒预约的公开 Run，通过 2/2。再次使用该键返回原任务。GPU 0 的增强编辑器和 GPU 1 的普通表单也各正式通过 6/6，两次都从私有导出核对了完整多行代码。[包目录与硬件验收](acceptance-compose-postgres.md#cuda-source-size-package)

GPU 0 首次验收时，结果查询过快触发 429，验收工具在退出时删除了合成账号，该笔早期 Run 的成绩记为未核实。按原 journal 确认任务容器已清理、设备就绪且预约为零后，在原 worker 和数据库中重新验收。工具改为每两秒查询一次，发生中断时保留账号与请求编号。结果页自动刷新曾中断一次浏览器读取，两条原 CPU 记录均按原编号读回。上段通过数来自有完整成绩和导出记录的任务。

<a id="multiline-limit"></a>

## 多行源码在长度上限处的保存和评测

2026-12-02，用 Chromium 在两个独立临时站点比较修复前后的实际表单。带两个 LF 的 42 字符草稿经浏览器传输后为 44 个字符，旧版也保存了 44 个字符。把相同结构的输入加长到编辑框标明的 20,000 字符时，增强编辑器和关闭 JavaScript 的文本框均发送 20,002 字符，旧版均返回 HTTP 400。

修复后，两种界面保存并导出的源码分别为原来的 42 和 20,000 字符。在真实 WASI worker 上，增强编辑器用键盘运行 20,000 字符的公开样例，无 JavaScript 表单用同一份代码正式提交，两次均通过。学员通过账号导出核对了两次结果的模式和完整源码。SQLite 与 PostgreSQL 的回归还验证了超过上限时保留原草稿、已有调用的混合行尾，以及令牌 API 的幂等重放。[换行规则](adr/021-browser-editor.md#网页表单的换行表示)

固定版本 `b72f465` 的三个 PostgreSQL Compose 站点都用增强编辑器提交了梯形积分题，用无 JavaScript 文本框提交了点积题。两份程序各为 20,000 字符，正式提交均通过 7/7，积分的公开运行通过 2/2。两台单卡站点还各提交一份 20,000 个 ASCII 字符的 CUDA 向量加法内核。经典 Docker 的 GPU 0 使用增强编辑器，containerd 的 GPU 1 使用无 JavaScript 文本框，两次均通过 6/6。每次均从成绩页和私有账号导出读回原代码，核对了末尾换行及完整源码摘要。[发布包与单卡验收](acceptance-compose-postgres.md#editor-line-endings-package)

<a id="submission-source"></a>

## 从提交结果重开原代码

2026-11-30，浏览器从私有 CUDA 计时比较进入提交详情，通过键盘打开该次提交的代码，再返回原来的草稿。中文、英文各在 320 和 1440 像素窗口验证了两个入口，源码开头的空行、末尾换行及特殊字符都保留。这里使用合成提交检查页面，不执行 CUDA。另有 232 项编辑器与页面布局检查通过。[复现入口](editor.md#维护前端资源)

138 项相关应用测试通过，另行复查了显式保存后的读回。检查覆盖本人和其他账号访问、匿名登录跳转、GET 打开时草稿内容及更新时间，以及题目更新和下线后的历史访问。结果位于 `test-results/submission-editor-2026-11-30/` 和 `test-results/px-gpu-results-ec998e0f350a/result.json`。

2026-12-01，在真实 NumPy/WASI 站点上，学习者先提交形状错误的程序，再提交正确程序。从旧错解打开编辑器可以读回原代码，返回题目仍是后来保存的正确程序。在错解副本中修改后运行公开样例得到通过，再次打开原提交仍能读到原错解。四条任务分别是正确公开运行、正式错解、正式通过、修改副本后的正确公开运行。两次公开运行均按 Run 记录。浏览器等待结果页显示终态再切换页面，避免自动刷新与跳转相撞。报告在 `test-results/retained-classic-2026-12-01/numerical/numpy-browser.json`。[重放方式](acceptance-numpy-attention.md#执行环境与复验)

同日从 `a5fd667` 的已核验发布包取出源码和预构建编辑器，在新的临时站点重放了上述四次 NumPy 运行与提交。真实 Chromium 验证了高亮、本地检查、补全、格式化、键盘保存与运行，以及前端资源加载失败时保存草稿。排版检查覆盖 29 个页面、中文和英文、320/390/768/1440 像素四种宽度，共 232 组。CUDA 界面另以合成成绩检查了编辑器、历史代码和另一账号的访问权限。报告位于 `test-results/verified-editor-2026-12-01/editor-and-layout/`。

在两套独立单卡站点，浏览器各自提交了直接累加和共享内存分块两份正确内核。从计时比较打开第一份提交时，编辑器显示直接累加的原代码，返回题面仍显示分块实现。两站的代码摘要、正式成绩和计时见[推荐包的真实单卡验收](acceptance-compose-postgres.md#submission-editor-package)。

在干净目录指定 `BROWSER_ARTIFACTS` 时，旧版 CUDA 浏览器验收曾因尝试写入另一目录而失败。`8cc30f1` 修正后，真实 Chromium 分别以默认和外部输出目录通过，报告各自保存在本次运行创建的私有目录。复验结果位于 `test-results/verified-editor-2026-12-01/editor-output-path/result.json`。[报告位置与重放命令](editor.md#维护前端资源)

<a id="readiness"></a>

## 在做题页重新检查评测状态

2026-11-30，在有真实 WASI 数值 worker 的临时站点暂停准入，打开 NumPy 题并输入代码。按「重新检查评测状态」只向服务器发送 GET 请求。恢复准入后，原页面启用运行和提交，编辑区仍保留相同的未保存代码。浏览器随后通过公开 Run、正式错解和正确 Submit，核对了私有草稿与完成状态，最后删除合成账号。本次中英文界面共核对 232 组布局，覆盖 320、390、768、1440 像素。另在关闭 GPU 的独立站点确认 CUDA 提示和提交按钮状态，中英文各覆盖三个宽度。浏览器记录在 `test-results/readiness-web-2026-11-30/` 和 `test-results/px-gpu-results-164eb152f2dd/result.json`。[运行方法](editor.md)

第二次演练在页面已经允许提交后才暂停准入。运行样例得到实际 HTTP 503，编辑器保留输入并关闭运行与提交。中断一次状态请求后，页面仍可编辑。恢复准入并重查后，同一份代码可以保存，随后取得真实评测结果。结果在 `paused-after-opening/numpy-browser.json`。

在 Docker 29 containerd 的完整站点上，学习者在 GPU 0 完成启动检查前打开 CUDA 向量加法题，输入一份未保存的代码。原 worker 完成 24 项检查后，学习者在同一页面重查，两项提交按钮启用，输入内容逐字保留。保存后刷新能读回相同草稿，本题历史仍为空。应用版本为 `757dd04`，结果在 `test-results/readiness-release-2026-11-30/native-hardware-resume1/hardware/readiness.json`。

<a id="practice-history"></a>

## 本题历史与真实 CUDA 成绩比较

2026-11-29 在独立 Docker 中恢复了 `dfde1c5` 临时站点的 PostgreSQL 物理备份。该站点此前在 GPU 1 上通过正常 API 运行了向量加法和矩阵乘法。当前源码的 Gunicorn 使用恢复库的原 Web 角色。两名合成用户分别登录，在浏览器中从题面进入自己的历史，选取同一参考实现两次正确正式提交的计时。英文 320 像素和中文 1440 像素均显示了下列结果。[原始硬件验收](acceptance-compose-postgres.md#complete-catalog-package)

| 练习 | 基准批次中位数 | 第二次批次中位数 | 第二次减基准 |
| --- | ---: | ---: | ---: |
| CUDA 向量加法 | 11.417 ms | 10.302 ms | −1.115 ms |
| CUDA 矩阵乘法 | 11.105 ms | 11.777 ms | +0.672 ms |

数值来自原控制器保存的结果，本次读取未执行新内核。另一账号访问比较链接返回 404，访客转到登录页。查看前后共有 23 条提交、零条公开成绩及零个公开主页。测试后已关闭临时 Web 和 Docker，并核实测试容器、卷和自定义网络已清理。结果位于 `test-results/private-practice-2026-11-29/real-result.json`。

独立的浏览器夹具还在中英两种语言、320 和 1440 像素下用键盘打开了历史、选择基准并比较成绩，核对了标题与列表的实际左边距。原编辑器与检索布局检查通过。[比较规则](adr/105-private-practice-history.md)

## 当前界面复查

2026-11-29 在新的默认目录中沿 CUDA 路径和概念页检查实际练习链接。原知识页将 CUDA、JavaScript 练习标成 Python。英文缺译提示位于主栏之外，在 1440 像素页面从窗口最左侧开始，标题起点为 128 像素。窄屏关联练习的右栏也随标题长度左右移动。

修复后，题库、知识页、题目编辑器和项目页显示题目本身的语言。缺译提示与页头共用边距，关联练习的难度和语言使用相同的列，语言名称与箭头一起换行。真实 Chromium 覆盖中英文、320/390/768/1440 四个宽度，共 232 组布局，全部通过。390 像素页的提示和标题都从 22 像素开始。正常编辑、快捷键与加载失败回退同轮通过。原始截图及最终布局分别位于 `test-results/compose-resume-2026-11-29/catalog-browser/` 和 `catalog-browser-columns/editor/`。独立 GPU 浏览器检查的 24 组成绩显示、6 组离线做题及两组 CUDA 编辑器检查通过，记录在 `test-results/px-gpu-results-8c3dededd337/result.json`。

2026-11-02，在 `934670a` 的界面源码上重放 `scripts/browser_acceptance.py --interface`；同一工作树正在开发的部署脚本不参与此次检查。`test-results/g56-interface.log` 及 `g56-interface/editor/layouts.json` 确认中英界面、25 个页面、320/390/768/1440 四种宽度的 **200 组布局全部通过**。标题和正文边距、筛选控件底边、卡片与表格后标题间距、两种复选框结构及键盘切换均通过，没有页面横向溢出。

编辑器同时通过 Python/JavaScript 高亮、补全、本地检查、格式化、快捷键、私有草稿和失败回退。实际查看桌面中文社区、768 px 英文目标选项和 320 px 英文令牌页截图，本次未发现新增错位。未更改界面源码或资源，未运行评测、Docker 或 GPU；一次性数据库和回环测试进程由原入口清理，现有站点容器未重建。这次源码检查不能说明正在运行的旧镜像已更新。

## 学习表格后的标题间距

2026-11-01 复查 `g43-current-browser` 的桌面学习页截图时，发现“按概念查看”和“近期错误结果”紧贴上一张表格。新增实际几何检查在旧样式上失败：两处间距均为 0 px，原始错误与截图保留在 `test-results/g43-table-spacing-before.log` 和 `g43-table-spacing-before/editor/`。

将既有卡片后标题的 32 px 间距扩展至表格后标题。`test-results/g43-table-spacing-final/editor/layouts.json` 的 200 组检查全部通过；中英及四种宽度的两处学习标题均为 32 px，令牌页卡片后标题也保持原间距。此次同时重放编辑器高亮、补全、检查、格式化、快捷键和回退；未改编辑器 bundle、译文或评测代码，未重建现有站点。此前完整学习、社区、英文与项目流程的结果保留在 `g43-current-browser/`。

## 账号、学习记录和选项复查

2026-11-01，在 `10aed29` 基线上将布局检查扩展至 25 个页面，包括学习路径、知识概念、实践建议、成就、收藏、笔记、阅读记录、提交历史、账号和访问令牌。使用中英界面及 320/390/768/1440 四种宽度，共 **200 组布局**；长标题笔记和社区内容通过合成账号的真实表单创建，未改写现有内容。

修复前测量与截图见 `test-results/layout-review-baseline/editor-before/`：账号说明在窗口 x=0 处，桌面标题起点为 128 px，手机为 22 px；实践建议、成就和阅读列表的连续卡片间距为 0。320 px 英文令牌页还显示字段和选项过于紧凑、后续标题紧贴卡片。已将账号说明放入共同页头，为连续卡片和卡片内表单字段补上间距，并保持账号页多列布局。界面文字与译文未变。

修复后 `test-results/layout-review-final/editor/layouts.json` 的 **200 组全部通过**：标题和正文起点一致、无页面横向溢出、卡片和表单字段间隔明确、同排筛选底边对齐。两种复选框结构均通过实际勾选和 Space 切换；学习路径和中英长标题按窄屏换行。实际查看了修复前后桌面账号、平板成就和 320 px 英文令牌页截图。

完整 `scripts/browser_acceptance.py` 通过，日志在 `test-results/layout-review-final/run.log`。它重放 Python/JavaScript 高亮、补全、真实本地检查和格式化、快捷键、草稿与失败回退，以及学习、社区审核/评论/私有举报/申诉/撤回/导出、英文与项目流程。137 项编辑器、Web、学习、译文、账号扩展和练习 API 检查通过，无跳过，见 `layout-review-components.log` 与 `.xml`。使用一次性数据库和回环服务，原入口完成合成账号、服务和数据库清理。

首次基线命令误用了不存在的知识路径，失败记录保留在 `layout-review-before/run.log`；更正为目录内实际知识 ID 后取得完整基线。新增卡片间距检查在旧样式上实际失败，记录在 `layout-review-regression/run.log`，随后修复并完整重放。此次未更改编辑器 bundle、评测代码或数据库结构，未使用 GPU，未重建现有站点或重放 Compose/真实评测。汇总见 `test-results/layout-review-summary.json`。

## 社区与手机页面对齐补充

2026-10-31，在 `53b5c7e` 基线上扩展检查发现社区首页、写内容页和详情页只有标题使用内容容器，正文、分类或表单仍从页面最左侧开始；“我的内容”、评论、举报/申诉记录、审核和错误页也未使用统一容器。桌面标题起点为 128 px，错位正文为 0 px；320 px 手机页对应为 22 px 与 0 px。原始 88 组尺寸和截图保存在 `test-results/layout-community-before/editor-before/`。这说明仅检查 h1 边距和横向溢出不足以发现正文错位。

已为有独立页头的三类页面补上共用正文容器，其余六类页面继承 `workspace_base.html`。新增实际正文起点检查后，还发现手机做题页导航沿用 4% 边距：390 px 下导航为 15.59 px，标题为 22 px；已在手机断点统一为 22 px。此失败保留在 `layout-community-fixed.log`，修复后的 `layout-community-final.log` 与 `layout-community-final/editor/layouts.json` 确认 **88 组全部通过**：11 个页面、中英两种界面、1440/768/390/320 四种宽度，无横向溢出。

专项同时重放 Python/JavaScript 高亮、补全、本地检查、格式化、快捷键、私有草稿、并发修订和资源失败回退。检查了有内容的社区列表和长标题详情、同排筛选底边，以及目标选择与公开设置两种复选框结构的尺寸、点击和 Space 切换。实际查看修复前后桌面社区、320 px 英文写内容和公开设置截图，正文与标题对齐。本轮没有新增界面文字、改变编辑器 bundle 或运行评测，现有站点镜像尚未重建。

123 项社区、博客、编辑器、Web 和译文检查通过，无跳过，见 `layout-community-components-final.log` 与 `.xml`。完整 `scripts/browser_acceptance.py` 的编辑器、学习、社区审核/评论/私有举报/申诉/撤回/导出、英文与项目流程也通过，见 `layout-community-full.log`；合成作者、举报者和审核者均已删除，临时服务和数据库由原入口清理。汇总在 `layout-community-summary.json`。首次组件命令误写了不存在的测试文件名，未运行测试；更正后得到上述 123 项结果，原命令日志保留。代码格式与差异检查通过。

## 较早的源码复查

2026-10-31 在 `main` 的 `207ed76` 界面基线上重放 `scripts/browser_acceptance.py --interface`，结果在 `test-results/g26-interface.log` 与 `test-results/g26-interface/editor/`。此次未修改页面或编辑器代码。Python/JavaScript 的高亮、补全、真实本地检查与格式化、快捷键、私有草稿及降级行为通过；没有执行评测或占用 GPU。

中英文、1440/768/390 像素的练习筛选、知识列表、学习目标、组织列表和做题页共 30 组布局通过，未发现横向溢出。检查了标题边距、同排筛选控件底边、复选框尺寸、实际点击与 Space 切换；并查看了桌面练习页及编辑器、平板知识页、手机英文目标选项页的实际截图，未发现本次检查范围内的新增错位。源码测试使用一次性数据库与回环服务，不表示已替换正在运行的站点镜像。

## 已验证的源码行为

- Python/JavaScript 编辑器加载、高亮、行号、本地检查、格式化、撤销、内置名称补全、查找、Tab/Shift+Tab 缩进、注释、Esc 后 Tab 离开编辑器、Ctrl+S 私有保存与重开；worker 离线时不开放运行。
- 使用真实 Ruff WASM 与 Prettier 浏览器解析器。格式化语法错误时保留原文；人工延迟到真实 formatter 的请求以重现并发输入，旧结果不会覆盖新代码。超出 20000 字符的输入被拒绝且已有代码保留。
- 无 JavaScript 时通过原表单保存；增强模块加载失败时文本框保留；阻断 WASM 后仍可编辑和保存。英文编辑器按钮、检查提示与私有保存反馈通过。
- 中英文的 1440、768、390 像素页面检查覆盖练习筛选、知识列表、学习目标、组织列表和含长代码的题目编辑页，共 30 组。原目标/组织页面标题横坐标为 0，已统一边距；筛选控件同排底边对齐，单选/复选独立宽度，手机题目标签移到正文下方。补充手机检查记录在 `test-results/editor-mobile-final.log`。
- 实际浏览器未出现脚本错误或 CSP 违规；动态样式 nonce 与其他页面的严格策略分别检查。未放宽任意内联样式、JavaScript eval 或图片来源。

128 项相关检查通过，范围为 `test_editor`、`test_web`、`test_localization`、`test_coaching`、`test_release`，记录在 `test-results/editor-regression.xml`。完整 `scripts/browser_acceptance.py` 的编辑器、学习/草稿、社区、中英与工程项目流程通过，记录在 `test-results/editor-browser-full.log`。Ruff 检查和格式检查通过；锁定依赖 `npm audit` 未发现已知漏洞。

实际发布源码快照为 554 文件、约 15.9 MB，包含编辑器资源与许可证，不包含 `node_modules`；既有发布清单验证通过。部署直接携带预构建资源，不要求 Node。

## 原始失败与修复

所有原始记录位于忽略的 `test-results/`：`editor-before/`、`editor-interface-*.log`、`editor/`、`editor-web-1.xml`、`editor-policy-i18n.xml`。初次运行缺少当前 Playwright 的 Chromium，安装至临时缓存后继续；继承的 SSH `DISPLAY` 导致无头动画帧停滞，已在空白页面复现，仅为测试子进程移除显示变量后恢复。未修改用户会话或主机显示配置。

浏览器发现 CodeMirror 核心状态包有重复实例，已统一锁定版本并增加构建检查；诊断图标的 data URI 与严格 CSP 冲突，改用 CSS 图形和下划线。Playwright 对富文本直接 `.fill()` 会让 Chromium 插入带 token 颜色的内联样式，专项改为真实的全选、删除和文本输入，未增加 CSP 例外。补全测试尊重编辑器防误触等待窗口，查找面板使用实际 Enter 键提交查询。初次译文检查发现两条新帮助文字仍标为 fuzzy，确认译文并重新编译后通过。

## 验证边界

首次完整 Compose 重放 `test-results/px-compose-f1ea82adee37/` 在镜像内通过 129 个隔离探针、编辑器（含真实 Ctrl+Enter）、学习/正式提交、英文项目与类/API 浏览器流程；辅导流程发现选项容器 class 被 Django 继承到每个 checkbox，网格样式将点击宽度压为零。已将网格规则限于 div 容器，并补充最小点击尺寸、实际勾选与 Space 切换检查。修正后的源码专项及 30 组布局通过，记录在 `test-results/editor-choices-final.log`。该轮未通过的整体结果和清理记录保留，不计为完整 Compose 成功。

最终完整 Compose 重放通过，记录在 `test-results/px-compose-f5b1318868df/result.json`（`passed=true`、`owned_resources_removed=true`）：

- 镜像内重新执行 129 个 WASI 隔离探针，七类评测的正确提交、针对性错解和公开 Run 共九个场景通过；worker 离线后关闭提交。
- 编辑器、学习/草稿/正式成绩、英文项目、类/API、学习目标与辅导五组浏览器通过。辅导使用真实 CPU 模型并经过明确输入预览，正式成绩保持不变；这验证调用和界面，不是对建议质量的认可。
- `0.0.0.0` 的独立测试端口通过直接 IP 访问、同源保存和跨站拒绝；容器删除重建后账号、私有草稿、会话、密钥、成绩、自定义内容与撤回状态保留。
- 从重建后的服务下载 `editor.js`、`worker.js`、`ruff.wasm`，字节均与已提交资源一致，记录在 `editor-assets.json`。编辑器代码为 `14313c9`，复选框修复为 `9666411`；静态资源摘要见 `static/editor/manifest.json`。从锁文件重新安装和构建也得到相同字节。

源码浏览器使用一次性 SQLite 数据库、合成账号及回环服务；Compose 使用自有临时项目、账号和卷。结束时均清理自有资源，未改动已有站点。38 项发布与编辑器检查在可选 `.gitattributes` 加入后重新通过，148 个本地文档链接已核对。没有进行 GPU 执行、公开部署、数据库 schema 变更或旧内容重新发布；完整 PRD 的外部门槛继续保留在 [需求追踪](requirements.md)。
