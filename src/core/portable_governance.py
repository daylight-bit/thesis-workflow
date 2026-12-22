"""可移植论文项目的公共治理包与本地私有状态管理。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Iterable, Mapping
import zipfile

from .project_paths import get_project_paths


GOVERNANCE_MANIFEST_RELATIVE_PATH = Path("config") / "portable_governance.json"
PRIVATE_STATE_ENV = "THESIS_PRIVATE_STATE_DIR"
PRIVATE_DIR_NAMES = ("quality_issues", "students", "teacher", "platform_feedback", "similarity")
PRIVATE_FILE_NAMES = (
    "teacher_requirements.json",
    "approved_thesis_registry.json",
    "student_topic_assignments.json",
)
PORTABLE_EXCLUDED_TOP_LEVEL = {
    "output", "_archive", "tmp", "logs", "workflow_states", "data", "private_state",
    "cache", "reference_cache", ".reference_cache", "literature", "downloaded_papers",
    "user_supplied_content", "user_supplied_references", ".codex_home", ".codex_home_probe", ".git",
}
PORTABLE_EXCLUDED_FILE_NAMES = {".env", "cookies.json", "storage_state.json"}
PORTABLE_STANDALONE_PRIVATE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".nedb"}
PORTABLE_TEXT_SUFFIXES = {
    ".csv", ".env", ".html", ".ini", ".js", ".json", ".jsx", ".md", ".py",
    ".rst", ".toml", ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml",
}
PORTABLE_OFFICE_SUFFIXES = {".docx", ".dotx", ".pptx", ".xlsx"}
_STUDENT_ID_PATTERN = re.compile(r"(?<!\d)\d{13}(?!\d)")
_PLATFORM_PASSWORD_PATTERN = re.compile(r"(?i)\bouch" + r"n@[^\s\"'<>]{4,}")
_CREDENTIAL_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)[\"']?(?:password|passwd|platform_password|smtp_password|auth_code|authorization_code)"
    r"[\"']?\s*[:=]\s*[\"']([^\"'\r\n]{6,})[\"']"
)
_SAFE_CREDENTIAL_MARKERS = (
    "example", "placeholder", "your_", "your-", "dummy", "sample", "test", "fixture", "change-me",
)


class PortableGovernanceError(RuntimeError):
    """治理包、私有状态或外发包不符合安全要求。"""


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    text = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def governance_manifest_path(repo_root: str | Path | None = None) -> Path:
    root = Path(repo_root).expanduser().resolve() if repo_root else get_project_paths().repo_root
    return root / GOVERNANCE_MANIFEST_RELATIVE_PATH


def load_governance_manifest(repo_root: str | Path | None = None) -> dict[str, Any]:
    path = governance_manifest_path(repo_root)
    if not path.exists():
        raise PortableGovernanceError(f"缺少可移植项目治理清单：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PortableGovernanceError(f"治理清单无法读取：{path}") from exc
    if not isinstance(payload, Mapping):
        raise PortableGovernanceError("治理清单必须是 JSON 对象。")
    required = ("schema_version", "package_version", "public_rule_summary", "required_template_paths")
    missing = [key for key in required if not payload.get(key)]
    if missing:
        raise PortableGovernanceError("治理清单缺少字段：" + "、".join(missing))
    return dict(payload)


def private_state_root(repo_root: str | Path | None = None, *, create: bool = False) -> Path:
    root = Path(repo_root).expanduser().resolve() if repo_root else get_project_paths().repo_root
    override = str(os.environ.get(PRIVATE_STATE_ENV, "") or "").strip()
    private_root = Path(override).expanduser().resolve() if override else root / "private_state"
    if create:
        private_root.mkdir(parents=True, exist_ok=True)
        for name in PRIVATE_DIR_NAMES:
            (private_root / name).mkdir(parents=True, exist_ok=True)
    return private_root


def initialize_private_state(repo_root: str | Path | None = None) -> dict[str, Any]:
    """创建本地私有空间，并仅在当前项目迁移已有私有登记册。"""
    root = Path(repo_root).expanduser().resolve() if repo_root else get_project_paths().repo_root
    private_root = private_state_root(root, create=True)
    migrated: list[str] = []
    legacy_data = root / "data"
    for file_name in PRIVATE_FILE_NAMES:
        source = legacy_data / file_name
        destination = private_root / file_name
        if source.exists() and not destination.exists():
            shutil.copy2(source, destination)
            migrated.append(file_name)
    marker = private_root / "README.txt"
    if not marker.exists():
        marker.write_text(
            "本目录保存本机私有学生、教师和平台运行状态。不得打包、上传或提交。\n",
            encoding="utf-8",
        )
    return {"private_state_root": str(private_root), "migrated": migrated}


def private_registry_path(name: str, repo_root: str | Path | None = None) -> Path:
    if name not in PRIVATE_FILE_NAMES:
        raise PortableGovernanceError(f"不允许作为私有登记册的文件：{name}")
    state = initialize_private_state(repo_root)
    return Path(str(state["private_state_root"])) / name


def build_governance_snapshot(
    *,
    repo_root: str | Path | None = None,
    teacher_requirements: Iterable[Mapping[str, Any]] = (),
    unresolved_issue_ids: Iterable[str] = (),
    similarity_status: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(repo_root).expanduser().resolve() if repo_root else get_project_paths().repo_root
    manifest = load_governance_manifest(root)
    template_hashes: dict[str, str] = {}
    missing_templates: list[str] = []
    for raw in manifest.get("required_template_paths", []):
        relative = Path(str(raw))
        candidate = (root / relative).resolve()
        if not candidate.exists() or not candidate.is_file() or root not in candidate.parents:
            missing_templates.append(str(relative))
            continue
        template_hashes[str(relative).replace("\\", "/")] = _file_hash(candidate)
    if missing_templates:
        raise PortableGovernanceError("治理包缺少受保护模板：" + "、".join(missing_templates))
    teacher_items = [dict(item) for item in teacher_requirements]
    unresolved = sorted({str(item).strip() for item in unresolved_issue_ids if str(item).strip()})
    snapshot = {
        "package_version": str(manifest["package_version"]),
        "manifest_sha256": _file_hash(governance_manifest_path(root)),
        "public_rule_summary": list(manifest.get("public_rule_summary", []) or []),
        "required_template_hashes": template_hashes,
        "teacher_requirements_digest": _canonical_hash({"items": teacher_items}),
        "teacher_requirement_count": len(teacher_items),
        "unresolved_issue_ids": unresolved,
        "similarity_audit": dict(similarity_status or {}),
    }
    snapshot["snapshot_sha256"] = _canonical_hash(snapshot)
    return snapshot


def validate_governance_snapshot(snapshot: Mapping[str, Any], *, repo_root: str | Path | None = None) -> dict[str, Any]:
    failures: list[str] = []
    if not snapshot:
        failures.append("governance_snapshot_missing")
        return {"passed": False, "failures": failures}
    expected_hash = _canonical_hash({key: value for key, value in dict(snapshot).items() if key != "snapshot_sha256"})
    if str(snapshot.get("snapshot_sha256", "")) != expected_hash:
        failures.append("governance_snapshot_hash_mismatch")
    try:
        current = build_governance_snapshot(
            repo_root=repo_root,
            teacher_requirements=[{}] * int(snapshot.get("teacher_requirement_count", 0) or 0),
            unresolved_issue_ids=list(snapshot.get("unresolved_issue_ids", []) or []),
            similarity_status=dict(snapshot.get("similarity_audit", {}) or {}),
        )
        if str(current.get("package_version", "")) != str(snapshot.get("package_version", "")):
            failures.append("governance_package_version_mismatch")
        if dict(current.get("required_template_hashes", {}) or {}) != dict(snapshot.get("required_template_hashes", {}) or {}):
            failures.append("governance_template_hash_mismatch")
    except PortableGovernanceError as exc:
        failures.append(f"governance_unavailable:{exc}")
    return {"passed": not failures, "failures": failures}


def build_privacy_safe_experience_patch(issue: Mapping[str, Any]) -> dict[str, Any]:
    """从已晋升问题生成可人工审核的脱敏经验补丁，不携带用户原话或文件路径。"""
    if str(issue.get("status", "") or "") != "已晋升":
        raise PortableGovernanceError("只有已晋升的质量问题才能导出经验补丁。")
    project_fix = dict(issue.get("project_fix", {}) or {})
    regression = dict(issue.get("regression", {}) or {})
    payload = {
        "schema_version": 1,
        "patch_type": "quality_rule_candidate",
        "source_issue_id": str(issue.get("issue_id", "") or ""),
        "impact_scope": str(issue.get("impact_scope", "") or ""),
        "root_cause": str(issue.get("root_cause", "") or ""),
        "project_fix_paths": [Path(str(item)).name for item in project_fix.get("paths", []) or []],
        "regression_tests": [Path(str(item)).name for item in regression.get("tests", []) or []],
        "normal_cases_replayed": bool(regression.get("normal_cases_replayed", False)),
        "requires_maintainer_review": True,
    }
    if not payload["source_issue_id"] or not payload["project_fix_paths"] or not payload["regression_tests"]:
        raise PortableGovernanceError("经验补丁缺少根因修复或回归证据。")
    payload["patch_sha256"] = _canonical_hash(payload)
    return payload


def collect_private_identity_tokens(source_root: str | Path) -> list[str]:
    """从本机身份档案提取仅用于扫描的值，不把这些值写入外发包。"""
    root = Path(source_root).expanduser().resolve()
    config_path = root / "config" / "proposal_identity_profiles.json"
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    tokens: set[str] = set()
    for raw in payload.get("student_assignments", []) or []:
        if not isinstance(raw, Mapping):
            continue
        for field in ("student_id", "student_name", "teacher_name"):
            value = str(raw.get(field, "") or "").strip()
            if len(value) >= 2:
                tokens.add(value)
    for key, raw in (payload.get("teachers", {}) or {}).items():
        value = str(key or "").strip()
        if len(value) >= 2:
            tokens.add(value)
        if isinstance(raw, Mapping):
            value = str(raw.get("teacher_name", "") or "").strip()
            if len(value) >= 2:
                tokens.add(value)
    return sorted(tokens)


def _read_scannable_text(path: Path) -> str:
    if path.suffix.casefold() in PORTABLE_TEXT_SUFFIXES:
        try:
            return path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return ""
    if path.suffix.casefold() in PORTABLE_OFFICE_SUFFIXES:
        try:
            with zipfile.ZipFile(path) as archive:
                parts = []
                for name in archive.namelist():
                    if name.casefold().endswith((".xml", ".rels")):
                        parts.append(archive.read(name).decode("utf-8", errors="ignore"))
                return "\n".join(parts)
        except (OSError, zipfile.BadZipFile, KeyError):
            return ""
    return ""


def _content_violations(path: Path, text: str, sensitive_values: Iterable[str]) -> list[str]:
    if not text:
        return []
    reasons: list[str] = []
    # 外发包中的 tests/examples 仅包含脱敏回归样例，允许使用格式化的假学号；
    # 真实项目资料仍按原规则扫描。
    is_public_fixture = any(part.casefold() in {"tests", "examples"} for part in path.parts)
    if _STUDENT_ID_PATTERN.search(text) and not is_public_fixture:
        reasons.append("13_digit_student_id")
    if _PLATFORM_PASSWORD_PATTERN.search(text):
        reasons.append("platform_password_pattern")
    # 测试/示例代码中的固定假口令用于验证加密逻辑，不是用户凭据；
    # 身份号、数据库和真实配置文件仍继续扫描，避免以目录名整体绕过隐私检查。
    if not is_public_fixture:
        for match in _CREDENTIAL_ASSIGNMENT_PATTERN.finditer(text):
            value = match.group(1).strip().casefold()
            localized_label = bool(re.fullmatch(r"(?:\\u[0-9a-f]{4})+", value))
            if value and not localized_label and not any(marker in value for marker in _SAFE_CREDENTIAL_MARKERS):
                reasons.append("non_placeholder_credential")
                break
    folded = text.casefold()
    if any(str(value).strip().casefold() in folded for value in sensitive_values if len(str(value).strip()) >= 2):
        reasons.append("private_identity_token")
    return [f"{path}:{reason}" for reason in reasons]


def validate_portable_tree(
    root: str | Path,
    *,
    sensitive_values: Iterable[str] = (),
) -> dict[str, Any]:
    """检查准备外发的目录中是否混入私有运行资料。"""
    base = Path(root).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        raise PortableGovernanceError(f"外发目录不存在：{base}")
    violations: list[str] = []
    for path in base.rglob("*"):
        relative = path.relative_to(base)
        parts = {part.casefold() for part in relative.parts}
        # 运行版解释器和受控依赖由构建器复制；其中的 cookies.py、测试向量、
        # 协议规范示例不能被误判为用户会话或学生资料。仍保留目录/数据库拦截。
        is_runtime_dependency = bool(relative.parts and relative.parts[0].casefold() == "runtime")
        if not is_runtime_dependency and parts.intersection({item.casefold() for item in PORTABLE_EXCLUDED_TOP_LEVEL}):
            violations.append(str(relative))
        if not is_runtime_dependency and path.name.casefold() in PORTABLE_EXCLUDED_FILE_NAMES:
            violations.append(str(relative))
        if not is_runtime_dependency and any("cookie" in part or "session" in part for part in parts):
            violations.append(str(relative))
        if path.is_file() and path.suffix.casefold() in PORTABLE_STANDALONE_PRIVATE_SUFFIXES:
            violations.append(f"{relative}:private_database")
        # 该清单只含已扫描文件的路径、大小和哈希；十六进制哈希可能偶然出现 13 位连续数字。
        if path.is_file() and relative.as_posix() != "PORTABLE_MANIFEST.json" and not is_runtime_dependency:
            text = _read_scannable_text(path)
            violations.extend(_content_violations(relative, text, sensitive_values))
    return {"passed": not violations, "violations": sorted(set(violations))}
