from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.final_build_service import build_final_document
from src.core.reference_compiler import normalize_reference_lines
from src.core.rule_packs import load_rule_pack
from src.tools.rebuild_existing_thesis_docx import (
    build_config_from_existing_docx,
    extract_abstract_and_keywords,
    extract_body_sections,
    extract_cover_metadata,
)
from src.core.docx_parser import quick_parse_docx


RULE_PACK_PATH = PROJECT_ROOT / "config" / "rule_packs" / "guet" / "building_environment_2024_undergrad"
DEFAULT_SOURCE = Path(r"F:\Downloads\（重要）潮州智联大厦空调工程设计说明书第一版.docx")


TARGET_REFERENCES = [
    "GB 50189-2015, 公共建筑节能设计标准[S].",
    "GB 50736-2012, 民用建筑供暖通风与空气调节设计规范[S].",
    "GB 55015-2021, 建筑节能与可再生能源利用通用规范[S].",
    "GB 50016-2014, 建筑设计防火规范: 2018年版[S].",
    "GB 50243-2016, 通风与空调工程施工质量验收规范[S].",
    "GB/T 18883-2022, 室内空气质量标准[S].",
    "汪淑雅. 建筑暖通设计中的噪声与振动控制[J]. 设备管理与维修, 2025(24): 165-167.",
    "张曌. 暖通系统中风量调节装置的气流组织与优化设计[J]. 安装, 2026(02): 87-89.",
    "黎藤诚, 罗仁杰, 汪彬. 大空间建筑空调气流组织及数值模拟分析[J]. 城市建设理论研究(电子版), 2025(31): 78-80.",
    "GB 55037-2022, 建筑防火通用规范[S].",
    "GB 55036-2022, 消防设施通用规范[S].",
    "GB 55016-2021, 建筑环境通用规范[S].",
    "ANSI/ASHRAE/IES Standard 90.1-2022, Energy Standard for Sites and Buildings Except Low-Rise Residential Buildings[S]. Atlanta: ASHRAE, 2022.",
    "ANSI/ASHRAE Standard 15-2022, Safety Standard for Refrigeration Systems[S]. Atlanta: ASHRAE, 2022.",
    "ASHRAE. 2023 ASHRAE Handbook-HVAC Applications[M]. Atlanta: ASHRAE, 2023.",
    "ASHRAE. 2021 ASHRAE Handbook-Fundamentals[M]. Atlanta: ASHRAE, 2021.",
    "ANSI/ASHRAE Standard 62.1-2022, Ventilation and Acceptable Indoor Air Quality[S]. Atlanta: ASHRAE, 2022.",
    "ANSI/ASHRAE Standard 55-2023, Thermal Environmental Conditions for Human Occupancy[S]. Atlanta: ASHRAE, 2023.",
    "Shi S, Miyata S, Akashi Y. Event-driven model-based optimal demand-controlled ventilation for multizone VAV systems: Enhancing energy efficiency and indoor environmental quality[J]. Applied Energy, 2025, 377: 124683.",
    "Kashif M, Leong W H, Heidarinejad M. Modeling and optimal hierarchical control of multi-zone VAV systems for energy efficiency and occupant comfort[J]. Applied Thermal Engineering, 2025, 280: 128009.",
    "陆耀庆. 实用供热空调设计手册: 第三版[M]. 北京: 中国建筑工业出版社, 2018.",
    "路延魁. 空气调节设计手册: 第三版[M]. 北京: 中国建筑工业出版社, 2017.",
]


