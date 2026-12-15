# 数学建模工作台桌面端

## 连续任务

选择案例和阶段，填写兼容 Chat Completions 的接口。输入框中可以直接写“检查问题二的代码，运行基线，按真实错误修复并重跑，把验证结果写入正文，再编译”。点击 **连续任务**，核对首轮请求和授权范围。普通单次对话仍用“预览并发送”。

- 默认逐次确认文件差异、本地执行和阶段切换。勾选“本次自动写入和执行”后，这些操作本轮自动完成。生成的 Python 脚本具有当前用户的文件和网络权限，运行环境未做沙箱隔离。
- 连续任务可自行读取案例文件，读取结果和程序输出会发往所选模型。公开检索使用 Crossref 元数据及可用摘要、GitHub 仓库信息。遇到匿名限流可通过环境变量 MW_GITHUB_TOKEN 配置 GitHub 专用令牌后重新启动。全文和代码仍需另行核对。
- 运行时输入新要求并点“追加指令”。模型正在生成的旧操作会被丢弃，已经运行的工具先完成。点击“停止”阻止后续调用。每次最多 24 次模型请求。中断后可输入“继续上一任务，先核对已有文件”重新启动。
- 按案例将对话和工具记录保存至工作区 .desktop-history 目录，重启可恢复近期记录。模型只接收有限的近期上下文。点“清空对话与资料”清除本题记录和附件选择。跨阶段导航不代表验收通过。
- 工具协议采用文本 JSON，模型需要能遵循格式要求。连续两次无法解析会暂停。独立审稿和专用技能仍须在支持的运行端完成。

## Windows 单文件版

在 [GitHub Releases](https://github.com/miyaane/math-model-workbench/releases/latest) 的 Assets 中下载 `MathModelWorkbench.exe`，在 Windows 10/11 x64 双击运行。依赖系统的 .NET Framework 4.7.2 或更高版本。程序未做代码签名。可用 PowerShell 的 `Get-FileHash .\MathModelWorkbench.exe` 与同一版本的 SHA256SUMS.txt 核对。

首次启动会释放内置 Python、Tk 和基础依赖至 `%LOCALAPPDATA%\MathModelWorkbench\app-*`，案例目录为 `%LOCALAPPDATA%\MathModelWorkbench\cases`。更新只需下载新版程序。换电脑时另行复制案例目录。源码工作区与单文件版各自维护案例。

内置 Python 可执行基础脚本并读写 Excel、读取 PDF。NumPy 等可选计算包不随本版提供。需要完整科学计算环境时，可在独立 Python 环境中运行案例脚本。论文编译需要安装 TeX 与规定字体。模型服务按下方说明填写。

从源码构建可在 Windows x64 标准 CPython 3.12 环境安装 requirements.txt，再运行 `python tools/build_windows.py`。构建器使用系统 .NET Framework 64 位 C# 编译器。运行 `Start-Process .\dist\MathModelWorkbench.exe -ArgumentList '--self-test' -Wait -PassThru` 检查退出码，0 表示临时案例自检成功。

## 源码首次启动

在 Windows 安装带 Tcl/Tk 的 Python 3.12 或更新版本。双击仓库根目录的 `start.cmd`。首次启动会调用 `setup.ps1` 创建虚拟环境、安装核心依赖并运行测试。如果已有环境但依赖不全，重新运行安装脚本。科学计算库、TeX、字体和专用技能见[依赖说明](../DEPLOYMENT.md)。

## 接口连接

填写服务商给出的 Chat Completions 兼容根地址、模型 ID 和密钥。程序会在地址后追加 `/chat/completions`，请勿重复填写。公网使用 HTTPS。本机服务可使用 `http://127.0.0.1:8000/v1` 等实际地址，无需鉴权的本机服务可留空密钥。桌面助手里选择的模型不会自动同步到这里。

可以直接在窗口中填写，也可以在启动前设置进程环境变量。以下示例仅演示地址和模型名，密钥可在窗口单独输入。

```powershell
$env:MW_BASE_URL = 'http://127.0.0.1:8000/v1'
$env:MW_MODEL = 'your-model-id'
.\start.cmd
```

可选变量 `MW_API_KEY` 只从进程环境读取。请勿将实际密钥写入仓库。点击“测试连接”发送一条短消息，服务商可能计费。非兼容协议需使用兼容网关。连接成功仅说明收到文本响应。

## 用一题走完流程

1. 导入文件夹或 ZIP，取一个唯一案例名。程序核对副本和指纹，再切换活动目录。下次打开可从下拉列表切换旧题。
2. 选择左侧阶段，查看验收要求。第一次选择赛题、附件、规则、`competition.md` 和 `STATUS.md`。跨目录可多次点“选择资料”。点击“预览并发送”，检查模型接收的全部消息。只在允许向该服务发送资料时继续。
3. 资料读取支持 UTF-8 文本、可提取文字的 PDF 前 15 页、XLSX 前 10 张表各前 20 行和 20 列的缓存值。每份摘录最多 24000 字符，总计最多 80000。扫描件、图像和长表请在本地核对，必要时生成专项摘录。公开检索按钮用输入的关键词打开 Scholar 与 GitHub，阅读原文后将来源和采纳理由保存进案例。
4. 要求模型一次返回一个完整文件，如“为问题一编写基线，保存为 03_code/baseline.py”。有完整文件标记才弹出差异窗口，核对后点击写入。未保存的建议保留在本次对话。切换案例或退出会保留本地对话记录。最近三轮问答会随下一次请求发出，旧附件不会随历史重发，当前选择持续有效至清空。
5. 先读代码，确认可信后点“选择并运行实验脚本”。入口限案例 `03_code` 下的独立 Python 文件，以案例根目录为工作目录，无交互输入，超时 15 分钟。脚本和编译工具拥有本机用户权限，未隔离运行。需要参数、长任务或更大环境时使用[命令行](../tools/README.md)。将实际运行输出和配置登记在实验清单，再运行汇总、证据核验与优化审计。可把输出另存到案例并加入下一次请求。
6. 各问同步更新推导、结果、验证、图表、证据、写作指南与 LaTeX。左侧可执行编译、表述扫描和最终检查。专用审稿与人工逐页复核依[完整流程](../WORKFLOW.md)执行，保留实际报告。选择阶段只记录导航位置，不签发通过结论。
7. 在 `07_delivery` 准备 JSON 清单并选“按清单生成 ZIP”。下面是一个最小示例，实际文件范围按[交付规范](../templates/submission_format.md)核对。匹配路径相对案例根目录。每次写入独立的 `export_*` 目录，包含压缩包和核验结果，文件不会自动外发。

```json
{"packages":{"support":["03_code/baseline.py","07_delivery/README.md"]}}
```

## 维护入口

|模块|职责|
|---|---|
|`WORKFLOW.md`、`AGENTS.md`|编号阶段、验收标准和共同约束|
|`tools/desktop.py`|界面、异步调用、发送与修改确认|
|`tools/desk_core.py`|阶段解析、案例边界、模型协议、文件预览与本地工具调度|
|`tools/workbench.py`、`tools/build_delivery.py`|可独立调用的本地检查、编译和打包工具|
|`workspace.json`、`cases/`|本机活动题、导航位置、研究记录和交付版本|

回归检查使用 `.venv\Scripts\python.exe -X utf8 -m unittest discover -s tools -p "test_*.py"`。接口测试使用本机回环服务，无需外部账户。
