# 外部项目借鉴记录（2026-08）

本项目首期不引入大型编排框架，优先复用现有 Python Word 链路。已核验项目及采用边界如下：

- `python-docx`：继续作为 DOCX 基础读写层。
- `python-docx-template`：后续用于官方模板原位填充实验，不替换当前确定性构建器。
- `docxcompose`：后续用于封面、正文、附录组合及 golden DOCX 黑盒比较。
- `Docling`：后续作为复杂 DOCX/PDF 内容结构解析的第二引擎，不负责最终 Word 排版。
- `PaperQA2`：借鉴主张、证据和引用绑定。
- `Promptfoo`：借鉴固定案例评测矩阵，首期不增加 Node 运行依赖。
- `LangGraph`：只借鉴持久状态和人工确认节点，不替换 Trellis。
- `STORM`、`GPT Researcher`：借鉴研究规划和多来源组织。
- `RAG-Anything`：保留为复杂图片、表格和公式检索的后续增强项。

Linux.do 在本次调研期间请求超时，没有采用未经核验的帖子或结论。
