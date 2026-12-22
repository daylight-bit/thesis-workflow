# 项目工作日志

## 用途

这个文件用于记录项目级的重要维护动作、已知问题、验证结果和清理边界。

和运行时日志不同：

- `logs/` 记录每次执行时的详细运行输出，适合看报错堆栈和过程日志。
- `PROJECT_WORK_LOG.md` 记录长期有效的信息，适合后续继续维护时快速接手。

## 建议记录格式

每次做较大改动时，追加以下内容：

```md
## YYYY-MM-DD

### 动作
- 做了什么

### 影响范围
- 涉及哪些文件或目录

### 验证
- 跑了什么命令
- 结果如何

### 风险 / 待办
- 还有什么没处理
```

## 当前项目关键信息

- 论文生成主链：
  - `thesis_assistant.py`
  - `src/core/workflow.py`
  - `src/core/docx_builder.py`
- 必须保留的核心目录：
  - `output/`
  - `src/`
  - `templates/`
  - `prompts/`
  - `config/`
  - `configs/`
  - `data/`
- 建议保留的运行状态和素材目录：
  - `workflow_states/`
  - `reference_cache/`
  - `.reference_cache/`
  - `cnki_references/`
  - `literature/`
  - `downloaded_papers/`
  - `user_supplied_content/`
  - `user_supplied_references/`
  - `markdown/`

## 2026-04-09

### 动作
- 清理了一批明确无关、可再生或调试残留内容。
- 新增本项目工作日志文件，便于后续持续维护。

### 已清理内容
- 目录：
  - `logs/`
  - `tmp/`
  - `tmp_integration_tests/`
  - `output_test/`
  - `test_diagrams_v2/`
  - `test_diagrams_v3/`
  - `test_diagrams_v4/`
  - `__pycache__/`
  - `.tmp-rtk-home/`
  - `.tmp-rtk-home-codex/`
  - `.tmp-rtk-home2/`
- 顶层文件：
  - 多个 `references_2026*.json`
  - `scholar1.html`
  - `scholar2.html`
  - `semi_auto_run_capture.log`
  - `semi_auto_topic_capture.log`
  - `semi_auto_topic_metrics.txt`
  - `semi_metrics.txt`
  - 以及更早清掉的一批 `debug_*`、`cnki_*`、`luobo_*`、`auto_*` 等调试文件

### 验证结论
- `output/` 未删除，后续生成的论文 Word 仍会正常放在该目录下。
- `logs/` 虽已清空，但程序下次运行时会自动重新创建。
- 顶层 `nul` 名称在 Windows 下表现为保留设备名，`Test-Path` 返回不存在，项目中没有需要继续处理的真实文件实体。

### 当前已知问题
- 中文论文标题在某些导出链路下可能被错误清洗，导致输出文件名退化成 `.docx`。
- 这个问题尚未在本日志中标记为“已修复”，后续应优先处理。

### 当前建议
- 以后要清理空间时，优先清理运行日志、测试产物、调试截图和临时目录。
- 不要把 `output/` 归到清理范围内。
- 若后续还需要我继续维护，先看这个文件，再结合当次 `logs/` 日志排查问题会更快。

## 2026-04-09（架构整理第一阶段）

### 动作
- 新增 `src/core/project_paths.py`，统一维护仓库根目录、配置目录、模板目录、输出目录、日志目录等关键路径。
- 重写 `src/core/config.py` 的路径解析逻辑，修正默认配置文件和 `.env` 的加载基准。
- 将 `thesis_assistant.py` 中的运行日志目录、阶段摘要目录和按学生输出目录统一到仓库根。
- 将 `src/core/chart_processor.py` 的默认图表输出统一到 `output/charts/`。
- 新增 `docs/PROJECT_ARCHITECTURE.md`，明确以后新增功能时的推荐放置位置和重构顺序。
- 新增 `test_project_paths.py`，用于快速验证路径基准是否正确。

### 影响范围
- `src/core/project_paths.py`
- `src/core/config.py`
- `src/core/chart_processor.py`
- `thesis_assistant.py`
- `docs/PROJECT_ARCHITECTURE.md`
- `test_project_paths.py`

