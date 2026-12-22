"""图表与脚注存在时的条件性 Word 验收。"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from typing import Any
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


CAPTION_PATTERN = re.compile(r"^(图|表)\s*(\d+(?:[-－.]\d+)*)\s*(.+?)\s*$")


def _compact(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _match_caption(text: str) -> re.Match[str] | None:
    matched = CAPTION_PATTERN.match(str(text or "").strip())
    if matched is None:
        return None
    # 段首的图表引用仍是正文，不能作为题注或从前置引用检索中排除。
    title = matched.group(3)
    if re.match(r"^(?:显示|表明|说明|反映|根据|可见|所示|中的|中[，,])", title):
        return None
    if re.search(r"[。；;]", title):
        return None
    return matched


def _body_blocks(document: Document) -> list[dict[str, Any]]:
    paragraph_by_element = {id(paragraph._p): paragraph for paragraph in document.paragraphs}
    table_by_element = {id(table._tbl): table for table in document.tables}
    blocks: list[dict[str, Any]] = []
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = paragraph_by_element.get(id(child))
            if paragraph is None:
                continue
            blocks.append({
                "kind": "paragraph",
                "paragraph": paragraph,
                "text": str(paragraph.text or "").strip(),
                "has_graphic": bool(child.xpath(".//a:graphic") or child.xpath(".//w:pict")),
            })
        elif child.tag == qn("w:tbl"):
            blocks.append({
                "kind": "table",
                "table": table_by_element.get(id(child)),
                "text": "",
                "has_graphic": False,
            })
    return blocks


def _is_meaningful(block: dict[str, Any]) -> bool:
    return block["kind"] == "table" or bool(block.get("text") or block.get("has_graphic"))


def _neighbor(blocks: list[dict[str, Any]], index: int, step: int) -> dict[str, Any] | None:
    probe = index + step
    while 0 <= probe < len(blocks):
        if _is_meaningful(blocks[probe]):
            return blocks[probe]
        probe += step
    return None


def _is_centered(paragraph: Any) -> bool:
    direct = getattr(paragraph, "alignment", None)
    inherited = getattr(getattr(paragraph, "style", None), "paragraph_format", None)
    inherited_alignment = getattr(inherited, "alignment", None)
    return direct == WD_ALIGN_PARAGRAPH.CENTER or inherited_alignment == WD_ALIGN_PARAGRAPH.CENTER


def _numbering_failures(items: list[dict[str, Any]], *, kind: str) -> list[str]:
    labels = [str(item["number"]) for item in items]
    if not labels:
        return []
    if len(labels) != len(set(labels)):
        return [f"{kind}编号重复：{'、'.join(labels)}"]

    number_parts = [re.split(r"[-－.]", label) for label in labels]
    if all(len(parts) == 1 and parts[0].isdigit() for parts in number_parts):
        actual = [int(parts[0]) for parts in number_parts]
        expected = list(range(1, len(actual) + 1))
        return [] if actual == expected else [f"{kind}编号不连续：实际 {actual}，应为 {expected}"]
    if not all(len(parts) == 2 and all(part.isdigit() for part in parts) for parts in number_parts):
        return [f"{kind}编号格式混用：{'、'.join(labels)}"]

    failures: list[str] = []
    grouped: dict[int, list[int]] = defaultdict(list)
    chapter_order: list[int] = []
    for chapter_text, sequence_text in number_parts:
        chapter, sequence = int(chapter_text), int(sequence_text)
        if chapter not in grouped:
            chapter_order.append(chapter)
        grouped[chapter].append(sequence)
    if chapter_order != sorted(chapter_order):
        failures.append(f"{kind}章节编号顺序错误：{chapter_order}")
    for chapter in chapter_order:
        actual = grouped[chapter]
        expected = list(range(1, len(actual) + 1))
        if actual != expected:
            failures.append(f"{kind}{chapter}章编号不连续：实际 {actual}，应为 {expected}")
    return failures


def _has_prior_reference(
    blocks: list[dict[str, Any]],
    caption_index: int,
    *,
    kind: str,
    number: str,
) -> bool:
    pattern = re.compile(rf"{kind}\s*{re.escape(number)}(?:\D|$)")
    checked_paragraphs = 0
    for probe in range(caption_index - 1, -1, -1):
        block = blocks[probe]
        if block["kind"] != "paragraph" or block.get("has_graphic"):
            continue
        text = str(block.get("text") or "")
        if not text or _match_caption(text):
            continue
        checked_paragraphs += 1
        if pattern.search(text):
            return True
        if checked_paragraphs >= 6:
            break
    return False


def inspect_media_and_footnotes(
    path: str | Path,
    *,
    require_caption_cross_references: bool = False,
) -> dict[str, Any]:
    document = Document(str(path))
    blocks = _body_blocks(document)
    figures: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    media_block_indexes: list[int] = []
    first_meaningful_text_index = next(
        (
            index
            for index, block in enumerate(blocks)
            if block["kind"] == "table" or bool(block.get("text"))
        ),
        len(blocks),
    )
    for index, block in enumerate(blocks):
        # 封面最前方的校徽、装饰线或模板图片不是正文插图。真正的论文图
        # 必须出现在正文引用文字之后，因此首个可见文字之前的图片不纳入题注门禁。
        if block.get("has_graphic") and index >= first_meaningful_text_index:
            media_block_indexes.append(index)
        if block["kind"] != "paragraph":
            continue
        matched = _match_caption(str(block.get("text") or ""))
        if not matched:
            continue
        item = {
            "block_index": index,
            "kind": matched.group(1),
            "number": matched.group(2).replace("－", "-"),
            "title": matched.group(3),
            "paragraph": block["paragraph"],
        }
        (figures if item["kind"] == "图" else tables).append(item)

    figure_failures: list[str] = []
    for item in figures:
        previous = _neighbor(blocks, int(item["block_index"]), -1)
        if not previous or previous["kind"] != "paragraph" or not previous.get("has_graphic"):
            figure_failures.append(f"图{item['number']}题未紧接在对应图片下方")
        if not _is_centered(item["paragraph"]):
            figure_failures.append(f"图{item['number']}题未居中")
        if require_caption_cross_references and not _has_prior_reference(
            blocks, int(item["block_index"]), kind="图", number=str(item["number"]),
        ):
            figure_failures.append(f"正文未在图{item['number']}前明确引用该图")
    for media_index in media_block_indexes:
        following = _neighbor(blocks, media_index, 1)
        following_match = (
            _match_caption(str(following.get("text") or ""))
            if following and following["kind"] == "paragraph"
            else None
        )
        if not following_match or following_match.group(1) != "图":
            figure_failures.append("检测到正文图片缺少紧随其后的图题")
    figure_failures.extend(_numbering_failures(figures, kind="图"))

    table_failures: list[str] = []
    for item in tables:
        following = _neighbor(blocks, int(item["block_index"]), 1)
        if not following or following["kind"] != "table":
            table_failures.append(f"表{item['number']}题未紧接在对应表格上方")
        if not _is_centered(item["paragraph"]):
            table_failures.append(f"表{item['number']}题未居中")
        if require_caption_cross_references and not _has_prior_reference(
            blocks, int(item["block_index"]), kind="表", number=str(item["number"]),
        ):
            table_failures.append(f"正文未在表{item['number']}前明确引用该表")
    table_failures.extend(_numbering_failures(tables, kind="表"))

    with ZipFile(path) as archive:
        footnotes = archive.read("word/footnotes.xml") if "word/footnotes.xml" in archive.namelist() else b""
    footnote_ids = sorted({int(value) for value in re.findall(rb'w:id="(\d+)"', footnotes) if int(value) > 0})
    footnote_failures: list[str] = []
    if footnote_ids and footnote_ids != list(range(1, len(footnote_ids) + 1)):
        footnote_failures.append(f"脚注编号不连续：{footnote_ids}")

    failures = list(dict.fromkeys(figure_failures + table_failures + footnote_failures))
    return {
        "available": True,
        "figure_count": len(figures),
        "body_image_count": len(media_block_indexes),
        "table_caption_count": len(tables),
        "footnote_count": len(footnote_ids),
        "caption_cross_references_required": bool(require_caption_cross_references),
        "figure_passed": not figure_failures,
        "table_passed": not table_failures,
        "footnote_passed": not footnote_failures,
        "failures": failures,
    }
