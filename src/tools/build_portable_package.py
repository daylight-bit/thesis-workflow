"""构建不携带学生、账号和历史成品的可移植论文项目净包。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Iterable

# 允许 ChatGPT/Codex 在后台直接运行该脚本，而不依赖用户设置 PYTHONPATH。
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.portable_governance import (
    PortableGovernanceError,
    build_governance_snapshot,
    collect_private_identity_tokens,
    load_governance_manifest,
    validate_portable_tree,
)
from src.core.supported_majors import (
    SupportedMajorError,
    require_supported_major_catalog,
)


ROOT_FILES = (
    "AGENTS.md", "README.md", "pytest.ini", "requirements.txt", "requirements-test.txt", "requirements-portable.txt", "thesis_assistant.py", "gui_launcher.py",
    "generate_case_documents.py", "generate_proposal_template.py", "generate_topic.py",
    "inspect_docx.py",
)
DIRECTORIES = (
    "src", "templates", "tests", "docs", "prompts",
)
PORTABLE_SCRIPT_FILES = (
    "scripts/prepare_render_environment.ps1",
    "scripts/run_portable_python.ps1",
    "scripts/run_project_tests.ps1",
)
CONFIG_FILES = (
    "config/config.example.yaml",
    "config/major_profiles.py",
    "config/proposal_identity_profiles.portable.json",
    "config/portable_governance.json",
    "config/supported_majors.json",
    "config/sample_lesson_registry.json",
)
CONFIG_DIRECTORIES = (
    "config/rule_packs/guokai_guangxi/administration_undergrad",
    "config/rule_packs/guokai_guangxi/nursing_undergrad",
    "config/rule_packs/guokai_guangxi/computer_science_undergrad",
    "config/rule_packs/guokai_guangxi/law_undergrad",
    "config/rule_packs/guokai_guangxi/chinese_literature_undergrad",
    "config/rule_packs/guokai_guangxi/civil_engineering_undergrad",
    "config/rule_packs/guokai_guangxi/engineering_management_undergrad",
    "config/rule_packs/guokai_guangxi/water_resources_engineering_undergrad",
    "config/rule_packs/guokai_guangxi/accounting_undergrad",
    "config/rule_packs/guokai_guangxi/business_administration_undergrad",
)
MAX_PORTABLE_ZIP_BYTES = 1024 * 1024 * 1024
RUNTIME_REQUIRED_IMPORTS = (
    "anthropic", "requests", "bs4", "lxml", "selenium", "nltk", "six", "spellchecker",
    "rapidfuzz", "diff_match_patch", "docx", "matplotlib", "docxtpl", "docxcompose",
    "docx2python", "jinja2", "fitz", "pdfminer", "citeproc", "language_tool_python",
    "dotenv", "yaml", "tqdm", "colorama", "rich", "click", "pathlib2", "numpy",
    "PIL", "pytest", "pip",
)
DESKTOP_MONITOR_PATHS = (
    "desktop-monitor/electron",
    "desktop-monitor/examples",
    "desktop-monitor/src",
    "desktop-monitor/tests",
    "desktop-monitor/README.md",
    "desktop-monitor/网站监控.md",
    "desktop-monitor/index.html",
    "desktop-monitor/package.json",
    "desktop-monitor/package-lock.json",
    "desktop-monitor/tsconfig.json",
    "desktop-monitor/vite.config.ts",
)
EXCLUDED_NAMES = {
    "node_modules", "release", "dist", "build", "__pycache__", ".env", "nul", ".git",
    "output", "log", "logs", "workflow_states", "cache", "tmp", "private_state", "audits", "archive",
    "test_intelligent_proposal_contract.py", "test_proposal_official_baseline.py",
    "test_output_organization.py",
    "apply_wang_shuhang_feedback.py", "fix_priority_theses.py", "pre_run_checklist.md",
    "guokai_reference_sample.docx", "proposal_reference.docx",
    "test_e2e_pipeline.py", "test_student.yaml", "verification_report.json",
    "test_student_topic_registry.py",
    "test_deliverable_finalizer.py", "test_document_pipeline_contract.py",
    "test_fix_priority_theses_yuan.py", "test_rebuild_artifacts.py",
    "test_rebuild_cover_metadata.py", "test_trellis_runtime.py",
    "test_word_modifier_revision_behaviors.py",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _ignore(_: str, names: list[str]) -> set[str]:
    return {name for name in names if name in EXCLUDED_NAMES or name.endswith(".pyc")}


def _copy_if_present(source_root: Path, destination_root: Path, relative: str) -> None:
    source = source_root / relative
    destination = destination_root / relative
    if not source.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, ignore=_ignore, dirs_exist_ok=True)
    else:
        shutil.copy2(source, destination)


def _copy_external_if_present(source: str | Path | None, destination_root: Path, relative: str, *, required: bool = False) -> bool:
    """复制运行版外部资源；manifest 只记录包内相对路径，不泄露构建机路径。"""
    if not source:
        if required:
            raise PortableGovernanceError(f"缺少运行版资源：{relative}")
        return False
    source_path = Path(source).expanduser().resolve()
    if not source_path.exists():
        if required:
            raise PortableGovernanceError(f"运行版资源不存在：{source_path}")
        return False
    destination = destination_root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source_path.is_dir():
        shutil.copytree(source_path, destination, ignore=_ignore, dirs_exist_ok=True)
    else:
        shutil.copy2(source_path, destination)
    return True


def _copy_python_runtime(source: str | Path, destination_root: Path) -> None:
    """复制解释器本体，剔除其自带的大型 site-packages；项目依赖另行从受控目录复制。"""
    source_path = Path(source).expanduser().resolve()
    if not (source_path / "python.exe").exists():
        raise PortableGovernanceError(f"Python 运行时不完整：{source_path}")
    destination = destination_root / "runtime" / "python"

    def ignore_runtime(directory: str, names: list[str]) -> set[str]:
        current = Path(directory)
        if current == source_path / "Lib":
            return {"site-packages"} & set(names)
        return _ignore(directory, names)

    shutil.copytree(source_path, destination, ignore=ignore_runtime, dirs_exist_ok=True)


def _install_public_identity_profile(source_root: Path, destination_root: Path) -> None:
    source = source_root / "config" / "proposal_identity_profiles.portable.json"
    if not source.exists():
        raise PortableGovernanceError("缺少外发包专用的脱敏身份档案。")
    destination = destination_root / "config" / "proposal_identity_profiles.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _file_manifest(root: Path) -> list[dict[str, str | int]]:
    files: list[dict[str, str | int]] = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative == "PORTABLE_MANIFEST.json":
            continue
        files.append({"path": relative, "sha256": _sha256(path), "size_bytes": path.stat().st_size})
    return files


def _remove_readonly(function: object, path: str, _: object) -> None:
    os_path = Path(path)
    os_path.chmod(stat.S_IWRITE)
    function(path)  # type: ignore[operator]


def _validate_formal_major_support(root: Path) -> dict[str, object]:
    """打包前、暂存后和解包后都必须验证正式专业规则包。"""
    try:
        report = require_supported_major_catalog(root)
    except SupportedMajorError as exc:
        raise PortableGovernanceError(str(exc)) from exc
    catalog_directories = {
        str(item.get("rule_pack", "") or "").replace("\\", "/")
        for item in report.get("supported_majors", [])  # type: ignore[union-attr]
        if str(item.get("rule_pack", "") or "").strip()  # type: ignore[union-attr]
    }
    configured_directories = {item.replace("\\", "/") for item in CONFIG_DIRECTORIES}
    if catalog_directories != configured_directories:
        missing = sorted(catalog_directories - configured_directories)
        stale = sorted(configured_directories - catalog_directories)
        details = []
        if missing:
            details.append("打包清单缺少：" + "、".join(missing))
        if stale:
            details.append("打包清单多出：" + "、".join(stale))
        raise PortableGovernanceError("正式专业目录与打包配置不一致；" + "；".join(details))
    return report


def _validate_bundled_runtime(root: Path) -> dict[str, object]:
    """使用包内 Python 实际导入关键模块，禁止只检查目录存在。"""
    python_exe = root / "runtime" / "python" / "python.exe"
    site_packages = root / "runtime" / "site-packages"
    if not python_exe.is_file() or not site_packages.is_dir():
        raise PortableGovernanceError("运行版缺少包内 Python 或 site-packages。")
    code = (
        "import importlib,json; "
        f"mods={list(RUNTIME_REQUIRED_IMPORTS)!r}; "
        "result={}; "
        "\nfor name in mods:\n"
        "    try:\n"
        "        importlib.import_module(name); result[name]={'passed': True, 'error': ''}\n"
        "    except Exception as exc:\n"
        "        result[name]={'passed': False, 'error': f'{type(exc).__name__}: {exc}'}\n"
        "print(json.dumps(result, ensure_ascii=False)); "
        "raise SystemExit(0 if all(item['passed'] for item in result.values()) else 1)"
    )
    environment = dict(os.environ)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONPATH"] = str(site_packages)
    completed = subprocess.run(
        [str(python_exe), "-s", "-c", code],
        cwd=str(root),
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    try:
        modules = json.loads((completed.stdout or "{}").strip().splitlines()[-1])
    except (ValueError, IndexError):
        modules = {}
    failures = [name for name, status in modules.items() if not bool(status.get("passed"))]
    if completed.returncode != 0 or len(modules) != len(RUNTIME_REQUIRED_IMPORTS) or failures:
        detail = "、".join(failures) or (completed.stderr or completed.stdout or "未知导入错误").strip()[:1000]
        raise PortableGovernanceError("包内 Python 依赖导入失败：" + detail)
    return {
        "schema_version": 1,
        "passed": True,
        "python": "runtime/python/python.exe",
        "site_packages": "runtime/site-packages",
        "required_module_count": len(RUNTIME_REQUIRED_IMPORTS),
        "modules": modules,
    }


def build_portable_package(
    *,
    source_root: str | Path,
    destination: str | Path,
    python_runtime: str | Path | None = None,
    site_packages: str | Path | None = None,
    monitor_executable: str | Path | None = None,
    include_runtime: bool = False,
) -> dict[str, str | int | list[str]]:
    """构建目录和 zip；任何私有运行资料混入时直接拒绝。"""
    source = Path(source_root).expanduser().resolve()
    destination_dir = Path(destination).expanduser().resolve()
    if not source.exists():
        raise PortableGovernanceError(f"项目根目录不存在：{source}")
    source_support_report = _validate_formal_major_support(source)
    manifest = load_governance_manifest(source)
    package_name = f"thesis-workflow-portable-{manifest['package_version']}"
    destination_dir.mkdir(parents=True, exist_ok=True)
    package_dir = destination_dir / package_name
    zip_path = destination_dir / f"{package_name}.zip"
    if package_dir.exists() or zip_path.exists():
        raise PortableGovernanceError("目标位置已有同版本外发包，请先选择空目录或升级治理包版本。")

    sensitive_values = collect_private_identity_tokens(source)

    with TemporaryDirectory(prefix="thesis_portable_", dir=str(destination_dir)) as temporary:
        staging = Path(temporary) / package_name
        staging.mkdir(parents=True, exist_ok=True)
        for relative in ROOT_FILES + DIRECTORIES + CONFIG_FILES + CONFIG_DIRECTORIES + DESKTOP_MONITOR_PATHS:
            _copy_if_present(source, staging, relative)
        for relative in PORTABLE_SCRIPT_FILES:
            _copy_if_present(source, staging, relative)
        runtime_included = False
        monitor_included = False
        runtime_validation_report: dict[str, object] = {}
        if include_runtime:
            if not python_runtime:
                raise PortableGovernanceError("缺少 Python 运行时目录。")
            _copy_python_runtime(python_runtime, staging)
            runtime_included = True
            _copy_external_if_present(site_packages, staging, "runtime/site-packages", required=True)
            monitor_included = _copy_external_if_present(monitor_executable, staging, "desktop-monitor/论文状态监控助手.exe", required=True)
            (staging / "runtime" / "README.md").write_text(
                "本目录包含可移植 Python 运行时和项目依赖。ChatGPT/Codex 会优先使用 runtime/python/python.exe。\n",
                encoding="utf-8",
            )
            runtime_validation_report = _validate_bundled_runtime(staging)
            (staging / "RUNTIME_VALIDATION_REPORT.json").write_text(
                json.dumps(runtime_validation_report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        _install_public_identity_profile(source, staging)
        staging_support_report = _validate_formal_major_support(staging)
        (staging / "SUPPORTED_MAJORS_REPORT.json").write_text(
            json.dumps(staging_support_report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        validation = validate_portable_tree(staging, sensitive_values=sensitive_values)
        if not validation["passed"]:
            raise PortableGovernanceError("外发包混入私有资料：" + "、".join(validation["violations"]))
        snapshot = build_governance_snapshot(repo_root=source)
        portable_manifest = {
            "schema_version": 1,
            "package_name": package_name,
            "governance": snapshot,
            "supported_majors": {
                "catalog": "config/supported_majors.json",
                "validation_report": "SUPPORTED_MAJORS_REPORT.json",
                "formal_major_count": int(staging_support_report.get("formal_major_count", 0) or 0),
                "all_required_rule_packs_present": True,
                "items": [
                    {
                        "major_id": item.get("major_id", ""),
                        "display_name": item.get("display_name", ""),
                        "aliases": list(item.get("aliases", []) or []),
                        "rule_pack": item.get("rule_pack", ""),
                        "strict_scope_match": bool(item.get("strict_scope_match")),
                    }
                    for item in staging_support_report.get("supported_majors", [])
                ],
            },
            "contents": _file_manifest(staging),
            "privacy": {
                "contains_student_data": False,
                "contains_teacher_feedback": False,
                "contains_platform_credentials": False,
                "contains_historical_deliverables": False,
                "content_scan_passed": True,
            },
            "runtime": {
                "included": bool(runtime_included),
                "python": "runtime/python/python.exe" if runtime_included else "",
                "site_packages": "runtime/site-packages" if runtime_included else "",
                "monitor_executable": "desktop-monitor/论文状态监控助手.exe" if monitor_included else "",
                "validation_report": "RUNTIME_VALIDATION_REPORT.json" if runtime_included else "",
                "dependency_import_passed": bool(runtime_validation_report.get("passed")) if runtime_included else False,
                "required_module_count": int(runtime_validation_report.get("required_module_count", 0) or 0),
                "renderer_setup_required": True,
                "renderer_note": "WPS/LibreOffice 属于本机渲染环境；缺失时正式交付继续阻断，不伪造通过。",
            },
        }
        (staging / "PORTABLE_MANIFEST.json").write_text(
            json.dumps(portable_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        shutil.move(str(staging), str(package_dir))
    archive_base = destination_dir / package_name
    shutil.make_archive(str(archive_base), "zip", root_dir=str(destination_dir), base_dir=package_name)
    if zip_path.stat().st_size >= MAX_PORTABLE_ZIP_BYTES:
        if package_dir.exists():
            shutil.rmtree(package_dir, onexc=_remove_readonly)
        zip_path.unlink(missing_ok=True)
        raise PortableGovernanceError("外发 ZIP 达到或超过 1GB，已阻断交付。")
    try:
        with TemporaryDirectory(prefix="thesis_portable_verify_", dir=str(destination_dir)) as temporary:
            shutil.unpack_archive(str(zip_path), temporary, "zip")
            extracted = Path(temporary) / package_name
            zip_validation = validate_portable_tree(extracted, sensitive_values=sensitive_values)
            if not zip_validation["passed"]:
                raise PortableGovernanceError(
                    "ZIP 解包复检发现私有资料：" + "、".join(zip_validation["violations"])
                )
            extracted_support_report = _validate_formal_major_support(extracted)
            if int(extracted_support_report.get("formal_major_count", 0) or 0) != int(
                source_support_report.get("formal_major_count", 0) or 0
            ):
                raise PortableGovernanceError("ZIP 解包后的正式支持专业数量与源码不一致。")
            if include_runtime:
                _validate_bundled_runtime(extracted)
    except Exception:
        if package_dir.exists():
            shutil.rmtree(package_dir, onexc=_remove_readonly)
        if zip_path.exists():
            zip_path.unlink()
        raise
    return {
        "package_dir": str(package_dir),
        "zip_path": str(zip_path),
        "file_count": len(_file_manifest(package_dir)),
        "package_version": str(manifest["package_version"]),
        "privacy_scan_passed": True,
        "zip_recheck_passed": True,
        "runtime_import_recheck_passed": bool(include_runtime),
        "supported_major_count": int(source_support_report.get("formal_major_count", 0) or 0),
        "supported_major_names": [
            str(item.get("display_name", "") or "")
            for item in source_support_report.get("supported_majors", [])
        ],
        "zip_size_bytes": zip_path.stat().st_size,
        "zip_sha256": _sha256(zip_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="构建论文项目可移植净包。")
    parser.add_argument("--source-root", default=str(PROJECT_ROOT))
    parser.add_argument("--destination", required=True)
    parser.add_argument("--python-runtime", default="")
    parser.add_argument("--site-packages", default="")
    parser.add_argument("--monitor-executable", default="")
    parser.add_argument("--include-runtime", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build_portable_package(
        source_root=args.source_root,
        destination=args.destination,
        python_runtime=args.python_runtime,
        site_packages=args.site_packages,
        monitor_executable=args.monitor_executable,
        include_runtime=args.include_runtime,
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
