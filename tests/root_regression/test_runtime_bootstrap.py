"""项目Python与pytest自动引导入口回归。"""

from __future__ import annotations

from pathlib import Path
import subprocess

from _bootstrap import ensure_repo_root_on_path

ROOT = ensure_repo_root_on_path()

from src.tools.build_portable_package import PORTABLE_SCRIPT_FILES, ROOT_FILES


def test_runtime_bootstrap_is_portable_and_private() -> None:
    runner = ROOT / "scripts" / "run_portable_python.ps1"
    test_runner = ROOT / "scripts" / "run_project_tests.ps1"
    requirements = ROOT / "requirements-test.txt"
    source = runner.read_text(encoding="utf-8")

    assert runner.exists()
    assert test_runner.exists()
    assert "pytest" in requirements.read_text(encoding="utf-8").lower()
    assert "private_state\\runtime" in source
    assert "requirements-test.txt" in source
    assert "PIP_CACHE_DIR" in source
    assert "C:\\Users\\28127" not in source
    assert "requirements-test.txt" in ROOT_FILES
    assert "scripts/run_portable_python.ps1" in PORTABLE_SCRIPT_FILES
    assert "scripts/run_project_tests.ps1" in PORTABLE_SCRIPT_FILES


def test_runtime_bootstrap_can_import_pytest() -> None:
    runner = ROOT / "scripts" / "run_portable_python.ps1"
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(runner),
            "-m",
            "pytest",
            "--version",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr or completed.stdout
    assert "pytest" in completed.stdout.lower()
