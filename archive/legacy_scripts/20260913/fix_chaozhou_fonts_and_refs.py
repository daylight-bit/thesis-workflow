from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_preserve_layout_revision\潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\font_reference_fix_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "paragraphs_xml": xml.count("<w:p"),
        "tables_xml": xml.count("<w:tbl>"),
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
    }


def rewrite_member(path: Path, member: str, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == member else src.read(item.filename))
    tmp.replace(path)


def load_root(path: Path) -> etree._Element:
    with zipfile.ZipFile(path) as zf:
        return etree.fromstring(zf.read("word/document.xml"))


def save_root(path: Path, root: etree._Element) -> None:
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_member(path, "word/document.xml", data)


def child(parent: etree._Element, local: str) -> etree._Element | None:
    return parent.find(W + local)


def ensure_child(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = child(parent, local)
    if found is not None:
        return found
    elem = etree.Element(W + local)
    if before:
        before_tag = W + before
        for index, item in enumerate(parent):
            if item.tag == before_tag:
                parent.insert(index, elem)
                return elem
    parent.append(elem)
    return elem


def remove_children(parent: etree._Element, local: str) -> None:
    tag = W + local
    for item in list(parent):
        if item.tag == tag:
            parent.remove(item)


def ppr(p: etree._Element) -> etree._Element:
    return ensure_child(p, "pPr", before="r")


def rpr(r: etree._Element) -> etree._Element:
    return ensure_child(r, "rPr", before="t")


def set_spacing(p: etree._Element, line: str = "400", rule: str = "exact", before: str | None = None, after: str | None = None) -> None:
    props = ppr(p)
    spacing = ensure_child(props, "spacing")
    spacing.set(W + "line", line)
    spacing.set(W + "lineRule", rule)
    if before is not None:
        spacing.set(W + "before", before)
    if after is not None:
        spacing.set(W + "after", after)


def set_indent(p: etree._Element, first_line: str | None = None, left: str | None = None, hanging: str | None = None) -> None:
    props = ppr(p)
    ind = ensure_child(props, "ind")
    for attr in ("firstLine", "firstLineChars", "left", "leftChars", "hanging", "hangingChars"):
        ind.attrib.pop(W + attr, None)
    if first_line is not None:
        ind.set(W + "firstLine", first_line)
    if left is not None:
        ind.set(W + "left", left)
    if hanging is not None:
        ind.set(W + "hanging", hanging)


def set_jc(p: etree._Element, val: str | None) -> None:
    props = ppr(p)
    remove_children(props, "jc")
    if val:
        jc = etree.Element(W + "jc")
        jc.set(W + "val", val)
        props.append(jc)


def set_run_font(run: etree._Element, east_asia: str, ascii_font: str, size: str, bold: bool | None = None) -> None:
    # 只处理真实文本 run，避免影响公式对象和图片对象。
    if not run.xpath(".//w:t", namespaces=NS):
        return
    props = rpr(run)
    remove_children(props, "rFonts")
    rf = etree.Element(W + "rFonts")
    rf.set(W + "eastAsia", east_asia)
    rf.set(W + "ascii", ascii_font)
    rf.set(W + "hAnsi", ascii_font)
    rf.set(W + "cs", ascii_font)
    props.insert(0, rf)
    for name in ("sz", "szCs"):
        remove_children(props, name)
        sz = etree.Element(W + name)
        sz.set(W + "val", size)
        props.append(sz)
    remove_children(props, "b")
    remove_children(props, "bCs")
    if bold:
        props.append(etree.Element(W + "b"))
        props.append(etree.Element(W + "bCs"))


def set_runs_font(p: etree._Element, east_asia: str, ascii_font: str, size: str, bold: bool | None = None) -> int:
    count = 0
    for run in p.xpath(".//w:r", namespaces=NS):
        if run.xpath(".//w:t", namespaces=NS):
            set_run_font(run, east_asia, ascii_font, size, bold)
            count += 1
    return count


def set_outline_level(p: etree._Element, level: int | None) -> None:
    props = ppr(p)
    remove_children(props, "outlineLvl")
    if level is not None:
        ol = etree.Element(W + "outlineLvl")
        ol.set(W + "val", str(level - 1))
        props.append(ol)


def remove_numbering(p: etree._Element) -> None:
    props = ppr(p)
    remove_children(props, "numPr")
    remove_children(props, "pStyle")


def heading_level(p: etree._Element, text: str) -> int | None:
    ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
    if ol is not None and ol.get(W + "val") in {"0", "1", "2"}:
        return int(ol.get(W + "val")) + 1
    if text in {"引言", "结论", "参考文献"}:
        return 1
    if re.match(r"^\d+\.\d+\.\d+\S*", text):
        return 3
    if re.match(r"^\d+\.\d+\S*", text):
        return 2
    if re.match(r"^\d+\s*\S+", text) and len(text) < 40:
        return 1
    return None


def is_caption(text: str) -> bool:
    return bool(re.match(r"^(图|表)\d+(?:-\d+)?\s+\S+", text))


def set_superscript_for_all_split_citations(root: etree._Element) -> int:
    changed = 0
    in_refs = False
    for p in root.xpath(".//w:p", namespaces=NS):
        if text_of(p) == "参考文献":
            in_refs = True
            continue
        if in_refs:
            continue
        runs = p.xpath("./w:r", namespaces=NS)
        non_empty = [(idx, text_of(run)) for idx, run in enumerate(runs) if text_of(run)]
        i = 0
        while i <= len(non_empty) - 3:
            left_i, left = non_empty[i]
            num_i, num = non_empty[i + 1]
            right_i, right = non_empty[i + 2]
            if left == "[" and re.fullmatch(r"\d+(?:[-,]\d+)*", num) and right == "]":
                for idx in (left_i, num_i, right_i):
                    props = rpr(runs[idx])
                    remove_children(props, "vertAlign")
                    va = etree.Element(W + "vertAlign")
                    va.set(W + "val", "superscript")
                    props.append(va)
                changed += 1
                i += 3
            else:
                i += 1
    return changed


def normalize_reference_numbering(root: etree._Element) -> int:
    in_refs = False
    changed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if text == "参考文献":
            in_refs = True
            set_runs_font(p, "黑体", "Times New Roman", "28", bold=False)
            set_spacing(p, "400", "exact", after="120")
            set_indent(p, first_line=None, left=None)
            set_outline_level(p, 1)
            changed += 1
            continue
        if not in_refs:
            continue
        if re.match(r"^\[\d+\]", text):
            remove_numbering(p)
            set_runs_font(p, "宋体", "Times New Roman", "21", bold=False)
            set_spacing(p, "400", "exact")
            set_indent(p, first_line=None, left="420", hanging="420")
            changed += 1
    return changed


def apply_formatting(path: Path) -> dict:
    root = load_root(path)
    before = package_counts(path)

    body_started = False
    in_refs = False
    counts = {
        "abstract_cn": 0,
        "abstract_en": 0,
        "body": 0,
        "headings": 0,
        "captions": 0,
        "references": 0,
        "citation_superscripts": 0,
    }

    mode = "front"
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if text == "摘要":
            mode = "zh_abs"
            set_jc(p, "center")
            set_runs_font(p, "黑体", "Times New Roman", "32", bold=False)
            set_spacing(p, "400", "exact", after="120")
            continue
        if text.startswith("关键词"):
            set_runs_font(p, "宋体", "Times New Roman", "24", bold=False)
            set_spacing(p, "400", "exact")
            mode = "after_zh_abs"
            continue
        if text == "Abstract":
            mode = "en_abs"
            set_jc(p, "center")
            set_runs_font(p, "Times New Roman", "Times New Roman", "32", bold=True)
            set_spacing(p, "400", "exact", after="120")
            continue
        if text.startswith("Keywords"):
            set_runs_font(p, "Times New Roman", "Times New Roman", "24", bold=False)
            set_spacing(p, "400", "exact")
            mode = "after_en_abs"
            continue
        if text == "引言":
            body_started = True
            mode = "body"
        if text == "参考文献":
            in_refs = True

        if mode == "zh_abs" and text:
            set_runs_font(p, "宋体", "Times New Roman", "24", bold=False)
            set_spacing(p, "400", "exact")
            counts["abstract_cn"] += 1
            continue
        if mode == "en_abs" and text:
            set_runs_font(p, "Times New Roman", "Times New Roman", "24", bold=False)
            set_spacing(p, "400", "exact")
            counts["abstract_en"] += 1
            continue
        if not body_started or not text:
            continue
        if in_refs:
            continue

        level = heading_level(p, text)
        if level:
            set_indent(p, first_line=None, left=None)
            set_spacing(p, "400", "exact", before="120", after="80")
            if level == 1:
                set_runs_font(p, "黑体", "Times New Roman", "28", bold=False)
            elif level == 2:
                set_runs_font(p, "黑体", "Times New Roman", "24", bold=False)
            else:
                set_runs_font(p, "楷体", "Times New Roman", "24", bold=False)
            counts["headings"] += 1
            continue
        if is_caption(text):
            set_jc(p, "center")
            set_indent(p, first_line=None, left=None)
            set_spacing(p, "400", "exact")
            set_runs_font(p, "宋体", "Times New Roman", "21", bold=False)
            counts["captions"] += 1
            continue
        if p.xpath(".//w:tbl", namespaces=NS):
            continue
        set_runs_font(p, "宋体", "Times New Roman", "24", bold=False)
        set_spacing(p, "400", "exact")
        set_indent(p, first_line="480", left=None)
        counts["body"] += 1

    counts["citation_superscripts"] = set_superscript_for_all_split_citations(root)
    counts["references"] = normalize_reference_numbering(root)
    save_root(path, root)
    after = package_counts(path)
    report = {
        "path": str(path),
        "before_counts": before,
        "after_counts": after,
        "core_counts_preserved": {
            key: before[key] == after[key]
            for key in ["tables_xml", "media", "embeddings", "objects", "drawings", "omml", "error_refs"]
        },
        "format_counts": counts,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    print(json.dumps(apply_formatting(DOCX), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
