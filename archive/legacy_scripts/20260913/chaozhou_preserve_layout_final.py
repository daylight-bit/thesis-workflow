from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = Path(r"F:\Downloads\（重要）潮州智联大厦空调工程设计说明书第一版.docx")
OUT_DIR = BASE / r"output\chaozhou_preserve_layout_revision"
WORKING = OUT_DIR / "潮州智联大厦空调工程设计_原稿版式保留修正版.docx"
FINAL = OUT_DIR / "潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
AUDIT = OUT_DIR / "preserve_layout_audit.json"
REVISION_REPORT = OUT_DIR / "preserve_layout_revision_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        document_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "paragraphs_xml": document_xml.count("<w:p"),
        "tables_xml": document_xml.count("<w:tbl>"),
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": document_xml.count("<w:object"),
        "drawings": document_xml.count("<w:drawing"),
        "omml": document_xml.count("<m:oMath"),
        "error_refs": document_xml.count("错误!未找到引用源"),
        "document_xml_entries": names.count("word/document.xml"),
    }


def rewrite_members(path: Path, replacements: dict[str, bytes]) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, replacements.get(item.filename, src.read(item.filename)))
    tmp.replace(path)


def load_document_root(path: Path) -> etree._Element:
    with zipfile.ZipFile(path, "r") as zf:
        return etree.fromstring(zf.read("word/document.xml"))


def save_document_root(path: Path, root: etree._Element) -> None:
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_members(path, {"word/document.xml": data})


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def is_in_table(p: etree._Element) -> bool:
    return any(a.tag == W + "tc" for a in p.iterancestors())


