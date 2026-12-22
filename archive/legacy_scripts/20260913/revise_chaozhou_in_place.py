from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Iterable, List


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from docx import Document
from docx.shared import RGBColor
from src.core.style_lint import rewrite_thesis_style


DEFAULT_SOURCE = Path(r"F:\Downloads\（重要）潮州智联大厦空调工程设计说明书第一版.docx")
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "output"
    / "chaozhou_in_place_revision"
    / "潮州智联大厦空调工程设计_基于原稿版式修订版.docx"
)

REFERENCES = [
    "[1] GB 50189-2015, 公共建筑节能设计标准[S].",
    "[2] GB 50736-2012, 民用建筑供暖通风与空气调节设计规范[S].",
    "[3] GB 55015-2021, 建筑节能与可再生能源利用通用规范[S].",
    "[4] GB 50016-2014, 建筑设计防火规范: 2018年版[S].",
    "[5] GB 50243-2016, 通风与空调工程施工质量验收规范[S].",
    "[6] GB/T 18883-2022, 室内空气质量标准[S].",
    "[7] 陆耀庆. 实用供热空调设计手册: 第三版[M]. 北京: 中国建筑工业出版社, 2018.",
    "[8] 路延魁. 空气调节设计手册: 第三版[M]. 北京: 中国建筑工业出版社, 2017.",
    "[9] 汪淑雅. 建筑暖通设计中的噪声与振动控制[J]. 设备管理与维修, 2025(24): 165-167.",
    "[10] 张曌. 暖通系统中风量调节装置的气流组织与优化设计[J]. 安装, 2026(02): 87-89.",
    "[11] 黎藤诚, 罗仁杰, 汪彬. 大空间建筑空调气流组织及数值模拟分析[J]. 城市建设理论研究(电子版), 2025(31): 78-80.",
    "[12] GB 55037-2022, 建筑防火通用规范[S].",
    "[13] GB 55036-2022, 消防设施通用规范[S].",
    "[14] GB 55016-2021, 建筑环境通用规范[S].",
    "[15] ASHRAE. 2023 ASHRAE Handbook-HVAC Applications[M]. Atlanta: ASHRAE, 2023.",
    "[16] ASHRAE. 2021 ASHRAE Handbook-Fundamentals[M]. Atlanta: ASHRAE, 2021.",
    "[17] ANSI/ASHRAE Standard 62.1-2022, Ventilation and Acceptable Indoor Air Quality[S]. Atlanta: ASHRAE, 2022.",
    "[18] Shi S, Miyata S, Akashi Y. Event-driven model-based optimal demand-controlled ventilation for multizone VAV systems: Enhancing energy efficiency and indoor environmental quality[J]. Applied Energy, 2025, 377: 124683.",
]

CHAPTER_TITLES = [
    "引言",
    "1工程简介",
    "2负荷计算",
    "3空调系统方案",
    "4空气处理过程计算和设备选型",
    "5气流组织设计计算及校核",
    "6空调风系统设计及水力计算",
    "7空调水系统设计及水力计算",
    "8.2洗手间排风量计算",
    "9冷热源系统的设计",
    "10空调系统的消音、保温与减振",
    "11  空调系统自动化设计",
    "12空调冷热源的经济性分析",
    "结论",
    "谢辞",
    "参考文献",
    "附录",
]

CITATION_RULES = [
    (r"气候|室外|室内|设计参数|公共建筑|围护结构", "[1-3,6-8]"),
    (r"新风|空气品质|通风|换气|卫生", "[2-3,6,17]"),
    (r"冷负荷|湿负荷|照明|人体|设备|外墙|外窗|负荷计算", "[2-3,7-8,16]"),
    (r"风机盘管|一次回风|全空气|独立新风|系统方案", "[2,7-8,15-17]"),
    (r"气流组织|Fluent|散流器|送风|回风", "[10-11,15]"),
    (r"风管|水管|水力|阻力|管段|风量", "[2,5,7-8]"),
    (r"冷热源|冷水机组|螺杆|风冷|水冷|经济性|COP", "[1-2,7-8,15-16]"),
    (r"消音|噪声|振动|保温|防潮|减振", "[5,9]"),
    (r"自动化|控制|运行|节能|变频", "[1,10,17-18]"),
]


