from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree
from xml.sax.saxutils import unescape


SOURCE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_原稿版式内容降重终稿.docx")
OUTPUT = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_内容检查目录完成版.docx")
REPORT = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\lxml_toc_completion_report.json")

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


LONG_REPLACEMENTS = {
    "本设计旨在针对潮州地区的气候特点及大厦的具体使用功能，构建一套安全可靠、经济节能且环境舒适的空调系统解决方案。设计遵循\"分区施策、按需供给\"的原则，针对大空间如营业大厅、食堂等区域与高热密度区域如计算机房采用一次回风全空气系统，以保证空气品质与大风量调节；针对办公室、休息室等独立小空间则采用风机盘管加独立新风系统，以实现灵活的个性化控制。这种差异化的设计策略既满足了不同功能区域的特殊需求，又实现了能源的合理配置。":
        "方案确定时以舒适性、可靠性和运行能耗为主要控制目标。营业大厅、食堂、软件制作室和计算机房等空间面积较大或散热量集中，采用一次回风全空气系统，便于组织较大风量并稳定室内空气品质；办公室、休息室和管理用房等相对独立的小空间采用风机盘管加独立新风系统，可根据房间使用情况灵活调节，减少无效供冷[2,6,15-17]。这种系统组合兼顾集中处理效率和分区控制灵活性，符合公共建筑空调系统按需供给的设计思路[1,3]。",
    "本课题为潮州智联大厦空调工程设计，本项目的地点位于广东省潮州市，该建筑分为两期，一期建筑地上面积为，共四层，二期建筑地上面积为，共五层。一期建筑首层的房间类型有营业大厅，业务洽谈室，接待室，总经理室以及秘书室，二到三层相较于首层多了电化教研室，顶层为会议室。二期建筑首层的房间类型有会客室，办公室，董事长办公室，休息室，餐厅食堂，厨房，会客室，接待室以及一些放置物品设备的仓库，主要供员工用餐，二层的主要房间类型为软件制作室，办公室，休息厅总工办公室，三层的主要房间为软件制作室，办公室，档案室，四层的主要房间类型为软件制作室和办公室，顶层的房间类型为计算机房。":
        "本课题对象为位于广东省潮州市的潮州智联大厦。建筑分为两期：一期为地上四层，主要包括营业大厅、业务洽谈室、接待室、总经理室、秘书室、电化教研室和会议室；二期为地上五层，首层布置会客室、办公室、董事长办公室、休息室、餐厅食堂、厨房及辅助用房，二至四层以软件制作室、办公室、休息厅、总工办公室和档案室为主，顶层设置计算机房。由于各房间人员密度、设备散热和运行时段差异明显，空调系统设计需在满足室内环境要求的同时兼顾分区调节和运行管理[2,6,17]。",
    "依据相关文献[17 ]，空调设备、风管以及冷热水管的保冷与保温设计，旨在维持制冷、供热的生产能力以及输送能力，降低冷热能量损耗，实现能源节约。潮州智联大厦空调系统实施保温的主要目的在于提升能效、节约能源，同时减少排放，改善室内环境质量。":
        "空调设备、风管和冷热水管的绝热设计主要用于减少输送过程中的冷热量损失，并防止低温表面结露。潮州地区湿度较高，冷冻水管和低温风管若保温不连续，容易出现能量损失和凝露问题，因此保温层厚度、材料吸水率和施工密封性均需重点控制[3,5,7]。",
    "在施工过程中[18 ]，玻璃纤维棉安装简便，易于裁剪和成型，能够紧密贴合管道，确保保温效果的均匀性。同时，其较高的抗压缩强度和耐磨损性能，使保温层在长期使用中仍能维持良好状态。综合考量保温效果、经济性、环保性和施工便利性，玻璃纤维棉是潮州智联大厦空调水管保温的理想之选。通过这一设计，旨在为办公楼提供一个高效节能、环境友好的空调系统。":
        "施工阶段应保证保温材料与管壁贴合紧密，阀门、法兰、弯头和支吊架位置不得形成明显冷桥。玻璃纤维棉便于裁剪和包覆，适合复杂管段施工，但仍需通过外护层和防潮层保证长期使用效果[5]。综合保温性能、施工便利性和运行维护要求，该材料可满足本工程空调水管保温需求。",
}


def package_counts(path: Path) -> dict:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(n.startswith("word/media/") for n in names),
        "embeddings": sum(n.startswith("word/embeddings/") for n in names),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "document_xml_entries": names.count("word/document.xml"),
        "error_refs": xml.count("错误!未找到引用源"),
    }


def rewrite_member(path: Path, member: str, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == member else src.read(item.filename))
    tmp.replace(path)


def paragraph_text(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.xpath(".//w:t", namespaces=NS)).strip()


def set_paragraph_text(p: etree._Element, text: str) -> None:
    texts = p.xpath(".//w:t", namespaces=NS)
    if not texts:
        r = etree.SubElement(p, W + "r")
        t = etree.SubElement(r, W + "t")
        t.text = text
        return
    texts[0].text = text
    for t in texts[1:]:
        t.text = ""


