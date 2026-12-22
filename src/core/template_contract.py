"""正式 Word 的模板骨架与发布前契约。"""

from __future__ import annotations

import hashlib
import json
from uuid import uuid4
from pathlib import Path
from typing import Any, Mapping

from .rule_packs import load_rule_pack
from .project_paths import get_project_paths
from .output_organization import normalize_student_folder_name, mark_hidden


class TemplateContractError(RuntimeError):
    """模板、输出位置或交付门禁不满足正式构建要求。"""


def resolve_template_contract(rule_pack_path: str | Path) -> dict[str, Any]:
    """读取规则包并解析唯一官方模板和基线，禁止回退到旧稿。"""
    pack = load_rule_pack(rule_pack_path)
    profile = pack.profile
    template_name = str(getattr(profile, "thesis_template_name", "") or "").strip()
    baseline_name = str(getattr(profile, "official_baseline_docx", "") or "").strip()
    template_candidates = []
    if template_name:
        template_candidates.append(Path(template_name))
    if baseline_name:
        template_candidates.append(Path(baseline_name))
    resolved_template = next(
        (
            candidate.expanduser().resolve()
            for candidate in template_candidates
            if candidate.is_absolute() and candidate.exists()
        ),
        None,
    )
    if resolved_template is None:
        # 规则包模板通常通过项目模板解析器提供，二次校验只允许项目模板目录。
        template_root = get_project_paths().templates_dir.resolve()
        for candidate in template_candidates:
            local = (template_root / candidate.name).resolve()
            if local.exists() and template_root in local.parents:
                resolved_template = local
                break
    if resolved_template is None or resolved_template.suffix.lower() != ".docx":
        raise TemplateContractError(
            f"未找到当前专业的官方 DOCX 模板：{template_name or baseline_name or '<空>'}"
        )
    digest = hashlib.sha256(resolved_template.read_bytes()).hexdigest()
    return {
        "rule_pack": str(Path(rule_pack_path).expanduser().resolve()),
        "profile_name": str(getattr(profile, "name", "") or ""),
        "major": str(getattr(profile, "major_scope_name", "") or ""),
        "template_path": str(resolved_template),
        "template_sha256": digest,
        "source_priority": "official_template",
    }


def stage_output_path(output_path: str | Path, student_name: str, *, demo: bool = False) -> Path:
    """把正式稿暂存到隐藏目录；演示稿可写入明确的 demo 文件名。"""
    requested = Path(output_path).expanduser().resolve()
    output_root = get_project_paths().output_dir.resolve()
    name = normalize_student_folder_name(student_name)
    if not name or name != str(student_name).strip():
        raise TemplateContractError("学生姓名为空或包含路径字符，禁止创建交付路径。")
    student_dir = output_root / name
    if demo:
        requested.parent.mkdir(parents=True, exist_ok=True)
        return requested
    blocked = student_dir / "_artifacts" / "blocked_drafts" / uuid4().hex
    blocked.mkdir(parents=True, exist_ok=True)
    mark_hidden(student_dir / "_artifacts")
    return blocked / "candidate.docx"


def write_template_contract(contract: Mapping[str, Any], artifact_dir: str | Path) -> Path:
    target = Path(artifact_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    path = target / "format_contract.json"
    path.write_text(json.dumps(dict(contract), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def publish_if_formal_eligible(
    staged_path: str | Path,
    requested_path: str | Path,
    *,
    result: Any,
    contract: Mapping[str, Any],
) -> Path:
    """废弃仅凭结果字符串发布的旁路，保留显式错误以便定位旧调用。"""
    raise TemplateContractError(
        "禁止仅凭 PASS 发布文件；请使用正式入口的证据绑定发布流程。"
    )
