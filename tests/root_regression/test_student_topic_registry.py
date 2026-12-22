"""学生选题一对一登记回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

import json
import os
from pathlib import Path
import tempfile

from src.core.student_topic_registry import (
    StudentTopicRegistryError,
    get_topic_assignment,
    list_topic_assignments,
    record_outline_confirmation,
    register_confirmed_topic_assignment,
    update_student_teacher_assignment,
)
from src.core.proposal_identity import resolve_proposal_identity
from src.core.task_contract import compile_task_contract, validate_task_contract


def _candidates() -> list[dict]:
    path = Path("config/rule_packs/guokai_guangxi/nursing_undergrad/candidate_seed_sources.json")
    return list(json.loads(path.read_text(encoding="utf-8"))["candidates"])


def test_registers_unique_student_topic_assignments() -> None:
    candidates = _candidates()
    with tempfile.TemporaryDirectory() as temporary:
        registry = Path(temporary) / "student_topic_assignments.json"
        first = register_confirmed_topic_assignment(
            student_id="2545001200669",
            student_name="樊桂华",
            major="护理学",
            candidate=candidates[0],
            approval_note="用户已确认批量学生与护理小切口选题的一对一对应关系。",
            registry_path=registry,
        )
        second = register_confirmed_topic_assignment(
            student_id="2545001200671",
            student_name="周敏丽",
            major="护理学",
            candidate=candidates[1],
            approval_note="用户已确认批量学生与护理小切口选题的一对一对应关系。",
            registry_path=registry,
        )

        assert first["topic_confirmed"] is True
        assert first["outline_confirmed"] is False
        assert first["topic"] != second["topic"]
        assert len(list_topic_assignments(registry_path=registry)) == 2
        assert get_topic_assignment(student_id="2545001200671", registry_path=registry)["student_name"] == "周敏丽"


def test_rejects_same_topic_for_two_different_students() -> None:
    candidates = _candidates()
    with tempfile.TemporaryDirectory() as temporary:
        registry = Path(temporary) / "student_topic_assignments.json"
        register_confirmed_topic_assignment(
            student_id="2545001200669",
            student_name="樊桂华",
            major="护理学",
            candidate=candidates[0],
            approval_note="用户确认。",
            registry_path=registry,
        )
        try:
            register_confirmed_topic_assignment(
                student_id="2545001200671",
                student_name="周敏丽",
                major="护理学",
                candidate=candidates[0],
                approval_note="用户确认。",
                registry_path=registry,
            )
        except StudentTopicRegistryError as exc:
            assert "不能重复" in str(exc)
        else:
            raise AssertionError("同一题目被分配给不同学生时必须阻断。")


def test_rejects_silent_topic_replacement_for_same_student() -> None:
    candidates = _candidates()
    with tempfile.TemporaryDirectory() as temporary:
        registry = Path(temporary) / "student_topic_assignments.json"
        register_confirmed_topic_assignment(
            student_id="2545001200669",
            student_name="樊桂华",
            major="护理学",
            candidate=candidates[0],
            approval_note="用户确认。",
            registry_path=registry,
        )
        try:
            register_confirmed_topic_assignment(
                student_id="2545001200669",
                student_name="樊桂华",
                major="护理学",
                candidate=candidates[1],
                approval_note="用户确认。",
                registry_path=registry,
            )
        except StudentTopicRegistryError as exc:
            assert "显式确认" in str(exc)
        else:
            raise AssertionError("学生换题必须有显式替换确认。")


def test_teacher_assignment_is_saved_and_inherited_by_proposal_identity() -> None:
    """教师信息必须按学生登记继承，未知职称不可由旧模板补写。"""
    candidates = _candidates()
    previous_private_root = os.environ.get("THESIS_PRIVATE_STATE_DIR")
    with tempfile.TemporaryDirectory() as temporary:
        try:
            os.environ["THESIS_PRIVATE_STATE_DIR"] = str(Path(temporary) / "private_state")
            register_confirmed_topic_assignment(
                student_id="2545001200669",
                student_name="樊桂华",
                major="护理学",
                candidate=candidates[0],
                approval_note="用户确认。",
            )
            updated = update_student_teacher_assignment(
                student_id="2545001200669",
                student_name="樊桂华",
                teacher_name="刘舒静",
                teacher_title="讲师",
            )
            assert updated["teacher_name"] == "刘舒静"
            assert updated["teacher_title"] == "讲师"

            resolved = resolve_proposal_identity({
                "student_id": "2545001200669",
                "student_name": "樊桂华",
                "major": "护理学",
                "branch_school": "贵港开放大学",
                "learning_center": "桂平市学习中心",
            })
            assert resolved["data"]["teacher_name"] == "刘舒静"
            assert resolved["data"]["teacher_title"] == "讲师"
            assert resolved["data"]["thesis_title"] == candidates[0]["topic"]

            outline = "一、绪论\n（一）研究背景与意义\n二、研究对象与护理要点\n五、结论"
            confirmed = record_outline_confirmation(
                student_id="2545001200669",
                student_name="樊桂华",
                thesis_outline=outline,
                approval_note="用户要求据此完成对应开题报告。",
            )
            assert confirmed["outline_confirmed"] is True
            assert confirmed["outline_lines"] == outline.splitlines()
            assert confirmed["outline_hash"]
        finally:
            if previous_private_root is None:
                os.environ.pop("THESIS_PRIVATE_STATE_DIR", None)
            else:
                os.environ["THESIS_PRIVATE_STATE_DIR"] = previous_private_root


def test_task_contract_blocks_registered_student_topic_mix_up() -> None:
    candidates = _candidates()
    previous_private_root = os.environ.get("THESIS_PRIVATE_STATE_DIR")
    with tempfile.TemporaryDirectory() as temporary:
        try:
            os.environ["THESIS_PRIVATE_STATE_DIR"] = str(Path(temporary) / "private_state")
            register_confirmed_topic_assignment(
                student_id="2545001200669",
                student_name="樊桂华",
                major="护理学",
                candidate=candidates[0],
                approval_note="用户确认。",
            )
            data = {
                "student_id": "2545001200669",
                "student_name": "樊桂华",
                "major": "护理学",
                "branch_school": "桂平开放大学",
                "learning_center": "贵港开放大学、桂平市学习中心",
                "teacher_name": "测试教师",
                "teacher_title": "讲师",
                "thesis_title": candidates[0]["topic"],
                "topic_confirmed": True,
                "outline_confirmed": True,
            }
            contract = compile_task_contract(
                data,
                identity_report={"formal_eligible": True, "field_sources": {}},
                material_manifest={"ready_for_final_build": True},
                official_template_path=Path(
                    "config/rule_packs/guokai_guangxi/nursing_undergrad/assets/official/"
                    "附件3：广西开放大学毕业论文开题报告.docx"
                ),
                document_spec={"ready_for_final_build": True},
                task_package={"formal_ready": True},
                document_type="proposal",
            )
            report = validate_task_contract(
                contract,
                data,
                material_manifest={"ready_for_final_build": True},
                official_template_path=Path(
                    "config/rule_packs/guokai_guangxi/nursing_undergrad/assets/official/"
                    "附件3：广西开放大学毕业论文开题报告.docx"
                ),
                document_spec={"ready_for_final_build": True},
                task_package={"formal_ready": True},
                document_type="proposal",
            )
            assert contract["registered_topic_assignment"]["exists"] is True
            assert report["passed"] is True

            mixed_data = dict(data, thesis_title=candidates[1]["topic"])
            mixed_report = validate_task_contract(
                contract,
                mixed_data,
                material_manifest={"ready_for_final_build": True},
                official_template_path=Path(
                    "config/rule_packs/guokai_guangxi/nursing_undergrad/assets/official/"
                    "附件3：广西开放大学毕业论文开题报告.docx"
                ),
                document_spec={"ready_for_final_build": True},
                task_package={"formal_ready": True},
                document_type="proposal",
            )
            assert any("registered_topic_assignment_mismatch:thesis_title" == item for item in mixed_report["failures"])
        finally:
            if previous_private_root is None:
                os.environ.pop("THESIS_PRIVATE_STATE_DIR", None)
            else:
                os.environ["THESIS_PRIVATE_STATE_DIR"] = previous_private_root


if __name__ == "__main__":
    test_registers_unique_student_topic_assignments()
    test_rejects_same_topic_for_two_different_students()
    test_rejects_silent_topic_replacement_for_same_student()
    test_teacher_assignment_is_saved_and_inherited_by_proposal_identity()
    test_task_contract_blocks_registered_student_topic_mix_up()
    print("test_student_topic_registry: PASS")
