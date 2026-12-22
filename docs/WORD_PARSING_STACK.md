# Word 读取能力建议

## 当前推荐栈

### 1. 默认方案：项目内轻量解析器

优先使用：

- `src/core/docx_parser.py`
- `inspect_docx.py`
- `thesis_assistant.py` 中的 `.docx` 导入链路

适用场景：

- 快速读取论文范文
- 快速识别标题层级
- 快速查看表格数量与表格内容
- 导入用户提供的 Word 正文材料
- 判断一个 Word 是否适合作为论文模板或范文

优点：

- 不依赖额外 MCP 服务
- 速度快，适合批量或重复读取
- 可直接接入当前论文生成工作流
- 已带缓存，不会反复解析同一文件

### 2. 优先补强：Codex Skill

已新增全局 skill：

- `C:\Users\28127\.codex\skills\inspect-word-docx`

用途：

- 固定“读取 Word 结构信息”的标准流程
- 优先调用 `inspect_docx.py`
- 在回答中稳定输出标题、表格、元信息和导入可用性

## 外部方案评估

### A. MarkItDown

来源：

- `https://github.com/mcp/microsoft/markitdown`

适合：

- 把 Word、PDF 等文档快速转成 Markdown
- 做通用文本抽取

不适合直接替代当前方案的原因：

- 更偏“转 Markdown”，不是专门为论文 Word 结构诊断设计
- 对标题、表格、模板适配的控制不如项目内解析器细

建议：

- 可作为后续可选增强
- 适合做“导入前快速转 Markdown”的备用链路

### B. Office-Word-MCP-Server

来源：

- `https://github.com/GongRzhe/Office-Word-MCP-Server`

特点：

- 功能很多，支持创建、读取、编辑 Word

当前不建议作为主方案：

- 仓库已归档，只读维护状态
- 更偏编辑型操作，不是专门优化“快速读懂 Word 结构”
- 引入后维护成本高于实际收益

### C. DOCX MCP Server

来源：

- `https://github.com/hongkongkiwi/docx-mcp`

特点：

- 面向 `.docx` 的 MCP 服务器
- 支持只读模式、提取文本、元信息、导出 Markdown

当前结论：

- 是可关注候选
- 但更适合作为“独立文档服务”，而不是立刻替换本项目内解析器
- 后续如果你想把 Word 读取彻底服务化，可以优先评估它

### D. LibreOffice MCP

来源：

- `https://github.com/patrup/mcp-libre`
- `https://github.com/WaterPistolAI/libreoffice-mcp`

特点：

- 覆盖面广，可读写 Office 和 LibreOffice 文档
- 适合需要实时编辑、转换、导出 PDF 等复杂办公流

当前不建议优先接入：

- 依赖 LibreOffice / UNO / 外部进程
- 环境复杂度明显更高
- 对你当前“论文 Word 快速识别和导入”这个目标来说偏重

## 推荐落地顺序

1. 继续以项目内 `docx_parser.py` 为默认读取方案
2. 优先使用 `inspect-word-docx` skill 做稳定调用
3. 如需更强的通用文档转 Markdown，再补 `MarkItDown`
4. 如需把 Word 读取做成独立 MCP 服务，再评估 `docx-mcp`
5. 只有在你明确需要“实时编辑 Office 文档”时，再考虑 LibreOffice MCP
