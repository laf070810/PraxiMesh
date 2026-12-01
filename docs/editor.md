# 浏览器代码编辑器

打开 Python、JavaScript 或 CUDA 练习即可使用编辑器。支持语法高亮、行号、括号匹配与补齐、自动缩进、代码折叠、名称补全、查找替换、撤销和重做。顶部可以检查或格式化代码，点击检查提示可定位到对应位置。NumPy 练习也使用 Python 编辑器。GPU worker 离线时仍可编辑 CUDA 代码和保存草稿，运行和正式提交需等待 worker 就绪。[CUDA 题目与运行条件](cuda-contract.md)。

网页编辑器最多接受 20,000 个字符，每次换行按编辑框中的一个 LF 计数。保存草稿、运行公开样例和正式提交都使用相同的文本。通过私有账号导出取得的这次源码保留编辑器里的换行、空格和末尾空行。关闭 JavaScript 后，普通文本框遵循相同规则。

Python 使用 Ruff 检查语法和常见错误，例如未定义名称、未使用的导入；JavaScript 提供语法检查。CUDA 使用扩展的 C++ 语法树，识别设备限定符、共享内存及常用属性，提示括号、声明等结构问题；**不检查类型、头文件、设备能力或运行正确性**，宏与其他扩展也可能需要实际隔离编译确认。CUDA 提示仅为警告，不阻止格式化。

三种语言均支持格式化，CUDA 使用 clang-format，四空格缩进、88 列目标行宽。工具在浏览器内静态分析，不执行代码，也不把代码发送到外部服务。补全来自语言和当前文件，包括 CUDA 线程索引、设备限定符和常用内置函数；并非 AI，也不包含跨文件或运行时类型推断。语言库是否可用仍以题目运行条件为准。

检查提示不会阻止保存、运行或正式提交；只有隔离评测的正式 Submit 才能产生完成记录。格式化可撤销。如果格式化期间继续输入，过期结果会被丢弃。代码长度仍限制为 20000 字符。

| 操作 | 快捷键 |
| --- | --- |
| 保存私有草稿 | Ctrl/Cmd+S |
| 运行公开样例 | Ctrl/Cmd+Enter |
| 格式化 | Shift+Alt+F |
| 打开补全列表 | Ctrl+Space |
| 查找 / 替换 | Ctrl/Cmd+F |
| 切换行注释 | Ctrl/Cmd+/ |
| 撤销 / 重做 | Ctrl/Cmd+Z / Ctrl/Cmd+Shift+Z |
| 移动当前行 | Alt+↑ / Alt+↓ |
| 缩进 / 反向缩进 | Tab / Shift+Tab |
| 离开编辑区 | 先按 Esc，再按 Tab |

判题服务尚未就绪时，仍可编辑，登录后可保存私有草稿。当前源码的题目页提供「重新检查评测状态」。例如站点启动后刚打开 NumPy 题，等评测器就绪，点击此按钮即可启用运行和提交，刚输入的代码留在编辑器中。CUDA 题会说明站点是否启用了 GPU 评测。检查期间若题目已经更新，先复制手中的代码，再打开新版题目。

全部编辑器资源随站点分发。首次打开 Python 题目加载 Ruff，首次格式化 CUDA 时才加载 clang-format WASM。工具加载失败会保留代码和草稿操作，编辑器本身加载失败或禁用 JavaScript 时回退为原来的文本框。补全列表展开时也可按 Esc、Tab 离开编辑区。

<a id="practice-history"></a>

## 从题目找教程，比较自己的提交

题面的「相关教程」列出讲解本题知识点的教程。打开教程后，从关联练习可以回到题目。登录后点「我的本题提交」可按时间查看这道题的公开样例运行、正式提交和排队中的任务。打开某条记录即可查看当时的题目版本、自己的代码和评测结果。

要从某次尝试继续修改，在它的结果页点「编辑这次提交的代码」。编辑器会载入当时的源码，即使你后来保存了其他草稿。点击「返回题目」可回到当前草稿。只有主动保存、成功发起公开运行或正式提交时，才会更新草稿。已更新或下线的题目仍可在原结果页查看旧版题意和代码。

比较 CUDA 优化时，先在一次正确正式提交旁点「设为基准」，再在另一条记录旁点「与基准比较」。两份成绩须来自同一题目版本和完整评测环境。页面并列显示两次控制器批次往返时间的中位数及差值，精确到 0.001 ms。该时间包含通信和同步开销。每个时间下的链接都能打开对应提交，查看当时写的内核。整个比较仅本人可见。

## 维护前端资源

Compose 和发布镜像直接包含预构建资源，日常启动不需要 Node。修改编辑器源码或依赖的开发者使用 Node 22 或更高版本，在仓库根目录运行：

```sh
npm ci --ignore-scripts
npm run build:editor
npm run test:editor
npm audit
.venv/bin/pytest -q tests/test_editor.py tests/test_localization.py
.venv/bin/python scripts/browser_acceptance.py --interface
.venv/bin/python scripts/browser_acceptance.py --gpu-results
```

两项浏览器验收的报告默认保存在仓库的 `test-results/`。设置 `BROWSER_ARTIFACTS` 可以指定其他输出目录。`--interface` 的页面尺寸和对齐结果在 `editor/layouts.json`，`--gpu-results` 每次在独立的 `px-gpu-results-*/result.json` 保存 CUDA 界面结果。

源码在 `frontend/`，构建入口为 `scripts/build_editor.mjs`。提交 `package.json`、锁文件及 `static/editor/` 的构建结果、摘要清单和依赖许可证；不提交 `node_modules/`。资源一致性检查防止只修改源码而未重新构建。生成的 JS 包含上游模板字符串中的有效行尾空格，`.gitattributes` 仅对这两个生成文件排除行尾空白检查，不手工改写构建结果。修改中英界面时同步维护 `.po` 和 `.mo`。浏览器依赖安装与完整验证入口见 [README](../README.md#开发与检查)。

`--interface` 也检查题库、知识与学习路径、学习记录与私有笔记、账号与令牌、目标选项、组织、社区、工程项目和公开设置的中英布局，覆盖 320/390/768/1440 像素。新安装的检查还覆盖 CUDA 路径、JavaScript 关联练习、语言标签和英文缺译提示。除溢出外，还比较标题与正文边距、连续卡片与表单字段间距、同排筛选控件底边，操作嵌套标签和独立标签两种复选框；社区和笔记长标题来自本次合成账号的私有草稿。所有写入留在一次性测试数据库，结束时清理账号及测试进程。实际结果见[编辑器与页面对齐验收](acceptance-editor.md)。

CodeMirror 动态样式使用每次响应的 CSP nonce。只有练习详情页面允许同源 worker 和 WASM 编译；不放开内联脚本、任意内联样式或 JavaScript eval。新前端构建文件是发布包的可选源码项，旧制品清单仍可校验。设计见 [RFC-020](rfcs/020-browser-editor.md)。

CUDA 语法扩展在 `scripts/editor_cuda.mjs`，基于锁定的 Lezer C++ 源码生成，不改写学员文本；编辑界面与分析 worker 使用同一语法。上游语法结构变化时构建会要求复核。`npm run test:editor` 测试实际打包 worker 的解析与格式化；浏览器 `--gpu-results` 检查合成 CUDA 页面、键盘、草稿、加载失败及中英布局，使用一次性数据库，不能作为真实 GPU 评测或性能验收。完整的 LLVM/Emscripten/musl 许可补充在 `frontend/clang-format-NOTICES.txt`，构建时合入分发声明。
