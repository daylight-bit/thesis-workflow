# Repository Guidelines

## Project Structure & Module Organization
跨聊天持续执行约定：

- 后续论文正文数据表必须执行 `docs/CODEX_START_HERE.md` 的“正文表格长期要求（2026-09-15）”：三线表、首列完整可读、表头与数据分页合理，并检查实际渲染页面。此次用户仅要求记录，不修改已交付稿。

- 用户发送审批截图并要求完成时，执行 `docs/CODEX_START_HERE.md` 的“截图直接执行”规则。已批准的题目和对应开题框架不再重复确认；文件名含“草稿”不能否定审批。
- 每次续接先匹配当前学生、专业、教师、本地开题与已有正文，读取任务证据和未解决问题。换聊天不得从零重建已有论文。
- 遇到工具审批服务报错或推测目录不可写时，先在当前会话对正式入口的目标目录运行真实写入、读回预检；审批服务错误不能单独作为 F 盘不可写的证据。正式入口须在构建前检查学生输出、artifacts、日志、状态和私有运行目录，失败时只报告实际失败路径，不把权限问题留到 Word 生成后。
- 调度器可在正式构建前显式运行 `scripts/run_portable_python.ps1 -m src.core.formal_entry preflight --output <目标Word路径>`；只有返回 `status: ok` 才继续生成。论文和开题报告正式入口内部仍会再次预检，不能用调度器的旧结果代替当前会话证据。
- Word 正式新建和交付只允许使用 `src/core/formal_entry.py`。它统一调用 `final_build_service.py`（论文）和 `proposal_builder.py`（开题报告），强制官方模板、任务包、质量门禁和学生 output 路由。`run_safe_revision.py`、`rebuild_existing_thesis_docx.py` 和 `thesis_assistant.py` 仅保留为内部兼容代码，独立运行会阻断，不得直接发布 Word。
- 项目能力不足时最小修复现有模块并验证，不通过复制整份样稿、替换身份和拼装正文绕过项目。
- 交付使用项目 `output/<学生姓名>/`，报告绑定实际交付文件；另一份文件的报告不能证明当前稿已通过。仅通过渲染不能称为内容和引用全部合格。
- 上述约定适用于后续所有学生和新聊天。保存规则不代表当前论文已修订完成，未验证工作如实记录。

This repository is centered on the Python thesis workflow at the root. `thesis_assistant.py` is the main CLI entry point. Core logic lives in `src/core/`, shared helpers in `src/utils/`, source-specific retrieval code in `src/fetchers/`, prompts in `src/prompts/`, templates in `templates/`, and generated artifacts in `output/` and `workflow_states/`. Keep large runtime data in `data/`, `literature/`, or `reference_cache/` rather than mixing it with source.

There are two notable subprojects: `desktop-monitor/` for the Electron + React monitoring UI, and `src/tools/opendraft/` for the bundled OpenDraft engine and its pytest-based test suite.

## Build, Test, and Development Commands
- 所有项目 pytest 回归必须由 AI 后台调用 `scripts/run_project_tests.ps1`。禁止直接使用裸 `python -m pytest` 后再以“桌面 Python 缺少 pytest”为由跳过测试；统一入口会自动发现项目/桌面 Python、挂载 `private_state/runtime/site-packages`，并在缺失时把 `requirements-test.txt` 安装到项目私有运行目录。
- 无参数调用统一入口时，只收集当前源码的 `tests/root_regression` 与 `tests/test_topic_candidate_quality.py`；`release/` 中的历史外发包、`runtime/site-packages` 和其他运行目录不得参与回归收集。OpenDraft 测试必须显式传入 `src/tools/opendraft/tests`。
- `test_luobo_library.py`、`test_cnki_api.py` 和 `test_cdp_connection.py` 是依赖外部站点、人工参数或本机已开启 CDP 会话的联调脚本，不属于离线完整回归；默认测试配置必须排除它们，真实浏览器/接口联调需单独执行并单独报告。
- `pip install -r requirements.txt`: install the main Python dependencies.
- `python thesis_assistant.py`: start the interactive thesis workflow.
- `python test_system_integrity.py`: run the broad root-level system smoke check.
- `python test_chart_generation.py` or `python verify_fixes.py`: run focused regression scripts during iteration.
- `cd desktop-monitor && npm.cmd install`: install desktop UI dependencies.
- `cd desktop-monitor && npx playwright install chromium`: install the browser used by automation.
- `cd desktop-monitor && npm.cmd run dev`: start the Electron/Vite development app.
- `cd desktop-monitor && npm.cmd run build`: build the packaged desktop app.
- `scripts/run_project_tests.ps1 src/tools/opendraft/tests`: run OpenDraft tests through the project runtime.

## Coding Style & Naming Conventions
Follow existing Python style: 4-space indentation, UTF-8, `snake_case` for functions and files, `PascalCase` for classes, and small single-purpose modules. Prefer type hints on public APIs and keep docstrings concise. In `desktop-monitor/`, match the current TypeScript and React patterns: `PascalCase` components and clear script names in `package.json`.

