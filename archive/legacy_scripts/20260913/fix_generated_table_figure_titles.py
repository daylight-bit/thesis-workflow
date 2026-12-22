from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\generated_table_figure_titles_report.json"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


TITLE_REPLACEMENTS = {
    "图4-2 一期2001电化教研室风机盘管+新风系统夏季空气过程将房间空气状态的参数列于表4-3中：":
        "图4-2 一期2001电化教研室风机盘管加新风系统夏季空气处理焓湿图",
    "表5-5 二层新风汇总表": "表4-6 一期二层新风量汇总表",
    "表4-6 SKDT-010新风机的设备参数": "表4-7 SKDT-010新风机组设备参数",
    "图5-5 测送下回温度云图": "图5-5 侧送下回温度云图",
    "图5-7 测送下回速度云图": "图5-7 侧送下回速度云图",
    "图5-8 测送下回速度矢量图": "图5-8 侧送下回速度矢量图",
    "图5-9 测送下回入口迹线图": "图5-9 侧送下回入口迹线图",
    "表6-1 2003房间送风系统设计计算表": "表6-2 2003营业大厅送风系统设计计算表",
    "表6-2 2003营业大厅送风管系统校核计算表": "表6-3 2003营业大厅送风管系统校核计算表",
    "表6-3 一期二层东侧新风系统校核计算表": "表6-4 一期二层东侧新风系统校核计算表",
    "表6-3 一期二层西侧新风系统校核计算表": "表6-5 一期二层西侧新风系统校核计算表",
    "表7-2 冷凝水管管径规范表[7]": "表7-3 冷凝水管管径选用表[7]",
    "图8-1 二期四厨房的位置图": "图8-1 二期四层厨房位置示意图",
    "表9-3 膨胀水箱参数": "表9-5 膨胀水箱参数",
    "表12-5 三种方案总投资分析": "表12-6 三种冷热源方案总投资分析",
}

BODY_REPLACEMENTS = {
    "把结果列在表2-10中": "把结果列在表2-5中",
    "将房间相关参数列在表5-3：": "将房间相关参数列在表5-3中：",
    "以2001营业大厅为例": "以2003营业大厅为例",
    "4004房间散流器": "2003房间散流器",
    "下表4-6中详细展示": "下表4-7中详细展示",
    "分区一的新风冷负荷计算结果": "分区一的新风量及新风冷负荷计算结果",
    "见文章附录表6": "见附录中新风机组选型表",
    "下表7-1，7-2中": "下表7-1、表7-2中",
    "根据文献[30]": "根据文献[15-16]",
    "分析[30]": "分析[15-16]",
    "[30]": "[15-16]",
}


def counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for n in names if n.startswith("word/media/")),
        "embeddings": sum(1 for n in names if n.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables_xml": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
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


def text_of(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.xpath(".//w:t", namespaces=NS)).strip()


def set_text_preserve_first_run(p: etree._Element, new_text: str) -> None:
    texts = p.xpath(".//w:t", namespaces=NS)
    if not texts:
        r = etree.SubElement(p, W + "r")
        etree.SubElement(r, W + "t").text = new_text
        return
    texts[0].text = new_text
    for t in texts[1:]:
        t.text = ""


def replace_in_paragraph_text(p: etree._Element, replacements: dict[str, str]) -> int:
    text = text_of(p)
    new = text
    for old, repl in replacements.items():
        new = new.replace(old, repl)
    if new == text:
        return 0
    set_text_preserve_first_run(p, new)
    return 1


def collect_titles(root: etree._Element) -> list[str]:
    titles = []
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p).replace("−", "-").replace("－", "-")
        if re.match(r"^[图表]\s*\d+\s*-\s*\d+", text):
            titles.append(text)
    return titles


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    title_changes = []
    body_changes = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p).replace("−", "-").replace("－", "-")
        if text in TITLE_REPLACEMENTS:
            set_text_preserve_first_run(p, TITLE_REPLACEMENTS[text])
            title_changes.append({"old": text, "new": TITLE_REPLACEMENTS[text]})
            continue
        body_changes += replace_in_paragraph_text(p, BODY_REPLACEMENTS)
    rewrite_member(DOCX, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))
    with zipfile.ZipFile(DOCX) as z:
        final_root = etree.fromstring(z.read("word/document.xml"))
    titles = collect_titles(final_root)
    duplicates = sorted({t.split(" ", 1)[0] for t in titles if sum(1 for x in titles if x.split(" ", 1)[0] == t.split(" ", 1)[0]) > 1})
    report = {
        "docx": str(DOCX),
        "title_changes": title_changes,
        "body_paragraphs_changed": body_changes,
        "title_count": len(titles),
        "duplicate_numbers_after": duplicates,
        "titles_after": titles,
        "package_before": before,
        "package_after": counts(DOCX),
        "package_counts_preserved": before == counts(DOCX),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