### 验证目标
- 配置文件默认读取仓库根 `config/config.yaml`
- `.env` 默认读取仓库根 `.env`
- `output/` 作为统一输出根目录继续保留
- `logs/` 作为统一日志目录
- 图表默认落到 `output/charts/`

### 风险 / 待办
- `thesis_assistant.py` 仍然过大，后续应继续拆出输出协调和摘要写入逻辑。
- 中文标题清洗导致空文件名的问题尚未修复。
- 目前只完成了“统一基础设施”这一阶段，模板规则配置化还未开始。

## 2026-04-09（架构整理第二阶段-导出协调）

### 动作
- 新增 `src/core/output_coordinator.py`，集中管理论文、开题报告、修改版文档和运行摘要的命名规则与输出路径。
- 将 `thesis_assistant.py` 中重复的导出命名逻辑替换为 `DocumentOutputCoordinator` 调用。
- 将 `sanitize_filename` 从入口脚本收口到导出协调模块，避免命名规则继续分散。
- 修复开题报告 fallback 分支中残留的 `script_dir` 路径问题，改为统一从 `templates/` 目录读取模板。
- 扩展 `test_project_paths.py`，增加对导出协调模块的路径与命名验证。

### 影响范围
- `src/core/output_coordinator.py`
- `thesis_assistant.py`
- `test_project_paths.py`
- `docs/PROJECT_ARCHITECTURE.md`

### 验证目标
- 开题报告和论文正文继续按 `output/<学生姓名>/` 输出
- 运行摘要继续输出到 `logs/`
- fallback 模板路径统一来自 `templates/`
- 修改版文档输出规则不再在入口脚本内重复实现

### 风险 / 待办
- `safe_save_docx` 仍在入口脚本，后续可继续抽到导出层。
- 标题为空或被过度清洗时的更细致命名兜底仍可继续增强。

## 2026-04-09（学校格式骨架第一版）

### 动作
- 新增 `src/core/format_profiles.py`，引入学校格式档案层。
- 先注册两个 profile：
  - `guokai_default`
  - `generic_undergrad`
