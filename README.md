# 数学建模工作台

**v0.3.1 · Windows 桌面端 · Python 3.12+ · LaTeX**

一套面向数学建模竞赛的全流程本地工作台，将赛题拆解、文献调研、模型求解、实验登记、LaTeX 排版与独立审稿串联为可复现的标准化流程。

[桌面端与 API 配置](docs/desktop.md) · [操作指南](USER_GUIDE.md) · [完整流程](WORKFLOW.md) · [工具说明](tools/README.md) · [环境依赖](DEPLOYMENT.md)

## 桌面端预览

![数学建模工作台桌面端界面预览](docs/images/desktop-preview.png)

基于 Windows 原生 Edge App 视图与本机安全桥接构建，支持**浅色 / 深色主题切换**与高 DPI 清晰显示：

- **顶部管理栏**：一键切换案例、导入赛题文件夹或 ZIP、打开案例目录，右上角滑出抽屉配置任意 Chat Completions 兼容接口（密钥仅驻留本地内存）。
- **左侧阶段导航与工具箱**：按 `00–10` 研究阶段逐项推进并记录进度；底部集成环境诊断、证据核验、论文编译、文献检索、脚本运行与交付打包。
- **右侧研写主区**：提供「模型对话」「阶段要求」「本地输出」三视图，支持 Markdown 与代码块高亮、Agent 工具步骤卡片及红绿高亮 Unified Diff 修改确认。
- **底部一体化输入盒**：支持按需挂载案例资料，一键发起单轮问答或「连续任务」，默认逐次弹窗确认修改与本地执行，也可为当次任务启用自动执行。

## 连续任务

选择案例并配置模型后，在输入框描述目标，点击“连续任务”。模型可以按需读取资料、修改多个文件、运行 Python、根据错误修复并重试、检索论文与仓库信息、编译论文。可在执行中追加指令或停止，按案例恢复近期对话。默认逐次确认修改和执行，也可为当次任务启用自动执行。详见[操作与数据范围](docs/desktop.md)。

## 快速开始

### Windows 单文件版（推荐）

