# 真实首跑操作指南

本文档给出一次可直接执行的真实首跑流程，目标学生为“原达鹏”，题目为“广西平陆运河沿线水土保持措施在水利工程建设中的应用研究”。

## 1. 推荐首次真实运行命令

请在项目根目录执行：

```bash
python thesis_assistant.py ^
  --student-info-file tests/integration/test_student.yaml ^
  --topic "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究" ^
  --mode both ^
  --ai-engine codex ^
  --strict-references ^
  --reference-threshold 12 ^
  --stage-timeout-seconds 900
```

说明：

- 当前学生信息已可直接复用 `tests/integration/test_student.yaml`
- 当前命令会优先走自动化模式，不进入交互菜单
- 当前命令会强制执行真实文献闸门，不满足阈值时必须停在 `references`

## 2. 预期阶段输出

完整流程按以下阶段推进：

1. `init`
2. `topic_select`
3. `proposal`
4. `chapter_plan`
5. `references`
6. `outline`
7. `chapters`
8. `abstract`
9. `document`
10. `complete`

### 各阶段预期结果

#### init

- 读取 CLI 参数、学生信息、运行配置
- 初始化 AI 引擎、状态对象、日志
- 在 `workflow_states/` 创建或更新状态文件

#### topic_select

- 题目会被最终写入状态
- 当前命令已显式传入题目，通常不会再让你人工输入

#### proposal

- 生成开题报告内容
- 使用 `ProposalBuilder` 或本地模板生成开题报告 `.docx`
- 输出路径会写回状态

#### chapter_plan

- 生成章节规划
- 保存章节结构、章节摘要上下文和阶段产物

#### references

- 先做真实文献抓取与标准化
- 进行真实性评分、相关性评分、去重与阈值校验
- 真实文献 `< 12` 篇时，严格中止
- 真实文献 `>= 12` 篇时，才允许继续下游阶段

#### outline

- 生成论文大纲
- 写回状态并保存阶段产物

#### chapters

- 按二级标题粒度执行小节流水线
- 每个小节走三层降级策略
- 失败时保留 `partial_result` 和错误信息，便于断点恢复

#### abstract

- 本地优先生成摘要
- 模型只做可选增强

#### document

- 使用 `DocxBuilder` 完成本地化 Word 组装
- 输出最终 `.docx`

## 3. 真实运行时可能出现的日志提示

### 正常提示

- `[STATE] 进度已保存到 ...`
- `[P0] DrissionPage 同心圆扩搜...`
- `[OK] DrissionPage CNKI 获取器 [P0]`
- `[INFO] 获取到 X 篇候选文献`
- `[INFO] 通过真实性校验 X 篇`
- `[OK] Word 文档已保存 ...`

### 严格闸门触发提示

典型表现：

- `references` 阶段结束前出现文献不足提示
- 日志会明确给出缺口数量
- 工作流不会继续进入 `outline` / `chapters` / `abstract` / `document`

这是预期行为，不是 bug。

### 可能的异常提示

- `Timeout`
- `ReadTimeout`
- `CNKI 登录失败`
- `未找到足够的真实文献`
- `文件被占用`

## 4. 文献不足时的处理方式

### 严格中止后的正确恢复路径

当流程停在 `references` 阶段时，先不要去改正文生成逻辑，也不要手工塞入假文献。正确做法如下：

1. 检查 `workflow_states/<题目>.json` 是否已保存最新状态
2. 检查网络是否可访问 CNKI / 万方 / 百度学术
3. 检查 `GDPU_USERNAME`、`GDPU_PASSWORD` 是否有效
4. 重新执行同题目的恢复命令

推荐恢复命令：

```bash
python thesis_assistant.py ^
  --resume ^
  --topic "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究" ^
  --resume-from references ^
  --student-info-file tests/integration/test_student.yaml ^
  --ai-engine codex ^
  --strict-references ^
  --reference-threshold 12 ^
  --stage-timeout-seconds 900
```

### 允许做的修复动作

- 修复网络
- 修复机构登录凭证
- 重新跑 `references`
- 必要时人工优化题目关键词策略后再重跑

### 不允许做的动作

- 混入 AI 生成文献
- 手工伪造 `reference_details`
- 绕过 `strict_references`
- 在真实文献不足时继续生成正文

## 5. 如何查看运行摘要报告

### 成功完成后的摘要文件

成功跑完整条流程后，系统会写出：

```text
logs/<题目>_summary.json
```

当前题目对应的文件名大致为：

```text
logs/广西平陆运河沿线水土保持措施在水利工程建设中的应用研究_summary.json
```

### summary.json 重点字段

- `topic`
- `student_name`
- `student_id`
- `major`
- `completed_at`
- `stage_summary`
- `reference_summary`
- `subsection_summary`
- `output.proposal_path`
- `output.thesis_path`
- `output.thesis_size_bytes`

### 如果流程停在 references

严格中止时通常不会产出最终 `summary.json`。这时应优先查看：

- `workflow_states/<题目>.json`
- 其中的 `stage`
- 其中的 `last_error`
- 其中的 `reference_quality_summary`
- 其中的 `partial_result`

## 6. 如何验证最终 Word 文档质量

### 结构检查

打开最终 `.docx` 后，至少确认以下内容：

- 封面字段完整
- 中文摘要存在
- 关键词存在
- 正文章节顺序正确
- 参考文献存在且数量不低于阈值
- 参考文献未混入明显假条目

### 格式检查

- 标题层级符合国开大广西分部要求
- 字号、段落、行距没有明显错乱
- 页边距与页码正常
- 表格、图片、图题没有错位

### 内容检查

- 摘要与题目一致
- 章节之间没有明显重复段落
- 每章下的小节内容与标题匹配
- 文献引用主题与“平陆运河沿线水土保持措施”高度相关

### 交叉核对建议

- 用 `summary.json` 对照文献数量
- 用 `workflow_states/<题目>.json` 对照阶段完成状态
- 用最终 `.docx` 对照章节、摘要、参考文献是否都已落盘

## 7. 推荐的首跑节奏

1. 先跑一次真实命令，不要同时改代码
2. 如果停在 `references`，先修复文献来源问题
3. 文献阈值通过后，再观察 `chapters` 小节流水线稳定性
4. 最后验证 `document` 的本地 Word 输出结果

## 8. 结果判定标准

满足以下条件，才算首跑成功：

- `references` 阶段通过真实文献闸门
- 所有关键阶段都完成并保存状态
- `logs/<题目>_summary.json` 成功生成
- 最终 `.docx` 可打开且格式基本正确
- 无人工混入假文献