- 给 `ProposalBuilder` 增加可选 `profile` 参数，默认仍使用原有 `proposal_reference.docx` 和当前国开表头逻辑。
- 给 `DocxBuilder` 增加可选 `profile` 参数，封面学校名、文档类型标题、目录标题和封面字段标签改为从 profile 读取。
- 给 `WorkflowState` 新增 `school_profile` 字段，默认值为 `guokai_default`，旧状态文件加载保持兼容。
- 在 `thesis_assistant.py` 中接入学校格式解析逻辑，并将当前 profile 透传给开题报告和论文 Word 构建器。
- 给 `ThesisConfig` 增加 `school_profile` 字段，避免 `workflow.py` 独立生成文档时丢失格式上下文。
- 新增 `test_format_profiles.py`，验证默认 profile、兜底策略和 builder 初始化兼容性。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/proposal_builder.py`
- `src/core/docx_builder.py`
- `src/core/workflow.py`
- `thesis_assistant.py`
- `test_format_profiles.py`

### 验证
- `python -m py_compile src/core/format_profiles.py src/core/proposal_builder.py src/core/docx_builder.py src/core/workflow.py thesis_assistant.py test_format_profiles.py test_project_paths.py`
- `python test_format_profiles.py`
- `python test_project_paths.py`

### 结论
- 默认行为仍保持当前国开/广开这套 Word 生成逻辑。
- 项目已经具备继续扩学校模板的最小骨架，但尚未真正实现多学校版式差异化。

### 风险 / 待办
- `DocxBuilder` 与 `ProposalBuilder` 内部仍有不少国开格式细节未完全抽离。
- 下一步应继续把更多硬编码字段、模板选择和页码策略逐步迁移到 profile 层。

## 2026-04-09（学校格式骨架第二步-兼容补齐）

### 动作
- 补齐 `generate_topic.py` 的独立开题报告入口，使其显式继续走 `guokai_default`，避免多学校扩展影响原有国开生成结果。
- 给学校格式档案新增 `proposal_docxtpl_template_name` 与 `references_title` 字段，继续把模板选择和参考文献标题收口到 profile 层。
- 将 `thesis_assistant.py` 中开题报告的 `docxtpl` fallback 模板路径改为从当前学校 profile 读取。
- 将 `DocxBuilder.add_references()` 改为从 profile 决定参考文献标题与是否另起一页，默认行为保持不变。
- 在 `config/config.yaml` 与 `config/config.example.yaml` 中新增 `generation.school_profile` 配置示例，方便后续按学校切换格式。
- 扩充 `test_format_profiles.py`，增加参考文献标题与 `docxtpl` 模板字段的兼容性验证。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `thesis_assistant.py`
- `generate_topic.py`
- `config/config.yaml`
- `config/config.example.yaml`
- `test_format_profiles.py`

### 验证目标
- 主流程和独立入口默认仍使用 `guokai_default`
- 开题报告 fallback 模板选择不再散落硬编码
- 参考文献标题和分页规则具备继续按学校扩展的最小能力

### 风险 / 待办
- 论文正文模板 `thesis_template_name` 目前仍未接入统一模板选择链路，后续可继续补齐。
- `docs/PROJECT_ARCHITECTURE.md` 与 `README.md` 存在历史编码问题，后续整理文档时应一并修复。

## 2026-04-10（Word 快速解析能力）

### 动作
- 新增 `src/core/docx_parser.py`，使用 zip+xml 方式轻量解析 `.docx`，提取标题层级、段落、表格和文档元信息。
- 将 `thesis_assistant.py` 中用户正文/范文导入的 `.docx` 读取逻辑切换为轻量解析器，避免继续只按 `python-docx` 逐段拼文本。
- 新增 DOCX 解析缓存，重复导入同一路径的 Word 时按文件时间戳和大小复用结果。
- 在用户导入 Word 材料时输出结构摘要，并将压缩后的 DOCX 信息写入阶段产物，便于排查“导入后为什么识别不到章节”这类问题。
- 新增 `inspect_docx.py`，可直接对任意 Word 路径做快速结构分析。
- 新增 `test_docx_parser.py`，验证标题、表格、元信息和导入文本转换结果。

### 影响范围
- `src/core/docx_parser.py`
- `thesis_assistant.py`
- `inspect_docx.py`
- `test_docx_parser.py`

### 验证目标
- `.docx` 导入时能保留标题层级，提升后续章节识别准确率
- 同一文件重复解析可复用缓存
- 可独立查看 Word 的标题数、表格数、页数提示、标题预览和导入文本预览

### 风险 / 待办
- 当前页数等统计优先读取 Word 内置属性，若原文档未维护这些属性，可能显示为“未知”。
- 目前主要覆盖正文、标题和表格；后续如需图片、页眉页脚、批注、脚注等信息，可继续在轻量解析器中扩展。

## 2026-04-10（Word 读取扩展评估）

### 动作
- 评估了“用 MCP 或 Skill 提升 Word 读取能力”的可行性。
- 确认当前环境中没有现成的 Word 专用 MCP，只有 `figma` MCP 已配置。
- 新增全局 skill `inspect-word-docx`，固定已有 `.docx` 快速结构解析流程。
- 新增 `docs/WORD_PARSING_STACK.md`，记录当前推荐方案与外部候选方案的取舍。

### 结论
- 短期最优方案不是先接重型 MCP，而是优先复用项目内轻量解析器并通过 skill 固化调用流程。
- 如果后续需要补强通用文档转 Markdown，可再引入 MarkItDown。
- 如果后续需要把 Word 解析服务化，再评估 `docx-mcp` 之类的独立 MCP 服务。

### 风险 / 待办
- 新增 skill 需要在后续新会话中重新发现，若客户端缓存技能列表，可能需要重启或新开会话。
- 外部 MCP 方案暂未接入本地运行配置，当前仅完成筛选与落地建议。

## 2026-04-10（论文生成架构闭环）

### 动作
- 将 `src/core/document_verifier.py` 正式接入主流程，论文 `document` 阶段完成后会自动生成 `自动验收报告.json`。
- 移除 `thesis_assistant.py` 对 `tests.integration.test_full_auto_verification` 的生产期反向依赖，改为使用核心模块完成当前运行验收。
- 为 `--auto-verify` 增加项目级自检链路，覆盖路径、学校档案模板与论文模板加载保存的 smoke check。
- 扩展 `summary.json`，写入自动验收结果与报告路径，避免“产物有了但验收信息丢失”。
- 新增 `test_docx_template_pipeline.py`，锁定“按 profile 加载模板 -> 清空正文 -> 正常落盘”的最小回归链路。

### 影响范围
- `src/core/document_verifier.py`
- `thesis_assistant.py`
- `test_docx_template_pipeline.py`

### 验证结果
- `python -m py_compile src/core/project_paths.py src/core/output_coordinator.py src/core/format_profiles.py src/core/docx_builder.py src/core/workflow.py src/core/docx_parser.py src/core/document_verifier.py thesis_assistant.py test_docx_template_pipeline.py`
- `python test_format_profiles.py`
- `python test_docx_parser.py`
- `python test_project_paths.py`
- `python test_docx_template_pipeline.py`
- `python -c "import thesis_assistant; print('thesis_assistant_import: PASS')"`
- `python -c "from thesis_assistant import AssistantRuntimeOptions, ThesisAssistant; assistant=ThesisAssistant(runtime_options=AssistantRuntimeOptions(interactive=False,dry_run=True,auto_verify=True)); report=assistant._run_standalone_auto_verification(); print(report['overall_result'])"`

### 风险 / 待办
- 当前自动验收已覆盖结构、摘要、章节、参考文献和运行摘要一致性，但还没有下沉到“页码位置、目录域刷新、参考文献必须新起页”等更细的版式规则校验。
- PowerShell 启动时仍会触发本机 `conda` 的 GBK 编码报错，虽然不影响本轮脚本执行，但后续建议单独清理终端初始化环境。

## 2026-04-10（版式级验收与页码分节闭环）

### 动作
- 扩展 `src/core/docx_parser.py`，新增对分页符、分节、目录域、页码域、页眉页脚文本、页码起始值、参考文献标题前分页控制的轻量解析。
- 扩展 `src/core/document_verifier.py`，新增 `toc_field_present`、`page_number_field_present`、`section_structure_present`、`reference_section_new_page` 等版式级检查。
- 在 `src/core/format_profiles.py` 中补充论文前置部分与正文页码规则字段，为后续按学校细分页码策略预留配置入口。
- 在 `src/core/docx_builder.py` 中新增模板页眉页脚清理、正文新分节创建、页脚 `PAGE` 域插入和正文页码起始值设置能力。
- 在 `src/core/workflow.py` 中接入“目录后新开正文分节”的主链路，使封面/目录与正文页码逻辑解耦。
- 重写并增强 `test_docx_parser.py`、`test_docx_template_pipeline.py`，把版式对象存在性和文档验收通过结果纳入回归。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_parser.py`
- `src/core/document_verifier.py`
- `src/core/docx_builder.py`
- `src/core/workflow.py`
- `test_docx_parser.py`
- `test_docx_template_pipeline.py`

