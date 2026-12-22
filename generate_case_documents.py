from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import date
from pathlib import Path
import json
import re
from typing import Any

import yaml

from src.core.document_pipeline import (
    build_cover_metadata_payload,
    build_document_request,
    build_run_summary_payload,
    build_semantic_model_from_thesis_config,
    write_standard_artifacts,
)
from src.core.docx_parser import quick_parse_docx
from src.core.document_verifier import build_document_verification_report
from src.core.deliverable_finalizer import finalize_deliverable_docx
from src.core.format_profiles import resolve_school_format_profile
from src.core.output_coordinator import DocumentOutputCoordinator
from src.core.project_paths import get_project_paths
from src.core.proposal_builder import ProposalBuilder
from src.core.render_validator import validate_blank_numbered_pages
from src.core.style_lint import (
    build_style_anchor_from_paths,
    lint_thesis_style,
    rewrite_thesis_style,
)
from src.core.workflow import ThesisConfig, ThesisWorkflow


def load_case(case_path: Path) -> dict:
    return yaml.safe_load(case_path.read_text(encoding="utf-8")) or {}


def normalize_scalar_text(value: Any) -> str:
    """把 YAML 中可能被解析成 dict/list 的值还原为稳定字符串。"""
    if value is None:
        return ""
    if isinstance(value, dict):
        parts: list[str] = []
        for key, item in value.items():
            left = str(key or "").strip()
            right = normalize_scalar_text(item)
            if left and right:
                separator = "" if left.endswith((":", "：")) else ": "
                parts.append(f"{left}{separator}{right}")
            elif left:
                parts.append(left)
            elif right:
                parts.append(right)
        return " ".join(part for part in parts if part).strip()
    if isinstance(value, list):
        return "；".join(
            part for part in (normalize_scalar_text(item) for item in value) if part
        ).strip()
    return str(value).strip()


def normalize_string_list(value) -> list[str]:
    if isinstance(value, list):
        return [normalize_scalar_text(item) for item in value if normalize_scalar_text(item)]
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    return []


def build_reference_pool_summary(references: list[str], min_recent_ratio: float = 1.0, recent_window: int = 5) -> dict:
    current_year = date.today().year
    min_year = current_year - recent_window + 1
    years: list[int] = []
    for ref in references:
        match = re.search(r"(20\d{2})", ref)
        if match:
            years.append(int(match.group(1)))
    recent_count = sum(1 for year in years if year >= min_year)
    total_count = len(references)
    recent_ratio = recent_count / total_count if total_count else 0.0
    return {
        "total_count": total_count,
        "qualified_count": total_count,
        "duplicate_count": 0,
        "recent_years_window": recent_window,
        "min_recent_ratio": min_recent_ratio,
        "recent_count": recent_count,
        "recent_ratio": round(recent_ratio, 4),
        "passed": recent_ratio >= min_recent_ratio if total_count else False,
        "entries": [
            {
                "index": index + 1,
                "text": ref,
                "year": years[index] if index < len(years) else None,
            }
            for index, ref in enumerate(references)
        ],
    }


def build_proposal_payload(case_data: dict) -> dict:
    metadata = dict(case_data.get("metadata", {}) or {})
    proposal = dict(case_data.get("proposal", {}) or {})
    return {
        "student_id": str(metadata.get("student_id", "")).strip(),
        "student_name": str(metadata.get("student_name", "")).strip(),
        "teacher_name": str(metadata.get("advisor", "")).strip(),
        "teacher_title": str(proposal.get("teacher_title", "讲师")).strip(),
        "thesis_title": str(metadata.get("thesis_title", "")).strip(),
        "major": str(metadata.get("major", "")).strip(),
        "learning_center": str(metadata.get("learning_center", "")).strip(),
        "branch_school": str(metadata.get("branch_school", "")).strip(),
        "is_self_picked": bool(proposal.get("is_self_picked", True)),
        "is_practice_related": bool(proposal.get("is_practice_related", False)),
        "purpose_background": str(proposal.get("purpose_background", "")).strip(),
        "purpose_objective": str(proposal.get("purpose_objective", "")).strip(),
        "purpose_significance_theory": str(proposal.get("purpose_significance_theory", "")).strip(),
        "purpose_significance_practice": str(proposal.get("purpose_significance_practice", "")).strip(),
        "research_content": str(proposal.get("research_content", "")).strip(),
        "research_approach": str(proposal.get("research_approach", "")).strip(),
        "research_methods": str(proposal.get("research_methods", "")).strip(),
        "schedule": normalize_string_list(proposal.get("schedule", [])),
        "thesis_outline": str(proposal.get("thesis_outline", "")).strip(),
    }


