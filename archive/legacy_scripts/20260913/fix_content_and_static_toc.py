from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, unescape

import win32com.client


SOURCE = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_原稿版式内容降重终稿.docx"
)
OUTPUT = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_内容检查目录修正版.docx"
)
REPORT = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\static_toc_report.json"
)


REPLACEMENTS = {
    "本设计旨在针对潮州地区的气候特点及大厦的具体使用功能，构建一套安全可靠、经济节能且环境舒适的空调系统解决方案。设计遵循\"分区施策、按需供给\"的原则，针对大空间如营业大厅、食堂等区域与高热密度区域如计算机房采用一次回风全空气系统，以保证空气品质与大风量调节；针对办公室、休息室等独立小空间则采用风机盘管加独立新风系统，以实现灵活的个性化控制。这种差异化的设计策略既满足了不同功能区域的特殊需求，又实现了能源的合理配置。":
        "方案确定时以舒适性、可靠性和运行能耗为主要控制目标。营业大厅、食堂、软件制作室和计算机房等空间面积较大或散热量集中，采用一次回风全空气系统，便于组织较大风量并稳定室内空气品质；办公室、休息室和管理用房等相对独立的小空间采用风机盘管加独立新风系统，可根据房间使用情况灵活调节，减少无效供冷[2,6,15-17]。这种系统组合兼顾集中处理效率和分区控制灵活性，符合公共建筑空调系统按需供给的设计思路[1,3]。",
    "本课题为潮州智联大厦空调工程设计，本项目的地点位于广东省潮州市，该建筑分为两期，一期建筑地上面积为，共四层，二期建筑地上面积为，共五层。一期建筑首层的房间类型有营业大厅，业务洽谈室，接待室，总经理室以及秘书室，二到三层相较于首层多了电化教研室，顶层为会议室。二期建筑首层的房间类型有会客室，办公室，董事长办公室，休息室，餐厅食堂，厨房，会客室，接待室以及一些放置物品设备的仓库，主要供员工用餐，二层的主要房间类型为软件制作室，办公室，休息厅总工办公室，三层的主要房间为软件制作室，办公室，档案室，四层的主要房间类型为软件制作室和办公室，顶层的房间类型为计算机房。":
        "本课题对象为位于广东省潮州市的潮州智联大厦。建筑分为两期：一期为地上四层，主要包括营业大厅、业务洽谈室、接待室、总经理室、秘书室、电化教研室和会议室；二期为地上五层，首层布置会客室、办公室、董事长办公室、休息室、餐厅食堂、厨房及辅助用房，二至四层以软件制作室、办公室、休息厅、总工办公室和档案室为主，顶层设置计算机房。由于各房间人员密度、设备散热和运行时段差异明显，空调系统设计需在满足室内环境要求的同时兼顾分区调节和运行管理[2,6,17]。",
    "依据相关文献[17 ]，空调设备、风管以及冷热水管的保冷与保温设计，旨在维持制冷、供热的生产能力以及输送能力，降低冷热能量损耗，实现能源节约。潮州智联大厦空调系统实施保温的主要目的在于提升能效、节约能源，同时减少排放，改善室内环境质量。":
        "空调设备、风管和冷热水管的绝热设计主要用于减少输送过程中的冷热量损失，并防止低温表面结露。潮州地区湿度较高，冷冻水管和低温风管若保温不连续，容易出现能量损失和凝露问题，因此保温层厚度、材料吸水率和施工密封性均需重点控制[3,5,7]。",
    "在施工过程中[18 ]，玻璃纤维棉安装简便，易于裁剪和成型，能够紧密贴合管道，确保保温效果的均匀性。同时，其较高的抗压缩强度和耐磨损性能，使保温层在长期使用中仍能维持良好状态。综合考量保温效果、经济性、环保性和施工便利性，玻璃纤维棉是潮州智联大厦空调水管保温的理想之选。通过这一设计，旨在为办公楼提供一个高效节能、环境友好的空调系统。":
        "施工阶段应保证保温材料与管壁贴合紧密，阀门、法兰、弯头和支吊架位置不得形成明显冷桥。玻璃纤维棉便于裁剪和包覆，适合复杂管段施工，但仍需通过外护层和防潮层保证长期使用效果[5]。综合保温性能、施工便利性和运行维护要求，该材料可满足本工程空调水管保温需求。",
    "表4-4。。": "表4-4。",
    "，,": "，",
}


def package_counts(path: Path) -> dict:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(name.startswith("word/media/") for name in names),
        "embeddings": sum(name.startswith("word/embeddings/") for name in names),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "document_xml_entries": names.count("word/document.xml"),
        "error_refs": xml.count("错误!未找到引用源"),
    }


def visible_text(paragraph_xml: str) -> str:
    chunks = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", paragraph_xml, flags=re.S)
    return unescape("".join(chunks))


def replace_paragraph_or_text(xml: str, old: str, new: str) -> tuple[str, bool]:
    replaced = xml.replace(escape(old), escape(new), 1)
    if replaced != xml:
        return replaced, True
    pattern = re.compile(r"<w:p(?:\s[^>]*)?>.*?</w:p>", flags=re.S)
    for match in pattern.finditer(xml):
        para = match.group(0)
        if visible_text(para) != old:
            continue
        if any(marker in para for marker in ("<w:object", "<w:drawing", "<w:tbl", "<m:oMath")):
            return xml, False
        ppr = re.search(r"(<w:pPr>.*?</w:pPr>)", para, flags=re.S)
        rpr = re.search(r"(<w:rPr>.*?</w:rPr>)", para, flags=re.S)
        new_para = f"<w:p>{ppr.group(1) if ppr else ''}<w:r>{rpr.group(1) if rpr else ''}<w:t>{escape(new)}</w:t></w:r></w:p>"
        return xml[:match.start()] + new_para + xml[match.end():], True
    return xml, False