## Testing Guidelines
Add tests alongside the code you change. Root-level checks follow `test_*.py` and `verify_*.py`; OpenDraft uses `pytest` with coverage and `test_*.py` naming. Mock external APIs, browsers, and live CNKI access whenever practical. Target at least 80% coverage for newly added public logic.

## Commit & Pull Request Guidelines
This workspace snapshot does not include `.git` history, so use clear Conventional Commit-style messages such as `feat: add reference fetch retry` or `fix: guard missing template path`. PRs should include scope, affected paths, commands run, and screenshots for `desktop-monitor/` UI changes. Link issues or task notes when available.

## Security & Configuration Tips
Copy `.env.example` to `.env` and keep secrets local. Do not commit API keys, browser session data, generated documents, logs, or release artifacts from `output/`, `desktop-monitor/release/`, or `src/tools/opendraft/logs/`.

## ChatGPT/Codex Desktop Workflow

This repository is operated through ChatGPT/Codex desktop tasks. The user supplies requests and materials in chat; agents run any required local commands themselves and must never ask the user to use the CLI.

For thesis, proposal, revision, formatting, citation, or final Word tasks, read `docs/CODEX_START_HERE.md` before working. In a Codex chat, do not invoke the nested Codex backend in `src/core/codex_client.py` and do not run `thesis_assistant.py --ai-engine codex`; use the active chat agent for content work and use the deterministic Word build, revision, and verification modules only as local implementation tools.

`src/core/legacy_text_generator.py` and `src/core/legacy_remote_generator.py` are historical CLI compatibility layers. They are not ChatGPT thesis-generation entry points, must not be used to bypass task contracts or quality gates, and must not be treated as the source of current writing rules. Current rules belong in the rule packs, `src/prompts/system.md`, task contracts, and deterministic build/verification modules.

For every thesis-related task, also read `docs/PORTABLE_GOVERNANCE.md`. The distributed project is a portable clean package: `private_state/` is created locally and may contain student, teacher, platform and quality-history data, so it must never be copied into a release package. Before a formal build, the task contract must contain a valid portable-governance snapshot. Do not claim a user-reported defect is prevented in future chats unless its quality issue has completed the project feedback protocol and its regression evidence has passed.

Before accepting a school/major task, read `config/supported_majors.json` and route the user-supplied major through `src.core.supported_majors.resolve_supported_major()`. The portable package formally supports administration, nursing, computer science and technology, law, Chinese language and literature (including both Chinese and ASCII parenthesis variants of the teacher-education direction), water resources and hydropower engineering, civil engineering, and engineering management. A `trellis_generated` observation directory is never a formal rule pack. If the catalog, the selected rule pack, any of its four core files, or an official template hash fails validation, only material inventory is allowed; do not generate or label a formal proposal/thesis. Every portable build must preserve `SUPPORTED_MAJORS_REPORT.json` and the `PORTABLE_MANIFEST.json.supported_majors` section.

Before showing any Guangxi Open University administration thesis candidate title in chat, build structured candidates with `topic` and at least two `source_cards`, then call `src.core.topic_region_policy.require_topic_candidates_for_display()`. A title may be shown only after this gate passes. It must use `明确研究问题——以真实县/区/县级市或其具体产业、村镇、社区、场馆、项目、设施为例`; a prefecture-level city alone, an abstract governance mechanism, or a generic government-service facility is not a concrete case. Never show broad titles such as `桂平市“三网合一”基层治理效能提升研究` or `贵港市“身边政务大厅”建设成效与优化研究`. If two local public sources, including at least one government source, cannot be verified first, continue research and do not offer the title for confirmation.

Before interpreting uploaded files, classify each one with `src/core/material_intake.py` and persist the result through `src/core/material_manifest.py`. Merge enforceable requirements with `src/core/document_spec.py`; official specifications and templates take precedence, while exemplars are reference-only and require an explicit dimension whitelist. They may inform format, structure, content density, and argumentation method but never supply copied sentences, data, case conclusions, or references. Do not proceed to a final build with unclassified materials or unresolved official-rule conflicts.

All proposal, thesis, rebuild, revision, formatting, and verification entry points must carry the unified `src/core/task_package.py` payload. Formal output is blocked when the task package hash drifts, materials are unclassified, `DocumentSpec` has an unconfirmed conflict, or an existing formal document is being modified without explicit user confirmation. Standard artifacts include `task_package.json`, `material_manifest.json`, and `document_spec.json`.

For every formal Guangxi Open University administration proposal, call `resolve_proposal_identity()` and `compile_task_contract()` before building. Empty strings never override known school, learning-center, student, or teacher profiles. The current institution values `桂平开放大学、学习中心: 贵港开放大学、桂平市学习中心 专业：行政管理` are valid profile values, not forbidden examples. Student-teacher assignments are private local records and may never be inferred across students or teachers. Unknown identity fields may appear only in a hidden draft; a formal proposal must be blocked.

In the proposal identity table, student ID, student name, teacher name, and teacher title values must all be explicitly left-aligned with no paragraph indentation. The verifier must reject inherited template indentation such as `w:left="1017"`; replacing text without clearing the old paragraph formatting is not acceptable.