在 [Releases](https://github.com/miyaane/math-model-workbench/releases/latest) 下载 MathModelWorkbench.exe，双击启动。内含 Python 与基础依赖，首次运行会解压到本机。案例保存在 `%LOCALAPPDATA%\MathModelWorkbench\cases`。科学计算扩展包、TeX、字体和专用技能按需另装。详见[桌面端说明](docs/desktop.md)。

### 方式一：源码启动

1. 双击根目录下的 [start.cmd](start.cmd)（首次启动需已安装含 Tk 的 Python 3.12+，缺少虚拟环境时会自动引导安装）。
2. 导入赛题文件夹或 `.zip` 压缩包，填写 Chat Completions 兼容接口的根地址、模型 ID 与密钥（也可纯离线运行本地检查工具）。
3. 选择当前阶段与所需资料，预览请求内容后发送；模型提出的文件修改均支持差异预览，确认后再写入。

### 方式二：AI 助手单行启动

在工作区直接发送一行指令即可创建独立案例并启动流程：

```text
这是新题：[赛题资料文件夹或 ZIP 的绝对路径]，按工作台规则启动。
```

助手会自动导入并核对资料、切换活动案例，随后依次推进规则核验、逐问拆解、数据审计、文献与 GitHub 调研、基线建模以及逐问同步研写。

## 核心特点

- **每题独立隔离**：每道赛题存放在独立的 `cases/<案例名>/` 目录，桌面端与命令行共用同一套流程规则；案例数据与 API 密钥不随源码分发。
- **研写双轨同步**：逐问完成“机理推导 → 算法求解 → 消融验证 → 科研制图 → LaTeX 正文”，实验记录、结果登记与论文证据表全程贯通。
- **规范排版与审稿**：内置 XeLaTeX 编译诊断与科研绘图预设，完整初稿依次经过防御性表述专项检查、独立审稿修订与最终编译核验（论文编译需本地 TeX 环境与规定字体，专用审稿技能需在支持的运行端执行）。
- **操作透明可控**：发往模型的请求上下文（规则、阶段要求、对话与资料摘录）均可提前预览；代码执行、论文编译、审稿与验收各自独立记录，不自动触发本地命令。

## 工作流总览

![数学建模全流程架构总览](docs/images/workflow.svg)

<details>
<summary><b>查看可编辑 Mermaid 架构源码</b></summary>

```mermaid
flowchart TB
    subgraph S1 ["01 · 赛题导入与规划"]
        direction LR
        A1["资料导入与规则核验<br/>原始数据只读存档 · 赛事约束核实"]
        A2["文献与开源方案调研<br/>近期论文对照 · 同类代码与许可评估"]
        A3["逐问拆解与基线计划<br/>任务矩阵拆解 · 可解释基线与验证方案"]
        A1 --> A2 --> A3
    end

    subgraph S2 ["02 · 逐问研写双轨循环（逐问闭环后进入初稿）"]
        direction LR
        B1["研究与计算轨<br/>机理推导 · 算法求解 · 消融与稳健性验证"]
        B2["LaTeX 写作与证据轨<br/>公式对齐 · 科研图谱 · 实验登记与证据表"]
        B1 <-->|"同步更新"| B2
    end

    subgraph S3 ["03 · 初稿门禁与独立审稿"]
        direction LR
        C1["完整初稿四要素门禁<br/>20–30页正文 · 约20条真实引用 · 完整图谱 · 附录核心代码"]
        C2["双轨审稿与针对性精修<br/>anti-defensive-writing 检查 → nature-reviewer 审稿 → 修订复查"]
        C1 --> C2
    end

    subgraph S4 ["04 · 编译核验与成果交付"]
        direction LR
        D1["XeLaTeX 编译与终验核查<br/>宋体/Times 字体 · 逐页视觉检查 · 证据链复核"]
        D2["完整参赛交付包输出<br/>最终论文 PDF · LaTeX 源码 · 核心可复现支撑材料"]
        D1 --> D2
    end

    S1 --> S2 --> S3 --> S4
    S3 -.->|"补实验或返修"| S2
```
</details>

完整阶段定义、门禁条件与验收细则见 [WORKFLOW.md](WORKFLOW.md)；如遇关键文献受限无法直接获取，助手会明确列出文献信息向你索取，其余工作并行推进。

## 默认成稿规范

以下为通用默认要求，若当届赛事官方文件有特殊规定，以官方为准：

- **篇幅与结构**：正文默认 20–30 页，包含明确的“问题背景”与“问题重述”章节，附录实际刊载支撑核心结论的关键代码。
- **引用与图谱**：约 20 条真实可核实的正文引用；图谱信息丰富、服务明确论证，无装饰性凑数图。
- **排版与字体**：中文统一宋体（SimSun），英文及数字统一 Times New Roman，摘要内所有数值加粗。
- **详细协作约定**：见 [AGENTS.md](AGENTS.md)。

## 案例目录结构

每道题独立维护于 `cases/<案例名>/`，根目录的 `templates/` 与 `tools/` 提供通用模板与校验工具：

```text
cases/<案例名>/
├── 00_inputs/       # 赛题原文与原始附件（只读存档）
├── 01_problem/      # 逐问拆解、文献调研与阶段交接
├── 02_models/       # 模型推导与公式设计
├── 03_code/         # 求解程序与核心实现
├── 04_experiments/  # 运行日志、结果登记与汇总
├── 05_figures/      # 论文图表与元数据
├── 06_paper/        # LaTeX 源码、写作指南、证据表与核验记录
└── 07_delivery/     # 最终参赛提交包与复现说明
```

## 常用命令行入口

本地环境默认通过 `.venv/Scripts/python.exe` 调用统一工具入口（完整参数与说明见 [tools/README.md](tools/README.md) 与 [操作指南](USER_GUIDE.md)）：

```powershell
# 环境与工具链自检
& '.venv/Scripts/python.exe' tools/workbench.py doctor

# 导入赛题（支持文件夹或 ZIP）并激活为当前案例
& '.venv/Scripts/python.exe' tools/workbench.py init --source '赛题路径' --name '案例名' --activate

# 查看当前活动案例与启动上下文
& '.venv/Scripts/python.exe' tools/workbench.py context

# 编译论文（在建立 main.tex 后执行）与表述风格扫描
& '.venv/Scripts/python.exe' tools/workbench.py compile
& '.venv/Scripts/python.exe' tools/workbench.py paper-style
```
