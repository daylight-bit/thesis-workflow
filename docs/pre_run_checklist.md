# 真实运行前检查清单

本文档用于首次真实运行“状态机驱动的论文流水线”前的自检。目标是避免在 `references`、`chapters`、`document` 等关键阶段中途卡死，并确保严格文献闸门生效。

## 1. 环境依赖检查

### Python 版本

- 推荐 `Python 3.10` 或 `Python 3.11`
- 不建议首跑直接使用过新的解释器版本
- 先执行：

```bash
python --version
```

### 必要 pip 包

先在项目根目录执行：

```bash
pip install -r requirements.txt
pip install DrissionPage playwright
python -m playwright install chromium
```

至少需要确认以下包可用：

- `requests`
- `beautifulsoup4`
- `lxml`
- `selenium`
- `python-docx`
- `docxtpl`
- `Jinja2`
- `python-dotenv`
- `PyYAML`
- `tqdm`
- `colorama`
- `rich`
- `click`
- `anthropic`
- `DrissionPage`
- `playwright`

- pytest 不由用户手工安装。AI必须调用 `scripts/run_project_tests.ps1`；该入口会自动选择Python、挂载项目私有依赖，并在缺失时依据 `requirements-test.txt` 安装到 `private_state/runtime/site-packages`。自动配置失败时保留原始错误并阻断“已通过”声明。

### 可选但建议确认的本地能力

- Chrome 可正常启动
- 如果使用 Codex，引擎已完成 `codex login`，或已配置 `OPENAI_API_KEY`
- 如果使用 Gemini，本地 Gemini 代理服务可用，或直连 Key 已可用
- `templates/` 下模板文件存在
- `output/`、`workflow_states/`、`logs/` 目录有写权限

## 2. API Key 配置检查

### 推荐配置位置

- 项目根目录 `.env`
- 或系统环境变量

### 可能用到的 Key / 凭证

#### Codex 模式

- 推荐方式：执行 `codex login`
- 备选方式：配置 `OPENAI_API_KEY`

#### Claude 模式

- 必需：`ANTHROPIC_API_KEY`
- 可选：`ANTHROPIC_BASE_URL`
- 可选：`CLAUDE_MODEL`

#### Gemini 模式

- 必需：`GEMINI_API_KEY`
- 可选：`GEMINI_API_ENDPOINT`
- 可选：`GEMINI_MODEL`
- 如果走 Google REST 直连链路，可额外配置：`GOOGLE_API_KEY`

#### CNKI 机构登录

- `GDPU_USERNAME`
- `GDPU_PASSWORD`

### 检查方式

确认根目录 `.env` 已包含你要使用的那一套配置。例如：

```env
OPENAI_API_KEY=your_openai_api_key
ANTHROPIC_API_KEY=your_anthropic_api_key
GEMINI_API_KEY=your_gemini_api_key
GDPU_USERNAME=your_student_id
GDPU_PASSWORD=your_password
```

如果当前首跑使用 `--ai-engine codex`，最少要满足以下之一：

- 已执行过 `codex login`
- 已配置 `OPENAI_API_KEY`

## 3. 网络连通性检查

首跑前，至少人工访问一次以下站点，确认当前网络环境可达：

- CNKI 公开检索页：`https://kns.cnki.net/kns8/defaultresult/index`
- CNKI 机构认证页：`https://fsso.cnki.net/`
- 万方：`https://www.wanfangdata.com.cn/`
- 百度学术：`https://xueshu.baidu.com/`
- 360 搜索：`https://www.so.com/`
- 搜狗搜索：`https://www.sogou.com/`

### 建议检查项

- 当前网络不是完全离线
- 未被公司/校园代理拦截
- 浏览器访问 CNKI、万方时不是直接空白页或 403
- 若使用机构登录，广东药科大学认证链路能正常跳转
- 若使用 DrissionPage/Playwright，Chrome 首次启动没有被系统安全策略阻止

## 4. 首次运行推荐命令

推荐在项目根目录执行，示例：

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

