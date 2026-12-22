"""跨专业样稿与导师修改经验的最小回归样本。"""

from __future__ import annotations

import json
from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.major_content_quality import validate_major_content_quality
from src.core.guokai_template_policy import file_sha256
from src.core.rule_packs import load_rule_pack
from src.core.thesis_truth_guard import validate_real_research_scope
from src.core.topic_region_policy import (
    build_region_balanced_fallback_topics,
    major_requires_case_topic,
    validate_topic_candidate,
)
import src.core.final_build_service as final_build_service
from src.core.final_build_service import FinalBuildError, ImportedSection, ImportedThesisPayload
from src.core.thesis_uniqueness import extract_outline_headings
from src.tools.build_portable_package import CONFIG_DIRECTORIES


def _sections(*titles: str) -> list[dict[str, str]]:
    return [{"title": title, "content": "围绕题目对象展开可核验分析。"} for title in titles]


def _codes(report: dict[str, object]) -> set[str]:
    return {str(item.get("code", "")) for item in report.get("blockers", [])}  # type: ignore[union-attr]


def _warning_codes(report: dict[str, object]) -> set[str]:
    return {str(item.get("code", "")) for item in report.get("warnings", [])}  # type: ignore[union-attr]


def test_law_case_method_without_verifiable_case_is_blocked() -> None:
    report = validate_major_content_quality(
        major="法学",
        thesis_title="家庭暴力情境下正当防卫认定标准研究",
        raw_text="# 绪论\n本文采用案例分析法。\n# 法律规范基础\n# 结论",
        body_sections=_sections("绪论", "法律规范基础", "结论"),
        metadata={"declared_research_methods": ["案例分析法"]},
    )
    assert "law_case_method_not_implemented" in _codes(report)


def test_law_problem_without_solution_path_is_blocked() -> None:
    report = validate_major_content_quality(
        major="法学",
        thesis_title="家庭暴力情境下正当防卫认定标准研究",
        raw_text="# 绪论\n# 认定困境\n# 结论",
        body_sections=_sections("绪论", "家庭暴力中正当防卫认定困境", "结论"),
    )
    assert "problem_response_chain_missing" in _codes(report)


def test_law_wrong_fault_basis_for_work_injury_is_blocked() -> None:
    report = validate_major_content_quality(
        major="法学",
        thesis_title="灵活就业人员工伤保险责任认定研究",
        raw_text="工伤赔偿应当按照双方过错程度确定责任。",
        body_sections=_sections("绪论", "法律规范基础", "完善路径", "结论"),
    )
    assert "law_current_principle_conflict" in _codes(report)


def test_literature_report_template_without_text_analysis_is_blocked() -> None:
    report = validate_major_content_quality(
        major="汉语言文学",
        thesis_title="陶渊明田园诗的隐逸思想与审美追求",
        raw_text="# 绪论\n# 研究现状\n# 现存问题\n# 对策建议\n# 结论",
        body_sections=_sections("绪论", "研究现状", "现存问题", "对策建议", "结论"),
    )
    assert "literature_report_template_misuse" in _codes(report)


def test_literature_text_analysis_structure_is_allowed() -> None:
    report = validate_major_content_quality(
        major="汉语言文学",
        thesis_title="陶渊明田园诗的隐逸思想与审美追求",
        raw_text="# 绪论\n# 田园诗的隐逸思想内涵\n# 田园诗的意象与审美特质\n# 思想与审美的形成背景\n# 结论",
        body_sections=_sections("绪论", "田园诗的隐逸思想内涵", "田园诗的意象与审美特质", "思想与审美的形成背景", "结论"),
    )
    assert report["passed"] is True


def test_engineering_title_without_specific_project_is_blocked() -> None:
    report = validate_major_content_quality(
        major="工程管理",
        thesis_title="建筑工程施工进度管理问题及优化措施研究",
        raw_text="# 绪论\n# 项目管理问题\n# 优化措施\n# 结论",
        body_sections=_sections("绪论", "项目管理问题", "优化措施", "结论"),
    )
    assert "engineering_case_not_specific" in _codes(report)


def test_engineering_project_closed_loop_is_allowed() -> None:
    title = "建筑工程施工进度管理中存在的问题及优化措施——以港南区普通住宅建设工程为例"
    report = validate_major_content_quality(
        major="工程管理",
        thesis_title=title,
        raw_text=(
            "# 绪论\n# 相关理论、规范与工程特点\n# 港南区普通住宅建设工程概况与管理实践\n"
            "港南区普通住宅建设工程的施工计划、现场协调和进度控制具有明确边界。\n"
            "# 案例工程进度管理问题\n# 案例工程优化措施\n# 结论"
        ),
        body_sections=_sections(
            "绪论", "相关理论、规范与工程特点", "港南区普通住宅建设工程概况与管理实践",
            "案例工程进度管理问题", "案例工程优化措施", "结论",
        ),
    )
    assert report["passed"] is True


