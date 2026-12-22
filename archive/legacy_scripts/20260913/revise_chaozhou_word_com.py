from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


DEFAULT_SOURCE = Path(r"F:\Downloads\（重要）潮州智联大厦空调工程设计说明书第一版.docx")
DEFAULT_OUTPUT = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_word_com_revision\潮州智联大厦空调工程设计_原稿版式修订版.docx"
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

REPLACEMENTS = {
    "本设计旨在针对潮州地区的气候特点及大厦的具体使用功能，构建一套安全可靠、经济节能且环境舒适的空调系统解决方案。": "本设计以项目所在地气象条件和大厦实际使用功能为基础，形成兼顾舒适性、可靠性和运行经济性的空调系统方案。",
    "此外，本设计对办公楼的风管与水管进行了合理规划，结合潮州的气候特点及特定环境因素，风管与水管均采取了保温、保冷及防潮措施": "本设计同时对办公楼风管与水管进行规划，结合当地湿热气候和运行环境，对管道采取绝热和防潮措施",
    "通过这一系列综合性的设计措施，本项目不仅能够满足当前的使用需求，还为未来的维护管理和能效提升奠定了良好基础，为同类气候区办公建筑的空调设计提供了有价值的参考范例。": "上述措施能够满足建筑当前使用需求，也为后期维护管理和能效提升提供基础，对同类气候区办公建筑空调设计具有参考价值。",
    "在具体实施过程中，注重每一个细节的优化，从系统形式的选择到设备的配置，从气流组织的模拟到管道的布置，都经过了反复的选择和优化。": "后续设计围绕系统形式、设备配置、气流组织模拟和管道布置逐项校核，减少方案选择中的随意性。",
    "本毕业设计以潮州智联大厦为研究对象，对其空调系统进行了全面而深入的分析与设计。": "本毕业设计以潮州智联大厦为对象，完成了空调系统方案、设备选型、气流组织和冷热源经济性等内容的综合设计。",
}

CITATION_INSERTS = {
    "经详细计算，一期冷负荷为307.87kW": "经详细计算，一期冷负荷为307.87kW",
    "设计遵循\"分区施策、按需供给\"的原则": "设计遵循\"分区施策、按需供给\"的原则",
    "为确保室内环境品质，本设计特别利用Fluent软件": "为确保室内环境品质，本设计特别利用Fluent软件",
    "在冷热源选择上，通过对比风冷热泵": "在冷热源选择上，通过对比风冷热泵",
}


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _count_package_parts(path: Path) -> dict:
    import zipfile

    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
    }


def _set_range_plain_black(rng) -> None:
    rng.Font.Italic = False
    rng.Font.Underline = 0
    rng.Font.Color = 0
    rng.HighlightColorIndex = 0


def _replace_text_keep_format(doc, old: str, new: str) -> bool:
    find = doc.Content.Find
    find.ClearFormatting()
    find.Replacement.ClearFormatting()
    find.Text = old
    find.Replacement.Text = new
    find.Forward = True
    find.Wrap = 1
    find.Format = False
    find.MatchCase = False
    find.MatchWholeWord = False
    find.MatchWildcards = False
    return bool(find.Execute(Replace=2))


def _append_citation_after_phrase(doc, phrase: str, citation: str) -> bool:
    rng = doc.Content
    find = rng.Find
    find.ClearFormatting()
    find.Text = phrase
    find.Forward = True
    find.Wrap = 0
    if not find.Execute():
        return False
    para_text = rng.Paragraphs(1).Range.Text
    if citation in para_text:
        return False
    insert_at = rng.Paragraphs(1).Range
    insert_at.End = insert_at.End - 1
    insert_at.Collapse(0)
    insert_at.InsertBefore(citation)
    _set_range_plain_black(insert_at)
    return True


