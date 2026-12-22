# 规则包使用说明

## 目标

规则包用于把论文排版要求按“学校 + 专业 + 层次 + 文档类型”进行严格分类，避免不同学校、不同专业之间的模板和格式要求混用。

适用场景：

- 同一套生成器需要支持多个学校
- 同一学校下不同专业的章节要求、封面字段、模板路径不同
- 需要在生成前先做严格分类校验，不匹配时直接拦截

## 目录约定

建议按学校域和专业域分层存放：

```text
config/
  rule_packs/
    guokai_guangxi/
      administration_undergrad/
        profile.yaml
        mapping.yaml
        constraints.yaml
        rewrite.yaml
        style_anchor/
          sample_1.docx
        templates/
          thesis_template_standard.docx
```

其中：

- `guokai_guangxi` 表示学校分类域
- `administration_undergrad` 表示专业分类域
- 每一个目录就是一个独立规则包，不应该同时服务多个专业

## 规则包文件

### `profile.yaml`

定义排版档案和分类范围，核心字段如下：

```yaml
name: guokai_guangxi_administration_undergrad
display_name: 国家开放大学广西分部-行政管理-本科论文
school_scope_key: guokai_guangxi
school_scope_name: 国家开放大学广西分部
school_scope_aliases:
  - 国家开放大学广西学院
major_scope_key: administration
major_scope_name: 行政管理
major_scope_aliases:
  - 行政管理学
degree_level: 本科
document_type: thesis
strict_scope_match: true
thesis_template_name: thesis_template_standard.docx
body_reference_docx: guokai_reference_sample.docx
thesis_required_sections:
  - 绪论
  - 相关概念与理论基础
  - 现状与问题分析
  - 对策建议
  - 结论
```

建议至少配置这些分类字段：

- `school_scope_name`
- `major_scope_name`
- `degree_level`
- `document_type`
- `strict_scope_match`

### `mapping.yaml`

定义元数据映射和标题别名，典型用途：

- 把外部元数据中的 `student.school` 映射到系统内部的 `school_name`
- 声明“摘要 / 中文摘要”“参考文献 / 参考资料”等标题别名

### `constraints.yaml`

定义构建约束，典型字段：

```yaml
enforce_required_sections: true
required_sections:
  - 绪论
  - 相关概念与理论基础
  - 现状与问题分析
  - 对策建议
  - 结论
min_reference_count: 5
min_chapter_count: 5
min_abstract_length: 100
fallback_body_title: 正文
```

### `rewrite.yaml`

可选。用于描述正文润色策略。当前主链路支持：

- `off`: 不做改写
- `style`: 做风格统一
- `polish`: 做更强的学术润色

这里的改写能力定位是“学术润色 / 去模板化表达”，不是规避查重或绕过 AI 检测。

## 命令行用法

使用 `thesis_assistant.py --build-final` 直接执行最终构建：

```bash
python thesis_assistant.py ^
  --build-final ^
  --rule-pack config\\rule_packs\\guokai_guangxi\\administration_undergrad ^
  --content-file data\\demo_content.md ^
  --metadata-file data\\demo_metadata.json ^
  --references-file data\\demo_references.json ^
  --output-file output\\final_thesis.docx ^
  --rewrite-mode off
```

参数说明：

- `--rule-pack`: 规则包目录
- `--content-file`: 正文文件，支持 `md`、`txt`、`docx`
- `--metadata-file`: 元数据文件，支持 `json`、`yaml`
- `--references-file`: 可选，额外参考文献
- `--output-file`: 输出的最终 Word 路径
- `--rewrite-mode`: `off / style / polish`
- `--allow-scope-mismatch`: 允许分类不完全匹配，仅输出告警

默认行为：

- 学校、专业、层次严格匹配
- 不匹配时直接终止，不继续生成
- 生成结束后输出标准 artifacts
- 当最终校验结果不是 `PASS` 时，命令以非零退出码结束

## 分类校验规则

构建前会校验以下信息：

- 学校名称是否匹配 `school_scope_name` 或其别名
- 专业名称是否匹配 `major_scope_name` 或其别名
- 层次是否匹配 `degree_level`

例如：

- 规则包是“国家开放大学广西分部 / 行政管理 / 本科”
- 元数据是“国家开放大学广西分部 / 小学教育 / 本科”

这种情况会直接报错，不会继续生成，避免模板混用。

## 产物说明

构建成功后，除了最终 `.docx`，还会生成一个同名 artifacts 目录，包含：

- `run_summary.json`
- `reference_pool.json`
- `style_lint_report.json`
- `docx_verification.json`
- `render_validation.json`
- `semantic_model.json`
- `revision_report.json`

这些文件用于审计：

- 本次使用了哪个规则包
- 分类是否匹配
- 是否缺少必需章节
- 正文是否做了润色
- Word 校验失败在哪一项

## 当前示例

仓库内已提供一个示例规则包：

- `config/rule_packs/guokai_guangxi/administration_undergrad`

它演示了：

- 学校范围绑定
- 专业范围绑定
- 本科层次约束
- 必需章节约束
- 最终 Word 一键构建

## 建议

新增学校或专业时，不要在 Python 代码里硬编码分支，优先新增一个独立规则包目录。

推荐原则：

- 一个规则包只服务一个明确分类单元
- 学校不同就拆目录
- 专业不同就拆目录
- 层次不同也建议拆目录
- 样式锚点、模板和章节约束跟着规则包走