### 验证结果
- `python -m py_compile src/core/format_profiles.py src/core/docx_parser.py src/core/document_verifier.py src/core/docx_builder.py src/core/workflow.py test_docx_parser.py test_docx_template_pipeline.py`
- `python test_docx_parser.py`
- `python test_docx_template_pipeline.py`
- `python test_format_profiles.py`
- `python -c "import thesis_assistant; print('thesis_assistant_import: PASS')"`
- `python -c "from thesis_assistant import AssistantRuntimeOptions, ThesisAssistant; assistant=ThesisAssistant(runtime_options=AssistantRuntimeOptions(interactive=False,dry_run=True,auto_verify=True)); report=assistant._run_standalone_auto_verification(); print(report['overall_result'])"`

### 结论
- 论文 Word 生成链路已经具备最小可用的“模板样式继承 + 正文分节页码 + 版式级自动验收”闭环。
- 现阶段自动验收已经能直接指出“缺目录域、缺页码域、未分节、参考文献未另起页”这类之前需要人工翻 Word 才能发现的问题。

### 风险 / 待办
- 当前只做了“对象存在性与基础结构”校验，还没有做“页码数字必须从指定页显示、目录页码样式必须与某学校范文完全一致”的细粒度断言。
- 如果后续要支持更多学校，建议继续把“封面布局、目录页码样式、页码显示位置、参考文献标题样式”等规则继续收口到 profile 层。