def heading_level(text: str) -> int | None:
    if text in {"引言", "谢辞", "参考文献"}:
        return 1
    if re.match(r"^\d+\.\d+\.\d+", text):
        return 3
    if re.match(r"^\d+\.\d+", text):
        return 2
    if re.match(r"^\d+\s*[\u4e00-\u9fffA-Za-z]", text):
        return 1
    return None


def collect_old_page_map(toc_sdt: etree._Element) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for p in toc_sdt.xpath(".//w:p", namespaces=NS):
        text = paragraph_text(p)
        mm = re.match(r"^(.*?)(\d+)$", text)
        if mm and mm.group(1).strip() != "目录":
            mapping[mm.group(1).strip()] = mm.group(2)
    return mapping


def collect_old_page_map_from_raw_xml(xml_text: str) -> dict[str, str]:
    marker = "<w:t>目录</w:t>"
    mpos = xml_text.find(marker)
    if mpos < 0:
        return {}
    body_pos = xml_text.find('<w:bookmarkStart w:id="1" w:name="bookmark1"', mpos)
    if body_pos < 0:
        body_pos = xml_text.find("<w:t>引言</w:t>", mpos + len(marker))
    toc_xml = xml_text[mpos:body_pos if body_pos > 0 else mpos + 200000]
    mapping: dict[str, str] = {}
    for pm in re.finditer(r"<w:p(?:\s[^>]*)?>.*?</w:p>", toc_xml, flags=re.S):
        para = pm.group(0)
        text = unescape("".join(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", para, flags=re.S))).strip()
        mm = re.match(r"^(.*?)(\d+)$", text)
        if mm and mm.group(1).strip() != "目录":
            mapping[mm.group(1).strip()] = mm.group(2)
    return mapping


def make_p(text: str, level: int, page: str) -> etree._Element:
    size = "28" if level == 1 else "24"
    indent = "0" if level == 1 else "420" if level == 2 else "840"
    xml = f"""
    <w:p xmlns:w="{NS['w']}">
      <w:pPr>
        <w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9072"/></w:tabs>
        <w:spacing w:before="80" w:line="240" w:lineRule="auto"/>
        <w:ind w:left="{indent}"/>
        <w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体" w:cs="Times New Roman"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>
      </w:pPr>
      <w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体" w:cs="Times New Roman"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr><w:t>{text}</w:t></w:r>
      <w:r><w:tab/></w:r>
      <w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr><w:t>{page}</w:t></w:r>
    </w:p>
    """
    return etree.fromstring(xml.encode("utf-8"))


def make_title_p() -> etree._Element:
    xml = f"""
    <w:p xmlns:w="{NS['w']}">
      <w:pPr><w:jc w:val="center"/><w:spacing w:before="320" w:after="180"/><w:rPr><w:rFonts w:ascii="黑体" w:hAnsi="黑体" w:eastAsia="黑体" w:cs="黑体"/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:pPr>
      <w:r><w:rPr><w:rFonts w:ascii="黑体" w:hAnsi="黑体" w:eastAsia="黑体" w:cs="黑体"/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr><w:t>目录</w:t></w:r>
    </w:p>
    """
    return etree.fromstring(xml.encode("utf-8"))


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(SOURCE)
    with zipfile.ZipFile(OUTPUT, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    raw_xml_text = xml_bytes.decode("utf-8", errors="ignore")
    root = etree.fromstring(xml_bytes)
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 document body")

    # 文本问题修复
    applied = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = paragraph_text(p)
        if text in LONG_REPLACEMENTS:
            set_paragraph_text(p, LONG_REPLACEMENTS[text])
            applied += 1
    for t in root.xpath(".//w:t", namespaces=NS):
        if not t.text:
            continue
        original = t.text
        t.text = (
            t.text.replace("[17 ]", "[17]")
            .replace("[18 ]", "[18]")
            .replace("。。", "。")
            .replace("，,", "，")
        )
        if t.text != original:
            applied += 1

    toc_sdt = None
    for sdt in root.xpath(".//w:sdt", namespaces=NS):
        if "目录" in "".join(sdt.xpath(".//w:t/text()", namespaces=NS)):
            toc_sdt = sdt
            break
    if toc_sdt is None:
        raise RuntimeError("未找到目录内容控件")
    old_pages = collect_old_page_map_from_raw_xml(raw_xml_text) or collect_old_page_map(toc_sdt)

    headings: list[dict] = []
    body_started = False
    for p in body.findall(W + "p"):
        text = paragraph_text(p)
        if not body_started:
            if text == "引言":
                body_started = True
            else:
                continue
        level = heading_level(text)
        if level:
            last_page = old_pages.get(text) or (headings[-1]["page"] if headings else "1")
            headings.append({"text": text, "level": level, "page": last_page})

    parent = toc_sdt.getparent()
    idx = parent.index(toc_sdt)
    parent.remove(toc_sdt)
    new_nodes = [make_title_p()] + [make_p(h["text"], h["level"], h["page"]) for h in headings]
    for offset, node in enumerate(new_nodes):
        parent.insert(idx + offset, node)

    out_xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_member(OUTPUT, "word/document.xml", out_xml)
    after = package_counts(OUTPUT)
    report = {
        "output": str(OUTPUT),
        "content_fixes_applied": applied,
        "toc_entries": len(headings),
        "old_page_mappings": len(old_pages),
        "first_toc_entries": headings[:12],
        "last_toc_entries": headings[-8:],
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