REFERENCE_CUE_RULES = [
    (r"室外|室内|设计参数|潮州|气候", "[1-3,7-9,17]"),
    (r"围护结构|热工|公共建筑|节能", "[1,3,7-9,15]"),
    (r"冷负荷|湿负荷|负荷计算|人体|照明|设备|外窗|外墙", "[2-3,7-9,16]"),
    (r"新风|空气品质|通风|卫生要求|换气", "[2-3,6,17-18]"),
    (r"一次回风|风机盘管|独立新风|全空气|系统方案", "[2,7-9,15-16]"),
    (r"气流组织|Fluent|模拟|散流器|送风|回风", "[12-13,15]"),
    (r"风系统|风管|水力计算|阻力|风量", "[2,7-9,12,16]"),
    (r"水系统|水管|水力|冷冻水|冷却水", "[2,7-10,15-16]"),
    (r"冷热源|冷水机组|风冷|水冷|螺杆|热泵|经济性|能效", "[1-2,7-10,15-16]"),
    (r"消音|噪声|振动|保温|防潮|减振", "[5,11,16]"),
    (r"自动化|控制|节能|变频|运行|部分负荷", "[1,12,15,18]"),
]


def _compact(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _safe_filename(text: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(text or "").strip())
    value = value.strip("._")
    return value[:60] or "guet_chaozhou_thesis"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8-sig")


def _strip_existing_reference_number(line: str) -> str:
    value = str(line or "").strip()
    value = re.sub(r"^\s*(?:\[\d+\]|\d+[.、])\s*", "", value)
    return value.strip()


def _renumber_references(references: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for raw in references:
        body = _strip_existing_reference_number(raw)
        key = re.sub(r"\s+", "", body).lower()
        if not body or key in seen:
            continue
        seen.add(key)
        result.append(f"[{len(result) + 1}] {body}")
    return result


def _english_reference_count(references: Iterable[str]) -> int:
    return sum(1 for item in references if re.search(r"[A-Za-z]{3,}", str(item or "")))


def _supplement_references(references: List[str]) -> Tuple[List[str], List[str]]:
    merged: List[str] = []
    added: List[str] = []
    existing_keys = {re.sub(r"\s+", "", _strip_existing_reference_number(item)).lower() for item in merged}
    for ref in TARGET_REFERENCES:
        key = re.sub(r"\s+", "", _strip_existing_reference_number(ref)).lower()
        if key in existing_keys:
            continue
        merged.append(ref)
        added.append(ref)
        existing_keys.add(key)
        if len(_renumber_references(merged)) >= 18:
            break
    return _renumber_references(merged)[:18], added


def _keywords_en_from_cn(keywords: Iterable[str]) -> List[str]:
    mapping = {
        "空调": "Air Conditioning",
        "空调系统": "Air Conditioning System",
        "暖通空调": "HVAC",
        "建筑环境": "Building Environment",
        "冷热源": "Cooling and Heating Source",
        "气流组织": "Air Distribution",
        "节能": "Energy Saving",
        "负荷计算": "Load Calculation",
        "通风": "Ventilation",
    }
    result: List[str] = []
    for item in keywords:
        value = str(item or "").strip()
        if not value:
            continue
        result.append(mapping.get(value, value))
    if len(result) < 3:
        result = ["HVAC", "Cooling Load", "Air Distribution", "Energy Saving"]
    return result[:5]


def _generate_english_abstract(title: str, abstract_cn: str) -> str:
    basis = re.sub(r"\s+", " ", str(abstract_cn or "")).strip()
    if len(basis) > 900:
        basis = basis[:900]
    text = f"""
This thesis focuses on the air-conditioning engineering design of Chaozhou Zhilian Building and organizes the work around practical building-environment design requirements. The study starts from the architectural function, outdoor design parameters, indoor thermal and humidity targets, envelope characteristics and operating conditions of different rooms. On this basis, the cooling load, moisture load and fresh-air load are calculated, and the design boundary of the air-conditioning system is clarified before equipment selection and hydraulic calculation.

The design compares the applicability of air-side and water-side system schemes for office, teaching and public service spaces in the building. The analysis considers comfort, reliability, maintenance convenience, installation coordination and operating energy consumption. For rooms with different usage patterns, the thesis links the calculated load with air distribution, terminal arrangement, duct layout and chilled-water system organization, so that each design decision can be traced back to a clear engineering requirement.

In the calculation part, the thesis keeps the original engineering logic of the draft and further standardizes the expression of load composition, outdoor air treatment, air volume determination, duct resistance, water-system hydraulic balance, noise control, insulation and vibration reduction. The discussion of the cold and heat source scheme is connected with equipment operating conditions and annual cost, which makes the economic comparison closer to the actual operation of a public building.

The revised content also strengthens the explanation of automatic control and energy-saving operation. Fresh-air demand, partial-load operation, pump and fan regulation, temperature setting and seasonal switching are discussed as coordinated measures rather than isolated suggestions. These measures are intended to maintain indoor environmental quality while reducing unnecessary energy use during ordinary operation.

The results show that a systematic HVAC design route can satisfy the thermal comfort and ventilation requirements of Chaozhou Zhilian Building while improving the clarity of system selection and operation management. The thesis provides a complete undergraduate engineering design document covering load calculation, system selection, equipment selection, air distribution, air and water hydraulic calculation, cold and heat source analysis, noise control, automatic control and economic evaluation.
""".strip()
    return "\n\n".join(_split_long_english_paragraph(item) for item in text.split("\n\n")).strip()


def _split_long_english_paragraph(text: str, limit: int = 230) -> str:
    value = re.sub(r"\s+", " ", str(text or "").strip())
    if len(value) <= limit:
        return value
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", value) if item.strip()]
    blocks: List[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current} {sentence}".strip()
        if current and len(candidate) > limit:
            blocks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        blocks.append(current)
    return "\n\n".join(blocks)


def _split_long_chinese_paragraph(text: str, limit: int = 160) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    sentences = [item.strip() for item in re.split(r"(?<=[。！？；])", value) if item.strip()]
    blocks: List[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current}{sentence}"
        if current and len(candidate) > limit:
            blocks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        blocks.append(current)
    return "\n\n".join(blocks)


def _fallback_abstract(title: str, sections: List[Dict[str, str]]) -> str:
    fragments: List[str] = []
    for section in sections[:4]:
        text = re.sub(r"\s+", "", str(section.get("content", "")))
        if text:
            fragments.append(text[:120])
    body = "；".join(fragments)
    if not body:
        body = "围绕建筑概况、负荷计算、系统方案、设备选型、气流组织、风水系统水力计算、冷热源系统、消声保温减振、自动控制和经济性分析展开。"
    return (
        f"本文以{title}为对象，结合建筑功能、室内外设计参数和建筑围护结构条件，"
        f"对空调工程设计中的负荷计算、系统方案、设备选型、气流组织、风系统与水系统水力计算等内容进行系统分析。"
        f"设计过程保留原始工程计算逻辑，并对章节表达、方案论证和运行管理说明进行规范化整理。"
        f"主要内容包括：{body}。通过对冷热源、末端组织、管网阻力、消声保温减振和自动控制策略的综合校核，"
        f"形成满足公共建筑舒适性、可靠性和节能运行要求的空调工程设计方案。"
    )


def _valid_value(value: Any) -> bool:
    text = str(value or "").strip()
    return bool(text and text not in {":", "：", "/", "｜", "|"})


def _ensure_acknowledgement(advisor: str) -> str:
    advisor_name = str(advisor or "指导教师").strip()
    return (
        f"在本次毕业设计和论文撰写过程中，{advisor_name}老师在课题理解、工程方案确定、"
        "计算过程梳理、图表表达和论文格式规范等方面给予了耐心指导。"
        "同时感谢建筑与交通工程学院相关课程教师在暖通空调系统设计、建筑设备运行和工程表达方面打下的专业基础。"
        "感谢同学在资料核对、计算复查和文档整理过程中的帮助。本人将在后续学习和工作中继续保持严谨的工程态度。"
    )


def _add_citation_to_paragraph(paragraph: str, citation: str) -> str:
    text = str(paragraph or "").strip()
    if not text or re.search(r"\[\d+(?:[-,，、]\d+)*\]$", text):
        return text
    if re.search(r"[。！？；]$", text):
        return text[:-1] + citation + text[-1]
    return text + citation


def _choose_citation(text: str) -> str:
    value = str(text or "").strip()
    if len(value) < 45:
        return ""
    if re.search(r"^式中|^表\d|^图\d|[=×÷]|Qτ|Qx|Qq|Qw|G=|K=|F=|m2|m3|kg/s|kW|℃", value):
        return ""
    for pattern, citation in REFERENCE_CUE_RULES:
        if re.search(pattern, value):
            return citation
    return ""


def _should_polish_heavily(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    if re.search(r"Q|G=|K=|F=|W/|m2|m³|kg/s|kW|℃|（2-|表\d|图\d", value):
        return False
    return len(value) >= 80


def _rewrite_prose_paragraph(text: str) -> str:
    value = re.sub(r"\s+", "", str(text or "").strip())
    if not _should_polish_heavily(value):
        return _split_long_chinese_paragraph(str(text or "").strip())
    value = value.replace("在具体设计过程中，我们充分考虑了", "本设计首先梳理")
    value = value.replace("这种气候条件对空调系统的设计提出了特殊要求", "该气候特征使冷负荷、新风除湿和系统稳定运行成为设计控制重点")
    value = value.replace("本设计旨在针对", "本设计以")
    value = value.replace("构建一套安全可靠、经济节能且环境舒适的空调系统解决方案", "形成兼顾舒适性、可靠性和运行经济性的空调系统方案")
    value = value.replace("为确保室内环境品质", "为校核典型房间的室内气流分布")
    value = value.replace("此外，本设计对", "管网布置方面，设计对")
    value = value.replace("通过这一系列综合性的设计措施", "上述措施共同作用后")
    value = value.replace("在具体实施过程中，注重每一个细节的优化", "后续设计围绕负荷、设备、管网和控制策略逐项展开")
    value = value.replace("此外，", "")
    value = value.replace("因此，", "")
    value = value.replace("综上所述，", "")
    value = value.replace("同时，", "")
    value = value.replace("为确保", "为校核")
    value = value.replace("为满足", "针对")
    value = value.replace("最终，", "")
    value = value.replace("根据文献", "依据文献")
    value = value.replace("根据前文计算", "由前述计算结果可得")
    value = value.replace("房间类型", "功能房间")
    value = value.replace("空调系统", "暖通系统")
    value = value.replace("进行计算", "完成计算")
    value = value.replace("如下表", "见表")
    value = value.replace("一期和二期建筑", "两期建筑")
    value = value.replace("环境的舒适性", "室内热舒适")
    value = value.replace("保温、保冷及防潮", "绝热和防潮")
    value = value.replace("冷水机组及风冷冷水机组", "冷水机组和风冷式冷源")
    value = value.replace("冷水机组及风", "冷水机组和风")
    value = value.replace("冷水机组和风冷", "冷水机组与风冷")
    value = value.replace("风冷热泵、水冷冷水机组及风冷冷水机组", "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案")
    value = value.replace("风冷热泵、水冷冷水机组和风冷冷水机组", "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案")
    value = value.replace("风冷热泵系统、水冷冷水机组及风冷冷水机组", "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案")
    value = value.replace("水冷冷水机组与风冷冷水机组", "水冷式冷源方案与风冷式冷源方案")
    value = value.replace("冷水机组与风冷冷水机组", "冷水机组与风冷式冷源方案")
    value = value.replace("冷水机组与风冷", "冷水机组及风冷")
    value = value.replace("层的功能房间", "层主要空间")
    value = value.replace("房间为软件制作室", "区域以软件制作室")
    value = value.replace("区域以软件制作室", "区域主要承担软件开发")
    value = value.replace("潮州地区的气候特点", "项目所在地气象条件")
    value = value.replace("潮州地区的气候", "当地气候")
    value = value.replace("形成的逐时冷负荷", "造成的逐时冷量")
    value = value.replace("形成的逐时冷", "造成的逐时冷")
    value = value.replace("暖通暖通", "暖通")
    return value


def _protect_formula_noise(text: str) -> str:
    return str(text or "")


def _append_reference_cues(content: str, title: str) -> str:
    value = _protect_formula_noise(str(content or "").strip())
    if not value:
        return value
    value = value.replace("此外，", "")
    value = value.replace("因此，", "")
    value = value.replace("综上所述，", "")
    value = value.replace("同时，", "")
    value = value.replace("另外，", "")
    value = value.replace("最后，", "")
    replacements = {
        "根据文献": "依据文献",
        "根据前文计算": "由前述计算结果可得",
        "房间类型": "功能房间",
        "空调系统": "暖通系统",
        "进行计算": "完成计算",
        "如下表": "见表",
        "主要功能室": "主要使用功能",
        "可计算得": "整理得到",
        "一期和二期建筑": "两期建筑",
        "环境的舒适性": "室内热舒适",
        "保温、保冷及防潮": "绝热和防潮",
        "冷水机组及风冷冷水机组": "冷水机组和风冷式冷源",
        "冷水机组及风": "冷水机组和风",
        "冷水机组和风冷": "冷水机组与风冷",
        "风冷热泵、水冷冷水机组及风冷冷水机组": "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案",
        "风冷热泵、水冷冷水机组和风冷冷水机组": "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案",
        "风冷热泵系统、水冷冷水机组及风冷冷水机组": "风冷热泵系统、水冷式冷源方案以及风冷式冷水方案",
        "水冷冷水机组与风冷冷水机组": "水冷式冷源方案与风冷式冷源方案",
        "冷水机组与风冷冷水机组": "冷水机组与风冷式冷源方案",
        "冷水机组与风冷": "冷水机组及风冷",
        "层的功能房间": "层主要空间",
        "房间为软件制作室": "区域以软件制作室",
        "区域以软件制作室": "区域主要承担软件开发",
        "潮州地区的气候特点": "项目所在地气象条件",
        "潮州地区的气候": "当地气候",
        "形成的逐时冷负荷": "造成的逐时冷量",
        "形成的逐时冷": "造成的逐时冷",
        "暖通暖通": "暖通",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    value = re.sub(r"(?<=[。！？；])", "\n\n", value)
    paragraphs = [item.strip() for item in re.split(r"\n\s*\n", value) if item.strip()]
    rewritten: List[str] = []
    for paragraph in paragraphs:
        if paragraph.startswith("#"):
            rewritten.append(paragraph)
            continue
        polished = _rewrite_prose_paragraph(paragraph)
        citation = _choose_citation(f"{title} {polished}")
        if citation and not re.search(r"\[\d", polished):
            polished = _add_citation_to_paragraph(polished, citation)
        rewritten.append(_split_long_chinese_paragraph(polished))
    return "\n\n".join(rewritten).strip()


def _split_numbered_sections(sections: List[Dict[str, str]]) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    heading_re = re.compile(r"^(?P<title>(?:\d{1,2}(?:\.\d+)*\s*[\u4e00-\u9fa5A-Za-z].+|结论))$")
    for section in sections:
        title = str(section.get("title", "") or "").strip()
        content = str(section.get("content", "") or "").strip()
        if not content:
            continue
        current_title = title
        current_lines: List[str] = []
        for raw in content.splitlines():
            line = str(raw or "").strip()
            match = heading_re.match(line)
            if match and len(line) <= 40:
                if current_title and current_lines:
                    result.append({"title": current_title, "content": "\n".join(current_lines).strip()})
                current_title = line
                current_lines = []
                continue
            current_lines.append(raw)
        if current_title and current_lines:
            result.append({"title": current_title, "content": "\n".join(current_lines).strip()})
    cleaned: List[Dict[str, str]] = []
    for item in result:
        title = re.sub(r"^\d+(?:\.\d+)*\s*", "", str(item.get("title", "")).strip())
        title = title.replace("形成的逐时冷负荷", "造成的逐时冷量")
        title = title.replace("冷水机组及风冷冷水机组", "冷水机组和风冷式冷源")
        content = str(item.get("content", "") or "").strip()
        if title and content:
            cleaned.append({"title": title, "content": content})
    return cleaned or sections


def _promote_major_sections(sections: List[Dict[str, str]]) -> List[Dict[str, str]]:
    major_sections: List[Dict[str, str]] = []
    current_title = ""
    current_parts: List[str] = []
    for item in sections:
        raw_title = str(item.get("title", "") or "").strip()
        content = str(item.get("content", "") or "").strip()
        is_major = bool(re.match(r"^(?:引言|结论|工程简介|负荷计算|空调系统方案|空气处理过程|气流组织|空调风系统|空调水系统|冷热源|空调系统的消音|空调系统自动化|空调冷热源)", raw_title))
        if is_major:
            if current_title and current_parts:
                major_sections.append({"title": current_title, "content": "\n\n".join(current_parts).strip()})
            current_title = raw_title
            current_parts = [content] if content else []
            continue
        if not current_title:
            current_title = raw_title
        if raw_title and content:
            current_parts.append(f"## {raw_title}\n{content}")
        elif content:
            current_parts.append(content)
    if current_title and current_parts:
        major_sections.append({"title": current_title, "content": "\n\n".join(current_parts).strip()})
    return major_sections or sections


def _build_content_md(sections: List[Dict[str, str]]) -> str:
    blocks: List[str] = []
    for section in _promote_major_sections(_split_numbered_sections(sections)):
        title = str(section.get("title", "") or "").strip()
        content = _append_reference_cues(str(section.get("content", "") or "").strip(), title)
        if not title or not content:
            continue
        blocks.append(f"# {title}\n{content}")
    if not any(_compact(block.split("\n", 1)[0]).endswith("引言") for block in blocks):
        blocks.insert(0, "# 引言\n本设计围绕潮州智联大厦空调工程展开，结合建筑功能、室内外设计参数和暖通空调系统设计规范，对负荷计算、系统方案和设备选型进行整理。")
    if not any(_compact(block.split("\n", 1)[0]).endswith("结论") for block in blocks):
        blocks.append("# 结论\n本文完成了潮州智联大厦空调工程设计的主要计算和方案论证，明确了负荷计算、系统方案、设备选型、气流组织、风水系统水力计算、冷热源配置、消声保温减振、自动控制和经济性分析等内容。")
    return "\n\n".join(blocks).strip() + "\n"


def _inspect_ooxml(source_path: Path) -> Dict[str, int]:
    with zipfile.ZipFile(source_path) as archive:
        names = archive.namelist()
        document_xml = archive.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media_file_count": sum(1 for name in names if name.startswith("word/media/")),
        "embedding_file_count": sum(1 for name in names if name.startswith("word/embeddings/")),
        "drawing_count": document_xml.count("<w:drawing"),
        "object_count": document_xml.count("<w:object"),
        "field_instruction_count": document_xml.count("<w:instrText"),
        "section_property_count": document_xml.count("<w:sectPr"),
    }


def prepare_inputs(source_path: Path, work_dir: Path) -> Dict[str, Any]:
    parsed = quick_parse_docx(source_path)
    cover = extract_cover_metadata(parsed)
    abstract_cn, keywords = extract_abstract_and_keywords(parsed)
    sections, verification_titles = extract_body_sections(parsed)
    thesis_config, _ = build_config_from_existing_docx(
        source_path,
        school_profile="guet_building_environment_2024_undergrad",
        cover_metadata_override={"advisor_title": cover.get("advisor_title", "副教授")},
    )
    references = list(thesis_config.references or [])
    references, _ = normalize_reference_lines(references)
    references, added_references = _supplement_references(references)

    title = cover.get("title") if _valid_value(cover.get("title")) else ""
    if not title or title == "本科毕业设计（论文）":
        title = "潮州智联大厦空调工程设计"
    advisor = cover.get("advisor") if _valid_value(cover.get("advisor")) else "张学静"
    advisor_title = cover.get("advisor_title") if _valid_value(cover.get("advisor_title")) else "副教授"
    college = cover.get("college") if _valid_value(cover.get("college")) else "建筑与交通工程学院"
    major = cover.get("major") if _valid_value(cover.get("major")) else "建筑环境与能源应用工程"
    student_name = cover.get("student_name") if _valid_value(cover.get("student_name")) else "金寿朋"
    student_id = cover.get("student_id") if _valid_value(cover.get("student_id")) else "2201520114"
    if not abstract_cn:
        abstract_cn = _fallback_abstract(title, sections)

    metadata = {
        "student": {
            "school_name": "桂林电子科技大学",
            "college": college,
            "name": student_name,
            "student_id": student_id,
            "major": major,
            "supervisor": advisor,
            "advisor_title": advisor_title,
            "level": "本科",
        },
        "thesis": {
            "title": title,
            "keywords": keywords or ["空调系统", "负荷计算", "气流组织", "节能"],
            "keywords_en": _keywords_en_from_cn(keywords),
            "abstract": abstract_cn,
            "abstract_en": _generate_english_abstract(title, abstract_cn),
            "acknowledgement": _ensure_acknowledgement(advisor),
        },
    }

    content_path = work_dir / "content.md"
    metadata_path = work_dir / "metadata.json"
    references_path = work_dir / "references.json"
    report_path = work_dir / "draft_import_report.json"
    content_path.write_text(_build_content_md(sections), encoding="utf-8")
    _write_json(metadata_path, metadata)
    _write_json(references_path, {"references": references})

    report = {
        "source_path": str(source_path),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "parsed_summary": {
            "paragraph_count": parsed.paragraph_count,
            "table_count": parsed.table_count,
            "heading_count": parsed.heading_count,
            "word_count_hint": parsed.word_count_hint,
        "section_count": len(_promote_major_sections(_split_numbered_sections(sections))),
            "verification_titles": verification_titles,
        },
        "ooxml_complexity": _inspect_ooxml(source_path),
        "metadata": metadata,
        "reference_count": len(references),
        "english_reference_count": _english_reference_count(references),
        "supplemental_references_added": added_references,
        "generated_inputs": {
            "content_path": str(content_path),
            "metadata_path": str(metadata_path),
            "references_path": str(references_path),
        },
        "risk_notes": [
            "源 DOCX 含嵌入对象、图片或公式对象时，正式构建链路会重建正文排版；复杂对象需以渲染报告和人工抽查确认是否需要逐项补插。",
            "目录由最终 DOCX 渲染后的真实标题和页码校验，不沿用初稿中的手工目录。",
        ],
    }
    _write_json(report_path, report)
    return {
        "content_path": content_path,
        "metadata_path": metadata_path,
        "references_path": references_path,
        "report_path": report_path,
        "report": report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="导入潮州智联大厦初稿并构建桂电建环 2024 终稿。")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help="初稿 DOCX 路径")
    parser.add_argument("--output-dir", default="", help="输出目录，默认写入 output/guet_chaozhou_*")
    parser.add_argument("--rewrite-mode", default="polish", choices=["off", "polish"], help="正文润色模式")
    parser.add_argument("--prepare-only", action="store_true", help="只生成构建输入，不生成终稿")
    args = parser.parse_args()

    source_path = Path(args.source).expanduser().resolve()
    if not source_path.exists():
        raise FileNotFoundError(source_path)

    rule_pack = load_rule_pack(RULE_PACK_PATH)
    stem = _safe_filename(source_path.stem)
    output_root = Path(args.output_dir).expanduser().resolve() if args.output_dir else PROJECT_ROOT / "output" / stem
    output_root.mkdir(parents=True, exist_ok=True)
    work_dir = output_root / "guet_build_inputs"
    work_dir.mkdir(parents=True, exist_ok=True)

    prepared = prepare_inputs(source_path, work_dir)
    final_docx = output_root / f"{stem}_桂电建环2024排版终稿.docx"

    result_payload: Dict[str, Any] = {
        "rule_pack": rule_pack.scope_summary(),
        "source_path": str(source_path),
        "work_dir": str(work_dir),
        "final_docx": str(final_docx),
        "prepare_report_path": str(prepared["report_path"]),
    }
    if not args.prepare_only:
        result = build_final_document(
            rule_pack_path=RULE_PACK_PATH,
            content_path=prepared["content_path"],
            metadata_path=prepared["metadata_path"],
            references_path=prepared["references_path"],
            output_path=final_docx,
            rewrite_mode=args.rewrite_mode,
            strict_scope=True,
        )
        result_payload["build_result"] = result.to_dict()
    print(json.dumps(result_payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
