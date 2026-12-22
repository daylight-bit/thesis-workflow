"""外发治理包正式支持专业的机器可验目录。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

import yaml


CATALOG_RELATIVE_PATH = Path("config") / "supported_majors.json"
DEFAULT_CORE_FILES = (
    "profile.yaml",
    "constraints.yaml",
    "mapping.yaml",
    "official_template_manifest.json",
)


class SupportedMajorError(RuntimeError):
    """正式支持专业清单或对应规则包不完整。"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalize_major_name(value: str) -> str:
    """统一专业名称中的空白与中英文括号，供严格别名路由使用。"""
    return "".join(str(value or "").strip().translate(str.maketrans({"（": "(", "）": ")"})).split()).casefold()


def load_supported_major_catalog(repo_root: str | Path) -> dict[str, Any]:
    root = Path(repo_root).expanduser().resolve()
    path = root / CATALOG_RELATIVE_PATH
    if not path.exists():
        raise SupportedMajorError(f"缺少正式支持专业清单：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SupportedMajorError(f"正式支持专业清单无法读取：{path}") from exc
    if not isinstance(payload, Mapping) or not isinstance(payload.get("majors"), list):
        raise SupportedMajorError("正式支持专业清单必须包含 majors 数组。")
    return dict(payload)


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, yaml.YAMLError) as exc:
        raise SupportedMajorError(f"规则文件无法读取：{path}") from exc
    return dict(payload) if isinstance(payload, Mapping) else {}


