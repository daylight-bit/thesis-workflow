from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.docx_builder import DocxBuilder
from src.core.final_build_service import (
    FinalBuildError,
    ImportedSection,
    ImportedThesisPayload,
    _compose_style_lint_text,
    build_final_document as _build_final_document,
    flatten_build_metadata,
)
from src.core.rule_packs import (
    RulePackScopeError,
    load_rule_pack,
    validate_rule_pack_scope,
)
from test_trellis_support import isolated_trellis_env
from src.core.publication_evidence import formal_publication_session


def build_final_document(**kwargs):
    """服务层回归在正式调用上下文内执行；旁路拒绝由入口门禁用例覆盖。"""
    with formal_publication_session():
        return _build_final_document(**kwargs)


RULE_PACK_PATH = Path("config/rule_packs/guokai_guangxi/administration_undergrad")
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _read_section_page_number_types(docx_path: Path) -> list[dict[str, object]]:
    with zipfile.ZipFile(docx_path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))

    section_types: list[dict[str, object]] = []
    for section_node in root.findall(".//w:sectPr", WORD_NS):
        page_number_node = section_node.find("w:pgNumType", WORD_NS)
        if page_number_node is None:
            section_types.append({"format": "", "start": None})
            continue
        section_types.append(
            {
                "format": page_number_node.get(f"{{{WORD_NS['w']}}}fmt", "") or "",
                "start": page_number_node.get(f"{{{WORD_NS['w']}}}start", "") or None,
            }
        )
    return section_types


def _minimum_abstract_text() -> str:
    return (
        "本文围绕基层治理中的行政管理效能提升展开研究，系统梳理数字政府建设背景下县域政务服务运行现状、"
        "协同堵点与制度成因，重点分析流程冗余、部门联动不足、平台整合不深和反馈闭环薄弱等现实问题。"
        "在此基础上，结合近五年政策文本与公开研究资料，提出优化流程再造、完善跨部门协同、强化数据治理、"
        "健全绩效评价与监督问责机制等对策，形成较为完整的基层治理效能分析框架。\n\n研究首先界定行政管理效能、"
        "协同治理和政务服务等核心概念，继而从事项流转、数据共享、窗口协作、群众反馈和监督评价五个维度"
        "归纳基层服务运行中的具体问题。文章不以虚构调研、问卷数据或未经核验的统计数字作为论据，而是以"
        "政策文本、政府公开信息和已标注的参考文献为基础，区分事实描述与规范分析。研究认为，提升基层行政"
        "管理效能不能仅依赖单一部门压缩办理时限，还应建立职责清单、问题派单、限时处置、结果复核和群众评价"
        "相衔接的闭环机制。本文的结论可为县域政务服务优化和基层治理协同提供可操作的分析参考。"
    )


