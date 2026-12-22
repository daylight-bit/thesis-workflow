"""将跨专业样稿按白名单登记到当前使用者的私有材料库。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any

from src.core.material_intake import analyze_reference_document
from src.core.material_manifest import build_material_manifest
from src.core.portable_governance import private_state_root


SUPPORTED_MAJORS = (
    "工程管理", "行政管理", "汉语言文学", "土木工程", "法学",
    "水利水电工程", "计算机科学与技术", "会计学",
)

PROPOSAL_DIMENSIONS = (
    "proposal_sections",
    "research_methods_description",
    "schedule_structure",
    "outline_alignment",
    "table_layout",
)
THESIS_DIMENSIONS = (
    "format_reference",
    "toc_and_pagination",
    "section_structure",
    "content_density",
    "argumentation_method",
    "revision_pattern",
)


def _major_from_filename(path: Path) -> str:
    """从用户本次导入文件名的专业后缀识别样稿，不保存学生姓名或学号。"""
    filename = path.name
    for major in SUPPORTED_MAJORS:
        if f"_{major}" in filename:
            return major
    return ""


def _is_revision_version(path: Path) -> bool:
    return bool(re.search(r"\(\d+\)\s*$", path.stem))


def _sample_version(path: Path) -> str:
    matched = re.search(r"\((\d+)\)\s*$", path.stem)
    return f"revision_{matched.group(1)}" if matched else "proposal_baseline"


def build_cross_major_sample_manifest(
    source_dir: str | Path,
    output_path: str | Path | None = None,
    include_names: set[str] | None = None,
    feedback_paths: list[str | Path] | None = None,
) -> dict[str, Any]:
    """分类用户提供的跨专业开题/论文版本，禁止把任何一份升格为官方模板。"""
    source = Path(source_dir).expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"样稿目录不存在：{source}")

    records: list[dict[str, Any]] = []
    sample_versions: dict[str, str] = {}
    for path in sorted(source.glob("*.docx")):
        if path.name.startswith("~$"):
            continue
        if include_names is not None and path.name not in include_names:
            continue
        major = _major_from_filename(path)
        if not major:
            continue
        is_revision = _is_revision_version(path)
        record = analyze_reference_document(
            path,
            declared_role="exemplar",
            allowed_dimensions=THESIS_DIMENSIONS if is_revision else PROPOSAL_DIMENSIONS,
            school="国家开放大学广西分部",
            major=major,
            document_type="thesis" if is_revision else "proposal",
        )
        sample_versions[str(path.resolve())] = _sample_version(path)
        records.append(record)

    for raw_feedback_path in feedback_paths or []:
        feedback_path = Path(raw_feedback_path).expanduser().resolve()
        record = analyze_reference_document(
            feedback_path,
            declared_role="advisor_feedback",
            school="国家开放大学广西分部",
            document_type="approval_log_screenshot",
        )
        records.append(record)

    manifest = build_material_manifest(records, task_id="cross_major_sample_review")
    for material in manifest.get("materials", []):
        if isinstance(material, dict):
            material_path = str(material.get("path", ""))
            material["sample_version"] = sample_versions.get(material_path, "advisor_feedback")
    manifest["review_scope"] = {
        "purpose": "仅学习版式、栏目完整度、章节组织、内容密度、论证方法和版本修订规律",
        "forbidden": ["复制原句", "复制学生身份", "复制数据", "复制案例结论", "复制参考文献", "覆盖官方模板"],
        "sample_count": len(records),
        "feedback_count": len(feedback_paths or []),
        "major_counts": {
            major: sum(1 for item in records if item.get("major") == major)
            for major in sorted({str(item.get("major", "")) for item in records})
        },
    }
    target = (
        Path(output_path).expanduser().resolve()
        if output_path
        else private_state_root(create=True) / "material_intake" / "cross_major_sample_review.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["output_path"] = str(target)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="登记跨专业样稿的可参考维度白名单")
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--output", default="")
    parser.add_argument("--include-name", action="append", default=[], help="仅登记本次聊天明确提供的文件名；可重复传入")
    parser.add_argument("--feedback-path", action="append", default=[], help="登记审批日志截图；可重复传入")
    args = parser.parse_args()
    report = build_cross_major_sample_manifest(
        args.source_dir,
        args.output or None,
        set(args.include_name) if args.include_name else None,
        args.feedback_path or None,
    )
    print(json.dumps({
        "output_path": report["output_path"],
        "sample_count": report["review_scope"]["sample_count"],
        "major_counts": report["review_scope"]["major_counts"],
        "feedback_count": report["review_scope"]["feedback_count"],
        "ready_for_final_build": report["ready_for_final_build"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
