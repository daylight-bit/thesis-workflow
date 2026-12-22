from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import zipfile
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape


DEFAULT_SOURCE = Path(r"F:\Downloads\（重要）潮州智联大厦空调工程设计说明书第一版.docx")
DEFAULT_OUTPUT = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_ooxml_revision\潮州智联大厦空调工程设计_原稿版式安全修订版.docx"
)

TEXT_REPLACEMENTS = {
    "本设计旨在针对潮州地区的气候特点及大厦的具体使用功能，构建一套安全可靠、经济节能且环境舒适的空调系统解决方案。":
        "本设计以项目所在地气象条件和大厦实际使用功能为基础，形成兼顾舒适性、可靠性和运行经济性的空调系统方案。",
    "此外，本设计对办公楼的风管与水管进行了合理规划，结合潮州的气候特点及特定环境因素，风管与水管均采取了保温、保冷及防潮措施":
        "本设计同时对办公楼风管与水管进行规划，结合当地湿热气候和运行环境，对管道采取绝热和防潮措施",
    "通过这一系列综合性的设计措施，本项目不仅能够满足当前的使用需求，还为未来的维护管理和能效提升奠定了良好基础，为同类气候区办公建筑的空调设计提供了有价值的参考范例。":
        "上述措施能够满足建筑当前使用需求，也为后期维护管理和能效提升提供基础，对同类气候区办公建筑空调设计具有参考价值。",
    "在具体实施过程中，注重每一个细节的优化，从系统形式的选择到设备的配置，从气流组织的模拟到管道的布置，都经过了反复的选择和优化。":
        "后续设计围绕系统形式、设备配置、气流组织模拟和管道布置逐项校核，减少方案选择中的随意性。",
}

CITATION_REPLACEMENTS = {
    "经详细计算，一期冷负荷为307.87kW": "经详细计算，一期冷负荷为307.87kW[1-3,7-8]",
    "设计遵循&quot;分区施策、按需供给&quot;的原则": "设计遵循&quot;分区施策、按需供给&quot;的原则[2,7-8,15-17]",
    "为确保室内环境品质，本设计特别利用Fluent软件": "为确保室内环境品质，本设计特别利用Fluent软件[10-11,15]",
    "在冷热源选择上，通过对比风冷热泵": "在冷热源选择上，通过对比风冷热泵[1-2,7-8,15-16]",
}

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


def _count_parts(path: Path) -> dict:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
    }


def _replace_text_across_runs(xml: str, old: str, new: str) -> tuple[str, int]:
    old_xml = "".join(f"<w:t>{escape(ch)}</w:t>" for ch in old)
    new_xml = f"<w:t>{escape(new)}</w:t>"
    replaced = xml.replace(old_xml, new_xml)
    count = 1 if replaced != xml else 0
    if count:
        return replaced, count
    # 兜底：WPS 常把一段文本放在同一个 w:t 中。
    replaced = xml.replace(escape(old), escape(new))
    return replaced, 1 if replaced != xml else 0


def _replace_existing_references(xml: str) -> tuple[str, int]:
    marker = "<w:t>参考文献</w:t>"
    # 文档中至少有三处“参考文献”：目录、正文引用附近、正文参考文献标题。
    # 这里必须使用最后一处，避免把参考文献条目插进目录的段落属性中。
    start = xml.rfind(marker)
    if start < 0:
        return xml, 0
    heading_end = xml.find("</w:p>", start)
    if heading_end < 0:
        return xml, 0
    heading_end += len("</w:p>")

    sectpr_pos = xml.find("<w:sectPr", heading_end)
    if sectpr_pos < 0:
        return xml, 0
    replace_end = sectpr_pos

    first_ref_start = xml.find("<w:p", heading_end, replace_end)
    first_ref_end = xml.find("</w:p>", first_ref_start)
    if first_ref_start < 0 or first_ref_end < 0:
        return xml, 0
    first_ref_para = xml[first_ref_start:first_ref_end + len("</w:p>")]

    ppr_match = re.search(r"(<w:pPr>.*?</w:pPr>)", first_ref_para, flags=re.S)
    rpr_match = re.search(r"(<w:rPr>.*?</w:rPr>)", first_ref_para, flags=re.S)
    ppr = ppr_match.group(1) if ppr_match else ""
    rpr = rpr_match.group(1) if rpr_match else '<w:rPr><w:color w:val="000000"/><w:sz w:val="24"/></w:rPr>'
    # 原稿参考文献使用自动编号。这里写入显式 [n] 条目，需去掉自动编号属性，避免显示重复编号。
    ppr = re.sub(r"<w:numPr>.*?</w:numPr>", "", ppr, flags=re.S)

    reference_xml = "".join(
        f'<w:p>{ppr}<w:r>{rpr}<w:t>{escape(ref)}</w:t></w:r></w:p>'
        for ref in REFERENCES
    )
    return xml[:heading_end] + reference_xml + xml[replace_end:], len(REFERENCES)


def _rewrite_docx_member(path: Path, member_name: str, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    # Windows 下 mkstemp 返回的句柄必须先关闭，否则后续删除/替换会被占用。
    os.close(fd)
    Path(temp_name).unlink(missing_ok=True)
    temp_path = Path(temp_name)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename == member_name:
                dst.writestr(item, data)
            else:
                dst.writestr(item, src.read(item.filename))
    temp_path.replace(path)


def revise(source: Path, output: Path) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, output)
    before = _count_parts(source)
    with zipfile.ZipFile(output, "r") as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    text_changes = 0
    for old, new in TEXT_REPLACEMENTS.items():
        xml, count = _replace_text_across_runs(xml, old, new)
        text_changes += count
    citation_changes = 0
    for old, new in CITATION_REPLACEMENTS.items():
        if new in xml:
            continue
        replaced = xml.replace(old, new, 1)
        if replaced != xml:
            citation_changes += 1
            xml = replaced
    xml, ref_count = _replace_existing_references(xml)
    _rewrite_docx_member(output, "word/document.xml", xml.encode("utf-8"))
    after = _count_parts(output)
    return {
        "output": str(output),
        "text_changes": text_changes,
        "citation_changes": citation_changes,
        "reference_replacements": ref_count,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    print(json.dumps(revise(Path(args.source), Path(args.output)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
