"""刘舒静老师护理学开题意见的脱敏回归样本。"""

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.proposal_verifier import _nursing_plan_language_failures
from src.core.teacher_requirements import audit_teacher_requirements


def _base() -> dict[str, str]:
    return {
        "major": "护理学",
        "purpose_background": "拟依据公开指南梳理护理环节，后续结合资料分析可能存在的问题。",
        "purpose_objective": "拟调查内容设置与操作指导，并提出改进对策。",
        "research_content": "拟从内容、操作、记录和转介等方面分析可能存在的问题。",
        "research_approach": "按照提出问题、资料分析和形成对策的计划推进。",
    }


def test_nursing_preset_conclusion_is_rejected() -> None:
    data = _base()
    data["purpose_objective"] = "调查现状，找出教育内容分层不足等问题并提出对策。"
    assert _nursing_plan_language_failures(data)


def test_nursing_neutral_plan_language_passes() -> None:
    assert _nursing_plan_language_failures(_base()) == []


def test_non_nursing_is_not_affected() -> None:
    data = _base()
    data["major"] = "行政管理"
    data["purpose_objective"] = "调查现状，找出管理不足并提出对策。"
    assert _nursing_plan_language_failures(data) == []


def test_teacher_rule_blocks_preset_language_and_intro_heading() -> None:
    with TemporaryDirectory() as temp:
        registry = Path(temp) / "teacher.json"
        registry.write_text(json.dumps({"version": 1, "teachers": {"刘舒静": {"requirements": [
            {"id": "plan", "status": "active", "prevention": {"type": "nursing_plan_language", "values": []}},
            {"id": "heading", "status": "active", "prevention": {"type": "forbidden_headings", "values": ["（四）论文结构安排"]}},
        ]}}}, ensure_ascii=False), encoding="utf-8")
        try:
            audit_teacher_requirements(
                "刘舒静",
                body_text="调查结果显示教育内容不足。",
                headings=["一、绪论", "（四）论文结构安排"],
                registry_file=registry,
            )
        except Exception as exc:
            assert "未满足" in str(exc)
        else:
            raise AssertionError("教师护理规则未拦截预设结论或绪论结构")


if __name__ == "__main__":
    test_nursing_preset_conclusion_is_rejected()
    test_nursing_neutral_plan_language_passes()
    test_non_nursing_is_not_affected()
    print("test_nursing_proposal_advisor_language: PASS")