def has_object_or_formula(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath|.//m:oMathPara", namespaces=NS))


def has_field(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:fldChar|.//w:instrText|.//w:fldSimple", namespaces=NS))


def qn(local: str) -> str:
    prefix, name = local.split(":")
    if prefix != "w":
        raise ValueError(local)
    return W + name


def get_or_add(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = parent.find(qn(local))
    if found is not None:
        return found
    elem = etree.Element(qn(local))
    if before:
        before_q = qn(before)
        for index, child in enumerate(parent):
            if child.tag == before_q:
                parent.insert(index, elem)
                return elem
    parent.append(elem)
    return elem


def clear_children(parent: etree._Element, local: str) -> None:
    target = qn(local)
    for child in list(parent):
        if child.tag == target:
            parent.remove(child)


def set_outline_level_only(p: etree._Element, level: int | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:outlineLvl")
    if level is not None:
        ol = etree.Element(W + "outlineLvl")
        ol.set(W + "val", str(level - 1))
        ppr.append(ol)


def set_p_style_value(p: etree._Element, style: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:pStyle")
    if style:
        pstyle = etree.Element(W + "pStyle")
        pstyle.set(W + "val", style)
        ppr.insert(0, pstyle)


def set_center_keep_format(p: etree._Element) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:jc")
    jc = etree.Element(W + "jc")
    jc.set(W + "val", "center")
    ppr.append(jc)


def clone_first_rpr(p: etree._Element) -> etree._Element | None:
    for run in p.xpath("./w:r", namespaces=NS):
        rpr = run.find(W + "rPr")
        if rpr is not None:
            return deepcopy(rpr)
    return None


def set_run_superscript(run: etree._Element) -> None:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    clear_children(rpr, "w:vertAlign")
    va = etree.Element(W + "vertAlign")
    va.set(W + "val", "superscript")
    rpr.append(va)


def set_first_text(run: etree._Element, text: str) -> None:
    texts = run.xpath(".//w:t", namespaces=NS)
    if not texts:
        t = etree.SubElement(run, W + "t")
        t.text = text
        return
    texts[0].text = text
    for item in texts[1:]:
        item.text = ""


def make_text_run(text: str, template_rpr: etree._Element | None = None, superscript: bool = False) -> etree._Element:
    run = etree.Element(W + "r")
    if template_rpr is not None:
        run.append(deepcopy(template_rpr))
    if superscript:
        set_run_superscript(run)
    t = etree.SubElement(run, W + "t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return run


def citation_target(marker: str) -> str:
    return {
        "[22]": "[7]",
        "[27]": "[1-3]",
        "[28]": "[1-3]",
        "[29]": "[15-16]",
        "[30]": "[1-3,15-16]",
    }.get(marker, marker)


def normalize_split_citation_runs(root: etree._Element) -> int:
    changed = 0
    in_references = False
    for p in root.xpath(".//w:p", namespaces=NS):
        if text_of(p) == "参考文献":
            in_references = True
            continue
        if in_references:
            continue
        # Word/WPS 经常把引用拆成三个 run: "["、"7"、"]"。
        # 这里只处理这三个纯文本 run，不重建段落，因此不会碰图片、表格或公式对象。
        for container in [p] + p.xpath(".//w:hyperlink", namespaces=NS):
            runs = container.xpath("./w:r", namespaces=NS)
            non_empty = [(idx, text_of(run)) for idx, run in enumerate(runs) if text_of(run)]
            index = 0
            while index <= len(non_empty) - 3:
                left_idx, left_text = non_empty[index]
                num_idx, num_text = non_empty[index + 1]
                right_idx, right_text = non_empty[index + 2]
                if left_text == "[" and re.fullmatch(r"\d+(?:[-,]\d+)*", num_text) and right_text == "]":
                    old_marker = f"[{num_text}]"
                    new_marker = citation_target(old_marker)
                    inner = new_marker[1:-1]
                    set_first_text(runs[left_idx], "[")
                    set_first_text(runs[num_idx], inner)
                    set_first_text(runs[right_idx], "]")
                    set_run_superscript(runs[left_idx])
                    set_run_superscript(runs[num_idx])
                    set_run_superscript(runs[right_idx])
                    changed += 1
                    index += 3
                    continue
                index += 1
    return changed


def split_text_with_citation_runs(text: str, template: etree._Element | None = None) -> list[etree._Element]:
    runs: list[etree._Element] = []
    normalized = text.replace("，", ",")
    pos = 0
    for match in re.finditer(r"\[\d+(?:\s*[-,]\s*\d+)*\]", normalized):
        if match.start() > pos:
            runs.append(make_text_run(normalized[pos:match.start()], template, False))
        runs.append(make_text_run(re.sub(r"\s+", "", match.group(0)), template, True))
        pos = match.end()
    if pos < len(normalized):
        runs.append(make_text_run(normalized[pos:], template, False))
    return runs


def replace_visible_text(p: etree._Element, new_text: str, superscript_citations: bool = False) -> None:
    template = clone_first_rpr(p)
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    if not superscript_citations:
        p.append(make_text_run(new_text, template, False))
        return
    for run in split_text_with_citation_runs(new_text, template):
        p.append(run)


def replace_text_nodes_preserve_complex(p: etree._Element, new_text: str) -> None:
    texts = p.xpath(".//w:t", namespaces=NS)
    if not texts:
        return
    texts[0].text = new_text
    for item in texts[1:]:
        item.text = ""


def normalize_existing_citations(p: etree._Element) -> int:
    if has_object_or_formula(p) or has_field(p) or is_in_table(p):
        return 0
    text = text_of(p)
    if re.search(r"\[(?:22|27|28|29|30)\]", text):
        mapped = (
            text.replace("[22]", "[7]")
            .replace("[27]", "[1-3]")
            .replace("[28]", "[1-3]")
            .replace("[29]", "[15-16]")
            .replace("[30]", "[1-3,15-16]")
        )
        replace_visible_text(p, mapped, superscript_citations=True)
        return 1
    changed = 0
    for run in list(p.xpath("./w:r", namespaces=NS)):
        texts = run.xpath("./w:t", namespaces=NS)
        if len(texts) != 1 or not texts[0].text:
            continue
        src = texts[0].text
        if not re.search(r"\[\d+(?:\s*[-,，]\s*\d+)*\]", src):
            continue
        rpr = run.find(W + "rPr")
        replacement_runs = split_text_with_citation_runs(src, deepcopy(rpr) if rpr is not None else None)
        parent = run.getparent()
        if parent is None:
            continue
        index = parent.index(run)
        parent.remove(run)
        for offset, new_run in enumerate(replacement_runs):
            parent.insert(index + offset, new_run)
        changed = 1
    return changed


def heading_level(text: str) -> int | None:
    if text in {"引言", "结论", "参考文献"}:
        return 1
    if text in {"摘要", "Abstract", "目录", "目    录"}:
        return None
    if "\t" in text or len(text) > 55 or text.endswith(("。", "；", ";", "：", ":")):
        return None
    if re.match(r"^\d+\.\d+\.\d+\s*\S+", text):
        return 3
    if re.match(r"^\d+\.\d+\s*\S+", text):
        return 2
    if re.match(r"^\d+\s+\S+", text) or re.match(r"^\d+[\u4e00-\u9fff]", text):
        return 1
    return None


def caption_kind(text: str) -> str | None:
    text = text.strip()
    if len(text) > 70 or "。" in text or "；" in text or ";" in text or text.endswith(("：", ":")):
        return None
    if re.match(r"^图\s*\d+(?:-\d+)?\s*\S+", text):
        return "figure"
    if re.match(r"^表\s*\d+(?:-\d+)?\s*\S+", text):
        return "table"
    return None


def normalize_caption_text(text: str) -> str:
    text = text.replace("−", "-")
    text = re.sub(r"^(图|表)\s*(\d+(?:-\d+)?)\s*", r"\1\2 ", text.strip())
    text = text.replace("测送", "侧送")
    text = text.replace("的位置图", "位置示意图")
    text = re.sub(r"\s+", " ", text)
    return text


def collect_audit(path: Path) -> dict:
    root = load_document_root(path)
    paragraphs = root.xpath(".//w:p", namespaces=NS)
    heading_candidates = []
    captions = []
    citations = []
    long_body = []
    wrong_terms = []
    for idx, p in enumerate(paragraphs):
        text = text_of(p)
        if not text:
            continue
        if "上海达顺" in text or "测送" in text or "二期建筑建筑" in text:
            wrong_terms.append({"index": idx, "text": text[:180], "in_table": is_in_table(p)})
        level = heading_level(text)
        if level and not is_in_table(p):
            heading_candidates.append({"index": idx, "level": level, "text": text})
        kind = caption_kind(text)
        if kind:
            captions.append({"index": idx, "kind": kind, "text": text, "normalized": normalize_caption_text(text)})
        found_cites = re.findall(r"\[\d+(?:\s*[-,，]\s*\d+)*\]", text)
        if found_cites:
            citations.append({"index": idx, "text": text[:180], "citations": found_cites})
        if len(text) >= 130 and not is_in_table(p) and not has_object_or_formula(p) and not has_field(p):
            long_body.append({"index": idx, "len": len(text), "text": text})
    with zipfile.ZipFile(path) as zf:
        header_files = sorted(name for name in zf.namelist() if re.match(r"word/header\d+\.xml$", name))
        headers = []
        for name in header_files:
            root_h = etree.fromstring(zf.read(name))
            headers.append({"file": name, "text": text_of(root_h)})
    return {
        "path": str(path),
        "package_counts": package_counts(path),
        "heading_candidates": heading_candidates,
        "heading_count": len(heading_candidates),
        "captions": captions,
        "caption_count": len(captions),
        "citations": citations,
        "citation_paragraph_count": len(citations),
        "wrong_terms": wrong_terms,
        "long_body_count": len(long_body),
        "long_body_sample": long_body[:120],
        "headers": headers,
    }


def replace_text_nodes_preserve_runs(root: etree._Element) -> dict[str, int]:
    counts = {
        "二期建筑建筑": 0,
        "测送": 0,
        "上海达顺办公楼": 0,
        "direct_reference_mapping": 0,
    }
    direct_replacements = {
        "文献[22]": "文献[7]",
        "[22]": "[7]",
        "[27]": "[1-3]",
        "[28]": "[1-3]",
        "文献[29]": "文献[15-16]",
        "[29]": "[15-16]",
        "[30]": "[1-3,15-16]",
        "达顺办公楼": "潮州智联大厦",
    }
    for p in root.xpath(".//w:p", namespaces=NS):
        if is_in_table(p):
            continue
        for t in p.xpath(".//w:t", namespaces=NS):
            if not t.text:
                continue
            old = t.text
            new = old.replace("二期建筑建筑", "二期建筑")
            new = new.replace("测送", "侧送")
            new = new.replace("上海达顺办公楼", "潮州智联大厦")
            for source_text, target_text in direct_replacements.items():
                if source_text in new:
                    counts["direct_reference_mapping"] += new.count(source_text)
                    new = new.replace(source_text, target_text)
            if new != old:
                counts["二期建筑建筑"] += old.count("二期建筑建筑")
                counts["测送"] += old.count("测送")
                counts["上海达顺办公楼"] += old.count("上海达顺办公楼")
                t.text = new
    return counts


def apply_heading_levels(root: etree._Element) -> list[dict]:
    changed = []
    body_started = False
    in_refs = False
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if text == "引言":
            body_started = True
        if not body_started:
            continue
        if text == "参考文献":
            in_refs = True
        level = heading_level(text) if not in_refs or text == "参考文献" else None
        if level:
            set_outline_level_only(p, level)
            changed.append({"level": level, "text": text})
    return changed


def apply_caption_normalization(root: etree._Element) -> list[dict]:
    changed = []
    for p in root.xpath(".//w:p", namespaces=NS):
        if is_in_table(p):
            continue
        text = text_of(p)
        kind = caption_kind(text)
        if not kind:
            continue
        normalized = normalize_caption_text(text)
        if normalized != text:
            if has_object_or_formula(p):
                replace_text_nodes_preserve_complex(p, normalized)
            else:
                replace_visible_text(p, normalized, superscript_citations=False)
            changed.append({"kind": kind, "old": text, "new": normalized})
        set_center_keep_format(p)
    return changed


BODY_REWRITES = {
    "本次研究设计项目为潮州智联大厦工程设计，建筑为广东潮州的办公楼，建筑分为一期和二期，一期建筑有四层，首层层高为4.2m，二到四层层高为3.6m，总高度为15m，二期建筑建筑有五层，首层层高为3.9m，二到五层为3.6m，总高度为18.3m，一期建筑面积为4172m2；二期建筑面积5347m2，其中一期建筑空调区域面积为2687.26m2，二期建筑空调区域面积为4106.49m2。经计算一期冷负荷307.87kW，二期冷负荷504.82kW。工程总冷负荷一期为114.57W/m2，二期工程冷指标122.93W/m2。":
        "本设计对象为广东潮州智联大厦办公建筑。建筑分为一期和二期：一期共四层，首层层高4.2m，二至四层层高3.6m，总高度15m；二期共五层，首层层高3.9m，二至五层层高3.6m，总高度18.3m。一期建筑面积为4172m2，二期建筑面积为5347m2，其中空调区域面积分别为2687.26m2和4106.49m2。经计算，一期冷负荷为307.87kW，二期冷负荷为504.82kW，对应冷指标分别为114.57W/m2和122.93W/m2。",
    "潮州智联大厦，拥有多种不同的功能房间。一期建筑一层至三层为营业大厅，业务洽谈室，电化教研室，办公室，总经理室，四层为会议室，二期建筑首层的房间类型有会客室，办公室，休息室，餐厅食堂，厨房，主要供员工用餐，二至四层的主要房间类型为软件制作室，办公室，休息厅，档案室，顶层的房间类型为计算机房。在本次设计中对于一期和二期建筑中的营业大厅，软件制作室，员工食堂，计算机房采用一次回风空调系统，其他的空调区域均采用风机盘管加独立新风空调系统，全空气一次回风空调系统采用方形散流器进行下送风，风机盘管加独立新风系统采用测送风，上回风方式，为满足室内环境的舒适性要求，本设计通过Fluent模拟软件对一期建筑2001电化教研室散流器侧送风的气流组织进行了模拟分析。":
        "潮州智联大厦包含多种功能房间。一期一至三层主要布置营业大厅、业务洽谈室、电化教研室、办公室和总经理室，四层为会议室；二期首层包括会客室、办公室、休息室、餐厅食堂和厨房，二至四层以软件制作室、办公室、休息厅和档案室为主，顶层设置计算机房。结合各房间面积、人员活动和设备发热情况，本设计对营业大厅、软件制作室、员工食堂和计算机房采用一次回风空调系统，其余空调区域采用风机盘管加独立新风系统。一次回风系统采用方形散流器下送风，风机盘管加独立新风系统采用侧送风、上回风方式。为判断送风效果，本文利用Fluent软件对一期2001电化教研室的气流组织进行了模拟分析。",
    "此外，本设计对办公楼的风管与水管进行了合理规划。结合潮州的气候特点及特定环境因素，风管与水管均需采取保温、保冷及防潮措施。冷热源系统选用螺杆式风冷冷水机组，具体采用特灵公司两台RTAG系列螺杆式风冷冷水机组，以充分满足建筑的空调需求，并在提升能效、降低能耗方面发挥重要作用。最终，通过对比单纯采用风冷热泵系统、水冷冷水机组及风冷冷水机组三种方案的能效比与运行效益，确定了本项目的冷热源系统，实现了系统的节能设计目标。":
        "在风管和水管设计中，本文结合潮州夏季湿热的气候条件，对管道保温、保冷和防潮措施进行了考虑。冷热源方案选用两台特灵RTAG系列螺杆式风冷冷水机组，以满足建筑供冷需求。设计过程中对风冷热泵、水冷冷水机组和风冷冷水机组三种方案的能效及运行费用进行比较，综合初投资、运行维护和场地条件后确定本工程冷热源形式。",
    "本课题对象为位于广东省潮州市的潮州智联大厦。建筑分为两期：一期为地上四层，主要包括营业大厅、业务洽谈室、接待室、总经理室、秘书室、电化教研室和会议室；二期为地上五层，首层布置会客室、办公室、董事长办公室、休息室、餐厅食堂、厨房及辅助用房，二至四层以软件制作室、办公室、休息厅、总工办公室和档案室为主，顶层设置计算机房。由于各房间人员密度、设备散热和运行时段差异明显，空调系统设计需在满足室内环境要求的同时兼顾分区调节和运行管理。":
        "本课题研究对象为广东省潮州市智联大厦。建筑分为两期：一期为地上四层，主要设置营业大厅、业务洽谈室、接待室、总经理室、秘书室、电化教研室和会议室；二期为地上五层，首层包括会客室、办公室、董事长办公室、休息室、餐厅食堂、厨房及辅助用房，二至四层主要为软件制作室、办公室、休息厅、总工办公室和档案室，顶层为计算机房。不同房间的人员数量、设备发热和使用时间差别较大，因此空调系统设计需要兼顾室内环境要求、分区调节和运行管理[2,6,17]。",
    "从承担室内负荷的介质来看，空调系统一般可分为全空气系统、空气-水系统、全水系统和制冷剂系统；从空气处理设备的设置方式来看，又可分为集中式、半集中式和分散式系统。本工程同时包含大空间、普通办公室和计算机房等多种使用场景，如果只采用一种系统形式，难以同时满足风量调节、分室控制和节能运行的要求。因此，本文采用全空气系统与风机盘管加独立新风系统相结合的方案。":
        "从承担室内负荷的介质来看，空调系统一般可分为全空气系统、空气-水系统、全水系统和制冷剂系统；从空气处理设备的设置方式来看，又可分为集中式、半集中式和分散式系统[2,7-8]。本工程同时包含大空间、普通办公室和计算机房等多种使用场景，如果只采用一种系统形式，难以同时满足风量调节、分室控制和节能运行的要求。因此，本文采用全空气系统与风机盘管加独立新风系统相结合的方案。",
    "末端系统主要根据房间功能和负荷特点进行选择。营业大厅、软件制作室、员工食堂和计算机房等区域人员较多或设备散热较大，采用一次回风全空气系统，有利于通过较大的送风量带走余热余湿，并保持较好的空气品质。总经理室、办公室、会议室、档案室和休息室等中小房间则采用风机盘管加独立新风系统，末端以侧送风、上回风为主，便于按房间实际使用情况进行调节。这样的组合可以减少不同功能房间之间的相互影响，也提高了系统运行的灵活性。":
        "末端系统主要根据房间功能和负荷特点进行选择。营业大厅、软件制作室、员工食堂和计算机房等区域人员较多或设备散热较大，采用一次回风全空气系统，有利于通过较大的送风量带走余热余湿，并保持较好的空气品质[2,6,17]。总经理室、办公室、会议室、档案室和休息室等中小房间则采用风机盘管加独立新风系统，末端以侧送风、上回风为主，便于按房间实际使用情况进行调节。这样的组合可以减少不同功能房间之间的相互影响，也提高了系统运行的灵活性。",
    "气流组织部分采用数值模拟进行辅助分析。本文以一期2001电化教研室为代表房间，利用Fluent建立室内空气流动模型，对不同送风方式下的速度场和温度场进行比较。通过模拟结果可以判断侧送风和散流器送风的覆盖范围，发现可能存在的低速区或风速偏高区域，并据此调整风口位置和送风参数，使室内温度和气流分布更加均匀。":
        "气流组织部分采用数值模拟进行辅助分析。本文以一期2001电化教研室为代表房间，利用Fluent建立室内空气流动模型，对不同送风方式下的速度场和温度场进行比较[10-11,15]。通过模拟结果可以判断侧送风和散流器送风的覆盖范围，发现可能存在的低速区或风速偏高区域，并据此调整风口位置和送风参数，使室内温度和气流分布更加均匀。",
    "风管和冷热水管的布置主要结合系统分区、检修条件和防结露要求确定。潮州地区湿度较大，冷冻水管和低温风管需要设置连续的保温层，并在穿墙、阀件和支吊架等位置加强防潮处理，以减少冷量损失和表面结露。这些措施有助于保证系统稳定运行，也能为后期维护和能耗控制提供较好的基础。":
        "风管和冷热水管的布置主要结合系统分区、检修条件和防结露要求确定。潮州地区湿度较大，冷冻水管和低温风管需要设置连续的保温层，并在穿墙、阀件和支吊架等位置加强防潮处理，以减少冷量损失和表面结露[3,5,7]。这些措施有助于保证系统稳定运行，也能为后期维护和能耗控制提供较好的基础。",
    "本毕业设计以潮州智联大厦空调工程为研究对象，结合潮州夏季高温高湿的气候特点以及建筑内部多种功能房间的使用需求，对冷热负荷、系统形式、末端设备、气流组织、冷热源和管网进行了设计与校核。一期和二期建筑中既有营业大厅、软件制作室、员工食堂、计算机房等负荷较集中的空间，也有办公室、会议室和管理用房等需要独立调节的房间，因此本文采用一次回风全空气系统与风机盘管加独立新风系统相结合的方式，以兼顾空气品质、室内舒适性和分区控制要求。冷热源比选时，本文对风冷热泵、水冷冷水机组和风冷冷水机组的初投资、运行费用、安装条件和维护管理进行了比较，最终选用特灵RTAG系列螺杆式风冷冷水机组，一期型号为TAG-H100，二期型号为TAG-H155，可满足总冷负荷812.69kW的供冷需求。在室内环境控制方面，本文利用Fluent对典型房间气流组织进行模拟，分析送风口形式、位置和送风参数对温度场及速度场的影响，从而减少局部气流死角和温度分层。同时，结合潮州湿热环境，对风管和水管采取保温、防潮及防结露措施，以降低输送过程中的冷量损失。由于设计资料和时间有限，部分系数选取、设备校核和气流组织细节仍有进一步优化空间，后续可结合实际运行数据对负荷预测、控制策略和能耗表现进行修正。":
        "本毕业设计以潮州智联大厦空调工程为研究对象，结合潮州夏季高温高湿的气候特点以及建筑内部多种功能房间的使用需求，对冷热负荷、系统形式、末端设备、气流组织、冷热源和管网进行了设计与校核[1-3,7-8]。一期和二期建筑中既有营业大厅、软件制作室、员工食堂、计算机房等负荷较集中的空间，也有办公室、会议室和管理用房等需要独立调节的房间，因此本文采用一次回风全空气系统与风机盘管加独立新风系统相结合的方式，以兼顾空气品质、室内舒适性和分区控制要求[2,6,17]。冷热源比选时，本文对风冷热泵、水冷冷水机组和风冷冷水机组的初投资、运行费用、安装条件和维护管理进行了比较，最终选用特灵RTAG系列螺杆式风冷冷水机组，一期型号为TAG-H100，二期型号为TAG-H155，可满足总冷负荷812.69kW的供冷需求[1,3,15-16]。在室内环境控制方面，本文利用Fluent对典型房间气流组织进行模拟，分析送风口形式、位置和送风参数对温度场及速度场的影响，从而减少局部气流死角和温度分层[10-11,15]。同时，结合潮州湿热环境，对风管和水管采取保温、防潮及防结露措施，以降低输送过程中的冷量损失[3,5,7]。由于设计资料和时间有限，部分系数选取、设备校核和气流组织细节仍有进一步优化空间，后续可结合实际运行数据对负荷预测、控制策略和能耗表现进行修正[18]。",
}


HEADING_REPLACEMENTS = {
    "2.2.5设备冷负荷": "2.2.2设备冷负荷",
    "4.2.2 2001营业大厅空气处理机组选择": "4.2.2 1001营业大厅空气处理机组选择",
    "8.2洗手间排风量计算": "8.2厨房排风量计算",
    "9.4膨胀水箱的设计": "9.3膨胀水箱的设计",
}


CAPTION_REPLACEMENTS = {
    "图8-1二期四厨房的位置图": "图8-1 二期一层厨房位置示意图",
    "图8-1 二期四厨房位置示意图": "图8-1 二期一层厨房位置示意图",
    "图4-2一次回风系统的夏季送风处理过程图": "图4-2 一次回风系统夏季空气处理过程图",
}


def apply_specific_rewrites(root: etree._Element) -> dict:
    report = {"body": [], "headings": [], "captions": []}
    for p in root.xpath(".//w:p", namespaces=NS):
        if is_in_table(p) or has_object_or_formula(p) or has_field(p):
            continue
        text = text_of(p)
        if text in HEADING_REPLACEMENTS:
            replace_visible_text(p, HEADING_REPLACEMENTS[text])
            report["headings"].append({"old": text, "new": HEADING_REPLACEMENTS[text]})
            continue
        if text in CAPTION_REPLACEMENTS:
            replace_visible_text(p, CAPTION_REPLACEMENTS[text])
            report["captions"].append({"old": text, "new": CAPTION_REPLACEMENTS[text]})
            continue
        if text in BODY_REWRITES:
            replace_visible_text(p, BODY_REWRITES[text], superscript_citations=True)
            report["body"].append({"old_prefix": text[:80], "new_prefix": BODY_REWRITES[text][:80]})
    return report


def replace_reference_section(root: etree._Element) -> int:
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        return 0
    children = list(body)
    ref_index = None
    for index, child in enumerate(children):
        if child.tag == W + "p" and text_of(child) == "参考文献":
            ref_index = index
    if ref_index is None:
        return 0
    end_index = len(children)
    for index in range(ref_index + 1, len(children)):
        child = children[index]
        if child.tag == W + "sectPr":
            end_index = index
            break
        txt = text_of(child) if child.tag == W + "p" else ""
        if txt in {"致谢", "谢辞", "附录"} or re.match(r"^附录", txt):
            end_index = index
            break
    template_para = None
    for index in range(ref_index + 1, end_index):
        if children[index].tag == W + "p" and text_of(children[index]):
            template_para = children[index]
            break
    if template_para is None:
        template_para = children[ref_index]
    for child in children[ref_index + 1:end_index]:
        body.remove(child)
    insert_at = ref_index + 1
    for offset, ref in enumerate(REFERENCES):
        p = deepcopy(template_para)
        replace_visible_text(p, ref)
        set_outline_level_only(p, None)
        set_p_style_value(p, None)
        body.insert(insert_at + offset, p)
    return len(REFERENCES)


def apply_citations_to_existing_markers(root: etree._Element) -> int:
    count = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        count += normalize_existing_citations(p)
    return count


def analyze_citations(root: etree._Element) -> dict:
    cited: set[int] = set()
    bad_superscript = []
    paragraphs = root.xpath(".//w:p", namespaces=NS)
    in_references_for_bad_check = False
    for index, p in enumerate(paragraphs):
        text = text_of(p).replace("，", ",")
        if text == "参考文献":
            in_references_for_bad_check = True
            continue
        markers = list(re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", text))
        if not markers:
            continue
        superscript_text = "".join(
            t.text or ""
            for t in p.xpath(".//w:r[w:rPr/w:vertAlign[@w:val='superscript']]//w:t", namespaces=NS)
        ).replace("，", ",")
        if not in_references_for_bad_check:
            for marker in markers:
                if marker.group(0) not in superscript_text:
                    bad_superscript.append({"index": index, "text": text[:160], "marker": marker.group(0)})
                    break
        for marker in markers:
            raw = marker.group(1)
            for part in raw.split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
    refs = set()
    in_refs = False
    for p in paragraphs:
        text = text_of(p)
        if text == "参考文献":
            in_refs = True
            continue
        if in_refs:
            match = re.match(r"^\[(\d+)\]", text)
            if match:
                refs.add(int(match.group(1)))
    return {
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_reference_numbers": sorted(cited - refs),
        "uncited_reference_numbers": sorted(refs - cited),
        "bad_superscript_count": len(bad_superscript),
        "bad_superscript_sample": bad_superscript[:20],
    }


def revise() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, FINAL)
    before = package_counts(SOURCE)
    root = load_document_root(FINAL)

    typo_counts = replace_text_nodes_preserve_runs(root)
    specific = apply_specific_rewrites(root)
    caption_changes = apply_caption_normalization(root)
    heading_changes = apply_heading_levels(root)
    citations_fixed = apply_citations_to_existing_markers(root)
    split_citations_fixed = normalize_split_citation_runs(root)
    reference_count = replace_reference_section(root)
    save_document_root(FINAL, root)

    final_root = load_document_root(FINAL)
    after = package_counts(FINAL)
    report = {
        "source": str(SOURCE),
        "output": str(FINAL),
        "method": "OOXML局部修订，基于原稿复制，不使用旧终稿作为底稿",
        "before_counts": before,
        "after_counts": after,
        "object_counts_preserved": before == after,
        "typo_counts": typo_counts,
        "specific_rewrites": specific,
        "caption_normalization_count": len(caption_changes),
        "caption_normalization_sample": caption_changes[:80],
        "heading_outline_count": len(heading_changes),
        "heading_outline_sample": heading_changes[:80],
        "citation_paragraphs_fixed": citations_fixed,
        "split_citations_fixed": split_citations_fixed,
        "references_written": reference_count,
        "citation_analysis": analyze_citations(final_root),
        "final_audit": collect_audit(FINAL),
    }
    REVISION_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--revise", action="store_true")
    args = parser.parse_args()
    if args.audit:
        target = WORKING if WORKING.exists() else SOURCE
        audit = collect_audit(target)
        AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        return
    if args.revise:
        print(json.dumps(revise(), ensure_ascii=False, indent=2))
        return
    parser.error("需要指定 --audit 或 --revise")


if __name__ == "__main__":
    main()