## 2026-04-10（学校版式 profile 继续下沉）

### 动作
- 扩展 `src/core/format_profiles.py`，新增目录标题字间距、目录更新提示语、目录后分页、正文页码对齐、一级标题是否强制分页、参考文献标题对齐等字段。
- 调整 `src/core/docx_builder.py`，让目录、正文页码、一级标题和参考文献标题真正读取学校 profile，而不是继续写死在 builder 里。
- 调整 `src/core/workflow.py`，在“目录后还会新建正文分节”的情况下显式关闭额外手动分页，避免目录后多出空白页。
- 更新 `config/school_profiles/example_custom_school.json` 与 `docs/SCHOOL_PROFILE_USAGE.md`，把新的学校档案字段示例和说明补齐。
- 扩充 `test_format_profiles.py` 与 `test_docx_template_pipeline.py`，把 profile 驱动的目录/页码/标题行为纳入回归。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `src/core/workflow.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证目标
- 新学校不改代码也能通过 profile 控制目录是否加空格、是否显示目录更新提示语
- 正文页码位置能按 profile 切换
- 一级标题是否强制另起页可配置
- 参考文献标题对齐方式可配置
- 目录后不会因为“分页符 + 新分节”叠加而产生空白页

### 风险 / 待办
- 当前仍未把封面详细布局、摘要标题/关键词标签、参考文献字号粗细等版式项完全下沉。
- 如果后续要做到“按学校范文一比一复刻”，下一步应继续把封面表格列宽、标题字号、日期格式等参数也配置化。

## 2026-04-10（封面与摘要配置化）

### 动作
- 在 `src/core/format_profiles.py` 中继续扩展学校档案字段，新增开题报告封面日期显隐/格式/字号、论文封面日期显隐/格式/信息列宽/字号/数值对齐、摘要标题文本/空格开关、关键词标签文本等配置项。
- 在 `src/core/docx_builder.py` 中让开题报告封面、论文封面和摘要章节真正读取这些 profile 字段。
- 更新 `config/school_profiles/example_custom_school.json`，提供“关闭论文封面日期 + 自定义摘要标题/关键词标签 + 自定义封面列宽”的示例。
- 扩展 `test_format_profiles.py` 与 `test_docx_template_pipeline.py`，验证外部 profile 的新字段能被正确加载，且封面日期、封面字号、封面对齐、摘要标题、关键词标签都能按配置生效。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证结果
- `py_compile` 通过：
  - `src/core/format_profiles.py`
  - `src/core/docx_builder.py`
  - `test_format_profiles.py`
  - `test_docx_template_pipeline.py`
- `python test_format_profiles.py`
- `python test_docx_template_pipeline.py`
- `python -c "from thesis_assistant import AssistantRuntimeOptions, ThesisAssistant; ..."` 项目级自动验收自检通过，结果为 `PASS`

### 风险 / 待办
- 当前摘要部分只下沉了标题文字和关键词标签，摘要标题字号、段前后距、对齐方式尚未配置化。
- 封面间距、学校名称/文档标题/论文题目的字号和间距仍然主要写死在 builder 中，后续应继续下沉。

## 2026-04-10（封面主标题与摘要标题样式继续下沉）

### 动作
- 在 `src/core/format_profiles.py` 中新增开题报告封面和论文封面三大标题区的字号、段前距、段后距字段。
- 新增摘要标题的对齐方式、字号、段前距、段后距字段，继续把摘要样式从 builder 中抽离。
- 在 `src/core/docx_builder.py` 中新增封面标题 helper，统一开题报告封面与论文封面的顶部标题生成逻辑。
- 更新 `config/school_profiles/example_custom_school.json` 与 `docs/SCHOOL_PROFILE_USAGE.md`，提供这批字段的示例和说明。
- 扩展 `test_format_profiles.py` 与 `test_docx_template_pipeline.py`，验证封面学校名/文档标题/论文题目以及摘要标题样式都能按 profile 生效。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证结果
- `py_compile` 通过：
  - `src/core/format_profiles.py`
  - `src/core/docx_builder.py`
  - `test_format_profiles.py`
  - `test_docx_template_pipeline.py`
- `python test_format_profiles.py`
- `python test_docx_template_pipeline.py`

### 风险 / 待办
- 封面主标题区目前已支持字号与段前后距，但对齐方式仍默认走居中，如后续学校存在特殊样式可继续下沉。
- 摘要标题已支持对齐、字号和段前后距，但摘要正文与关键词段落的字号、缩进和行距仍未配置化。

## 2026-04-10（摘要正文与关键词段落配置化）

### 动作
- 在 `src/core/format_profiles.py` 中新增摘要正文和关键词段落的字号、首行缩进、行距、段前距、段后距字段。
- 在 `src/core/docx_builder.py` 中调整 `add_abstract()`，让中文摘要正文、关键词段落以及英文摘要段落复用 profile 配置，而不是继续写死为 `14pt / 0.74cm / 1.5 倍行距`。
- 更新 `config/school_profiles/example_custom_school.json`，加入摘要正文和关键词段落样式示例。
- 扩展 `test_format_profiles.py` 与 `test_docx_template_pipeline.py`，把这批字段的默认值、外部 profile 加载和值得验证的版式行为纳入回归。
- 更新 `docs/SCHOOL_PROFILE_USAGE.md`，补齐新字段说明，并同步刷新“当前边界”描述。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证
- 待执行：
  - `python test_format_profiles.py`
  - `python test_docx_template_pipeline.py`
  - 项目级自动验收自检

### 风险 / 待办
- 当前摘要正文与关键词已可配置，但封面信息行的段前后距与标签区对齐方式仍未完全下沉。
- 如果后续要继续做“学校范文一比一复刻”，建议下一步优先处理封面信息行和一级标题/参考文献标题的字号、粗细、段前后距。

## 2026-04-10（封面信息行与参考文献标题继续下沉）

### 动作
- 在 `src/core/format_profiles.py` 中新增开题报告封面信息行对齐、段前段后距、封面日期对齐与上间距字段。
- 在 `src/core/format_profiles.py` 中新增论文封面标签区对齐、信息行段前段后距、封面日期对齐与上间距字段。
- 在 `src/core/format_profiles.py` 中新增参考文献标题的字号、粗细、段前距、段后距字段。
- 调整 `src/core/docx_builder.py`，让开题报告封面、论文封面和参考文献标题真正读取上述 profile，而不是继续写死。
- 更新 `config/school_profiles/example_custom_school.json`、`docs/SCHOOL_PROFILE_USAGE.md`、`test_format_profiles.py`、`test_docx_template_pipeline.py`，把这批字段的示例、说明和回归一起补齐。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证
- 待执行：
  - `python test_format_profiles.py`
  - `python test_docx_template_pipeline.py`
  - 项目级自动验收自检

### 风险 / 待办
- 封面主标题区、摘要、参考文献标题已经较完整地下沉，但一级标题和二级标题的字号、粗细、段前段后距仍主要依赖 builder/style 默认值。
- 如果后续要更贴近不同学校范文，下一步建议继续把 `Heading 1/2` 样式参数下沉到 profile。

## 2026-04-10（目录标题与一级二级标题样式下沉）

### 动作
- 在 `src/core/format_profiles.py` 中新增目录标题的对齐、字号、粗细、行距、段前段后距字段。
- 在 `src/core/format_profiles.py` 中新增一级标题、二级标题的对齐、字号、粗细、首行缩进、行距、段前段后距字段。
- 调整 `src/core/docx_builder.py` 的 `add_toc()`、`add_heading1()`、`add_heading2()`，让目录标题和正文主标题样式真正从学校 profile 读取。
- 更新 `config/school_profiles/example_custom_school.json` 与 `docs/SCHOOL_PROFILE_USAGE.md`，补齐这批字段示例和说明。
- 扩展 `test_format_profiles.py` 与 `test_docx_template_pipeline.py`，把目录标题、一级标题、二级标题的样式行为纳入回归。

### 影响范围
- `src/core/format_profiles.py`
- `src/core/docx_builder.py`
- `config/school_profiles/example_custom_school.json`
- `docs/SCHOOL_PROFILE_USAGE.md`
- `test_format_profiles.py`
- `test_docx_template_pipeline.py`

### 验证
- 待执行：
  - `python test_format_profiles.py`
  - `python test_docx_template_pipeline.py`
  - 项目级自动验收自检

### 风险 / 待办
- 当前目录标题、一级标题、二级标题已经配置化，但三级标题和四级标题仍沿用 builder 内默认规则。
- 如果后续继续做“学校差异一键切换”，下一步建议优先处理三级/四级标题和目录提示语本身的样式。

## 2026-04-25（目录整理与入口收口）

### 动作
- 新增 `00_论文成品入口/`，作为人工快速查找论文成品的导航目录。
- 将根目录临时调试文件和 `tmp_*` 目录归档到 `_archive/tmp_debug_20260425/`。
- 将 `output/` 下测试、开发、自动验证产物归档到 `output/_dev_test_artifacts/`，保留真实学生论文目录。
- 将根目录 `test_*.py` 和部分 `verify_*.py` 迁移到 `tests/root_regression/`，并增加测试路径 bootstrap。
- 将历史探索脚本迁移到 `scripts/legacy_experiments/`。
- 删除根目录 `__pycache__/` 缓存目录；该目录为 Python 自动生成缓存，不影响功能。
- 重写根目录 `README.md` 和 `00_论文成品入口/README.md`，明确论文成品位置、终稿判断规则、国开官方样式真值和已归档位置。
- 新增 `scripts/set_explorer_clean_view.ps1`，用于在 Windows 资源管理器中切换“简洁视图”和“开发视图”。简洁视图只保留 `00_论文成品入口/` 与 `output/` 可见，其余技术目录和文件仅设置 Hidden 属性，不移动、不删除。
- 删除根目录 `nul` 残留项。该项为 0 字节 Windows 保留设备名残留，不属于项目业务文件；普通属性修改失败，已使用扩展路径删除。

### 影响范围
- `README.md`
- `00_论文成品入口/README.md`
- `tests/root_regression/`
- `scripts/legacy_experiments/`
- `output/_dev_test_artifacts/`
- `_archive/tmp_debug_20260425/`
- `scripts/set_explorer_clean_view.ps1`

### 验证
- 已通过：
  - `py -3 tests\root_regression\test_citation_alignment.py`
  - `py -3 tests\root_regression\test_trellis_runtime.py`
  - `py -3 tests\root_regression\test_verify_real_thesis_samples.py`
  - `py -3 -m compileall -q tests\root_regression scripts\legacy_experiments`

### 风险 / 待办
- `nul` 是 Windows 保留设备名显示项，普通移动和删除命令可能解析为 `\\.\nul`，本次继续跳过，不作为真实项目文件处理。
- `generate_case_documents.py`、`generate_proposal_template.py`、`generate_topic.py`、`gui_launcher.py` 暂时保留在根目录，因为它们可能仍是人工常用入口；如后续确认不常用，再移入 `scripts/` 或 `scripts/legacy_experiments/`。
- 如后续继续瘦身，优先确认 `generate_*` 和 `gui_launcher.py` 是否仍是常用人工入口，再决定是否迁移。
- 如资源管理器仍显示隐藏项，需要在 Windows 文件资源管理器中关闭“查看隐藏的项目”；代码和命令行不受影响。
- `scripts/set_explorer_clean_view.ps1 -Mode clean` 依赖 `00_` 前缀识别论文成品入口，避免 PowerShell 5 对中文脚本文字转码后匹配失败。
