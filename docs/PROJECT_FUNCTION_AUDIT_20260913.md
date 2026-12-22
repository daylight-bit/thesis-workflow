# 项目功能与代码审计（2026-09-13）

## 审计结论

本次没有删除文件。当前默认论文流程可以继续使用，统一测试入口共 301 项全部通过；14 个为已有依赖告警，不是失败。项目中确实存在历史专项脚本、兼容入口和多版本便携发布副本，但它们不能仅凭“静态引用少”直接删除，否则可能破坏旧任务复现和发布包。

## A 类：正式流程，暂不删除

以下模块被当前构建、验收或回归测试使用，属于核心链路：

`final_build_service.py`、`word_modifier.py`、`docx_builder.py`、`docx_parser.py`、`document_verifier.py`、`deliverable_finalizer.py`、`document_pipeline.py`、`document_pipeline_models.py`、`dual_render_validator.py`、`render_validator.py`、`format_profiles.py`、`guokai_template_policy.py`、`material_intake.py`、`material_manifest.py`、`task_package.py`、`document_spec.py`、`task_contract.py`、`proposal_builder.py`、`proposal_verifier.py`、`quality_issue_registry.py`、`project_continuity.py`、`teacher_requirements.py`、`monitor_status.py`、`visual_content_policy.py`、`citation_alignment.py`、`style_lint.py`、`format_fingerprint.py`。

处理建议：保留；所有正式交付只从统一入口进入，不允许历史脚本绕过验收。

## B 类：兼容入口，暂不删除但不进入默认流程

`legacy_text_generator.py`、`legacy_remote_generator.py`、`codex_client.py`、`workflow.py`、`text_processor.py` 仍被旧测试、旧 CLI 或兼容场景引用。它们不应作为当前 ChatGPT 论文正文生成入口，但直接删除会影响历史任务和已有回归。

处理建议：下一阶段迁移到 `src/legacy/` 或独立兼容包，同时补充迁移后的回归；迁移完成前保持只读，不接入新任务。

## C 类：历史专项脚本，建议归档，不建议进入默认流程

`apply_wang_shuhang_feedback.py`，以及 `scripts/chaozhou_*.py`、`scripts/final_*`、`scripts/fix_*`、`scripts/complete_*`、`scripts/deep_*`、`scripts/revise_chaozhou_*`、`scripts/insert_chaozhou_*`、`scripts/sync_chaozhou_*`、`natural_similarity_reduction_pass.py`、`revise_nursing_proposals_from_advisor_*.py` 明显绑定旧学生、潮州任务或一次性修复。

处理建议：移动到 `archive/legacy_scripts/`，保留只读副本和用途说明；不要让默认构建器扫描或调用。移动前需确认对应旧交付物是否还要重现。

## D 类：低静态引用，需动态确认后再决定

`guangxi_data_loader.py`、`lightweight_data_searcher.py`、`mcp_reference_fetcher.py`、`nursing_cover_layout.py`、`opendraft_adapter.py`、`real_data_fetcher.py`、`reference_fetcher_v4.py`、`search_executor.py` 当前没有足够的直接导入证据，但可能通过配置、反射、旧入口、任务包或外部脚本调用。

处理建议：先做 AST/importlib/配置字符串扫描，再跑默认流程 smoke test 和各专业规则包测试；未完成前不要删除。

## E 类：发布副本与历史产物

`release/thesis-workflow-portable-*` 是多版本便携发布副本，包含重复的代码和清单；`output/`、`_history`、PDF、锁定文件和交付目录属于历史证据或产物，不应当作为源代码参与默认上下文。

处理建议：保留最新发布版本；旧版本压缩归档并保留清单。历史论文不要覆盖或删除，待用户确认后再清理。

## 已修复的项目性问题

正式修订现在调用 WPS 主渲染 + LibreOffice 交叉验收。对双渲染返回结果缺少显式 `available` 字段的兼容结果，系统会根据两个后端成功状态补齐字段，避免“已有成功证据却被后续门禁误判不可用”。

定向回归：9/9 通过。

全量回归：301/301 通过，14 个警告。

## 当前不能声称已经解决的事项

- WPS 历史产物是否全部重新渲染通过：需要对目标论文重新执行正式修订/验收，不能以旧 LibreOffice 证据替代；
- 低静态引用模块是否可删除：尚未完成动态调用审计；
- 历史脚本是否可以移动：需要确认是否还要复现对应旧任务；
- 旧输出目录是否可清理：需要用户确认保留范围。

## 推荐的最小后续动作

1. 不删除任何内容，先把 C 类脚本移动计划和 D 类动态审计做成单独变更。
2. 选李军池论文重新走正式入口，生成 WPS + LibreOffice 双渲染证据。
3. 只有正式入口和回归均通过后，才把旧脚本从默认扫描路径隔离。