def build_thesis_config(case_data: dict, school_profile: str) -> ThesisConfig:
    metadata = dict(case_data.get("metadata", {}) or {})
    thesis = dict(case_data.get("thesis", {}) or {})
    chapters = []
    for item in thesis.get("chapters", []) or []:
        if isinstance(item, dict):
            title = str(item.get("title", "")).strip()
        else:
            title = str(item).strip()
        if title:
            chapters.append({"title": title, "word_count": 1200})

    thesis_config = ThesisConfig(
        title=str(metadata.get("thesis_title", "")).strip(),
        topic=str(metadata.get("thesis_title", "")).strip(),
        major=str(metadata.get("major", "")).strip(),
        author=str(metadata.get("student_name", "")).strip(),
        student_id=str(metadata.get("student_id", "")).strip(),
        supervisor=str(metadata.get("advisor", "")).strip(),
        college=str(metadata.get("college", "")).strip(),
        chapters=chapters,
        abstract_cn=str(thesis.get("abstract_cn", "")).strip(),
        keywords_cn=normalize_string_list(thesis.get("keywords_cn", [])),
        sections={str(key).strip(): str(value).strip() for key, value in dict(thesis.get("sections", {}) or {}).items()},
        references=normalize_string_list(thesis.get("references", [])),
        school_profile=school_profile,
        reference_source_note="参考文献以近五年中文研究成果与政策文件为主，按正文引用顺序列示。",
        generation_mode="manual_case",
    )
    thesis_config.branch_school = str(metadata.get("branch_school", "")).strip()
    thesis_config.learning_center = str(metadata.get("learning_center", "")).strip()
    thesis_config.education_level = str(metadata.get("education_level", "本科")).strip()
    thesis_config.level = thesis_config.education_level
    thesis_config.degree_type = str(metadata.get("degree_type", "非学位")).strip()
    thesis_config.is_degree = bool(metadata.get("is_degree", False))
    return thesis_config


def build_style_lint_report(thesis_config: ThesisConfig, template_anchor_path: Path) -> tuple[dict, dict]:
    anchor = build_style_anchor_from_paths([template_anchor_path])
    full_text_parts = [thesis_config.abstract_cn] + [
        thesis_config.sections.get(chapter["title"], "") for chapter in thesis_config.chapters
    ]
    full_text = "\n\n".join(part for part in full_text_parts if str(part).strip())
    normalized_full_text = rewrite_thesis_style(full_text, anchor=anchor)
    report = lint_thesis_style(
        normalized_full_text,
        anchor=anchor,
        protected_phrases=[
            thesis_config.title,
            "富川瑶族自治县",
            "政务服务效能",
            "数字政府",
            "县域政务服务",
            "高效办成一件事",
        ],
    ).to_dict()
    report["gating_enabled"] = True
    return report, (asdict(anchor) if anchor is not None else {})

