from contextlib import contextmanager
from pathlib import Path

from src.core import formal_entry, teacher_requirements, topic_region_policy


def test_review_draft_entry_forces_nonpublishing_mode(monkeypatch, tmp_path):
    received = {}

    class Builder:
        def build(self, data, output_path):
            received["data"] = data
            received["output_path"] = output_path
            return output_path

    @contextmanager
    def publication_session():
        yield

    target = tmp_path / "review.docx"
    monkeypatch.setattr(formal_entry, "route_output_path_to_student_dir", lambda path, name: Path(path))
    monkeypatch.setattr(formal_entry, "_preflight_formal_write_locations", lambda path: None)
    monkeypatch.setattr(formal_entry, "formal_publication_session", publication_session)
    monkeypatch.setattr(formal_entry, "ProposalBuilder", Builder)

    result = formal_entry.build_proposal_review_draft(
        data={"student_name": "测试学生", "delivery_mode": "formal"},
        output_path=target,
    )

    assert result == str(target)
    assert received["data"]["delivery_mode"] == "draft"
    assert received["output_path"] == str(target)


def test_teacher_topic_gate_rejects_wrong_nursing_direction(monkeypatch):
    monkeypatch.setattr(
        teacher_requirements,
        "list_teacher_requirements",
        lambda teacher_name: [
            {
                "scope": {"major": "护理学", "document_type": "proposal"},
                "prevention": {
                    "type": "required_body_terms",
                    "values": ["现状调查", "对策"],
                },
            }
        ],
    )

    approved = topic_region_policy.validate_teacher_topic_requirements(
        "门诊高血压患者健康教育现状调查与对策——以某医院为例",
        teacher_name="当前教师",
        major="护理学",
    )
    wrong_direction = topic_region_policy.validate_teacher_topic_requirements(
        "老年患者跌倒风险评估与护理干预",
        teacher_name="当前教师",
        major="护理学",
    )

    assert approved["passed"]
    assert not wrong_direction["passed"]


def test_teacher_schedule_gate_accepts_required_date_ranges_with_dash(monkeypatch):
    monkeypatch.setattr(
        teacher_requirements,
        "list_teacher_requirements",
        lambda teacher_name, registry_file=None: [
            {
                "id": "schedule-rule",
                "scope": {"major": "护理学", "document_type": "proposal"},
                "prevention": {
                    "type": "required_schedule_terms",
                    "values": ["8月上旬—8月21日", "8月下旬—9月22日"],
                },
            }
        ],
    )

    result = teacher_requirements.audit_teacher_requirements(
        "当前教师",
        body_text="（1）8月上旬—8月21日完成开题。（2）8月下旬—9月22日开展调查。",
        headings=[],
        major_name="护理学",
        document_type="proposal",
    )

    assert result["passed"]
