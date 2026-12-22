# 项目架构说明

## 目标

这个项目的核心目标不是一次性把论文生成跑通，而是把“论文内容生成 + Word 格式生成 + 后续重复复用”做成一个可以长期维护的工作流。  
因此，架构上要优先解决以下问题：

- 路径和输出目录统一，避免生成结果散落到不同位置
- 模块职责清晰，方便以后继续加模板、图表、表格和新工作流
- 提示词、模板、运行日志、用户素材彼此分层，避免混杂
- 入口尽量稳定，底层能力逐步抽离，而不是每次都在主脚本里硬塞新逻辑

## 当前项目的第一阶段整理结果

2026-04-09 这一轮先做的是低风险基础整理，没有直接大拆主流程：

- 新增统一路径模块：`src/core/project_paths.py`
- 修正配置基准路径：`src/core/config.py`
- 将日志目录统一到仓库根的 `logs/`
- 将图表默认输出统一到仓库根的 `output/charts/`
- 将论文、开题报告、修改版文档的按学生输出统一到仓库根的 `output/<学生姓名>/`

这一步的目的很明确：先把“项目底座”变稳定，再继续做第二阶段拆分。

## 当前推荐目录职责

### 入口层

- `thesis_assistant.py`
  - 主 CLI 入口
  - 负责交互、流程编排、阶段切换
  - 不建议继续往里塞大量格式化和文件处理细节

### 核心工作流层

- `src/core/workflow.py`
  - 负责论文生成主流程配置和阶段控制
- `src/core/docx_builder.py`
  - 负责 Word 组装
- `src/core/proposal_builder.py`
  - 负责开题报告 Word 生成
- `src/core/chart_processor.py`
  - 负责图表、表格需求解析与生成
- `src/core/word_modifier.py`
  - 负责已有 Word 的二次修订

### 基础设施层

- `src/core/project_paths.py`
  - 统一项目路径和运行目录
- `src/core/config.py`
  - 统一配置读取、环境变量加载、输出目录解析
- `src/core/output_coordinator.py`
  - 统一论文、开题报告、修改版文档和运行摘要的命名与导出路径
- `src/core/reference_manager.py`
  - 参考文献管理
- `src/core/file_manager.py`
  - 文件与索引管理

### 资产层

- `templates/`
  - Word 模板、排版要求、学校格式说明
- `prompts/` 与 `src/prompts/`
  - 提示词资产
- `config/`
  - 项目配置

### 运行时产物

- `output/`
  - 最终论文、开题报告、图表等产物
- `logs/`
  - 运行日志、阶段摘要
- `workflow_states/`
  - 工作流状态缓存

### 用户输入素材

- `user_supplied_content/`
  - 用户正文、范文、说明材料
- `user_supplied_references/`
  - 用户提供的参考文献

## 以后新增功能时该放哪里

### 1. 新学校的新 Word 模板

放到：

- `templates/<学校或模板类型>/`
- 或继续沿用当前 `templates/`，但命名必须标准化

建议新增：

- 模板文件
- 模板说明文档
- 该模板专属的字段映射配置

不要直接把模板判断逻辑全部堆进 `thesis_assistant.py`。

### 2. 新的文档类型

例如：

- 任务书
- 中期检查表
- 答辩稿
- 实习报告

建议新增独立构建器：

- `src/core/task_book_builder.py`
- `src/core/midterm_builder.py`
- `src/core/defense_builder.py`

入口层只负责调用，不负责实现格式细节。

### 3. 图表和表格能力增强

继续沿着：

- `src/core/chart_processor.py`
- `src/core/local_chart_generator.py`：仅把当前任务已核验数据绘制为本地图表，不调用外部模型。

去扩，而不是把图表生成散落到各个文档模块里。

建议后续细分为：

- 图表解析器
- 图表渲染器
- Word 插入器

这样以后接 matplotlib、pyecharts、Mermaid、Plotly 都更稳。

### 4. 新的提示词体系

建议统一到单独资产目录管理，不要把大段 prompt 直接硬编码进 Python 文件。

推荐结构：

- `prompts/proposal/`
- `prompts/thesis/`
- `prompts/references/`
- `prompts/formatting/`

每个提示词最好带：

- 用途说明
- 输入参数说明
- 版本号或更新时间

### 5. 针对学校格式的规则引擎

后续如果要支持多个学校、多个学习中心、多个专业模板，建议新增：

- `src/core/format_profiles/`

例如：

- `src/core/format_profiles/guokai.py`
- `src/core/format_profiles/guangxi_open_university.py`

把封面字段、目录规则、页码规则、参考文献换页规则都做成配置化能力，而不是散在 builder 内部。

## 推荐的下一阶段重构顺序

### 阶段 1：统一基础设施

这一阶段已经开始：

- 路径统一
- 配置统一
- 日志统一
- 输出统一

### 阶段 2：拆主入口

重点目标：

- 把 `thesis_assistant.py` 中的文档输出、后处理、状态保存逻辑逐步拆出去
- 保留入口交互和流程编排

建议优先拆出的模块：

- 输出路径策略
- 阶段摘要与日志写入
- 文档导出协调器

当前已完成一小步：

- 新增 `src/core/output_coordinator.py`
- 已把开题报告、论文正文、修改版文档、运行摘要的输出命名规则收口

### 阶段 3：模板与格式规则配置化

重点目标：

- 不同学校封面规则配置化
- 目录与页码规则配置化
- 开题报告与论文模板字段配置化

### 阶段 4：能力插件化

长期建议：

- 引文抓取插件
- 图表生成插件
- Word 后处理插件
- 学校模板插件

这样以后扩功能不需要反复修改核心主流程。

## 参考的外部项目思路

这次整理不是凭感觉拍脑袋，主要借鉴了几类成熟项目的组织方式：

### 1. Cookiecutter Data Science

参考链接：

- https://github.com/drivendataorg/cookiecutter-data-science
- https://nestauk.github.io/ds-cookiecutter/structure/

借鉴点：

- 源码、配置、文档、数据、输出分层明确
- 约定优于配置，降低后续维护成本
- 适合把“论文素材、模板、输出、日志”拆成稳定目录职责

### 2. Prompt Assets / Prompt Files 思路

参考链接：

- https://docs.github.com/en/copilot/how-tos/custom-instructions/adding-repository-custom-instructions-for-github-copilot

借鉴点：

- 提示词应该作为资产管理，而不是散落在代码里
- 可复用、可发现、可版本化
- 更适合你这个项目后续反复生成开题报告、论文正文、Word 成品

### 3. 论文写作 / 草稿引擎分层思路

项目内已有：

- `src/tools/opendraft/`

借鉴点：

- 引擎层与业务工作流层分开
- 适合以后把“生成内容”和“生成 Word”进一步拆开

## 当前已知问题

这次没有一口气全部解决，后续还要继续推进：

- `thesis_assistant.py` 体积仍然过大
- `workflow.py` 和 `docx_builder.py` 仍偏重
- 中文标题在部分导出链路下可能被错误清洗成空文件名
- 模板规则仍然有一部分写死在代码里

## 维护建议

以后再继续改这个项目，建议按下面顺序做：

1. 先看 `PROJECT_WORK_LOG.md`
2. 再看 `docs/PROJECT_ARCHITECTURE.md`
3. 再看 `src/core/project_paths.py` 和 `src/core/config.py`
4. 最后才去碰 `thesis_assistant.py`

这样能避免每次一上来就在主脚本里临时补逻辑，越补越乱。
