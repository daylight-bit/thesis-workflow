"""导师意见闭环与预防规则的回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.advisor_feedback_loop import (
    AdvisorFeedbackError,
    build_feedback_closure_report,
    normalize_feedback_items,
    promote_resolved_feedback_rules,
)
from src.core.teacher_requirements import (
    TeacherRequirementError,
    audit_teacher_requirements,
    list_teacher_requirements,
    record_closed_teacher_requirements,
)


def _feedback_items() -> list[dict[str, object]]:
    return [
        {
            "id": "F01",
            "category": "citation",
            "instruction": "关键判断句需要给出对应来源引用。",
            "target": "第二章",
            "expected_evidence": ["该判断已补充可核验来源"],
            "required_document_checks": ["body_citation_superscript_compliant"],
            "prevention": {
                "type": "required_body_terms",
                "values": ["来源原文摘录"],
            },
        }
    ]


def _verification(status: str = "PASS") -> dict[str, object]:
    return {
        "checks": [
            {"name": "body_citation_superscript_compliant", "status": status},
        ]
    }


def test_advisor_feedback_requires_structured_items() -> None:
    try:
        normalize_feedback_items([])
    except AdvisorFeedbackError as exc:
        assert "advisor_feedback_items" in str(exc)
        return
    raise AssertionError("导师意见修订未提供逐条清单时必须阻断")


def test_feedback_closure_requires_text_evidence_and_document_check() -> None:
    items = normalize_feedback_items(_feedback_items())
    passed = build_feedback_closure_report(
        items=items,
        output_text="第二章中，该判断已补充可核验来源，并已完成修改。",
        docx_verification=_verification(),
    )
    failed = build_feedback_closure_report(
        items=items,
        output_text="第二章已修改。",
        docx_verification=_verification("FAIL"),
    )

    assert passed["passed"] is True
    assert passed["items"][0]["status"] == "resolved"
    assert failed["passed"] is False
    assert failed["items"][0]["missing_evidence"] == ["该判断已补充可核验来源"]
    assert failed["items"][0]["failed_document_checks"] == ["body_citation_superscript_compliant"]

    citation_missing = build_feedback_closure_report(
        items=items,
        output_text="第二章中，该判断已补充可核验来源，并已完成修改。",
        docx_verification=_verification(),
        evidence_locations={"该判断已补充可核验来源": {"has_superscript_citation": False}},
    )
    assert citation_missing["passed"] is False
    assert citation_missing["items"][0]["citation_evidence_missing"] == ["该判断已补充可核验来源"]


def test_closed_feedback_isolated_by_teacher_name_and_global_promotion_disabled() -> None:
    with TemporaryDirectory(prefix="advisor_feedback_registry_") as temp_dir:
        registry_file = Path(temp_dir) / "teacher_requirements.json"
        closure = build_feedback_closure_report(
            items=normalize_feedback_items(_feedback_items()),
            output_text="第二章中，该判断已补充可核验来源，并已完成修改。",
            docx_verification=_verification(),
        )

        recorded = record_closed_teacher_requirements(
            "回归教师甲",
            closure["items"],
            revision_id="revision-a",
            registry_file=registry_file,
        )
        assert recorded["active_requirement_ids"]
        assert list_teacher_requirements("回归教师甲", registry_file=registry_file)
        assert list_teacher_requirements("王老师", registry_file=registry_file) == []
        try:
            audit_teacher_requirements(
                "回归教师甲",
                body_text="正文缺少老师反复强调的材料。",
                headings=["绪论"],
                registry_file=registry_file,
            )
        except TeacherRequirementError as exc:
            assert "未满足该指导教师" in str(exc)
        else:
            raise AssertionError("同一教师名下后续论文缺少已闭环要求时必须阻断")

        unrelated = audit_teacher_requirements(
            "王老师",
            body_text="正文不应继承其他教师的要求。",
            headings=["绪论"],
            registry_file=registry_file,
        )
        assert unrelated["passed"] is True
        assert unrelated["applied_requirement_ids"] == []

        try:
            promote_resolved_feedback_rules(
                closure_report=closure,
                school_profile="guokai_default",
                major="行政管理",
                revision_id="revision-b",
                registry_file=Path(temp_dir) / "legacy.json",
                school_scope="国家开放大学广西分部",
            )
        except AdvisorFeedbackError as exc:
            assert "跨老师" in str(exc) and "已停用" in str(exc)
        else:
            raise AssertionError("旧跨老师推广入口必须显式阻断")


def test_teacher_document_checks_defer_before_render_then_block_after_render() -> None:
    with TemporaryDirectory(prefix="teacher_document_check_") as temp_dir:
        registry_file = Path(temp_dir) / "teacher_requirements.json"
        recorded = record_closed_teacher_requirements(
            "回归教师乙",
            [{
                "status": "resolved",
                "instruction": "三级标题需要按老师要求完成格式验收。",
                "category": "format",
                "prevention": {
                    "type": "required_document_checks",
                    "values": ["heading3_first_line_indent_compliant"],
                },
            }],
            revision_id="revision-format",
            registry_file=registry_file,
        )
        assert recorded["active_requirement_ids"]

        pre_render = audit_teacher_requirements(
            "回归教师乙",
            body_text="正文内容",
            headings=["绪论", "问题", "优化措施"],
            registry_file=registry_file,
        )
        assert pre_render["passed"] is True
        assert pre_render["deferred_requirements"]

        try:
            audit_teacher_requirements(
                "回归教师乙",
                body_text="正文内容",
                headings=["绪论", "问题", "优化措施"],
                document_checks={"heading3_first_line_indent_compliant": "FAIL"},
                registry_file=registry_file,
            )
        except TeacherRequirementError as exc:
            assert "failed_document_checks" in str(exc)
        else:
            raise AssertionError("渲染后格式验收失败时必须阻断同一教师名下后续稿件")

        post_render = audit_teacher_requirements(
            "回归教师乙",
            body_text="正文内容",
            headings=["绪论", "问题", "优化措施"],
            document_checks={"heading3_first_line_indent_compliant": "PASS"},
            registry_file=registry_file,
        )
        assert post_render["passed"] is True
