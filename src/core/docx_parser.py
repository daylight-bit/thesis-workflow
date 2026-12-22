# -*- coding: utf-8 -*-
"""轻量级 DOCX 解析器。

目标：
- 比直接用 python-docx 全量加载更快地读取已有 Word 文档
- 同时提取正文导入所需的纯文本、标题层级、表格摘要与基础元信息
- 作为论文工作流中“导入范文 / 导入开题报告 / 导入正文参考材料”的统一入口
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
import re
import zipfile

from lxml import etree

from .optional_features import detect_optional_features

WORD_NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
}


@dataclass
class DocxHeadingInfo:
    index: int
    text: str
    level: int
    style_id: str = ""
    style_name: str = ""


@dataclass
class DocxTableInfo:
    index: int
    row_count: int
    column_count: int
    rows: List[List[str]] = field(default_factory=list)


@dataclass
class ParsedDocxDocument:
    path: Path
    title: str = ""
    creator: str = ""
    last_modified_by: str = ""
    created: str = ""
    modified: str = ""
    application: str = ""
    page_count: Optional[int] = None
    word_count_hint: Optional[int] = None
    character_count_hint: Optional[int] = None
    paragraph_count: int = 0
    nonempty_paragraph_count: int = 0
    table_count: int = 0
    heading_count: int = 0
    char_count: int = 0
    file_size_bytes: int = 0
    paragraphs: List[str] = field(default_factory=list)
    plain_text: str = ""
    import_text: str = ""
    headings: List[DocxHeadingInfo] = field(default_factory=list)
    tables: List[DocxTableInfo] = field(default_factory=list)
    page_break_count: int = 0
    section_count: int = 0
    toc_field_count: int = 0
    has_toc_field: bool = False
    static_toc_mode: bool = False
    static_toc_entry_count: int = 0
    page_number_field_count: int = 0
    page_number_start_values: List[int] = field(default_factory=list)
    footer_texts: List[str] = field(default_factory=list)
    header_texts: List[str] = field(default_factory=list)
    has_reference_page_break_before_title: bool = False

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "path": str(self.path),
            "file_size_bytes": self.file_size_bytes,
            "title": self.title,
            "creator": self.creator,
            "last_modified_by": self.last_modified_by,
            "created": self.created,
            "modified": self.modified,
            "application": self.application,
            "page_count": self.page_count,
            "word_count_hint": self.word_count_hint,
            "character_count_hint": self.character_count_hint,
            "paragraph_count": self.paragraph_count,
            "nonempty_paragraph_count": self.nonempty_paragraph_count,
            "table_count": self.table_count,
            "heading_count": self.heading_count,
            "char_count": self.char_count,
            "page_break_count": self.page_break_count,
            "section_count": self.section_count,
            "toc_field_count": self.toc_field_count,
            "has_toc_field": self.has_toc_field,
            "static_toc_mode": self.static_toc_mode,
            "static_toc_entry_count": self.static_toc_entry_count,
            "page_number_field_count": self.page_number_field_count,
            "page_number_start_values": self.page_number_start_values,
            "footer_texts": self.footer_texts,
            "header_texts": self.header_texts,
            "has_reference_page_break_before_title": self.has_reference_page_break_before_title,
            "headings": [
                {
                    "index": heading.index,
                    "text": heading.text,
                    "level": heading.level,
                    "style_id": heading.style_id,
                    "style_name": heading.style_name,
                }
                for heading in self.headings
            ],
            "tables": [
                {
                    "index": table.index,
                    "row_count": table.row_count,
                    "column_count": table.column_count,
                    "preview_rows": table.rows[:3],
                    "rows": table.rows,
                }
                for table in self.tables
            ],
        }


class FastDocxParser:
    """基于 zip+xml 的轻量 DOCX 解析器。"""

    def parse(self, docx_path: str | Path, include_tables_in_import: bool = True) -> ParsedDocxDocument:
        path = Path(docx_path).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"未找到 Word 文件: {path}")
        if path.suffix.lower() != ".docx":
            raise ValueError("仅支持 .docx 文件")

        with zipfile.ZipFile(path) as archive:
            style_map = self._load_style_map(archive)
            core_props = self._load_core_properties(archive)
            app_props = self._load_app_properties(archive)
            document_root = self._read_xml(archive, "word/document.xml")
            layout_meta = self._extract_layout_metadata(archive, document_root)

            paragraphs: List[str] = []
            import_lines: List[str] = []
            headings: List[DocxHeadingInfo] = []
            tables: List[DocxTableInfo] = []

            paragraph_index = 0
            table_index = 0
            static_toc_mode = False
            static_toc_active = False
            static_toc_entry_count = 0

            body = document_root.find("w:body", namespaces=WORD_NS)
            if body is None:
                raise ValueError(f"Word 文档缺少正文主体: {path}")

            for child in body:
                tag_name = etree.QName(child.tag).localname
                if tag_name == "p":
                    paragraph_index += 1
                    paragraph_text = self._extract_paragraph_text(child)
                    style_id = self._extract_paragraph_style_id(child)
                    style_name = style_map.get(style_id, "")
                    has_dynamic_toc = bool(layout_meta.get("has_toc_field", False))

                    if paragraph_text and not has_dynamic_toc:
                        if self._is_toc_title(paragraph_text):
                            static_toc_mode = True
                            static_toc_active = True
                            paragraphs.append(paragraph_text)
                            continue
                        if static_toc_active:
                            if self._is_toc_style(style_id, style_name) or self._is_static_toc_entry(paragraph_text):
                                static_toc_entry_count += 1
                                paragraphs.append(paragraph_text)
                                continue
                            if static_toc_entry_count > 0:
                                static_toc_active = False

                    heading_level = self._resolve_heading_level(paragraph_text, style_id, style_name)

                    if paragraph_text:
                        paragraphs.append(paragraph_text)
                        if heading_level > 0:
                            headings.append(
                                DocxHeadingInfo(
                                    index=paragraph_index,
                                    text=paragraph_text,
                                    level=heading_level,
                                    style_id=style_id,
                                    style_name=style_name,
                                )
                            )
                            import_lines.append(f"{'#' * min(heading_level, 6)} {paragraph_text}")
                        else:
                            import_lines.append(paragraph_text)
                elif tag_name == "tbl":
                    table_index += 1
                    rows = self._extract_table_rows(child)
                    if rows:
                        column_count = max(len(row) for row in rows)
                    else:
                        column_count = 0
                    table_info = DocxTableInfo(
                        index=table_index,
                        row_count=len(rows),
                        column_count=column_count,
                        rows=rows,
                    )
                    tables.append(table_info)
                    if include_tables_in_import and rows:
                        import_lines.extend(self._render_table_for_import(table_info))

        plain_text = "\n".join(item for item in paragraphs if item).strip()
        import_text = "\n".join(item for item in import_lines if item).strip()

        parsed = ParsedDocxDocument(
            path=path,
            title=core_props.get("title", ""),
            creator=core_props.get("creator", ""),
            last_modified_by=core_props.get("last_modified_by", ""),
            created=core_props.get("created", ""),
            modified=core_props.get("modified", ""),
            application=app_props.get("application", ""),
            page_count=self._safe_int(app_props.get("pages")),
            word_count_hint=self._safe_int(app_props.get("words")),
            character_count_hint=self._safe_int(app_props.get("characters")),
            paragraph_count=paragraph_index,
            nonempty_paragraph_count=len(paragraphs),
            table_count=len(tables),
            heading_count=len(headings),
            char_count=len(re.sub(r"\s+", "", plain_text)),
            file_size_bytes=path.stat().st_size,
            paragraphs=paragraphs[:],
            plain_text=plain_text,
            import_text=import_text,
            headings=headings,
            tables=tables,
            page_break_count=int(layout_meta.get("page_break_count", 0) or 0),
            section_count=int(layout_meta.get("section_count", 0) or 0),
            toc_field_count=int(layout_meta.get("toc_field_count", 0) or 0),
            has_toc_field=bool(layout_meta.get("has_toc_field", False)),
            static_toc_mode=static_toc_mode and static_toc_entry_count > 0,
            static_toc_entry_count=static_toc_entry_count,
            page_number_field_count=int(layout_meta.get("page_number_field_count", 0) or 0),
            page_number_start_values=list(layout_meta.get("page_number_start_values", []) or []),
            footer_texts=list(layout_meta.get("footer_texts", []) or []),
            header_texts=list(layout_meta.get("header_texts", []) or []),
            has_reference_page_break_before_title=bool(
                layout_meta.get("has_reference_page_break_before_title", False)
            ),
        )
        self._supplement_with_optional_parser(parsed)
        return parsed

    def _read_xml(self, archive: zipfile.ZipFile, member_name: str) -> etree._Element:
        try:
            content = archive.read(member_name)
        except KeyError as exc:
            raise FileNotFoundError(f"DOCX 内缺少文件: {member_name}") from exc
        return etree.fromstring(content)

    def _load_style_map(self, archive: zipfile.ZipFile) -> Dict[str, str]:
        try:
            root = self._read_xml(archive, "word/styles.xml")
        except FileNotFoundError:
            return {}

        style_map: Dict[str, str] = {}
        style_nodes = root.xpath("//w:style[@w:type='paragraph']", namespaces=WORD_NS)
        for node in style_nodes:
            style_id = node.get(f"{{{WORD_NS['w']}}}styleId", "") or ""
            name_node = node.find("w:name", namespaces=WORD_NS)
            style_name = ""
            if name_node is not None:
                style_name = name_node.get(f"{{{WORD_NS['w']}}}val", "") or ""
            if style_id:
                style_map[style_id] = style_name
        return style_map

    def _load_core_properties(self, archive: zipfile.ZipFile) -> Dict[str, str]:
        try:
            root = self._read_xml(archive, "docProps/core.xml")
        except FileNotFoundError:
            return {}

        return {
            "title": self._extract_text_by_xpath(root, "string(//dc:title)"),
            "creator": self._extract_text_by_xpath(root, "string(//dc:creator)"),
            "last_modified_by": self._extract_text_by_xpath(root, "string(//cp:lastModifiedBy)"),
            "created": self._extract_text_by_xpath(root, "string(//dcterms:created)"),
            "modified": self._extract_text_by_xpath(root, "string(//dcterms:modified)"),
        }

    def _load_app_properties(self, archive: zipfile.ZipFile) -> Dict[str, str]:
        try:
            root = self._read_xml(archive, "docProps/app.xml")
        except FileNotFoundError:
            return {}

        return {
            "application": self._extract_text_by_xpath(root, "string(//ep:Application)"),
            "pages": self._extract_text_by_xpath(root, "string(//ep:Pages)"),
            "words": self._extract_text_by_xpath(root, "string(//ep:Words)"),
            "characters": self._extract_text_by_xpath(root, "string(//ep:Characters)"),
        }

    def _extract_layout_metadata(
        self,
        archive: zipfile.ZipFile,
        document_root: etree._Element,
    ) -> Dict[str, Any]:
        header_members = sorted(
            name for name in archive.namelist() if re.fullmatch(r"word/header\d+\.xml", name)
        )
        footer_members = sorted(
            name for name in archive.namelist() if re.fullmatch(r"word/footer\d+\.xml", name)
        )

        header_roots = [self._read_xml(archive, name) for name in header_members]
        footer_roots = [self._read_xml(archive, name) for name in footer_members]
        all_roots = [document_root, *header_roots, *footer_roots]

        page_break_count = len(document_root.xpath("//w:br[@w:type='page']", namespaces=WORD_NS))
        page_break_count += len(document_root.xpath("//w:pageBreakBefore", namespaces=WORD_NS))

        section_nodes = document_root.xpath("//w:sectPr", namespaces=WORD_NS)
        section_count = len(section_nodes) or 1
        page_number_start_values: List[int] = []
        for section_node in section_nodes:
            page_number_node = section_node.find("w:pgNumType", namespaces=WORD_NS)
            if page_number_node is None:
                continue
            start_value = self._safe_int(page_number_node.get(f"{{{WORD_NS['w']}}}start", "") or "")
            if start_value is not None:
                page_number_start_values.append(start_value)

        toc_field_count = sum(self._count_field_occurrences(root, "TOC") for root in all_roots)
        page_number_field_count = sum(self._count_field_occurrences(root, "PAGE") for root in all_roots)

        body = document_root.find("w:body", namespaces=WORD_NS)
        has_reference_page_break_before_title = False
        if body is not None:
            has_reference_page_break_before_title = self._detect_reference_page_break_before_title(body)

        return {
            "page_break_count": page_break_count,
            "section_count": section_count,
            "toc_field_count": toc_field_count,
            "has_toc_field": toc_field_count > 0,
            "page_number_field_count": page_number_field_count,
            "page_number_start_values": page_number_start_values,
            "footer_texts": [text for text in (self._extract_text_from_root(root) for root in footer_roots) if text],
            "header_texts": [text for text in (self._extract_text_from_root(root) for root in header_roots) if text],
            "has_reference_page_break_before_title": has_reference_page_break_before_title,
        }

    def _extract_text_by_xpath(self, root: etree._Element, expression: str) -> str:
        try:
            value = root.xpath(expression, namespaces=WORD_NS)
        except Exception:
            return ""
        return str(value or "").strip()

    def _extract_paragraph_style_id(self, paragraph_node: etree._Element) -> str:
        style_node = paragraph_node.find("w:pPr/w:pStyle", namespaces=WORD_NS)
        if style_node is None:
            return ""
        return style_node.get(f"{{{WORD_NS['w']}}}val", "") or ""

    def _extract_paragraph_text(self, paragraph_node: etree._Element) -> str:
        parts: List[str] = []
        for node in paragraph_node.iter():
            tag_name = etree.QName(node.tag).localname
            if tag_name == "t":
                parts.append(node.text or "")
            elif tag_name == "tab":
                parts.append(" ")
            elif tag_name in {"br", "cr"}:
                parts.append("\n")

        text = "".join(parts).replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{2,}", "\n", text)
        return text.strip()

    def _is_toc_style(self, style_id: str, style_name: str = "") -> bool:
        style_blob = f"{style_id} {style_name}".strip().lower()
        if not style_blob:
            return False
        return style_blob.startswith("toc") or " toc" in style_blob or style_blob == "toc"

    def _is_toc_title(self, text: str) -> bool:
        normalized = re.sub(r"\s+", "", str(text or "")).strip()
        return normalized in {"目录", "目次"}

    def _is_static_toc_entry(self, text: str) -> bool:
        value = str(text or "").strip()
        if not value:
            return False
        if re.search(r"(?:\t|\.{2,}|\s{2,})\s*(?:\d+|[IVXLCDM]+)$", value, flags=re.IGNORECASE):
            return True
        if re.match(
            r"^(?:第[一二三四五六七八九十百千万0-9]+章|[一二三四五六七八九十]+、|\d+、|[（(][一二三四五六七八九十0-9]+[)）]|参考文献|绪论|引言).+\s+(?:\d+|[IVXLCDM]+)$",
            value,
            flags=re.IGNORECASE,
        ):
            return True
        compact = re.sub(r"\s+", "", value)
        return bool(
            re.match(
                r"^(?:第[一二三四五六七八九十百千万0-9]+章|[一二三四五六七八九十]+、|\d+、|[（(][一二三四五六七八九十0-9]+[)）]|参考文献|绪论|引言).+(?:\d+|[IVXLCDM]+)$",
                compact,
                flags=re.IGNORECASE,
            )
        )

    def _is_toc_like_reference_entry(self, text: str) -> bool:
        compact_text = re.sub(r"\s+", "", str(text or "")).strip()
        if not compact_text:
            return False
        if compact_text.startswith("参考文献") and re.search(r"\d+$", compact_text):
            return True

        upper_compact = compact_text.upper()
        if upper_compact.startswith("REFERENCES") and re.search(r"\d+$", upper_compact):
            return True
        if upper_compact.startswith("REFERENCE") and re.search(r"\d+$", upper_compact):
            return True
        return False

    def _extract_text_from_root(self, root: etree._Element) -> str:
        paragraphs: List[str] = []
        for paragraph_node in root.xpath(".//w:p", namespaces=WORD_NS):
            paragraph_text = self._extract_paragraph_text(paragraph_node)
            if paragraph_text:
                paragraphs.append(paragraph_text)
        return "\n".join(paragraphs).strip()

    def _count_field_occurrences(self, root: etree._Element, token: str) -> int:
        normalized_token = str(token or "").upper()
        if not normalized_token:
            return 0

        count = 0
        for instr_text in root.xpath("//w:instrText", namespaces=WORD_NS):
            text = "".join(instr_text.itertext()).upper()
            if normalized_token in text:
                count += 1
        for simple_field in root.xpath("//w:fldSimple", namespaces=WORD_NS):
            instruction = simple_field.get(f"{{{WORD_NS['w']}}}instr", "") or ""
            if normalized_token in instruction.upper():
                count += 1
        return count

    def _detect_reference_page_break_before_title(self, body: etree._Element) -> bool:
        pending_new_page = False
        for child in body:
            tag_name = etree.QName(child.tag).localname
            if tag_name == "p":
                if (
                    self._paragraph_has_page_break(child)
                    or self._paragraph_has_page_break_before_property(child)
                    or child.find("w:pPr/w:sectPr", namespaces=WORD_NS) is not None
                ):
                    pending_new_page = True

                paragraph_text = self._extract_paragraph_text(child)
                style_id = self._extract_paragraph_style_id(child)
                if (
                    self._is_reference_heading(paragraph_text)
                    and not self._is_toc_style(style_id)
                    and not self._is_toc_like_reference_entry(paragraph_text)
                ):
                    return pending_new_page
                if paragraph_text:
                    pending_new_page = False
            elif tag_name == "tbl":
                pending_new_page = False
        return False

    def _paragraph_has_page_break(self, paragraph_node: etree._Element) -> bool:
        return bool(paragraph_node.xpath(".//w:br[@w:type='page']", namespaces=WORD_NS))

    def _paragraph_has_page_break_before_property(self, paragraph_node: etree._Element) -> bool:
        return paragraph_node.find("w:pPr/w:pageBreakBefore", namespaces=WORD_NS) is not None

    def _is_reference_heading(self, text: str) -> bool:
        normalized = str(text or "").strip()
        if not normalized:
            return False
        upper_text = normalized.upper()
        if upper_text in {"REFERENCES", "REFERENCE"}:
            return True
        return "参考文献" in normalized and len(normalized) <= 20

    def _extract_table_rows(self, table_node: etree._Element) -> List[List[str]]:
        rows: List[List[str]] = []
        row_nodes = table_node.findall("w:tr", namespaces=WORD_NS)
        for row_node in row_nodes:
            current_row: List[str] = []
            for cell_node in row_node.findall("w:tc", namespaces=WORD_NS):
                cell_parts: List[str] = []
                for paragraph_node in cell_node.findall("w:p", namespaces=WORD_NS):
                    paragraph_text = self._extract_paragraph_text(paragraph_node)
                    if paragraph_text:
                        cell_parts.append(paragraph_text)
                current_row.append(" / ".join(cell_parts).strip())
            if any(cell for cell in current_row):
                rows.append(current_row)
        return rows

    def _resolve_heading_level(self, text: str, style_id: str, style_name: str) -> int:
        if self._is_toc_style(style_id, style_name):
            return 0

        normalized_style = f"{style_id} {style_name}".strip().lower()
        if normalized_style:
            if "heading" in normalized_style or "标题" in style_name:
                level = self._extract_heading_level_from_style(style_id, style_name)
                return level or 1

        if self._looks_like_heading(text):
            if re.match(r"^\d+(?:\.\d+){2,}\s+", text):
                return 3
            if re.match(r"^\d+\.\d+\s+", text):
                return 2
            if re.match(r"^(第[一二三四五六七八九十百千万0-9]+章|[一二三四五六七八九十]+、|绪论|引言|前言|结论|参考文献)", text):
                return 1
            if re.match(r"^[（(]\d+[)）]", text):
                return 4
            if re.match(r"^[（(][一二三四五六七八九十百千万零〇]+[)）]", text):
                return 2
        return 0

    def _extract_heading_level_from_style(self, style_id: str, style_name: str) -> int:
        if style_name:
            style_match = re.search(r"heading\s*(\d+)|标题\s*(\d+)", style_name, flags=re.IGNORECASE)
            if style_match:
                for group in style_match.groups():
                    if group and group.isdigit():
                        return max(1, int(group))

        merged = str(style_id or "")
        style_id_match = re.search(r"heading\s*(\d+)|标题\s*(\d+)", merged, flags=re.IGNORECASE)
        if style_id_match:
            for group in style_id_match.groups():
                if group and group.isdigit():
                    return max(1, int(group))
        match = re.search(r"^(\d+)$", merged)
        if match:
            try:
                candidate = int(match.group(1))
                if 1 <= candidate <= 9:
                    return candidate
                return 1
            except ValueError:
                return 1
        return 1

    def _looks_like_heading(self, text: str) -> bool:
        normalized = str(text or "").strip()
        if not normalized:
            return False
        if len(normalized) > 80:
            return False
        patterns = [
            r"^第[一二三四五六七八九十百千万0-9]+章",
            r"^[一二三四五六七八九十]+、",
            r"^[（(][一二三四五六七八九十0-9]+[)）]",
            r"^\d+(?:\.\d+){0,3}\s+",
            r"^(绪论|引言|前言|结论|参考文献|致谢)$",
        ]
        return any(re.match(pattern, normalized) for pattern in patterns)

    def _render_table_for_import(self, table: DocxTableInfo) -> List[str]:
        lines: List[str] = [f"[表格{table.index}]"]
        for row in table.rows:
            normalized_row = [cell.strip() if str(cell or "").strip() else "-" for cell in row]
            lines.append(" | ".join(normalized_row))
        return lines

    def _safe_int(self, value: Any) -> Optional[int]:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None

    def _supplement_with_optional_parser(self, parsed: ParsedDocxDocument) -> None:
        """
        可选使用 docx2python 补强结构读取。

        当前仅做低风险补充：
        - 更完整的表格读取
        - 更完整的页眉页脚文本
        """
        features = detect_optional_features()
        if not features.enhanced_docx_parsing_enabled:
            return

        try:
            from docx2python import docx2python
        except Exception:
            return

        try:
            with docx2python(str(parsed.path)) as result:
                headers = []
                footers = []
                for item in getattr(result, "header", []) or []:
                    flattened = " ".join(str(part or "").strip() for part in self._flatten_nested(item) if str(part or "").strip())
                    if flattened:
                        headers.append(flattened)
                for item in getattr(result, "footer", []) or []:
                    flattened = " ".join(str(part or "").strip() for part in self._flatten_nested(item) if str(part or "").strip())
                    if flattened:
                        footers.append(flattened)

                if headers:
                    parsed.header_texts = list(dict.fromkeys(parsed.header_texts + headers))
                if footers:
                    parsed.footer_texts = list(dict.fromkeys(parsed.footer_texts + footers))
        except Exception:
            return

    def _flatten_nested(self, payload: Any) -> List[str]:
        if isinstance(payload, (list, tuple)):
            results: List[str] = []
            for item in payload:
                results.extend(self._flatten_nested(item))
            return results
        return [str(payload or "")]


def quick_parse_docx(docx_path: str | Path, include_tables_in_import: bool = True) -> ParsedDocxDocument:
    """便捷入口，供项目内部和脚本直接调用。"""
    return FastDocxParser().parse(docx_path, include_tables_in_import=include_tables_in_import)
