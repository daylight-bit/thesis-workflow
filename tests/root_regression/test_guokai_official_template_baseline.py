from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.document_pipeline import build_document_request, build_run_summary_payload
from src.core.format_profiles import resolve_school_format_profile
from src.core.guokai_template_policy import (
    collect_guokai_official_template_baseline_report,
    collect_guokai_writing_spec_report,
    build_layout_template_info,
    get_guokai_official_baseline_path,
    get_guokai_official_template_path,
)
from src.core.trellis_runtime import build_truth_sources_payload


def test_guokai_official_baseline_matches_runtime_template() -> None:
    profile = resolve_school_format_profile("guokai_default")

    report = collect_guokai_official_template_baseline_report(profile=profile)

    assert report["required"] is True
    assert report["available"] is True
    assert report["passed"] is True
    assert Path(report["official_baseline_docx"]).exists()
    assert Path(report["runtime_template_docx"]).exists()
    assert report["mismatched_fields"] == []


def test_guokai_official_baseline_detects_runtime_template_mismatch() -> None:
    profile = resolve_school_format_profile("guokai_default")
    baseline_path = get_guokai_official_baseline_path()

    with TemporaryDirectory(prefix="guokai_baseline_mismatch_") as temp_dir:
        mismatch_path = Path(temp_dir) / "mismatch.docx"
        doc = Document()
        doc.add_paragraph("不是国开模板")
        doc.save(str(mismatch_path))

        report = collect_guokai_official_template_baseline_report(
            profile=profile,
            official_baseline_docx=baseline_path,
            runtime_template_docx=mismatch_path,
        )

    assert report["required"] is True
    assert report["available"] is True
    assert report["passed"] is False
    assert report["mismatched_fields"]


def test_guokai_baseline_info_is_written_to_truth_sources_and_run_summary() -> None:
    profile = resolve_school_format_profile("guokai_default")
    truth_sources = build_truth_sources_payload(
        school_profile=profile,
        source_docx="sample.docx",
        output_path="sample_output.docx",
    )
    layout_template_info = build_layout_template_info(
        profile=profile,
        layout_template_mode="test",
        runtime_template_path=get_guokai_official_template_path(),
        legacy_reference_sample_used=False,
    )
    build_request = build_document_request(
        mode="revision",
        school_profile=profile.name,
        source_docx="sample.docx",
        output_path="sample_output.docx",
        metadata={"student_name": "测试学生"},
        truth_sources=truth_sources,
    )

    run_summary = build_run_summary_payload(
        build_request=build_request,
        thesis_config=None,
        output_path="sample_output.docx",
        stage_summary={},
        layout_template_info=layout_template_info,
    )

    assert truth_sources["official_template_baseline_check"] is True
    assert truth_sources["official_baseline_docx"]
    assert truth_sources["runtime_template_docx"]
    assert layout_template_info["official_template_baseline_check"] is True
    assert run_summary["official_template_baseline_check"] is True
    assert run_summary["official_baseline_docx"] == truth_sources["official_baseline_docx"]
    assert run_summary["runtime_template_docx"] == truth_sources["runtime_template_docx"]
    assert run_summary["writing_spec_docx"] == truth_sources["writing_spec_docx"]
    assert run_summary["writing_spec_available"] is True
    assert run_summary["writing_spec_mode"] == "writing_citation_reference_rules"


def test_guokai_writing_spec_is_separate_from_layout_baseline() -> None:
    report = collect_guokai_writing_spec_report()

    assert report["required"] is True
    assert report["available"] is True
    assert report["passed"] is True
    assert Path(report["writing_spec_docx"]).exists()
    assert report["mode"] == "writing_citation_reference_rules"


if __name__ == "__main__":
    test_guokai_official_baseline_matches_runtime_template()
    test_guokai_official_baseline_detects_runtime_template_mismatch()
    test_guokai_baseline_info_is_written_to_truth_sources_and_run_summary()
    test_guokai_writing_spec_is_separate_from_layout_baseline()
    print("test_guokai_official_template_baseline: PASS")

