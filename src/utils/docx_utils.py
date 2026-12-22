# -*- coding: utf-8 -*-
"""
Word文档处理工具模块
提供统一的文档解析和创建功能，消除重复代码
"""

import io
from typing import List, Optional
from docx import Document
from docx.shared import Pt


# 跳过处理的关键词列表
SKIP_KEYWORDS = [
    "摘要", "Abstract", "ABSTRACT",
    "目录", "目 录", "Contents",
    "参考文献", "参 考 文 献", "References",
    "致谢", "致 谢", "Acknowledgement",
    "附录", "附 录", "Appendix",
]

# 章节标记列表
CHAPTER_MARKERS = [
    "一、", "二、", "三、", "四、", "五、", "六、", "七、", "八、", "九、", "十、",
    "第一章", "第二章", "第三章", "第四章", "第五章", "第六章",
    "（一）", "（二）", "（三）", "（四）", "（五）", "（六）",
]

# 最小段落长度（用于判断是否需要处理）
MIN_PARAGRAPH_LENGTH = 50


class DocxParser:
    """Word文档解析器"""

    def __init__(self, uploaded_file):
        """
        初始化解析器

        Args:
            uploaded_file: Streamlit上传的文件对象
        """
        self.uploaded_file = uploaded_file
        self.doc = None

    def _load_document(self):
        """加载文档"""
        if self.doc is None:
            self.uploaded_file.seek(0)
            self.doc = Document(io.BytesIO(self.uploaded_file.read()))
        return self.doc

    def _should_skip(self, text: str) -> bool:
        """判断段落是否应该跳过"""
        text_stripped = text.strip()

        # 检查是否包含跳过关键词
        for keyword in SKIP_KEYWORDS:
            if keyword in text_stripped[:20]:
                return True

        # 检查是否是章节标题
        for marker in CHAPTER_MARKERS:
            if text_stripped.startswith(marker):
                return True

        return False

    def _is_heading(self, para) -> bool:
        """判断是否是标题"""
        style_name = para.style.name if para.style else ""
        return "Heading" in style_name or "标题" in style_name

    def parse_for_processing(self) -> dict:
        """
        解析文档用于降重/降AIGC处理

        Returns:
            {
                "paragraphs": [{"text": str, "is_processable": bool}, ...],
                "processable_indices": [int, ...],
                "total_count": int,
                "processable_count": int
            }
        """
        doc = self._load_document()
        result = {
            "paragraphs": [],
            "processable_indices": [],
            "total_count": 0,
            "processable_count": 0
        }

        for i, para in enumerate(doc.paragraphs):
            text = para.text.strip()
            if not text:
                continue

            is_processable = (
                len(text) >= MIN_PARAGRAPH_LENGTH and
                not self._should_skip(text) and
                not self._is_heading(para)
            )

            result["paragraphs"].append({
                "text": text,
                "is_processable": is_processable,
                "index": i
            })
            result["total_count"] += 1

            if is_processable:
                result["processable_indices"].append(len(result["paragraphs"]) - 1)
                result["processable_count"] += 1

        return result

    def parse_for_thesis(self) -> dict:
        """
        解析文档用于答辩稿/开题报告生成

        Returns:
            {
                "title": str,
                "abstract": str,
                "chapters": [{"title": str, "content": str}, ...],
                "full_text": str
            }
        """
        doc = self._load_document()
        result = {
            "title": "",
            "abstract": "",
            "chapters": [],
            "full_text": ""
        }

        current_chapter = None
        full_text_parts = []

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            full_text_parts.append(text)
            style_name = para.style.name if para.style else ""

            # 检测论文标题
            if not result["title"]:
                if "Title" in style_name or "标题" in style_name or len(full_text_parts) == 1:
                    if len(text) < 50:
                        result["title"] = text
                        continue

            # 检测摘要
            if "摘要" in text[:10] or "Abstract" in text[:10]:
                result["abstract"] = text
                continue

            # 检测章节标题
            is_heading = self._is_heading(para)
            is_chapter_marker = any(text.startswith(marker) for marker in CHAPTER_MARKERS[:12])

            if is_heading or is_chapter_marker:
                if current_chapter:
                    result["chapters"].append(current_chapter)
                current_chapter = {"title": text, "content": ""}
            elif current_chapter:
                current_chapter["content"] += text + "\n"

        # 添加最后一个章节
        if current_chapter:
            result["chapters"].append(current_chapter)

        result["full_text"] = "\n".join(full_text_parts)

        # 如果没有检测到标题，使用默认值
        if not result["title"]:
            result["title"] = "未检测到标题"

        return result


# 注意：create_processed_docx 和 create_report_docx 函数已删除
# 所有 Word 文档生成应使用 src/core/docx_builder.py 中的 DocxBuilder 类
# 开题报告使用：DocxBuilder.build_proposal_report() 或基于模板的 docxtpl 方式
# 论文正文使用：ThesisWorkflow._build_document() 调用 DocxBuilder