def rewrite_docx_member(path: Path, member_name: str, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    temp_path = Path(temp_name)
    temp_path.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename == member_name:
                dst.writestr(item, data)
            else:
                dst.writestr(item, src.read(item.filename))
    temp_path.replace(path)


def clean_text(text: str) -> str:
    return text.replace("\r", "").replace("\x07", "").strip()


def classify_heading(text: str) -> int | None:
    if text in {"引言", "谢辞", "参考文献"}:
        return 1
    if re.match(r"^\d+\s*[\u4e00-\u9fffA-Za-z]", text):
        return 1
    if re.match(r"^\d+\.\d+\.\d+\s*[\u4e00-\u9fffA-Za-z]", text):
        return 3
    if re.match(r"^\d+\.\d+\s*[\u4e00-\u9fffA-Za-z]", text):
        return 2
    return None


def collect_heading_pages(path: Path) -> tuple[list[dict], int]:
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    headings: list[dict] = []
    try:
        doc = word.Documents.Open(str(path), ReadOnly=True, AddToRecentFiles=False, ConfirmConversions=False)
        body_seen = False
        for i in range(1, doc.Paragraphs.Count + 1):
            paragraph = doc.Paragraphs(i)
            text = clean_text(paragraph.Range.Text)
            if not body_seen:
                if text == "引言":
                    body_seen = True
                else:
                    continue
            level = classify_heading(text)
            if level is None:
                continue
            page = paragraph.Range.Information(3)  # wdActiveEndPageNumber
            headings.append({"text": text, "level": level, "page": int(page)})
        pages = int(doc.ComputeStatistics(2))
        doc.Close(False)
        return headings, pages
    finally:
        word.Quit()


def make_toc_paragraph(text: str, level: int, page: int) -> str:
    font_size = 28 if level == 1 else 24
    indent = 0 if level == 1 else 420 if level == 2 else 840
    return (
        f'<w:p><w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9072"/></w:tabs>'
        f'<w:spacing w:before="80" w:line="240" w:lineRule="auto"/>'
        f'<w:ind w:left="{indent}"/>'
        f'<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体" w:cs="Times New Roman"/>'
        f'<w:sz w:val="{font_size}"/><w:szCs w:val="{font_size}"/></w:rPr></w:pPr>'
        f'<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体" w:cs="Times New Roman"/>'
        f'<w:sz w:val="{font_size}"/><w:szCs w:val="{font_size}"/></w:rPr><w:t>{escape(text)}</w:t></w:r>'
        f'<w:r><w:tab/></w:r>'
        f'<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'
        f'<w:sz w:val="{font_size}"/><w:szCs w:val="{font_size}"/></w:rPr><w:t>{page}</w:t></w:r></w:p>'
    )


def replace_toc_sdt(xml: str, headings: list[dict]) -> tuple[str, int]:
    marker = "<w:t>目录</w:t>"
    marker_pos = xml.find(marker)
    if marker_pos < 0:
        raise RuntimeError("document.xml 中未找到目录标题")
    sdt_start = xml.rfind("<w:sdt", 0, marker_pos)
    sdt_end = xml.find("</w:sdt>", marker_pos)
    if sdt_start < 0 or sdt_end < 0:
        raise RuntimeError("未找到目录内容控件范围")
    sdt_end += len("</w:sdt>")
    title = (
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="320" w:after="180"/>'
        '<w:rPr><w:rFonts w:ascii="黑体" w:hAnsi="黑体" w:eastAsia="黑体" w:cs="黑体"/>'
        '<w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:pPr>'
        '<w:r><w:rPr><w:rFonts w:ascii="黑体" w:hAnsi="黑体" w:eastAsia="黑体" w:cs="黑体"/>'
        '<w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr><w:t>目录</w:t></w:r></w:p>'
    )
    toc_xml = title + "".join(make_toc_paragraph(item["text"], item["level"], item["page"]) for item in headings)
    return xml[:sdt_start] + toc_xml + xml[sdt_end:], len(headings)


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(SOURCE)

    with zipfile.ZipFile(OUTPUT, "r") as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    replacements_applied = 0
    for old, new in REPLACEMENTS.items():
        xml, applied = replace_paragraph_or_text(xml, old, new)
        replacements_applied += int(applied)
    rewrite_docx_member(OUTPUT, "word/document.xml", xml.encode("utf-8"))

    headings, pages = collect_heading_pages(OUTPUT)
    with zipfile.ZipFile(OUTPUT, "r") as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    xml, toc_entries = replace_toc_sdt(xml, headings)
    rewrite_docx_member(OUTPUT, "word/document.xml", xml.encode("utf-8"))

    after = package_counts(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "replacements_applied": replacements_applied,
        "pages_from_word": pages,
        "toc_entries": toc_entries,
        "first_toc_entries": headings[:10],
        "last_toc_entries": headings[-5:],
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
