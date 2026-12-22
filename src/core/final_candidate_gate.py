"""终稿候选文件完整性门禁。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from .docx_parser import quick_parse_docx


MIN_FINAL_DOCX_SIZE_BYTES = 1024


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _infer_output_path_from_artifacts(artifact_paths: Mapping[str, str]) -> str:
    run_summary_path = Path(str(dict(artifact_paths or {}).get("run_summary_path", "") or ""))
    artifact_dir = run_summary_path.parent
    if not str(artifact_dir):
        return ""
    # 当前目录：<学生目录>/_artifacts/<成品stem>/run_summary.json
    if artifact_dir.parent.name == "_artifacts" and artifact_dir.name:
        return str((artifact_dir.parent.parent / f"{artifact_dir.name}.docx").resolve())
    # 兼容旧目录：<学生目录>/<成品stem>_artifacts/run_summary.json
    if artifact_dir.name.endswith("_artifacts"):
        output_stem = artifact_dir.name[: -len("_artifacts")]
        if output_stem:
            return str((artifact_dir.parent / f"{output_stem}.docx").resolve())
    return ""


def inspect_final_candidate_integrity(
    *,
    artifact_paths: Mapping[str, str],
    run_summary: Optional[Mapping[str, Any]] = None,
    expected_output_path: str | Path = "",
) -> Dict[str, Any]:
    """检查终稿 Word 本体与 artifacts 是否真实一致。

    Trellis 的 completed 状态必须建立在可打开的 docx 本体之上，不能只依赖
    已落盘的 JSON 报告。
    """

    normalized_artifacts = {str(key): str(value) for key, value in dict(artifact_paths or {}).items()}
    missing_artifacts = [
        key
        for key, raw_path in normalized_artifacts.items()
        if not str(raw_path or "").strip() or not Path(raw_path).exists()
    ]

    summary_payload: Dict[str, Any] = dict(run_summary or {})
    run_summary_path = Path(str(normalized_artifacts.get("run_summary_path", "") or ""))
    if not summary_payload and run_summary_path.exists():
        summary_payload = _load_json(run_summary_path)

    output_payload = dict(summary_payload.get("output", {}) or {})
    summary_output_path = str(output_payload.get("thesis_path", "") or "").strip()
    resolved_output_path = (
        str(expected_output_path or "").strip()
        or summary_output_path
        or _infer_output_path_from_artifacts(normalized_artifacts)
    )
    issues = []
    path_mismatches = []

    if not resolved_output_path:
        issues.append("final_docx_path_missing")
        docx_path = None
    else:
        docx_path = Path(resolved_output_path).expanduser().resolve()
        if summary_output_path:
            summary_resolved = str(Path(summary_output_path).expanduser().resolve())
            if str(docx_path) != summary_resolved:
                path_mismatches.append(
                    {
                        "field": "run_summary.output.thesis_path",
                        "expected": str(docx_path),
                        "actual": summary_resolved,
                    }
                )

    verification_payload: Dict[str, Any] = {}
    verification_path = Path(str(normalized_artifacts.get("docx_verification_path", "") or ""))
    if verification_path.exists():
        verification_payload = _load_json(verification_path)
        verification_thesis_path = str(verification_payload.get("thesis_path", "") or "").strip()
        if verification_thesis_path and docx_path is not None:
            verification_resolved = str(Path(verification_thesis_path).expanduser().resolve())
            if verification_resolved != str(docx_path):
                path_mismatches.append(
                    {
                        "field": "docx_verification.thesis_path",
                        "expected": str(docx_path),
                        "actual": verification_resolved,
                    }
                )

    docx_exists = bool(docx_path and docx_path.exists())
    docx_size_bytes = docx_path.stat().st_size if docx_exists and docx_path is not None else 0
    docx_suffix_ok = bool(docx_path and docx_path.suffix.lower() == ".docx")
    docx_size_ok = docx_size_bytes >= MIN_FINAL_DOCX_SIZE_BYTES
    parse_payload: Dict[str, Any] = {}
    parseable = False

    if not docx_exists:
        issues.append("final_docx_missing")
    if docx_path is not None and not docx_suffix_ok:
        issues.append("final_docx_suffix_invalid")
    if docx_exists and not docx_size_ok:
        issues.append("final_docx_too_small")
    if docx_exists and docx_suffix_ok and docx_size_ok and docx_path is not None:
        try:
            parsed = quick_parse_docx(docx_path)
            parse_payload = {
                "paragraph_count": parsed.paragraph_count,
                "nonempty_paragraph_count": parsed.nonempty_paragraph_count,
                "heading_count": parsed.heading_count,
                "table_count": parsed.table_count,
                "section_count": parsed.section_count,
            }
            parseable = parsed.file_size_bytes >= MIN_FINAL_DOCX_SIZE_BYTES
        except Exception as exc:
            issues.append("final_docx_parse_failed")
            parse_payload = {"error": f"{type(exc).__name__}: {exc}"}

    if missing_artifacts:
        issues.append("artifact_missing")
    if path_mismatches:
        issues.append("artifact_docx_path_mismatch")

    passed = (
        not issues
        and not missing_artifacts
        and not path_mismatches
        and docx_exists
        and docx_suffix_ok
        and docx_size_ok
        and parseable
    )
    return {
        "passed": passed,
        "issues": issues,
        "artifact_complete": not missing_artifacts,
        "missing_artifacts": missing_artifacts,
        "final_docx_path": str(docx_path) if docx_path is not None else "",
        "final_docx_exists": docx_exists,
        "final_docx_suffix_ok": docx_suffix_ok,
        "final_docx_size_bytes": docx_size_bytes,
        "final_docx_size_ok": docx_size_ok,
        "final_docx_parseable": parseable,
        "parse_summary": parse_payload,
        "path_mismatches": path_mismatches,
    }