def test_engineering_contract_paper_without_contract_scene_is_blocked() -> None:
    title = "建设工程施工合同管理与风险防范研究——以桂平市保障性住房建设项目为例"
    report = validate_major_content_quality(
        major="土木工程",
        thesis_title=title,
        raw_text=(
            "# 绪论\n# 合同管理理论、规范与工程特点\n# 桂平市保障性住房建设项目概况与管理实践\n"
            "桂平市保障性住房建设项目需要加强合同风险意识。\n"
            "# 项目合同管理问题\n# 项目合同风险防范措施\n# 结论"
        ),
        body_sections=_sections(
            "绪论", "合同管理理论、规范与工程特点", "桂平市保障性住房建设项目概况与管理实践",
            "项目合同管理问题", "项目合同风险防范措施", "结论",
        ),
    )
    assert "engineering_contract_case_thin" in _codes(report)


def test_large_water_hub_generic_background_is_warned() -> None:
    title = "水利工程招投标管理与合同风险控制研究——以大藤峡水利枢纽工程为例"
    report = validate_major_content_quality(
        major="水利水电工程",
        thesis_title=title,
        raw_text=(
            "# 绪论\n# 招投标理论、合同规范与工程特点\n# 大藤峡水利枢纽工程概况与管理实践\n"
            "大藤峡水利枢纽工程按标段梳理合同条款。\n"
            "# 招投标与合同管理问题\n# 合同风险控制措施\n# 结论"
        ),
        body_sections=_sections(
            "绪论", "招投标理论、合同规范与工程特点", "大藤峡水利枢纽工程概况与管理实践",
            "招投标与合同管理问题", "合同风险控制措施", "结论",
        ),
    )
    assert report["passed"] is True
    assert "large_water_project_context_thin" in _warning_codes(report)


def test_small_irrigation_without_local_construction_context_is_warned() -> None:
    title = "水利工程项目施工成本控制探析——以桂平市小型农田水利工程为例"
    report = validate_major_content_quality(
        major="水利水电工程",
        thesis_title=title,
        raw_text=(
            "# 绪论\n# 成本控制理论、规范与工程特点\n# 桂平市小型农田水利工程概况与管理实践\n"
            "桂平市小型农田水利工程需要完善成本控制。\n"
            "# 施工成本控制问题\n# 施工成本优化措施\n# 结论"
        ),
        body_sections=_sections(
            "绪论", "成本控制理论、规范与工程特点", "桂平市小型农田水利工程概况与管理实践",
            "施工成本控制问题", "施工成本优化措施", "结论",
        ),
    )
    assert report["passed"] is True
    assert "small_irrigation_context_thin" in _warning_codes(report)


def test_original_method_requires_verified_material(tmp_path: Path) -> None:
    report = validate_major_content_quality(
        major="工程管理",
        thesis_title="建筑工程施工进度管理中存在的问题及优化措施——以港南区普通住宅建设工程为例",
        raw_text="# 绪论\n# 工程概况\n# 问题\n# 优化措施\n# 结论",
        body_sections=_sections("绪论", "工程概况", "问题", "优化措施", "结论"),
        metadata={"declared_research_methods": ["访谈法"]},
    )
    assert "method_evidence_missing" in _codes(report)

    source = tmp_path / "interview_record.txt"
    source.write_text("经授权的访谈记录", encoding="utf-8")
    evidence_report = validate_major_content_quality(
        major="工程管理",
        thesis_title="建筑工程施工进度管理中存在的问题及优化措施——以港南区普通住宅建设工程为例",
        raw_text="# 绪论\n# 理论、规范与工程特点\n# 港南区普通住宅建设工程概况\n# 问题\n# 优化措施\n# 结论",
        body_sections=_sections("绪论", "理论、规范与工程特点", "港南区普通住宅建设工程概况", "问题", "优化措施", "结论"),
        metadata={
            "declared_research_methods": ["访谈法"],
            "method_evidence": {"访谈法": [{"path": str(source)}]},
        },
    )
    assert evidence_report["passed"] is True


