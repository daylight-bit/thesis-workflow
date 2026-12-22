"""WPS 主渲染、LibreOffice 交叉渲染和 OOXML 交付门禁。"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Iterable, Mapping

import fitz

from .render_validator import (
    _collect_sparse_body_continuation_issues,
    render_validation_to_payload,
    validate_blank_numbered_pages,
)


WPS_TIMEOUT_SECONDS = 120
LIBREOFFICE_HARD_FAILURE_MARKERS = (
    "空白编号页",
    "目录错误文本",
    "未成功导出 PDF",
    "未检测到 Word/LibreOffice 渲染器",
    "渲染校验总超时",
    "转 PDF 超时",
    "孤立正文尾页",
)


def _pdf_metrics(path: Path) -> list[dict[str, Any]]:
    metrics: list[dict[str, Any]] = []
    document = fitz.open(str(path))
    try:
        for index in range(document.page_count):
            page = document.load_page(index)
            text = page.get_text("text").strip()
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            metrics.append({
                "page_number": index + 1,
                "line_count": len(lines),
                "text_length": len(text),
                "text": text,
                "lines": lines[:12],
                "image_count": len(page.get_images(full=True)),
            })
    finally:
        document.close()
    return metrics


def inspect_rendered_toc_alignment(pdf_path: str | Path) -> dict[str, Any]:
    """按实际 PDF 坐标检测目录页码，不把相同 XML 制表位当作视觉通过。"""
    pages = []
    with fitz.open(str(pdf_path)) as document:
        for index, page in enumerate(document):
            edges = []
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines', []):
                    spans = line.get('spans', [])
                    text = ''.join(span['text'] for span in spans).strip()
                    if re.search(r'\.{3,}\s*(?:[0-9]+|[IVXLCDM]+)$', text) and spans:
                        edges.append(float(spans[-1]['bbox'][2]))
            if edges:
                spread = max(edges) - min(edges)
                pages.append({'page': index + 1, 'entries': len(edges),
                              'right_edge_spread_pt': round(spread, 3),
                              'isolated': len(edges) == 1,
                              'passed': len(edges) >= 3 and spread <= 1.5})
    isolated_pages = [p for p in pages if p.get('isolated')]
    aligned_pages = [p for p in pages if not p.get('isolated')]
    return {'available': bool(pages),
            'passed': bool(pages) and not isolated_pages and all(p['passed'] for p in aligned_pages),
            'pages': pages,
            'isolated_pages': isolated_pages}


def _wps_export(docx_path: Path, pdf_path: Path) -> dict[str, Any]:
    worker = Path(__file__).resolve().parents[1] / "utils" / "wps_export_worker.ps1"
    command = [
        "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(worker), "-SourcePath", str(docx_path), "-OutputPath", str(pdf_path),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=WPS_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return {"available": True, "success": False, "backend": "wps_com", "message": "WPS COM 导出超时。", "pdf_path": "", "page_metrics": []}
    output = str(completed.stdout or "").strip().splitlines()
    try:
        payload = json.loads(output[-1]) if output else {}
    except ValueError:
        payload = {}
    payload.setdefault("available", False)
    payload.setdefault("success", False)
    payload.setdefault("backend", "wps_com")
    payload.setdefault("message", str(completed.stderr or "").strip() or "WPS COM 未返回有效结果。")
    if payload.get("success") and pdf_path.exists():
        payload["page_metrics"] = _pdf_metrics(pdf_path)
        payload["pdf_path"] = str(pdf_path)
    else:
        payload["page_metrics"] = []
    return payload


def validate_dual_render(
    docx_path: str | Path,
    *,
    required_texts: Iterable[str] = (),
    artifact_dir: str | Path | None = None,
    allow_known_table_pagination_difference: bool = False,
    allow_compatible_pagination_difference: bool = False,
    require_toc: bool = True,
) -> dict[str, Any]:
    source = Path(docx_path).expanduser().resolve()
    evidence_dir = Path(artifact_dir).expanduser().resolve() if artifact_dir else source.parent / "_artifacts" / source.stem
    evidence_dir.mkdir(parents=True, exist_ok=True)
    source_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    wps = _wps_export(source, evidence_dir / "wps_render.pdf")
    libreoffice_source = evidence_dir / "libreoffice_source.docx"
    try:
        shutil.copy2(source, libreoffice_source)
        libreoffice = render_validation_to_payload(validate_blank_numbered_pages(
            libreoffice_source, retain_pdf_dir=evidence_dir / "libreoffice",
            allow_word_fallback=False,
        ))
    except Exception as exc:
        libreoffice = {
            "available": False,
            "passed": False,
            "message": f"LibreOffice 交叉验收准备失败：{type(exc).__name__}: {exc}",
            "page_metrics": [],
            "pdf_export_succeeded": False,
        }

    failures: list[str] = []
    warnings: list[str] = []
    for backend, evidence, key in (("wps", wps, "pdf_path"),
                                    ("libreoffice", libreoffice, "output_pdf_path")):
        pdf = Path(evidence.get(key) or "")
        if pdf.is_file():
            evidence["pdf_sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
        else:
            failures.append(backend + "_pdf_evidence_missing")
    if not wps.get("available") or not wps.get("success"):
        failures.append("wps_render_unavailable_or_failed")
    libreoffice_message = str(libreoffice.get("message", "") or "")
    libreoffice_export_ok = bool(libreoffice.get("available", False)) and bool(libreoffice.get("pdf_export_succeeded", False))
    if not libreoffice_export_ok:
        failures.append("libreoffice_cross_render_unavailable_or_failed")
    elif not libreoffice.get("passed", False):
        if any(marker in libreoffice_message for marker in LIBREOFFICE_HARD_FAILURE_MARKERS):
            failures.append("libreoffice_cross_render_failed:" + libreoffice_message[:80])
        else:
            warnings.append("libreoffice_layout_warning:" + libreoffice_message[:80])
    wps_metrics = list(wps.get("page_metrics", []) or [])
    lo_metrics = list(libreoffice.get("page_metrics", []) or [])
    required_compact_texts = [
        re.sub(r"\s+", "", str(required or ""))
        for required in required_texts
        if re.sub(r"\s+", "", str(required or ""))
    ]
    wps_visible = re.sub(r"\s+", "", "\n".join(str(item.get("text", "") or "") for item in wps_metrics))
    libreoffice_visible = re.sub(r"\s+", "", "\n".join(str(item.get("text", "") or "") for item in lo_metrics))
    missing_wps_required = [item for item in required_compact_texts if item not in wps_visible]
    missing_lo_required = [item for item in required_compact_texts if item not in libreoffice_visible]

    if wps_metrics and lo_metrics and abs(len(wps_metrics) - len(lo_metrics)) > 1:
        # WPS COM 是正式排版真值，LibreOffice 仅用于发现空白页、截断、孤立页
        # 和目录错误。两端均已通过这些检查且关键锚点均可见时，字体度量和自动
        # 换行造成的分页差异只应作为兼容性警告，而不是误拦截可交付 Word。
        compatible_difference = (
            allow_compatible_pagination_difference
            and bool(wps.get("available") and wps.get("success"))
            and libreoffice_export_ok
            and bool(libreoffice.get("passed", False))
            and not missing_wps_required
            and not missing_lo_required
        )
        if allow_known_table_pagination_difference:
            warnings.append("wps_libreoffice_page_count_difference_over_one_known_table_pagination")
        elif compatible_difference:
            warnings.append("wps_libreoffice_page_count_difference_over_one_compatible_layout")
        else:
            failures.append("wps_libreoffice_page_count_difference_over_one")
    sparse = [item.get("page_number") for item in wps_metrics if int(item.get("line_count", 0) or 0) < 3]
    if sparse:
        failures.append("wps_sparse_pages:" + ",".join(str(item) for item in sparse))
    sparse_body_continuations = _collect_sparse_body_continuation_issues(wps_metrics)
    if sparse_body_continuations:
        failures.append(
            "wps_sparse_body_continuation_pages:"
            + ",".join(str(item.get("page_number")) for item in sparse_body_continuations)
        )
    for compact_required in missing_wps_required:
        failures.append("wps_required_text_missing:" + compact_required[:40])
    for compact_required in missing_lo_required:
        failures.append("libreoffice_required_text_missing:" + compact_required[:40])
    toc_alignment = {'available': False, 'passed': True, 'pages': []}
    if require_toc and wps.get('success') and (evidence_dir / 'wps_render.pdf').exists():
        toc_alignment = inspect_rendered_toc_alignment(evidence_dir / 'wps_render.pdf')
        if not toc_alignment['passed']:
            failures.append('wps_toc_page_numbers_not_aligned')
        if toc_alignment.get('isolated_pages'):
            failures.append('wps_toc_isolated_entry_page')
    report = {
        "schema_version": 1,
        "passed": not failures,
        "source_docx": str(source),
        "source_sha256": source_sha256,
        "toc_visual_alignment": toc_alignment,
        "wps": wps,
        "libreoffice": libreoffice,
        "wps_page_count": len(wps_metrics),
        "libreoffice_page_count": len(lo_metrics),
        "pagination_difference_mode": {
            "allow_known_table_pagination_difference": bool(allow_known_table_pagination_difference),
            "allow_compatible_pagination_difference": bool(allow_compatible_pagination_difference),
        },
        "failures": failures,
        "warnings": warnings,
    }
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_sha256:
        failures.append("source_changed_during_render_validation")
        report["passed"] = False
    (evidence_dir / "wps_render_validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
