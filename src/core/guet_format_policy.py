"""已退役的 GUET 历史兼容接口。

该学校/专业样本不属于当前项目正式支持范围。保留最小兼容符号，确保旧
状态文件读取时不会把历史样本重新接入构建链；所有 GUET 任务均返回未启用。
"""
from pathlib import Path
from typing import Any, Dict

GUET_BUILDING_ENV_PROFILE_NAME = "__retired_guet__"
GUET_BUILDING_ENV_OFFICIAL_DOC = ""
GUET_BUILDING_ENV_MIRROR_DOCX = ""
GUET_FORMAT_BASELINE_ARTIFACT_NAME = "guet_format_baseline_report.json"


def is_guet_building_environment_profile(profile: Any) -> bool:
    name = str(getattr(profile, "name", "") or "").lower()
    school = str(getattr(profile, "school_scope_key", "") or "").lower()
    if school == "guet" or name.startswith("guet_"):
        raise RuntimeError("GUET 历史规则已移除，不属于当前正式支持范围。")
    return False


def get_guet_official_format_doc_path(profile: Any = None, override_path: str | Path = "") -> Path:
    raise RuntimeError("GUET 历史模板已移除。")


def get_guet_official_format_mirror_path(profile: Any = None, override_path: str | Path = "") -> Path:
    raise RuntimeError("GUET 历史模板已移除。")


def collect_guet_format_baseline_report(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    profile = kwargs.get("profile") or (args[0] if args else None)
    is_guet_building_environment_profile(profile)
    return {"required": False, "passed": True, "retired": True, "reason": "GUET 历史样本已退役"}


def ensure_guet_format_baseline(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return collect_guet_format_baseline_report(*args, **kwargs)
