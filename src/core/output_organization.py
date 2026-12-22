"""面向交付的论文输出目录约定。"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import shutil
import json
import hashlib
from datetime import datetime

from .project_paths import get_project_paths


ARTIFACTS_DIRECTORY_NAME = "_artifacts"
INTERNAL_DIRECTORY_NAME = "_internal"
HISTORY_DIRECTORY_NAME = "_history"
SUBMISSION_FILENAME = "可提交终稿.docx"
OFFICIAL_PROPOSAL_FILENAME = "开题报告正式版.docx"


def _delivery_filename_component(value: str) -> str:
    """保留题目可读性，仅替换 Windows 文件名不允许的字符。"""
    text = re.sub(r"\s+", " ", str(value or "").strip())
    return re.sub(r'[<>:"/\\\\|?*\x00-\x1f]', "_", text).strip(". ")


def build_delivery_filename(
    *,
    student_id: str,
    student_name: str,
    major: str,
    thesis_title: str,
    document_label: str,
) -> str:
    """生成学生可识别的正式交付文件名，保留完整题目与中文标点。"""
    # 正文与开题报告需要在同一学生目录并存，统一用文档类型后缀区分。
    label = _delivery_filename_component(document_label) or '文档'
    normalized_label = '正文' if label in {'论文', '正文'} else label
    suffix = f'（{normalized_label}）.docx'
    parts = [
        _delivery_filename_component(value)
        for value in (student_id, student_name, major, thesis_title)
        if _delivery_filename_component(value)
    ]
    stem = "_".join(parts) or "未命名论文"
    # 控制文件名长度但优先保留学号、姓名、专业和交付类型；正常论文题目不会被截断。
    return f"{stem[: 180 - len(suffix)].rstrip(' ._')}{suffix}"


def normalize_student_folder_name(student_name: str) -> str:
    """生成安全、稳定的学生文件夹名，不把学号等字段写入目录名。"""
    value = re.sub(r"\s+", " ", str(student_name or "").strip())
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(". ")
    return value[:80]


def student_delivery_dir(student_name: str) -> Path:
    """返回 output\\学生姓名，姓名为空时返回 output 根目录。"""
    output_root = get_project_paths().output_dir.resolve()
    folder_name = normalize_student_folder_name(student_name)
    return output_root / folder_name if folder_name else output_root


def route_output_path_to_student_dir(output_path: str | Path, student_name: str) -> Path:
    """仅重定向直接写到 output 根目录的 Word，尊重显式自定义目录。"""
    candidate = Path(output_path).expanduser().resolve()
    output_root = get_project_paths().output_dir.resolve()
    if normalize_student_folder_name(student_name) and candidate.parent == output_root:
        return student_delivery_dir(student_name) / candidate.name
    return candidate


def mark_hidden(path: str | Path) -> bool:
    """在 Windows 中尽力隐藏内部目录；失败不影响论文交付。"""
    target = Path(path).expanduser().resolve()
    if os.name != "nt" or not target.exists():
        return False
    try:
        attributes = ctypes.windll.kernel32.GetFileAttributesW(str(target))
        if attributes == 0xFFFFFFFF:
            return False
        return bool(ctypes.windll.kernel32.SetFileAttributesW(str(target), attributes | 0x2))
    except Exception:
        return False


def artifact_directory_for_output(output_path: str | Path) -> Path:
    """为一份 Word 创建隐藏的 _artifacts\\论文文件名 验收材料目录。"""
    resolved_output = Path(output_path).expanduser().resolve()
    artifact_root = resolved_output.parent / ARTIFACTS_DIRECTORY_NAME
    artifact_dir = artifact_root / resolved_output.stem
    artifact_dir.mkdir(parents=True, exist_ok=True)
    mark_hidden(artifact_root)
    mark_hidden(artifact_dir)
    return artifact_dir


def verification_report_path_for_output(output_path: str | Path) -> Path:
    """返回验收报告路径，避免在论文 Word 同级生成 sidecar JSON。"""
    return artifact_directory_for_output(output_path) / "docx_verification.json"


def internal_output_dir() -> Path:
    """返回隐藏的 output 内部归档目录。"""
    target = get_project_paths().output_dir.resolve() / INTERNAL_DIRECTORY_NAME
    target.mkdir(parents=True, exist_ok=True)
    mark_hidden(target)
    return target


def publish_review_copy(output_path: str | Path, *, metadata: dict, visual_report: dict) -> Path:
    """发布已核验的教师审阅稿；保留旧文件，不伪装为正式终稿。"""
    source = Path(output_path).resolve()
    artifacts = artifact_directory_for_output(source)
    from .publication_evidence import require_publication_evidence
    require_publication_evidence(source, artifacts)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    render = json.loads((artifacts / 'render_validation.json').read_text(encoding='utf-8'))
    verification = json.loads((artifacts / 'docx_verification.json').read_text(encoding='utf-8'))
    if verification.get('overall_result') != 'PASS':
        raise RuntimeError('文档结构验收未通过，禁止发布审阅稿。')
    if not render.get('passed') or render.get('source_sha256') != digest:
        raise RuntimeError('渲染证据缺失或文件哈希不一致。')
    if not visual_report.get('passed') or visual_report.get('source_sha256') != digest:
        raise RuntimeError('缺少与当前文件绑定的页面视觉验收。')
    filename = build_delivery_filename(**{key: metadata[key] for key in
        ('student_id', 'student_name', 'major', 'thesis_title')}, document_label='论文')
    parent = student_delivery_dir(metadata['student_name'])
    # 已打开或已经交付的同名稿保持原位，审阅版本放入学生目录下独立批次。
    target_dir = parent / ('教师审阅稿_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    target_dir.mkdir(parents=True, exist_ok=False)
    target = target_dir / filename
    shutil.copy2(source, target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise RuntimeError('发布副本与已验收原稿不一致。')
    report_dir = target_dir / ARTIFACTS_DIRECTORY_NAME
    report_dir.mkdir()
    for name in ('render_validation.json', 'docx_verification.json', 'revision_report.json',
                 'task_state.json', 'citation_alignment_report.json'):
        if (artifacts / name).exists():
            shutil.copy2(artifacts / name, report_dir / name)
    (report_dir / 'delivery_report.json').write_text(json.dumps({
        'delivery_status': 'teacher_review', 'source_path': str(source),
        'output_path': str(target), 'source_sha256': digest,
        'visual_validation': visual_report,
        'formal_eligible': False,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


def publish_submission_copy(
    output_path: str | Path,
    *,
    production: bool,
    delivery_dir: str | Path | None = None,
    student_id: str = "",
    student_name: str = "",
    major: str = "",
    thesis_title: str = "",
) -> tuple[Path, Dict[str, object]]:
    """为通过 production 门禁的 Word 发布按学生和完整题目命名的论文副本。"""
    source = Path(output_path).expanduser().resolve()
    if not production or not source.exists():
        return source, {"published": False, "reason": "not_production_or_source_missing"}
    if not all(str(value or "").strip() for value in (student_id, student_name, major, thesis_title)):
        raise RuntimeError("正式发布缺少学号、姓名、专业或题目，禁止使用通用文件名。")
    target_filename = (
        build_delivery_filename(
            student_id=student_id,
            student_name=student_name,
            major=major,
            thesis_title=thesis_title,
            document_label="论文",
        )
        if all(str(value or "").strip() for value in (student_id, student_name, major, thesis_title))
        else SUBMISSION_FILENAME
    )
    source_artifacts = artifact_directory_for_output(source)
    gate_path = source_artifacts / "quality_gate_report.json"
    from .publication_evidence import require_publication_evidence
    delivery_evidence = require_publication_evidence(source, source_artifacts)
    try:
        gate = json.loads(gate_path.read_text(encoding="utf-8")) if gate_path.exists() else {}
    except (OSError, ValueError):
        gate = {}
    if str(gate.get("delivery_status", "") or "") not in {
        "quality_gate_passed_pending_publication",
        "final_eligible",
    }:
        raise RuntimeError("论文终稿缺少通过状态的 quality_gate_report.json，禁止发布可提交终稿。")
    (source_artifacts / "delivery_gate_report.json").write_text(
        json.dumps(delivery_evidence, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rule_pack = dict(gate.get("rule_pack", {}) or {})
    if str(rule_pack.get("profile_name", "") or "") == "guokai_guangxi_administration_undergrad":
        required_governance = (
            source_artifacts / "identity_resolution_report.json",
            source_artifacts / "material_manifest.json",
            source_artifacts / "task_contract.json",
        )
        contract_validation = dict(gate.get("task_contract_validation", {}) or {})
        if not all(path.exists() for path in required_governance) or not bool(contract_validation.get("passed", False)):
            raise RuntimeError("国开广西行政管理终稿缺少身份、材料清单或任务合同验收证据，禁止发布可提交终稿。")
    destination_dir = (
        Path(delivery_dir).expanduser().resolve()
        if delivery_dir is not None
        else student_delivery_dir(student_name)
        if normalize_student_folder_name(student_name)
        else source.parent
    )
    destination_dir.mkdir(parents=True, exist_ok=True)
    target = destination_dir / target_filename
    if source == target:
        return source, {"published": False, "reason": "already_delivery_filename", "submission_path": str(source)}
    # 用户在 WPS 中打开旧稿时，不能强制覆盖或移动。保留已验收的重建稿，等待文件释放后再替换。
    if target.exists():
        try:
            descriptor = os.open(str(target), os.O_WRONLY)
            os.close(descriptor)
        except PermissionError:
            return source, {
                "published": False,
                "reason": "submission_file_locked",
                "submission_path": str(target),
                "staged_path": str(source),
            }
    history_dir = destination_dir / HISTORY_DIRECTORY_NAME
    archived: list[str] = []
    skipped_locked: list[str] = []
    for candidate in destination_dir.glob("*.docx"):
        if candidate == source or candidate.name == target_filename or candidate.name.startswith("~$"):
            continue
        if "开题报告" in candidate.name:
            continue
        history_dir.mkdir(parents=True, exist_ok=True)
        destination = history_dir / candidate.name
        if destination.exists():
            destination = history_dir / f"{candidate.stem}_history{candidate.suffix}"
        try:
            candidate.replace(destination)
            archived.append(str(destination))
        except PermissionError:
            skipped_locked.append(str(candidate))
    if target.exists() and target != source:
        history_dir.mkdir(parents=True, exist_ok=True)
        try:
            target.replace(history_dir / f"{target.stem}_上一版{target.suffix}")
        except PermissionError:
            return source, {
                "published": False,
                "reason": "submission_file_locked",
                "submission_path": str(target),
                "staged_path": str(source),
                "skipped_locked_paths": skipped_locked,
            }
    try:
        shutil.copy2(source, target)
    except PermissionError:
        return source, {
            "published": False,
            "reason": "submission_file_locked",
            "submission_path": str(target),
            "staged_path": str(source),
            "skipped_locked_paths": skipped_locked,
        }
    submission_artifacts = artifact_directory_for_output(target)
    if source_artifacts.exists() and source_artifacts != submission_artifacts:
        if submission_artifacts.exists() and any(submission_artifacts.iterdir()):
            archive_root = destination_dir / ARTIFACTS_DIRECTORY_NAME / HISTORY_DIRECTORY_NAME
            archive_root.mkdir(parents=True, exist_ok=True)
            archive_target = archive_root / f"可提交终稿_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            submission_artifacts.replace(archive_target)
        shutil.copytree(source_artifacts, submission_artifacts, dirs_exist_ok=True)
        mark_hidden(submission_artifacts)
    if source.parent == destination_dir and source.name == SUBMISSION_FILENAME and source.exists():
        history_dir.mkdir(parents=True, exist_ok=True)
        legacy_target = history_dir / f"{source.stem}_旧命名{source.suffix}"
        if legacy_target.exists():
            legacy_target = history_dir / f"{source.stem}_旧命名_{datetime.now():%Y%m%d_%H%M%S}{source.suffix}"
        try:
            source.replace(legacy_target)
            archived.append(str(legacy_target))
        except PermissionError:
            skipped_locked.append(str(source))
    if source.parent == destination_dir:
        mark_hidden(source)
    mark_hidden(history_dir)
    return target, {
        "published": True,
        "submission_path": str(target),
        "submission_artifacts_path": str(submission_artifacts),
        "archived_paths": archived,
        "skipped_locked_paths": skipped_locked,
    }


def sync_published_thesis_evidence(source: str | Path, target: str | Path) -> dict[str, str]:
    """将构建结束后的验收报告绑定到已发布且字节一致的论文。"""
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target:
        return {}
    if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest():
        raise RuntimeError("交付 Word 与已验收候选稿不一致，禁止绑定验收报告。")
    source_dir = artifact_directory_for_output(source)
    target_dir = artifact_directory_for_output(target)
    updates = {
        "docx_verification.json": lambda report: report.update(thesis_path=str(target)),
        "quality_gate_report.json": lambda report: report.update(output_path=str(target)),
        "delivery_gate_report.json": lambda report: report.update(source_docx=str(target)),
        "run_summary.json": lambda report: report.setdefault("output", {}).update(thesis_path=str(target)),
    }
    paths: dict[str, str] = {}
    for name, bind in updates.items():
        report = json.loads((source_dir / name).read_text(encoding="utf-8"))
        bind(report)
        destination = target_dir / name
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        paths[name] = str(destination)
    return paths


def publish_official_proposal(
    output_path: str | Path,
    *,
    delivery_dir: str | Path | None = None,
    delivery_gate_report: Dict[str, object] | None = None,
    student_id: str = "",
    student_name: str = "",
    major: str = "",
    thesis_title: str = "",
) -> tuple[Path, Dict[str, object]]:
    """发布按学生和完整题目命名的正式开题报告，并归档旧稿。"""
    source = Path(output_path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"开题报告不存在：{source}")
    if not all(str(value or "").strip() for value in (student_id, student_name, major, thesis_title)):
        raise RuntimeError("正式开题发布缺少身份字段，禁止使用通用文件名。")
    source_artifacts = artifact_directory_for_output(source)
    gate = dict(delivery_gate_report or {})
    gate_path = source_artifacts / "delivery_gate_report.json"
    if not gate and gate_path.exists():
        try:
            gate = dict(json.loads(gate_path.read_text(encoding="utf-8")) or {})
        except (OSError, ValueError):
            gate = {}
    if gate.get("delivery_status") != "formal_eligible":
        raise RuntimeError("开题报告未通过身份、任务合同、结构和 WPS 双渲染门禁，禁止发布正式版。")
    from .publication_evidence import require_publication_evidence
    require_publication_evidence(source, source_artifacts, proposal=True)
    destination_dir = Path(delivery_dir).expanduser().resolve() if delivery_dir else source.parent
    destination_dir.mkdir(parents=True, exist_ok=True)
    target_filename = (
        build_delivery_filename(
            student_id=student_id,
            student_name=student_name,
            major=major,
            thesis_title=thesis_title,
            document_label="开题报告",
        )
        if all(str(value or "").strip() for value in (student_id, student_name, major, thesis_title))
        else OFFICIAL_PROPOSAL_FILENAME
    )
    target = destination_dir / target_filename
    if source == target:
        return target, {"published": False, "reason": "already_official_filename"}
    history_dir = source.parent / HISTORY_DIRECTORY_NAME
    history_dir.mkdir(parents=True, exist_ok=True)
    archived: list[str] = []
    for candidate in source.parent.glob("*.docx"):
        if candidate in {source, target} or candidate.name.startswith("~$") or "开题报告" not in candidate.name:
            continue
        destination = history_dir / candidate.name
        if destination.exists():
            destination = history_dir / f"{candidate.stem}_{datetime.now():%Y%m%d_%H%M%S}{candidate.suffix}"
        candidate.replace(destination)
        archived.append(str(destination))
    if target.exists():
        try:
            target.replace(history_dir / f"{target.stem}_上一版_{datetime.now():%Y%m%d_%H%M%S}{target.suffix}")
        except PermissionError:
            staged_target = destination_dir / f"{target.stem}_WPS分页修正版{target.suffix}"
            try:
                shutil.copy2(source, staged_target)
            except PermissionError:
                staged_target = destination_dir / f"开题报告正式版_WPS分页修正版_{datetime.now():%Y%m%d_%H%M%S}.docx"
                shutil.copy2(source, staged_target)
            mark_hidden(history_dir)
            return staged_target, {
                "published": False,
                "reason": "official_proposal_file_locked",
                "staged_path": str(staged_target),
                "official_path": str(target),
                "archived_paths": archived,
            }
    shutil.copy2(source, target)
    delivery_artifacts = destination_dir / ARTIFACTS_DIRECTORY_NAME / "proposal"
    delivery_artifacts.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_artifacts, delivery_artifacts, dirs_exist_ok=True)
    if source.exists() and source != target:
        source_archive = history_dir / source.name
        if source_archive.exists():
            source_archive = history_dir / f"{source.stem}_{datetime.now():%Y%m%d_%H%M%S}{source.suffix}"
        try:
            source.replace(source_archive)
            archived.append(str(source_archive))
        except PermissionError:
            archived.append(f"未归档（文件占用）：{source}")
    mark_hidden(destination_dir / ARTIFACTS_DIRECTORY_NAME)
    mark_hidden(delivery_artifacts)
    mark_hidden(history_dir)
    return target, {"published": True, "archived_paths": archived, "artifacts_path": str(delivery_artifacts)}
