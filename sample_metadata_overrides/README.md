# 封面覆盖元数据

这个目录用于存放真实样本验收时的封面补充文件。

命名建议：

- 与源 Word 同名，仅扩展名改为 `.json`
- 例如：`2445001250606_封浩_行政管理_示例题目.json`

常见字段：

```json
{
  "school_name": "国家开放大学",
  "branch_school": "广西开放大学",
  "college": "贵港开放大学",
  "learning_center": "桂平市学习中心",
  "student_name": "封浩",
  "student_id": "2445001250606",
  "major": "行政管理",
  "thesis_title": "示例题目",
  "advisor": "王浩"
}
```

优先级：

1. 与源 Word 同目录、同名的 `.cover.json`
2. 本目录中的同名 `.json`
