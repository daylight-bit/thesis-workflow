"""登记并关闭护理开题预设结论问题（证据脱敏保存）。"""

from src.core.quality_issue_registry import record_quality_issue, validate_and_promote_issue


def main() -> None:
    issue = record_quality_issue(
        user_report="导师指出护理学开题把拟调查的问题写成了已完成调查结论，且绪论错误保留（四）论文结构安排。",
        evidence_paths=[
            r"E:\Codex\Generated\Temp\codex-clipboard-3b630484-5417-4979-9214-5c8b8bc39653.png",
            r"E:\Codex\Generated\Temp\codex-clipboard-c9edaf5f-158b-48ad-94f7-a31c17823335.png",
            r"E:\Codex\Generated\Temp\codex-clipboard-d973d91d-5756-466a-af4e-f0ac4de99918.png",
            r"E:\Codex\Generated\Temp\codex-clipboard-9063956e-253f-45e1-9b40-342fce371c18.png",
        ],
        affected_file="scripts/revise_nursing_proposals_from_advisor_20260818.py",
        location="护理学开题报告研究目的、研究内容与绪论提纲",
        root_cause="护理开题生成脚本使用了预设不足结论，并沿用了行政管理类绪论结构；护理专属验收缺少计划性语言与结构差异门禁。",
        impact_scope="project",
        task_id="nursing_advisor_20260827",
    )
    closed = validate_and_promote_issue(
        issue["issue_id"],
        document_fix={"passed": True, "structure_passed": True, "render_passed": True},
        project_fix={
            "paths": [
                "scripts/revise_nursing_proposals_from_advisor_20260818.py",
                "src/core/proposal_verifier.py",
                "tests/root_regression/test_nursing_proposal_advisor_language.py",
            ],
            "summary": "改为拟调查/可能存在的中性表述；护理提纲禁止单列（四）论文结构安排。",
        },
        regression={
            "failed_before": True,
            "passed_after": True,
            "tests": ["tests/root_regression/test_nursing_proposal_advisor_language.py"],
            "normal_cases_replayed": True,
        },
        target_status="已晋升",
        target_scope="task",
        user_confirmed=True,
    )
    print({"issue_id": closed["issue_id"], "status": closed["status"]})


if __name__ == "__main__":
    main()