def _manifest_items(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw_items = payload.get("templates", payload.get("official_materials", []))
    return [dict(item) for item in raw_items if isinstance(item, Mapping)] if isinstance(raw_items, list) else []


def _resolve_manifest_file(pack_root: Path, item: Mapping[str, Any]) -> Path | None:
    raw = str(item.get("path", item.get("file", "")) or "").strip()
    if not raw:
        return None
    return (pack_root / raw).resolve()


def resolve_supported_major(major_name: str, *, repo_root: str | Path, purpose: str = "formal_build") -> dict[str, Any]:
    """把聊天中的专业名称或别名确定性路由到唯一正式规则包。"""
    target = normalize_major_name(major_name)
    if not target:
        raise SupportedMajorError("未提供专业名称。")
    catalog = load_supported_major_catalog(repo_root)
    matches: list[dict[str, Any]] = []
    for raw in catalog.get("majors", []):
        if not isinstance(raw, Mapping):
            continue
        item = dict(raw)
        names = [item.get("display_name", ""), *(item.get("aliases", []) or [])]
        if target in {normalize_major_name(str(name)) for name in names if str(name).strip()}:
            matches.append(item)
    if not matches:
        raise SupportedMajorError(f"专业未列入正式支持清单：{major_name}")
    if len(matches) != 1:
        raise SupportedMajorError(f"专业别名路由不唯一：{major_name}")
    item = matches[0]
    if purpose not in {"analysis", "content", "formal_build"}:
        raise SupportedMajorError(f"未知专业路由用途：{purpose}")
    if purpose == "formal_build" and not bool(item.get("formal_build_enabled")):
        reason = str(item.get("formal_build_block_reason", "专业当前未放行正式构建") or "专业当前未放行正式构建")
        raise SupportedMajorError(f"{reason}")
    if purpose in {"analysis", "content"} and not bool(item.get("content_support_enabled", True)):
        raise SupportedMajorError(f"专业当前未开放内容支持：{major_name}")
    return item


def validate_supported_major_catalog(repo_root: str | Path) -> dict[str, Any]:
    """核对专业清单、核心规则文件、官方模板哈希与别名路由。"""
    root = Path(repo_root).expanduser().resolve()
    failures: list[str] = []
    majors_report: list[dict[str, Any]] = []
    try:
        catalog = load_supported_major_catalog(root)
    except SupportedMajorError as exc:
        return {"passed": False, "failures": [str(exc)], "supported_majors": []}

    school_scope = str(catalog.get("school_scope_name", "") or "").strip()
    degree_level = str(catalog.get("degree_level", "") or "").strip()
    core_files = tuple(str(item).strip() for item in catalog.get("required_core_files", DEFAULT_CORE_FILES) if str(item).strip())
    seen_ids: set[str] = set()
    alias_owners: dict[str, str] = {}

    for index, raw in enumerate(catalog.get("majors", []), start=1):
        if not isinstance(raw, Mapping):
            failures.append(f"major[{index}]:entry_not_object")
            continue
        item = dict(raw)
        major_id = str(item.get("major_id", "") or "").strip()
        display_name = str(item.get("display_name", "") or "").strip()
        rule_pack_relative = str(item.get("rule_pack", "") or "").strip().replace("\\", "/")
        item_failures: list[str] = []
        if not major_id or major_id in seen_ids:
            item_failures.append("major_id_missing_or_duplicate")
        seen_ids.add(major_id)
        if not display_name:
            item_failures.append("display_name_missing")
        formal_enabled = bool(item.get("formal_build_enabled"))
        content_enabled = bool(item.get("content_support_enabled", formal_enabled))
        if not formal_enabled and not content_enabled:
            item_failures.append("formal_build_disabled")
        if not bool(item.get("portable_required")):
            item_failures.append("portable_required_false")
        if "trellis_generated" in rule_pack_relative.casefold().split("/"):
            item_failures.append("observational_rule_pack_not_formal")

        pack_root = (root / rule_pack_relative).resolve() if rule_pack_relative else root
        try:
            pack_root.relative_to(root)
        except ValueError:
            item_failures.append("rule_pack_outside_repo")
        if not rule_pack_relative or not pack_root.is_dir():
            item_failures.append("rule_pack_missing")

        missing_core = [name for name in core_files if not (pack_root / name).is_file()]
        if missing_core:
            item_failures.append("core_files_missing:" + ",".join(missing_core))

        profile: dict[str, Any] = {}
        constraints: dict[str, Any] = {}
        mapping: dict[str, Any] = {}
        manifest_items: list[dict[str, Any]] = []
        if not missing_core:
            try:
                profile = _load_yaml_mapping(pack_root / "profile.yaml")
                constraints = _load_yaml_mapping(pack_root / "constraints.yaml")
                mapping = _load_yaml_mapping(pack_root / "mapping.yaml")
                manifest_payload = json.loads((pack_root / "official_template_manifest.json").read_text(encoding="utf-8-sig"))
                manifest_items = _manifest_items(manifest_payload if isinstance(manifest_payload, Mapping) else {})
            except (SupportedMajorError, OSError, ValueError) as exc:
                item_failures.append(f"rule_files_unreadable:{exc}")

        if profile:
            profile_names = [profile.get("major_scope_name", ""), *(profile.get("major_scope_aliases", []) or [])]
            catalog_names = [display_name, *(item.get("aliases", []) or [])]
            profile_keys = {normalize_major_name(str(name)) for name in profile_names if str(name).strip()}
            for name in catalog_names:
                if normalize_major_name(str(name)) not in profile_keys:
                    item_failures.append(f"catalog_alias_not_in_profile:{name}")
            if not bool(profile.get("strict_scope_match")):
                item_failures.append("strict_scope_match_false")
            if school_scope and str(profile.get("school_scope_name", "") or "").strip() != school_scope:
                item_failures.append("school_scope_mismatch")
            if degree_level and str(profile.get("degree_level", "") or "").strip() != degree_level:
                item_failures.append("degree_level_mismatch")
        if constraints:
            if int(constraints.get("min_body_characters", 0) or 0) != 8000:
                item_failures.append("min_body_characters_not_8000")
            if int(constraints.get("max_body_characters", 0) or 0) != 9000:
                item_failures.append("max_body_characters_not_9000")
            if int(constraints.get("min_reference_count", 0) or 0) < 12:
                item_failures.append("min_reference_count_below_12")
        if mapping and not isinstance(mapping.get("metadata_paths"), Mapping):
            item_failures.append("metadata_paths_missing")

        roles = {str(entry.get("role", "") or "").strip() for entry in manifest_items}
        for role in item.get("required_template_roles", []) or []:
            if str(role) not in roles:
                item_failures.append(f"required_template_role_missing:{role}")
        if not manifest_items and formal_enabled:
            item_failures.append("official_template_manifest_empty")
        for entry in manifest_items:
            template_path = _resolve_manifest_file(pack_root, entry)
            if template_path is None or not template_path.is_file():
                item_failures.append(f"official_template_missing:{entry.get('role', '')}")
                continue
            try:
                template_path.relative_to(root)
            except ValueError:
                item_failures.append(f"official_template_outside_repo:{entry.get('role', '')}")
                continue
            expected_hash = str(entry.get("sha256", "") or "").strip().casefold()
            if not expected_hash or _sha256(template_path).casefold() != expected_hash:
                item_failures.append(f"official_template_hash_mismatch:{entry.get('role', '')}")

        for name in [display_name, *(item.get("aliases", []) or [])]:
            key = normalize_major_name(str(name))
            if not key:
                item_failures.append("blank_alias")
                continue
            owner = alias_owners.setdefault(key, major_id)
            if owner != major_id:
                item_failures.append(f"alias_collision:{name}")

        failures.extend(f"{major_id or index}:{failure}" for failure in sorted(set(item_failures)))
        majors_report.append({
            "major_id": major_id,
            "display_name": display_name,
            "aliases": list(item.get("aliases", []) or []),
            "rule_pack": rule_pack_relative,
            "content_support_enabled": content_enabled,
            "formal_build_enabled": formal_enabled,
            "formal_build_block_reason": str(item.get("formal_build_block_reason", "") or ""),
            "portable_required": bool(item.get("portable_required")),
            "strict_scope_match": bool(profile.get("strict_scope_match")) if profile else False,
            "evidence_gates": list(item.get("evidence_gates", []) or []),
            "passed": not item_failures,
            "failures": sorted(set(item_failures)),
        })

    if not majors_report:
        failures.append("supported_major_catalog_empty")
    report = {
        "schema_version": 1,
        "catalog_version": str(catalog.get("catalog_version", "") or ""),
        "school_scope_name": school_scope,
        "degree_level": degree_level,
        "passed": not failures,
        "formal_major_count": len(majors_report),
        "supported_majors": majors_report,
        "failures": sorted(set(failures)),
    }
    return report


def require_supported_major_catalog(repo_root: str | Path) -> dict[str, Any]:
    report = validate_supported_major_catalog(repo_root)
    if not report["passed"]:
        raise SupportedMajorError("正式支持专业验收失败：" + "；".join(report["failures"]))
    return report