def _write_final_build_inputs(base_dir: Path) -> tuple[Path, Path, Path, Path]:
    content_path = base_dir / "content.md"
    metadata_path = base_dir / "metadata.json"
    references_path = base_dir / "references.json"
    output_path = base_dir / "final.docx"

    abstract_text = _minimum_abstract_text()
    content_path.write_text(
        (
            "# 摘要\n"
            f"{abstract_text}\n\n"
            "# 关键词\n"
            "行政管理；基层治理；治理效能\n\n"
            "# 绪论\n"
            "绪论部分说明研究背景、研究意义、研究思路与论文结构安排，为后文分析建立问题意识和研究边界。[6]\n"
            "公共服务满意度能够反映基层治理效能的群众感受维度。[7] 基层治理效能应同时观察公共服务结果。[1]\n\n"
            "# 相关概念与理论基础\n"
            "本章界定行政管理、基层治理、服务型政府等核心概念，并梳理协同治理与绩效管理等理论基础。[8]\n"
            "流程优化需要兼顾行政效率、程序规范和服务可及性。[9] 部门协同是优化行政运行的重要条件。[2]\n\n"
            "# 现状与问题分析\n"
            "本章分析当前基层行政管理中的流程冗余、协同不足、信息化支撑不够和反馈链条不完整等问题。[10]\n"
            "回应性是判断基层服务运行效果的重要观察维度。[11] 流程再造需要纳入问题分析。[3] 县域服务供给同样需要观察。[4]\n\n"
            "# 对策建议\n"
            "本章提出流程优化、机制完善、平台整合、绩效反馈和监督问责等改进建议。[12] 基层治理现代化需要形成持续改进机制。[5]\n\n"
            "# 结论\n"
            "结论部分总结研究发现，概括主要结论，并提出后续研究方向和实践启示。\n\n"
            "# 参考文献\n"
            "[1] 基层治理效能研究[J]. 公共管理研究, 2024(1): 1-3.\n"
            "[2] 数字政府协同机制研究[J]. 行政论坛, 2024(2): 4-6.\n"
            "[3] 政务服务流程再造研究[J]. 公共行政评论, 2023(3): 7-9.\n"
            "[4] 县域公共服务供给研究[J]. 中国行政管理, 2022(4): 10-12.\n"
            "[5] 基层治理现代化研究[J]. 社会治理, 2021(5): 13-15.\n"
        ),
        encoding="utf-8",
    )
    metadata_path.write_text(
        json.dumps(
            {
                "student": {
                    "school": "国家开放大学广西分部",
                    "branch": "国家开放大学广西分部",
                    "college": "国家开放大学广西分部",
                    "center": "学习中心",
                    "name": "回归学生",
                    "student_id": "20260001",
                    "major": "行政管理",
                    "supervisor": "回归导师",
                    "level": "本科",
                },
                "thesis": {
                    "title": "基层治理视角下行政管理效能优化研究",
                    "keywords": ["行政管理", "基层治理", "治理效能"],
                    "abstract": abstract_text,
                },
                "generation": {
                    "quality_profile": "demo",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8-sig",
    )
    references_path.write_text(
        json.dumps(
            {
                "references": [
                    "[1] 行政管理效能研究[J]. 公共管理研究, 2025(1): 1-3.",
                    "[2] 政府协同机制研究[J]. 行政论坛, 2025(2): 4-6.",
                    "[3] 基层治理运行研究[J]. 社会治理, 2024(3): 7-9.",
                    "[4] 行政运行程序规范研究[J]. 中国行政管理, 2024(4): 10-12.",
                    "[5] 公共服务评价研究[J]. 国家治理, 2023(5): 13-15.",
                    "[6] 政府绩效评估研究[J]. 行政管理改革, 2025(6): 16-18.",
                    "[7] 公共服务满意度研究[J]. 国家治理, 2025(7): 19-21.",
                    "[8] 基层协同治理研究[J]. 理论探索, 2024(8): 22-24.",
                    "[9] 行政流程优化研究[J]. 中国行政管理, 2024(9): 25-27.",
                    "[10] 政务数据治理研究[J]. 电子政务, 2023(10): 28-30.",
                    "[11] 政府回应性研究[J]. 行政论坛, 2023(11): 31-33.",
                    "[12] 县域治理现代化研究[J]. 社会治理, 2022(12): 34-36.",
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8-sig",
    )
    return content_path, metadata_path, references_path, output_path


def test_rule_pack_loads_with_strict_scope() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)

    assert rule_pack.profile.name == "guokai_guangxi_administration_undergrad"
    assert rule_pack.profile.school_scope_name == "国家开放大学广西分部"
    assert rule_pack.profile.major_scope_name == "行政管理"
    assert rule_pack.profile.degree_level == "本科"
    assert rule_pack.profile.strict_scope_match is True
    assert tuple(rule_pack.profile.thesis_required_sections) == (
        "绪论",
        "结论",
    )


def test_rule_pack_loader_accepts_utf8_bom_profile() -> None:
    with TemporaryDirectory(prefix="rule_pack_bom_") as temp_dir:
        rule_pack_dir = Path(temp_dir) / "demo_rule_pack"
        rule_pack_dir.mkdir(parents=True, exist_ok=True)
        (rule_pack_dir / "profile.json").write_text(
            json.dumps(
                {
                    "name": "demo_rule_pack",
                    "display_name": "演示规则包",
                    "school_name": "演示大学",
                    "school_scope_name": "演示大学",
                    "major_scope_name": "演示专业",
                    "degree_level": "本科",
                    "document_type": "thesis",
                    "strict_scope_match": True,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8-sig",
        )

        rule_pack = load_rule_pack(rule_pack_dir)

        assert rule_pack.profile.name == "demo_rule_pack"
        assert rule_pack.profile.school_scope_name == "演示大学"
        assert rule_pack.profile.major_scope_name == "演示专业"
        assert rule_pack.profile.strict_scope_match is True


def test_rule_pack_scope_mismatch_raises_for_wrong_major() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)

    try:
        validate_rule_pack_scope(
            rule_pack,
            school_name="国家开放大学广西分部",
            major_name="小学教育",
            education_level="本科",
            strict=True,
        )
    except RulePackScopeError:
        return
    raise AssertionError("专业不匹配时应抛出 RulePackScopeError")


def test_metadata_flatten_preserves_proposal_release_override() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    metadata = flatten_build_metadata(
        {
            "student": {"name": "回归学生", "major": "行政管理"},
            "thesis": {"title": "基层治理视角下行政管理效能优化研究"},
            "generation": {
                "quality_profile": "production",
                "require_proposal_teacher_approval": False,
            },
        },
        rule_pack,
    )
    assert metadata["quality_profile"] == "production"
    assert metadata["require_proposal_teacher_approval"] is False


def test_style_lint_text_excludes_long_abstract_but_keeps_body() -> None:
    payload = ImportedThesisPayload(
        content_source_path="content.md",
        source_type="md",
        raw_text="",
        abstract_text="摘要内容" * 120,
        body_sections=[ImportedSection(title="一、绪论", level=1, content="正文段落。")],
    )
    lint_text = _compose_style_lint_text(payload)
    assert "正文段落" in lint_text
    assert "摘要内容" not in lint_text


def test_front_matter_hidden_page_numbers_still_write_page_number_format() -> None:
    with TemporaryDirectory(prefix="docx_builder_hidden_front_matter_") as temp_dir:
        output_path = Path(temp_dir) / "builder_front_matter.docx"
        builder = DocxBuilder(profile="guokai_default")
        builder.doc.add_paragraph("封面信息")
        builder.start_section(
            section_start="new_page",
            page_number_start=1,
            enable_page_number=False,
            page_number_format="upperRoman",
            header_image="",
        )
        builder.doc.add_paragraph("摘要")
        builder.start_section(
            section_start="new_page",
            page_number_start=1,
            enable_page_number=True,
            page_number_format="decimal",
            header_image="",
        )
        builder.doc.add_paragraph("正文")
        builder.save_to_path(output_path)

        section_types = _read_section_page_number_types(output_path)
        formats = [item["format"] for item in section_types]
        assert "upperRoman" in formats
        assert "decimal" in formats


def test_build_final_document_outputs_docx_and_artifacts() -> None:
    with TemporaryDirectory(prefix="rule_pack_final_build_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            base_dir = Path(temp_dir)
            content_path, metadata_path, references_path, output_path = _write_final_build_inputs(base_dir)

            result = build_final_document(
                rule_pack_path=RULE_PACK_PATH,
                content_path=content_path,
                metadata_path=metadata_path,
                references_path=references_path,
                output_path=output_path,
                rewrite_mode="off",
                strict_scope=True,
            )

            assert Path(result.output_path).exists()
            assert Path(result.verification_path).exists()
            assert set(result.artifact_paths.keys()) == {
                "run_summary_path",
                "reference_pool_path",
                "style_lint_report_path",
                "docx_verification_path",
                "render_validation_path",
                "citation_alignment_report_path",
                "semantic_model_path",
                "revision_report_path",
                "memory_ingest_report_path",
                "spec_promotion_report_path",
                "trellis_task_snapshot_path",
                "task_package_path",
                "material_manifest_path",
                "document_spec_path",
                    "visual_requirement_plan_path",
                    "task_state_path",
                }

            run_summary = json.loads(Path(result.artifact_paths["run_summary_path"]).read_text(encoding="utf-8"))
            semantic_model = json.loads(Path(result.artifact_paths["semantic_model_path"]).read_text(encoding="utf-8"))
            revision_report = json.loads(Path(result.artifact_paths["revision_report_path"]).read_text(encoding="utf-8"))
            citation_alignment = json.loads(Path(result.artifact_paths["citation_alignment_report_path"]).read_text(encoding="utf-8"))
            task_snapshot = json.loads(Path(result.artifact_paths["trellis_task_snapshot_path"]).read_text(encoding="utf-8"))
            task_package = json.loads(Path(result.artifact_paths["task_package_path"]).read_text(encoding="utf-8"))
            document_spec = json.loads(Path(result.artifact_paths["document_spec_path"]).read_text(encoding="utf-8"))

            assert run_summary["rule_pack"]["major_scope_name"] == "行政管理"
            assert run_summary["scope_match"]["passed"] is True
            assert run_summary["request_summary"]["rule_pack_path"].endswith(
                "config\\rule_packs\\guokai_guangxi\\administration_undergrad"
            )
            assert run_summary["request_summary"]["rewrite_policy"]["mode"] == "off"
            assert run_summary["delivery_status"] == "demo_not_deliverable"
            assert run_summary["quality_gate"]["quality_profile"] == "demo"
            assert run_summary["trellis_task_id"]
            assert run_summary["official_template_baseline_check"] is True
            assert run_summary["official_baseline_docx"].endswith("国家开放大学本科毕业论文排版装订样式.docx")
            assert run_summary["writing_spec_docx"].endswith("国家开放大学非学位毕业论文（设计）写作规范.docx")
            assert run_summary["runtime_template_docx"].endswith("templates\\guokaida_template.docx")
            assert run_summary["official_template_baseline_mismatches"] == []
            assert "available" in citation_alignment
            assert semantic_model["required_section_status"]["passed"] is True
            assert semantic_model["validation_context"]["rule_pack"]["school_scope_name"] == "国家开放大学广西分部"
            assert revision_report["mode"] == "final_build"
            assert revision_report["rewrite_mode"] == "off"
            assert task_snapshot["task_id"] == run_summary["trellis_task_id"]
            assert task_package["compatibility_draft"] is True
            assert document_spec["resolved"]

            section_types = _read_section_page_number_types(Path(result.output_path))
            formats = [item["format"] for item in section_types]
            assert "upperRoman" in formats
            assert "decimal" in formats

            # 官方模板前三节均为封面/前置页；正文末节必须采用模板第四节页边距。
            sections = Document(result.output_path).sections
            assert len(sections) >= 3
            body_section = sections[-1]
            assert round(body_section.top_margin.cm, 2) == 2.54
            assert round(body_section.bottom_margin.cm, 2) == 2.54
            assert round(body_section.left_margin.cm, 2) == 3.17
            assert round(body_section.right_margin.cm, 2) == 3.17


def test_production_profile_rejects_short_body() -> None:
    with TemporaryDirectory(prefix="rule_pack_production_gate_") as temp_dir:
        base_dir = Path(temp_dir)
        content_path, metadata_path, references_path, output_path = _write_final_build_inputs(base_dir)
        content_path.write_text(
            "# 摘要\n摘要内容用于验证生产论文的字数门禁。\n\n"
            "# 关键词\n行政管理；治理效能；基层治理\n\n"
            "# 绪论\n## 研究背景与意义\n正文。\n\n## 国内外研究现状\n正文。\n\n"
            "## 研究内容与方法\n正文。\n\n## 论文结构安排\n正文。\n\n"
            "# 行政管理效能优化的相关概念与理论基础\n## 核心概念\n正文。\n\n## 制度依据\n正文。\n\n## 理论视角\n正文。\n\n"
            "# 行政管理效能优化的运行现状与问题分析\n## 运行流程\n正文。\n\n## 协同问题\n正文。\n\n## 成因识别\n正文。\n\n"
            "# 行政管理效能优化的协同对策建议\n## 责任机制\n正文。\n\n## 流程衔接\n正文。\n\n## 监督反馈\n正文。\n\n"
            "# 结论\n正文。\n\n# 参考文献\n[1] 示例文献[J]. 测试, 2024(01): 1-2.\n",
            encoding="utf-8",
        )
        references_path.write_text(
            json.dumps(
                {
                    "references": [
                        f"[{index}] 回归测试参考文献{index}[J]. 测试期刊, 2025({index:02d}): 1-2."
                        for index in range(1, 13)
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
        metadata["generation"] = {
            "quality_profile": "production",
        }
        metadata["approval"] = {
            "approved_title": "基层治理视角下行政管理效能优化研究",
            "approved_outline": [
                "1:绪论", "2:研究背景与意义", "2:国内外研究现状", "2:研究内容与方法", "2:论文结构安排",
                "1:行政管理效能优化的相关概念与理论基础", "2:核心概念", "2:制度依据", "2:理论视角",
                "1:行政管理效能优化的运行现状与问题分析", "2:运行流程", "2:协同问题", "2:成因识别",
                "1:行政管理效能优化的协同对策建议", "2:责任机制", "2:流程衔接", "2:监督反馈", "1:结论",
            ],
            "confirmed_at": "2026-07-19T10:00:00+08:00",
            "confirmation_note": "用户在聊天中确认选题和该版大纲。",
        }
        metadata["require_proposal_teacher_approval"] = False
        metadata["source_evidence"] = []
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

        try:
            build_final_document(
                rule_pack_path=RULE_PACK_PATH,
                content_path=content_path,
                metadata_path=metadata_path,
                references_path=references_path,
                output_path=output_path,
                rewrite_mode="off",
                strict_scope=True,
            )
        except FinalBuildError as exc:
            assert "8000-9000" in str(exc)
            return
        raise AssertionError("production 质量档必须阻断不足 8000 字的正文")


def test_default_profile_rejects_unconfirmed_topic_and_outline() -> None:
    with TemporaryDirectory(prefix="rule_pack_default_production_") as temp_dir:
        base_dir = Path(temp_dir)
        content_path, metadata_path, references_path, output_path = _write_final_build_inputs(base_dir)
        metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
        metadata.pop("generation", None)
        metadata.pop("approval", None)
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

        try:
            build_final_document(
                rule_pack_path=RULE_PACK_PATH,
                content_path=content_path,
                metadata_path=metadata_path,
                references_path=references_path,
                output_path=output_path,
                rewrite_mode="off",
                strict_scope=True,
            )
        except FinalBuildError as exc:
            assert "approval 确认清单" in str(exc)
            return
        raise AssertionError("未标记 demo 的构建必须默认按 production 拦截")


if __name__ == "__main__":
    test_rule_pack_loads_with_strict_scope()
    test_rule_pack_loader_accepts_utf8_bom_profile()
    test_rule_pack_scope_mismatch_raises_for_wrong_major()
    test_metadata_flatten_preserves_proposal_release_override()
    test_style_lint_text_excludes_long_abstract_but_keeps_body()
    test_front_matter_hidden_page_numbers_still_write_page_number_format()
    test_build_final_document_outputs_docx_and_artifacts()
    test_production_profile_rejects_short_body()
    test_default_profile_rejects_unconfirmed_topic_and_outline()
    print("test_rule_pack_final_build: PASS")