- `--student-info-file`：建议先复用 `tests/integration/test_student.yaml`，确认流水线跑通后再替换为真实学生 YAML
- `--mode both`：一次生成开题报告和论文正文
- `--strict-references`：强制启用真实文献闸门
- `--reference-threshold 12`：真实文献最低阈值 12 篇
- `--stage-timeout-seconds 900`：将单阶段超时放宽到 15 分钟，适合真实首跑

## 5. 真实运行前的文件自检

- `tests/integration/test_student.yaml` 或你的真实学生 YAML 存在
- YAML 中至少包含：
  - `student.name`
  - `student.student_id`
  - `student.major`
  - `task.topic`
- `templates/template.docx` 存在
- `templates/proposal_reference.docx` 或开题报告模板存在

推荐学生 YAML 结构如下：

```yaml
student:
  school: 国家开放大学
  branch_school: 广西开放大学
  learning_center: 贵港学习中心
  name: 原达鹏
  student_id: "2445001250583"
  major: 水利水电工程
  education_level: 本科
  is_degree: 非学位
  supervisor: ""

task:
  topic: 广西平陆运河沿线水土保持措施在水利工程建设中的应用研究
  mode: both
  strict_references: true
  offline_mode: false

generation:
  ai_engine: codex
```

## 6. 常见错误及解决方法

### 文献不足，停在 references 阶段

现象：

- 日志明确提示真实文献不足
- 工作流停在 `references`
- 不会继续生成摘要、正文、Word

处理方式：

- 先检查 CNKI、万方、百度学术是否能访问
- 检查 `GDPU_USERNAME`、`GDPU_PASSWORD` 是否有效
- 检查题目是否过长，必要时人工确认关键词策略
- 保持严格闸门，不要手工混入 AI 假文献
- 修复网络或认证后，使用 `--resume --resume-from references` 重跑

### 请求超时 / 页面加载超时

现象：

- 日志出现 `Timeout`、`ReadTimeout`、页面等待超时

处理方式：

- 稍后重试
- 切换更稳定网络
- 避免同时跑多个浏览器自动化任务
- 首跑建议关闭无关代理软件
- 保持当前已保存状态，恢复时从失败阶段继续

### Word COM 不可用

现象：

- 某些外部脚本或环境依赖 Word COM 时失败

处理方式：

- 当前主流程优先使用 `DocxBuilder` / `ProposalBuilder` 本地生成 `.docx`
- 不要把 COM 作为主链路前提
- 若本机必须依赖 Office 组件，确认 Word/WPS 已完整安装

### 输出文件保存失败

现象：

- 报错提示文件被占用或无写权限

处理方式：

- 关闭已打开的 Word/WPS 文档
- 确认 `output/` 目录可写
- 保留程序自动生成的备用文件名版本

### Resume 后没有回到期望阶段

现象：

- 重新运行后没有从 `references` 或失败阶段继续

处理方式：

- 显式带上 `--resume`
- 显式带上 `--topic`
- 如需指定阶段，带上 `--resume-from references`
- 检查 `workflow_states/<题目>.json` 是否存在且最新

## 7. 建议的首跑策略

- 先用 `tests/integration/test_student.yaml` 跑通一次完整链路
- 确认 `references` 能稳定拿到不少于 12 篇真实文献
- 再替换为真实学生 YAML
- 每次只改一个变量：题目、学生信息、AI 引擎，不要一次同时改三项

## 8. 真实首跑后建议检查项

- 打开 `logs/<题目>_summary.json`，核对其中 `reference_summary.qualified_count` 是否与预期一致
- 打开最终 Word 文档，人工数一遍参考文献条目数量，确认与 `summary.json` 及 `workflow_states/<题目>.json` 中的文献统计一致
- 检查 `summary.json` 中的 `output.thesis_path` 是否存在，且文件大小不是异常的小文件
- 检查 `stage_summary` 中 `references`、`chapters`、`abstract`、`document` 是否为完成状态
- 如 Word 中参考文献数量与 `summary.json` 不一致，优先排查是否在 `document` 阶段发生了过滤、覆盖或人工修改
