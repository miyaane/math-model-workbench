# 工作台通用工具

## Excel数值模板导出

`python tools/export_excel.py manifest.json`仅用Python标准库将有限数值写入既有XLSX模板单元格。清单含template、output（相对清单目录）及updates（工作表名→单元格地址→数值）。保留未改ZIP部件和目标单元格样式、逐格回读、输出指纹，拒绝覆盖、未知表/格、非有限数及带公式模板；不承担公式重算或优化求解，也不声称支持所有Excel编辑功能。模板必须已经包含待填单元格。

可选number_format只改变目标格的数字显示，复制原样式并保留字体/边框/对齐，存储数值不舍入。数字显示格式由各题要求决定。测试可用`python -S -m unittest discover -s tools -p test_export_excel.py`验证核心不依赖第三方运行库。图片预览仍可使用可选渲染工具，但不进入导出部署依赖。

各题适配层负责稳定业务键映射、重复键/漏项、单位和约束检查，不将具体年度、地块或作物位置固化进通用工具。模板读取及独立回读可使用已锁定openpyxl；实际写入由通用导出器完成，保留未改的工作簿部件。专用渲染可选，不属于生产导出依赖。

## 显式清单打包

`build_delivery.py --case 案例目录 --config 清单JSON --output 案例内07_delivery/新版本`按配置中的packages映射（包名到相对glob列表）生成ZIP及逐文件MANIFEST.json。新版本目录必须不存在；排除运行库和目录链接目标，完成ZIP读取与文件指纹回读。配置示例见templates/package_config.json。打包后必须另行解压验证编译、必要数据重建及结果读取；记录实际验证所用的环境和依赖。

workspace.json的active_case指定活动案例；context返回实际启动文档和资料位置。请以该配置的当前值为准，不在通用指引中固定某一道题或等待状态。不存在活动论文时返回null，不以空main.tex制造完成状态。

```powershell
& '.venv/Scripts/python.exe' tools/workbench.py context
& '.venv/Scripts/python.exe' tools/workbench.py summarize
& '.venv/Scripts/python.exe' tools/workbench.py summarize --verify
& '.venv/Scripts/python.exe' tools/workbench.py research-check
& '.venv/Scripts/python.exe' tools/workbench.py paper-plan
& '.venv/Scripts/python.exe' tools/workbench.py paper-style
& '.venv/Scripts/python.exe' tools/workbench.py preflight --final
& '.venv/Scripts/python.exe' -m unittest discover -s tools -p 'test_*.py'
```

检查其他独立目录使用子命令之前的`--case cases/目录`或`--root 绝对目录`，两者互斥；无效活动路径报错，不静默回退。没有新题时，论文/研究命令报告缺少输入是正确行为，不创建伪结果。

## 新题初始化

```powershell
& '.venv/Scripts/python.exe' tools/workbench.py init --source '新题文件夹或ZIP绝对路径' --name '新案例目录名' --activate
```

init复用case_import.py，initialize_case.py旧入口保留。只导入新资料和通用框架，初始化空运行/采用登记与空problem.md，未建立活动论文；中英LaTeX示例仍位于templates/latex下。--activate在输入指纹核对后才原子替换workspace.json，保留其他配置字段；默认不激活。导入不等同赛事内容已核实。

默认最多10000个ZIP条目/目录文件、总计2GiB（原ZIP大小也受限），可用--max-files/--max-bytes显式调整。ZIP保留在00_inputs/_archives/，解压内容放同级包名目录，忽略的平台元数据记入import_report且仍在原ZIP中。拒绝路径逃逸、链接/特殊文件、Windows名称与大小写冲突、加密/损坏及超限内容。先在cases内临时目录完成复制/解压与流式SHA256核对，再建立案例；异常清理本轮目录，不覆盖旧案例及旧入口。路径被用户并发改动不属于事务锁保护范围；不要同时向同名案例导入。

## 环境诊断与论文编译

若使用mathspec和amsmath，先加载amsmath，再加载字体配置；随附中英文示例已按该顺序设置，并经本机实际编译验证。赛事类若间接加载ctex，须检查其默认字号是否覆盖文档类的11/12pt设置；以PDF中文字的实际尺寸与字体为准，不能仅凭源文件声明验收。

