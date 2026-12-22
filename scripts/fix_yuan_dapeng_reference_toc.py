# -*- coding: utf-8 -*-
"""修复原达鹏论文的参考文献数量、目录一级标题字体和封面排版。"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


STUDENT_ID = "2445001250583"
REPO_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_LAYOUT_BASELINE = Path(r"F:\Data Set\（非学位）国家开放大学本科毕业论文排版装订样式.docx")
OFFICIAL_RUNTIME_TEMPLATE = REPO_ROOT / "templates" / "guokaida_template.docx"
METADATA = {
    "title": "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究",
    "student_name": "原达鹏",
    "education_level": "本科",
    "student_id": STUDENT_ID,
    "branch": "广西开放大学",
    "major": "水利水电工程",
    "college": "贵港开放大学",
    "advisor": "卢先程",
    "learning_center": "桂平市学习中心",
}

ALL_REFERENCES = [
    "[1] 王晓明, 刘志伟. 环保疏浚中防污帘的设置机理及控制悬浮物效果分析[J]. 水运工程, 2023(11): 112-117.",
    "[2] 张涛. 生产建设项目水土保持临时防护措施的问题与改进策略[J]. 水土保持应用技术, 2022(4): 40-42.",
    "[3] 刘德, 孙宇. 钦州湾红树林分布区水利工程施工生态保护约束及对策研究[J]. 湿地科学与管理, 2021, 17(3): 60-64.",
    "[4] 赵建平, 吴鹏. 水利工程弃渣场稳定性分析与防治措施探讨--以广西某工程为例[J]. 广西水利水电, 2022(6): 22-26.",
    "[5] 孙浩. 大规模土石方工程中水土流失防治的动态管理模式探讨[J]. 人民长江, 2023, 54(S1): 205-208.",
    "[6] 马明, 周丽. 面向水土保持目标的WOD模式应用案例分析与机制构建[J]. 生态经济, 2025(1): 180-185.",
    "[7] 平陆运河集团有限公司. 绿色平陆运河建设技术指南与生态保护实践报告[R]. 南宁: 平陆运河集团, 2025.",
    "[8] 郭辉. 重大水利工程建设生态廊道规划与建设标准探析[J]. 水利发展研究, 2024, 24(2): 34-39.",
    "[9] 史立人. 大型水利水电工程水土流失特点及防治对策[J]. 水土保持通报, 2021, 41(2): 308-313.",
    "[10] 陈亚斌, 林思远. 南方多雨地区工程弃渣场水土保持措施设计与实践[J]. 水利技术监督, 2022(8): 145-148.",
]

TARGETED_CITATION_INSERTIONS = (
    (
        "维系生态系统的连通性与完整性[7]。",
        "重大水利工程生态廊道建设研究也表明，临水施工区的防护边界、恢复标准和后续管护应当同步纳入工程管理体系[8]。",
        "[8]",
    ),
    (
        "用严格的行政和经济手段倒逼防护措施落地。",
        "大型水利水电工程水土流失防治经验提示，施工期扰动强度、降雨侵蚀和弃渣堆置风险需要在验收前形成分区复核清单[9]。南方多雨地区弃渣场治理实践还表明，截排水、苫盖和复绿措施应随施工阶段动态调整，避免雨季短时强降雨造成二次流失[10]。",
        "[10]",
    ),
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _set_east_asia_font(run, font_name: str) -> None:
    run.font.name = font_name
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.rFonts
    if r_fonts is None:
        r_fonts = r_pr._add_rFonts()
    r_fonts.set(qn("w:eastAsia"), font_name)
    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)


def _format_run(run, *, font_name: str = "宋体", size_pt: float = 14, bold: bool = False, underline: bool = False) -> None:
    _set_east_asia_font(run, font_name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.underline = underline


def _clear_cell(cell) -> None:
    for paragraph in cell.paragraphs:
        paragraph.clear()


def _set_cell_text(
    cell,
    text: str,
    *,
    font_name: str = "宋体",
    size_pt: float = 14,
    bold: bool = False,
    underline: bool = False,
    align=WD_ALIGN_PARAGRAPH.CENTER,
) -> None:
    _clear_cell(cell)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(text)
    _format_run(run, font_name=font_name, size_pt=size_pt, bold=bold, underline=underline)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _set_no_table_borders(table) -> None:
    tbl_pr = table._element.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = borders.find(qn(f"w:{edge}"))
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "nil")


def _set_fixed_table_grid(table, widths) -> None:
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    layout = tbl_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(int(width.twips) for width in widths)))

    existing_grid = tbl.tblGrid
    if existing_grid is not None:
        tbl.remove(existing_grid)
    grid = OxmlElement("w:tblGrid")
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(int(width.twips)))
        grid.append(col)
    tbl.insert(0, grid)


def _iter_unique_cells(table):
    seen = set()
    for row in table.rows:
        for cell in row.cells:
            key = id(cell._tc)
            if key in seen:
                continue
            seen.add(key)
            yield cell


def _set_cell_margins(cell, *, top=0, start=80, bottom=0, end=80) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _set_cell_border(cell, *, bottom: bool = False) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "right"):
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "nil")
    bottom_node = borders.find(qn("w:bottom"))
    if bottom_node is None:
        bottom_node = OxmlElement("w:bottom")
        borders.append(bottom_node)
    if bottom:
        bottom_node.set(qn("w:val"), "single")
        bottom_node.set(qn("w:sz"), "8")
        bottom_node.set(qn("w:space"), "0")
        bottom_node.set(qn("w:color"), "000000")
    else:
        bottom_node.set(qn("w:val"), "nil")


def _merge_cells(row, start: int, end: int):
    merged = row.cells[start]
    for index in range(start + 1, end + 1):
        merged = merged.merge(row.cells[index])
    return merged


def _cover_template_path() -> Path:
    """优先使用用户指定的官方排版样式，缺失时才回退到仓库镜像。"""
    if OFFICIAL_LAYOUT_BASELINE.exists():
        return OFFICIAL_LAYOUT_BASELINE
    if OFFICIAL_RUNTIME_TEMPLATE.exists():
        return OFFICIAL_RUNTIME_TEMPLATE
    raise FileNotFoundError(
        f"国开官方封面模板不存在：{OFFICIAL_LAYOUT_BASELINE} / {OFFICIAL_RUNTIME_TEMPLATE}"
    )


def _copy_cover_section_layout(document: Document, template_doc: Document) -> None:
    """封面页边距和页眉页脚距离必须跟官方封面页一致。"""
    if not document.sections or not template_doc.sections:
        return
    target = document.sections[0]
    source = template_doc.sections[0]
    target.page_width = source.page_width
    target.page_height = source.page_height
    target.orientation = source.orientation
    target.top_margin = source.top_margin
    target.bottom_margin = source.bottom_margin
    target.left_margin = source.left_margin
    target.right_margin = source.right_margin
    target.header_distance = source.header_distance
    target.footer_distance = source.footer_distance


OFFICIAL_SAMPLE_TITLE = "家校社协同视角下小学生心理危机干预的实践逻辑研究_基于桂林市七星区的个案考察"


def _set_text_node_run_font(text_node, *, font_name: str = "宋体", size_pt: float = 12.0) -> None:
    """直接在官方封面 XML 中把指定文本 run 调成小四宋体。"""
    run = text_node.getparent()
    while run is not None and run.tag != qn("w:r"):
        run = run.getparent()
    if run is None:
        return

    r_pr = run.find(qn("w:rPr"))
    if r_pr is None:
        r_pr = OxmlElement("w:rPr")
        run.insert(0, r_pr)

    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for key in ("w:ascii", "w:hAnsi", "w:eastAsia"):
        r_fonts.set(qn(key), font_name)

    size_value = str(int(size_pt * 2))
    for tag in ("w:sz", "w:szCs"):
        node = r_pr.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            r_pr.append(node)
        node.set(qn("w:val"), size_value)


def _replace_text_in_element(element, replacements: dict[str, str]) -> set[str]:
    replaced: set[str] = set()
    for text_node in element.xpath(".//w:t"):
        current = text_node.text or ""
        if current in replacements:
            text_node.text = replacements[current]
            if current == OFFICIAL_SAMPLE_TITLE:
                _set_text_node_run_font(text_node, font_name="宋体", size_pt=12.0)
            replaced.add(current)
    return replaced


def _build_clean_cover_table(document: Document):
    """直接复制官方封面 5x7 表格骨架，只替换学生字段，不再手工仿制。"""
    template_path = _cover_template_path()
    template_doc = Document(str(template_path))
    if not template_doc.tables:
        raise ValueError(f"官方封面模板未找到封面表格：{template_path}")

    _copy_cover_section_layout(document, template_doc)
    table_element = deepcopy(template_doc.tables[0]._element)
    replacements = {
        OFFICIAL_SAMPLE_TITLE: METADATA["title"],
        "王书航": METADATA["student_name"],
        "2445001250550": METADATA["student_id"],
        "小学教育": METADATA["major"],
        "王伟 ": METADATA["advisor"],
        "王伟": METADATA["advisor"],
        "广西开放大学": METADATA["branch"],
        "贵港开放大学": METADATA["college"],
        "桂平市学习中心": METADATA["learning_center"],
        "本科": METADATA["education_level"],
    }
    _replace_text_in_element(table_element, replacements)
    return table_element


def _find_yuan_dir(repo_root: Path) -> Path:
    output_dir = repo_root / "output"
    for item in output_dir.iterdir():
        if item.is_dir() and any(path.name.startswith(STUDENT_ID) for path in item.glob("*.docx")):
            return item
    raise FileNotFoundError(f"未找到学生 {STUDENT_ID} 的 output 目录")


def _latest_source_docx(yuan_dir: Path) -> Path:
    candidates = [
        path
        for path in yuan_dir.glob("*.docx")
        if not path.name.startswith("~$")
        and "参考文献目录修订版" not in path.name
    ]
    if not candidates:
        raise FileNotFoundError(f"未找到可修订的 docx：{yuan_dir}")
    return max(candidates, key=lambda path: path.stat().st_mtime)


def _next_output_path(source_docx: Path) -> Path:
    base_stem = re.sub(r"\s+", "", source_docx.stem)
    base_stem = re.sub(r"_终稿核验版_v\d+$", "", base_stem)
    for version in range(1, 100):
        candidate = source_docx.parent / f"{base_stem}_参考文献目录修订版_v{version}.docx"
        if not candidate.exists():
            return candidate
    raise RuntimeError("无法生成新的版本号文件名")


def _reference_heading_index(document: Document) -> int:
    for index, paragraph in enumerate(document.paragraphs):
        if _compact(paragraph.text) == "参考文献":
            return index
    raise ValueError("未找到参考文献标题")


def _reference_numbers(document: Document, reference_start: int) -> list[int]:
    numbers: list[int] = []
    for paragraph in document.paragraphs[reference_start + 1 :]:
        text = paragraph.text.strip()
        if not text:
            continue
        match = re.match(r"^\[(\d+)\]", text)
        if match:
            numbers.append(int(match.group(1)))
    return numbers


def _iter_body_paragraphs(document: Document, reference_start: int):
    for paragraph in document.paragraphs[:reference_start]:
        yield paragraph


def _rebuild_paragraph_with_superscript_citations(paragraph) -> None:
    text = paragraph.text
    if not re.search(r"\[\d+\]", text):
        return
    paragraph.clear()
    position = 0
    for match in re.finditer(r"\[\d+\]", text):
        if match.start() > position:
            paragraph.add_run(text[position : match.start()])
        citation_run = paragraph.add_run(match.group(0))
        citation_run.font.superscript = True
        position = match.end()
    if position < len(text):
        paragraph.add_run(text[position:])


def _append_new_citation_sentences(document: Document, reference_start: int) -> bool:
    inserted = False
    for paragraph in document.paragraphs[:reference_start]:
        text = paragraph.text.strip()
        for trigger, sentence, marker in TARGETED_CITATION_INSERTIONS:
            if trigger in text and marker not in text:
                paragraph.add_run(sentence)
                inserted = True
                text = paragraph.text.strip()
        _rebuild_paragraph_with_superscript_citations(paragraph)
    return inserted


def _delete_paragraph(paragraph) -> None:
    element = paragraph._element
    element.getparent().remove(element)


def _format_reference_paragraph(paragraph, text: str) -> None:
    paragraph.clear()
    paragraph.style = "Normal"
    paragraph.paragraph_format.first_line_indent = Cm(-0.74)
    paragraph.paragraph_format.left_indent = Cm(0.74)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.5
    run = paragraph.add_run(text)
    _format_run(run, font_name="宋体", size_pt=12)


def _rebuild_references(document: Document, reference_start: int) -> None:
    for paragraph in list(document.paragraphs[reference_start + 1 :]):
        _delete_paragraph(paragraph)
    for line in ALL_REFERENCES:
        paragraph = document.add_paragraph()
        _format_reference_paragraph(paragraph, line)


def _is_toc_level_one_text(text: str) -> bool:
    compact = _compact(text)
    if not compact:
        return False
    return bool(re.match(r"^[一二三四五六七八九十]+、", compact)) or compact.startswith("参考文献")


def _style_static_toc_level_one(document: Document) -> list[str]:
    in_toc = False
    styled: list[str] = []
    for paragraph in document.paragraphs:
        compact = _compact(paragraph.text)
        if compact == "目录":
            in_toc = True
            continue
        if in_toc and compact.startswith("摘要"):
            break
        if not in_toc or not _is_toc_level_one_text(paragraph.text):
            continue
        if not paragraph.runs:
            paragraph.add_run(paragraph.text)
        for run in paragraph.runs:
            if run.text:
                _set_east_asia_font(run, "黑体")
        styled.append(paragraph.text.strip())
    return styled


def _replace_cover_table(document: Document) -> bool:
    if not document.tables:
        return False
    target_table = document.tables[0]
    source_table_element = _build_clean_cover_table(document)
    target_table._element.getparent().replace(target_table._element, source_table_element)
    if document.paragraphs:
        first_paragraph = document.paragraphs[0]
        if _compact(first_paragraph.text) == "":
            first_paragraph.clear()
            first_paragraph.add_run().add_break(WD_BREAK.PAGE)
    return True


def _inspect_citation_superscript(document: Document, reference_start: int) -> dict[str, object]:
    bad: list[str] = []
    seen: list[int] = []
    for paragraph in document.paragraphs[:reference_start]:
        if not paragraph.text.strip():
            continue
        for run in paragraph.runs:
            for match in re.finditer(r"\[(\d+)\]", run.text or ""):
                number = int(match.group(1))
                if number not in seen:
                    seen.append(number)
                if run.font.superscript is not True:
                    bad.append(match.group(0))
    return {"seen": seen, "bad": bad}


def _inspect_toc_level_one_fonts(document: Document) -> list[dict[str, object]]:
    in_toc = False
    result: list[dict[str, object]] = []
    for paragraph in document.paragraphs:
        compact = _compact(paragraph.text)
        if compact == "目录":
            in_toc = True
            continue
        if in_toc and compact.startswith("摘要"):
            break
        if not in_toc or not _is_toc_level_one_text(paragraph.text):
            continue
        fonts = []
        for run in paragraph.runs:
            if not run.text.strip():
                continue
            r_pr = run._element.rPr
            east_asia = ""
            if r_pr is not None and r_pr.rFonts is not None:
                east_asia = r_pr.rFonts.get(qn("w:eastAsia")) or ""
            fonts.append(east_asia or run.font.name or "")
        result.append({"text": paragraph.text.strip(), "fonts": fonts})
    return result


def fix_document(source_docx: Path, output_docx: Path) -> dict[str, object]:
    document = Document(str(source_docx))
    reference_start = _reference_heading_index(document)
    existing_numbers = _reference_numbers(document, reference_start)

    cover_replaced = _replace_cover_table(document)
    appended_citations = _append_new_citation_sentences(document, reference_start)
    for paragraph in _iter_body_paragraphs(document, reference_start):
        _rebuild_paragraph_with_superscript_citations(paragraph)

    _rebuild_references(document, reference_start)
    styled_toc_entries = _style_static_toc_level_one(document)

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_docx))

    verified = Document(str(output_docx))
    verified_reference_start = _reference_heading_index(verified)
    reference_numbers = _reference_numbers(verified, verified_reference_start)
    citation_check = _inspect_citation_superscript(verified, verified_reference_start)
    toc_font_check = _inspect_toc_level_one_fonts(verified)
    report = {
        "source_docx": str(source_docx.resolve()),
        "output_docx": str(output_docx.resolve()),
        "cover_replaced": cover_replaced,
        "reference_count_before": len(existing_numbers),
        "reference_count_after": len(reference_numbers),
        "reference_numbers_after": reference_numbers,
        "rebuilt_references": ALL_REFERENCES,
        "appended_citations": appended_citations,
        "body_citation_first_seen": citation_check["seen"],
        "body_citation_not_superscript": citation_check["bad"],
        "styled_toc_level_one_entries": styled_toc_entries,
        "toc_level_one_font_check": toc_font_check,
        "passed": (
            cover_replaced
            and len(reference_numbers) >= 10
            and not citation_check["bad"]
            and bool(toc_font_check)
            and all(
                fonts and all(font == "黑体" for font in item["fonts"])
                for item in toc_font_check
                for fonts in [item["fonts"]]
            )
        ),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-docx", default="")
    parser.add_argument("--output-docx", default="")
    parser.add_argument("--report-json", default="")
    args = parser.parse_args()

    repo_root = REPO_ROOT
    yuan_dir = _find_yuan_dir(repo_root)
    source_docx = Path(args.source_docx).expanduser().resolve() if args.source_docx else _latest_source_docx(yuan_dir).resolve()
    output_docx = Path(args.output_docx).expanduser().resolve() if args.output_docx else _next_output_path(source_docx).resolve()

    report = fix_document(source_docx, output_docx)
    report_path = Path(args.report_json).expanduser().resolve() if args.report_json else output_docx.with_suffix(".fix_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output_docx": str(output_docx), "report_json": str(report_path), "passed": report["passed"]}, ensure_ascii=True))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
