from _bootstrap import ensure_repo_root_on_path
REPO_ROOT = ensure_repo_root_on_path()

from pathlib import Path

from verify_real_thesis_samples import (
    _extract_missing_cover_fields_from_error,
    _resolve_case_definition,
    _resolve_cover_metadata_file,
    list_registered_cases,
)


def test_extract_missing_cover_fields_from_error() -> None:
    error = RuntimeError("封面必填字段缺失：指导教师、学习中心")
    assert _extract_missing_cover_fields_from_error(error) == ["指导教师", "学习中心"]


def test_resolve_cover_metadata_file_prefers_sidecar(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    source_path = tmp_path / "sample.docx"
    source_path.write_text("placeholder", encoding="utf-8")
    sidecar = source_path.with_suffix(".cover.json")
    sidecar.write_text("{}", encoding="utf-8")

    resolved = _resolve_cover_metadata_file(repo_root, source_path)
    assert resolved == sidecar.resolve()


def test_case_manifest_contains_fenghao_rebuild() -> None:
    repo_root = REPO_ROOT
    cases = list_registered_cases(repo_root)
    case_names = {item.name for item in cases}
    assert "fenghao_rebuild" in case_names
    assert "fenghao_format_revision" in case_names


def test_resolve_case_definition_keeps_mode_and_profile() -> None:
    repo_root = REPO_ROOT
    case = _resolve_case_definition(repo_root, "fenghao_format_revision")
    assert case is not None
    assert case.mode == "revision"
    assert case.school_profile == "guokai_default"
    assert "排版和结构修订" in case.instruction_text


if __name__ == "__main__":
    import tempfile

    test_extract_missing_cover_fields_from_error()
    with tempfile.TemporaryDirectory() as temp_dir:
        test_resolve_cover_metadata_file_prefers_sidecar(Path(temp_dir))
    test_case_manifest_contains_fenghao_rebuild()
    test_resolve_case_definition_keeps_mode_and_profile()
    print("test_verify_real_thesis_samples: PASS")

