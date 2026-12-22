"""计算机科学与技术“系统设计与实现”论文的真实项目证据门禁。

本模块不分析或复制学生源代码。它只核验构建任务显式登记的本地证据
路径、章节覆盖和测试记录是否齐全，避免凭空生成界面、数据库和测试结果。
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Iterable, Mapping


COMPUTER_SCIENCE_PROFILE = "guokai_guangxi_computer_science_undergrad"

SOURCE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go", ".c", ".cc",
    ".cpp", ".cs", ".php", ".rb", ".vue", ".html", ".css", ".scss", ".sql",
}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
IGNORED_SOURCE_DIRECTORIES = {".git", "node_modules", "dist", "build", ".next", "__pycache__"}


class ComputerScienceProjectEvidenceError(RuntimeError):
    """计算机专业终稿缺少真实项目证据时抛出。"""


def is_computer_science_profile(profile: object) -> bool:
    return str(getattr(profile, "name", "") or "").strip() == COMPUTER_SCIENCE_PROFILE


def _as_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _resolve_existing_path(raw_path: Any, *, label: str) -> Path:
    raw = str(raw_path or "").strip()
    if not raw:
        raise ComputerScienceProjectEvidenceError(f"{label}缺少本地路径")
    candidate = Path(raw).expanduser()
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ComputerScienceProjectEvidenceError(f"{label}不存在或无法访问：{candidate}") from exc
    return resolved


def _count_source_files(path: Path) -> int:
    if path.is_file():
        return int(path.suffix.lower() in SOURCE_SUFFIXES)
    count = 0
    for child in path.rglob("*"):
        if any(part.lower() in IGNORED_SOURCE_DIRECTORIES for part in child.parts):
            continue
        if child.is_file() and child.suffix.lower() in SOURCE_SUFFIXES:
            count += 1
    return count


def _normalize_heading(value: Any) -> str:
    return re.sub(r"[\s:：()（）【】\[\]、，,.;；-]+", "", str(value or "").strip().lower())


def _matches_group(headings: Iterable[str], aliases: Iterable[str]) -> bool:
    alias_keys = {_normalize_heading(item) for item in aliases if _normalize_heading(item)}
    for heading in headings:
        heading_key = _normalize_heading(heading)
        if any(alias_key in heading_key for alias_key in alias_keys):
            return True
    return False


def _extract_evidence_path(item: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _looks_like_image(path: Path) -> bool:
    try:
        header = path.read_bytes()[:16]
    except OSError:
        return False
    return bool(
        header.startswith(b"\x89PNG\r\n\x1a\n")
        or header.startswith(b"\xff\xd8\xff")
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
        or header.startswith(b"BM")
    )


def _validate_screenshot_records(records: list[Any], *, minimum: int, label: str) -> list[Path]:
    if len(records) < minimum:
        raise ComputerScienceProjectEvidenceError(f"{label}不足，至少需要 {minimum} 项")
    paths: list[Path] = []
    for index, raw in enumerate(records, start=1):
        item = _as_mapping(raw)
        module = str(item.get("module") or item.get("module_name") or "").strip()
        path = _resolve_existing_path(
            _extract_evidence_path(item, "path", "screenshot_path", "artifact_path"),
            label=f"{label}第{index}项",
        )
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ComputerScienceProjectEvidenceError(f"{label}第{index}项必须是运行截图图片，而不是 {path.suffix or '无扩展名'} 文件")
        if not _looks_like_image(path):
            raise ComputerScienceProjectEvidenceError(f"{label}第{index}项不是可识别的图片文件，不能用空文件伪造运行截图")
        if not module:
            raise ComputerScienceProjectEvidenceError(f"{label}第{index}项缺少对应功能模块名称")
        paths.append(path)
    return paths


def _validate_test_cases(records: list[Any], *, minimum: int) -> set[str]:
    if len(records) < minimum:
        raise ComputerScienceProjectEvidenceError(f"测试用例不足，至少需要 {minimum} 条真实测试记录")
    case_ids: set[str] = set()
    required = {
        "module": ("module", "module_name", "测试模块"),
        "environment": ("environment", "test_environment", "测试环境"),
        "steps": ("steps", "test_steps", "测试步骤"),
        "expected": ("expected", "expected_result", "预期结果"),
        "actual": ("actual", "actual_result", "实际结果"),
        "conclusion": ("conclusion", "result", "结论"),
    }
    for index, raw in enumerate(records, start=1):
        item = _as_mapping(raw)
        case_id = str(item.get("id") or item.get("case_id") or item.get("测试编号") or "").strip()
        if not case_id or case_id in case_ids:
            raise ComputerScienceProjectEvidenceError(f"测试用例第{index}项缺少唯一编号")
        case_ids.add(case_id)
        missing = [
            label for label, keys in required.items()
            if not any(str(item.get(key) or "").strip() for key in keys)
        ]
        if missing:
            raise ComputerScienceProjectEvidenceError(
                f"测试用例{case_id}缺少字段：{'、'.join(missing)}；不能虚构“测试通过”结论"
            )
    return case_ids


def _validate_core_modules(
    records: list[Any],
    *,
    minimum: int,
    test_case_ids: set[str],
    runtime_screenshot_paths: set[Path],
) -> list[str]:
    if len(records) < minimum:
        raise ComputerScienceProjectEvidenceError(f"核心功能证据不足，至少需要 {minimum} 个模块")
    module_names: list[str] = []
    for index, raw in enumerate(records, start=1):
        item = _as_mapping(raw)
        name = str(item.get("name") or item.get("module") or item.get("module_name") or "").strip()
        behavior = str(item.get("behavior") or item.get("business_rule") or item.get("功能说明") or "").strip()
        implementation = _extract_evidence_path(item, "implementation_path", "source_path", "code_path")
        screenshot = _extract_evidence_path(item, "runtime_screenshot", "screenshot_path", "runtime_path")
        linked_cases = _as_list(item.get("test_case_ids") or item.get("tests"))
        if not name or not behavior:
            raise ComputerScienceProjectEvidenceError(f"核心模块第{index}项必须说明模块名称和功能/业务规则")
        implementation_path = _resolve_existing_path(implementation, label=f"核心模块{name}的实现证据")
        if _count_source_files(implementation_path) < 1:
            raise ComputerScienceProjectEvidenceError(f"核心模块{name}的实现证据不是可识别的源代码文件或目录")
        screenshot_path = _resolve_existing_path(screenshot, label=f"核心模块{name}的运行截图")
        if screenshot_path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ComputerScienceProjectEvidenceError(f"核心模块{name}的运行证据必须是截图图片")
        if not _looks_like_image(screenshot_path):
            raise ComputerScienceProjectEvidenceError(f"核心模块{name}的运行证据不是可识别的图片文件")
        if screenshot_path not in runtime_screenshot_paths:
            raise ComputerScienceProjectEvidenceError(f"核心模块{name}的运行截图未登记到 runtime_screenshots，无法形成可追溯证据链")
        normalized_cases = {str(value or "").strip() for value in linked_cases if str(value or "").strip()}
        if not normalized_cases or not normalized_cases.issubset(test_case_ids):
            raise ComputerScienceProjectEvidenceError(f"核心模块{name}必须关联已登记的真实测试用例编号")
        module_names.append(name)
    if len(set(module_names)) != len(module_names):
        raise ComputerScienceProjectEvidenceError("核心功能模块名称重复，不能用同一功能重复充数")
    return module_names


def _validate_data_model(
    data_model: Mapping[str, Any],
    *,
    headings: list[str],
    heading_aliases: Iterable[str],
) -> dict[str, Any]:
    applicable = data_model.get("applicable")
    if not isinstance(applicable, bool):
        raise ComputerScienceProjectEvidenceError("必须声明数据模型/数据库设计是否适用，不能省略该项")
    if not applicable:
        reason = str(data_model.get("reason") or "").strip()
        if len(reason) < 8:
            raise ComputerScienceProjectEvidenceError("不使用数据库时必须说明真实项目不适用的原因")
        return {"applicable": False, "reason": reason}
    path = _resolve_existing_path(
        _extract_evidence_path(data_model, "path", "model_path", "schema_path", "artifact_path"),
        label="数据模型/数据库结构证据",
    )
    if not _matches_group(headings, heading_aliases):
        raise ComputerScienceProjectEvidenceError("数据模型适用时，论文目录必须包含数据库设计或数据模型设计章节")
    return {"applicable": True, "artifact_path": str(path)}


def _validate_design_image(raw: Any, *, label: str) -> dict[str, str]:
    item = _as_mapping(raw)
    path = _resolve_existing_path(
        _extract_evidence_path(item, "path", "image_path", "artifact_path"),
        label=label,
    )
    title = str(item.get("title") or item.get("caption") or "").strip()
    if path.suffix.lower() not in IMAGE_SUFFIXES or not _looks_like_image(path):
        raise ComputerScienceProjectEvidenceError(f"{label}必须是当前真实项目导出的可识别图片")
    if len(title) < 4:
        raise ComputerScienceProjectEvidenceError(f"{label}缺少可用于 Word 图题的具体标题")
    return {"path": str(path), "title": title}


def _validate_design_artifacts(
    payload: Mapping[str, Any],
    *,
    data_model: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> dict[str, Any]:
    artifacts = _as_mapping(payload.get("design_artifacts"))
    result: dict[str, Any] = {}
    if bool(policy.get("require_system_function_diagram", False)):
        result["system_function_diagram"] = _validate_design_image(
            artifacts.get("system_function_diagram"),
            label="系统功能结构图",
        )
    architecture = artifacts.get("architecture_diagram")
    if architecture:
        result["architecture_diagram"] = _validate_design_image(architecture, label="系统架构图")

    database_tables = _as_list(artifacts.get("database_tables"))
    if bool(data_model.get("applicable", False)):
        if bool(policy.get("require_er_diagram_when_database_applicable", False)):
            result["er_diagram"] = _validate_design_image(
                artifacts.get("er_diagram"),
                label="系统 E-R 图",
            )
        minimum_tables = int(policy.get("min_database_design_tables", 0) or 0)
        if len(database_tables) < minimum_tables:
            raise ComputerScienceProjectEvidenceError(
                f"数据库适用时至少需要 {minimum_tables} 张可写入 Word 的真实数据库设计表"
            )
    normalized_tables: list[dict[str, Any]] = []
    for index, raw in enumerate(database_tables, start=1):
        item = _as_mapping(raw)
        title = str(item.get("title") or "").strip()
        headers = [str(value or "").strip() for value in _as_list(item.get("headers"))]
        rows = [
            [str(value or "").strip() for value in _as_list(row)]
            for row in _as_list(item.get("rows"))
        ]
        source_path = _resolve_existing_path(
            _extract_evidence_path(item, "source_path", "schema_path", "artifact_path"),
            label=f"数据库设计表第{index}项的来源证据",
        )
        if len(title) < 4 or len(headers) < 2 or not rows or any(len(row) != len(headers) for row in rows):
            raise ComputerScienceProjectEvidenceError(
                f"数据库设计表第{index}项必须包含具体表题、至少两列且列数一致的真实字段数据"
            )
        normalized_tables.append({
            "title": title,
            "headers": headers,
            "rows": rows,
            "source_path": str(source_path),
        })
    result["database_tables"] = normalized_tables
    return result


def _validate_visible_security_text(body_text: str) -> None:
    risky_patterns = (
        r"(?i)\b(?:password|passwd|pwd|token|secret|api[_-]?key)\b\s*[:=]\s*['\"][^'\"]{3,}['\"]",
        r"(?i)bearer\s+[a-z0-9._-]{12,}",
        r"(?i)-----begin(?:\s+[a-z]+)*\s+private\s+key-----",
    )
    for pattern in risky_patterns:
        if re.search(pattern, str(body_text or "")):
            raise ComputerScienceProjectEvidenceError("论文正文或代码片段疑似展示明文口令、令牌或密钥，必须删除并改为脱敏说明")


def validate_computer_science_project_evidence(
    *,
    evidence: Any,
    headings: Iterable[str],
    body_text: str,
    thesis_title: str,
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """校验计算机专业终稿的项目真实性、工程闭环和信息安全边界。"""
    config = dict(policy or {})
    payload = _as_mapping(evidence)
    if not payload:
        raise ComputerScienceProjectEvidenceError(
            "计算机专业“系统设计与实现”终稿缺少 software_project_evidence；必须先登记真实源代码、运行截图、核心模块和测试记录"
        )

    project_name = str(payload.get("project_name") or "").strip()
    project_type = str(payload.get("project_type") or "").strip()
    if len(project_name) < 4 or not project_type:
        raise ComputerScienceProjectEvidenceError("software_project_evidence 必须包含真实 project_name 和 project_type")
    visible_text = "\n".join([str(thesis_title or ""), str(body_text or "")])
    if project_name not in visible_text:
        raise ComputerScienceProjectEvidenceError("论文题目或正文必须明确写出真实项目名称，不能只写泛化“某系统”")

    heading_list = [str(item or "").strip() for item in headings if str(item or "").strip()]
    section_groups = _as_mapping(config.get("required_section_groups"))
    missing_groups = [
        name for name, aliases in section_groups.items()
        if isinstance(aliases, list) and not _matches_group(heading_list, aliases)
    ]
    if missing_groups:
        raise ComputerScienceProjectEvidenceError(
            "计算机专业论文目录缺少工程闭环章节：" + "、".join(missing_groups)
        )

    source_entries = _as_list(payload.get("source_code"))
    if not source_entries:
        raise ComputerScienceProjectEvidenceError("缺少真实源代码证据；不得凭空编写系统实现章节")
    source_file_count = 0
    source_paths: list[str] = []
    for index, raw in enumerate(source_entries, start=1):
        item = _as_mapping(raw)
        path = _resolve_existing_path(_extract_evidence_path(item, "path", "source_path", "repository_path"), label=f"源代码证据第{index}项")
        count = _count_source_files(path)
        if count < 1:
            raise ComputerScienceProjectEvidenceError(f"源代码证据第{index}项未发现可识别的源代码文件")
        source_file_count += count
        source_paths.append(str(path))
    min_source_files = int(config.get("min_source_files", 2) or 2)
    if source_file_count < min_source_files:
        raise ComputerScienceProjectEvidenceError(f"真实源代码文件不足，至少需要 {min_source_files} 个，当前仅识别到 {source_file_count} 个")

    min_screenshots = int(config.get("min_runtime_screenshots", 3) or 3)
    screenshot_paths = _validate_screenshot_records(
        _as_list(payload.get("runtime_screenshots")), minimum=min_screenshots, label="运行截图"
    )
    data_model = _validate_data_model(
        _as_mapping(payload.get("data_model")),
        headings=heading_list,
        heading_aliases=_as_list(config.get("database_heading_aliases")) or ["数据库设计", "数据模型设计", "数据设计"],
    )
    design_artifacts = _validate_design_artifacts(
        payload,
        data_model=data_model,
        policy=config,
    )
    test_case_ids = _validate_test_cases(
        _as_list(payload.get("test_cases")), minimum=int(config.get("min_test_cases", 3) or 3)
    )
    module_names = _validate_core_modules(
        _as_list(payload.get("core_modules")),
        minimum=int(config.get("min_core_modules", 3) or 3),
        test_case_ids=test_case_ids,
        runtime_screenshot_paths=set(screenshot_paths),
    )
    security = _as_mapping(payload.get("security"))
    if security.get("no_plaintext_credentials") is not True or security.get("personal_data_desensitized") is not True:
        raise ComputerScienceProjectEvidenceError(
            "软件项目证据必须声明 no_plaintext_credentials=true 和 personal_data_desensitized=true"
        )
    _validate_visible_security_text(body_text)

    return {
        "passed": True,
        "project_name": project_name,
        "project_type": project_type,
        "source_file_count": source_file_count,
        "source_path_count": len(source_paths),
        "runtime_screenshot_count": len(screenshot_paths),
        "core_module_count": len(module_names),
        "test_case_count": len(test_case_ids),
        "data_model": data_model,
        "design_artifacts": design_artifacts,
        "security_declaration_verified": True,
        "note": "仅核验本地项目证据和工程闭环；不复制源代码、截图或学生数据到论文治理包。",
    }
