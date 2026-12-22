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
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\all_region_font_fix_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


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


def rewrite_members(path: Path, updates: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, updates.get(item.filename, src.read(item.filename)))
    tmp.replace(path)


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


def ensure_rpr(container: etree._Element) -> etree._Element:
    return ensure_child(container, "rPr", before="t")


def ensure_ppr(p: etree._Element) -> etree._Element:
    return ensure_child(p, "pPr", before="r")


def set_rfonts_in_rpr(rpr: etree._Element, east_asia: str, ascii_font: str) -> bool:
    rf = rpr.find("./w:rFonts", namespaces=NS)
    old = None
    if rf is not None:
        old = (rf.get(W + "eastAsia"), rf.get(W + "ascii"), rf.get(W + "hAnsi"), rf.get(W + "cs"))
        rpr.remove(rf)
    rf = etree.Element(W + "rFonts")
    rf.set(W + "eastAsia", east_asia)
    rf.set(W + "ascii", ascii_font)
    rf.set(W + "hAnsi", ascii_font)
    rf.set(W + "cs", ascii_font)
    rpr.insert(0, rf)
    new = (east_asia, ascii_font, ascii_font, ascii_font)
    return old != new


def set_size_in_rpr(rpr: etree._Element, size: str | None) -> bool:
    if size is None:
        return False
    before = [(x.tag, x.get(W + "val")) for x in rpr if x.tag in {W + "sz", W + "szCs"}]
    remove_children(rpr, "sz")
    remove_children(rpr, "szCs")
    for name in ("sz", "szCs"):
        sz = etree.Element(W + name)
        sz.set(W + "val", size)
        rpr.append(sz)
    after = [(x.tag, x.get(W + "val")) for x in rpr if x.tag in {W + "sz", W + "szCs"}]
    return before != after


def set_run_font(run: etree._Element, east_asia: str, ascii_font: str, size: str | None = None) -> bool:
    # 跳过公式内部文本，避免破坏 Word 公式专用字体。
    parent = run
    while parent is not None:
        if parent.tag.startswith(M):
            return False
        parent = parent.getparent()
    if not run.xpath(".//w:t", namespaces=NS):
        return False
    rpr = ensure_rpr(run)
    changed = set_rfonts_in_rpr(rpr, east_asia, ascii_font)
    changed = set_size_in_rpr(rpr, size) or changed
    return changed


def set_para_default_font(p: etree._Element, east_asia: str, ascii_font: str, size: str | None = None) -> bool:
    ppr = ensure_ppr(p)
    rpr = ensure_child(ppr, "rPr")
    changed = set_rfonts_in_rpr(rpr, east_asia, ascii_font)
    changed = set_size_in_rpr(rpr, size) or changed
    return changed


def set_spacing(p: etree._Element, line: str = "400", rule: str = "exact") -> bool:
    ppr = ensure_ppr(p)
    spacing = ensure_child(ppr, "spacing")
    old = (spacing.get(W + "line"), spacing.get(W + "lineRule"))
    spacing.set(W + "line", line)
    spacing.set(W + "lineRule", rule)
    return old != (line, rule)


def set_indent(p: etree._Element, first_line: str | None = None, left: str | None = None, hanging: str | None = None) -> bool:
    ppr = ensure_ppr(p)
    ind = ensure_child(ppr, "ind")
    old = dict(ind.attrib)
    for attr in ("firstLine", "firstLineChars", "left", "leftChars", "hanging", "hangingChars"):
        ind.attrib.pop(W + attr, None)
    if first_line is not None:
        ind.set(W + "firstLine", first_line)
    if left is not None:
        ind.set(W + "left", left)
    if hanging is not None:
        ind.set(W + "hanging", hanging)
    return old != dict(ind.attrib)


def is_in_table(elem: etree._Element) -> bool:
    parent = elem.getparent()
    while parent is not None:
        if parent.tag == W + "tbl":
            return True
        parent = parent.getparent()
    return False


def outline_level(p: etree._Element) -> int | None:
    ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
    if ol is None:
        return None
    val = ol.get(W + "val")
    if val in {"0", "1", "2"}:
        return int(val) + 1
    return None


def region_for(p: etree._Element, mode: str) -> str:
    text = text_of(p)
    if text == "摘要":
        return "zh_abs_title"
    if mode == "zh_abs" and text:
        return "zh_abs_body"
    if text.startswith("关键词"):
        return "zh_keywords"
    if text == "Abstract":
        return "en_abs_title"
    if mode == "en_abs" and text:
        return "en_abs_body"
    if text.startswith("Keywords"):
        return "en_keywords"
    if text == "目录":
        return "toc_title"
    if mode == "toc" and text:
        return "toc_entry"
    if text == "参考文献":
        return "refs_title"
    if mode == "refs" and text:
        return "refs_entry"
    if re.match(r"^(图|表)\d+(?:-\d+)?\s*\S+", text):
        return "caption"
    if is_in_table(p):
        return "table"
    level = outline_level(p)
    if level == 1:
        return "heading1"
    if level == 2:
        return "heading2"
    if level == 3:
        return "heading3"
    if mode == "body" and text:
        return "body"
    return "front"


