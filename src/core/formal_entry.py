# -*- coding: utf-8 -*-
"""论文项目唯一正式 Word 入口。

所有正式论文和开题报告都从这里进入。旧稿重建、安全修订和历史交互
脚本只能作为内部步骤被调用，不能绕过官方模板、任务包和交付门禁直接
发布 Word。
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any, Mapping

from .final_build_service import build_final_document
from .output_organization import route_output_path_to_student_dir
from .proposal_builder import ProposalBuilder
from .publication_evidence import formal_publication_session
from .project_paths import get_project_paths
from .portable_governance import private_state_root


class FormalEntryError(RuntimeError):
    """正式入口参数或门禁错误。"""


def _preflight_write_access(*paths: str | Path) -> None:
    """在正式构建前验证目标目录可创建、可写入并可读回。"""
    checked_dirs: set[Path] = set()
    for raw_path in paths:
        target = Path(raw_path).expanduser().resolve()
        directory = target if target.suffix == "" else target.parent
        if directory in checked_dirs:
            continue
        checked_dirs.add(directory)
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w+", encoding="utf-8", prefix=".formal_entry_",
                suffix=".probe", dir=directory, delete=True,
            ) as probe:
                probe.write("formal-entry-write-check")
                probe.flush()
                probe.seek(0)
                if probe.read() != "formal-entry-write-check":
                    raise FormalEntryError(f"正式构建读回校验失败：{directory}")
        except PermissionError as exc:
            raise FormalEntryError(f"正式构建目录不可写：{directory}") from exc
        except OSError as exc:
            raise FormalEntryError(f"正式构建目录无法写入：{directory}：{exc}") from exc


def _preflight_formal_write_locations(output_path: str | Path) -> None:
    """覆盖正式构建会写入的所有项目目录，而不只检查最终 Word 目录。"""
    target = Path(output_path).expanduser().resolve()
    project = get_project_paths()
    artifact_root = target.parent / "_artifacts"
    _preflight_write_access(
        target,
        artifact_root,
        project.output_dir,
        project.data_dir,
        project.logs_dir,
        project.workflow_states_dir,
        private_state_root(project.repo_root),
    )


def preflight_formal_write_locations(output_path: str | Path) -> dict[str, Any]:
    """公开的构建前写入预检接口。

    该接口只验证当前会话对正式入口实际会写入的目录是否具备创建、写入和
    读回能力，不把审批服务状态或权限猜测当作失败证据。它供桌面任务和
    自动化调度在启动构建前调用，也可通过 ``formal_entry preflight`` 使用。
    """
    target = Path(output_path).expanduser().resolve()
    _preflight_formal_write_locations(target)
    return {"status": "ok", "output_path": str(target)}


def build_formal_thesis(
    *,
    rule_pack_path: str | Path,
    content_path: str | Path,
    metadata_path: str | Path,
    output_path: str | Path,
    references_path: str | Path = "",
    rewrite_mode: str = "polish",
) -> Any:
    """从官方规则包和模板骨架构建论文，不接受旧稿作为版式骨架。"""
    metadata = _read_mapping(metadata_path)
    generation = metadata.get("generation", {})
    quality = (generation.get("quality_profile") if isinstance(generation, Mapping) else None) or metadata.get("quality_profile", "production")
    if quality != "production":
        raise FormalEntryError("提交初稿与终稿执行相同验收；demo 只能用于内部测试，禁止正式入口交付。")
    student = metadata.get("student", {}) if isinstance(metadata.get("student"), Mapping) else {}
    student_name = str(student.get("name") or metadata.get("student_name") or "").strip()
    if not student_name:
        raise FormalEntryError("正式论文缺少学生姓名，已阻断交付。")
    routed = route_output_path_to_student_dir(output_path, student_name)
    _preflight_formal_write_locations(routed)
    with formal_publication_session():
        return build_final_document(
            rule_pack_path=rule_pack_path,
            content_path=content_path,
            metadata_path=metadata_path,
            output_path=routed,
            references_path=references_path,
            rewrite_mode=rewrite_mode,
            strict_scope=True,
        )


def build_demo_thesis(
    *,
    rule_pack_path: str | Path,
    content_path: str | Path,
    metadata_path: str | Path,
    output_path: str | Path,
    references_path: str | Path = "",
    rewrite_mode: str = "off",
) -> Any:
    """按正式模板生成内部演示稿；演示稿不具备提交资格。"""
    metadata = _read_mapping(metadata_path)
    student = metadata.get("student", {}) if isinstance(metadata.get("student"), Mapping) else {}
    student_name = str(student.get("name") or metadata.get("student_name") or "").strip()
    if not student_name:
        raise FormalEntryError("演示稿缺少学生姓名，已阻断构建。")
    routed = route_output_path_to_student_dir(output_path, student_name)
    demo_name = routed.name if routed.name.lower().startswith("demo_") else f"demo_{routed.name}"
    routed = routed.with_name(demo_name)
    _preflight_formal_write_locations(routed)
    with formal_publication_session():
        return build_final_document(
            rule_pack_path=rule_pack_path,
            content_path=content_path,
            metadata_path=metadata_path,
            output_path=routed,
            references_path=references_path,
            rewrite_mode=rewrite_mode,
            strict_scope=False,
            quality_profile_override="demo",
        )


def build_formal_proposal(*, data: Mapping[str, Any], output_path: str | Path) -> str:
    """使用官方开题报告模板构建正式开题报告。"""
    student_name = str(data.get("student_name") or data.get("name") or "").strip()
    if not student_name:
        raise FormalEntryError("正式开题报告缺少学生姓名，已阻断交付。")
    routed = route_output_path_to_student_dir(output_path, student_name)
    _preflight_formal_write_locations(routed)
    payload = dict(data)
    payload["delivery_mode"] = "formal"
    from .output_organization import publish_official_proposal, student_delivery_dir
    with formal_publication_session():
        candidate = ProposalBuilder().build(payload, str(routed))
        target, report = publish_official_proposal(
            candidate, delivery_dir=student_delivery_dir(student_name),
            student_id=str(data.get("student_id", "")), student_name=student_name,
            major=str(data.get("major", "")), thesis_title=str(data.get("thesis_title", "")),
        )
        if not report.get("published") and report.get("reason") != "already_official_filename":
            raise FormalEntryError("正式开题发布未完成，保留内部已验收文件。")
        return str(target)


def build_proposal_review_draft(*, data: Mapping[str, Any], output_path: str | Path) -> str:
    """使用正式入口和官方模板生成仅供内部验收的开题候选稿，不发布正式文件。"""
    student_name = str(data.get("student_name") or data.get("name") or "").strip()
    if not student_name:
        raise FormalEntryError("开题候选稿缺少学生姓名，已阻断构建。")
    routed = route_output_path_to_student_dir(output_path, student_name)
    _preflight_formal_write_locations(routed)
    payload = dict(data)
    payload["delivery_mode"] = "draft"
    with formal_publication_session():
        return ProposalBuilder().build(payload, str(routed))


def _read_mapping(path: str | Path) -> Mapping[str, Any]:
    target = Path(path).expanduser().resolve()
    try:
        value = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise FormalEntryError(f"无法读取正式任务元数据：{target}") from exc
    if not isinstance(value, Mapping):
        raise FormalEntryError("正式任务元数据必须是 JSON 对象。")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="论文项目唯一正式 Word 入口")
    sub = parser.add_subparsers(dest="mode", required=True)
    thesis = sub.add_parser("thesis", help="按官方模板构建论文")
    thesis.add_argument("--rule-pack", required=True)
    thesis.add_argument("--content", required=True)
    thesis.add_argument("--metadata", required=True)
    thesis.add_argument("--output", required=True)
    thesis.add_argument("--references", default="")
    thesis.add_argument("--rewrite-mode", default="polish")
    demo = sub.add_parser("demo", help="按官方模板构建内部演示稿，不具备提交资格")
    demo.add_argument("--rule-pack", required=True)
    demo.add_argument("--content", required=True)
    demo.add_argument("--metadata", required=True)
    demo.add_argument("--output", required=True)
    demo.add_argument("--references", default="")
    demo.add_argument("--rewrite-mode", default="off")
    proposal = sub.add_parser("proposal", help="按官方模板构建开题报告")
    proposal.add_argument("--data", required=True)
    proposal.add_argument("--output", required=True)
    proposal_draft = sub.add_parser("proposal-draft", help="按官方模板生成内部验收候选稿，不发布正式文件")
    proposal_draft.add_argument("--data", required=True)
    proposal_draft.add_argument("--output", required=True)
    preflight = sub.add_parser("preflight", help="验证正式构建目录的实际写入和读回能力")
    preflight.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.mode in {"thesis", "demo"}:
        builder = build_formal_thesis if args.mode == "thesis" else build_demo_thesis
        result = builder(
            rule_pack_path=args.rule_pack,
            content_path=args.content,
            metadata_path=args.metadata,
            output_path=args.output,
            references_path=args.references,
            rewrite_mode=args.rewrite_mode,
        )
        print(json.dumps(result.to_dict() if hasattr(result, "to_dict") else result, ensure_ascii=False, indent=2))
        return
    if args.mode == "preflight":
        print(json.dumps(preflight_formal_write_locations(args.output), ensure_ascii=False, indent=2))
        return
    data = _read_mapping(args.data)
    if args.mode == "proposal-draft":
        print(build_proposal_review_draft(data=data, output_path=args.output))
    else:
        print(build_formal_proposal(data=data, output_path=args.output))


if __name__ == "__main__":
    main()