def build_style_lint_report_from_docx(
    thesis_config: ThesisConfig,
    template_anchor_path: Path,
    docx_path: Path,
) -> tuple[dict, dict]:
    anchor = build_style_anchor_from_paths([template_anchor_path])
    parsed = quick_parse_docx(docx_path, include_tables_in_import=False)

    content_started = False
    content_lines: list[str] = []
    for paragraph in parsed.paragraphs:
        text = str(paragraph or "").strip()
        if not text:
            continue
        if not content_started and re.match(r"^[一二三四五六七八九十]+、", text):
            content_started = True
        if not content_started:
            continue
        if text == "参考文献":
            break
        if re.fullmatch(r"[IVXLCDM\d]+", text):
            continue
        if "................................................................" in text:
            continue
        content_lines.append(text)

    normalized_full_text = "\n\n".join(content_lines).strip()
    if not normalized_full_text:
        return build_style_lint_report(thesis_config, template_anchor_path)

    report = lint_thesis_style(
        normalized_full_text,
        anchor=anchor,
        protected_phrases=[
            thesis_config.title,
            "富川瑶族自治县",
            "政务服务效能",
            "数字政府",
            "县域政务服务",
            "高效办成一件事",
        ],
    ).to_dict()
    report["gating_enabled"] = True
    report["source"] = "parsed_docx"
    report["parsed_paragraph_count"] = len(content_lines)
    return report, (asdict(anchor) if anchor is not None else {})