def font_rule(region: str) -> tuple[str, str, str | None] | None:
    if region == "zh_abs_title":
        return ("黑体", "Times New Roman", "32")
    if region in {"zh_abs_body", "zh_keywords", "body"}:
        return ("宋体", "Times New Roman", "24")
    if region == "en_abs_title":
        return ("Times New Roman", "Times New Roman", "32")
    if region in {"en_abs_body", "en_keywords"}:
        return ("Times New Roman", "Times New Roman", "24")
    if region == "toc_title":
        return ("黑体", "Times New Roman", "32")
    if region == "toc_entry":
        return ("宋体", "Times New Roman", None)
    if region == "heading1":
        return ("黑体", "Times New Roman", "28")
    if region == "heading2":
        return ("黑体", "Times New Roman", "24")
    if region == "heading3":
        return ("楷体", "Times New Roman", "24")
    if region == "caption":
        return ("宋体", "Times New Roman", "21")
    if region == "refs_title":
        return ("黑体", "Times New Roman", "28")
    if region == "refs_entry":
        return ("宋体", "Times New Roman", "21")
    if region == "table":
        # 表格正文只改字体，不统一字号，避免行高和表格分页被挤乱。
        return ("宋体", "Times New Roman", None)
    return None


def normalize_missing_caption_space(p: etree._Element) -> bool:
    text = text_of(p)
    match = re.match(r"^((?:图|表)\d+(?:-\d+)?)(\S.*)$", text)
    if not match or match.group(2).startswith(" "):
        return False
    runs = p.xpath("./w:r[w:t]", namespaces=NS)
    if len(runs) != 1:
        return False
    t = runs[0].find("./w:t", namespaces=NS)
    if t is None or t.text != text:
        return False
    t.text = f"{match.group(1)} {match.group(2)}"
    return True


def fix_document_xml(data: bytes) -> tuple[bytes, dict[str, int]]:
    root = etree.fromstring(data)
    counts = {
        "run_fonts_fixed": 0,
        "paragraph_default_fonts_fixed": 0,
        "table_runs_fixed": 0,
        "toc_runs_fixed": 0,
        "caption_spaces_fixed": 0,
        "body_spacing_fixed": 0,
        "body_indent_fixed": 0,
        "toc_control_fonts_fixed": 0,
        "math_cs_fonts_fixed": 0,
    }
    for rpr in root.xpath(".//w:sdtPr/w:rPr | .//w:sdtEndPr/w:rPr", namespaces=NS):
        if set_rfonts_in_rpr(rpr, "宋体", "Times New Roman"):
            counts["toc_control_fonts_fixed"] += 1
    for rf in root.xpath(".//m:*//w:rFonts", namespaces=NS):
        changed_math_font = False
        old_cs = rf.get(W + "cs")
        if old_cs in {"Arial", "Calibri", "等线"}:
            rf.set(W + "cs", "Cambria Math")
            changed_math_font = True
        old_ea = rf.get(W + "eastAsia")
        if old_ea in {"Arial", "Calibri", "等线"}:
            rf.set(W + "eastAsia", "Cambria Math")
            changed_math_font = True
        if changed_math_font:
            counts["math_cs_fonts_fixed"] += 1
    mode = "front"
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if text == "摘要":
            mode = "zh_abs"
        elif text.startswith("关键词"):
            mode = "front_after_zh"
        elif text == "Abstract":
            mode = "en_abs"
        elif text.startswith("Keywords"):
            mode = "front_after_en"
        elif text == "目录":
            mode = "toc"
        elif text == "引言":
            mode = "body"
        elif text == "参考文献":
            mode = "refs"

        region = region_for(p, mode)
        rule = font_rule(region)
        if rule is None:
            # 封面/前置页只修空段落或段落默认字体中的 Arial/等线，不碰可见封面文字版式。
            ppr = p.find("./w:pPr/w:rPr", namespaces=NS)
            if ppr is not None:
                rf = ppr.find("./w:rFonts", namespaces=NS)
                fonts = [] if rf is None else [rf.get(W + key) for key in ("eastAsia", "ascii", "hAnsi", "cs")]
                if any(font in {"Arial", "Calibri", "等线"} for font in fonts if font):
                    if set_rfonts_in_rpr(ppr, "宋体", "Times New Roman"):
                        counts["paragraph_default_fonts_fixed"] += 1
            continue

        east_asia, ascii_font, size = rule
        if set_para_default_font(p, east_asia, ascii_font, size):
            counts["paragraph_default_fonts_fixed"] += 1
        if region in {"caption"} and normalize_missing_caption_space(p):
            counts["caption_spaces_fixed"] += 1
        for run in p.xpath("./w:r", namespaces=NS):
            if set_run_font(run, east_asia, ascii_font, size):
                counts["run_fonts_fixed"] += 1
                if region == "table":
                    counts["table_runs_fixed"] += 1
                if region == "toc_entry":
                    counts["toc_runs_fixed"] += 1
        if region in {"body", "zh_abs_body", "en_abs_body", "refs_entry"}:
            if set_spacing(p, "400", "exact"):
                counts["body_spacing_fixed"] += 1
        if region == "body":
            if set_indent(p, first_line="480"):
                counts["body_indent_fixed"] += 1
        if region == "refs_entry":
            set_indent(p, first_line=None, left="420", hanging="420")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), counts


