---
name: guet-building-environment-final-check
description: "Use when checking, generating, or revising Guilin University of Electronic Technology building-environment 2024 thesis Word deliverables, especially official .doc format compliance, cover fidelity, rendered DOCX/PDF evidence, probe-draft text blocking, references, appendices, and final artifacts."
---

# 桂电建环终稿总核验

## 核心原则

桂林电子科技大学建环 2024 论文终稿只能以用户提供的官方格式文档和仓库镜像为版式真值。不能用“表格行列数差不多”“JSON 写了 PASS”“肉眼猜测格式”代替真实 Word、PDF/PNG 渲染和 artifacts 核验。

## 固定真值

- 外部官方格式文档：`F:\Downloads\Browser\毕业设计（论文）撰写格式要求(建环2024年版）.doc`
- 运行时官方镜像：`config/rule_packs/guet/building_environment_2024_undergrad/templates/official_format_mirror.docx`
- 正式规则包：`config/rule_packs/guet/building_environment_2024_undergrad`
- 正式构建入口：`build_final_document(...)`

## 必查门禁

1. Word 本体必须存在、可解析、文件大小正常，不能只交 artifacts。
2. `run_summary.json` 必须记录桂电建环 profile、外部官方格式文档、镜像路径和基线检查结果。
3. `docx_verification.json` 必须 `overall_result == PASS`，且包含桂电专用检查项。
4. `render_validation.json` 必须 `available == true` 且 `passed == true`。
5. `guet_cover_visual_report.json` 必须存在且 `passed == true`，并包含 PDF 路径、第一页 PNG 路径和第一页文本抽取结果。
6. 封面必须复制官方镜像骨架填充字段，不能手工重画表格；结构签名至少核验题目表格 `2x2`、学生信息表格 `6x3`、列宽、标签顺序、第一页渲染文本。
7. 正式论文不得出现测试稿表达，例如“用于验证”“文档校验”“规则包”“格式探针”“样本内容”“format probe”“rule pack”“sample content”。
8. 中文摘要、英文摘要、目录、正文、谢辞、参考文献、附录必须按官方顺序分页。
9. 参考文献不少于 15 篇，至少 2 篇英文；参考文献另起页，字体、悬挂缩进和编号规则按规则包检查。
10. 图题在图下、表题在表上、表格优先三线表，公式按章节编号；缺少真实图表公式时必须标记风险，不能伪装满足。

## 推荐验证命令

在项目根目录执行：

```powershell
py -3 -m py_compile src\core\docx_builder.py src\core\document_verifier.py src\core\final_build_service.py src\core\style_lint.py tests\root_regression\test_guet_building_environment_rule_pack.py tmp\guet_manual_format_inspection.py
py -3 tests\root_regression\test_guet_building_environment_rule_pack.py
py -3 tmp\guet_manual_format_inspection.py
```

只有三条命令都退出码为 0，并且人工检查报告 `fail_count == 0`，才能说明当前桂电格式链路没有被这批已知问题破坏。

## 输出结论要求

回答用户时必须区分三类结论：

- 已结构化通过：列出实际运行命令、退出码、报告路径和 PASS 数量。
- 已渲染通过：列出 PDF、第一页 PNG、`guet_cover_visual_report.json` 路径。
- 仍需人工复核：正文内容质量、图表公式真实性、引用语义支撑关系等不能完全靠格式脚本自动判定的事项。

禁止只说“已经完成”。如果 Word 不存在、封面渲染报告缺失、测试稿表达未拦截、render 不可用或 artifacts 不完整，必须判定为不可交付。