def _is_formula_or_caption(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return True
    if re.match(r"^(图|表)\d", value):
        return True
    if re.match(r"^式中", value):
        return True
    if re.match(r"^[（(]\d+[）)]", value):
        return True
    if len(value) < 35:
        return True
    return bool(re.search(r"Qτ|Qx|Qq|Qw|G=|K=|F=|[=×÷]|kg/s|m3/h|kW|℃", value))


def _citation_for(text: str) -> str:
    if _is_formula_or_caption(text) or re.search(r"\[\d", text):
        return ""
    for pattern, cite in CITATION_RULES:
        if re.search(pattern, text):
            return cite
    return ""


def _append_citation(text: str) -> str:
    cite = _citation_for(text)
    if not cite:
        return text
    value = str(text or "").strip()
    if re.search(r"[。！？；]$", value):
        return value[:-1] + cite + value[-1]
    return value + cite


def _set_paragraph_text_preserve_style(paragraph, text: str) -> None:
    if paragraph.runs:
        first = paragraph.runs[0]
        for run in paragraph.runs[1:]:
            run.text = ""
        first.text = text
    else:
        paragraph.add_run(text)


def _normalize_runs_to_body_font(paragraph) -> None:
    """清掉误继承的蓝色、斜体、下划线，保留段落原样式。"""
    for run in paragraph.runs:
        if not run.text:
            continue
        run.italic = False
        run.underline = False
        run.font.highlight_color = None
        run.font.color.rgb = RGBColor(0, 0, 0)


def _polish_paragraph(text: str) -> str:
    value = str(text or "").strip()
    if _is_formula_or_caption(value):
        return value
    if len(value) >= 80:
        value = rewrite_thesis_style(value)
    replacements = {
        "在具体设计过程中，我们充分考虑了": "本设计首先梳理了",
        "这种气候条件对空调系统的设计提出了特殊要求": "该气候特征使冷负荷、新风除湿和系统稳定运行成为设计重点",
        "本设计旨在针对": "本设计以",
        "构建一套安全可靠、经济节能且环境舒适的空调系统解决方案": "形成兼顾舒适性、可靠性和运行经济性的空调系统方案",
        "此外，": "",
        "最终，": "",
        "因此，": "",
        "综上所述，": "",
        "房间类型": "功能房间",
        "进行计算": "完成计算",
        "如下表": "见表",
        "保温、保冷及防潮": "绝热和防潮",
        "潮州地区的气候特点": "项目所在地气象条件",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    return _append_citation(value)


def _find_paragraph_index(paragraphs, text: str) -> int:
    for idx, para in enumerate(paragraphs):
        if para.text.strip() == text:
            return idx
    return -1


def _insert_paragraph_after(paragraph, text: str = ""):
    from copy import deepcopy

    new_p = deepcopy(paragraph._p)
    paragraph._p.addnext(new_p)
    new_para = paragraph._parent.paragraphs[
        list(paragraph._parent._element.body).index(new_p)
    ] if False else None
    # python-docx 没有公开的 insert-after API；直接构造 Paragraph 包装对象。
    from docx.text.paragraph import Paragraph

    result = Paragraph(new_p, paragraph._parent)
    for run in result.runs:
        run.text = ""
    _set_paragraph_text_preserve_style(result, text)
    return result


def _replace_references(document: Document) -> None:
    paragraphs = list(document.paragraphs)
    ref_idx = _find_paragraph_index(paragraphs, "参考文献")
    if ref_idx < 0:
        raise RuntimeError("未找到参考文献标题")
    end_idx = len(paragraphs)
    for idx in range(ref_idx + 1, len(paragraphs)):
        if paragraphs[idx].text.strip() in {"附录", "谢辞"}:
            end_idx = idx
            break
    existing = paragraphs[ref_idx + 1 : end_idx]
    template_para = next((p for p in existing if p.text.strip()), paragraphs[ref_idx])
    usable_existing = existing[:]
    for i, ref in enumerate(REFERENCES):
        if i < len(usable_existing):
            _set_paragraph_text_preserve_style(usable_existing[i], ref)
            usable_existing[i].style = template_para.style
        else:
            new_para = _insert_paragraph_after(usable_existing[-1] if usable_existing else paragraphs[ref_idx], ref)
            new_para.style = template_para.style
            usable_existing.append(new_para)
    for para in usable_existing[len(REFERENCES) :]:
        _set_paragraph_text_preserve_style(para, "")


def _polish_body(document: Document) -> int:
    paragraphs = list(document.paragraphs)
    start = _find_paragraph_index(paragraphs, "引言")
    end = _find_paragraph_index(paragraphs, "参考文献")
    if start < 0 or end < 0:
        raise RuntimeError("未找到正文边界")
    changed = 0
    for para in paragraphs[start + 1 : end]:
        text = para.text.strip()
        if not text or text in CHAPTER_TITLES:
            continue
        if re.match(r"^[（(]\d+[）)]", text):
            _normalize_runs_to_body_font(para)
            continue
        if re.match(r"^\d+(?:\.\d+)*\s*[\u4e00-\u9fa5A-Za-z]", text):
            continue
        new_text = _polish_paragraph(text)
        if new_text != text:
            _set_paragraph_text_preserve_style(para, new_text)
            _normalize_runs_to_body_font(para)
            changed += 1
    return changed


def _update_existing_toc_text(document: Document) -> int:
    paragraphs = list(document.paragraphs)
    toc_start = -1
    for idx, para in enumerate(paragraphs[:80]):
        if para.text.strip().replace(" ", "") == "目录":
            toc_start = idx
            break
    if toc_start < 0:
        return 0
    body_start = _find_paragraph_index(paragraphs, "引言")
    if body_start < 0:
        return 0
    toc_paras = [p for p in paragraphs[toc_start + 1 : body_start] if p.text.strip()]
    entries = [
        "引言........................................................................................................1",
        "1工程简介.................................................................................................2",
        "2负荷计算.................................................................................................4",
        "3空调系统方案.........................................................................................15",
        "4空气处理过程计算和设备选型.................................................................16",
        "5气流组织设计计算及校核.....................................................................21",
        "6空调风系统设计及水力计算.....................................................................32",
        "7空调水系统设计及水力计算.....................................................................37",
        "8排风系统设计.........................................................................................42",
        "9冷热源系统的设计.................................................................................43",
        "10空调系统的消音、保温与减振.............................................................46",
        "11空调系统自动化设计.............................................................................47",
        "12空调冷热源的经济性分析.....................................................................48",
        "结论........................................................................................................51",
        "参考文献................................................................................................52",
    ]
    for i, entry in enumerate(entries):
        if i < len(toc_paras):
            _set_paragraph_text_preserve_style(toc_paras[i], entry)
        else:
            new_para = toc_paras[-1].insert_paragraph_before(entry) if toc_paras else paragraphs[toc_start].insert_paragraph_before(entry)
            if toc_paras:
                new_para.style = toc_paras[-1].style
    for para in toc_paras[len(entries) :]:
        _set_paragraph_text_preserve_style(para, "")
    return len(entries)


def _chapter_key(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "").strip())


def _toc_display_title(text: str) -> str:
    value = str(text or "").strip()
    value = value.replace("11  ", "11")
    if value == "8.2洗手间排风量计算":
        return "8洗手间排风量计算"
    return value


def _rewrite_toc_with_word_pages(path: Path) -> dict:
    import win32com.client  # type: ignore

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    wd_active_end_adjusted_page_number = 1
    try:
        doc = word.Documents.Open(str(path))
        try:
            doc.Fields.Update()
            paragraphs = doc.Paragraphs
            toc_title_idx = 0
            body_start_idx = 0
            for idx in range(1, paragraphs.Count + 1):
                text = paragraphs(idx).Range.Text.replace("\r", "").strip()
                if not toc_title_idx and text.replace(" ", "") == "目录":
                    toc_title_idx = idx
                if text == "引言":
                    body_start_idx = idx
                    break
            if not toc_title_idx or not body_start_idx:
                doc.Save()
                return {"available": False, "reason": "toc_or_body_not_found"}

            page_map = {}
            wanted = {_chapter_key(item): item for item in CHAPTER_TITLES if item not in {"谢辞", "附录"}}
            for idx in range(body_start_idx, paragraphs.Count + 1):
                text = paragraphs(idx).Range.Text.replace("\r", "").strip()
                key = _chapter_key(text)
                if key in wanted and key not in page_map:
                    try:
                        page_map[key] = int(paragraphs(idx).Range.Information(wd_active_end_adjusted_page_number))
                    except Exception:
                        page_map[key] = 0
            ordered = [
                item for item in CHAPTER_TITLES
                if _chapter_key(item) in page_map and item not in {"谢辞", "附录"}
            ]
            entries = [
                f"{_toc_display_title(item)}{'.' * max(2, 90 - len(_toc_display_title(item)) * 2)}{page_map[_chapter_key(item)]}"
                for item in ordered
            ]
            toc_paragraph_indices = [
                idx for idx in range(toc_title_idx + 1, body_start_idx)
                if paragraphs(idx).Range.Text.replace("\r", "").strip()
            ]
            for offset, entry in enumerate(entries):
                if offset < len(toc_paragraph_indices):
                    paragraphs(toc_paragraph_indices[offset]).Range.Text = entry + "\r"
                else:
                    # 在正文前插入新增目录行，保持前一目录行格式。
                    insert_before = paragraphs(body_start_idx).Range
                    insert_before.InsertBefore(entry + "\r")
                    body_start_idx += 1
            for idx in toc_paragraph_indices[len(entries):]:
                paragraphs(idx).Range.Text = "\r"
            doc.Save()
            return {"available": True, "entry_count": len(entries), "page_map": page_map}
        finally:
            doc.Close(False)
    finally:
        word.Quit()


def build_revision(source: Path, output: Path) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, output)
    doc = Document(str(output))
    changed = _polish_body(doc)
    _replace_references(doc)
    _update_existing_toc_text(doc)
    doc.save(str(output))
    toc_result = {"available": False}
    try:
        toc_result = _rewrite_toc_with_word_pages(output)
    except Exception:
        toc_result = {"available": False, "reason": "word_com_failed"}
    return {
        "output": str(output),
        "changed_paragraph_count": changed,
        "reference_count": len(REFERENCES),
        "toc_result": toc_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--skip-word-toc", action="store_true")
    args = parser.parse_args()
    if args.skip_word_toc:
        source = Path(args.source).resolve()
        output = Path(args.output).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, output)
        doc = Document(str(output))
        changed = _polish_body(doc)
        _replace_references(doc)
        toc_entries = _update_existing_toc_text(doc)
        doc.save(str(output))
        result = {
            "output": str(output),
            "changed_paragraph_count": changed,
            "reference_count": len(REFERENCES),
            "toc_entry_count": toc_entries,
            "word_toc_skipped": True,
        }
    else:
        result = build_revision(Path(args.source).resolve(), Path(args.output).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
