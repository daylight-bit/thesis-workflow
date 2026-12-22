"""登记刘舒静老师护理学开题反馈的已闭环通用规则。"""

from src.core.teacher_requirements import record_closed_teacher_requirements


def main() -> None:
    items = [
        {
            "id": "nursing_plan_language_20260827",
            "instruction": "护理学开题报告属于研究计划，研究目的、研究内容和背景不得预设调查结论；应使用拟调查、拟分析、可能存在等中性表述。",
            "category": "content",
            "status": "resolved",
            "prevention": {"type": "nursing_plan_language", "values": []},
            "scope": {"major": "护理学", "document_type": "proposal"},
            "source_feedback_ids": ["advisor_screenshot_20260827_nursing"],
            "resolved_revision_ids": ["rule_fix_20260827"],
        },
        {
            "id": "nursing_intro_heading_20260827",
            "instruction": "护理学非学位论文前言不单列（四）论文结构安排，结构由目录体现。",
            "category": "structure",
            "status": "resolved",
            "prevention": {"type": "forbidden_headings", "values": ["（四）论文结构安排"]},
            "scope": {"major": "护理学", "document_type": "proposal"},
            "source_feedback_ids": ["advisor_screenshot_20260827_nursing"],
            "resolved_revision_ids": ["rule_fix_20260827"],
        },
    ]
    print(record_closed_teacher_requirements("刘舒静", items, revision_id="rule_fix_20260827"))


if __name__ == "__main__":
    main()