Formal proposal rendering must use `validate_dual_render()`: WPS COM (`KWPS.Application`) is the primary renderer and LibreOffice is the cross-check. Do not call `wpscli word2pdf`; the installed WPS build exposes that command as an unavailable internal feature and opens a blocking dialog. A formal proposal may be published only when `delivery_gate_report.json` says `formal_eligible`.

For a `production` Guangxi Open University administration thesis, `build_final_document()` must compile the same identity, material-manifest, and task-contract governance bundle before touching Word output. Publication requires `identity_resolution_report.json`, `material_manifest.json`, `task_contract.json`, and a passing `task_contract_validation` entry in `quality_gate_report.json`; missing or tampered evidence blocks `可提交终稿.docx`.

When the user reports a defect, follow `docs/quality/feedback_protocol.md`: call `record_quality_issue()`, fix the current task and the project cause, add a privacy-safe regression sample, replay affected normal cases, then call `validate_and_promote_issue()` only after evidence passes. A Word-only edit is not a project fix. Teacher requirements are stored only under the teacher name through `teacher_requirements.py`; the legacy cross-teacher promotion APIs are disabled.

Formal thesis builds must run `src.core.similarity_audit.audit_similarity()` before writing Word. This is an internal duplicate-expression audit, not a CNKI/Wanfang/AI-detection substitute. If it reports high-risk reuse, the build remains blocked until a user-confirmed candidate rewrite has a passing fact, citation and policy-term safety report. Never use the legacy `TextProcessor.reduce_plagiarism()` as a basis for publishing a formal thesis.

For civil engineering, engineering management and water resources engineering, load the matching major rule pack and bind the paper to one real, verifiable project. Contract-management papers must include concrete contract clauses, signing/performance, variation/settlement or claim scenarios; large water hubs and small irrigation works must not share a generic background. Missing project identity or missing contract scene is a blocker, while a thin but non-fabricated engineering-context analysis may remain a warning for teacher review.

For computer-science system papers, never generate generic architecture diagrams from the title. Formal builds require current-project source code, a system-function diagram, runtime screenshots, linked test cases, and—when a database is applicable—an E-R diagram plus at least one native Word database-design table. Figures and tables must have continuous numbering, captions in the correct position, and an explicit prior body reference. Uploaded exemplars with duplicate figure numbers or skipped table numbers are failure samples, not formatting truth.

Every production thesis must compile `visual_requirement_plan.json` before publication. Computer-science system papers keep their professional hard requirements for real project diagrams, screenshots, E-R diagrams when applicable, database tables and test records. For nursing, administration, law, Chinese literature, civil engineering, engineering management and water-resources papers, follow the user-approved same-major exemplars: ordinary words such as “流程、机制、管理、协同、护理、施工” never create a mandatory figure/table requirement by themselves. A non-computer thesis requires visuals only when an official template, explicit teacher/user instruction, confirmed outline, supplied material, or the manuscript itself explicitly declares a concrete figure/table. Data charts and tables require source-card bindings and visible source text; diagrams must use nodes already explained in the body. A statement such as “如图/见表/程序框图/系统功能图” without a matching rendered figure or native Word table is a blocker. If no visual is substantively needed, record `not_required` and do not add filler graphics. All included figures/tables require continuous numbering, figure captions below, table captions above, prior body cross-references and final WPS/LibreOffice layout validation.

Do not read, print, copy, modify, or submit `.env`, `.codex_home*`, browser profiles, cookies, login sessions, or account credentials. Treat `output/`, `_archive/`, `tmp/`, `workflow_states/`, and `node_modules/` as historical/runtime data, not default task context.

Only call a document a final deliverable when its `.docx` exists, required artifacts exist, and both structure and render validation actually pass. State any unavailable or unverified check explicitly. Student deliverables must use `学号_姓名_专业_完整题目.docx` or `学号_姓名_专业_完整题目（开题报告).docx`; do not publish generic names or revision-stage labels when the identity fields and title are known.

## 用户指定的轻量写作 Skill

所有专业的论文和开题报告须执行 `src/prompts/system.md` 的“中国来源与广西关联（全专业）”要求。它适用于资料检索、起草、修订和文献选择，不只适用于护理学；不得以历史样稿中的外文来源覆盖用户的新要求。既有文件只在用户要求修订时修改，不批量改写历史论文。

论文、开题报告及其摘要、引言、结论的起草与内容修订，先读取并使用 `.agents/skills/anti-defensive-writing/SKILL.md`。来源为 https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill ，已安装中文版；不增加运行依赖、不自动更新远端版本。纯排版和命名任务不必加载。

该 Skill 作为现有论文工作流的语言与论证辅助，不取代专业规则、用户确认的大纲、导师要求和学校版式。突出有依据的研究重点，删除流水账、重复免责声明和无关自我否定；按完整论点组织自然段，避免连续一两句话碎片段落，也不强行统一段长。保留影响结论的重要局限、反面证据和适用条件，不为强调优势删改事实，不编造数据、结果或参考文献。未经用户确认，不按 Skill 的叙事重构建议改变题目、研究对象或核心章节。研究局限集中简明说明，不在各章重复。
