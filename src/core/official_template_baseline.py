"""国开广西论文/开题模板的来源锁定与指纹核验。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


class OfficialTemplateBaselineError(RuntimeError):
    """官方模板来源或指纹不满足生产要求。"""


def sha256_file(path: str | Path) -> str:
    target = Path(path).expanduser().resolve()
    digest = hashlib.sha256()
    with target.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_official_template_manifest(path: str | Path) -> dict[str, Any]:
    target = Path(path).expanduser().resolve()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OfficialTemplateBaselineError(f"官方模板清单无法读取：{target}") from exc
    if not isinstance(payload, Mapping) or not isinstance(payload.get("templates"), list):
        raise OfficialTemplateBaselineError("官方模板清单格式不正确。")
    return dict(payload)


def inspect_official_template_manifest(path: str | Path, *, require_all: bool = True) -> dict[str, Any]:
    manifest = load_official_template_manifest(path)
    records = []
    for item in manifest["templates"]:
        if not isinstance(item, Mapping):
            continue
        source = Path(str(item.get("path", "") or "")).expanduser()
        exists = source.exists() and source.is_file()
        records.append({
            "role": str(item.get("role", "") or ""),
            "path": str(source),
            "exists": exists,
            "sha256": sha256_file(source) if exists else "",
        })
    required_roles = {"writing_specification", "format_sample", "thesis_layout_baseline", "proposal_layout_baseline"}
    present_roles = {item["role"] for item in records}
    missing_roles = sorted(required_roles - present_roles)
    missing_files = [item["role"] for item in records if not item["exists"]]
    passed = not missing_roles and (not missing_files if require_all else True)
    return {
        "available": not missing_roles,
        "passed": passed,
        "source_of_truth": manifest.get("source_of_truth", ""),
        "records": records,
        "missing_roles": missing_roles,
        "missing_files": missing_files,
    }
