from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}

W = f"{{{NS['w']}}}"


def text_of(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text()", namespaces=NS))


def has_math(node: etree._Element) -> bool:
    return bool(node.xpath(".//m:oMath|.//m:oMathPara", namespaces=NS))


def max_picture_height_twips(p: etree._Element) -> int:
    heights = []
    for extent in p.xpath(".//w:drawing//wp:extent", namespaces=NS):
        cy = extent.get("cy")
        if cy and cy.isdigit():
            heights.append(round(int(cy) * 1440 / 914400))
    return max(heights) if heights else 0


def has_picture_drawing(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing//wp:extent", namespaces=NS))


def ensure_ppr(p: etree._Element) -> etree._Element:
    ppr = p.find("w:pPr", NS)
    if ppr is None:
        ppr = etree.Element(W + "pPr")
        p.insert(0, ppr)
    return ppr


def set_spacing(p: etree._Element, *, line: str | None = None, line_rule: str | None = None, before: str | None = None, after: str | None = None) -> None:
    ppr = ensure_ppr(p)
    spacing = ppr.find("w:spacing", NS)
    if spacing is None:
        spacing = etree.SubElement(ppr, W + "spacing")
    if line is None:
        spacing.attrib.pop(W + "line", None)
    else:
        spacing.set(W + "line", line)
    if line_rule is None:
        spacing.attrib.pop(W + "lineRule", None)
    else:
        spacing.set(W + "lineRule", line_rule)
    if before is not None:
        spacing.set(W + "before", before)
    if after is not None:
        spacing.set(W + "after", after)


def set_bool(p: etree._Element, name: str, enabled: bool) -> None:
    ppr = ensure_ppr(p)
    old = ppr.find(f"w:{name}", NS)
    if enabled and old is None:
        etree.SubElement(ppr, W + name)
    elif not enabled and old is not None:
        ppr.remove(old)


def spacing_info(p: etree._Element) -> dict:
    ppr = p.find("w:pPr", NS)
    spacing = ppr.find("w:spacing", NS) if ppr is not None else None
    return dict(spacing.attrib) if spacing is not None else {}


def fix_document_xml(xml: bytes) -> tuple[bytes, dict]:
    parser = etree.XMLParser(remove_blank_text=False)
    root = etree.fromstring(xml, parser)
    paras = root.xpath(".//w:body/w:p", namespaces=NS)
    changes: list[dict] = []

    for idx, p in enumerate(paras):
        if not has_picture_drawing(p) or has_math(p):
            continue
        text = text_of(p).strip()
        ppr = p.find("w:pPr", NS)
        spacing = ppr.find("w:spacing", NS) if ppr is not None else None
        line_rule = spacing.get(W + "lineRule") if spacing is not None else None
        line = spacing.get(W + "line") if spacing is not None else None
        pic_height = max_picture_height_twips(p)
        line_int = int(line) if line and line.isdigit() else 0

        # Word clips inline pictures when a picture paragraph is forced to a
        # small exact line height. This is what made 图4-1 render as a sliver.
        if line_rule == "exact" and pic_height and line_int and line_int < pic_height - 120:
            before = spacing.get(W + "before") if spacing is not None else None
            after = spacing.get(W + "after") if spacing is not None else None
            set_spacing(p, line=None, line_rule=None, before=before or "0", after=after or "0")
            changes.append(
                {
                    "idx": idx,
                    "kind": "picture_line_spacing_auto",
                    "text": text[:120],
                    "old_line": line,
                    "old_lineRule": line_rule,
                    "picture_height_twips": pic_height,
                }
            )

    # Keep a picture with the caption immediately following it when the caption
    # is in the next paragraph, as with 图2-1. This moves the pair together
    # instead of leaving a caption alone on the next page.
    for idx, p in enumerate(paras[:-1]):
        if not has_picture_drawing(p) or text_of(p).strip():
            continue
        next_text = text_of(paras[idx + 1]).strip()
        if next_text.startswith("图") and len(next_text) <= 80:
            set_bool(p, "keepNext", True)
            set_bool(p, "keepLines", True)
            set_bool(paras[idx + 1], "keepLines", True)
            changes.append(
                {
                    "idx": idx,
                    "kind": "keep_picture_with_caption",
                    "caption_idx": idx + 1,
                    "caption": next_text,
                }
            )

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), {"changes": changes, "change_count": len(changes)}


def rewrite_docx(src: Path, dst: Path) -> dict:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "out.docx"
        with ZipFile(src, "r") as zin, ZipFile(tmp, "w", compression=ZIP_DEFLATED) as zout:
            report: dict | None = None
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
        print("usage: fix_chaozhou_figure_layout_clipping.py <src.docx> <dst.docx> <report.json>")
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
