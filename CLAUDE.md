# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 仓库概览

这是一个以 `thesis_assistant.py` 为入口的交互式论文生成仓库，主目标是为国家开放大学（广西）本科毕业论文提供端到端工作流。仓库内还包含两个重要的次级工程：

- `desktop-monitor\`：独立的 Electron + React 桌面监控工具
- `src\tools\opendraft\`：内嵌的 OpenDraft 论文草稿引擎

主线开发通常围绕以下能力展开：

- 多阶段论文生成与断点续传
- CNKI / 机构登录 / arXiv 参考文献获取
- 国开大格式 Word 文档生成
- 开题报告与论文正文双产物流程
- 降重与降 AIGC 处理
- 可选的 Claude / Gemini / Codex / OpenDraft 生成路径

## 常用命令

默认都在仓库根目录执行，除非命令里明确 `cd` 到子目录。

主仓库没有统一的 build / lint / test 总入口；日常开发命令以交互启动、定向脚本和单文件测试为主。README 与配置示例文件只可作参考，主线行为以当前代码实现为准。

### 主 Python 应用

```powershell
pip install -r requirements.txt
python thesis_assistant.py
python thesis_assistant.py --resume
python thesis_assistant.py --resume --topic "论文题目"
python thesis_assistant.py --list
python thesis_assistant.py --clean
python thesis_assistant.py --opendraft
```

`thesis_assistant.py` 实际支持的命令行参数只有：`--resume`、`--topic`、`--list`、`--clean`、`--opendraft`。

### 主应用验证与定向测试

这个仓库主应用没有统一的根级 `pytest`/lint 工作流；大多数验证是仓库根目录下的独立脚本或 `unittest` 文件。

```powershell
python test_system_integrity.py
python -m unittest test_fix_verification.py
python -m unittest test_final_verification.py
python -m unittest test_optimal_fix.py
python -m unittest test_fix_verification.TestFixes.test_docx_builder_heading_enforcement
python test_chart_generation.py
```

如果你只改了某个根级回归脚本，优先运行对应单脚本或单个 `unittest` 用例，而不是假设存在统一测试入口。

### 参考文献与抓取链路

```powershell
python -m src.core.reference_manager
```

如果要调试 CNKI / 机构登录抓取链路，额外依赖通常还需要：

```powershell
pip install DrissionPage
pip install playwright
playwright install chromium
```

### `desktop-monitor\` 子项目

```powershell
cd desktop-monitor
npm.cmd install
npx playwright install chromium
npm.cmd run dev
npm.cmd run build
```

这个子项目当前只定义了 `dev` 和 `build`，没有单独的 lint / test script。

### `src\tools\opendraft\` 子项目

先看这两个文件：

- `src\tools\opendraft\README.md`
- `src\tools\opendraft\engine\README.md`

常见命令：

```powershell
cd src\tools\opendraft
pip install -r requirements.txt
python tests\test_ticket001_methodology.py
python tests\test_ticket002_analysis.py
python tests\test_live_crafter.py
cd engine
python draft_generator.py --topic "Your research topic" --level master
```

注意：嵌入仓库里最常见的 OpenDraft 验证方式是运行 `src\tools\opendraft\tests\test_ticket*.py` 这类独立脚本；不要先假设主仓库会统一跑它们。

## 高层架构

### 1. `thesis_assistant.py` 是交互式主控，而不是薄入口

这个文件承担了大量实际业务编排：

- `WorkflowState` 定义断点续传状态，并保存到 `workflow_states\*.json`
- `ThesisAssistant.STAGES` 定义标准阶段顺序：
  `init → topic_select → proposal → chapter_plan → references → outline → chapters → abstract → document → complete`
- 主菜单负责选题、续写、恢复进度、清理进度、切换 AI 引擎
- `--opendraft` 会切换到 OpenDraft 旁路流程
- 论文正文、开题报告、已有文档修改等交互逻辑都集中在这里

如果要改恢复逻辑、阶段跳转、菜单行为、引擎选择、开题报告/论文双流程，优先看这个文件。

主流程最常需要联动查看的入口通常是：`thesis_assistant.py`、`src\core\workflow.py`、`src\core\reference_manager.py`、`src\core\docx_builder.py`。

### 2. `src\core\workflow.py` 是程序化生成服务层

`ThesisWorkflow` 更像“结构化输入 → 完整论文输出”的服务层，适合非交互调用。它负责组合：

- `ClaudeClient` / `ThesisGenerator`
- `ReferenceManager`
- `DocxBuilder`
- `HybridDataFetcher`
- `ComputerScienceTemplate`

关键点：

- `ThesisWorkflow.__init__()` 默认强制 `ClaudeClient(use_cli=True)`
- 生成顺序是：大纲 → 参考文献 → 各章节 → 摘要/关键词 → Word 文档
- 参考文献优先走 `ReferenceManager`，不足时才回退生成器
- 计算机类选题会走 `src\core\cs_thesis_template.py` 的专门章节结构与图表逻辑

### 3. 生成后端分成“调用传输层 + 论文领域逻辑”

#### `src\core\claude_client.py`

同文件里有两层职责：

- `ClaudeClient`：负责实际调用 `claude -p`
- `ThesisGenerator`：负责论文领域提示词、广西地域约束、章节/摘要/参考文献生成规则

关键事实：

- 当前主运行路径已经切到 Claude Code CLI 登录态
- `ClaudeClient` 会主动移除 `ANTHROPIC_API_KEY` 和 `ANTHROPIC_BASE_URL`，强制走本机登录态
- 系统提示词实际从 `src\prompts\system.md` 加载，并带缓存
- README / 示例配置里残留的 API Key 说明不是当前主线真值

#### 其他可选后端

- `src\core\gemini_client.py`：Gemini SDK + 代理端点，失败时可回退 Claude
- `src\core\codex_client.py`：通过本地 Codex CLI 调用，复用论文生成逻辑
- `WorkflowState.ai_engine` 记录当前引擎选择

也就是说，主线默认是 Claude CLI；Gemini / Codex 是可选旁路，不要把它们当成默认依赖。

### 4. 参考文献链路由 `ReferenceManager` 统一调度

`src\core\reference_manager.py` 不是简单转发器，而是文献获取总入口。它负责：

- 多渠道初始化与可用性探测
- 关键词扩展与相关性过滤
- 去重、归一化、GB/T 格式化
- 不足篇数时的补充策略

当前主线优先级应按代码理解：

1. `src\fetchers\cnki\drission_fetcher.py`：DrissionPage 直控 Chrome，当前最高优先级中文来源
2. `src\fetchers\institutional\gdpu_login.py`：广东药科大学机构登录 Playwright 路径补充 CNKI
3. arXiv 英文文献补充
4. 其他 Selenium / 多源渠道虽然保留在仓库里，但可能被 `DISABLED_CHANNELS` 关闭

`src\core\keyword_expander.py` 是多个抓取器共享的搜索策略核心，不只是小工具。

### 5. 文本清洗、降重、文档生成是分层的

这部分不要混为一谈：

- `src\core\content_filter.py`
  - 去掉 AI 开场白、分析痕迹、Markdown 残留
  - 修复标题编号与结构
  - `deep_clean()` 用在开题报告和正文关键路径
- `src\core\text_processor.py`
  - 专门做降重与降 AIGC 重写
  - 提供 `RewriteIntensity`、`HumanizeStyle` 等策略枚举
- `src\core\proposal_builder.py`
  - 负责开题报告结构化落地
- `src\core\docx_builder.py`
  - 负责国开大格式落地
  - 管理封面、标题编号、目录、摘要、参考文献、图片、附录和模板填充

如果输出结构乱，先看 `ContentFilter`；如果 Word 样式错，先看 `DocxBuilder`；如果是开题报告结构问题，再看 `ProposalBuilder`；如果用户要求“更像人写的”，再看 `TextProcessor`。

### 6. 状态、输出、配置不是单一体系

仓库里同时存在几套并行机制：

- `WorkflowState`：交互式流程断点，保存在 `workflow_states\*.json`
- `src\core\file_manager.py`：项目化输出管理，维护 `output\index.json`
- `DocxBuilder` / `ProposalBuilder`：最终文档落盘
- `src\core\config.py`：配置加载入口

修改输出路径、项目索引、状态结构时，通常需要一起考虑：

- `WorkflowState`
- `FileManager`
- 文档生成器保存路径
- 配置读取逻辑

### 7. OpenDraft 集成是重适配层，不是简单子进程调用

`src\core\opendraft_adapter.py` 做了比较重的适配：

- monkey-patch `google.generativeai`
- 切换工作目录与 `sys.path`
- 把 OpenDraft 的生成调用重定向到本地 `claude -p`
- 缓存输出到 `output\opendraft_cache\`

这部分一旦出问题，通常不是单个函数 bug，而是运行环境、路径、模块导入顺序一起出问题。

另外，OpenDraft 的资料分成两层：

- `src\tools\opendraft\README.md`：整体项目说明、tests 入口、外围结构
- `src\tools\opendraft\engine\README.md` 与 `engine\pyproject.toml`：Python 引擎、19-agent 流水线和 engine-local tooling

### 8. `desktop-monitor\` 是独立 Electron 应用

这个子项目和主论文 CLI 基本解耦，核心分层如下：

- `desktop-monitor\electron\main.js`
  - Electron 主进程
  - 管理设置、IPC、刷新任务队列、日志导出、文件选择
- `desktop-monitor\electron\preload.js`
  - 通过 `contextBridge` 暴露 `window.monitorApi`
- `desktop-monitor\src\renderer\App.tsx`
  - React 渲染层主界面
  - 页面切换、账号筛选、刷新控制、验证码弹层
- `desktop-monitor\src\services\account_manager.js`
  - 基于 NeDB 的账号池
  - 500 条上限 FIFO 管理、状态更新、提醒标记
- `desktop-monitor\src\services\auth_logic.js`
  - Playwright 自动化核心
  - 登录、验证码处理、进入实践平台、读取论文状态、持久化浏览器 profile

只有在处理桌面监控、账号管理、Playwright 自动化界面时才需要进入这个子项目。

## 重要事实与易错点

### 文档与代码并不总是同步，优先相信主线代码

最典型的过时点：

- `README.md` 和 `.env.example` 仍强调 `ANTHROPIC_API_KEY`
- `config\config.example.yaml` 也保留了 API Key 配置说明
- 但当前主流程代码已经强制优先走 Claude Code CLI 登录态

因此，改认证、模型或提示词路径时，应以 `thesis_assistant.py`、`src\core\workflow.py`、`src\core\claude_client.py` 为准，不要只看 README。

### `src\prompts\system.md` 才是当前主线系统提示词路径

README 里的 `prompts\` 目录描述比较老；主线代码读取的是 `src\prompts\system.md`。

### 配置目录存在代码与仓库结构不完全一致的风险

`src\core\config.py` 当前是按 `src\config\config.yaml` 的相对位置去找配置，但仓库实际提供的示例文件位于根级 `config\config.example.yaml` / `config\config.yaml`。

处理配置问题时，不要只看文件是否存在；先核对实际解析路径，再决定是否修改配置加载逻辑或配置文件位置。

### 根目录测试脚本多为“定向回归检查”，不是完整测试矩阵

例如：

- `test_fix_verification.py`
- `test_final_verification.py`
- `test_optimal_fix.py`
- `test_system_integrity.py`
- `test_chart_generation.py`

它们更像问题修复后的回归保护。新增主线逻辑时，如果要补测试，优先沿用这种根级 `unittest` / 单脚本风格，除非你改的是 OpenDraft 子项目。

### `test_system_integrity.py` 的环境和资源假设比主线运行更严格，而且部分期望已偏旧

这个脚本会检查：

- `ANTHROPIC_API_KEY`
- `GDPU_USERNAME`
- `GDPU_PASSWORD`
- `templates\thesis_template.docx`

但当前主线 Claude 运行路径已经不依赖 `ANTHROPIC_API_KEY`，而模板目录里现有主模板文件名也不完全按这个脚本的旧假设命名。因此它更像“环境完整性巡检脚本”，不是主线运行真值来源。

### 参考文献链路依赖浏览器环境与渠道开关

如果参考文献数量异常少，先不要立刻改 prompt，先检查：

- DrissionPage 是否安装
- Playwright Chromium 是否安装
- CNKI 机构账号或个人认证环境变量是否可用
- `ReferenceManager.DISABLED_CHANNELS` 当前禁用了哪些通道
- `ReferenceManager` 初始化日志里哪些渠道真的可用

### OpenDraft 的 toolchain 信息存在“engine 配置”和“嵌入式验证方式”并存

`src\tools\opendraft\engine\pyproject.toml` 里配置了 `pytest`、`black`、`flake8`、`mypy`、`isort` 等 engine-local tooling；但这个仓库里最直接、最常用的验证方式仍是运行 `src\tools\opendraft\tests\test_ticket*.py` 独立脚本。

处理 OpenDraft 问题时，先分清你是在改：

- 主仓库里的 OpenDraft 集成适配层
- 还是 OpenDraft 引擎本身

两者的验证入口不一样。