def test_non_regional_topics_and_rule_packs_are_supported() -> None:
    assert major_requires_case_topic("法学") is False
    assert major_requires_case_topic("汉语言文学") is False
    assert major_requires_case_topic("土木工程") is True
    assert major_requires_case_topic("水利水电工程") is True
    assert validate_topic_candidate("灵活就业人员工伤保险责任认定研究", major="法学")["is_valid"] is True
    assert validate_topic_candidate("陶渊明田园诗的隐逸思想与审美追求", major="汉语言文学")["is_valid"] is True
    assert build_region_balanced_fallback_topics(major="法学", count=2)
    for rule_pack in (
        "guokai_guangxi/law_undergrad",
        "guokai_guangxi/chinese_literature_undergrad",
        "guokai_guangxi/civil_engineering_undergrad",
        "guokai_guangxi/engineering_management_undergrad",
        "guokai_guangxi/water_resources_engineering_undergrad",
    ):
        loaded = load_rule_pack(rule_pack)
        assert loaded.profile.name
        assert f"config/rule_packs/{rule_pack}" in CONFIG_DIRECTORIES
        manifest = json.loads((loaded.root_dir / "official_template_manifest.json").read_text(encoding="utf-8"))
        for item in manifest["official_materials"]:
            assert file_sha256(loaded.root_dir / item["file"]) == item["sha256"]


def test_non_case_truth_scope_requires_real_subject_and_sources() -> None:
    source_evidence = [
        {
            "url": "https://www.gov.cn/example-a",
            "title": "家庭暴力防治相关法律规定",
            "claim": "家庭暴力情境下正当防卫认定需要依法判断。",
            "body_anchor": "家庭暴力情境下正当防卫认定标准研究[1]",
        },
        {
            "url": "https://www.court.gov.cn/example-b",
            "title": "正当防卫典型案例",
            "claim": "正当防卫认定应结合案件事实。",
            "body_anchor": "家庭暴力情境下正当防卫认定标准研究[2]",
        },
    ]
    report = validate_real_research_scope(
        thesis_title="家庭暴力情境下正当防卫认定标准研究",
        abstract_text="本文围绕家庭暴力情境下正当防卫认定展开规范分析。",
        body_text="家庭暴力情境下正当防卫认定需要遵循现行法律和典型案例。",
        research_scope={
            "research_subject": "家庭暴力情境下正当防卫认定",
            "jurisdiction": "中华人民共和国",
            "timeframe": "2026",
            "scope_source_urls": ["https://www.gov.cn/example-a", "https://www.court.gov.cn/example-b"],
        },
        source_evidence=source_evidence,
        scope_mode="legal_norm",
    )
    assert report["passed"] is True


def test_production_preflight_runs_cross_major_guard_before_source_or_word_build() -> None:
    title = "家庭暴力情境下正当防卫认定标准研究"
    headings = ["绪论", "法律规范基础", "法律适用中的主要问题", "法律适用完善路径", "结论"]
    body = "法律规范分析。" * 300
    raw_text = "\n".join(
        ["# 绪论", "本文采用案例分析法。"]
        + [item for heading in headings[1:] for item in (f"# {heading}", body)]
        + [body]
    )
    payload = ImportedThesisPayload(
        content_source_path="cross_major_guard.md",
        source_type="md",
        raw_text=raw_text,
        keywords=["家庭暴力", "正当防卫", "认定标准"],
        body_sections=[ImportedSection(title=heading, level=1, content=body) for heading in headings],
        references=[f"[{index}] 回归参考文献{index}[J]. 测试, 2025(01): 1-2." for index in range(1, 13)],
    )
    metadata = {
        "quality_profile": "production",
        "require_proposal_teacher_approval": False,
        "thesis_title": title,
        "major": "法学",
        "student_id": "cross-major-regression",
        "declared_research_methods": ["案例分析法"],
        "approval": {
            "approved_title": title,
            "approved_outline": extract_outline_headings(raw_text),
            "confirmed_at": "2026-08-18T12:00:00+08:00",
            "confirmation_note": "脱敏跨专业回归样本确认。",
        },
    }
    original_loader = final_build_service.load_approved_thesis_registry
    final_build_service.load_approved_thesis_registry = lambda: []
    try:
        final_build_service._validate_payload_constraints(
            payload,
            metadata=metadata,
            rule_pack=load_rule_pack("guokai_guangxi/law_undergrad"),
        )
    except FinalBuildError as exc:
        assert "专业内容门禁未通过" in str(exc)
        assert "案例分析法" in str(exc)
    else:
        raise AssertionError("法学生产构建必须在来源抓取和 Word 写入前调用专业内容门禁")
    finally:
        final_build_service.load_approved_thesis_registry = original_loader
