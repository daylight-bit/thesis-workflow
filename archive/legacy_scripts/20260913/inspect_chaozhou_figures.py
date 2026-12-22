from __future__ import annotations

import json
import sys
from pathlib import Path
from zipfile import ZipFile

from lxml import etree


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}


def text_of(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text()", namespaces=NS))


def paragraph_props(p: etree._Element) -> dict:
    ppr = p.find("w:pPr", NS)
    out: dict[str, object] = {}
    if ppr is None:
        return out
    for name in ("keepNext", "keepLines", "pageBreakBefore", "widowControl"):
        out[name] = ppr.find(f"w:{name}", NS) is not None
    spacing = ppr.find("w:spacing", NS)
    if spacing is not None:
        out["spacing"] = dict(spacing.attrib)
    jc = ppr.find("w:jc", NS)
    if jc is not None:
        out["jc"] = jc.get(f"{{{NS['w']}}}val")
    style = ppr.find("w:pStyle", NS)
    if style is not None:
        out["style"] = style.get(f"{{{NS['w']}}}val")
    return out


def drawing_info(p: etree._Element) -> list[dict]:
    infos: list[dict] = []
    for d in p.xpath(".//w:drawing", namespaces=NS):
        extent = d.find(".//wp:extent", NS)
        effect_extent = d.find(".//wp:effectExtent", NS)
        blip = d.find(".//a:blip", NS)
        inline = d.find(".//wp:inline", NS)
        anchor = d.find(".//wp:anchor", NS)
        name_el = d.find(".//wp:docPr", NS)
        infos.append(
            {
                "type": "inline" if inline is not None else "anchor" if anchor is not None else "unknown",
                "cx": int(extent.get("cx")) if extent is not None and extent.get("cx") else None,
                "cy": int(extent.get("cy")) if extent is not None and extent.get("cy") else None,
                "cx_cm": round(int(extent.get("cx")) / 360000, 2) if extent is not None and extent.get("cx") else None,
                "cy_cm": round(int(extent.get("cy")) / 360000, 2) if extent is not None and extent.get("cy") else None,
                "effectExtent": dict(effect_extent.attrib) if effect_extent is not None else None,
                "rid": blip.get(f"{{{NS['r']}}}embed") if blip is not None else None,
                "name": name_el.get("name") if name_el is not None else None,
            }
        )
    for obj in p.xpath(".//w:object", namespaces=NS):
        infos.append({"type": "object", "xml_len": len(etree.tostring(obj))})
    return infos


def inspect_docx(path: Path, targets: list[str]) -> dict:
    with ZipFile(path) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    paras = root.xpath(".//w:body/w:p", namespaces=NS)
    result: dict[str, object] = {"file": str(path), "paragraph_count": len(paras), "targets": {}}
    for target in targets:
        hits = [i for i, p in enumerate(paras) if target in text_of(p)]
        blocks = []
        for hit in hits[:8]:
            start = max(0, hit - 6)
            end = min(len(paras), hit + 7)
            rows = []
            for i in range(start, end):
                p = paras[i]
                txt = text_of(p)
                rows.append(
                    {
                        "idx": i,
                        "text": txt[:180],
                        "has_drawing": bool(p.xpath(".//w:drawing|.//w:object", namespaces=NS)),
                        "props": paragraph_props(p),
                        "drawing": drawing_info(p),
                    }
                )
            blocks.append({"hit": hit, "rows": rows})
        result["targets"][target] = {"hits": hits, "blocks": blocks}
    return result


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: inspect_chaozhou_figures.py <out.json> <docx1> <docx2> [target...]")
        return 2
    out = Path(sys.argv[1])
    docs = [Path(sys.argv[2]), Path(sys.argv[3])]
    targets = sys.argv[4:] or ["图2-1", "图4-1", "表4-1", "表4-2"]
    data = [inspect_docx(p, targets) for p in docs]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
