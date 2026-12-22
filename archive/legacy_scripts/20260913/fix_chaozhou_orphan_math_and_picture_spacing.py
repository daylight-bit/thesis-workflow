from __future__ import annotations

import json
import shutil
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}

W = f"{{{NS['w']}}}"
M = f"{{{NS['m']}}}"


def text_of(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text()|.//m:t/text()", namespaces=NS))


def w_text_of(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text()", namespaces=NS))


def tag_name(node: etree._Element) -> str:
    return etree.QName(node).localname


def is_content_child(node: etree._Element) -> bool:
    local = tag_name(node)
    return local in {"r", "oMath", "oMathPara", "hyperlink", "sdt", "smartTag"}


def make_run(text: str, rpr_template: etree._Element | None) -> etree._Element:
    r = etree.Element(W + "r")
    if rpr_template is not None:
        r.append(deepcopy(rpr_template))
    t = etree.SubElement(r, W + "t")
    if text[:1].isspace() or text[-1:].isspace():
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def clone_first_run_rpr(p: etree._Element) -> etree._Element | None:
    r = p.find("w:r", NS)
    if r is None:
        return None
    rpr = r.find("w:rPr", NS)
    return deepcopy(rpr) if rpr is not None else None


def clone_citation_run(p: etree._Element) -> etree._Element | None:
    for r in p.xpath("./w:r", namespaces=NS):
        if "[2,6,17]" in w_text_of(r):
            return deepcopy(r)
    return None


def get_spacing(p: etree._Element) -> etree._Element | None:
    ppr = p.find("w:pPr", NS)
    return ppr.find("w:spacing", NS) if ppr is not None else None


def max_picture_height_twips(p: etree._Element) -> int:
    vals: list[int] = []
    for extent in p.xpath(".//w:drawing//wp:extent", namespaces=NS):
        cy = extent.get("cy")
        if cy and cy.isdigit():
            vals.append(round(int(cy) * 1440 / 914400))
    return max(vals) if vals else 0


def has_picture(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing//wp:extent", namespaces=NS))


def has_math(p: etree._Element) -> bool:
    return bool(p.xpath(".//m:oMath|.//m:oMathPara", namespaces=NS))


def set_picture_auto_spacing(p: etree._Element, *, before: str = "0", after: str = "80") -> None:
    ppr = p.find("w:pPr", NS)
    if ppr is None:
        ppr = etree.Element(W + "pPr")
        p.insert(0, ppr)
    spacing = ppr.find("w:spacing", NS)
    if spacing is None:
        spacing = etree.SubElement(ppr, W + "spacing")
    spacing.attrib.pop(W + "line", None)
    spacing.attrib.pop(W + "lineRule", None)
    spacing.set(W + "before", before)
    spacing.set(W + "after", after)


def fix_orphan_area_math(paras: list[etree._Element]) -> list[dict]:
    changes: list[dict] = []
    for idx, p in enumerate(paras):
        full_text = text_of(p)
        if "本课题研究对象为广东省潮州市智联大厦" not in full_text:
            continue
        if "1345m2" not in full_text or "1288m2" not in full_text:
            continue

        maths = p.xpath("./m:oMath|./m:oMathPara", namespaces=NS)
        math_1345 = next((m for m in maths if "1345" in text_of(m)), None)
        math_1288 = next((m for m in maths if "1288" in text_of(m)), None)
        if math_1345 is None or math_1288 is None:
            continue

        base_rpr = clone_first_run_rpr(p)
        citation = clone_citation_run(p)
        if citation is None:
            citation = make_run("[2,6,17]", base_rpr)
            rpr = citation.find("w:rPr", NS)
            if rpr is None:
                rpr = etree.Element(W + "rPr")
                citation.insert(0, rpr)
            va = etree.SubElement(rpr, W + "vertAlign")
            va.set(W + "val", "superscript")

        prefix_children = [deepcopy(child) for child in p if not is_content_child(child)]
        new_children = prefix_children
        new_children.extend(
            [
                make_run("本课题研究对象为广东省潮州市智联大厦，工程位于广东省潮州市。该建筑分为两期：一期建筑地上面积为", base_rpr),
                deepcopy(math_1345),
                make_run("，共四层，主要设置营业大厅、业务洽谈室、接待室、总经理室、秘书室、电化教研室和会议室；二期建筑地上面积为", base_rpr),
                deepcopy(math_1288),
                make_run("，共五层，首层包括会客室、办公室、董事长办公室、休息室、餐厅食堂、厨房及辅助用房，二至四层主要为软件制作室、办公室、休息厅、总工办公室和档案室，顶层为计算机房。不同房间的人员数量、设备发热和使用时间差别较大，因此空调系统设计需要兼顾室内环境要求、分区调节和运行管理", base_rpr),
                citation,
                make_run("。", base_rpr),
            ]
        )

        old_text = full_text
        p[:] = new_children
        changes.append({"idx": idx, "kind": "restore_area_math_position", "old_text": old_text[:260], "new_text": text_of(p)[:300]})
    return changes


def fix_picture_spacing(paras: list[etree._Element]) -> list[dict]:
    changes: list[dict] = []
    for idx, p in enumerate(paras):
        if not has_picture(p) or has_math(p):
            continue
        p_text = w_text_of(p).strip()
        spacing = get_spacing(p)
        if spacing is None:
            continue
        line = spacing.get(W + "line")
        line_rule = spacing.get(W + "lineRule")
        if line_rule != "exact" or not line or not line.isdigit():
            continue
        line_twips = int(line)
        pic_h = max_picture_height_twips(p)
        if not pic_h:
            continue
        picture_only = not p_text
        # Original images in this draft often used a fixed line height much
        # larger than the actual inline image. That can force a figure onto the
        # next page and create large blank areas. Keep the picture dimensions,
        # only let Word use natural line height for the picture paragraph.
        if picture_only and line_twips > pic_h + 300:
            set_picture_auto_spacing(p, before="0", after="80")
            changes.append(
                {
                    "idx": idx,
                    "kind": "picture_only_spacing_auto",
                    "old_line": line,
                    "old_lineRule": line_rule,
                    "picture_height_twips": pic_h,
                    "text": p_text[:80],
                }
            )
    return changes


def fix_document_xml(xml: bytes) -> tuple[bytes, dict]:
    parser = etree.XMLParser(remove_blank_text=False)
    root = etree.fromstring(xml, parser)
    paras = root.xpath(".//w:body/w:p", namespaces=NS)
    changes = []
    changes.extend(fix_orphan_area_math(paras))
    changes.extend(fix_picture_spacing(paras))
    report = {"change_count": len(changes), "changes": changes}
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), report


def rewrite_docx(src: Path, dst: Path) -> dict:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "out.docx"
        with ZipFile(src, "r") as zin, ZipFile(tmp, "w", compression=ZIP_DEFLATED) as zout:
            report = None
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "word/document.xml":
                    data, report = fix_document_xml(data)
                zout.writestr(item, data)
        shutil.copyfile(tmp, dst)
    if report is None:
        raise RuntimeError("word/document.xml not found")
    report["src"] = str(src)
    report["dst"] = str(dst)
    return report


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: fix_chaozhou_orphan_math_and_picture_spacing.py <src.docx> <dst.docx> <report.json>")
        return 2
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    report_path = Path(sys.argv[3])
    report = rewrite_docx(src, dst)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    print(f"changes={report['change_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
