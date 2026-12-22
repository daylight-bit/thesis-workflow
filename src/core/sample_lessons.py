"""跨专业样稿经验的安全读取器。

注册表只保存脱敏的结构与方法经验。正式构建时按专业读取白名单维度，
避免把学生材料或某一专业的章节模板误套到其他专业。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


REGISTRY_RELATIVE_PATH = Path("config") / "sample_lesson_registry.json"
MAJOR_ALIASES = {
    "汉语言文学(师范方向)": "汉语言文学", "护理": "护理学", "护理专业": "护理学",
    "计算机专业": "计算机科学与技术", "行政管理学": "行政管理",
    "建设工程管理": "工程管理", "水利工程": "水利水电工程", "水电工程": "水利水电工程",
}


class SampleLessonRegistryError(RuntimeError):
    """样稿经验登记册缺失或结构不符合安全约束。"""


def registry_path(repo_root: str | Path) -> Path:
    return Path(repo_root).expanduser().resolve() / REGISTRY_RELATIVE_PATH


def load_sample_lesson_registry(repo_root: str | Path) -> dict[str, Any]:
    path = registry_path(repo_root)
    if not path.is_file():
        raise SampleLessonRegistryError(f"缺少样稿经验登记册：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SampleLessonRegistryError(f"样稿经验登记册无法读取：{path}") from exc
    if not isinstance(payload, Mapping):
        raise SampleLessonRegistryError("样稿经验登记册必须是 JSON 对象。")
    required = ("schema_version", "global_lessons", "majors")
    missing = [name for name in required if name not in payload]
    if missing:
        raise SampleLessonRegistryError("样稿经验登记册缺少字段：" + "、".join(missing))
    if int(payload.get("schema_version", 0) or 0) != 1:
        raise SampleLessonRegistryError("样稿经验登记册版本不受支持。")
    if not isinstance(payload.get("majors"), Mapping):
        raise SampleLessonRegistryError("样稿经验登记册的 majors 必须是对象。")
    return dict(payload)


def get_major_sample_lessons(repo_root: str | Path, major: str) -> dict[str, Any]:
    registry = load_sample_lesson_registry(repo_root)
    normalized = ''.join(str(major).translate(str.maketrans({'（':'(', '）':')'})).split())
    item = registry["majors"].get(MAJOR_ALIASES.get(normalized, normalized), {})
    if not isinstance(item, Mapping):
        return {"sample_groups": 0, "lessons": [], "inherit_dimensions": []}
    return dict(item)


def build_lesson_guidance(repo_root: str | Path, major: str) -> dict[str, Any]:
    """返回可注入任务合同的脱敏指导，不返回样稿路径、原文或个人字段。"""
    registry = load_sample_lesson_registry(repo_root)
    major_item = get_major_sample_lessons(repo_root, major)
    global_lessons = registry.get("global_lessons", {})
    return {
        "registry_id": str(registry.get("registry_id", "")),
        "major": str(major),
        "sample_groups": int(major_item.get("sample_groups", 0) or 0),
        "inherit_dimensions": [str(x) for x in major_item.get("inherit_dimensions", []) or []],
        "lessons": [str(x) for x in major_item.get("lessons", []) or []],
        "revision_pattern": str(major_item.get("revision_pattern", "") or ""),
        "global_lessons": {
            key: [str(x) for x in value or []]
            for key, value in dict(global_lessons).items()
            if key in {"proposal", "thesis"}
        },
        "privacy_safe": True,
    }


def validate_sample_lesson_registry(repo_root: str | Path) -> dict[str, Any]:
    failures: list[str] = []
    try:
        registry = load_sample_lesson_registry(repo_root)
    except SampleLessonRegistryError as exc:
        return {"passed": False, "failures": [str(exc)]}
    global_lessons = registry.get("global_lessons", {})
    if not isinstance(global_lessons, Mapping):
        failures.append("global_lessons_not_object")
    forbidden = [str(x) for x in dict(global_lessons or {}).get("forbidden_inheritance", []) or []]
    if not forbidden:
        failures.append("forbidden_inheritance_missing")
    for major, item in dict(registry.get("majors", {}) or {}).items():
        if not isinstance(item, Mapping):
            failures.append(f"{major}:entry_not_object")
            continue
        if int(item.get("sample_groups", 0) or 0) < 0:
            failures.append(f"{major}:sample_groups_negative")
        if not isinstance(item.get("lessons", []), list):
            failures.append(f"{major}:lessons_not_list")
        if not isinstance(item.get("inherit_dimensions", []), list):
            failures.append(f"{major}:inherit_dimensions_not_list")
    return {
        "passed": not failures,
        "failures": sorted(set(failures)),
        "major_count": len(dict(registry.get("majors", {}) or {})),
        "registry_id": str(registry.get("registry_id", "")),
    }
