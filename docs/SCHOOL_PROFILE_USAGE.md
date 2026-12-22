# 学校格式档案使用说明

项目当前支持两种学校格式档案入口：

## 1. 使用内置 profile 名称

适合已经内置到项目中的学校模板。

示例：

```yaml
generation:
  school_profile: "guokai_default"
```

当前内置示例：

- `guokai_default`
- `generic_undergrad`

## 2. 使用外部 JSON 或 YAML 档案

适合接入新学校，但暂时不想改 Python 源码。

可用方式：

- 直接在配置里填文件路径
- 把文件放到 `config/school_profiles/` 目录，然后在配置里填档案名

示例一：直接指定文件路径

```yaml
generation:
  school_profile: "config/school_profiles/example_custom_school.json"
```

示例二：放入目录后按名称引用

```yaml
generation:
  school_profile: "example_custom_school"
```

## 外部档案字段来源

推荐直接复制以下文件后修改：

- `config/school_profiles/example_custom_school.json`

当前支持的核心字段包括：

- `school_name`
- `proposal_document_title`
- `thesis_document_title`
- `toc_title`
- `toc_title_spaced`
- `toc_update_hint_enabled`
- `toc_page_break_after`
- `toc_title_alignment`
- `toc_title_font_size_pt`
- `toc_title_bold`
- `toc_title_line_spacing`
- `toc_title_space_before_pt`
- `toc_title_space_after_pt`
- `proposal_cover_labels`
- `proposal_cover_school_font_size_pt`
- `proposal_cover_school_space_before_pt`
- `proposal_cover_school_space_after_pt`
- `proposal_cover_document_font_size_pt`
- `proposal_cover_document_space_before_pt`
- `proposal_cover_document_space_after_pt`
- `proposal_cover_title_font_size_pt`
- `proposal_cover_title_space_before_pt`
- `proposal_cover_title_space_after_pt`
- `proposal_cover_date_enabled`
- `proposal_cover_date_format`
- `proposal_cover_field_font_size_pt`
- `proposal_cover_field_alignment`
- `proposal_cover_field_space_before_pt`
- `proposal_cover_field_space_after_pt`
- `proposal_cover_date_alignment`
- `proposal_cover_date_space_before_pt`
- `thesis_cover_labels`
- `thesis_cover_school_font_size_pt`
- `thesis_cover_school_space_before_pt`
- `thesis_cover_school_space_after_pt`
- `thesis_cover_document_font_size_pt`
- `thesis_cover_document_space_before_pt`
- `thesis_cover_document_space_after_pt`
- `thesis_cover_title_font_size_pt`
- `thesis_cover_title_space_before_pt`
- `thesis_cover_title_space_after_pt`
- `thesis_cover_date_enabled`
- `thesis_cover_date_format`
- `thesis_cover_label_width_cm`
- `thesis_cover_value_width_cm`
- `thesis_cover_field_font_size_pt`
- `thesis_cover_label_alignment`
- `thesis_cover_value_alignment`
- `thesis_cover_field_space_before_pt`
- `thesis_cover_field_space_after_pt`
- `thesis_cover_date_alignment`
- `thesis_cover_date_space_before_pt`
- `thesis_college_default`
- `proposal_branch_default`
- `proposal_learning_center_default`
- `proposal_header_prefix`
- `proposal_header_template`
- `proposal_reference_template_name`
- `proposal_docxtpl_template_name`
- `proposal_fallback_template_name`
- `thesis_template_name`
- `thesis_template_clear_body`
- `thesis_front_matter_clear_header_footer`
- `thesis_body_section_break_after_toc`
- `thesis_front_matter_has_page_number`
- `thesis_body_page_number_enabled`
- `thesis_body_page_number_start`
- `body_page_number_alignment`
- `heading1_page_break_before`
- `heading1_alignment`
- `heading1_font_size_pt`
- `heading1_bold`
- `heading1_first_line_indent_cm`
- `heading1_space_before_pt`
- `heading1_space_after_pt`
- `heading1_line_spacing`
- `heading2_alignment`
- `heading2_font_size_pt`
- `heading2_bold`
- `heading2_first_line_indent_cm`
- `heading2_space_before_pt`
- `heading2_space_after_pt`
- `heading2_line_spacing`
- `abstract_title`
- `abstract_title_spaced`
- `abstract_title_alignment`
- `abstract_title_font_size_pt`
- `abstract_title_space_before_pt`
- `abstract_title_space_after_pt`
- `abstract_body_font_size_pt`
- `abstract_body_first_line_indent_cm`
- `abstract_body_line_spacing`
- `abstract_body_space_before_pt`
- `abstract_body_space_after_pt`
- `keywords_label`
- `keywords_label_font_size_pt`
- `keywords_value_font_size_pt`
- `keywords_first_line_indent_cm`
- `keywords_line_spacing`
- `keywords_space_before_pt`
- `keywords_space_after_pt`
- `references_title`
- `references_title_alignment`
- `references_title_font_size_pt`
- `references_title_bold`
- `references_title_space_before_pt`
- `references_title_space_after_pt`
- `references_new_page`

## 推荐接入顺序

1. 先复制 `example_custom_school.json`
2. 按学校要求修改封面字段名、目录标题、参考文献标题和模板名
3. 把对应 Word 模板放入 `templates/`
4. 在 `config/config.yaml` 中设置 `generation.school_profile`
5. 运行项目并查看自动验收报告

## 当前边界

当前这套 profile 已经能覆盖：

- 模板选择
- 封面字段标签
- 目录标题的文字、是否加空格、对齐、字号、粗细、行距、段前段后距
- 目录更新提示语是否显示
- 目录后是否追加分页符
- 开题报告封面日期显隐、日期格式和封面字段字号
- 开题报告封面信息行的对齐方式、段前段后距，以及封面日期的对齐和上间距
- 开题报告封面学校名/文档标题/论文题目的字号和段前段后距
- 论文封面日期显隐、日期格式、信息列宽、信息字号和值区对齐方式
- 论文封面标签区对齐方式、信息行段前段后距，以及封面日期的对齐和上间距
- 论文封面学校名/文档标题/论文题目的字号和段前段后距
- 正文页码分节开关
- 正文页码对齐位置
- 一级标题是否强制另起页
- 一级标题与二级标题的对齐、字号、粗细、首行缩进、行距、段前段后距
- 摘要标题文字、摘要标题是否加空格、摘要标题对齐/字号/段前后距、关键词标签文字
- 摘要正文的字号、首行缩进、行距、段前段后距
- 关键词标签与关键词内容的字号、首行缩进、行距、段前段后距
- 参考文献标题和是否另起一页
- 参考文献标题的对齐、字号、粗细、段前段后距

后续如果要继续支持更细的学校差异，建议下一步继续把这些规则下沉到 profile：

- 封面各区块间距
- 三级标题与四级标题的字号、粗细、缩进、段前后距与对齐
- 目录更新提示语本身的字体与对齐
