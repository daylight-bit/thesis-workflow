"""论文文档统一管线共享服务。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .document_pipeline_models import (
    DocumentBuildRequest,
    DocumentBuildResult,
    DocumentSemanticModel,
    RevisionRequest,
)
from .format_profiles import resolve_school_format_profile
from .optional_features import optional_feature_summary
from .output_organization import artifact_directory_for_output
from .task_package import build_draft_task_package, validate_task_package


STANDARD_ARTIFACT_FILENAMES = {
    "task_state_path": "task_state.json",
    "run_summary_path": "run_summary.json",
    "reference_pool_path": "reference_pool.json",
    "style_lint_report_path": "style_lint_report.json",
    "docx_verification_path": "docx_verification.json",
    "render_validation_path": "render_validation.json",
    "citation_alignment_report_path": "citation_alignment_report.json",
    "semantic_model_path": "semantic_model.json",
    "revision_report_path": "revision_report.json",
    "memory_ingest_report_path": "memory_ingest_report.json",
    "spec_promotion_report_path": "spec_promotion_report.json",
    "trellis_task_snapshot_path": "trellis_task_snapshot.json",
    "task_package_path": "task_package.json",
    "material_manifest_path": "material_manifest.json",
    "document_spec_path": "document_spec.json",
}


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_heading_text(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return ""
    value = re.sub(r"^[#*]+\s*", "", value)
    value = re.sub(r"^第[一二三四五六七八九十百千万零〇0-9]+章\s*", "", value)
    value = re.sub(r"^[一二三四五六七八九十百千万零〇0-9]+[、.]\s*", "", value)
    value = re.sub(r"^[（(][一二三四五六七八九十百千万零〇0-9]+[)）]\s*", "", value)
    value = re.sub(r"^\d+(?:\.\d+){0,3}[、.]?\s*", "", value)
    return value.strip()


def _split_paragraph_blocks(text: str) -> List[str]:
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    return [block.strip() for block in re.split(r"\n\s*\n", normalized) if block.strip()]


def build_cover_metadata_payload(
    *,
    profile: Optional[object] = None,
    thesis_config: Optional[object] = None,
    metadata: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    """统一构建封面元数据。"""
    resolved_profile = resolve_school_format_profile(profile or getattr(thesis_config, "school_profile", None))
    payload: Dict[str, str] = {
        "school_name": _clean_text(getattr(resolved_profile, "school_name", "")),
        "branch_school": "",
        "college": "",
        "learning_center": "",
        "student_name": "",
        "student_id": "",
        "major": "",
        "thesis_title": "",
        "advisor": "",
        "advisor_title": "",
    }

    if thesis_config is not None:
        payload.update(
            {
                "branch_school": _clean_text(
                    getattr(thesis_config, "branch_school", "") or getattr(thesis_config, "college", "")
                ),
                "college": _clean_text(getattr(thesis_config, "college", "")),
                "learning_center": _clean_text(getattr(thesis_config, "learning_center", "")),
                "student_name": _clean_text(
                    getattr(thesis_config, "author", "") or getattr(thesis_config, "student_name", "")
                ),
                "student_id": _clean_text(getattr(thesis_config, "student_id", "")),
                "major": _clean_text(getattr(thesis_config, "major", "")),
                "thesis_title": _clean_text(
                    getattr(thesis_config, "title", "") or getattr(thesis_config, "topic", "")
                ),
                "advisor": _clean_text(
                    getattr(thesis_config, "supervisor", "") or getattr(thesis_config, "advisor", "")
                ),
                "advisor_title": _clean_text(getattr(thesis_config, "advisor_title", "")),
            }
        )

    for key, value in dict(metadata or {}).items():
        cleaned = _clean_text(value)
        if cleaned:
            payload[str(key)] = cleaned

    return payload


def build_document_request(
    *,
    mode: str,
    school_profile: str,
    task_id: str = "",
    memory_bucket: str = "",
    source_docx: str = "",
    output_path: str = "",
    metadata: Optional[Mapping[str, Any]] = None,
    content: Optional[Mapping[str, Any]] = None,
    references: Optional[Iterable[str]] = None,
    revision_instructions: Optional[Iterable[str]] = None,
    rule_pack_path: str = "",
    content_source_path: str = "",
    rewrite_policy: Optional[Mapping[str, Any]] = None,
    import_options: Optional[Mapping[str, Any]] = None,
    truth_sources: Optional[Mapping[str, Any]] = None,
    preloaded_rule_refs: Optional[Iterable[str]] = None,
    material_manifest: Optional[Mapping[str, Any]] = None,
    document_spec: Optional[Mapping[str, Any]] = None,
    task_package: Optional[Mapping[str, Any]] = None,
) -> DocumentBuildRequest:
    """构建统一的文档请求对象。"""
    resolved_package = dict(task_package or {})
    if not resolved_package:
        resolved_package = build_draft_task_package(
            mode=str(mode or "").strip() or "thesis",
            school_profile=str(school_profile or "").strip() or resolve_school_format_profile(None).name,
            metadata=metadata,
            material_manifest=material_manifest,
            document_spec=document_spec,
        )
    package_report = validate_task_package(resolved_package, require_formal=False)
    if not package_report["passed"]:
        raise ValueError("统一任务包无效：" + "、".join(package_report["failures"]))
    resolved_manifest = dict(material_manifest or resolved_package.get("material_manifest", {}) or {})
    resolved_spec = dict(document_spec or resolved_package.get("document_spec", {}) or {})
    return DocumentBuildRequest(
        mode=str(mode or "").strip() or "thesis",
        school_profile=str(school_profile or "").strip() or resolve_school_format_profile(None).name,
        task_id=str(task_id or "").strip(),
        memory_bucket=str(memory_bucket or "").strip(),
        source_docx=str(source_docx or "").strip(),
        output_path=str(output_path or "").strip(),
        metadata=dict(metadata or {}),
        content=dict(content or {}),
        references=[str(item or "").strip() for item in (references or []) if str(item or "").strip()],
        revision_instructions=[
            str(item or "").strip()
            for item in (revision_instructions or [])
            if str(item or "").strip()
        ],
        rule_pack_path=str(rule_pack_path or "").strip(),
        content_source_path=str(content_source_path or "").strip(),
        rewrite_policy=dict(rewrite_policy or {}),
        import_options=dict(import_options or {}),
        truth_sources=dict(truth_sources or {}),
        preloaded_rule_refs=[
            str(item or "").strip()
            for item in (preloaded_rule_refs or [])
            if str(item or "").strip()
        ],
        material_manifest=resolved_manifest,
        document_spec=resolved_spec,
        task_package=resolved_package,
    )


def build_semantic_model(
    *,
    mode: str,
    school_profile: str,
    cover_metadata: Optional[Mapping[str, str]] = None,
    source_docx: str = "",
    abstract_text: str = "",
    keywords: Optional[Iterable[str]] = None,
    sections: Optional[Iterable[Mapping[str, Any]]] = None,
    references: Optional[Iterable[str]] = None,
    revision_marks: Optional[Iterable[Mapping[str, Any]]] = None,
    validation_context: Optional[Mapping[str, Any]] = None,
    rewrite_trace: Optional[Iterable[Mapping[str, Any]]] = None,
    source_manifest: Optional[Mapping[str, Any]] = None,
    required_section_status: Optional[Mapping[str, Any]] = None,
) -> DocumentSemanticModel:
    """构建统一语义模型。"""
    front_matter_blocks: List[Dict[str, Any]] = []
    if _clean_text(abstract_text):
        front_matter_blocks.append(
            {
                "kind": "abstract",
                "title": "摘要",
                "content": _clean_text(abstract_text),
                "paragraphs": _split_paragraph_blocks(abstract_text),
            }
        )
    keyword_items = [str(item or "").strip() for item in (keywords or []) if str(item or "").strip()]
    if keyword_items:
        front_matter_blocks.append(
            {
                "kind": "keywords",
                "title": "关键词",
                "items": keyword_items,
            }
        )

    body_sections: List[Dict[str, Any]] = []
    for order, item in enumerate(sections or [], start=1):
        title = str((item or {}).get("title", "") or "").strip()
        content = str((item or {}).get("content", "") or "").strip()
        body_sections.append(
            {
                "order": order,
                "title": title,
                "normalized_title": _normalize_heading_text(title),
                "level": int((item or {}).get("level", 1) or 1),
                "content": content,
                "paragraphs": _split_paragraph_blocks(content),
            }
        )

    return DocumentSemanticModel(
        mode=str(mode or "").strip() or "thesis",
        school_profile=str(school_profile or "").strip(),
        source_docx=str(source_docx or "").strip(),
        cover_metadata={str(key): _clean_text(value) for key, value in dict(cover_metadata or {}).items()},
        front_matter_blocks=front_matter_blocks,
        body_sections=body_sections,
        references=[str(item or "").strip() for item in (references or []) if str(item or "").strip()],
        revision_marks=[dict(item or {}) for item in (revision_marks or [])],
        validation_context=dict(validation_context or {}),
        rewrite_trace=[dict(item or {}) for item in (rewrite_trace or [])],
        source_manifest=dict(source_manifest or {}),
        required_section_status=dict(required_section_status or {}),
    )


def build_semantic_model_from_thesis_config(
    thesis_config: Any,
    *,
    mode: str = "thesis",
    school_profile: Optional[object] = None,
    source_docx: str = "",
    revision_marks: Optional[Iterable[Mapping[str, Any]]] = None,
) -> DocumentSemanticModel:
    """从 ThesisConfig 兼容对象构建统一语义模型。"""
    resolved_profile = resolve_school_format_profile(school_profile or getattr(thesis_config, "school_profile", None))
    chapters = list(getattr(thesis_config, "chapters", []) or [])
    sections_map = dict(getattr(thesis_config, "sections", {}) or {})
    ordered_sections: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()

    for item in chapters:
        title = str((item or {}).get("title", "") or "").strip()
        if not title:
            continue
        seen_titles.add(title)
        ordered_sections.append(
            {
                "title": title,
                "level": int((item or {}).get("level", 1) or 1),
                "content": str(sections_map.get(title, "") or "").strip(),
            }
        )

    for title, content in sections_map.items():
        clean_title = str(title or "").strip()
        if not clean_title or clean_title in seen_titles:
            continue
        ordered_sections.append(
            {
                "title": clean_title,
                "level": 1,
                "content": str(content or "").strip(),
            }
        )

    validation_context = {
        "chapter_titles": [item["title"] for item in ordered_sections if item.get("title")],
        "used_citation_ids": list(getattr(thesis_config, "used_citation_ids", []) or []),
        "style_anchor": dict(getattr(thesis_config, "style_anchor", {}) or {}),
        "style_lint_report": dict(getattr(thesis_config, "style_lint_report", {}) or {}),
        "required_sections": list(getattr(resolved_profile, "thesis_required_sections", ()) or ()),
        "title_language_policy": str(getattr(resolved_profile, "title_language_policy", "") or ""),
    }

    return build_semantic_model(
        mode=mode,
        school_profile=resolved_profile.name,
        cover_metadata=build_cover_metadata_payload(profile=resolved_profile, thesis_config=thesis_config),
        source_docx=source_docx,
        abstract_text=str(getattr(thesis_config, "abstract_cn", "") or "").strip(),
        keywords=list(getattr(thesis_config, "keywords_cn", []) or []),
        sections=ordered_sections,
        references=list(getattr(thesis_config, "references", []) or []),
        revision_marks=revision_marks,
        validation_context=validation_context,
    )


def build_standard_artifact_paths(output_path: str | Path) -> Dict[str, Path]:
    """统一生成隐藏的验收材料路径，不与交付 Word 混在一起。"""
    artifact_dir = artifact_directory_for_output(output_path)
    return {
        key: artifact_dir / filename
        for key, filename in STANDARD_ARTIFACT_FILENAMES.items()
    }


def _collect_required_section_warnings(
    semantic_model: Optional[DocumentSemanticModel],
    profile: Optional[object],
) -> List[str]:
    if semantic_model is None:
        return []
    resolved_profile = resolve_school_format_profile(profile or semantic_model.school_profile)
    required_sections = [
        _normalize_heading_text(item)
        for item in (getattr(resolved_profile, "thesis_required_sections", ()) or ())
        if _normalize_heading_text(item)
    ]
    if not required_sections:
        return []
    present_titles = {
        _normalize_heading_text(item.get("title", ""))
        for item in (semantic_model.body_sections or [])
        if _normalize_heading_text(item.get("title", ""))
    }
    missing = [item for item in required_sections if item not in present_titles]
    if not missing:
        return []
    return ["缺少学校档案要求的章节：" + "、".join(missing)]


def build_run_summary_payload(
    *,
    build_request: Optional[DocumentBuildRequest],
    thesis_config: Optional[Any],
    output_path: str | Path,
    stage_summary: Mapping[str, Any],
    semantic_model: Optional[DocumentSemanticModel] = None,
    warnings: Optional[Iterable[str]] = None,
    reference_summary: Optional[Mapping[str, Any]] = None,
    style_lint_report: Optional[Mapping[str, Any]] = None,
    render_validation: Optional[Mapping[str, Any]] = None,
    docx_verification: Optional[Mapping[str, Any]] = None,
    layout_template_info: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """统一构建运行摘要。"""
    resolved_output = Path(output_path).expanduser().resolve()
    collected_warnings = [str(item or "").strip() for item in (warnings or []) if str(item or "").strip()]
    explicit_reference_summary = dict(reference_summary or {})
    explicit_style_lint_report = dict(style_lint_report or {})
    explicit_render_validation = dict(render_validation or {})
    explicit_docx_verification = dict(docx_verification or {})
    explicit_layout_template_info = dict(layout_template_info or {})

    generation_mode = ""
    school_profile = ""
    reference_summary: Dict[str, Any] = {}
    style_lint_report: Dict[str, Any] = {}
    render_validation: Dict[str, Any] = {}
    docx_verification: Dict[str, Any] = {}
    layout_template: Dict[str, Any] = {}
    use_topic_lit_finder = False

    if thesis_config is not None:
        generation_mode = str(getattr(thesis_config, "generation_mode", "") or "")
        school_profile = str(getattr(thesis_config, "school_profile", "") or "")
        reference_summary = dict(getattr(thesis_config, "reference_pool_summary", {}) or {})
        style_lint_report = dict(getattr(thesis_config, "style_lint_report", {}) or {})
        render_validation = dict(getattr(thesis_config, "render_validation", {}) or {})
        docx_verification = dict(getattr(thesis_config, "docx_verification", {}) or {})
        layout_template = dict(getattr(thesis_config, "layout_template_info", {}) or {})
        use_topic_lit_finder = bool(getattr(thesis_config, "use_topic_lit_finder", False))

    if build_request is not None and not school_profile:
        school_profile = build_request.school_profile

    if explicit_reference_summary:
        reference_summary = explicit_reference_summary
    else:
        reference_summary = dict(reference_summary or {})
    if explicit_style_lint_report:
        style_lint_report = explicit_style_lint_report
    else:
        style_lint_report = dict(style_lint_report or {})
    if explicit_render_validation:
        render_validation = explicit_render_validation
    else:
        render_validation = dict(render_validation or {})
    if explicit_docx_verification:
        docx_verification = explicit_docx_verification
    else:
        docx_verification = dict(docx_verification or {})
    if explicit_layout_template_info:
        layout_template = explicit_layout_template_info
    else:
        layout_template = dict(layout_template or {})

    truth_sources = dict(getattr(build_request, "truth_sources", {}) or {}) if build_request is not None else {}
    official_baseline_docx = str(
        truth_sources.get("official_baseline_docx", "")
        or layout_template.get("official_baseline_docx", "")
        or ""
    )
    official_baseline_signature = dict(
        truth_sources.get("official_baseline_signature", {})
        or layout_template.get("official_baseline_signature", {})
        or {}
    )
    runtime_template_docx = str(
        truth_sources.get("runtime_template_docx", "")
        or layout_template.get("layout_template_path", "")
        or ""
    )
    runtime_template_signature = dict(
        truth_sources.get("runtime_template_signature", {})
        or layout_template.get("runtime_template_signature", {})
        or {}
    )
    official_template_baseline_check = bool(
        truth_sources.get("official_template_baseline_check", layout_template.get("official_template_baseline_check", False))
    )
    official_template_baseline_mismatches = list(
        truth_sources.get("official_template_baseline_mismatches", layout_template.get("official_template_baseline_mismatches", []))
        or []
    )
    writing_spec_docx = str(truth_sources.get("writing_spec_docx", "") or "")
    writing_spec_sha256 = str(truth_sources.get("writing_spec_sha256", "") or "")
    writing_spec_mode = str(truth_sources.get("writing_spec_mode", "") or "")
    writing_spec_available = bool(truth_sources.get("writing_spec_available", False))
    official_format_doc = str(
        truth_sources.get("official_format_doc", "")
        or layout_template.get("official_format_doc", "")
        or ""
    )
    official_format_mirror_docx = str(
        truth_sources.get("official_format_mirror_docx", "")
        or layout_template.get("official_format_mirror_docx", "")
        or ""
    )
    official_format_signature = dict(
        truth_sources.get("official_format_signature", {})
        or layout_template.get("official_format_signature", {})
        or {}
    )
    format_baseline_check = str(
        truth_sources.get("format_baseline_check", "")
        or layout_template.get("format_baseline_check", "")
        or ""
    )
    phase_timings: Dict[str, Any] = {}
    for stage_name, stage_payload in dict(stage_summary or {}).items():
        if not isinstance(stage_payload, Mapping):
            continue
        elapsed_value = stage_payload.get("elapsed_sec")
        if isinstance(elapsed_value, (int, float)):
            phase_timings[f"{stage_name}_sec"] = float(elapsed_value)
        nested_timings = dict(stage_payload.get("phase_timings", {}) or {})
        for key, value in nested_timings.items():
            if isinstance(value, (int, float)):
                phase_timings[str(key)] = float(value)
    if isinstance(render_validation, Mapping):
        for key, value in dict(render_validation.get("phase_timings", {}) or {}).items():
            if isinstance(value, (int, float)):
                phase_timings[str(key)] = float(value)
    if isinstance(docx_verification, Mapping):
        for key, value in dict(docx_verification.get("phase_timings", {}) or {}).items():
            if isinstance(value, (int, float)):
                phase_timings[str(key)] = float(value)

    full_render_regression_confirmed = bool(
        dict(stage_summary or {}).get("full_render_regression_confirmed", False)
        or truth_sources.get("full_render_regression_confirmed", False)
    )

    return {
        "generation_mode": generation_mode,
        "mode": build_request.mode if build_request is not None else "",
        "trellis_task_id": build_request.task_id if build_request is not None else "",
        "memory_hits": list(getattr(build_request, "preloaded_rule_refs", []) or []),
        "promoted_rule_ids": [],
        "use_topic_lit_finder": use_topic_lit_finder,
        "school_profile": school_profile,
        "request_summary": build_request.to_dict() if build_request is not None else {},
        "stage_summary": dict(stage_summary or {}),
        "reference_summary": reference_summary,
        "style_lint": style_lint_report,
        "layout_template": layout_template,
        "layout_template_source": str(layout_template.get("layout_template_source", "") or ""),
        "layout_template_mode": str(layout_template.get("layout_template_mode", "") or ""),
        "legacy_reference_sample_used": bool(layout_template.get("legacy_reference_sample_used", False)),
        "official_baseline_docx": official_baseline_docx,
        "official_baseline_signature": official_baseline_signature,
        "runtime_template_docx": runtime_template_docx,
        "runtime_template_signature": runtime_template_signature,
        "official_template_baseline_check": official_template_baseline_check,
        "official_template_baseline_mismatches": official_template_baseline_mismatches,
        "writing_spec_docx": writing_spec_docx,
        "writing_spec_sha256": writing_spec_sha256,
        "writing_spec_available": writing_spec_available,
        "writing_spec_mode": writing_spec_mode,
        "official_format_doc": official_format_doc,
        "official_format_mirror_docx": official_format_mirror_docx,
        "official_format_signature": official_format_signature,
        "format_baseline_check": format_baseline_check,
        "optional_features": optional_feature_summary(),
        "phase_timings": phase_timings,
        "full_render_regression_confirmed": full_render_regression_confirmed,
        "render_validation": render_validation,
        "verification": {
            "overall_result": docx_verification.get("overall_result", ""),
            "check_count": len(docx_verification.get("checks", []) or []),
        },
        "semantic_model_overview": {
            "body_section_count": len(getattr(semantic_model, "body_sections", []) or []),
            "reference_count": len(getattr(semantic_model, "references", []) or []),
            "revision_mark_count": len(getattr(semantic_model, "revision_marks", []) or []),
        },
        "warnings": collected_warnings,
        "output": {
            "thesis_path": str(resolved_output),
            "thesis_size_bytes": resolved_output.stat().st_size if resolved_output.exists() else 0,
        },
    }


def write_standard_artifacts(
    *,
    output_path: str | Path,
    run_summary: Mapping[str, Any],
    reference_pool_summary: Optional[Mapping[str, Any]] = None,
    style_lint_report: Optional[Mapping[str, Any]] = None,
    docx_verification: Optional[Mapping[str, Any]] = None,
    render_validation: Optional[Mapping[str, Any]] = None,
    citation_alignment_report: Optional[Mapping[str, Any]] = None,
    semantic_model: Optional[DocumentSemanticModel] = None,
    revision_report: Optional[Mapping[str, Any]] = None,
    memory_ingest_report: Optional[Mapping[str, Any]] = None,
    spec_promotion_report: Optional[Mapping[str, Any]] = None,
    trellis_task_snapshot: Optional[Mapping[str, Any]] = None,
    task_package: Optional[Mapping[str, Any]] = None,
    material_manifest: Optional[Mapping[str, Any]] = None,
    document_spec: Optional[Mapping[str, Any]] = None,
    task_state: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    """统一写出结构化产物。"""
    artifact_paths = build_standard_artifact_paths(output_path)
    payloads: Dict[str, Any] = {
        "task_state_path": dict(task_state or {}),
        "run_summary_path": dict(run_summary or {}),
        "reference_pool_path": dict(reference_pool_summary or {}),
        "style_lint_report_path": dict(style_lint_report or {}),
        "docx_verification_path": dict(docx_verification or {}),
        "render_validation_path": dict(render_validation or {}),
        "citation_alignment_report_path": dict(citation_alignment_report or {"available": False}),
        "semantic_model_path": semantic_model.to_dict() if semantic_model is not None else {},
        "revision_report_path": dict(revision_report or {"available": False}),
        "memory_ingest_report_path": dict(memory_ingest_report or {"available": False}),
        "spec_promotion_report_path": dict(spec_promotion_report or {"available": False}),
        "trellis_task_snapshot_path": dict(trellis_task_snapshot or {"available": False}),
        "task_package_path": dict(task_package or {}),
        "material_manifest_path": dict(material_manifest or {}),
        "document_spec_path": dict(document_spec or {}),
    }

    for key, path in artifact_paths.items():
        path.write_text(
            json.dumps(payloads.get(key, {}), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return {key: str(value) for key, value in artifact_paths.items()}


def build_document_result(
    *,
    mode: str,
    school_profile: str,
    output_path: str | Path,
    verification_path: str | Path = "",
    artifact_paths: Optional[Mapping[str, str]] = None,
    overall_result: str = "",
    cover_metadata: Optional[Mapping[str, str]] = None,
    style_lint_report: Optional[Mapping[str, Any]] = None,
    render_validation: Optional[Mapping[str, Any]] = None,
    reference_pool_summary: Optional[Mapping[str, Any]] = None,
    semantic_model: Optional[DocumentSemanticModel] = None,
    profile: Optional[object] = None,
    extra: Optional[Mapping[str, Any]] = None,
    verification_gate_summary: Optional[Mapping[str, Any]] = None,
    memory_updates: Optional[Mapping[str, Any]] = None,
) -> DocumentBuildResult:
    """统一构建文档结果对象。"""
    warnings = _collect_required_section_warnings(semantic_model, profile)
    return DocumentBuildResult(
        mode=str(mode or "").strip() or "thesis",
        school_profile=str(school_profile or "").strip(),
        output_path=str(Path(output_path).expanduser().resolve()),
        verification_path=str(Path(verification_path).expanduser().resolve()) if verification_path else "",
        artifact_paths={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
        overall_result=str(overall_result or "").strip(),
        warnings=warnings,
        cover_metadata={str(key): _clean_text(value) for key, value in dict(cover_metadata or {}).items()},
        style_lint_passed=(
            None
            if style_lint_report is None
            else bool(dict(style_lint_report or {}).get("passed", False))
        ),
        render_validation_passed=(
            None
            if render_validation is None
            else bool(dict(render_validation or {}).get("passed", False))
        ),
        reference_recent_ratio=(
            None
            if reference_pool_summary is None
            else float(dict(reference_pool_summary or {}).get("recent_ratio", 0.0) or 0.0)
        ),
        verification_gate_summary=dict(verification_gate_summary or {}),
        memory_updates=dict(memory_updates or {}),
        extra=dict(extra or {}),
    )


def build_revision_report_payload(
    *,
    request: RevisionRequest,
    applied_steps: Optional[Iterable[Mapping[str, Any]]] = None,
    output_path: str | Path = "",
    style_lint_report: Optional[Mapping[str, Any]] = None,
    verification_overall_result: str = "",
) -> Dict[str, Any]:
    """统一构建导师意见修订报告。"""
    normalized_steps = [dict(item or {}) for item in (applied_steps or [])]
    return {
        "available": True,
        "request": request.to_dict(),
        "applied_steps": normalized_steps,
        "instruction_count": len(request.normalized_instructions()),
        "output_path": str(Path(output_path).expanduser().resolve()) if output_path else "",
        "style_lint_passed": bool(dict(style_lint_report or {}).get("passed", False)),
        "verification_overall_result": str(verification_overall_result or ""),
    }
