from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import textwrap
import zipfile

from lxml import etree

from src.core.final_build_service import FinalBuildError, build_final_document as _build_final_document
from src.core.publication_evidence import formal_publication_session
from src.core.rule_packs import load_rule_pack


def build_final_document(**kwargs):
    """在正式调用上下文中验证服务；不绕过任何内容或版式检查。"""
    with formal_publication_session():
        return _build_final_document(**kwargs)


RULE_PACK_PATH = Path("config/rule_packs/guet/building_environment_2024_undergrad")
OFFICIAL_MIRROR = RULE_PACK_PATH / "templates" / "official_format_mirror.docx"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _long_english_abstract() -> str:
    text = textwrap.dedent(
        """
        This thesis studies the design and operation of a campus building environment system for a
        teaching complex in Guilin. The topic is framed around practical undergraduate engineering
        work rather than a purely theoretical description.

        The opening analysis clarifies local climate features, occupancy patterns, room functions,
        and the environmental targets that influence cooling, heating, ventilation, and indoor air
        quality in university buildings.

        Several HVAC schemes are then compared from the angles of load response, equipment layout,
        control flexibility, maintenance effort, and yearly energy performance. The comparison keeps
        engineering feasibility in view at each step.

        Particular attention is given to whether a chosen scheme can support later adjustment,
        staged renewal, and routine management on a real campus. This makes the discussion closer to
        practical thesis design conditions.

        After scheme selection, the study links envelope assumptions, fresh-air demand, terminal
        arrangement, water-side organization, air-side coordination, and supervisory control logic.
        Each design layer is connected to a clear operational consequence.

        Rather than listing calculations in isolation, the thesis explains how separate decisions
        influence comfort, system stability, construction coordination, and the balance between
        initial investment and long-term operating efficiency.

        Typical scenarios such as lecture peaks, evening self-study, vacation transition, and
        partial-load weather conditions are introduced to test the robustness of the proposed
        system. These scenarios provide a realistic basis for later optimization.

        Scenario comparison reveals where pumps, fans, and fresh-air settings may drift away from
        demand in ordinary operation. It also shows how occupancy fluctuation can amplify avoidable
        energy use in educational buildings.

        The optimization part combines demand-oriented scheduling, zone-based control, seasonal
        parameter resetting, and routine performance monitoring. Each measure is described with a
        clear implementation path instead of a vague recommendation.

        Expected effects are discussed in terms of thermal comfort, energy consumption, operation
        reliability, and daily management workload. This helps the abstract maintain a direct link
        between design decisions and engineering outcomes.

        Results indicate that a coordinated building environment scheme can improve indoor thermal
        conditions while reducing unnecessary energy waste. The proposed route is suitable for
        campus projects that need both technical reliability and manageable operating cost.

        The study concludes that demand-based scheduling and continuous commissioning should be
        combined with design-stage equipment selection. This conclusion gives the campus project a
        clearer path for maintaining comfort while controlling operating cost after completion.
        """
    ).strip()
    word_count = len(text.split())
    assert 300 <= word_count <= 500
    return text


