# 本地练习与提交

你可以把题目下载到本机，在熟悉的编辑器里写代码，再用命令行提交到站点。下载题目、提交和查看结果只需要 Python 标准库。要在本机运行公开样例，还需配置相应的隔离环境。

本地样例用于调试。要记录学习进度，请正式提交源码。站点会按指定题目版本重新运行受保护的测试，只记录服务端评测的成绩。

<a id="exercise-pack"></a>

## 从题库选几道题带走

在 **Practice** 里筛选「工程项目 → Mini Git」，点题数旁的 **选题下载**。选中想做的题，或点「本页全选」，再下载 ZIP。游客也能用。登录后，可以先选「只看收藏」和「尚未通过」。一次只选当前页，换页或重新筛选后要重新勾选。

把压缩包解压到一个新目录。打开 `index.html`，点目录里的题名就能离线看题、样例和提示。想看英文版，下载前先把站点切换到英文。缺少译文的题会显示中文原文。

比如选了「只暂存选中的文件」，打开 `stage-files-v1/solution.py` 写代码。旁边的 `exercise.json` 保存题目版本、公开测试和来源站点。题库打包用的是起始代码。如果想带上刚才写的答案，回到[编辑器下载当前代码](editor.md#files)。

读题、写代码都不需要令牌。要在本地[运行公开样例](#local-test)，先配置对应的评测环境。练习包里每题末尾都有一条命令，假设你在源码目录的 `var/exercises/` 下解压了文件。如果换了位置，记得改命令中的目录。提交到站点时才需要下文的访问令牌。

<a id="batch-test"></a>

### 一条命令检查几道题

新版练习包里有两道或更多 CPU 题时，打开 `index.html`，在目录下展开「一次运行多道题的公开样例」。复制里面的命令，在项目根目录执行。比如用 [WASI 运行包](#local-test)检查 Mini Git 的四个阶段，可以这样写。

```sh
.venv/bin/python scripts/practice.py test \
  ./var/exercises/stage-files-v1 \
  ./var/exercises/file-status-v1 \
  ./var/exercises/merge-snapshots-v1 \
  ./var/exercises/replay-repository-v1 \
  --bundle "$JUDGE_WASI_BUNDLE" --bundle-sha256 "$JUDGE_WASI_SHA256"
```

先看 `passed_exercises` 和 `total_exercises`。如果是 3 和 4，就在 `exercises` 里找到没通过的题，查看 `first_failure`。它会告诉你第一个没通过的样例名和原因，能定位到返回值差异时也会列出来。前一题答错，下一题照常运行。

- 一次可以列出 1 到 12 个目录，按命令中的顺序测试。只留一道题时会显示这道题的详细结果。用自己的样例时，给单题命令加 [`--cases`](#custom-cases)。
- 所有题都通过，命令返回 0。有题没通过时返回 1。目录有误、缺少可用的运行环境或混入 CUDA 题时返回 2。命令只读列出的练习，不会自动提交。
- 下载包里有 CUDA 题时，页面会为它们保留[单独的命令](#cuda-compilation)。多题命令只列 CPU 题。

## 创建令牌

登录后在“账号 → 本地练习访问令牌”输入当前密码，选择有效期和权限。令牌有效期为 1–90 天，每个账号最多十个有效令牌，原文只显示一次。两个可选权限分别为“提交练习”和“读取自己的结果”，不包含修改账号、公开内容或读取别人数据。可随时撤销；账号恢复会撤销全部令牌，删除账号会删除相关记录。

在自己的终端用不回显输入设置环境变量，不把令牌放进命令参数、代码、练习文件或版本控制：

```sh
# Zsh
read -rs 'PRAXIMESH_API_TOKEN?API token: '
export PRAXIMESH_API_TOKEN
```

上面的提示语语法适用于 Zsh；Bash 可用 `read -rs -p 'API token: ' PRAXIMESH_API_TOKEN`。

## 下载与编辑

如果已经在网页上写了一部分，用[「文件 → 下载练习包」](editor.md#files)保留当前代码。解压到自己的目录，把下文的 `./sum-positive-work` 换成解压得到的目录，例如 `./sum-positive-v3`，跳过下载命令。解法可以离线修改和测试。向站点提交时仍需指定包内记录的站点地址，使用 HTTPS 或显式允许的本机回环 HTTP。

在仓库根目录执行。下方的 `python` 使用项目声明的 Python 3.11–3.13，仓库默认 3.11。下载题目、提交源码和查询成绩只需要标准库，可以先运行 `python --version` 核对版本。

```sh
python scripts/practice.py --server https://your-instance.example download sum-positive ./sum-positive-work
```

目标目录必须不存在，父目录必须存在。工具创建私有目录、`exercise.json` 和对应语言的解答文件。JSON 含公开题意、公开测试、固定版本身份及来源服务器；不含参考实现和受保护用例。编辑 `solution.py`（JavaScript 为 `solution.js`，CUDA 为 `solution.cu`），不要改变版本元数据。

Python 和 JavaScript 解答使用 UTF-8，最多 20,000 个 Unicode 码点。一个汉字或单个码点的表情符号都算一个，换行也计入长度。CLI 直接发送 UTF-8 文本。如果旧工具提交含大量中文注释的合规解答时收到 HTTP 400，可更新练习机上的 `scripts/practice.py`，用原请求键重试。提交后打开网页成绩，选择「编辑这次提交的代码」即可继续修改，原提交会保留。[浏览器编辑器](editor.md)

`solution.cu` 的 UTF-8 文件上限为 20,000 字节。可用 `wc -c solution.cu` 在练习目录内查看实际大小。工具在读取解答时检查字节数，超过上限会保留文件并提示修改。服务器也会在创建新任务前检查这一上限。

类/API 题（例如 `bounded-queue-api`）也使用 `solution.py`，实现题目声明的类和方法。公开包含构造与方法调用序列；同一场景保留状态，场景之间重置。无需编写 `solve` 函数或宿主测试脚本。语义与异常规则见[类/API 契约](object-api-contract.md)。

新安装的默认题库提供 `cuda-vector-add` 和 `cuda-matrix-product`。将下载命令中的题目 ID 和工作目录换成对应值，即可编辑 `solution.cu`。公开包提供指定操作、内核入口、浮点容差及公开输入和答案。正式提交需要站点的 GPU 评测就绪。[CUDA 内容契约](cuda-contract.md)、[GPU 部署指南](deployment/gpu.md)。

<a id="local-test"></a>

## 在本地沙箱运行公开样例

先按[开发指南](../README.md)安装锁定的 judge 依赖，并取得维护者按[WASI 构建说明](deployment/wasi.md)构建和校验的 WASI bundle。下面的路径与摘要应替换为实际发布值。

```sh
.venv/bin/python scripts/practice.py test ./sum-positive-work \
  --bundle /absolute/path/to/verified-bundle \
  --bundle-sha256 MANIFEST_SHA256
```

工具检查 bundle、解释器依赖与沙箱政策，随后在 WASI 内运行学员程序，不执行宿主 Python/Node 或下载的构建脚本。结果带 `formal_result: false`、bundle 和政策摘要。成功退出码为 0，公开测试未通过为 1，配置或传输错误为 2。此功能要求受支持的非 root Linux x86_64 环境；不可用时仍可编辑并提交服务器。

`test` 仅支持 CPU/WASI 题，CUDA 会明确报错并保留本地文件。`test-gpu` 已通过真实完整启动与公开样例验收，适用于明确配置的独占单卡；它不产生服务器正式成绩。镜像构建、首次绑定、运行和 `recover-gpu` 集中在[本地 GPU 指南](deployment/local-gpu.md)。也可用下面的 `submit --mode run` 请求具有已验收 GPU 环境的服务器执行公开样例。服务器不可用时返回 503，不会改用宿主编译器或普通容器。

<a id="explain"></a>

### 在终端读懂自测结果

想先看哪道题、哪个用例出了问题，可以在 `test` 命令末尾加上 `--explain zh-hans`。用 `--explain en` 看英文说明。用例名沿用练习包或自定义文件里的原文。

假设手头有一道 NumPy 注意力题和一道 JavaScript 游程编码题。把两个练习目录都写上，看看第一题没通过时，第二题能否独立完成。

```sh
.venv/bin/python scripts/practice.py test ./numpy-scaled-dot-product-attention ./js-run-length \
  --bundle /absolute/path/to/verified-bundle \
  --bundle-sha256 MANIFEST_SHA256 --explain zh-hans
```

```text
本地自测 · 公开样例 · 不计入正式成绩
numpy-scaled-dot-product-attention  答案有误  通过 0/2 个用例
  第 1 个用例  '两个标量值'
  [1][0]  预期 4.924234314520019  实际 4.0
  形状 2 × 1  最大绝对误差 0.9242343145200191
js-run-length  通过 2/2 个用例
通过的练习 1/2
```

这份解法对两个查询都取了 2 和 6 的平均数。矩阵形状正确，但[第二行第一项](editor.md#matrix-feedback)应该更接近 6。下标从 0 开始，用例、字符和类方法的调用次序从 1 开始。每道题在第一条失败的用例处停止，再继续下一题。

回归题会列出超出上限的指标。拟合题会指出参数、协方差和驻点检查中没通过的项目。工具调用题会提示具体原因，例如漏读了记录。想看某道题的完整指标和运行环境摘要，可以只写这道题的目录，省略 `--explain`，按原来的 JSON 格式读取结果。两种输出的退出码相同。

也可以加上 [`--cases`](#custom-cases) 单独验证自己写的样例。简报使用本次文件里的预期值。用例名和差异会出现在终端，分享截图前记得看看里面有没有私人数据。

<a id="custom-cases"></a>

## 只跑自己写的用例

想在站点试一组输入，可以直接用[网页自测](editor.md#custom-case)。它会消耗站点 CPU 额度，保留本人的输入和代码。下面的 `--cases` 命令可以一次试多组，只在本地运行。

假设你正在做「只累加正数」。代码能处理正负混合的列表，遇到空列表会怎样？把[这份示例](examples/sum-positive-cases.json)另存为 `cases.json`，改成你想试的输入。

```json
[
  {"name": "空列表", "args": [[]], "expected": 0},
  {"name": "全是负数", "args": [[-7, -2]], "expected": 0},
  {"name": "正数、负数和零", "args": [[4, 0, -9, 2]], "expected": 6}
]
```

`args` 的外层数组列出函数的所有参数。这道题只接收一个列表，所以 `[[]]` 表示调用 `solve([])`，写成 `[]` 就会调用 `solve()`。

```sh
.venv/bin/python scripts/practice.py test ./sum-positive-work \
  --cases ./cases.json \
  --bundle /absolute/path/to/verified-bundle \
  --bundle-sha256 MANIFEST_SHA256
```

这次只跑文件中的用例。查看 `result.custom_cases`，第一条没通过的用例就是本次停止的位置。比如把第三条的预期值改成 `-3`，正确解法会在这里被判错，`difference.actual` 会显示 `6`。去掉 `--cases` 再运行，就能复查原来的公开样例。两次运行都不改写练习包，正式提交只发送解法、题目版本和提交模式。

换一道题时，用 `copy-cases` 从练习目录复制公开样例，省去手写 JSON 结构的步骤。文件名可以自己取。这个命令离线可用，目标文件已经存在时会提示换一个名字。

```sh
python scripts/practice.py copy-cases ./sum-positive-work ./my-examples.json
```

改好后用 `--cases ./my-examples.json` 运行。文件格式沿用 `exercise.json` 里的 `package.public_tests`。完整程序用 `stdin` 字符串，类题用 `operations`，模型和工具调用题沿用各自的数据结构。文件须为 UTF-8 JSON 数组，最多 512,000 字节，包含 1 至 100 个用例。名称须可打印、不重复、最长 200 个字符。题型本身的限制仍然适用。CUDA 题使用[单卡公开样例](deployment/local-gpu.md)。

<a id="answer-feedback"></a>

## 查看答错的公开样例

在源码版运行 `test`，或用 `status` 查询同版站点的成绩时，查看 `result.public_cases`。某个公开样例判为 `wrong_answer` 时，这一行可能有 `difference`。例如传感器项目的输出中，`range_sums` 的第三项返回了 `-4`，这条提示会写成下面这样。

```json
{"kind": "number", "path": ["range_sums", 2], "actual": "-4"}
```

从该版本公开样例的 `expected` 按 `path` 依次取字段或数组元素。空路径表示整个返回值。数组下标从 0 开始，字符位置和操作序号也一样。

| `kind` | 如何读取 |
| --- | --- |
| `number` | `actual` 是数字的字符串形式，保留了 `1` 与 `1.0` 的区别。 |
| `boolean`、`length` | `actual` 是返回的布尔值或实际长度。 |
| `type` | `actual` 是返回值类型，如 `integer`、`float`、`array`。 |
| `missing` | `path` 最后一项是缺少的字段名。 |
| `character` | 两段文本等长，`index` 指向第一个不同的字符。 |
| `operation` | `index` 指向类练习的某次操作。例如 `3` 表示第 4 步。 |

NumPy 题若返回形状正确的矩阵，先查看 `numerical.max_abs_error` 了解整体误差，再看同一行的 `difference`。例如 `{"kind": "number", "path": [1, 0], "actual": "4.0"}` 表示第二行第一项返回了 `4.0`。从同版样例读取 `expected[1][0]` 就能对照。这是按行检查时第一个超出容差的位置，其他位置的误差可能更大。

请按 `verdict` 判断是否通过。旧成绩、执行异常和隐藏用例都没有差异提示。[网页上的对照方式](editor.md#answer-feedback)

<a id="cuda-compilation"></a>

## 本地检查 CUDA 编译

按[本地编译环境](deployment/local-compiler.md)构建并验证编译镜像后，编辑下载包中的 `solution.cu`，执行：

```sh
.venv/bin/python scripts/practice.py compile ./cuda-work \
  --compiler-image sha256:REPLACE_WITH_COMPLETE_IMAGE_ID \
  --architecture 8.6 \
  --state "$PWD/var/cuda-practice-state" \
  --docker-socket /run/user/$(id -u)/docker.sock
```

首次使用的状态目录必须不存在，父目录必须存在；后续沿用同一目录。`8.6` 是显式 NVRTC 编译目标，按所需计算架构填写，不会探测或使用 GPU。命令校验完整公开包，只把源码交给已验证的 gVisor 编译任务，不向服务器发送代码。

`status: compiled` 表示生成 PTX，退出码为 0；语法错误等源码编译失败退出码为 1；不支持的编译目标、镜像/环境故障和取消退出码为 2。输出包含源码摘要、题目版本和编译器身份，并标明 `formal_result: false`、`executed: false`、`ready: false`。它不运行公开样例，也不检查数值正确性或性能；语义错误的代码仍可能编译成功。当前返回错误类别，不返回 NVRTC 原始诊断文本或 PTX。

Ctrl+C 走原任务清理路径。强制中断后若要求恢复，保留原状态并按[恢复步骤](deployment/local-compiler.md#使用与恢复)运行 `recover-compiler`；不要删除状态来开始下一次任务。

## 正式提交与查询

```sh
python scripts/practice.py --server https://your-instance.example submit ./sum-positive-work
python scripts/practice.py --server https://your-instance.example status SUBMISSION_UUID
```

提交前会打印一个请求编号。连接中断后无法仅凭客户端判断服务器是否收到请求；用 `--request-key REQUEST_UUID` 重试相同内容，服务器返回同一任务，不重复入队。已经入队的请求会绑定当时的源码、题目版本和模式，修改后需使用新编号。若首次请求因 CUDA 源码超过字节上限而明确返回 400，可以缩短文件后沿用刚才的编号。查询成绩遇到 429 时，稍后用原提交编号继续查询。`--mode run` 只在服务器运行公开样例，不计正式完成。题目当前版本已变化时服务器返回 409，需下载新版本到新目录再迁移自己的代码。

提交命令必须显式给出服务器，且须与练习的下载来源一致。远程连接要求 HTTPS；可用 `--ca-file` 指定受信任 CA，不能跳过证书验证。`--allow-local-http` 仅供显式指定 localhost、127.0.0.1 或 ::1 的开发实例使用。客户端拒绝重定向，不使用环境中的 HTTP 代理，不在错误消息中输出响应正文或凭证。

## API v1

| 方法与路径 | 认证与内容 |
| --- | --- |
| `GET /api/v1/problems/` | 公开题目列表，每页 50 条，`?page=N` |
| `GET /api/v1/problems/ID/` | 当前版本的公开任务包 |
| `POST /api/v1/problems/ID/submissions/` | Bearer 提交权限、`Idempotency-Key` UUID、JSON `{version_id, source, mode}` |
| `GET /api/v1/submissions/UUID/` | Bearer 本人结果读取权限；不返回源代码 |

提交不接受客户端分数、测试结果、用户 ID 或环境指纹。新任务经过与网页相同的队列、版本和待处理额度检查。每账号每分钟最多 60 个已认证 API 请求，每来源地址每分钟最多 120 个认证尝试，正式入队另受现有每分钟 12 次提交额度和待处理任务上限约束。幂等重放不重复占用提交额度。浏览器 Cookie 不能单独授权这些接口，Bearer 令牌也不能替代网页的会话与 CSRF。

<a id="submission-budgets"></a>

查询 `GET /api/v1/submissions/<id>/` 时，`id` 标识这一次提交，`version_id` 和 `source_digest` 标识它使用的题目版本及其内容摘要，`evaluation_fingerprint` 标识评测环境。本人可登录网页，从这次提交的详情查看所交的代码。

`resource_reservation` 给出这一次任务的预算策略、UTC 日期、预约单位数和结算状态。`cpu_budget` 和 `gpu_budget` 是读取时本人账号当天的用量。例如当日 GPU 限额为 1800 秒，已消耗 990 秒、无预约时剩余 810 秒。再消耗 180 秒后，读同一条历史提交也会显示剩余 630 秒。

`formal_result` 仅表示服务器已完成一个有判定结果的正式提交，不等于 Accepted。服务故障、排队、运行中和 Run 均不是有效正式结果。接口返回的通过状态对应真实测试，公开成绩仍需要另行主动分享。

## 相关检查

[命令行、API、镜像和 HTTPS](acceptance-b2.md) · [专业练习](acceptance-c.md) · [类与 API](acceptance-e.md)
