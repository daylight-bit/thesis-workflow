"""读取 Word 中老师留下的批注与修订痕迹，供导师意见闭环使用。"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Dict, List
from zipfile import ZipFile

from lxml import etree


WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": WORD_NS}


class WordFeedbackExtractionError(RuntimeError):
    """无法读取老师反馈 Word。"""


def _text(node: Any) -> str:
    return "".join(node.xpath(".//w:t/text() | .//w:delText/text()", namespaces=NS)).strip()


def _highlighted_text(document_root: Any) -> List[Dict[str, str]]:
    """提取正文中明确高亮的文字。

    高亮本身不能可靠表达老师的完整意图，因此只登记为待人工确认的反馈线索，
    不直接生成长期教师规则。
    """
    items: List[Dict[str, str]] = []
    for index, run in enumerate(document_root.xpath(".//w:r[w:rPr/w:highlight]", namespaces=NS), start=1):
        text = _text(run)
        if not text:
            continue
        highlight = run.xpath("string(.//w:rPr/w:highlight/@w:val)", namespaces=NS) or "default"
        items.append({
            "id": f"highlight_{index}",
            "kind": "highlight",
            "author": "",
            "date": "",
            "instruction": "高亮内容需人工确认修改意图：" + text,
            "anchor_text": text,
            "highlight_color": highlight,
            "requires_manual_confirmation": "true",
        })
    return items


def _context_for_comment(document_root: Any, comment_id: str) -> str:
    starts = document_root.xpath(".//w:commentRangeStart", namespaces=NS)
    for start in starts:
        if start.get(f"{{{WORD_NS}}}id") != comment_id:
            continue
        collected: List[str] = []
        for sibling in start.itersiblings():
            if sibling.tag == f"{{{WORD_NS}}}commentRangeEnd" and sibling.get(f"{{{WORD_NS}}}id") == comment_id:
                break
            text = _text(sibling)
            if text:
                collected.append(text)
        return "".join(collected).strip()
    return ""


def extract_word_feedback(docx_path: str | Path) -> Dict[str, Any]:
    """提取批注及插入/删除修订，不改动原 Word。"""
    path = Path(docx_path).expanduser().resolve()
    if not path.exists() or path.suffix.lower() != ".docx":
        raise WordFeedbackExtractionError(f"老师反馈 Word 不存在或不是 .docx：{path}")
    try:
        with ZipFile(path) as archive:
            names = set(archive.namelist())
            document_root = etree.fromstring(archive.read("word/document.xml"))
            comments_root = etree.fromstring(archive.read("word/comments.xml")) if "word/comments.xml" in names else None
    except Exception as exc:
        raise WordFeedbackExtractionError(f"无法读取 Word 批注或修订痕迹：{path}") from exc

    comments: List[Dict[str, str]] = []
    if comments_root is not None:
        for node in comments_root.xpath(".//w:comment", namespaces=NS):
            comment_id = str(node.get(f"{{{WORD_NS}}}id", "") or "")
            text = _text(node)
            if not text:
                continue
            comments.append({
                "id": f"comment_{comment_id}",
                "kind": "comment",
                "author": str(node.get(f"{{{WORD_NS}}}author", "") or "").strip(),
                "date": str(node.get(f"{{{WORD_NS}}}date", "") or "").strip(),
                "instruction": text,
                "anchor_text": _context_for_comment(document_root, comment_id),
            })

    revisions: List[Dict[str, str]] = []
    for tag, kind in (("ins", "insertion"), ("del", "deletion")):
        for index, node in enumerate(document_root.xpath(f".//w:{tag}", namespaces=NS), start=1):
            text = _text(node)
            if not text:
                continue
            revisions.append({
                "id": f"{kind}_{index}",
                "kind": kind,
                "author": str(node.get(f"{{{WORD_NS}}}author", "") or "").strip(),
                "date": str(node.get(f"{{{WORD_NS}}}date", "") or "").strip(),
                "instruction": text,
                "anchor_text": "",
            })
    highlights = _highlighted_text(document_root)
    return {
        "available": True,
        "source_docx": str(path),
        "comment_count": len(comments),
        "revision_count": len(revisions),
        "highlight_count": len(highlights),
        "items": comments + revisions + highlights,
        "requires_structured_closure": bool(comments or revisions or highlights),
        "manual_confirmation_required": bool(highlights),
    }
