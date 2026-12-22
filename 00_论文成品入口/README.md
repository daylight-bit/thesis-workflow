# 论文成品入口

这个目录只做导航，不存放正式论文原件。正式 Word 成品仍统一保存在 `output/<学生名>/` 目录中。

## 重点论文目录

- 罗永良：`..\output\罗永良`
- 王书航：`..\output\王书航`
- 原达鹏：`..\output\原达鹏`
- 封浩：`..\output\封浩`

## 怎样判断哪个 Word 是终稿

优先查找文件名包含 `_终稿核验版_vN.docx` 的 Word 文件。

同一篇论文必须同时有完整 artifacts。至少应能找到：

- `run_summary.json`
- `docx_verification.json`
- `render_validation.json`
- `style_lint_report.json`
- `citation_alignment_report.json`
- `semantic_model.json`
- `revision_report.json`

只有同时满足下面条件，才算候选终稿：

- Word 文件真实存在，大小正常，并且可以被解析。
- `docx_verification.overall_result == PASS`
- `render_validation.available == true`
- `render_validation.passed == true`
- `style_lint_report` 通过。
- 国开论文通过官方排版样式、附件 4 写作规范、引用上标、参考文献顺序、目录同步和封面字段检查。

## 已归档的非正式产物

测试和开发产物已从 `output` 根目录移到：

```text
..\output\_dev_test_artifacts
```

根目录临时调试文件和目录已移到：

```text
..\_archive\tmp_debug_20260425
```

历史探索脚本已移到：

```text
..\scripts\legacy_experiments
```

根目录回归测试已移到：

```text
..\tests\root_regression
```

## 注意

不要直接删除 `output/<学生名>/` 下的文件。旧稿、修订稿和 artifacts 都可能用于回溯导师意见、引用顺序和排版问题。