```powershell
& '.venv/Scripts/python.exe' tools/workbench.py doctor
& '.venv/Scripts/python.exe' tools/workbench.py doctor --imports --compile-tex
& '.venv/Scripts/python.exe' tools/workbench.py compile
& '.venv/Scripts/python.exe' tools/workbench.py compile --engine xelatex --timeout 180 --no-promote
```

doctor默认输出JSON，不安装/修复、不联网。--imports在隔离子进程中实际导入包并检查编译工具能否启动；--compile-tex用现有字体模板编译一页中英/公式小样，在tools/.test_tmp内生成并清理临时文件。基础依赖版本与requirements中的精确版本对照；可选库缺失不阻断核心工具。技能检查只检查指定目录内SKILL.md，支持--skills-dir，不代表技能已运行或能被当前宿主调用。成功字体小样仅覆盖所测字形，不能认证全部论文。

compile需实际main.tex；可用全局--case或--root选择目录。优先读取源中的`% !TeX program = ...`，否则默认xelatex，显式--engine优先；支持xelatex/lualatex/pdflatex。latexmk按模板判断BibTeX、Biber或无后端，禁用自动rc与shell escape；需要自定义构建配置的模板应先人工核对，不直接执行未知配置。新构建保存于06_paper/checks/builds/，保留console.txt、原TeX日志和report.json。仅当程序成功且本轮新PDF可读取时更新同源PDF；失败时旧PDF保留，报告pdf=null，不能拿旧稿算成功。--no-promote只保留独立构建结果。

诊断包含错误、溢出、缺字、未定义引用及字体警告、日志行号；无法从日志可靠得到PDF页码时留null。报告只统计总物理页与字体名称，不自动批准质量；之后仍需证据复核、真实正文页边界、PDF字体/视觉核验与preflight。存在警告会标compiled_with_warnings，成功退出不等于论文通过。

## 可选绘图预设

从项目根的模块入口调用`from tools.plot_style import set_paper_style, get_palette, save_fig`。set_paper_style('zh'/'en')明确检查Times New Roman/SimSun，配色支持colorblind/muted；数学符号使用已声明的STIX回退。按题目需要选择图式、坐标、边框和网格，不把默认样式当论文标准。

save_fig('05_figures/name.pdf', fig, evidence='对应实际证据位置')输出PDF、300DPI PNG及.figure.json，拒绝覆盖；缺字或dummy字形时拒绝交付产物。中文与数学公式处于同一mathtext文本对象时可能缺字，需拆分文本或改用已核验的TeX绘图后端，不以占位符替换。元数据明确evidence_verified=false、visual_reviewed=false；真实证据、字体逐字符、图谱覆盖与视觉仍须实际验收。

## 研究与结果

summarize按04_experiments/RESULTS_GUIDE.md核查登记与证据文件，成功/失败/未验证分开；生成.sources.json内容指纹。summarize --verify只读核对时效，不重算模型，也不证明结果为真或比较公平。

research-check读取02_models/research_contract.json，核查显式声明的目标量、验证单位、信息时刻和形状约束等；不从任意程序自动恢复模型，不能替代科学审查。

optimization-audit在summarize --verify对应的指纹当前有效后，读取现有manifest中各运行已登记的adoption_gate.json，核对布尔门槛与admissible一致性、未通过候选是否进入采用别名、以及输入folds.json的精确内容复用。命令：python tools/workbench.py optimization-audit，默认输出活动案例04_experiments/optimization_audit.json；错误返回1，输入/指纹错误返回2，复用警告本身不阻止执行。仅检查显式声明门槛的运行，旧运行没有该格式不等于未做优化。支持单一checks/admissible对象或多个候选分支；checks须非空且值为真实JSON布尔，不接受1/0/字符串。采用映射中的role可显式为adopted/comparison/diagnostic；全候选未通过的运行仍可作为comparison/diagnostic证据，不能默认混入采用。混合通过/未过的多分支采用仍需人工确认具体分支。工具不重算指标、不判定门槛合理、不证明计划先于结果、不发现任意代码中的全部验证划分、不保证预期泛化或性能上限。报告不写入实验清单，不改变选型、原结果或论文；已登记输入/源码/产物禁止被报告覆盖。

