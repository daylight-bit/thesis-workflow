"""图表需求计划、来源绑定和 Word 实体插入回归。"""

from __future__ import annotations

from pathlib import Path

from docx import Document

from _bootstrap import ensure_repo_root_on_path

ROOT = ensure_repo_root_on_path()

from src.core.docx_builder import DocxBuilder
from src.core.media_footnote_verifier import inspect_media_and_footnotes
from src.core.visual_content_policy import (
    VisualContentPolicyError,
    compile_visual_requirement_plan,
    validate_rendered_visual_plan,
)
from src.core.workflow import ThesisWorkflow


SOURCE = {
    "id": "S01",
    "title": "脱敏公开统计资料",
    "body_anchor": "2022年样本数量为10，2023年样本数量为12。[1]",
    "source_quote": "公开统计资料记载，2022年样本数量为10，2023年样本数量为12。",
    "reference_numbers": [1],
}


def _policy() -> dict[str, object]:
    return {
        "enabled": True,
        "decision_required": True,
        "require_source_refs": True,
        "require_visible_source": True,
        "require_prior_body_reference": True,
    }


def test_data_chart_requires_source_binding_and_plan() -> None:
    raw = (
        "变化情况如图1所示。\n"
        '<!--FIGURE_REQ:{"type":"bar_chart","title":"样本数量变化","source":"根据参考文献[1]整理",'
        '"source_refs":["S01"],"data":{"labels":["2022年","2023年"],"values":[10,12],"unit":"项"}}-->'
    )
    plan = compile_visual_requirement_plan(
        raw_text=raw,
        metadata={},
        policy=_policy(),
        source_evidence=[SOURCE],
    )
    assert plan["passed"] is True
    assert plan["expected_figure_count"] == 1
    assert plan["decision"] == "required"


def test_named_program_flowchart_without_entity_is_blocked() -> None:
    raw = "本章给出了系统程序框图，但没有插入任何图件。"
    try:
        compile_visual_requirement_plan(
            raw_text=raw,
            metadata={},
            policy=_policy(),
            source_evidence=[SOURCE],
        )
    except VisualContentPolicyError as exc:
        assert "程序框图" in str(exc) or "program_flowchart" in str(exc)
    else:
        raise AssertionError("正文明确需要程序框图时，缺图没有被阻断")


def test_non_computer_major_keywords_do_not_force_visuals() -> None:
    samples = (
        ("行政管理", "本文分析县域部门之间的协同机制及责任链条。"),
        ("护理学", "本文讨论出院指导和健康教育的文字规范。"),
        ("工程管理", "本文讨论施工进度管理和合同风险防范。"),
    )
    for major, raw_text in samples:
        plan = compile_visual_requirement_plan(
            raw_text=raw_text,
            metadata={"major": major},
            policy=_policy(),
            source_evidence=[SOURCE],
        )
        assert plan["passed"] is True
        assert plan["decision"] == "not_required"
        assert plan["expected_figure_count"] == 0
        assert plan["expected_table_count"] == 0


def test_numeric_table_without_source_refs_is_blocked() -> None:
    raw = (
        "对比情况见表1。\n"
        '<!--TABLE_REQ:{"title":"样本数量表","headers":["年份","数量"],"rows":[["2022","10"]]}-->'
    )
    try:
        compile_visual_requirement_plan(
            raw_text=raw,
            metadata={},
            policy=_policy(),
            source_evidence=[SOURCE],
        )
    except VisualContentPolicyError as exc:
        assert "source_refs" in str(exc)
    else:
        raise AssertionError("数值表未绑定来源卡却通过")


def test_no_visual_need_is_allowed_without_filler() -> None:
    plan = compile_visual_requirement_plan(
        raw_text="本文仅进行规范文本分析，不声称存在流程图、统计图或数据表。",
        metadata={},
        policy=_policy(),
        source_evidence=[SOURCE],
    )
    assert plan["passed"] is True
    assert plan["decision"] == "not_required"
    assert plan["expected_figure_count"] == 0
    assert plan["expected_table_count"] == 0


def test_rendered_plan_blocks_missing_required_figure(tmp_path: Path) -> None:
    path = tmp_path / "missing_visual.docx"
    document = Document()
    document.add_paragraph("正文。")
    document.save(path)
    report = validate_rendered_visual_plan(
        path,
        {
            "required": True,
            "expected_figure_count": 1,
            "expected_table_count": 0,
            "required_items": [{"kind": "figure", "title": "系统功能结构图"}],
        },
    )
    assert report["passed"] is False
    assert any("至少 1 幅图" in item for item in report["failures"])


def test_workflow_inserts_prior_reference_before_table(tmp_path: Path) -> None:
    workflow = ThesisWorkflow(init_generator=False)
    builder = DocxBuilder()
    workflow._add_chapter_content(
        builder,
        "本段说明表格的字段结构。\n[[TABLE_1]]",
        tables=[{
            "number": 1,
            "title": "字段结构表",
            "headers": ["字段", "说明"],
            "rows": [["id", "主键"]],
            "source": "脱敏公开资料",
        }],
        chapter_number=2,
    )
    path = tmp_path / "auto_reference.docx"
    builder.save_to_path(path)
    report = inspect_media_and_footnotes(path, require_caption_cross_references=True)
    assert report["failures"] == []
    assert any("表1" in paragraph.text for paragraph in builder.doc.paragraphs)
