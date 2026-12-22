# Thesis Workflow 项目说明

本项目用于论文生成、旧稿重建、导师意见修订和终稿验收。当前重点维护对象是国家开放大学非学位论文，尤其是国开官方排版、正文引用、参考文献顺序、目录同步、封面字段和终稿 artifacts 的闭环校验。

## 快速入口

- 论文成品入口：`00_论文成品入口/`
- 真实 Word 输出目录：`output/<学生名>/`
- 唯一正式入口：`src/core/formal_entry.py`（论文 `thesis`、开题报告 `proposal`）
- 真实样本验收入口：`verify_real_thesis_samples.py`
- Word 结构检查入口：`inspect_docx.py`
- 安全导师修订：仅由正式入口作为内部步骤调用，禁止独立发布
- 长时回归入口：`src/tools/run_long_regressions.py`
- 可移植净包构建入口：`src/tools/build_portable_package.py`
- 桌面监控与 QQ 邮箱通知：`desktop-monitor/`

## 论文监控 QQ 邮箱通知

桌面监控在自动刷新成功后，会比较刷新前后的平台状态并读取详情页老师反馈。状态变化、驳回/退回和新反馈可通过 QQ SMTP 自动发到指定收件箱；同一账号和同一反馈在冷却时间内只发送一次，发信失败会保留重试机会，不会伪造“已发送”。

在桌面端“设置 → QQ 邮箱通知”填写收件邮箱、SMTP 账号和发件邮箱，点击保存授权码。授权码只保存在 Electron `userData` 的系统安全存储中，不进入项目目录、论文 Word、日志、导出 CSV 或可移植净包。默认 SMTP 为 `smtp.qq.com:465`（SSL）。桌面端必须保持运行，验证码仍需人工输入。

## 外发给其他人

不要直接压缩整个项目目录。必须构建“可移植净包”，其中仅包含代码、官方模板、通用规则和回归测试；学生、老师、平台、账号、历史 Word 和质量问题保留在使用者本机的 `private_state/`。净包在生成前和 ZIP 解包后都会执行内容级隐私扫描。

接收者解压后只需在 ChatGPT/Codex 中选择项目文件夹并说明需求。详细步骤见 `docs/PORTABLE_QUICK_START.md`，治理边界见 `docs/PORTABLE_GOVERNANCE.md`。

## 资源管理器简洁视图

如果只想在 Windows 资源管理器里看到论文成品相关目录，可以开启简洁视图：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set_explorer_clean_view.ps1 -Mode clean
```

开启后，根目录默认只显示：

```text
00_论文成品入口/
output/
```

这不会移动或删除代码，只是给技术目录和技术文件添加 Windows 隐藏属性。需要维护代码时，可以恢复开发视图：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set_explorer_clean_view.ps1 -Mode dev
```

## 论文成品在哪里

正式论文不要在根目录找，统一看：

```text
00_论文成品入口/
output/
```

重点学生目录：

```text
output/罗永良/
output/王书航/
output/原达鹏/
output/封浩/
```

候选终稿的判断规则：

- Word 文件真实存在且可解析。
- 文件名优先选择包含 `_终稿核验版_vN.docx` 的版本。
- 同名或对应 artifacts 目录必须完整。
- `docx_verification.json` 的 `overall_result` 必须为 `PASS`。
- `render_validation.json` 的 `available` 和 `passed` 必须为 `true`。
- `style_lint_report.json` 必须通过。
- 国开论文还必须通过官方样式模板、正文引用上标、参考文献顺序和目录可见文本同步检查。

## 当前目录分层

```text
00_论文成品入口/          给人工快速找论文成品的导航目录
output/                   正式论文、真实样本输出和 artifacts
src/                      核心 Python 代码
src/core/                 论文生成、Word 构建、终稿验收、引用复核等核心逻辑
src/tools/                安全修订、批量回归、工具脚本
templates/                Word 模板，国开运行模板为 guokaida_template.docx
config/                   规则包、学校 profile、机器规则配置
configs/                  运行配置和兼容配置
tests/root_regression/    从根目录迁移后的回归测试
scripts/legacy_experiments/ 旧探索脚本和历史实验脚本归档
docs/                     架构、规范、说明文档
.trellis/                 Trellis 任务、规范、记忆和工作流主真值
workflow_states/          工作流状态镜像
_archive/                 临时调试文件归档
```

## 国开论文固定真值

国开论文排版以后以外部官方样式文档为最高真值：

```text
F:\Data Set\（非学位）国家开放大学本科毕业论文排版装订样式.docx
```

运行时使用仓库内镜像模板：

```text
templates/guokaida_template.docx
```

国开写作、引用和参考文献规范以附件 4 为基线：

```text
F:\xwechat_files\wxid_4l2l13085fgc22_96f6\msg\file\2026-04\附件4：国家开放大学非学位毕业论文（设计）写作规范.docx
```

以后生成、重建、导师修订国开论文时，必须先校验运行模板与官方样式文档一致；不一致时应直接失败，不允许继续生成“差不多”的 Word。

## 常用命令

安装依赖：

```powershell
py -3 -m pip install -r requirements.txt
```

启动交互式论文工作流：

```powershell
py -3 thesis_assistant.py
```

检查真实样本：

```powershell
py -3 verify_real_thesis_samples.py
```

运行迁移后的单个回归测试：

```powershell
py -3 tests\root_regression\test_citation_alignment.py
```

运行长时回归时优先使用专用入口，不要只看终端是否超时：

```powershell
py -3 src\tools\run_long_regressions.py
```

## 已归档内容

为减少根目录干扰，已经把临时调试和历史开发产物移到归档目录：

```text
_archive/tmp_debug_20260425/
output/_dev_test_artifacts/
scripts/legacy_experiments/
tests/root_regression/
```

这些内容没有删除，只是不再放在根目录或正式 output 入口中干扰查找。

## 不要随意清理的内容

- `output/`：正式论文和 artifacts 输出。
- `templates/`：Word 模板和国开官方镜像模板。
- `.trellis/`：任务、规范、记忆和工作流主真值。
- `workflow_states/`：运行状态镜像。
- `reference_cache/`、`.reference_cache/`、`literature/`、`downloaded_papers/`：文献和缓存资料。
- `nul`：Windows 保留设备名显示项，不要用普通移动或删除命令处理。

## 开发约束

- 不再把只有 `.docx`、没有 artifacts 的文件视为终稿。
- 不再把旧范文样本作为国开排版真值。
- 不再从 PowerShell 内联中文 metadata 生成真实交付稿，应使用 UTF-8 metadata/spec 文件。
- 导师意见修订优先走 `src/tools/run_safe_revision.py`，不要使用历史硬编码脚本作为正式交付入口。
- 目录继续采用静态同步目录作为交付真值，以最终可见目录与正文标题页码一致为准。