adopted_results.json定义成功运行的采用别名和产品依赖，生成脚本通过EvidenceGraph.path(alias)读取。evidence-snapshot --output保存不可覆盖的依赖指纹；impact --baseline或--changed指出受影响产品，不自动重算或认证研究结论。未声明依赖仍需核查。

## 写作与表述检查

paper-plan读取manuscript_plan.json与references_verified.json，检查逐节证据、引用对应和预计篇幅；计划页数不代表实际正文页数，元数据存在不证明引用语义正确。

paper-style默认检查活动main.tex并递归读取静态input/include，写06_paper/checks/paper_style_candidates.json。候选包括重复辩解、空泛免责、自我评价、过度限定以及英文对应表达，附文件/行号/上下文、重复计数和候选密度。忽略普通注释和常见代码展示区，不展开任意宏。以实际上下文审阅templates/paper_style_review.md；关键词命中不自动认定不当，零命中也不证明观感合格。不会自动改正文，必要假设、失败与不确定性必须保留。返回0指扫描完成、仍需审阅；输入/输出错误返回2。

阶段研究稿先补逐问研究，完整初稿验收后执行表述专项检查，再冻结nature-reviewer送审快照。审稿修改后再次扫描和实际审阅。正文或包含文件变化后旧表述报告过期，须对修改范围复核。

活动稿可用06_paper/active.json声明main和stage；无指针使用06_paper/latex/main.tex。换题不复制旧指针。完整论文仍需当届规则、正文默认20—30页，赛题特殊说明优先、约20真实正文引用、丰富科研图、字体/摘要数字粗体及审稿修改等联合验收。

## 静态预检与PDF

preflight递归检查静态TeX资源、引用、标签、占位符与可选日志；配置存在时叠加背景/重述、引用数量及对应、摘要数值粗体和正文页数。草稿缺口为警告，--final升级错误；不执行编译或科学/视觉/语言审阅。

正文页数需要真实PDF和06_paper/checks/body_pages.json：schema_version=1、reviewed=true、pdf_sha256、tex_sha256（扫描TeX相对主文件路径及指纹）、body_pages（1起物理页码）和boundary_evidence。摘要、目录、文献和附录不计，混合边界页保守排除。

静态解析不展开宏/条件分支，不能证明当前日志对应当前源。必须实际编译、核嵌入字体、摘要字重、逐页查看、数字语义、引用实质支持、表述检查和独立审稿。误报依据真实证据解释，不关闭要求使稿件通过。

官方模板以命令收集摘要时，可在案例paper_requirements.json设置`"abstract_commands": ["abstract"]`等实际命令名。检查器读取已配置命令的平衡花括号正文，含导言区调用；不把宏定义当摘要，也不将摘要引用当正文引用。默认仍识别abstract环境；实际模板是否打印该内容、字号和数值粗体仍须核验PDF。

工具测试仅使用合成临时工件，位于tools/.test_tmp并清理；不得将其当赛题数据或论文来源。

页数配置：默认minimum_body_pages=20、maximum_body_pages=30；已核实的赛题特殊规定直接更新案例配置，并在competition.md记录原文来源、页数范围及适用对象。只有上限时可将正文最低设为1，明确覆盖用户默认下限；总页数限制仍须单独核验。require_appendix检查入口，templates/appendix_review.md记录内容实质审查，两者均不能代替PDF逐页核对。

PDF逐字字体辅助核验：`python tools/pdf_font_audit.py <paper.pdf> --output <font_report.json>`。依赖PyMuPDF；仅当需要解析CFF符号别名时使用fontTools。保留原始非TNR英文/数字候选，并逐项证明求和/连乘/宽重音的实际嵌入字形；未解析或真实字母/数字不豁免。它不替代摘要字重、视觉或规则审查。
