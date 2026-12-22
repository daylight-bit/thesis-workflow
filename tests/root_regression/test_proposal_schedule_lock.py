from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.proposal_schedule import (
    build_locked_schedule_policy,
    validate_locked_schedule_policy,
)


SCHOOL_SCHEDULE = [
    "（1）8月上旬—8月21日：确定选题，填写开题报告并上传综合实践平台，按照导师意见修改。",
    "（2）8月下旬—9月22日：收集整理文献资料，设计调查提纲并开展资料收集，撰写论文初稿并上传平台。",
    "（3）9月下旬—10月24日：按照导师意见修改，完成定稿；自行到知网或万方查重（重复率不超过30%），上传定稿和查重报告。",
    "（4）10月下旬—12月6日：配合论文评审；初评80分及以上者按要求参加答辩，答辩后上传答辩记录、修改稿和查重报告，等待终审。",
]


def test_authoritative_school_schedule_is_locked_after_feedback() -> None:
    policy = build_locked_schedule_policy(
        SCHOOL_SCHEDULE,
        authority_id="platform_liu_shujing_nursing_20260821_schedule",
        evidence_description="2026-08-21 平台老师原始意见；2026-09-02 再次确认旧版安排合规。",
    )
    assert validate_locked_schedule_policy(SCHOOL_SCHEDULE, policy)["passed"] is True


def test_regenerated_schedule_is_rejected_even_when_stage_count_is_unchanged() -> None:
    policy = build_locked_schedule_policy(
        SCHOOL_SCHEDULE,
        authority_id="platform_liu_shujing_nursing_20260821_schedule",
        evidence_description="平台老师原始意见截图。",
    )
    regenerated = [
        "（1）2026年7月20日—7月29日：资料收集。",
        "（2）2026年7月30日—8月7日：开题修改。",
        "（3）2026年8月8日—8月17日：论文初稿。",
        "（4）2026年8月18日—8月27日：中期修改。",
    ]
    report = validate_locked_schedule_policy(regenerated, policy)
    assert report["passed"] is False
    assert "current_schedule_drift" in report["failures"]