def render_validation_to_dict(result) -> dict:
    return {
        "available": bool(result.available),
        "passed": bool(result.passed),
        "message": str(result.message),
        "page_metrics": list(result.page_metrics or []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="按案例配置生成开题报告与论文正文 Word。")
    parser.add_argument(
        "case_path",
        nargs="?",
        default="configs/luo_yongliang_case.yaml",
        help="案例配置 YAML 路径",
    )
    args = parser.parse_args()

    project_paths = get_project_paths()
    case_path = Path(args.case_path).expanduser().resolve()
    case_data = load_case(case_path)
    metadata = dict(case_data.get("metadata", {}) or {})
    school_profile = str((case_data.get("case", {}) or {}).get("school_profile", "guokai_default")).strip() or "guokai_default"
    profile = resolve_school_format_profile(school_profile)
    coordinator = DocumentOutputCoordinator(project_paths)

    proposal_payload = build_proposal_payload(case_data)
    proposal_output_path = coordinator.proposal_output_path(
        student_name=str(metadata.get("student_name", "")).strip(),
        major=str(metadata.get("major", "")).strip(),
        title=str(metadata.get("thesis_title", "")).strip(),
        student_id=str(metadata.get("student_id", "")).strip(),
    )
    proposal_builder = ProposalBuilder(profile=profile)
    actual_proposal_path = Path(proposal_builder.build(proposal_payload, str(proposal_output_path))).resolve()

    thesis_config = build_thesis_config(case_data, school_profile)
    thesis_config.reference_pool_summary = build_reference_pool_summary(
        thesis_config.references,
        min_recent_ratio=float(getattr(profile, "references_min_recent_ratio", 1.0) or 1.0),
        recent_window=int(getattr(profile, "references_recent_years_window", 5) or 5),
    )
    style_lint_report, style_anchor = build_style_lint_report(
        thesis_config,
        project_paths.template_path("guokai_reference_sample.docx"),
    )
    thesis_config.style_lint_report = style_lint_report
    thesis_config.style_anchor = style_anchor

    workflow = ThesisWorkflow(init_generator=False)
    thesis_output_path = coordinator.thesis_output_path(
        student_name=thesis_config.author,
        major=thesis_config.major,
        title=thesis_config.title,
        student_id=thesis_config.student_id,
    )
    actual_thesis_path = workflow._build_document(thesis_config, thesis_output_path).resolve()

    # 案例入口也必须经过与正式工作流相同的终稿收口。此前这里直接验收
    # _build_document 的中间稿，导致目录仍保留旧标题、封面和目录样式未按 profile 收敛。
    cover_metadata = build_cover_metadata_payload(profile=profile, thesis_config=thesis_config)
    finalization_report = finalize_deliverable_docx(
        actual_thesis_path,
        school_profile=profile,
        cover_metadata=cover_metadata,
        thesis_title=thesis_config.title,
    )

    render_validation = validate_blank_numbered_pages(actual_thesis_path)
    thesis_config.render_validation = render_validation_to_dict(render_validation)
    style_lint_report, style_anchor = build_style_lint_report_from_docx(
        thesis_config,
        project_paths.template_path("guokai_reference_sample.docx"),
        actual_thesis_path,
    )
    thesis_config.style_lint_report = style_lint_report
    thesis_config.style_anchor = style_anchor

    semantic_model = build_semantic_model_from_thesis_config(
        thesis_config,
        mode="thesis",
        school_profile=profile,
    )
    build_request = build_document_request(
        mode="thesis",
        school_profile=profile.name,
        output_path=str(actual_thesis_path),
        metadata=cover_metadata,
        content={
            "chapter_titles": [chapter["title"] for chapter in thesis_config.chapters],
            "abstract_length": len(thesis_config.abstract_cn),
        },
        references=thesis_config.references,
    )
    stage_summary = {
        "outline": {"status": "success", "source": "case_yaml"},
        "references": {
            "status": "success",
            "qualified_count": thesis_config.reference_pool_summary.get("qualified_count", 0),
            "recent_ratio": thesis_config.reference_pool_summary.get("recent_ratio", 0.0),
        },
        "chapters": {
            "status": "success",
            "chapter_count": len(thesis_config.chapters),
        },
        "abstract": {
            "status": "success",
            "abstract_length": len(thesis_config.abstract_cn),
        },
        "document": {
            "status": "success",
            "thesis_path": str(actual_thesis_path),
        },
    }

    provisional_run_summary = build_run_summary_payload(
        build_request=build_request,
        thesis_config=thesis_config,
        output_path=actual_thesis_path,
        stage_summary=stage_summary,
        semantic_model=semantic_model,
    )

    verification_report = build_document_verification_report(
        actual_thesis_path,
        student_name=thesis_config.author,
        thesis_title=thesis_config.title,
        chapter_titles=[chapter["title"] for chapter in thesis_config.chapters],
        run_summary=provisional_run_summary,
        qualified_reference_count=int(thesis_config.reference_pool_summary.get("qualified_count", 0) or 0),
        abstract_source="case_yaml",
        min_abstract_length=200,
        min_chapter_count=len(thesis_config.chapters),
        min_reference_count=min(10, len(thesis_config.references)),
        include_summary_consistency=True,
        school_profile=profile,
        cover_metadata=cover_metadata,
        style_lint_report=style_lint_report,
        enforce_reference_only_cited=True,
    )
    thesis_config.docx_verification = verification_report

    final_run_summary = build_run_summary_payload(
        build_request=build_request,
        thesis_config=thesis_config,
        output_path=actual_thesis_path,
        stage_summary=stage_summary,
        semantic_model=semantic_model,
    )
    thesis_config.run_summary = final_run_summary

    verification_report = build_document_verification_report(
        actual_thesis_path,
        student_name=thesis_config.author,
        thesis_title=thesis_config.title,
        chapter_titles=[chapter["title"] for chapter in thesis_config.chapters],
        run_summary=final_run_summary,
        qualified_reference_count=int(thesis_config.reference_pool_summary.get("qualified_count", 0) or 0),
        abstract_source="case_yaml",
        min_abstract_length=200,
        min_chapter_count=len(thesis_config.chapters),
        min_reference_count=min(10, len(thesis_config.references)),
        include_summary_consistency=True,
        school_profile=profile,
        cover_metadata=cover_metadata,
        style_lint_report=style_lint_report,
        enforce_reference_only_cited=True,
    )
    thesis_config.docx_verification = verification_report

    artifact_paths = write_standard_artifacts(
        output_path=actual_thesis_path,
        run_summary=final_run_summary,
        reference_pool_summary=thesis_config.reference_pool_summary,
        style_lint_report=style_lint_report,
        docx_verification=verification_report,
        render_validation=thesis_config.render_validation,
        semantic_model=semantic_model,
        revision_report={"available": False, "mode": "thesis"},
    )

    result_payload = {
        "proposal_path": str(actual_proposal_path),
        "thesis_path": str(actual_thesis_path),
        "artifact_paths": artifact_paths,
        "verification_overall_result": verification_report.get("overall_result", ""),
        "style_lint_passed": style_lint_report.get("passed", False),
    }
    print(json.dumps(result_payload, ensure_ascii=False, indent=2))
    return 0 if verification_report.get("overall_result") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