def _cover_signature(docx_path: Path) -> dict[str, object]:
    with zipfile.ZipFile(docx_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    body = root.find("w:body", namespaces=NS)
    children = list(body) if body is not None else []
    nodes = []
    tables = []
    for child in children[:16]:
        tag = child.tag.rsplit("}", 1)[-1]
        text = "".join(child.xpath(".//w:t/text()", namespaces=NS)).strip()
        item: dict[str, object] = {"tag": tag, "text": text}
        if tag == "tbl":
            widths = []
            texts = []
            for row in child.xpath("./w:tr", namespaces=NS):
                row_widths = []
                row_texts = []
                for cell in row.xpath("./w:tc", namespaces=NS):
                    width = cell.xpath("./w:tcPr/w:tcW/@w:w", namespaces=NS)
                    row_widths.append(int(width[0]) if width and re.fullmatch(r"\d+", width[0]) else 0)
                    row_texts.append("".join(cell.xpath(".//w:t/text()", namespaces=NS)).strip())
                widths.append(row_widths)
                texts.append(row_texts)
            item["shape"] = (len(widths), max((len(row) for row in widths), default=0))
            item["widths"] = widths
            item["texts"] = texts
            tables.append(item)
        nodes.append(item)
    return {"nodes": nodes, "tables": tables}


def _assert_widths_close(actual: list[int], expected: list[int], tolerance: int = 120) -> None:
    assert len(actual) == len(expected), (actual, expected)
    for actual_width, expected_width in zip(actual, expected):
        assert abs(actual_width - expected_width) <= tolerance, (actual, expected)


def _assert_guet_cover_matches_official_skeleton(docx_path: Path) -> None:
    generated = _cover_signature(docx_path)
    official = _cover_signature(OFFICIAL_MIRROR)
    generated_tables = generated["tables"]
    official_tables = official["tables"]
    assert len(generated_tables) >= 2
    assert len(official_tables) >= 2
    assert generated_tables[0]["shape"] == official_tables[0]["shape"] == (2, 2)
    assert generated_tables[1]["shape"] == official_tables[1]["shape"] == (6, 3)
    _assert_widths_close(generated_tables[0]["widths"][0], official_tables[0]["widths"][0])
    for actual_row, expected_row in zip(generated_tables[1]["widths"], official_tables[1]["widths"]):
        _assert_widths_close(actual_row, expected_row)
    generated_first_table_index = next(index for index, node in enumerate(generated["nodes"]) if node["tag"] == "tbl")
    official_first_table_index = next(index for index, node in enumerate(official["nodes"]) if node["tag"] == "tbl")
    assert generated_first_table_index == official_first_table_index
    labels = [row[0] for row in generated_tables[1]["texts"] if row]
    assert labels == ["学号", "姓名", "学院", "专业", "指导教师", "指导教师职称"]


def _write_inputs(base_dir: Path) -> tuple[Path, Path, Path, Path]:
    content_path = base_dir / "content.md"
    metadata_path = base_dir / "metadata.json"
    references_path = base_dir / "references.json"
    output_path = base_dir / "guet_final.docx"

    content_path.write_text(
        (
            "# 引言\n"
            "建筑环境与能源应用工程毕业论文正文引言部分，说明研究背景、工程意义、国内外发展现状以及论文研究路线。"
            "研究以桂林地区高校综合楼为对象，结合亚热带湿热气候、教学空间高峰使用和设备运维条件展开论证。\n\n"
            "# 建筑环境方案设计\n"
            "本章围绕冷热源方案、空调系统组织、风系统配置、控制策略和节能目标展开论述，"
            "补充设计边界条件、负荷分析和系统协同原则。\n\n"
            "# 运行优化与节能分析\n"
            "本章说明运行工况、能耗对比、节能收益测算与系统优化方案，"
            "重点讨论教室、办公室和公共走廊在不同时段的负荷差异及控制响应。\n\n"
            "# 结论\n"
            "结论部分总结设计要点、运行优化结论和后续研究方向。\n\n"
            "# 谢辞\n"
            "感谢指导教师张建华老师在选题、方案推敲、论文结构梳理和工程细节审阅中的持续指导，"
            "也感谢学院教师团队和同学提供的数据支持与讨论建议。\n\n"
            "# 附录\n"
            "附录一列出主要设备参数及其选型边界，用于对应正文中的系统方案说明。\n\n"
            "附录二补充负荷计算的输入条件、使用时段和室内设计参数。\n\n"
            "附录三汇总施工协调、设备检修空间和运行管理等工程约束条件。"
        ),
        encoding="utf-8",
    )

    metadata = {
        "student": {
            "school_name": "桂林电子科技大学",
            "college": "建筑与交通工程学院",
            "name": "李明轩",
            "student_id": "2024001001",
            "major": "建筑环境与能源应用工程",
            "supervisor": "张建华",
            "advisor_title": "教授",
            "level": "本科",
        },
        "thesis": {
            "title": "校园综合楼暖通空调系统设计与节能优化研究",
            "keywords": ["建筑环境", "暖通空调", "节能优化"],
            "keywords_en": ["Building Environment", "HVAC", "Energy Optimization"],
            "abstract": (
                "本文以校园综合楼暖通空调系统设计与节能优化为研究对象，围绕建筑负荷特征、系统方案选择、"
                "运行控制策略与节能评价展开分析，形成满足本科毕业论文要求的中文摘要内容。"
                "研究结合桂林夏热冬暖地区的气候条件和高校建筑使用规律，比较多种系统方案在舒适性、"
                "能耗和后期管理中的差异，并提出分区控制、按需新风和运行参数优化措施。"
            ),
            "abstract_en": _long_english_abstract(),
            "acknowledgement": (
                "感谢指导教师张建华教授在课题确定、系统方案分析、论文修改和工程表达规范方面给予的帮助。"
                "感谢建筑与交通工程学院老师的专业指导。"
            ),
        },
        "generation": {
            "quality_profile": "demo",
        },
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8-sig")

    references = {
        "references": [
            "[1] 王强. 建筑节能设计研究[J]. 暖通空调, 2025(2): 10-16.",
            "[2] 李峰. 校园建筑冷热源优化方法[J]. 建筑科学, 2024(6): 22-28.",
            "[3] 张涛. 公共建筑能耗分析与控制[J]. 建筑技术, 2024(4): 31-37.",
            "[4] 陈凯. 空调系统节能运行策略[J]. 流体机械, 2023(8): 18-24.",
            "[5] 周宁. 室内热舒适评价模型研究[J]. 建筑热能通风空调, 2023(7): 40-46.",
            "[6] 刘洋. 新风系统设计及优化[J]. 制冷与空调, 2023(5): 12-18.",
            "[7] 赵俊. 建筑负荷计算方法改进[J]. 工程建设, 2022(9): 55-60.",
            "[8] 黄晨. HVAC 控制系统节能分析[J]. 自动化应用, 2022(11): 70-76.",
            "[9] 孙立. 校园建筑设备运维协同研究[J]. 工业建筑, 2022(3): 82-88.",
            "[10] 郭磊. 暖通空调系统调试管理[J]. 建设科技, 2025(1): 44-49.",
            "[11] Smith J, Brown T. Energy performance optimization of campus HVAC systems[J]. Building and Environment, 2024, 256: 111245.",
            "[12] Miller A, Wilson P. Thermal comfort evaluation in educational buildings[J]. Energy and Buildings, 2023, 285: 112930.",
            "[13] 唐宇. 既有建筑空调节能改造研究[J]. 建筑节能, 2024(10): 20-27.",
            "[14] 邓琳. 建筑环境监测与控制集成[J]. 建筑电气, 2025(3): 33-39.",
            "[15] 何涛. 空调末端系统运行评价[J]. 暖通空调, 2024(12): 90-96.",
        ]
    }
    references_path.write_text(json.dumps(references, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    return content_path, metadata_path, references_path, output_path


def test_guet_rule_pack_loads() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    assert rule_pack.profile.school_scope_name == "桂林电子科技大学"
    assert rule_pack.profile.major_scope_name == "建筑环境与能源应用工程"
    assert rule_pack.profile.degree_level == "本科"
    assert rule_pack.profile.thesis_cover_layout == "guet_building_environment_2024"
    assert rule_pack.profile.body_header_image_required is True
    assert rule_pack.profile.official_format_doc.endswith("毕业设计（论文）撰写格式要求(建环2024年版）.doc")
    assert Path(rule_pack.profile.official_format_mirror_docx).resolve() == OFFICIAL_MIRROR.resolve()
    assert rule_pack.profile.keywords_first_line_indent_cm == 0.0
    assert rule_pack.profile.reference_policy["require_cited_only"] is False


def test_guet_final_build_passes_real_verification() -> None:
    with TemporaryDirectory(prefix="guet_rule_pack_") as temp_dir:
        base_dir = Path(temp_dir)
        content_path, metadata_path, references_path, output_path = _write_inputs(base_dir)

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
        assert result.overall_result == "PASS"
        _assert_guet_cover_matches_official_skeleton(Path(result.output_path))

        verification_report = json.loads(Path(result.verification_path).read_text(encoding="utf-8"))
        check_map = {item["name"]: item["status"] for item in verification_report["checks"]}

        assert verification_report["overall_result"] == "PASS"
        assert verification_report["parsed_summary"]["nonempty_paragraph_count"] > 0
        assert check_map["page_margins_compliant"] == "PASS"
        assert check_map["guet_format_baseline_locked"] == "PASS"
        assert check_map["guet_cover_compliant"] == "PASS"
        assert check_map["guet_cover_table_shape_compliant"] == "PASS"
        assert check_map["guet_cover_skeleton_compliant"] == "PASS"
        assert check_map["guet_no_extra_cover_lines_before_abstract"] == "PASS"
        assert check_map["guet_front_matter_order_compliant"] == "PASS"
        assert check_map["guet_abstract_pages_compliant"] == "PASS"
        assert check_map["guet_toc_separate_from_body"] == "PASS"
        assert check_map["guet_reference_font_size_compliant"] == "PASS"
        assert check_map["guet_reference_count_compliant"] == "PASS"
        assert check_map["english_abstract_compliant"] == "PASS"
        assert check_map["acknowledgement_compliant"] == "PASS"
        assert check_map["english_reference_count"] == "PASS"
        assert check_map["page_number_formats"] == "PASS"
        assert check_map["header_image_present"] == "PASS"
        assert check_map["appendix_new_page"] == "PASS"
        appendix_payload = next(
            item.get("payload", {})
            for item in verification_report["checks"]
            if item["name"] == "appendix_new_page"
        )
        assert appendix_payload["available"] is True
        assert any(
            candidate.get("page_break_before")
            or candidate.get("previous_has_page_break")
            or candidate.get("previous_has_section_break")
            for candidate in appendix_payload.get("candidates", [])
        )
        reference_count_payload = next(
            item.get("payload", {})
            for item in verification_report["checks"]
            if item["name"] == "guet_reference_count_compliant"
        )
        assert reference_count_payload["reference_count"] >= 15
        assert reference_count_payload["english_reference_count"] >= 2

        artifact_paths = result.artifact_paths
        assert "guet_format_baseline_report_path" in artifact_paths
        baseline_report = json.loads(Path(artifact_paths["guet_format_baseline_report_path"]).read_text(encoding="utf-8"))
        assert baseline_report["format_baseline_check"] == "PASS"
        assert baseline_report["official_format_doc"].endswith("毕业设计（论文）撰写格式要求(建环2024年版）.doc")

        run_summary = json.loads(Path(artifact_paths["run_summary_path"]).read_text(encoding="utf-8"))
        assert run_summary["school_profile"] == "guet_building_environment_2024_undergrad"
        assert run_summary["format_baseline_check"] == "PASS"
        assert run_summary["official_format_doc"].endswith("毕业设计（论文）撰写格式要求(建环2024年版）.doc")
        assert "guet_cover_visual_report_path" in artifact_paths
        cover_visual_report = json.loads(Path(artifact_paths["guet_cover_visual_report_path"]).read_text(encoding="utf-8"))
        assert cover_visual_report["available"] is True
        assert cover_visual_report["passed"] is True
        assert Path(cover_visual_report["page_01_png_path"]).exists()


def test_guet_final_build_blocks_probe_draft_content() -> None:
    with TemporaryDirectory(prefix="guet_probe_block_") as temp_dir:
        base_dir = Path(temp_dir)
        content_path, metadata_path, references_path, output_path = _write_inputs(base_dir)
        content_path.write_text(
            "# 引言\n用于验证规则包的样本内容，为了满足文档校验而写入正文。\n\n# 结论\nThis is sample content for final document verification.",
            encoding="utf-8",
        )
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
            assert "格式探针" in str(exc) or "测试稿" in str(exc) or "style lint" in str(exc).lower()
            return
        raise AssertionError("桂电正式论文构建未拦截格式探针正文。")


if __name__ == "__main__":
    test_guet_rule_pack_loads()
    test_guet_final_build_passes_real_verification()
    test_guet_final_build_blocks_probe_draft_content()
    print("test_guet_building_environment_rule_pack: PASS")