def _replace_references(doc) -> int:
    paragraphs = doc.Paragraphs
    ref_idx = 0
    for idx in range(1, paragraphs.Count + 1):
        if paragraphs(idx).Range.Text.replace("\r", "").strip() == "参考文献":
            ref_idx = idx
            break
    if not ref_idx:
        raise RuntimeError("reference heading not found")
    end_idx = paragraphs.Count + 1
    for idx in range(ref_idx + 1, paragraphs.Count + 1):
        text = paragraphs(idx).Range.Text.replace("\r", "").strip()
        if text in {"附录", "谢辞"}:
            end_idx = idx
            break
    current_count = max(0, end_idx - ref_idx - 1)
    for offset, ref in enumerate(REFERENCES, start=1):
        target_idx = ref_idx + offset
        if offset <= current_count:
            paragraphs(target_idx).Range.Text = ref + "\r"
        else:
            insert_rng = paragraphs(end_idx).Range if end_idx <= paragraphs.Count else doc.Content
            insert_rng.Collapse(1)
            insert_rng.InsertBefore(ref + "\r")
            end_idx += 1
    for offset in range(len(REFERENCES) + 1, current_count + 1):
        paragraphs(ref_idx + offset).Range.Text = "\r"
    return len(REFERENCES)


def _rewrite_toc(doc) -> dict:
    paragraphs = doc.Paragraphs
    toc_idx = 0
    body_idx = 0
    for idx in range(1, paragraphs.Count + 1):
        text = paragraphs(idx).Range.Text.replace("\r", "").strip()
        if not toc_idx and _compact(text) == "目录":
            toc_idx = idx
        if text == "引言":
            body_idx = idx
            break
    if not toc_idx or not body_idx:
        return {"available": False, "reason": "toc_or_body_not_found"}
    entries = [
        "引言........................................................................................................1",
        "1工程简介.................................................................................................2",
        "2负荷计算.................................................................................................4",
        "3空调系统方案.........................................................................................15",
        "4空气处理过程计算和设备选型.................................................................16",
        "5气流组织设计计算及校核.....................................................................21",
        "6空调风系统设计及水力计算.....................................................................32",
        "7空调水系统设计及水力计算.....................................................................37",
        "8洗手间排风量计算.................................................................................42",
        "9冷热源系统的设计.................................................................................43",
        "10空调系统的消音、保温与减振.............................................................46",
        "11空调系统自动化设计.............................................................................47",
        "12空调冷热源的经济性分析.....................................................................48",
        "结论........................................................................................................51",
        "参考文献................................................................................................52",
    ]
    toc_lines = [
        idx for idx in range(toc_idx + 1, body_idx)
        if paragraphs(idx).Range.Text.replace("\r", "").strip()
    ]
    for i, entry in enumerate(entries):
        if i < len(toc_lines):
            paragraphs(toc_lines[i]).Range.Text = entry + "\r"
    for idx in toc_lines[len(entries):]:
        paragraphs(idx).Range.Text = "\r"
    return {"available": True, "entry_count": min(len(entries), len(toc_lines))}


def revise(source: Path, output: Path) -> dict:
    import win32com.client  # type: ignore

    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, output)
    before = _count_package_parts(source)
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    changed = 0
    citations = 0
    try:
        doc = word.Documents.Open(str(output))
        try:
            for old, new in REPLACEMENTS.items():
                if _replace_text_keep_format(doc, old, new):
                    changed += 1
            citation_pairs = [
                ("经详细计算，一期冷负荷为307.87kW", "[1-3,7-8]"),
                ("设计遵循\"分区施策、按需供给\"的原则", "[2,7-8,15-17]"),
                ("为确保室内环境品质，本设计特别利用Fluent软件", "[10-11,15]"),
                ("在冷热源选择上，通过对比风冷热泵", "[1-2,7-8,15-16]"),
            ]
            for phrase, cite in citation_pairs:
                if _append_citation_after_phrase(doc, phrase, cite):
                    citations += 1
            ref_count = _replace_references(doc)
            toc = _rewrite_toc(doc)
            doc.Save()
        finally:
            doc.Close(False)
    finally:
        word.Quit()
    after = _count_package_parts(output)
    return {
        "output": str(output),
        "text_replacements": changed,
        "citations_inserted": citations,
        "reference_count": ref_count,
        "toc": toc,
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
