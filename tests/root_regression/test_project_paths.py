from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path

from src.core.config import Config
from src.core.output_coordinator import DocumentOutputCoordinator, sanitize_filename
from src.core.project_paths import get_project_paths


def main() -> None:
    paths = get_project_paths()
    config = Config()
    output_coordinator = DocumentOutputCoordinator(paths)

    assert paths.repo_root == Path(__file__).resolve().parent
    assert config.project_root == paths.repo_root
    assert config.logs_dir == paths.logs_dir
    assert config.templates_dir == paths.templates_dir
    assert (paths.config_dir / "config.yaml").exists()
    assert paths.templates_dir.exists()

    expected_output_dir = paths.repo_root / "output"
    assert config.output_dir == expected_output_dir
    assert output_coordinator.student_output_dir("张三") == expected_output_dir / "张三"
    assert output_coordinator.run_summary_path("测试题目").parent == paths.logs_dir
    assert output_coordinator.template_path("proposal_template.docx") == paths.templates_dir / "proposal_template.docx"
    assert sanitize_filename('A:B*论文?') == "A_B_论文"

    print("test_project_paths: PASS")
    print(f"repo_root={paths.repo_root}")
    print(f"output_dir={config.output_dir}")
    print(f"logs_dir={config.logs_dir}")


if __name__ == "__main__":
    main()

