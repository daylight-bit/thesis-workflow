# -*- coding: utf-8 -*-
"""
规则包加载与严格分类校验。

目标：
1. 把学校排版要求与专业要求绑定成明确的分类单元。
2. 规则包可以独立导入，不需要把每个学校/专业写死在 Python 代码里。
3. 在生成前先做学校、专业、层次的严格匹配，避免模板混用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, Mapping, Optional

from config.major_profiles import get_major_profile

from .format_profiles import (
    SchoolFormatProfile,
    register_school_format_profile,
    resolve_school_format_profile,
)
from .project_paths import get_project_paths

try:
    import yaml
except Exception:  # pragma: no cover - 运行环境可能没有 YAML 依赖
    yaml = None


PROFILE_FILENAMES = (
    "profile.yaml",
    "profile.yml",
    "profile.json",
    "school_profile.yaml",
    "school_profile.yml",
    "school_profile.json",
)
OPTIONAL_RULE_FILES = {
    "mapping": ("mapping.yaml", "mapping.yml", "mapping.json"),
    "constraints": ("constraints.yaml", "constraints.yml", "constraints.json"),
    "rewrite": ("rewrite.yaml", "rewrite.yml", "rewrite.json"),
}
TEMPLATE_REFERENCE_KEYS = (
    "fixed_proposal_template_name",
    "fixed_thesis_template_name",
    "proposal_template_docx",
    "thesis_template_docx",
    "body_reference_docx",
    "proposal_reference_template_name",
    "proposal_docxtpl_template_name",
    "proposal_fallback_template_name",
    "thesis_template_name",
    "toc_header_image",
    "body_header_image",
    "official_baseline_docx",
    "writing_spec_docx",
    "official_format_doc",
    "official_format_mirror_docx",
)


class RulePackError(RuntimeError):
    """规则包相关错误。"""


class RulePackScopeError(RulePackError):
    """规则包分类与实际论文元数据不一致。"""


@dataclass(frozen=True)
class RulePack:
    """已解析的规则包。"""

    root_dir: Path
    profile: SchoolFormatProfile
    mapping: Dict[str, Any] = field(default_factory=dict)
    constraints: Dict[str, Any] = field(default_factory=dict)
    rewrite: Dict[str, Any] = field(default_factory=dict)
    metadata_paths: Dict[str, list[str]] = field(default_factory=dict)
    style_anchor_paths: tuple[str, ...] = ()

    def scope_summary(self) -> Dict[str, Any]:
        return {
            "rule_pack_dir": str(self.root_dir),
            "profile_name": self.profile.name,
            "display_name": self.profile.display_name,
            "school_scope_name": self.profile.school_scope_name or self.profile.school_name,
            "major_scope_name": self.profile.major_scope_name,
            "degree_level": self.profile.degree_level,
            "document_type": self.profile.document_type,
            "discipline_category": self.profile.discipline_category,
            "strict_scope_match": bool(self.profile.strict_scope_match),
            "style_anchor_count": len(self.style_anchor_paths),
        }


def _normalize_scope_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    return re.sub(r"[\s\-_()（）【】\[\]:：/\\]+", "", text)


def _slugify_scope(value: str) -> str:
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "_", str(value or "").strip())
    text = re.sub(r"_+", "_", text).strip("_")
    return text or "rule_pack"


def _load_structured_file(path: Path, *, required: bool) -> Dict[str, Any]:
    if not path.exists():
        if required:
            raise RulePackError(f"规则文件不存在: {path}")
        return {}

    raw_text = path.read_text(encoding="utf-8-sig").strip()
    if not raw_text:
        return {}

    suffix = path.suffix.lower()
    if suffix == ".json":
        payload = json.loads(raw_text)
    elif suffix in {".yaml", ".yml"}:
        if yaml is None:
            raise RulePackError(f"当前环境缺少 PyYAML，无法读取: {path}")
        payload = yaml.safe_load(raw_text) or {}
    else:
        raise RulePackError(f"不支持的规则文件格式: {path.suffix}")

    if not isinstance(payload, Mapping):
        raise RulePackError(f"规则文件内容必须是对象结构: {path}")
    return dict(payload)


def _find_first_existing(base_dir: Path, filenames: Iterable[str]) -> Optional[Path]:
    for filename in filenames:
        candidate = base_dir / filename
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _resolve_rule_pack_dir(rule_pack: str | Path) -> Path:
    raw = str(rule_pack or "").strip()
    if not raw:
        raise RulePackError("未提供规则包路径")

    candidate = Path(raw).expanduser()
    if candidate.exists():
        return candidate.resolve() if candidate.is_dir() else candidate.resolve().parent

    project_paths = get_project_paths()
    direct_candidate = (project_paths.config_dir / "rule_packs" / raw).resolve()
    if direct_candidate.exists() and direct_candidate.is_dir():
        return direct_candidate

    recursive_matches = [
        path for path in (project_paths.config_dir / "rule_packs").rglob("*")
        if path.is_dir() and path.name == raw
    ]
    if recursive_matches:
        return recursive_matches[0].resolve()

    raise RulePackError(f"未找到规则包目录: {rule_pack}")


def _resolve_repo_or_pack_file(
    root_dir: Path,
    relative_path: str,
    *,
    subdir_name: str = "",
) -> Optional[Path]:
    raw = str(relative_path or "").strip()
    if not raw:
        return None

    candidate = Path(raw).expanduser()
    if candidate.is_absolute() and candidate.exists():
        return candidate.resolve()

    search_roots = [root_dir]
    if subdir_name:
        search_roots.insert(0, root_dir / subdir_name)
    search_roots.extend([
        get_project_paths().templates_dir,
        get_project_paths().repo_root,
    ])
    for base_dir in search_roots:
        resolved = (base_dir / raw).resolve()
        if resolved.exists():
            return resolved
    return None


def _resolve_profile_paths(profile_payload: Dict[str, Any], root_dir: Path) -> Dict[str, Any]:
    payload = dict(profile_payload or {})

    for key in TEMPLATE_REFERENCE_KEYS:
        resolved = _resolve_repo_or_pack_file(root_dir, str(payload.get(key, "") or ""), subdir_name="templates")
        if resolved is not None:
            payload[key] = str(resolved)

    style_anchor_docs = list(payload.get("style_anchor_docs", ()) or ())
    if not style_anchor_docs:
        style_anchor_dir = root_dir / "style_anchor"
        if style_anchor_dir.exists():
            style_anchor_docs = [
                str(path.resolve())
                for path in sorted(style_anchor_dir.glob("*.docx"))
                if path.is_file()
            ]
    else:
        resolved_docs = []
        for item in style_anchor_docs:
            resolved = _resolve_repo_or_pack_file(root_dir, str(item or ""), subdir_name="style_anchor")
            if resolved is not None:
                resolved_docs.append(str(resolved))
        style_anchor_docs = resolved_docs
    if style_anchor_docs:
        payload["style_anchor_docs"] = tuple(style_anchor_docs)

    return payload


def _derive_scope_defaults(root_dir: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    derived = dict(payload or {})
    parent_name = root_dir.parent.name if root_dir.parent != root_dir else ""
    school_scope_name = str(derived.get("school_scope_name") or derived.get("school_name") or parent_name or "").strip()
    major_scope_name = str(derived.get("major_scope_name") or root_dir.name or "").strip()

    derived.setdefault("school_scope_name", school_scope_name)
    derived.setdefault("school_scope_key", _slugify_scope(school_scope_name))
    derived.setdefault("major_scope_name", major_scope_name)
    derived.setdefault("major_scope_key", _slugify_scope(major_scope_name))
    if not str(derived.get("name") or "").strip():
        derived["name"] = "_".join(
            part for part in (
                "rulepack",
                _slugify_scope(school_scope_name),
                _slugify_scope(major_scope_name),
            ) if part
        )
    derived.setdefault("display_name", str(derived.get("name", "") or "rule_pack"))
    derived.setdefault("strict_scope_match", True)

    major_scope = str(derived.get("major_scope_name") or "").strip()
    if major_scope and not str(derived.get("discipline_category") or "").strip():
        try:
            major_profile = get_major_profile(major_scope)
        except Exception:
            major_profile = {}
        derived["discipline_category"] = str(major_profile.get("category", "") or "").strip()
    return derived


def _build_metadata_path_map(mapping_payload: Mapping[str, Any]) -> Dict[str, list[str]]:
    raw_map = dict(mapping_payload.get("metadata_paths", {}) or {})
    result: Dict[str, list[str]] = {}
    for key, value in raw_map.items():
        if isinstance(value, str):
            result[str(key)] = [value]
        elif isinstance(value, (list, tuple, set)):
            result[str(key)] = [str(item or "").strip() for item in value if str(item or "").strip()]
    return result


def load_rule_pack(rule_pack: str | Path) -> RulePack:
    """加载规则包目录。"""
    root_dir = _resolve_rule_pack_dir(rule_pack)

    profile_file = _find_first_existing(root_dir, PROFILE_FILENAMES)
    if profile_file is None:
        raise RulePackError(f"规则包缺少 profile 文件: {root_dir}")

    profile_payload = _load_structured_file(profile_file, required=True)
    profile_payload = _resolve_profile_paths(profile_payload, root_dir)
    profile_payload = _derive_scope_defaults(root_dir, profile_payload)

    optional_payloads: Dict[str, Dict[str, Any]] = {}
    for key, filenames in OPTIONAL_RULE_FILES.items():
        optional_file = _find_first_existing(root_dir, filenames)
        optional_payloads[key] = _load_structured_file(optional_file, required=False) if optional_file else {}

    profile = resolve_school_format_profile(profile_payload)
    profile = register_school_format_profile(profile, overwrite=True)

    return RulePack(
        root_dir=root_dir,
        profile=profile,
        mapping=optional_payloads["mapping"],
        constraints=optional_payloads["constraints"],
        rewrite=optional_payloads["rewrite"],
        metadata_paths=_build_metadata_path_map(optional_payloads["mapping"]),
        style_anchor_paths=tuple(str(item) for item in (profile.style_anchor_docs or ())),
    )


def _matches_expected(actual: str, expected: str, aliases: Iterable[str]) -> bool:
    actual_key = _normalize_scope_text(actual)
    if not actual_key:
        return False
    candidates = {_normalize_scope_text(expected)}
    candidates.update(_normalize_scope_text(item) for item in (aliases or ()))
    return actual_key in candidates


def validate_rule_pack_scope(
    rule_pack: RulePack,
    *,
    school_name: str = "",
    major_name: str = "",
    education_level: str = "",
    strict: bool = True,
    ignore_profile_strict: bool = False,
) -> Dict[str, Any]:
    """校验规则包是否与当前论文学校、专业、层次严格匹配。"""
    profile = rule_pack.profile
    strict_mode = bool(strict or (profile.strict_scope_match and not ignore_profile_strict))

    school_expected = str(profile.school_scope_name or profile.school_name or "").strip()
    major_expected = str(profile.major_scope_name or "").strip()
    level_expected = str(profile.degree_level or "").strip()

    school_passed = True
    major_passed = True
    level_passed = True

    if school_expected and school_name:
        school_passed = _matches_expected(
            school_name,
            school_expected,
            getattr(profile, "school_scope_aliases", ()) or (),
        )
    elif school_expected and strict_mode:
        school_passed = False

    if major_expected and major_name:
        major_passed = _matches_expected(
            major_name,
            major_expected,
            getattr(profile, "major_scope_aliases", ()) or (),
        )
    elif major_expected and strict_mode:
        major_passed = False

    if level_expected and education_level:
        level_passed = _normalize_scope_text(education_level) == _normalize_scope_text(level_expected)
    elif level_expected and strict_mode:
        level_passed = False

    result = {
        "passed": bool(school_passed and major_passed and level_passed),
        "strict": strict_mode,
        "expected": {
            "school_name": school_expected,
            "major_name": major_expected,
            "education_level": level_expected,
        },
        "actual": {
            "school_name": str(school_name or "").strip(),
            "major_name": str(major_name or "").strip(),
            "education_level": str(education_level or "").strip(),
        },
        "checks": {
            "school_name": school_passed,
            "major_name": major_passed,
            "education_level": level_passed,
        },
    }
    if strict_mode and not result["passed"]:
        raise RulePackScopeError(
            "规则包分类不匹配："
            f"学校期望“{school_expected or '未配置'}”，实际“{school_name or '未提供'}”；"
            f"专业期望“{major_expected or '未配置'}”，实际“{major_name or '未提供'}”；"
            f"层次期望“{level_expected or '未配置'}”，实际“{education_level or '未提供'}”。"
        )
    return result
