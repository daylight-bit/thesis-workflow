from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.document_spec import SpecLayer, merge_document_spec


def test_current_teacher_requirement_overrides_variable_school_rule() -> None:
    report = merge_document_spec(
        [
            SpecLayer(scope="school", source_id="school", values={"schedule": {"mode": "default_five_stage"}}, official=True),
            SpecLayer(scope="advisor", source_id="teacher:刘舒静", values={"schedule": {"mode": "teacher_four_stage"}}),
        ]
    )
    assert report["resolved"]["schedule"]["mode"] == "teacher_four_stage"
    assert report["requires_confirmation"] is False


def test_unverified_task_rule_cannot_override_school_rule() -> None:
    report = merge_document_spec(
        [
            SpecLayer(scope="school", source_id="school", values={"page": {"margins": "official"}}, official=True),
            SpecLayer(scope="task", source_id="task", values={"page": {"margins": "arbitrary"}}),
        ]
    )
    assert report["resolved"]["page"]["margins"] == "official"
    assert report["requires_confirmation"] is True
