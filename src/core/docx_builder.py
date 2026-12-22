# -*- coding: utf-8 -*-
"""
Word文档生成器
适配国家开放大学本科毕业论文格式规范
"""

from pathlib import Path
from typing import Optional, List, Any
from datetime import datetime
import copy
import re

from docx import Document
from docx.shared import Pt, Cm, Twips, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.section import WD_SECTION_START
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn, nsmap
from docx.oxml import OxmlElement

from .config import get_config
from .content_filter import ContentFilter
from .format_profiles import resolve_school_format_profile
from .guokai_template_policy import (
    GUOKAI_REFERENCE_SAMPLE_NAME as GUOKAI_REFERENCE_SAMPLE_TEMPLATE_NAME,
    build_layout_template_info,
    get_guokai_official_template_path,
    get_fixed_proposal_template_path,
    get_fixed_thesis_template_path,
    is_guokai_official_template,
    resolve_template_path,
)
from .guet_format_policy import (
    get_guet_official_format_mirror_path,
    is_guet_building_environment_profile,
)
from .output_coordinator import sanitize_filename, build_delivery_filename


class DocxBuilder:
    """
    Word文档构建器
    适配国家开放大学本科毕业论文格式
    """

    GUOKAI_REFERENCE_SAMPLE_NAME = GUOKAI_REFERENCE_SAMPLE_TEMPLATE_NAME

    def _int_to_chinese(self, n: int) -> str:
        """
        数字转中文数字（支持0-99，应对论文章节编号足够）

        Args:
            n: 阿拉伯数字

        Returns:
            中文数字字符串
        """
        if n <= 0:
            return ""

        cn_map = {0: '零', 1: '一', 2: '二', 3: '三', 4: '四',
                  5: '五', 6: '六', 7: '七', 8: '八', 9: '九'}

        if n < 10:
            return cn_map[n]
        elif n < 20:
            return f"十{cn_map[n % 10]}" if n % 10 != 0 else "十"
        elif n < 100:
            unit = n % 10
            return f"{cn_map[n // 10]}十{cn_map[unit]}" if unit != 0 else f"{cn_map[n // 10]}十"
        else:
            return str(n)  # 超过100暂不处理，直接返回数字

    def __init__(
        self,
        template_path: Optional[str] = None,
        profile: Optional[object] = None,
        clear_existing_body: bool = False,
    ):
        """
        初始化文档构建器

        Args:
            template_path: Word模板文件路径，如果为None则创建新文档
        """
        self.config = get_config()
        self.profile = resolve_school_format_profile(profile)
        template_name = Path(template_path).name.lower() if template_path else ""
        self._guokai_reference_sample_mode = template_name == self.GUOKAI_REFERENCE_SAMPLE_NAME
        self._guokai_reference_sample_prepared = False
        self.layout_template_info = {}
        self._guokai_official_section_layouts = self._load_guokai_official_section_layouts()

        if template_path and Path(template_path).exists():
            self.doc = Document(template_path)
            from copy import deepcopy
            self._template_cover_table = deepcopy(self.doc.tables[0]._tbl) if self.doc.tables else None
            if clear_existing_body:
                self._clear_document_body()
        else:
            self.doc = Document()
            self._setup_document()

        # 章节计数器
        self._heading1_count = 0
        self._heading2_count = 0
        self._heading3_count = 0
        self._heading4_count = 0
        self._caption_chapter_number = 0
        self._figure_count_in_chapter = 0
        self._table_count_in_chapter = 0

    @classmethod
    def create_thesis_builder(cls, profile: Optional[object] = None) -> "DocxBuilder":
        """按学校档案创建论文正文构建器。"""
        resolved_profile = resolve_school_format_profile(profile)
        template_path = (
            get_fixed_thesis_template_path()
            if is_guokai_official_template(getattr(resolved_profile, "thesis_template_name", ""))
            else resolve_template_path(resolved_profile.thesis_template_name)
        )
        if template_path.exists():
            builder = cls(
                template_path=str(template_path),
                profile=resolved_profile,
                clear_existing_body=bool(resolved_profile.thesis_template_clear_body),
            )
        else:
            raise FileNotFoundError(f"论文模板缺失，禁止回退空白 Word：{template_path}")

        for section in builder.doc.sections:
            builder._apply_profile_page_layout(section)
        if resolved_profile.thesis_front_matter_clear_header_footer and not builder._guokai_reference_sample_mode:
            builder.reset_all_section_headers_and_footers()
        runtime_template_path = (
            get_guokai_official_template_path()
            if is_guokai_official_template(getattr(resolved_profile, "thesis_template_name", ""))
            else template_path
        )
        official_builder_mode = (
            is_guokai_official_template(getattr(resolved_profile, "thesis_template_name", ""))
            or is_guet_building_environment_profile(resolved_profile)
        )
        builder.layout_template_info = build_layout_template_info(
            profile=resolved_profile,
            layout_template_mode="official_builder" if official_builder_mode else "builder",
            runtime_template_path=runtime_template_path,
            legacy_reference_sample_used=False,
        )
        return builder

    def _setup_document(self) -> None:
        """设置文档基本格式（国开大规范）"""
        # 页面设置 - A4纸
        section = self.doc.sections[0]
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)

        # 页边距（按规范要求：上下2.6cm，左右3cm，页眉页脚1.8cm）
        self._apply_profile_page_layout(section)

        # 设置样式
        self._setup_styles()

    def _apply_profile_page_layout(self, section) -> None:
        """按学校 profile 统一设置页面边距与页眉页脚距离。"""
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        official_layout = self._resolve_guokai_official_section_layout(section)
        if official_layout is not None:
            section.top_margin = Cm(float(official_layout["top_margin_cm"]))
            section.bottom_margin = Cm(float(official_layout["bottom_margin_cm"]))
            section.left_margin = Cm(float(official_layout["left_margin_cm"]))
            section.right_margin = Cm(float(official_layout["right_margin_cm"]))
            section.header_distance = Cm(float(official_layout["header_distance_cm"]))
            section.footer_distance = Cm(float(official_layout["footer_distance_cm"]))
            return

        section.top_margin = Cm(float(getattr(self.profile, "page_margin_top_cm", 2.6) or 2.6))
        section.bottom_margin = Cm(float(getattr(self.profile, "page_margin_bottom_cm", 2.6) or 2.6))
        section.left_margin = Cm(float(getattr(self.profile, "page_margin_left_cm", 3.0) or 3.0))
        section.right_margin = Cm(float(getattr(self.profile, "page_margin_right_cm", 3.0) or 3.0))
        section.header_distance = Cm(float(getattr(self.profile, "page_header_distance_cm", 1.8) or 1.8))
        section.footer_distance = Cm(float(getattr(self.profile, "page_footer_distance_cm", 1.8) or 1.8))

    def _load_guokai_official_section_layouts(self) -> List[dict[str, float]]:
        if not is_guokai_official_template(getattr(self.profile, "thesis_template_name", "")):
            return []
        try:
            template_doc = Document(str(get_guokai_official_template_path()))
        except Exception:
            return []

        layouts: List[dict[str, float]] = []
        for section in template_doc.sections:
            try:
                layouts.append(
                    {
                        "top_margin_cm": float(section.top_margin.cm),
                        "bottom_margin_cm": float(section.bottom_margin.cm),
                        "left_margin_cm": float(section.left_margin.cm),
                        "right_margin_cm": float(section.right_margin.cm),
                        "header_distance_cm": float(section.header_distance.cm),
                        "footer_distance_cm": float(section.footer_distance.cm),
                    }
                )
            except Exception:
                continue
        return layouts

    def _resolve_guokai_official_section_layout(self, section) -> Optional[dict[str, float]]:
        if not self._guokai_official_section_layouts:
            return None

        section_index = None
        for index, candidate in enumerate(self.doc.sections):
            if candidate._sectPr is section._sectPr:
                section_index = index
                break

        if section_index is None:
            return self._guokai_official_section_layouts[-1]
        return self._guokai_official_section_layouts[
            min(section_index, len(self._guokai_official_section_layouts) - 1)
        ]

    def _apply_line_spacing(
        self,
        paragraph,
        *,
        mode: Optional[str] = None,
        multiple: Optional[float] = None,
        exact_pt: Optional[float] = None,
    ) -> None:
        """统一处理固定值与多倍行距。"""
        normalized_mode = str(mode or "multiple").strip().lower()
        if normalized_mode == "exact":
            paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            paragraph.paragraph_format.line_spacing = Pt(float(exact_pt or 20.0))
            return
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        paragraph.paragraph_format.line_spacing = float(multiple or 1.5)

    def _split_text_into_paragraph_blocks(self, text: str) -> List[str]:
        """按空行分段，并把段内软换行合并为连续正文。"""
        blocks: List[str] = []
        for raw_block in re.split(r"\n\s*\n", str(text or "").strip()):
            normalized = re.sub(r"\s*\n\s*", " ", raw_block).strip()
            if normalized:
                blocks.append(normalized)
        return blocks

    def _clear_document_body(self) -> None:
        """清理内容时保留封面完整节属性，避免末节网格污染封面。"""
        from copy import deepcopy
        first_section = deepcopy(self.doc.sections[0]._sectPr)
        body = self.doc._element.body
        for child in list(body):
            body.remove(child)
        body.append(first_section)

    def _setup_styles(self) -> None:
        """设置文档样式（按完整格式要求）"""
        styles = self.doc.styles

        # 正文样式 - 小四号宋体(12pt)，1.5倍行距，段间距0
        normal_style = styles['Normal']
        normal_style.font.name = 'Times New Roman'
        normal_style.font.size = Pt(12)
        normal_style._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
        normal_style.paragraph_format.line_spacing = 1.5
        normal_style.paragraph_format.space_before = Pt(0)
        normal_style.paragraph_format.space_after = Pt(0)

        # 一级标题 - 小二号(18pt)黑体加粗，单倍行距，段前段后各24磅
        h1_style = styles['Heading 1']
        h1_style.font.name = 'Times New Roman'
        h1_style.font.size = Pt(18)
        h1_style.font.bold = True
        h1_style._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
        h1_style.paragraph_format.space_before = Pt(24)
        h1_style.paragraph_format.space_after = Pt(24)
        h1_style.paragraph_format.line_spacing = 1.0

        # 二级标题 - 小三号(15pt)黑体加粗，单倍行距，段前段后各18磅
        h2_style = styles['Heading 2']
        h2_style.font.name = 'Times New Roman'
        h2_style.font.size = Pt(15)
        h2_style.font.bold = True
        h2_style._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
        h2_style.paragraph_format.space_before = Pt(18)
        h2_style.paragraph_format.space_after = Pt(18)
        h2_style.paragraph_format.line_spacing = 1.0

        # 三级标题 - 完全由学校档案驱动
        h3_style = styles['Heading 3']
        h3_style.font.name = 'Times New Roman'
        h3_style.font.size = Pt(float(12.0 if self.profile.heading3_font_size_pt is None else self.profile.heading3_font_size_pt))
        h3_style.font.bold = bool(self.profile.heading3_bold)
        h3_style._element.rPr.rFonts.set(
            qn('w:eastAsia'),
            str(getattr(self.profile, "heading3_font_east_asia", "") or "黑体"),
        )
        h3_style.paragraph_format.left_indent = Cm(
            float(0.74 if self.profile.heading3_left_indent_cm is None else self.profile.heading3_left_indent_cm)
        )
        h3_style.paragraph_format.first_line_indent = Cm(
            float(0.0 if self.profile.heading3_first_line_indent_cm is None else self.profile.heading3_first_line_indent_cm)
        )
        h3_style.paragraph_format.space_before = Pt(
            float(0.0 if self.profile.heading3_space_before_pt is None else self.profile.heading3_space_before_pt)
        )
        h3_style.paragraph_format.space_after = Pt(
            float(0.0 if self.profile.heading3_space_after_pt is None else self.profile.heading3_space_after_pt)
        )
        h3_style.paragraph_format.line_spacing = float(
            1.5 if self.profile.heading3_line_spacing is None else self.profile.heading3_line_spacing
        )

        # 四级标题 - 完全由学校档案驱动
        h4_style = self._ensure_paragraph_style("Heading 4", base_style_name="Heading 3")
        if h4_style is not None:
            h4_style.font.name = 'Times New Roman'
            h4_style.font.size = Pt(float(12.0 if self.profile.heading4_font_size_pt is None else self.profile.heading4_font_size_pt))
            h4_style.font.bold = bool(self.profile.heading4_bold)
            h4_style._element.rPr.rFonts.set(
                qn('w:eastAsia'),
                str(getattr(self.profile, "heading4_font_east_asia", "") or "楷体"),
            )
            h4_style.paragraph_format.left_indent = Cm(
                float(0.0 if self.profile.heading4_left_indent_cm is None else self.profile.heading4_left_indent_cm)
            )
            h4_style.paragraph_format.first_line_indent = Cm(
                float(0.74 if self.profile.heading4_first_line_indent_cm is None else self.profile.heading4_first_line_indent_cm)
            )
            h4_style.paragraph_format.space_before = Pt(
                float(6.0 if self.profile.heading4_space_before_pt is None else self.profile.heading4_space_before_pt)
            )
            h4_style.paragraph_format.space_after = Pt(
                float(6.0 if self.profile.heading4_space_after_pt is None else self.profile.heading4_space_after_pt)
            )
            h4_style.paragraph_format.line_spacing = float(
                1.5 if self.profile.heading4_line_spacing is None else self.profile.heading4_line_spacing
            )

    def _clear_story_part(self, story_part) -> None:
        """清空页眉或页脚内容。"""
        element = story_part._element
        for child in list(element):
            element.remove(child)

    def _resolve_alignment(self, alignment: Optional[str], default=WD_ALIGN_PARAGRAPH.LEFT):
        """把 profile 中的对齐配置安全转换为 python-docx 对齐枚举。"""
        mapping = {
            "left": WD_ALIGN_PARAGRAPH.LEFT,
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "centre": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
            "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "both": WD_ALIGN_PARAGRAPH.JUSTIFY,
        }
        key = str(alignment or "").strip().lower()
        return mapping.get(key, default)

    def _format_cover_date(self, enabled: bool, format_string: Optional[str]) -> str:
        """按学校档案格式生成封面日期文本。"""
        if not enabled:
            return ""
        template = str(format_string or "%Y年%m月").strip() or "%Y年%m月"
        return datetime.now().strftime(template)

    def _add_cover_heading(
        self,
        text: str,
        font_size_pt: float,
        space_before_pt: float,
        space_after_pt: float,
        alignment: Optional[str] = None,
    ) -> None:
        """添加封面顶部标题行，供开题报告与论文封面复用。"""
        if not text:
            return

        paragraph = self.doc.add_paragraph()
        paragraph.alignment = self._resolve_alignment(
            alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        paragraph.paragraph_format.space_before = Pt(float(space_before_pt or 0))
        paragraph.paragraph_format.space_after = Pt(float(space_after_pt or 0))
        run = paragraph.add_run(text)
        self._set_run_font(run, 'Times New Roman', '黑体', float(font_size_pt or 18), bold=True)

    def _append_field_run(self, run, instruction: str) -> None:
        """向 run 中插入 Word 域代码。"""
        fld_char_begin = OxmlElement('w:fldChar')
        fld_char_begin.set(qn('w:fldCharType'), 'begin')

        instr_text = OxmlElement('w:instrText')
        instr_text.set(qn('xml:space'), 'preserve')
        instr_text.text = str(instruction or "").strip()

        fld_char_separate = OxmlElement('w:fldChar')
        fld_char_separate.set(qn('w:fldCharType'), 'separate')

        fld_char_end = OxmlElement('w:fldChar')
        fld_char_end.set(qn('w:fldCharType'), 'end')

        run._element.append(fld_char_begin)
        run._element.append(instr_text)
        run._element.append(fld_char_separate)
        run._element.append(fld_char_end)

    def _set_section_page_number_start(
        self,
        section,
        start_value: int = 1,
        page_number_format: Optional[str] = None,
    ) -> None:
        """设置分节页码起始值和页码格式。"""
        section_properties = section._sectPr
        existing_page_number = section_properties.find(qn('w:pgNumType'))
        if existing_page_number is not None:
            section_properties.remove(existing_page_number)

        page_number_type = OxmlElement('w:pgNumType')
        page_number_type.set(qn('w:start'), str(max(1, int(start_value or 1))))
        normalized_format = str(page_number_format or "").strip()
        if normalized_format:
            page_number_type.set(qn('w:fmt'), normalized_format)
        section_properties.append(page_number_type)

    def _compress_section_break_paragraph(self, paragraph) -> None:
        """压缩分节空段落，避免 Word 把它单独挤成空白页。"""
        if paragraph is None or not paragraph._p.xpath("./w:pPr/w:sectPr"):
            return
        if str(paragraph.text or "").strip():
            return
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        paragraph.paragraph_format.line_spacing = Pt(1)

    def _capture_section_page_number_state(self) -> List[dict]:
        """保存前抓取每个分节的页码起始值和格式，避免外部保存过程抹掉显式格式。"""
        states: List[dict] = []
        for section in self.doc.sections:
            page_number_node = section._sectPr.find(qn('w:pgNumType'))
            if page_number_node is None:
                states.append({"start": "", "format": ""})
                continue
            states.append(
                {
                    "start": str(page_number_node.get(qn('w:start'), "") or "").strip(),
                    "format": str(page_number_node.get(qn('w:fmt'), "") or "").strip(),
                }
            )
        return states

    def _reapply_section_page_number_state(
        self,
        docx_path: Path,
        section_states: List[dict],
    ) -> None:
        """保存后重新写回分节页码 XML，确保 decimal / upperRoman 都显式落盘。"""
        if not section_states:
            return
        saved_doc = Document(str(docx_path))
        changed = False
        for index, section in enumerate(saved_doc.sections):
            if index >= len(section_states):
                break
            state = dict(section_states[index] or {})
            start_value = str(state.get("start", "") or "").strip()
            page_number_format = str(state.get("format", "") or "").strip()
            if not start_value and not page_number_format:
                continue
            self._set_section_page_number_start(
                section,
                start_value=int(start_value or 1),
                page_number_format=page_number_format or None,
            )
            changed = True
        if changed:
            saved_doc.save(str(docx_path))

    def reset_all_section_headers_and_footers(self) -> None:
        """清空当前文档所有分节的页眉页脚，避免模板残留影响生成结果。"""
        for section in self.doc.sections:
            section.header.is_linked_to_previous = False
            section.footer.is_linked_to_previous = False
            self._clear_story_part(section.header)
            self._clear_story_part(section.footer)

    def _resolve_section_start_type(self, value: Optional[str]):
        mapping = {
            "new_page": WD_SECTION_START.NEW_PAGE,
            "odd_page": WD_SECTION_START.ODD_PAGE,
            "even_page": WD_SECTION_START.EVEN_PAGE,
            "continuous": WD_SECTION_START.CONTINUOUS,
        }
        return mapping.get(str(value or "new_page").strip().lower(), WD_SECTION_START.NEW_PAGE)

    def _set_header_image(self, section, image_path: str = "", width_cm: Optional[float] = None) -> None:
        resolved_path = str(image_path or "").strip()
        if not resolved_path:
            return
        image_file = Path(resolved_path)
        if not image_file.exists():
            raise FileNotFoundError(f"页眉图片不存在: {image_file}")
        self._clear_story_part(section.header)
        paragraph = section.header.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run()
        run.add_picture(
            str(image_file),
            width=Cm(float(width_cm or getattr(self.profile, "header_image_width_cm", 16.0) or 16.0)),
        )

    def start_section(
        self,
        *,
        section_start: str = "new_page",
        page_number_start: int = 1,
        enable_page_number: bool = True,
        page_number_alignment: Optional[str] = None,
        page_number_format: Optional[str] = None,
        header_image: str = "",
    ):
        """通用分节助手，支持起始方式、页眉图片和页码控制。"""
        if self._guokai_reference_sample_mode:
            return self.doc.sections[-1]

        section = self.doc.add_section(self._resolve_section_start_type(section_start))
        if self.doc.paragraphs:
            self._compress_section_break_paragraph(self.doc.paragraphs[-1])
        self._apply_profile_page_layout(section)
        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False
        self._clear_story_part(section.header)
        self._clear_story_part(section.footer)

        if header_image:
            self._set_header_image(
                section,
                image_path=header_image,
                width_cm=float(getattr(self.profile, "header_image_width_cm", 16.0) or 16.0),
            )

        # 前置页即使隐藏了可见页码，也必须把页码格式写入分节 XML。
        # 否则终稿验收会误判目录/摘要分节缺少罗马页码格式。
        if page_number_start is not None or bool(str(page_number_format or "").strip()):
            self._set_section_page_number_start(
                section,
                start_value=page_number_start,
                page_number_format=page_number_format,
            )

        if enable_page_number:
            footer_paragraph = section.footer.add_paragraph()
            footer_paragraph.alignment = self._resolve_alignment(
                page_number_alignment or self.profile.body_page_number_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            footer_run = footer_paragraph.add_run()
            self._set_run_font(footer_run, 'Times New Roman', '宋体', 10.5)
            self._append_field_run(footer_run, "PAGE")

        return section

    def start_body_section(
        self,
        page_number_start: int = 1,
        enable_page_number: bool = True,
        page_number_alignment: Optional[str] = None,
        page_number_format: Optional[str] = None,
    ):
        """从当前光标位置开始正文分节，并按需要启用页码。"""
        return self.start_section(
            section_start=str(getattr(self.profile, "thesis_body_section_start", "new_page") or "new_page"),
            page_number_start=page_number_start,
            enable_page_number=enable_page_number,
            page_number_alignment=page_number_alignment,
            page_number_format=page_number_format,
            header_image=str(getattr(self.profile, "body_header_image", "") or ""),
        )
        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False
        self._clear_story_part(section.header)
        self._clear_story_part(section.footer)

        if enable_page_number:
            footer_paragraph = section.footer.add_paragraph()
            footer_paragraph.alignment = self._resolve_alignment(
                page_number_alignment or self.profile.body_page_number_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            footer_run = footer_paragraph.add_run()
            self._set_run_font(footer_run, 'Times New Roman', '宋体', 10.5)
            self._append_field_run(footer_run, "PAGE")
            self._set_section_page_number_start(
                section,
                start_value=page_number_start,
                page_number_format=page_number_format,
            )

        return section

    def _set_run_font(self, run, font_name: str, east_asia_font: str, size_pt: float, bold: bool = False):
        """设置run的字体 - 完整设置所有字体属性确保中文字体正确显示"""
        run.font.size = Pt(size_pt)
        run.font.bold = bold
        r = run._element
        rPr = r.get_or_add_rPr()
        rFonts = rPr.get_or_add_rFonts()
        # 必须设置全部四个字体属性，否则Word会使用回退字体
        rFonts.set(qn('w:ascii'), font_name)
        rFonts.set(qn('w:hAnsi'), font_name)
        rFonts.set(qn('w:eastAsia'), east_asia_font)
        rFonts.set(qn('w:cs'), east_asia_font)

    def _get_media_value(self, item: Any, key: str, default=None):
        """兼容字典和对象两种图表/表格数据结构。"""
        if isinstance(item, dict):
            return item.get(key, default)
        return getattr(item, key, default)

    def _apply_paragraph_style(self, paragraph, style_name: str) -> None:
        """尽量给段落应用 Word 标题样式，确保目录域可识别。"""
        try:
            paragraph.style = self.doc.styles[style_name]
        except Exception:
            ensured_style = self._ensure_paragraph_style(
                style_name,
                base_style_name="Heading 3" if style_name == "Heading 4" else None,
            )
            if ensured_style is None:
                return
            paragraph.style = ensured_style

    def _ensure_paragraph_style(self, style_name: str, base_style_name: Optional[str] = None):
        try:
            return self.doc.styles[style_name]
        except Exception:
            pass

        try:
            style = self.doc.styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
        except Exception:
            try:
                return self.doc.styles[style_name]
            except Exception:
                return None

        for candidate in [base_style_name, "Normal"]:
            if not candidate:
                continue
            try:
                style.base_style = self.doc.styles[candidate]
                break
            except Exception:
                continue
        return style

    def _resolve_toc_depth(self) -> int:
        """从学校档案中解析目录深度。"""
        policy = getattr(self.profile, "toc_depth_policy", 3)
        if isinstance(policy, dict):
            depth = int(policy.get("max_level", 3) or 3)
        else:
            depth = int(policy or 3)
        return max(1, min(9, depth))

    def _order_cover_items(self, items: List[tuple[str, tuple[str, str]]]) -> List[tuple[str, str]]:
        """按学校档案约定的封面字段顺序输出。"""
        order = [str(item or "").strip() for item in (getattr(self.profile, "cover_field_order", ()) or ()) if str(item or "").strip()]
        item_map = {key: value for key, value in items if value and str(value[1] or "").strip()}
        ordered_keys = [key for key in order if key in item_map]
        ordered_keys.extend([key for key in item_map.keys() if key not in ordered_keys])
        return [item_map[key] for key in ordered_keys]

    def _format_heading1_title(self, title: str) -> str:
        style_name = str(getattr(self.profile, "heading1_numbering_style", "") or "cn_dunhao").strip().lower()
        if style_name in {"none", "plain"}:
            return title
        if style_name in {"arabic_space", "arabic"}:
            return f"{self._heading1_count} {title}"
        if style_name in {"arabic_double_space", "arabic_two_spaces"}:
            return f"{self._heading1_count}  {title}"
        if style_name in {"arabic_dot", "arabic_period"}:
            return f"{self._heading1_count}. {title}"
        number = self._int_to_chinese(self._heading1_count)
        return f"{number}、{title}"

    def _format_heading2_title(self, title: str) -> str:
        style_name = str(getattr(self.profile, "heading2_numbering_style", "") or "cn_paren").strip().lower()
        if style_name in {"none", "plain"}:
            return title
        if style_name in {"chapter_decimal", "decimal"}:
            chapter_index = max(1, self._heading1_count or 1)
            return f"{chapter_index}.{self._heading2_count} {title}"
        if style_name in {"chapter_decimal_tight", "decimal_tight"}:
            chapter_index = max(1, self._heading1_count or 1)
            return f"{chapter_index}.{self._heading2_count}{title}"
        chinese_number = self._int_to_chinese(self._heading2_count)
        return f"（{chinese_number}）{title}"

    def _format_heading3_title(self, title: str) -> str:
        """按学校档案格式化三级标题编号。"""
        style_name = str(getattr(self.profile, "heading3_numbering_style", "") or "arabic_dunhao").strip().lower()
        if style_name in {"none", "plain"}:
            return title
        if style_name in {"chapter_decimal", "decimal"}:
            chapter_index = max(1, self._heading1_count or 1)
            section_index = max(1, self._heading2_count or 1)
            return f"{chapter_index}.{section_index}.{self._heading3_count} {title}"
        if style_name in {"chapter_decimal_tight", "decimal_tight"}:
            chapter_index = max(1, self._heading1_count or 1)
            section_index = max(1, self._heading2_count or 1)
            return f"{chapter_index}.{section_index}.{self._heading3_count}{title}"
        if style_name in {"arabic_dot", "arabic_period"}:
            return f"{self._heading3_count}.{title}"
        return f"{self._heading3_count}、{title}"

    def _format_heading4_title(self, title: str) -> str:
        """按学校档案格式化四级标题编号。"""
        style_name = str(getattr(self.profile, "heading4_numbering_style", "") or "cn_paren_arabic").strip().lower()
        if style_name in {"none", "plain"}:
            return title
        if style_name in {"ascii_paren_arabic", "paren_ascii"}:
            return f"({self._heading4_count}){title}"
        if style_name in {"arabic_dot", "arabic_period"}:
            return f"{self._heading4_count}.{title}"
        return f"（{self._heading4_count}）{title}"

    def _clear_cell_content(self, cell) -> None:
        """清空单元格内容，保留单元格结构。"""
        cell.text = ""
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.0

    def _set_cell_bottom_border(self, cell, enabled: bool = True) -> None:
        """为封面信息值单元格增加底边框，模拟范文下划线样式。"""
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        tcBorders = tcPr.first_child_found_in("w:tcBorders")
        if tcBorders is None:
            tcBorders = OxmlElement("w:tcBorders")
            tcPr.append(tcBorders)

        bottom = tcBorders.find(qn("w:bottom"))
        if bottom is None:
            bottom = OxmlElement("w:bottom")
            tcBorders.append(bottom)

        if enabled:
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:space"), "0")
            bottom.set(qn("w:color"), "000000")
        else:
            bottom.set(qn("w:val"), "none")
            bottom.set(qn("w:sz"), "0")
            bottom.set(qn("w:space"), "0")
            bottom.set(qn("w:color"), "auto")

    def _set_cell_text(
        self,
        cell,
        text: str,
        *,
        font_name: str = "Times New Roman",
        east_asia_font: str = "宋体",
        font_size_pt: float = 12.0,
        bold: bool = False,
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        underline: bool = False,
        line_spacing: float = 1.0,
    ) -> None:
        """设置表格单元格文本与样式。"""
        self._clear_cell_content(cell)
        paragraph = cell.paragraphs[0]
        paragraph.alignment = alignment
        paragraph.paragraph_format.line_spacing = line_spacing
        run = paragraph.add_run(text)
        self._set_run_font(run, font_name, east_asia_font, font_size_pt, bold=bold)
        run.underline = underline

    def _replace_cell_text_keep_format(self, cell, text: str) -> None:
        """替换官方封面单元格文本，保留单元格宽度、边框和段落格式。"""
        paragraphs = list(cell.paragraphs)
        if not paragraphs:
            cell.text = ""
            paragraphs = list(cell.paragraphs)
        first = paragraphs[0]
        for extra in paragraphs[1:]:
            extra._element.getparent().remove(extra._element)
        for child in list(first._element):
            if child.tag == qn("w:pPr"):
                continue
            first._element.remove(child)
        if not str(text or "").strip():
            return
        run = first.add_run(str(text).strip())
        self._set_run_font(run, "Times New Roman", "宋体", 16.0)

    def _replace_paragraph_text_keep_format(self, paragraph, text: str) -> None:
        """替换官方封面日期段文本，保留段落版式。"""
        self._clear_paragraph_content_keep_format(paragraph)
        if not str(text or "").strip():
            return
        run = paragraph.add_run(str(text).strip())
        self._set_run_font(run, "Times New Roman", "宋体", 16.0)

    def _append_guet_official_cover_skeleton(self) -> bool:
        """从桂电建环官方镜像复制封面骨架，不复制说明段和摘要示例。"""
        mirror_path = get_guet_official_format_mirror_path(profile=self.profile)
        if not mirror_path.exists():
            return False
        try:
            template_doc = Document(str(mirror_path))
        except Exception:
            return False
        source_children = list(template_doc._element.body)
        if len(source_children) < 15:
            return False

        target_body = self.doc._element.body
        sect_pr = target_body.find(qn("w:sectPr"))
        insert_at = target_body.index(sect_pr) if sect_pr is not None else len(target_body)
        for node in source_children[:15]:
            target_body.insert(insert_at, copy.deepcopy(node))
            insert_at += 1
        return True

    def _fit_guet_cover_on_first_page(self) -> None:
        """压缩复制来的桂电封面空段，避免通用模板样式把封面挤成两页。"""
        for index, paragraph in enumerate(self.doc.paragraphs[:13]):
            text = str(paragraph.text or "").strip()
            if text:
                continue
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            paragraph.paragraph_format.line_spacing = Pt(4 if index in {0, 1, 2, 3} else 8)
        for table in self.doc.tables[:2]:
            for row in table.rows:
                row.height = None
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        paragraph.paragraph_format.space_before = Pt(0)
                        paragraph.paragraph_format.space_after = Pt(0)
                        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                        paragraph.paragraph_format.line_spacing = Pt(20)

    def _add_guet_building_environment_cover(
        self,
        *,
        title: str,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        advisor: Optional[str] = None,
        advisor_title: Optional[str] = None,
        college: Optional[str] = None,
    ) -> None:
        """按桂电建环 2024 官方样式复制封面骨架并替换字段。"""
        if not self._append_guet_official_cover_skeleton():
            raise FileNotFoundError("桂电建环官方封面镜像不可用，无法复制官方封面骨架。")
        if len(self.doc.tables) < 2:
            raise ValueError("桂电建环官方封面骨架缺少题目表格或学生信息表格。")

        title_table = self.doc.tables[0]
        info_table = self.doc.tables[1]
        self._replace_cell_text_keep_format(title_table.rows[0].cells[1], str(title or "").strip())

        values = [
            student_id or "",
            student_name or "",
            college or self.profile.thesis_college_default or "",
            major or "",
            advisor or "",
            advisor_title or "",
        ]
        for row_index, value in enumerate(values):
            if row_index >= len(info_table.rows):
                break
            self._replace_cell_text_keep_format(info_table.rows[row_index].cells[2], str(value or "").strip())

        cover_date_text = self._format_cover_date(
            enabled=bool(self.profile.thesis_cover_date_enabled),
            format_string=self.profile.thesis_cover_date_format,
        )
        date_paragraph = None
        for paragraph in reversed(self.doc.paragraphs):
            if "年" in paragraph.text and "月" in paragraph.text and "日" in paragraph.text:
                date_paragraph = paragraph
                break
        if date_paragraph is not None and cover_date_text:
            self._replace_paragraph_text_keep_format(date_paragraph, cover_date_text)
        self._fit_guet_cover_on_first_page()

    def _set_table_no_borders(self, table) -> None:
        """移除表格边框，仅保留需要的值下划线边框。"""
        tbl_pr = table._tbl.tblPr
        borders = tbl_pr.first_child_found_in("w:tblBorders")
        if borders is None:
            borders = OxmlElement("w:tblBorders")
            tbl_pr.append(borders)

        for border_name in ("top", "left", "bottom", "right", "insideH", "insideV"):
            border = borders.find(qn(f"w:{border_name}"))
            if border is None:
                border = OxmlElement(f"w:{border_name}")
                borders.append(border)
            border.set(qn("w:val"), "none")
            border.set(qn("w:sz"), "0")
            border.set(qn("w:space"), "0")
            border.set(qn("w:color"), "auto")

    def _append_cover_info_paragraph(
        self,
        cell,
        segments: list[tuple[str, str]],
        font_size_pt: float = 12.0,
    ) -> None:
        """在封面信息区域追加一行“标签 + 下划线值”文本。"""
        if not segments:
            return

        paragraph = cell.paragraphs[0]
        if paragraph.text or paragraph.runs:
            paragraph = cell.add_paragraph()

        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.space_before = Pt(2)
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.paragraph_format.line_spacing = 1.0

        for index, (label, value) in enumerate(segments):
            label_run = paragraph.add_run(f"{str(label or '').strip()} ")
            self._set_run_font(label_run, 'Times New Roman', '宋体', font_size_pt)

            value_text = str(value or "").strip() or " "
            value_run = paragraph.add_run(value_text)
            self._set_run_font(value_run, 'Times New Roman', '宋体', font_size_pt)
            value_run.underline = True

            if index < len(segments) - 1:
                spacer_run = paragraph.add_run("    ")
                self._set_run_font(spacer_run, 'Times New Roman', '宋体', font_size_pt)

    def _build_toc_sdt_element(self):
        """构建一个只保留 TOC 域、不携带旧结果文本的目录内容控件。"""
        sdt = OxmlElement('w:sdt')
        sdt_pr = OxmlElement('w:sdtPr')
        doc_part_obj = OxmlElement('w:docPartObj')
        doc_part_gallery = OxmlElement('w:docPartGallery')
        doc_part_gallery.set(qn('w:val'), 'Table of Contents')
        doc_part_unique = OxmlElement('w:docPartUnique')
        doc_part_unique.set(qn('w:val'), 'true')
        doc_part_obj.append(doc_part_gallery)
        doc_part_obj.append(doc_part_unique)
        sdt_pr.append(doc_part_obj)
        sdt.append(sdt_pr)

        sdt_content = OxmlElement('w:sdtContent')
        paragraph = OxmlElement('w:p')
        run = OxmlElement('w:r')

        fld_char_begin = OxmlElement('w:fldChar')
        fld_char_begin.set(qn('w:fldCharType'), 'begin')
        fld_char_begin.set(qn('w:dirty'), 'true')
        instr_text = OxmlElement('w:instrText')
        instr_text.set(qn('xml:space'), 'preserve')
        instr_text.text = f'TOC \\o "1-{self._resolve_toc_depth()}" \\h \\z \\u'
        fld_char_separate = OxmlElement('w:fldChar')
        fld_char_separate.set(qn('w:fldCharType'), 'separate')
        fld_char_end = OxmlElement('w:fldChar')
        fld_char_end.set(qn('w:fldCharType'), 'end')

        run.append(fld_char_begin)
        run.append(instr_text)
        run.append(fld_char_separate)
        run.append(fld_char_end)
        paragraph.append(run)
        sdt_content.append(paragraph)
        sdt.append(sdt_content)
        return sdt

    def _replace_existing_toc_sdt(self) -> bool:
        """将模板中可能残留旧书签结果的目录控件替换为干净的 TOC 域。"""
        body = self.doc._element.body
        for child in list(body):
            if child.tag != qn('w:sdt'):
                continue
            has_toc_field = bool(child.xpath(".//w:instrText[contains(., 'TOC')]", namespaces=child.nsmap))
            if not has_toc_field:
                continue
            replacement = self._build_toc_sdt_element()
            body.insert(body.index(child), replacement)
            body.remove(child)
            return True
        return False

    def _append_toc_sdt(self) -> None:
        """插入更接近范文结构的 TOC 内容控件。"""
        body = self.doc._element.body
        sdt = self._build_toc_sdt_element()
        sect_pr = body.find(qn('w:sectPr'))
        if sect_pr is not None:
            body.insert(body.index(sect_pr), sdt)
        else:
            body.append(sdt)

    def _clear_paragraph_content_keep_format(self, paragraph: Paragraph) -> None:
        """清空段落内容，但保留原有段落样式和格式。"""
        paragraph_element = paragraph._element
        for child in list(paragraph_element):
            if child.tag == qn("w:pPr"):
                continue
            paragraph_element.remove(child)

    def _replace_paragraph_with_text(
        self,
        paragraph: Paragraph,
        text: str,
        *,
        east_asia_font: str = "宋体",
        font_size_pt: float = 12.0,
        bold: bool = False,
    ) -> None:
        """替换段落内容为一段文本，同时保留现有段落属性。"""
        self._clear_paragraph_content_keep_format(paragraph)
        if not str(text or "").strip():
            return
        run = paragraph.add_run(str(text).strip())
        self._set_run_font(run, "Times New Roman", east_asia_font, font_size_pt, bold=bold)

    def _prepare_guokai_reference_front_matter(self) -> None:
        """裁剪国开论文范文模板，保留封面、目录、摘要区和正文分节。"""
        if not self._guokai_reference_sample_mode or self._guokai_reference_sample_prepared:
            return

        body = self.doc._element.body
        children = list(body)
        if len(children) < 14:
            return

        for child in children[12:-1]:
            body.remove(child)

        # 范文模板自带的目录控件里可能残留旧的目录结果文本，直接保留会出现
        # “错误!未定义书签。” 之类的旧书签残留。这里统一替换成干净的 TOC 域。
        self._replace_existing_toc_sdt()
        self._normalize_guokai_reference_front_titles()
        self._guokai_reference_sample_prepared = True

    def _normalize_guokai_reference_front_titles(self) -> None:
        """按学校档案重写国开范文模板中的目录和摘要标题。"""
        paragraphs = self.doc.paragraphs
        if len(paragraphs) > 1:
            toc_paragraph = paragraphs[1]
            toc_title = str(self.profile.toc_title or "目录")
            toc_title = " ".join(toc_title) if self.profile.toc_title_spaced else toc_title
            self._replace_paragraph_with_text(
                toc_paragraph,
                toc_title,
                east_asia_font="黑体",
                font_size_pt=float(self.profile.toc_title_font_size_pt or 18),
                bold=bool(self.profile.toc_title_bold),
            )
            toc_paragraph.alignment = self._resolve_alignment(
                self.profile.toc_title_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            toc_paragraph.paragraph_format.space_before = Pt(float(self.profile.toc_title_space_before_pt or 0))
            toc_paragraph.paragraph_format.space_after = Pt(float(self.profile.toc_title_space_after_pt or 0))
            toc_paragraph.paragraph_format.line_spacing = float(self.profile.toc_title_line_spacing or 1.0)

        if len(paragraphs) > 5:
            abstract_title_paragraph = paragraphs[5]
            abstract_title = str(self.profile.abstract_title or "摘要")
            abstract_title = " ".join(abstract_title) if self.profile.abstract_title_spaced else abstract_title
            self._replace_paragraph_with_text(
                abstract_title_paragraph,
                abstract_title,
                east_asia_font="黑体",
                font_size_pt=float(self.profile.abstract_title_font_size_pt or 18),
                bold=True,
            )
            abstract_title_paragraph.alignment = self._resolve_alignment(
                self.profile.abstract_title_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            abstract_title_paragraph.paragraph_format.space_before = Pt(
                float(self.profile.abstract_title_space_before_pt or 0)
            )
            abstract_title_paragraph.paragraph_format.space_after = Pt(
                float(self.profile.abstract_title_space_after_pt or 0)
            )
            abstract_title_paragraph.paragraph_format.line_spacing = 1.0

    def _fill_guokai_reference_cover(
        self,
        title: str,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        advisor: Optional[str] = None,
        college: Optional[str] = None,
        branch_school: Optional[str] = None,
        learning_center: Optional[str] = None,
        education_level: Optional[str] = None,
        degree_type: Optional[str] = None,
    ) -> bool:
        """按范文封面字段顺序替换国开论文封面信息。"""
        if not self.doc.tables:
            return False

        table = self.doc.tables[0]
        text_nodes = list(table._tbl.xpath(".//w:t"))
        if len(text_nodes) < 26:
            return False

        def _cover_value(value: Optional[str], fallback: str = "") -> str:
            normalized = str(value or "").strip()
            if normalized:
                return normalized
            # 保留空位，避免复杂封面表格中的文本节点因空值被压缩后影响结构。
            return fallback or "\u3000"

        branch_value = _cover_value(
            college or self.profile.thesis_college_default,
            fallback="广西开放大学",
        )
        school_value = _cover_value(branch_school or college, fallback="\u3000")
        learning_center_value = _cover_value(learning_center, fallback="\u3000")
        education_value = (
            str(education_level or "").strip()
            or str(degree_type or "").strip()
            or "本科"
        )

        replacements = {
            4: _cover_value(title),
            10: _cover_value(student_name),
            12: _cover_value(education_value, fallback="本科"),
            14: _cover_value(student_id),
            16: branch_value,
            18: _cover_value(major),
            21: school_value,
            23: _cover_value(advisor),
            25: learning_center_value,
        }

        for index, value in replacements.items():
            text_nodes[index].text = value
            if index == 4:
                run_node = text_nodes[index].getparent()
                run_properties = run_node.find(qn("w:rPr"))
                if run_properties is None:
                    run_properties = OxmlElement("w:rPr")
                    run_node.insert(0, run_properties)
                for tag_name in ("w:rFonts", "w:sz", "w:szCs", "w:b"):
                    existing = run_properties.find(qn(tag_name))
                    if existing is not None:
                        run_properties.remove(existing)
                fonts = OxmlElement("w:rFonts")
                fonts.set(qn("w:ascii"), "Times New Roman")
                fonts.set(qn("w:hAnsi"), "Times New Roman")
                fonts.set(qn("w:eastAsia"), "宋体")
                size = OxmlElement("w:sz")
                size.set(qn("w:val"), "24")
                size_cs = OxmlElement("w:szCs")
                size_cs.set(qn("w:val"), "24")
                run_properties.extend([fonts, size, size_cs])
        return True

    def _fill_guokai_reference_abstract(
        self,
        abstract_cn: str,
        keywords_cn: List[str],
    ) -> bool:
        """复用范文中的摘要区，替换摘要和关键词内容。"""
        paragraphs = self.doc.paragraphs
        if len(paragraphs) < 9:
            return False

        clean_abstract = str(abstract_cn or "").strip()
        clean_abstract = re.sub(
            r'^(?:摘\s*要|摘要|Abstract|内容摘要|论文摘要|【摘要】|【论文内容摘要】)\s*[:：]?\s*\n?',
            '',
            clean_abstract,
            flags=re.IGNORECASE,
        ).strip()
        clean_abstract = re.sub(r'^#+\s*(?:摘\s*要|摘要)\s*\n?', '', clean_abstract).strip()
        clean_abstract = re.sub(r'\s*\n+\s*', ' ', clean_abstract).strip()

        self._replace_paragraph_with_text(
            paragraphs[5],
            (
                " ".join(str(self.profile.abstract_title or "摘要"))
                if self.profile.abstract_title_spaced
                else str(self.profile.abstract_title or "摘要")
            ),
            east_asia_font="黑体",
            font_size_pt=float(self.profile.abstract_title_font_size_pt or 18),
            bold=True,
        )
        self._replace_paragraph_with_text(
            paragraphs[6],
            clean_abstract,
            east_asia_font="宋体",
            font_size_pt=float(self.profile.abstract_body_font_size_pt or 14),
            bold=False,
        )
        self._replace_paragraph_with_text(paragraphs[7], "", east_asia_font="宋体", font_size_pt=12)

        keywords_paragraph = paragraphs[8]
        self._clear_paragraph_content_keep_format(keywords_paragraph)
        label_run = keywords_paragraph.add_run(str(self.profile.keywords_label or "关键词："))
        self._set_run_font(
            label_run,
            "Times New Roman",
            "黑体",
            float(self.profile.keywords_label_font_size_pt or 14),
            bold=False,
        )
        value_run = keywords_paragraph.add_run("；".join(keywords_cn or []))
        self._set_run_font(
            value_run,
            "Times New Roman",
            "宋体",
            float(self.profile.keywords_value_font_size_pt or 14),
            bold=False,
        )
        return True

    def _add_guokai_thesis_cover_table(
        self,
        title: str,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        advisor: Optional[str] = None,
        college: Optional[str] = None,
        branch_school: Optional[str] = None,
        learning_center: Optional[str] = None,
        education_level: Optional[str] = None,
        degree_type: Optional[str] = None,
    ) -> None:
        """按国开范文思路生成封面主表格。"""
        from docx.enum.table import WD_TABLE_ALIGNMENT

        table = self.doc.add_table(rows=5, cols=7)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        self._set_table_no_borders(table)

        column_widths = [0.7, 1.3, 2.3, 1.5, 1.7, 1.4, 3.4]
        for row in table.rows:
            for idx, width in enumerate(column_widths):
                row.cells[idx].width = Cm(width)

        cover_heading_cell = table.cell(0, 0).merge(table.cell(0, 6))
        self._set_cell_text(
            cover_heading_cell,
            f"{self.profile.school_name}\n\n本科毕业\n论文",
            east_asia_font="黑体",
            font_size_pt=18,
            bold=True,
        )
        cover_heading_cell.paragraphs[0].paragraph_format.line_spacing = 1.1

        spacer_cell = table.cell(1, 0).merge(table.cell(1, 6))
        self._clear_cell_content(spacer_cell)

        title_blank_cell = table.cell(2, 0).merge(table.cell(2, 1))
        title_label_cell = table.cell(2, 2)
        title_value_cell = table.cell(2, 3).merge(table.cell(2, 5))
        title_tail_cell = table.cell(2, 6)
        self._clear_cell_content(title_blank_cell)
        self._set_cell_text(title_label_cell, "题目", east_asia_font="宋体", font_size_pt=12)
        self._set_cell_text(
            title_value_cell,
            str(title or "").strip(),
            east_asia_font="宋体",
            font_size_pt=12,
            alignment=WD_ALIGN_PARAGRAPH.LEFT,
            underline=False,
            line_spacing=1.2,
        )
        self._set_cell_bottom_border(title_value_cell, enabled=True)
        self._clear_cell_content(title_tail_cell)

        education_value = (
            str(education_level or "").strip()
            or str(degree_type or "").strip()
            or "本科"
        )
        self._clear_cell_content(table.cell(3, 0))
        name_label_cell = table.cell(3, 1)
        name_value_cell = table.cell(3, 2)
        level_label_cell = table.cell(3, 3)
        level_value_cell = table.cell(3, 4)
        id_label_cell = table.cell(3, 5)
        id_value_cell = table.cell(3, 6)
        self._set_cell_text(name_label_cell, "姓名", east_asia_font="宋体", font_size_pt=12)
        self._set_cell_text(
            name_value_cell,
            str(student_name or "").strip(),
            east_asia_font="宋体",
            font_size_pt=12,
            alignment=WD_ALIGN_PARAGRAPH.LEFT,
        )
        self._set_cell_bottom_border(name_value_cell, enabled=True)
        self._set_cell_text(level_label_cell, "教育层次", east_asia_font="宋体", font_size_pt=12)
        self._set_cell_text(
            level_value_cell,
            education_value,
            east_asia_font="宋体",
            font_size_pt=12,
            alignment=WD_ALIGN_PARAGRAPH.LEFT,
        )
        self._set_cell_bottom_border(level_value_cell, enabled=True)
        self._set_cell_text(id_label_cell, "学号", east_asia_font="宋体", font_size_pt=12)
        self._set_cell_text(
            id_value_cell,
            str(student_id or "").strip(),
            east_asia_font="宋体",
            font_size_pt=12,
            alignment=WD_ALIGN_PARAGRAPH.LEFT,
        )
        self._set_cell_bottom_border(id_value_cell, enabled=True)

        info_cell = table.cell(4, 1).merge(table.cell(4, 6))
        self._clear_cell_content(table.cell(4, 0))
        self._clear_cell_content(info_cell)

        branch_value = str(branch_school or college or "").strip()
        school_value = str(college or self.profile.thesis_college_default or "").strip()
        learning_center_value = str(learning_center or "").strip()

        info_lines: list[list[tuple[str, str]]] = [
            [
                ("分部", branch_value or "广西开放大学"),
                ("专业", str(major or "").strip()),
            ],
            [("学院（分校）", school_value)],
            [("指导教师", str(advisor or "").strip())],
            [("学习中心", learning_center_value)],
        ]

        for line_segments in info_lines:
            self._append_cover_info_paragraph(
                info_cell,
                line_segments,
                font_size_pt=float(self.profile.thesis_cover_field_font_size_pt or 12.0),
            )

    def _add_cover_page(
        self,
        title: str,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        advisor: Optional[str] = None
    ) -> None:
        """
        添加封面页（开题报告/论文封面）

        Args:
            title: 论文题目
            student_name: 学生姓名
            student_id: 学号
            major: 专业
            advisor: 指导老师
        """
        self._add_cover_heading(
            text=self.profile.school_name,
            font_size_pt=self.profile.proposal_cover_school_font_size_pt,
            space_before_pt=self.profile.proposal_cover_school_space_before_pt,
            space_after_pt=self.profile.proposal_cover_school_space_after_pt,
        )
        self._add_cover_heading(
            text=self.profile.proposal_document_title,
            font_size_pt=self.profile.proposal_cover_document_font_size_pt,
            space_before_pt=self.profile.proposal_cover_document_space_before_pt,
            space_after_pt=self.profile.proposal_cover_document_space_after_pt,
        )
        self._add_cover_heading(
            text=title,
            font_size_pt=self.profile.proposal_cover_title_font_size_pt,
            space_before_pt=self.profile.proposal_cover_title_space_before_pt,
            space_after_pt=self.profile.proposal_cover_title_space_after_pt,
        )

        # 学生信息区域 - 样式由学校档案控制
        cover_labels = self.profile.proposal_cover_labels
        field_font_size = float(
            14.0 if self.profile.proposal_cover_field_font_size_pt is None else self.profile.proposal_cover_field_font_size_pt
        )
        field_alignment = self._resolve_alignment(
            self.profile.proposal_cover_field_alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        field_space_before = Pt(
            float(6.0 if self.profile.proposal_cover_field_space_before_pt is None else self.profile.proposal_cover_field_space_before_pt)
        )
        field_space_after = Pt(
            float(6.0 if self.profile.proposal_cover_field_space_after_pt is None else self.profile.proposal_cover_field_space_after_pt)
        )
        info_items = self._order_cover_items(
            [
                ("major", (cover_labels.get("major", "专    业"), major or "")),
                ("student_name", (cover_labels.get("student_name", "姓    名"), student_name or "")),
                ("student_id", (cover_labels.get("student_id", "学    号"), student_id or "")),
                ("advisor", (cover_labels.get("advisor", "指导老师"), advisor or "")),
            ]
        )

        for label, value in info_items:
            p = self.doc.add_paragraph()
            p.alignment = field_alignment
            p.paragraph_format.space_before = field_space_before
            p.paragraph_format.space_after = field_space_after
            # 标签
            run = p.add_run(f"{label}：")
            self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)
            # 值（加下划线效果）
            run = p.add_run(f"  {value}  ")
            self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)

        cover_date_text = self._format_cover_date(
            enabled=bool(self.profile.proposal_cover_date_enabled),
            format_string=self.profile.proposal_cover_date_format,
        )
        if cover_date_text:
            p = self.doc.add_paragraph()
            p.alignment = self._resolve_alignment(
                self.profile.proposal_cover_date_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            p.paragraph_format.space_before = Pt(
                float(48.0 if self.profile.proposal_cover_date_space_before_pt is None else self.profile.proposal_cover_date_space_before_pt)
            )
            run = p.add_run(cover_date_text)
            self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)

    def add_thesis_cover_page(
        self,
        title: str,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        advisor: Optional[str] = None,
        advisor_title: Optional[str] = None,
        college: Optional[str] = None,
        branch_school: Optional[str] = None,
        learning_center: Optional[str] = None,
        education_level: Optional[str] = None,
        degree_type: Optional[str] = None,
    ) -> None:
        """
        添加论文正文封面页（使用隐形表格布局，对齐模板格式）

        Args:
            title: 论文题目
            student_name: 学生姓名
            student_id: 学号
            major: 专业
            advisor: 指导老师
            college: 学院/分部
        """
        if self._guokai_reference_sample_mode:
            self._prepare_guokai_reference_front_matter()
            if self._fill_guokai_reference_cover(
                title=title,
                student_name=student_name,
                student_id=student_id,
                major=major,
                advisor=advisor,
                college=college,
                branch_school=branch_school,
                learning_center=learning_center,
                education_level=education_level,
                degree_type=degree_type,
            ):
                return

        if is_guokai_official_template(getattr(self.profile, "thesis_template_name", "")):
            from .template_cover_fill import fill_cover_table
            template_table = getattr(self, "_template_cover_table", None)
            if template_table is None:
                raise ValueError("官方模板封面缺失，禁止临时拼装封面。")
            cover = fill_cover_table(template_table, {
                "题目": title, "姓名": student_name, "学号": student_id,
                "专业": major, "指导教师": advisor,
                "学院（分校）": college, "分部": branch_school,
                "学习中心": learning_center, "教育层次": education_level or degree_type or "本科",
                "职称": advisor_title or "",
            })
            self.doc._element.body.insert_element_before(cover, "w:sectPr")
            return

        if is_guet_building_environment_profile(self.profile):
            self._add_guet_building_environment_cover(
                title=title,
                student_name=student_name,
                student_id=student_id,
                major=major,
                advisor=advisor,
                advisor_title=advisor_title,
                college=college,
            )
            return

        if str(getattr(self.profile, "thesis_cover_layout", "table") or "table").strip().lower() == "stacked_centered":
            from docx.enum.table import WD_TABLE_ALIGNMENT

            if bool(getattr(self.profile, "thesis_cover_show_school_name", True)):
                self._add_cover_heading(
                    text=self.profile.school_name,
                    font_size_pt=self.profile.thesis_cover_school_font_size_pt,
                    space_before_pt=self.profile.thesis_cover_school_space_before_pt,
                    space_after_pt=self.profile.thesis_cover_school_space_after_pt,
                )

            self._add_cover_heading(
                text=self.profile.thesis_document_title,
                font_size_pt=self.profile.thesis_cover_document_font_size_pt,
                space_before_pt=self.profile.thesis_cover_document_space_before_pt,
                space_after_pt=self.profile.thesis_cover_document_space_after_pt,
            )

            title_label = str(getattr(self.profile, "thesis_cover_title_label", "") or "").strip()
            self._add_cover_heading(
                text=f"{title_label}{title}" if title_label else title,
                font_size_pt=self.profile.thesis_cover_title_font_size_pt,
                space_before_pt=self.profile.thesis_cover_title_space_before_pt,
                space_after_pt=self.profile.thesis_cover_title_space_after_pt,
                alignment="left",
            )

            cover_labels = self.profile.thesis_cover_labels
            field_font_size = float(
                14.0 if self.profile.thesis_cover_field_font_size_pt is None else self.profile.thesis_cover_field_font_size_pt
            )
            info_items = self._order_cover_items(
                [
                    ("student_id", (cover_labels.get("student_id", "学号"), student_id or "")),
                    ("student_name", (cover_labels.get("student_name", "姓名"), student_name or "")),
                    ("college", (cover_labels.get("college", "学院"), college or self.profile.thesis_college_default or "")),
                    ("major", (cover_labels.get("major", "专业"), major or "")),
                    ("advisor", (cover_labels.get("advisor", "指导教师"), advisor or "")),
                    ("advisor_title", (cover_labels.get("advisor_title", "指导教师职称"), advisor_title or "")),
                ]
            )
            table = self.doc.add_table(rows=len(info_items), cols=2)
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for index, (label, value) in enumerate(info_items):
                label_cell = table.rows[index].cells[0]
                value_cell = table.rows[index].cells[1]
                self._clear_cell_content(label_cell)
                self._clear_cell_content(value_cell)
                self._set_cell_text(
                    label_cell,
                    f"{label}：",
                    east_asia_font="宋体",
                    font_size_pt=field_font_size,
                    alignment=WD_ALIGN_PARAGRAPH.RIGHT,
                )
                self._set_cell_text(
                    value_cell,
                    str(value or "").strip(),
                    east_asia_font="宋体",
                    font_size_pt=field_font_size,
                    alignment=WD_ALIGN_PARAGRAPH.LEFT,
                )
                self._set_cell_bottom_border(value_cell, enabled=True)

            cover_date_text = self._format_cover_date(
                enabled=bool(self.profile.thesis_cover_date_enabled),
                format_string=self.profile.thesis_cover_date_format,
            )
            if cover_date_text:
                p = self.doc.add_paragraph()
                p.alignment = self._resolve_alignment(
                    self.profile.thesis_cover_date_alignment,
                    default=WD_ALIGN_PARAGRAPH.CENTER,
                )
                p.paragraph_format.space_before = Pt(
                    float(48.0 if self.profile.thesis_cover_date_space_before_pt is None else self.profile.thesis_cover_date_space_before_pt)
                )
                run = p.add_run(cover_date_text)
                self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)
            return

        from docx.oxml.ns import qn as oxml_qn
        from docx.enum.table import WD_TABLE_ALIGNMENT

        self._add_cover_heading(
            text=self.profile.school_name,
            font_size_pt=self.profile.thesis_cover_school_font_size_pt,
            space_before_pt=self.profile.thesis_cover_school_space_before_pt,
            space_after_pt=self.profile.thesis_cover_school_space_after_pt,
        )
        self._add_cover_heading(
            text=self.profile.thesis_document_title,
            font_size_pt=self.profile.thesis_cover_document_font_size_pt,
            space_before_pt=self.profile.thesis_cover_document_space_before_pt,
            space_after_pt=self.profile.thesis_cover_document_space_after_pt,
        )
        self._add_cover_heading(
            text=title,
            font_size_pt=self.profile.thesis_cover_title_font_size_pt,
            space_before_pt=self.profile.thesis_cover_title_space_before_pt,
            space_after_pt=self.profile.thesis_cover_title_space_after_pt,
        )

        # ===== 学生信息区域：使用隐形表格实现对齐 =====
        cover_labels = self.profile.thesis_cover_labels
        field_font_size = float(
            14.0 if self.profile.thesis_cover_field_font_size_pt is None else self.profile.thesis_cover_field_font_size_pt
        )
        label_width_cm = float(3.5 if self.profile.thesis_cover_label_width_cm is None else self.profile.thesis_cover_label_width_cm)
        value_width_cm = float(6.0 if self.profile.thesis_cover_value_width_cm is None else self.profile.thesis_cover_value_width_cm)
        label_alignment = self._resolve_alignment(
            self.profile.thesis_cover_label_alignment,
            default=WD_ALIGN_PARAGRAPH.RIGHT,
        )
        value_alignment = self._resolve_alignment(
            self.profile.thesis_cover_value_alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        field_space_before = Pt(
            float(4.0 if self.profile.thesis_cover_field_space_before_pt is None else self.profile.thesis_cover_field_space_before_pt)
        )
        field_space_after = Pt(
            float(4.0 if self.profile.thesis_cover_field_space_after_pt is None else self.profile.thesis_cover_field_space_after_pt)
        )
        college_value = college if college is not None else self.profile.thesis_college_default
        info_items = self._order_cover_items(
            [
                ("college", (cover_labels.get("college", "分    部"), college_value or "")),
                ("major", (cover_labels.get("major", "专    业"), major or "")),
                ("student_name", (cover_labels.get("student_name", "姓    名"), student_name or "")),
                ("student_id", (cover_labels.get("student_id", "学    号"), student_id or "")),
                ("advisor", (cover_labels.get("advisor", "指导教师"), advisor or "")),
            ]
        )

        if info_items:
            # 创建隐形表格：N行 x 2列（标签列 + 值列）
            table = self.doc.add_table(rows=len(info_items), cols=2)
            table.alignment = WD_TABLE_ALIGNMENT.CENTER

            # 设置列宽
            for row_cells in table.rows:
                row_cells.cells[0].width = Cm(label_width_cm)
                row_cells.cells[1].width = Cm(value_width_cm)

            # 移除所有边框（隐形表格）
            tbl = table._tbl
            tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement('w:tblPr')
            borders = OxmlElement('w:tblBorders')
            for border_name in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
                border = OxmlElement(f'w:{border_name}')
                border.set(oxml_qn('w:val'), 'none')
                border.set(oxml_qn('w:sz'), '0')
                border.set(oxml_qn('w:space'), '0')
                border.set(oxml_qn('w:color'), 'auto')
                borders.append(border)
            tblPr.append(borders)

            # 填充表格内容
            for i, (label, value) in enumerate(info_items):
                # 标签单元格（右对齐）
                label_cell = table.rows[i].cells[0]
                label_p = label_cell.paragraphs[0]
                label_p.alignment = label_alignment
                label_p.paragraph_format.space_before = field_space_before
                label_p.paragraph_format.space_after = field_space_after
                run = label_p.add_run(f"{label}：")
                self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)

                # 值单元格（左对齐，带下划线）
                value_cell = table.rows[i].cells[1]
                value_p = value_cell.paragraphs[0]
                value_p.alignment = value_alignment
                value_p.paragraph_format.space_before = field_space_before
                value_p.paragraph_format.space_after = field_space_after
                run = value_p.add_run(f" {value} ")
                self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)
                run.underline = True

                # 值单元格底部边框（模拟下划线对齐效果）
                tc = value_cell._tc
                tcPr = tc.get_or_add_tcPr()
                tcBorders = OxmlElement('w:tcBorders')
                bottom = OxmlElement('w:bottom')
                bottom.set(oxml_qn('w:val'), 'single')
                bottom.set(oxml_qn('w:sz'), '4')
                bottom.set(oxml_qn('w:space'), '0')
                bottom.set(oxml_qn('w:color'), '000000')
                tcBorders.append(bottom)
                tcPr.append(tcBorders)

        cover_date_text = self._format_cover_date(
            enabled=bool(self.profile.thesis_cover_date_enabled),
            format_string=self.profile.thesis_cover_date_format,
        )
        if cover_date_text:
            p = self.doc.add_paragraph()
            p.alignment = self._resolve_alignment(
                self.profile.thesis_cover_date_alignment,
                default=WD_ALIGN_PARAGRAPH.CENTER,
            )
            p.paragraph_format.space_before = Pt(
                float(48.0 if self.profile.thesis_cover_date_space_before_pt is None else self.profile.thesis_cover_date_space_before_pt)
            )
            run = p.add_run(cover_date_text)
            self._set_run_font(run, 'Times New Roman', '宋体', field_font_size)

    def _configure_toc_styles(self) -> None:
        """配置 TOC 1/2/3 样式，确保目录更新后继承学校要求的行距。"""
        for style_name in ("TOC 1", "TOC 2", "TOC 3", "toc 1", "toc 2", "toc 3"):
            try:
                style = self.doc.styles[style_name]
            except Exception:
                continue
            style.font.name = 'Times New Roman'
            style.font.size = Pt(12)
            # 国开目录条目统一使用黑体小四，且不加粗；二级条目也固定为同一字体，避免模板残留宋体。
            style._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
            style.font.bold = False
            style.font.bold = False
            style.paragraph_format.space_before = Pt(0)
            style.paragraph_format.space_after = Pt(0)
            self._apply_line_spacing(
                style,
                mode=str(getattr(self.profile, "toc_entry_line_spacing_mode", "multiple") or "multiple"),
                multiple=float(getattr(self.profile, "body_line_spacing", 1.5) or 1.5),
                exact_pt=float(getattr(self.profile, "toc_entry_line_spacing_exact_pt", 20.0) or 20.0),
            )

    def add_toc(
        self,
        title: Optional[str] = None,
        page_break_after: Optional[bool] = None,
    ) -> None:
        """
        添加目录（Word自动目录）

        Args:
            title: 目录标题
            page_break_after: 是否在目录后追加分页符；未传时走学校档案配置
        """
        if self._guokai_reference_sample_mode:
            return

        self._configure_toc_styles()

        # 目录标题样式按学校档案控制
        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 1")
        p.alignment = self._resolve_alignment(
            self.profile.toc_title_alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        p.paragraph_format.line_spacing = float(
            1.0 if self.profile.toc_title_line_spacing is None else self.profile.toc_title_line_spacing
        )
        p.paragraph_format.space_before = Pt(
            float(24.0 if self.profile.toc_title_space_before_pt is None else self.profile.toc_title_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(24.0 if self.profile.toc_title_space_after_pt is None else self.profile.toc_title_space_after_pt)
        )
        resolved_title = title or self.profile.toc_title
        spaced_title = " ".join(resolved_title) if self.profile.toc_title_spaced else resolved_title
        run = p.add_run(spaced_title)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(18.0 if self.profile.toc_title_font_size_pt is None else self.profile.toc_title_font_size_pt),
            bold=bool(self.profile.toc_title_bold),
        )

        # 插入目录内容控件，结构更接近范文中的 TOC 容器
        self._append_toc_sdt()

        if self.profile.toc_update_hint_enabled:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run('（请在Word中右键点击目录，选择"更新域"以生成目录）')
            self._set_run_font(run, 'Times New Roman', '宋体', 10.5)

        resolved_page_break_after = (
            self.profile.toc_page_break_after
            if page_break_after is None
            else bool(page_break_after)
        )
        if resolved_page_break_after:
            self.doc.add_page_break()

    def add_abstract(
        self,
        abstract_cn: str,
        keywords_cn: List[str],
        abstract_en: str = "",
        keywords_en: List[str] = None,
        page_break_between_languages: bool = True,
        page_break_after: bool = True,
    ) -> None:
        """
        添加摘要

        Args:
            abstract_cn: 中文摘要
            keywords_cn: 中文关键词列表
            abstract_en: 英文摘要（可选）
            keywords_en: 英文关键词列表（可选）
        """
        if self._guokai_reference_sample_mode:
            self._prepare_guokai_reference_front_matter()
            if self._fill_guokai_reference_abstract(abstract_cn, keywords_cn):
                return

        # 摘要标题样式由学校档案控制
        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 1")
        p.alignment = self._resolve_alignment(
            self.profile.abstract_title_alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(float(self.profile.abstract_title_space_before_pt or 0))
        p.paragraph_format.space_after = Pt(float(self.profile.abstract_title_space_after_pt or 0))
        resolved_abstract_title = str(self.profile.abstract_title or "摘要")
        display_abstract_title = (
            " ".join(resolved_abstract_title)
            if self.profile.abstract_title_spaced
            else resolved_abstract_title
        )
        run = p.add_run(display_abstract_title)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(self.profile.abstract_title_font_size_pt or 18),
            bold=True,
        )

        # 摘要内容 - 四号宋体(14pt)，1.5倍行距，支持多段落
        # 先清洗摘要内容开头可能存在的标题（AI 可能自带"摘要"/"摘 要"等标题）
        import re
        clean_abstract = abstract_cn.strip()
        # 移除开头的"摘要"/"摘 要"/"Abstract"等标题行
        clean_abstract = re.sub(r'^(?:摘\s*要|摘要|Abstract|内容摘要|论文摘要|【摘要】|【论文内容摘要】)\s*[:：]?\s*\n?', '', clean_abstract, flags=re.IGNORECASE).strip()
        # 移除开头的 Markdown 标题标记
        clean_abstract = re.sub(r'^#+\s*(?:摘\s*要|摘要)\s*\n?', '', clean_abstract).strip()

        abstract_body_font_size = float(
            14.0 if self.profile.abstract_body_font_size_pt is None else self.profile.abstract_body_font_size_pt
        )
        abstract_body_indent = Cm(
            float(0.74 if self.profile.abstract_body_first_line_indent_cm is None else self.profile.abstract_body_first_line_indent_cm)
        )
        abstract_body_line_spacing = float(
            1.5 if self.profile.abstract_body_line_spacing is None else self.profile.abstract_body_line_spacing
        )
        abstract_body_space_before = Pt(
            float(0 if self.profile.abstract_body_space_before_pt is None else self.profile.abstract_body_space_before_pt)
        )
        abstract_body_space_after = Pt(
            float(0 if self.profile.abstract_body_space_after_pt is None else self.profile.abstract_body_space_after_pt)
        )

        # 按空行识别段落，避免软换行被误拆成多个独立段落
        paragraphs = self._split_text_into_paragraph_blocks(clean_abstract)
        for para_text in paragraphs:
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = abstract_body_indent
            self._apply_line_spacing(
                p,
                mode=str(getattr(self.profile, "abstract_body_line_spacing_mode", "multiple") or "multiple"),
                multiple=abstract_body_line_spacing,
                exact_pt=float(getattr(self.profile, "abstract_body_line_spacing_exact_pt", 20.0) or 20.0),
            )
            p.paragraph_format.space_before = abstract_body_space_before
            p.paragraph_format.space_after = abstract_body_space_after
            run = p.add_run(para_text)
            self._set_run_font(run, 'Times New Roman', '宋体', abstract_body_font_size)

        # 空一行
        self.doc.add_paragraph()

        keywords_label_font_size = float(
            14.0 if self.profile.keywords_label_font_size_pt is None else self.profile.keywords_label_font_size_pt
        )
        keywords_value_font_size = float(
            14.0 if self.profile.keywords_value_font_size_pt is None else self.profile.keywords_value_font_size_pt
        )
        keywords_indent = Cm(
            float(0.74 if self.profile.keywords_first_line_indent_cm is None else self.profile.keywords_first_line_indent_cm)
        )
        keywords_line_spacing = float(
            1.5 if self.profile.keywords_line_spacing is None else self.profile.keywords_line_spacing
        )
        keywords_space_before = Pt(
            float(0 if self.profile.keywords_space_before_pt is None else self.profile.keywords_space_before_pt)
        )
        keywords_space_after = Pt(
            float(0 if self.profile.keywords_space_after_pt is None else self.profile.keywords_space_after_pt)
        )

        # 关键词 - 标签与内容样式由学校档案控制
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = keywords_indent
        self._apply_line_spacing(
            p,
            mode=str(getattr(self.profile, "keywords_line_spacing_mode", "multiple") or "multiple"),
            multiple=keywords_line_spacing,
            exact_pt=float(getattr(self.profile, "keywords_line_spacing_exact_pt", 20.0) or 20.0),
        )
        p.paragraph_format.space_before = keywords_space_before
        p.paragraph_format.space_after = keywords_space_after
        run = p.add_run(str(self.profile.keywords_label or "关键词："))
        self._set_run_font(run, 'Times New Roman', '黑体', keywords_label_font_size, bold=False)
        run = p.add_run("；".join(keywords_cn))
        self._set_run_font(run, 'Times New Roman', '宋体', keywords_value_font_size)

        if abstract_en and page_break_between_languages:
            self.doc.add_page_break()

        # 英文摘要（如果有）
        if abstract_en:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(str(getattr(self.profile, "abstract_en_title", "Abstract") or "Abstract"))
            self._set_run_font(
                run,
                'Times New Roman',
                'Times New Roman',
                float(getattr(self.profile, "abstract_en_title_font_size_pt", 18.0) or 18.0),
                bold=bool(getattr(self.profile, "abstract_en_title_bold", True)),
            )

            self.doc.add_paragraph()

            abstract_en_body_font_size = float(
                getattr(self.profile, "abstract_en_body_font_size_pt", abstract_body_font_size) or abstract_body_font_size
            )
            abstract_en_indent = Cm(
                float(getattr(self.profile, "abstract_en_body_first_line_indent_cm", 0.0) or 0.0)
            )
            english_paragraphs = self._split_text_into_paragraph_blocks(abstract_en)
            if not english_paragraphs:
                english_paragraphs = [str(abstract_en or "").strip()]

            for paragraph_text in english_paragraphs:
                p = self.doc.add_paragraph()
                p.paragraph_format.first_line_indent = abstract_en_indent
                self._apply_line_spacing(
                    p,
                    mode=str(getattr(self.profile, "abstract_en_body_line_spacing_mode", "multiple") or "multiple"),
                    multiple=float(getattr(self.profile, "abstract_en_body_line_spacing", abstract_body_line_spacing) or abstract_body_line_spacing),
                    exact_pt=float(getattr(self.profile, "abstract_en_body_line_spacing_exact_pt", 20.0) or 20.0),
                )
                p.paragraph_format.space_before = abstract_body_space_before
                p.paragraph_format.space_after = abstract_body_space_after
                run = p.add_run(paragraph_text)
                self._set_run_font(run, 'Times New Roman', 'Times New Roman', abstract_en_body_font_size)

            self.doc.add_paragraph()

            if keywords_en:
                p = self.doc.add_paragraph()
                p.paragraph_format.first_line_indent = keywords_indent
                self._apply_line_spacing(
                    p,
                    mode=str(getattr(self.profile, "keywords_en_line_spacing_mode", getattr(self.profile, "keywords_line_spacing_mode", "multiple")) or "multiple"),
                    multiple=float(getattr(self.profile, "keywords_en_line_spacing", keywords_line_spacing) or keywords_line_spacing),
                    exact_pt=float(getattr(self.profile, "keywords_en_line_spacing_exact_pt", 20.0) or 20.0),
                )
                p.paragraph_format.space_before = keywords_space_before
                p.paragraph_format.space_after = keywords_space_after
                run = p.add_run(str(getattr(self.profile, "keywords_en_label", "Keywords: ") or "Keywords: "))
                self._set_run_font(run, 'Times New Roman', 'Times New Roman', keywords_label_font_size, bold=True)
                run = p.add_run("; ".join(keywords_en))
                self._set_run_font(run, 'Times New Roman', 'Times New Roman', keywords_value_font_size)

            if page_break_after:
                self.doc.add_page_break()
        elif page_break_after:
            self.doc.add_page_break()

    def _clean_title(self, title: str) -> str:
        """
        清洗标题，移除 LLM 可能生成的自带编号
        例如：
        "一、研究背景" -> "研究背景"
        "（一）研究背景" -> "研究背景"
        "（1）研究背景" -> "研究背景"
        "1.1 研究背景" -> "研究背景"
        "# 研究背景" -> "研究背景"
        """
        if not title:
            return ""

        # 移除 Markdown 标记
        title = re.sub(r'^[#*]+\s*', '', title)

        # 移除中文数字编号 (一、 或 (一) 或 （一）)
        title = re.sub(r'^[(（]?[一二三四五六七八九十]+[)）]?、?\s*', '', title)

        # 移除阿拉伯数字括号编号 (（1） 或 (1))
        title = re.sub(r'^[（(]\d+[)）]\s*', '', title)

        # 移除数字编号 (1. 或 1、 或 1.1)
        title = re.sub(r'^[\d.]+[、.]?\s*', '', title)

        return title.strip()

    def add_heading1(self, title: str, auto_number: bool = True) -> None:
        """
        添加一级标题（一、二、三、格式）- 小二号(18pt)黑体加粗
        规范：左对齐(v16.1微调)，无缩进，段前段后24磅
        """
        # 清洗标题
        title = self._clean_title(title)

        if auto_number:
            self._heading1_count += 1
            self._heading2_count = 0
            self._heading3_count = 0
            self._heading4_count = 0
            self._caption_chapter_number = self._heading1_count
            self._figure_count_in_chapter = 0
            self._table_count_in_chapter = 0
            full_title = self._format_heading1_title(title)
        else:
            full_title = title

        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 1")
        if self.profile.heading1_page_break_before:
            pPr = p._element.get_or_add_pPr()
            page_break = OxmlElement('w:pageBreakBefore')
            pPr.append(page_break)

        p.alignment = self._resolve_alignment(
            self.profile.heading1_alignment,
            default=WD_ALIGN_PARAGRAPH.LEFT,
        )
        p.paragraph_format.first_line_indent = Cm(
            float(0.0 if self.profile.heading1_first_line_indent_cm is None else self.profile.heading1_first_line_indent_cm)
        )
        p.paragraph_format.space_before = Pt(
            float(24.0 if self.profile.heading1_space_before_pt is None else self.profile.heading1_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(24.0 if self.profile.heading1_space_after_pt is None else self.profile.heading1_space_after_pt)
        )
        p.paragraph_format.line_spacing = float(
            1.0 if self.profile.heading1_line_spacing is None else self.profile.heading1_line_spacing
        )

        run = p.add_run(full_title)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(18.0 if self.profile.heading1_font_size_pt is None else self.profile.heading1_font_size_pt),
            bold=bool(self.profile.heading1_bold),
        )

    def add_heading2(self, title: str, auto_number: bool = True) -> None:
        """
        添加二级标题（（一）（二）（三）格式）- 小三号(15pt)黑体加粗
        规范：左对齐，无首行缩进，段前段后18磅
        """
        # 清洗标题
        title = self._clean_title(title)

        if auto_number:
            self._heading2_count += 1
            self._heading3_count = 0
            self._heading4_count = 0
            full_title = self._format_heading2_title(title)
        else:
            full_title = title

        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 2")
        p.alignment = self._resolve_alignment(
            self.profile.heading2_alignment,
            default=WD_ALIGN_PARAGRAPH.LEFT,
        )
        p.paragraph_format.first_line_indent = Cm(
            float(0.0 if self.profile.heading2_first_line_indent_cm is None else self.profile.heading2_first_line_indent_cm)
        )
        p.paragraph_format.space_before = Pt(
            float(18.0 if self.profile.heading2_space_before_pt is None else self.profile.heading2_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(18.0 if self.profile.heading2_space_after_pt is None else self.profile.heading2_space_after_pt)
        )
        p.paragraph_format.line_spacing = float(
            1.0 if self.profile.heading2_line_spacing is None else self.profile.heading2_line_spacing
        )

        run = p.add_run(full_title)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(15.0 if self.profile.heading2_font_size_pt is None else self.profile.heading2_font_size_pt),
            bold=bool(self.profile.heading2_bold),
        )

    def add_heading3(self, title: str, auto_number: bool = True) -> None:
        """
        添加三级标题（1、2、3、格式）- 小四号(12pt)黑体加粗
        规范：整段左缩进2字符(0.74cm)，1.5倍行距，不额外增加段前段后空白
        """
        # 清洗标题
        title = self._clean_title(title)

        if auto_number:
            self._heading3_count += 1
            self._heading4_count = 0
            full_title = self._format_heading3_title(title)
        else:
            full_title = title

        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 3")
        p.alignment = self._resolve_alignment(
            getattr(self.profile, "heading3_alignment", "left"),
            default=WD_ALIGN_PARAGRAPH.LEFT,
        )
        p.paragraph_format.left_indent = Cm(
            float(0.74 if self.profile.heading3_left_indent_cm is None else self.profile.heading3_left_indent_cm)
        )
        p.paragraph_format.first_line_indent = Cm(
            float(0.0 if self.profile.heading3_first_line_indent_cm is None else self.profile.heading3_first_line_indent_cm)
        )
        p.paragraph_format.space_before = Pt(
            float(0.0 if self.profile.heading3_space_before_pt is None else self.profile.heading3_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(0.0 if self.profile.heading3_space_after_pt is None else self.profile.heading3_space_after_pt)
        )
        p.paragraph_format.line_spacing = float(
            1.5 if self.profile.heading3_line_spacing is None else self.profile.heading3_line_spacing
        )

        run = p.add_run(full_title)
        self._set_run_font(
            run,
            'Times New Roman',
            str(getattr(self.profile, "heading3_font_east_asia", "") or "黑体"),
            float(12.0 if self.profile.heading3_font_size_pt is None else self.profile.heading3_font_size_pt),
            bold=bool(self.profile.heading3_bold),
        )

    def add_heading4(self, title: str, auto_number: bool = True) -> None:
        """
        添加四级标题（（1）（2）格式）- 小四号(12pt)楷体加粗
        规范：左对齐，首行缩进2字符(0.74cm)，行间距1.5倍
        """
        # 清洗标题
        title = self._clean_title(title)

        if auto_number:
            self._heading4_count += 1
            full_title = self._format_heading4_title(title)
        else:
            full_title = title

        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 4")
        p.alignment = self._resolve_alignment(
            getattr(self.profile, "heading4_alignment", "left"),
            default=WD_ALIGN_PARAGRAPH.LEFT,
        )
        p.paragraph_format.left_indent = Cm(
            float(0.0 if self.profile.heading4_left_indent_cm is None else self.profile.heading4_left_indent_cm)
        )
        p.paragraph_format.first_line_indent = Cm(
            float(0.74 if self.profile.heading4_first_line_indent_cm is None else self.profile.heading4_first_line_indent_cm)
        )
        p.paragraph_format.space_before = Pt(
            float(6.0 if self.profile.heading4_space_before_pt is None else self.profile.heading4_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(6.0 if self.profile.heading4_space_after_pt is None else self.profile.heading4_space_after_pt)
        )
        p.paragraph_format.line_spacing = float(
            1.5 if self.profile.heading4_line_spacing is None else self.profile.heading4_line_spacing
        )

        run = p.add_run(full_title)
        self._set_run_font(
            run,
            'Times New Roman',
            str(getattr(self.profile, "heading4_font_east_asia", "") or "楷体"),
            float(12.0 if self.profile.heading4_font_size_pt is None else self.profile.heading4_font_size_pt),
            bold=bool(self.profile.heading4_bold),
        )

    def add_paragraph(self, text: str, first_line_indent: bool = True) -> None:
        """
        添加正文段落，支持引用上标格式

        Args:
            text: 段落文本（其中 [数字] 将自动转为上标）
            first_line_indent: 是否首行缩进
        """
        p = self.doc.add_paragraph()
        if first_line_indent:
            p.paragraph_format.first_line_indent = Cm(
                float(
                    0.74
                    if self.profile.body_first_line_indent_cm is None
                    else self.profile.body_first_line_indent_cm
                )
            )
        self._apply_line_spacing(
            p,
            mode=str(getattr(self.profile, "body_line_spacing_mode", "multiple") or "multiple"),
            multiple=float(1.5 if self.profile.body_line_spacing is None else self.profile.body_line_spacing),
            exact_pt=float(getattr(self.profile, "body_line_spacing_exact_pt", 20.0) or 20.0),
        )
        p.paragraph_format.space_before = Pt(
            float(0.0 if self.profile.body_space_before_pt is None else self.profile.body_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(0.0 if self.profile.body_space_after_pt is None else self.profile.body_space_after_pt)
        )

        # 使用正则表达式分割文本，提取 [数字] 引用标记
        # 支持单个引用 [1] 和连续引用 [1][2] 以及范围引用 [1-3]
        pattern = r'(\[\d+(?:-\d+)?\](?:\[\d+(?:-\d+)?\])*)'
        parts = re.split(pattern, text)

        for part in parts:
            if not part:
                continue
            # 检查是否是引用标记（可能是连续的如 [1][2][3]）
            if re.match(r'^\[\d+(?:-\d+)?\](?:\[\d+(?:-\d+)?\])*$', part):
                # 引用标记，设置为上标
                run = p.add_run(part)
                self._set_run_font(run, 'Times New Roman', '宋体', 12)
                run.font.superscript = True
            else:
                # 普通文本
                run = p.add_run(part)
                self._set_run_font(run, 'Times New Roman', '宋体', 12)

    def _compact_text(self, text: str) -> str:
        return re.sub(r"\s+", "", str(text or "")).strip()

    def _looks_like_body_heading(self, text: str) -> bool:
        normalized = self._compact_text(text)
        if not normalized or len(normalized) > 80:
            return False
        patterns = [
            r"^第[一二三四五六七八九十百千万零〇0-9]+章",
            r"^[一二三四五六七八九十]+、",
            r"^（[一二三四五六七八九十0-9]+）",
            r"^\([一二三四五六七八九十0-9]+\)",
            r"^\d+(?:\.\d+){0,3}[、.]",
            r"^(绪论|引言|前言|结论|结语|参考文献|附录|致谢)$",
        ]
        return any(re.match(pattern, normalized) for pattern in patterns)

    def _is_reference_heading_text(self, text: str) -> bool:
        normalized = self._compact_text(text).upper()
        return normalized in {"参考文献", "REFERENCES", "REFERENCE"}

    def _should_normalize_body_paragraph(self, paragraph, body_started: bool) -> bool:
        text = str(paragraph.text or "").strip()
        compact_text = self._compact_text(text)
        if not compact_text:
            return False
        if self._is_reference_heading_text(compact_text):
            return False
        if not body_started:
            return False
        if self._looks_like_body_heading(compact_text):
            return False
        if re.match(r"^\[\d+\]", compact_text):
            return False
        if compact_text.startswith(("关键词", "关键字", "摘要", "目录", "注：", "说明：", "•", "-", "·")):
            return False
        if len(compact_text) < 12:
            return False
        return True

    def _normalize_body_paragraph_layout_before_save(self) -> None:
        """保存前兜底修正文正文字段落样式，避免模板或导入链覆盖首行缩进。"""
        target_indent_cm = float(
            0.74 if self.profile.body_first_line_indent_cm is None else self.profile.body_first_line_indent_cm
        )
        target_space_before = Pt(
            float(0.0 if self.profile.body_space_before_pt is None else self.profile.body_space_before_pt)
        )
        target_space_after = Pt(
            float(0.0 if self.profile.body_space_after_pt is None else self.profile.body_space_after_pt)
        )

        body_started = False
        for paragraph in self.doc.paragraphs:
            text = str(paragraph.text or "").strip()
            compact_text = self._compact_text(text)
            if not compact_text:
                continue
            if self._is_reference_heading_text(compact_text):
                break
            if self._looks_like_body_heading(compact_text):
                body_started = True
                continue
            if not self._should_normalize_body_paragraph(paragraph, body_started=body_started):
                continue

            paragraph.paragraph_format.first_line_indent = Cm(target_indent_cm)
            self._apply_line_spacing(
                paragraph,
                mode=str(getattr(self.profile, "body_line_spacing_mode", "multiple") or "multiple"),
                multiple=float(1.5 if self.profile.body_line_spacing is None else self.profile.body_line_spacing),
                exact_pt=float(getattr(self.profile, "body_line_spacing_exact_pt", 20.0) or 20.0),
            )
            paragraph.paragraph_format.space_before = target_space_before
            paragraph.paragraph_format.space_after = target_space_after

    def add_content(self, content: str, figures: List[Any] = None, tables: List[Any] = None) -> None:
        """
        添加内容（自动解析Markdown格式的标题和段落，支持图表和表格插入）
        """
        # 构建图表查找字典
        figure_map = {}
        if figures:
            for fig in figures:
                figure_map[self._get_media_value(fig, 'number', 0)] = fig

        table_map = {}
        if tables:
            for table in tables:
                table_map[self._get_media_value(table, 'number', 0)] = table

        lines = content.strip().split('\n')
        current_paragraph = []

        for line in lines:
            line = line.strip()

            if not line:
                if current_paragraph:
                    self.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []
                continue

            # 检查是否是图表占位符 [[FIGURE_X]]
            import re
            figure_match = re.match(r'^\[\[FIGURE_(\d+)\]\]$', line)
            if figure_match:
                if current_paragraph:
                    self.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []

                fig_num = int(figure_match.group(1))
                if fig_num in figure_map:
                    fig_info = figure_map[fig_num]
                    image_path = self._get_media_value(fig_info, 'image_path')
                    if image_path:
                        self.add_figure(
                            image_path=image_path,
                            title=self._get_media_value(fig_info, 'title', ''),
                            number=fig_num,
                            source=self._get_media_value(fig_info, 'source', '')
                        )
                continue

            table_match = re.match(r'^\[\[TABLE_(\d+)\]\]$', line)
            if table_match:
                if current_paragraph:
                    self.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []

                table_num = int(table_match.group(1))
                if table_num in table_map:
                    table_info = table_map[table_num]
                    self.add_table(
                        title=self._get_media_value(table_info, 'title', ''),
                        headers=self._get_media_value(table_info, 'headers', []) or [],
                        rows=self._get_media_value(table_info, 'rows', []) or [],
                        number=table_num,
                        source=self._get_media_value(table_info, 'source', '')
                    )
                continue

            # --- 标题识别与强制修正 ---
            # 只有当行比较短（<60字）且不以标点结尾时，才可能是标题
            if len(line) < 60 and not line.endswith(('。', '；', '：', ':', ';')):
                is_title = False
                title_text = ""
                level = 0

                # 1. 识别一级标题格式 (一、xxx) -> 强制降级为 H2
                if re.match(r'^\s*[一二三四五六七八九十]+[、. ]', line):
                    is_title = True
                    level = 2
                    title_text = re.sub(r'^\s*[一二三四五六七八九十]+[、. ]\s*', '', line)

                # 2. 识别二级标题格式 (（一）xxx 或 ## xxx)
                elif re.match(r'^\s*[（(][一二三四五六七八九十]+[)）]', line):
                    is_title = True
                    level = 2
                    title_text = re.sub(r'^\s*[（(][一二三四五六七八九十]+[)）]\s*', '', line)
                elif line.startswith('##') and not line.startswith('###'):
                    is_title = True
                    level = 2
                    title_text = line.replace('##', '').strip()

                # 3. 识别三级标题格式 (1. xxx 或 1、xxx 或 ### xxx)
                elif re.match(r'^\s*\d+[.、 ]', line) and not re.search(r'\d+[\d,.]*%', line):
                    is_title = True
                    level = 3
                    title_text = re.sub(r'^\s*\d+[.、 ]\s*', '', line)
                elif line.startswith('###') and not line.startswith('####'):
                    is_title = True
                    level = 3
                    title_text = line.replace('###', '').strip()

                # 4. 识别四级标题格式 (（1）xxx 或 #### xxx)
                elif re.match(r'^\s*[（(]\d+[)）]', line):
                    is_title = True
                    level = 4
                    title_text = re.sub(r'^\s*[（(]\d+[)）]\s*', '', line)
                elif line.startswith('####'):
                    is_title = True
                    level = 4
                    title_text = line.replace('####', '').strip()

                if is_title:
                    if current_paragraph:
                        p_text = ' '.join(current_paragraph)
                        p_text = ContentFilter.clean_markdown_symbols(p_text)
                        self.add_paragraph(p_text)
                        current_paragraph = []

                    title_text = ContentFilter.clean_markdown_symbols(title_text)
                    if level == 2:
                        self.add_heading2(title_text, auto_number=True)
                    elif level == 3:
                        self.add_heading3(title_text, auto_number=True)
                    elif level == 4:
                        self.add_heading4(title_text, auto_number=True)
                    continue

            # --- 普通段落 ---
            current_paragraph.append(line)

        # 处理最后一个段落
        if current_paragraph:
            p_text = ' '.join(current_paragraph)
            p_text = ContentFilter.clean_markdown_symbols(p_text)
            self.add_paragraph(p_text)

    def add_acknowledgement(self, content: str, page_break_before: bool = True) -> None:
        """添加谢辞页。"""
        if page_break_before:
            self.doc.add_page_break()

        p = self.doc.add_paragraph()
        p.alignment = self._resolve_alignment(
            getattr(self.profile, "acknowledgement_title_alignment", "center"),
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        title_text = str(getattr(self.profile, "acknowledgement_title", "致谢") or "致谢")
        if bool(getattr(self.profile, "acknowledgement_title_spaced", False)):
            title_text = " ".join(title_text)
        run = p.add_run(title_text)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(getattr(self.profile, "acknowledgement_title_font_size_pt", 14.0) or 14.0),
            bold=bool(getattr(self.profile, "acknowledgement_title_bold", True)),
        )

        self.doc.add_paragraph()
        for para_text in str(content or "").split("\n"):
            clean_text = str(para_text or "").strip()
            if not clean_text:
                continue
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Cm(float(getattr(self.profile, "body_first_line_indent_cm", 0.74) or 0.74))
            self._apply_line_spacing(
                p,
                mode=str(getattr(self.profile, "acknowledgement_body_line_spacing_mode", "multiple") or "multiple"),
                multiple=float(getattr(self.profile, "acknowledgement_body_line_spacing", 1.5) or 1.5),
                exact_pt=float(getattr(self.profile, "acknowledgement_body_line_spacing_exact_pt", 20.0) or 20.0),
            )
            p.paragraph_format.space_before = Pt(float(getattr(self.profile, "acknowledgement_body_space_before_pt", 0.0) or 0.0))
            p.paragraph_format.space_after = Pt(float(getattr(self.profile, "acknowledgement_body_space_after_pt", 0.0) or 0.0))
            run = p.add_run(clean_text)
            self._set_run_font(
                run,
                'Times New Roman',
                '宋体',
                float(getattr(self.profile, "acknowledgement_body_font_size_pt", 12.0) or 12.0),
            )

    def add_references(
        self,
        references: List[str],
        title: Optional[str] = None,
        source_note: str = "",
    ) -> None:
        """
        添加参考文献（单独成页）

        Args:
            references: 参考文献列表
            title: 标题（默认"参考文献"）
            source_note: 参考文献来源说明
        """
        resolved_title = title or self.profile.references_title

        # 参考文献标题样式按学校档案控制
        p = self.doc.add_paragraph()
        self._apply_paragraph_style(p, "Heading 1")
        # 将分页绑定到标题段落本身，避免空分页段落在前页刚好排满时独占一页。
        p.paragraph_format.page_break_before = bool(self.profile.references_new_page)
        p.alignment = self._resolve_alignment(
            self.profile.references_title_alignment,
            default=WD_ALIGN_PARAGRAPH.CENTER,
        )
        p.paragraph_format.space_before = Pt(
            float(12.0 if self.profile.references_title_space_before_pt is None else self.profile.references_title_space_before_pt)
        )
        p.paragraph_format.space_after = Pt(
            float(6.0 if self.profile.references_title_space_after_pt is None else self.profile.references_title_space_after_pt)
        )
        run = p.add_run(resolved_title)
        self._set_run_font(
            run,
            'Times New Roman',
            '黑体',
            float(18.0 if self.profile.references_title_font_size_pt is None else self.profile.references_title_font_size_pt),
            bold=bool(self.profile.references_title_bold),
        )

        # 参考文献来源说明只保留在 artifacts，不写入最终论文 Word。
        _ = source_note

        # 参考文献内容 - 12pt宋体
        reference_font_size = float(getattr(self.profile, "references_body_font_size_pt", 12.0) or 12.0)
        hanging_indent_cm = float(getattr(self.profile, "references_hanging_indent_cm", 0.0) or 0.0)
        for i, ref in enumerate(references, 1):
            p = self.doc.add_paragraph()
            self._apply_line_spacing(
                p,
                mode=str(getattr(self.profile, "references_line_spacing_mode", "multiple") or "multiple"),
                multiple=float(getattr(self.profile, "references_line_spacing", 1.5) or 1.5),
                exact_pt=float(getattr(self.profile, "references_line_spacing_exact_pt", 20.0) or 20.0),
            )
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            if hanging_indent_cm > 0:
                p.paragraph_format.left_indent = Cm(hanging_indent_cm)
                p.paragraph_format.first_line_indent = Cm(-hanging_indent_cm)

            # 如果引用已经有编号，直接使用；否则添加编号
            if not ref.strip().startswith('['):
                ref_text = f"[{i}]{ref}"
            else:
                ref_text = ref

            run = p.add_run(ref_text)
            self._set_run_font(run, 'Times New Roman', '宋体', reference_font_size)

    def _format_caption_number(self, kind: str, provided_number) -> str:
        """按学校要求生成图表编号。"""
        if isinstance(provided_number, str) and str(provided_number).strip():
            return str(provided_number).strip()
        if kind == "figure" and bool(getattr(self.profile, "figure_number_by_chapter", False)):
            self._figure_count_in_chapter += 1
            chapter_index = max(1, self._caption_chapter_number or self._heading1_count or 1)
            return f"{chapter_index}-{self._figure_count_in_chapter}"
        if kind == "table" and bool(getattr(self.profile, "table_number_by_chapter", False)):
            self._table_count_in_chapter += 1
            chapter_index = max(1, self._caption_chapter_number or self._heading1_count or 1)
            return f"{chapter_index}-{self._table_count_in_chapter}"
        return str(provided_number)

    def _set_table_cell_border(self, cell, edge: str, value: str = "single", size: str = "8") -> None:
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        tcBorders = tcPr.first_child_found_in("w:tcBorders")
        if tcBorders is None:
            tcBorders = OxmlElement("w:tcBorders")
            tcPr.append(tcBorders)
        edge_tag = tcBorders.find(qn(f"w:{edge}"))
        if edge_tag is None:
            edge_tag = OxmlElement(f"w:{edge}")
            tcBorders.append(edge_tag)
        edge_tag.set(qn("w:val"), value)
        edge_tag.set(qn("w:sz"), size)
        edge_tag.set(qn("w:space"), "0")
        edge_tag.set(qn("w:color"), "000000" if value != "none" else "auto")

    def _apply_three_line_table_borders(self, table, has_header: bool) -> None:
        for row in table.rows:
            for cell in row.cells:
                for edge in ("top", "left", "bottom", "right"):
                    self._set_table_cell_border(cell, edge, value="none", size="0")
        if table.rows:
            for cell in table.rows[0].cells:
                self._set_table_cell_border(cell, "top")
                if has_header:
                    self._set_table_cell_border(cell, "bottom")
            for cell in table.rows[-1].cells:
                self._set_table_cell_border(cell, "bottom")

    def add_figure(self, image_path: str, title: str = "", number: int = 1, source: str = "") -> None:
        """
        添加图表（图片 + 标题 + 数据来源）

        Args:
            image_path: 图片文件路径
            title: 图表标题
            number: 图表编号
            source: 数据来源
        """
        from pathlib import Path

        image_path = Path(image_path)
        if not image_path.exists():
            print(f"[WARN] 图片文件不存在: {image_path}")
            # 添加占位符文本
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(f"[图{number} {title} - 图片未找到]")
            self._set_run_font(run, 'Times New Roman', '宋体', 10)
            return

        # 添加图片（居中，宽度限制为15cm）
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run()

        # 插入图片，宽度设为13cm（适合A4纸面）
        try:
            run.add_picture(str(image_path), width=Cm(13))
        except Exception as e:
            print(f"[WARN] 插入图片失败: {e}")
            run = p.add_run(f"[图{number} {title} - 插入失败]")
            self._set_run_font(run, 'Times New Roman', '宋体', 10)
            return

        # 添加图表标题（图X  标题）
        p_title = self.doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_title.paragraph_format.space_before = Pt(6)
        p_title.paragraph_format.space_after = Pt(3)
        title_text = f"图{number}  {title}" if title else f"图{number}"
        run_title = p_title.add_run(title_text)
        self._set_run_font(run_title, 'Times New Roman', '黑体', 10, bold=True)

        # 添加数据来源（如果有）
        if source:
            p_source = self.doc.add_paragraph()
            p_source.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_source.paragraph_format.space_before = Pt(0)
            p_source.paragraph_format.space_after = Pt(6)
            source_text = f"数据来源：{source}"
            run_source = p_source.add_run(source_text)
            self._set_run_font(run_source, 'Times New Roman', '宋体', 9)

    def add_table(
        self,
        title: str = "",
        headers: List[str] = None,
        rows: List[List[str]] = None,
        number: int = 1,
        source: str = "",
    ) -> None:
        """
        添加 Word 原生表格（表题 + 表格 + 数据来源）。

        Args:
            title: 表格标题
            headers: 表头
            rows: 数据行
            number: 表格编号
            source: 数据来源
        """
        from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT

        headers = ["" if header is None else str(header) for header in (headers or [])]
        rows = [
            ["" if cell is None else str(cell) for cell in row]
            for row in (rows or [])
        ]

        column_count = len(headers)
        if rows:
            column_count = max(column_count, max(len(row) for row in rows))

        if column_count <= 0:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(f"[表{number} {title} - 暂无数据]")
            self._set_run_font(run, 'Times New Roman', '宋体', 10)
            return

        # 表题置于表格上方，便于与范文常见格式保持一致
        p_title = self.doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_title.paragraph_format.space_before = Pt(6)
        p_title.paragraph_format.space_after = Pt(3)
        title_text = f"表{number}  {title}" if title else f"表{number}"
        run_title = p_title.add_run(title_text)
        self._set_run_font(run_title, 'Times New Roman', '黑体', 10, bold=True)

        total_rows = len(rows) + (1 if headers else 0)
        table = self.doc.add_table(rows=total_rows, cols=column_count)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        try:
            table.style = 'Table Grid'
        except Exception:
            pass
        if bool(getattr(self.profile, "table_three_line_style", False)):
            self._apply_three_line_table_borders(table, has_header=bool(headers))

        row_offset = 0
        if headers:
            for col_idx in range(column_count):
                cell = table.rows[0].cells[col_idx]
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                cell.text = ""
                paragraph = cell.paragraphs[0]
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = paragraph.add_run(headers[col_idx] if col_idx < len(headers) else "")
                self._set_run_font(run, 'Times New Roman', '黑体', 10.5, bold=True)
            row_offset = 1

        for row_idx, row_data in enumerate(rows, start=row_offset):
            for col_idx in range(column_count):
                cell = table.rows[row_idx].cells[col_idx]
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                cell.text = ""
                paragraph = cell.paragraphs[0]
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cell_text = row_data[col_idx] if col_idx < len(row_data) else ""
                run = paragraph.add_run(cell_text)
                self._set_run_font(run, 'Times New Roman', '宋体', 10.5)

        if source:
            p_source = self.doc.add_paragraph()
            p_source.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_source.paragraph_format.space_before = Pt(3)
            p_source.paragraph_format.space_after = Pt(6)
            run_source = p_source.add_run(f"数据来源：{source}")
            self._set_run_font(run_source, 'Times New Roman', '宋体', 9)

    def add_appendix(self, title: str, content: str, page_break_before: bool = True) -> None:
        """
        添加附录

        Args:
            title: 附录标题
            content: 附录内容
        """
        if page_break_before:
            self.doc.add_page_break()

        # 附录标题
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title = str(title or getattr(self.profile, "appendix_title", "附录") or "附录")
        if bool(getattr(self.profile, "appendix_title_spaced", False)):
            title = " ".join(title)
        run = p.add_run(title)
        self._set_run_font(run, 'Times New Roman', '黑体', float(getattr(self.profile, "appendix_title_font_size_pt", 14.0) or 14.0), bold=bool(getattr(self.profile, "appendix_title_bold", True)))

        self.doc.add_paragraph()

        # 附录内容
        for para_text in content.split('\n\n'):
            if para_text.strip():
                p = self.doc.add_paragraph()
                p.paragraph_format.first_line_indent = Cm(float(getattr(self.profile, "body_first_line_indent_cm", 0.74) or 0.74))
                self._apply_line_spacing(
                    p,
                    mode=str(getattr(self.profile, "appendix_body_line_spacing_mode", "multiple") or "multiple"),
                    multiple=float(getattr(self.profile, "appendix_body_line_spacing", 1.5) or 1.5),
                    exact_pt=float(getattr(self.profile, "appendix_body_line_spacing_exact_pt", 20.0) or 20.0),
                )
                run = p.add_run(para_text.strip())
                self._set_run_font(run, 'Times New Roman', '宋体', float(getattr(self.profile, "appendix_body_font_size_pt", 12.0) or 12.0))

    def add_page_break(self) -> None:
        """添加分页符"""
        self.doc.add_page_break()

    def save(
        self,
        filename: Optional[str] = None,
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        thesis_title: Optional[str] = None
    ) -> Path:
        """
        保存文档

        Args:
            filename: 文件名（不含扩展名），如果提供了学生信息则忽略此参数
            student_name: 学生姓名（用于创建输出目录和文件名）
            student_id: 学号
            major: 专业
            thesis_title: 论文题目

        Returns:
            保存的文件路径
        """
        output_dir = self.config.output_dir

        # 如果提供了学生信息，使用新的命名规则
        if student_name:
            # 创建输出目录：output/学生姓名/
            output_dir = output_dir / student_name
            output_dir.mkdir(parents=True, exist_ok=True)

            # 文件名格式：学号_姓名_专业_完整论文题目.docx
            student_id = student_id or '000000'
            major = major or '未知专业'
            thesis_title = thesis_title or '未命名论文'

            # 清理文件名中的非法字符
            filename = build_delivery_filename(
                student_id=student_id,
                student_name=student_name,
                major=major,
                thesis_title=thesis_title,
                document_label="论文",
            ).removesuffix(".docx")
        else:
            output_dir.mkdir(parents=True, exist_ok=True)

            if filename is None:
                filename = f"thesis_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

            filename = sanitize_filename(filename, max_length=100)

        output_path = output_dir / f"{filename}.docx"
        self._normalize_body_paragraph_layout_before_save()
        self.doc.save(str(output_path))
        try:
            from src.utils.word_fields import best_effort_update_word_fields
            best_effort_update_word_fields(output_path)
        except Exception:
            pass

        return output_path

    def save_to_path(self, output_path: str | Path) -> Path:
        """保存到显式指定路径。"""
        resolved_path = Path(output_path).expanduser().resolve()
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        section_page_number_state = self._capture_section_page_number_state()
        self._normalize_body_paragraph_layout_before_save()
        self.doc.save(str(resolved_path))
        try:
            from src.utils.word_fields import best_effort_update_word_fields
            best_effort_update_word_fields(resolved_path)
        except Exception:
            pass
        self._reapply_section_page_number_state(resolved_path, section_page_number_state)
        return resolved_path

    def build_proposal_report(
        self,
        content: str,
        title: str = "",
        student_name: Optional[str] = None,
        student_id: Optional[str] = None,
        major: Optional[str] = None,
        thesis_title: Optional[str] = None,
        advisor: Optional[str] = None
    ) -> Path:
        """
        构建开题报告文档

        Args:
            content: Markdown格式的开题报告内容
            title: 论文标题（旧参数，保留兼容性）
            student_name: 学生姓名
            student_id: 学号
            major: 专业
            thesis_title: 论文题目
            advisor: 指导老师姓名

        Returns:
            保存的文件路径
        """
        # 添加封面页（如果有学生信息）
        actual_title = thesis_title or title
        if actual_title or student_name:
            self._add_cover_page(
                title=actual_title,
                student_name=student_name,
                student_id=student_id,
                major=major,
                advisor=advisor
            )
            self.doc.add_page_break()

        lines = content.split('\n')

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 一级标题（### 一、...）
            if line.startswith('### 一、') or line.startswith('### 二、') or line.startswith('### 三、') or line.startswith('### 四、') or line.startswith('### 五、'):
                heading_text = line.replace('### ', '').strip()
                self.add_heading1(heading_text, auto_number=False)

            # 二级标题（#### 1. ...）
            elif line.startswith('#### '):
                heading_text = line.replace('#### ', '').strip()
                self.add_heading2(heading_text, auto_number=False)

            # 三级标题（**...：**）
            elif line.startswith('**') and line.endswith('**') and '：' in line:
                heading_text = line.strip('*').strip()
                para = self.doc.add_paragraph()
                run = para.add_run(heading_text)
                run.bold = True
                self._set_run_font(run, 'Times New Roman', '黑体', 12)

            # 列表项
            elif line.startswith('- ') or line.startswith('* '):
                item_text = line[2:].strip()
                self.add_paragraph('• ' + item_text, first_line_indent=False)

            # 普通段落
            elif not line.startswith('#'):
                self.add_paragraph(line)

        # 保存文档（支持新的命名规则）
        if student_name:
            # 开题报告与论文正文共用学生目录，但必须使用不同文档类型后缀。
            return self.save(
                filename=None,
                student_name=student_name,
                student_id=student_id,
                major=major,
                thesis_title=thesis_title or title
            )
        else:
            # 兼容旧格式
            filename = f"开题报告_{title}" if title else f"开题报告_{self.config.output_dir.name}"
            return self.save(filename)

    def build_proposal_from_template(
        self,
        content: str,
        thesis_title: str,
        major: str = "行政管理",
        student_name: str = "",
        student_id: str = "",
        teacher_name: str = "",
        teacher_title: str = "讲师",
        school_name: str = "广西开放大学"
    ) -> Path:
        """
        基于官方模板生成开题报告

        Args:
            content: 开题报告正文内容（包含选题目的、研究内容、方法等）
            thesis_title: 论文题目
            major: 专业名称
            student_name: 学生姓名
            student_id: 学号
            teacher_name: 指导教师姓名
            teacher_title: 指导教师职称
            school_name: 学校/学习中心名称

        Returns:
            保存的文件路径
        """
        # 加载开题报告模板
        template_path = (
            get_fixed_proposal_template_path()
            if str(getattr(self.profile, "name", "")).lower().startswith("guokai")
            else Path(__file__).parent.parent.parent / "templates" / self.profile.proposal_fallback_template_name
        )
        if not template_path.exists():
            print(f"[WARN] 模板文件不存在: {template_path}")
            print("[Fallback] 使用默认方式生成...")
            return self.build_proposal_report(
                content=content,
                title=thesis_title,
                student_name=student_name,
                student_id=student_id,
                major=major,
                thesis_title=thesis_title,
                advisor=teacher_name
            )

        # 加载模板
        doc = Document(str(template_path))

        # 替换段落中的占位符
        replacements = {
            "行政管理": major,  # 替换专业
        }

        for para in doc.paragraphs:
            for old_text, new_text in replacements.items():
                if old_text in para.text:
                    for run in para.runs:
                        if old_text in run.text:
                            run.text = run.text.replace(old_text, new_text)

        # 替换表格中的占位符
        table_replacements = {
            "{{ student_id }}": student_id or "          ",
            "{{ student_name }}": student_name or "          ",
            "{{ teacher_name }}": teacher_name or "          ",
            "{{ teacher_title }}": teacher_title or "讲师",
            "{{ thesis_title }}": thesis_title,
        }

        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for old_text, new_text in table_replacements.items():
                        if old_text in cell.text:
                            for para in cell.paragraphs:
                                for run in para.runs:
                                    if old_text in run.text:
                                        run.text = run.text.replace(old_text, new_text)

        # 处理开题报告正文内容
        # 找到包含"论文选题目的和意义"的单元格，替换其内容
        self._fill_proposal_content(doc, content)

        # 保存文档
        output_dir = self.config.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)

        if student_name and student_id:
            filename = build_delivery_filename(
                student_id=student_id,
                student_name=student_name,
                major=major,
                thesis_title=thesis_title,
                document_label="论文",
            )
        else:
            safe_title = thesis_title[:30].replace("/", "_").replace("\\", "_")
            filename = f"开题报告_{safe_title}.docx"

        output_path = output_dir / filename
        doc.save(str(output_path))
        return output_path

    def _fill_proposal_content(self, doc: Document, content: str):
        """填充开题报告正文内容到模板表格"""
        # 解析内容，提取各部分
        sections = self._parse_proposal_content(content)

        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    cell_text = cell.text

                    # 找到"论文选题目的和意义"所在的单元格
                    if "论文选题目的和意义" in cell_text or "选题目的" in cell_text:
                        # 清空单元格
                        for para in cell.paragraphs:
                            para.clear()

                        # 填入新内容
                        full_content = []
                        if sections.get("purpose"):
                            full_content.append("1. 论文选题目的和意义\n" + sections["purpose"])
                        if sections.get("content"):
                            full_content.append("\n2. 研究的主要内容\n" + sections["content"])
                        if sections.get("approach"):
                            full_content.append("\n3. 基本思路\n" + sections["approach"])
                        if sections.get("method"):
                            full_content.append("\n4. 研究方法\n" + sections["method"])

                        if full_content:
                            cell.paragraphs[0].add_run("\n".join(full_content))
                        else:
                            # 如果解析失败，直接填入原始内容
                            cell.paragraphs[0].add_run(content[:3000])

    def _parse_proposal_content(self, content: str) -> dict:
        """解析开题报告内容，提取各部分"""
        sections = {
            "purpose": "",    # 选题目的和意义
            "content": "",    # 研究内容
            "approach": "",   # 基本思路
            "method": "",     # 研究方法
        }

        # 尝试按标题分割
        lines = content.split("\n")
        current_section = None
        current_content = []

        for line in lines:
            line_lower = line.lower().strip()

            # 检测章节标题
            if "选题目的" in line or "选题意义" in line or "目的和意义" in line:
                if current_section and current_content:
                    sections[current_section] = "\n".join(current_content)
                current_section = "purpose"
                current_content = []
            elif "研究内容" in line or "主要内容" in line:
                if current_section and current_content:
                    sections[current_section] = "\n".join(current_content)
                current_section = "content"
                current_content = []
            elif "基本思路" in line or "研究思路" in line:
                if current_section and current_content:
                    sections[current_section] = "\n".join(current_content)
                current_section = "approach"
                current_content = []
            elif "研究方法" in line or "方法" in line and len(line) < 20:
                if current_section and current_content:
                    sections[current_section] = "\n".join(current_content)
                current_section = "method"
                current_content = []
            elif current_section:
                # 跳过标题行本身
                if not line.startswith("#") and not line.startswith("一、") and not line.startswith("二、"):
                    current_content.append(line)

        # 保存最后一个部分
        if current_section and current_content:
            sections[current_section] = "\n".join(current_content)

        return sections
