# -*- coding: utf-8 -*-
"""按 2026-08-21 刘舒静老师最新平台意见修订三份护理学开题报告。

本轮只替换学校进度安排。题目、研究对象、研究方法、研究内容和论文框架
沿用上一轮已通过的版本，不因进度意见重新改写已获认可内容。
"""

from __future__ import annotations

from pathlib import Path

from scripts import revise_nursing_proposals_from_advisor_20260818 as previous
from src.core.proposal_schedule import build_locked_schedule_policy


ROOT = Path(__file__).resolve().parents[1]
NEW_SCHEDULE = [
    "（1）8月上旬—8月21日：确定选题，填写开题报告并上传综合实践平台，按照导师意见修改。",
    "（2）8月下旬—9月22日：收集整理文献资料，设计调查提纲并开展资料收集，撰写论文初稿并上传平台。",
    "（3）9月下旬—10月24日：按照导师意见修改，完成定稿；自行到知网或万方查重（重复率不超过30%），上传定稿和查重报告。",
    "（4）10月下旬—12月6日：配合论文评审；初评80分及以上者按要求参加答辩，答辩后上传答辩记录、修改稿和查重报告，等待终审。",
]
SCHEDULE_TERMS = [
    "8月上旬—8月21日",
    "8月下旬—9月22日",
    "9月下旬—10月24日",
    "10月下旬—12月6日",
]


def _specs() -> list[dict]:
    specs = _ORIGINAL_SPECS()
    latest = {
        "2545001200671": (Path(r"E:\Codex\Generated\Temp\codex-clipboard-900cf36a-2c52-43be-bd14-b03d0d5c75ba.png"), "2026-08-21 20:31:42"),
        "2545001200669": (Path(r"E:\Codex\Generated\Temp\codex-clipboard-0d0099da-2efb-4ae1-a408-8eb9ac3ab6f7.png"), "2026-08-21 16:26:03"),
        "2545001200672": (Path(r"E:\Codex\Generated\Temp\codex-clipboard-553d0bc0-b4e5-4b97-be30-a61d69b5bc29.png"), "2026-08-21 20:44:13"),
    }
    for spec in specs:
        screenshot, captured_at = latest[spec["student_id"]]
        spec["screenshot"] = screenshot
        spec["feedback_time"] = captured_at
        spec["feedback"] = [{
            "id": f"schedule_{spec['student_id']}_20260821",
            "instruction": "进度安排与学校安排不符，按导师给出的四阶段时间节点修改。题目、框架、研究方法和内容质量均合格，本轮不作其他改动。",
            "category": "format",
            "target": "论文工作进度安排",
            "expected_evidence": SCHEDULE_TERMS,
            "required_document_checks": ["proposal_locked_school_schedule"],
            "source_feedback_ids": [f"platform_{spec['student_id']}_20260821_{captured_at.replace('-', '').replace(':', '').replace(' ', '_')}"],
            "prevention": {"type": "required_schedule_terms", "values": SCHEDULE_TERMS},
        }]
    return specs


_ORIGINAL_SPECS = previous._specs
_ORIGINAL_METADATA = previous._metadata


def _metadata(spec: dict) -> dict:
    data = _ORIGINAL_METADATA(spec)
    data["schedule"] = list(NEW_SCHEDULE)
    data["schedule_policy"] = build_locked_schedule_policy(
        NEW_SCHEDULE,
        authority_id="platform_liu_shujing_nursing_20260821_schedule",
        evidence_description="2026-08-21 刘舒静老师平台意见：按学校四阶段时间节点执行；2026-09-02 平台意见确认 8月22日版本的时间安排完全符合学校要求。",
    )
    data["approval_note"] = "根据刘舒静老师2026-08-21平台进度安排意见，保留已认可内容，仅更新学校四阶段进度安排。"
    data["user_request"] = "根据导师最新平台意见修订三份护理学开题报告的进度安排，并完成结构、渲染和导师意见闭环验收。"
    return data


def main() -> None:
    previous.SCHEDULE = list(NEW_SCHEDULE)
    previous._specs = _specs
    previous._metadata = _metadata
    previous.main()


if __name__ == "__main__":
    main()