def fix_header_footer_xml(data: bytes) -> tuple[bytes, int]:
    root = etree.fromstring(data)
    changed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        if set_para_default_font(p, "宋体", "Times New Roman"):
            changed += 1
        for run in p.xpath("./w:r", namespaces=NS):
            # 页眉页脚里通常是页码字段和短文本，统一为宋体/Times，不改字号。
            parent = run
            in_math = False
            while parent is not None:
                if parent.tag.startswith(M):
                    in_math = True
                    break
                parent = parent.getparent()
            if in_math:
                continue
            rpr = ensure_rpr(run)
            if set_rfonts_in_rpr(rpr, "宋体", "Times New Roman"):
                changed += 1
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), changed


def fix_styles_xml(data: bytes) -> tuple[bytes, int]:
    root = etree.fromstring(data)
    changed = 0
    for rf in root.xpath(".//w:rFonts", namespaces=NS):
        old = tuple(rf.get(W + key) for key in ("eastAsia", "ascii", "hAnsi", "cs"))
        for key in ("eastAsia",):
            val = rf.get(W + key)
            if val in {"Arial", "Calibri", "等线"}:
                rf.set(W + key, "宋体")
        for key in ("ascii", "hAnsi", "cs"):
            val = rf.get(W + key)
            if val in {"Arial", "Calibri", "等线"}:
                rf.set(W + key, "Times New Roman")
        new = tuple(rf.get(W + key) for key in ("eastAsia", "ascii", "hAnsi", "cs"))
        if old != new:
            changed += 1
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), changed


def audit_fonts(path: Path) -> dict:
    bad_font_names = {"Arial", "Calibri", "等线"}
    result = {
        "document_bad_visible_runs": [],
        "xml_name_hits": {},
    }
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if not name.endswith(".xml"):
                continue
            text = zf.read(name).decode("utf-8", errors="ignore")
            hits = {font: text.count(font) for font in bad_font_names if text.count(font)}
            if hits:
                result["xml_name_hits"][name] = hits
        root = etree.fromstring(zf.read("word/document.xml"))
    for index, p in enumerate(root.xpath(".//w:p", namespaces=NS), 1):
        ptext = text_of(p)
        for run in p.xpath("./w:r", namespaces=NS):
            rtext = text_of(run)
            if not rtext:
                continue
            rf = run.find("./w:rPr/w:rFonts", namespaces=NS)
            if rf is None:
                continue
            fonts = [rf.get(W + key) for key in ("eastAsia", "ascii", "hAnsi", "cs")]
            if any(font in bad_font_names for font in fonts if font):
                result["document_bad_visible_runs"].append(
                    {"p_index": index, "paragraph": ptext[:120], "run": rtext[:80], "fonts": fonts}
                )
                if len(result["document_bad_visible_runs"]) >= 80:
                    break
        if len(result["document_bad_visible_runs"]) >= 80:
            break
    result["document_bad_visible_run_count_sampled"] = len(result["document_bad_visible_runs"])
    return result


def main() -> None:
    before = package_counts(DOCX)
    updates: dict[str, bytes] = {}
    counts: dict[str, object] = {}
    with zipfile.ZipFile(DOCX, "r") as zf:
        for name in zf.namelist():
            if name == "word/document.xml":
                updates[name], counts["document"] = fix_document_xml(zf.read(name))
            elif re.fullmatch(r"word/(header|footer)\d+\.xml", name):
                updates[name], counts[name] = fix_header_footer_xml(zf.read(name))
            elif name == "word/styles.xml":
                updates[name], counts["styles"] = fix_styles_xml(zf.read(name))
    rewrite_members(DOCX, updates)
    after = package_counts(DOCX)
    report = {
        "path": str(DOCX),
        "before_counts": before,
        "after_counts": after,
        "core_counts_preserved": {
            key: before[key] == after[key]
            for key in ["tables_xml", "media", "embeddings", "objects", "drawings", "omml", "error_refs"]
        },
        "fix_counts": counts,
        "font_audit_after": audit_fonts(DOCX),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
