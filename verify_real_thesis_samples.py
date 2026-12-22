# -*- coding: utf-8 -*-
"""真实国开论文样本端到端验收脚本。"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from src.core.document_pipeline_models import RevisionRequest
from src.core.sample_acceptance import (
    build_docx_layout_snapshot,
    compare_docx_layout_to_baseline,
)
from src.core.word_modifier import WordModifier
from src.tools.rebuild_existing_thesis_docx import rebuild_existing_docx


BASELINE_DIR = Path(r"F:\Data Set")
BASELINE_GLOB = "2445001250540_*.docx"
DEFAULT_METADATA_OVERRIDE_DIR = Path("sample_metadata_overrides")
CASE_MANIFEST_PATH = Path("golden_samples/cases.json")
DEFAULT_CASE_NAME = "fenghao_rebuild"
FENGHAO_RELATIVE = Path(
    "output/封浩/2445001250606_封浩_行政管理_新型城镇化推进中公共文化服务绩效考核改革研究_以宜州区铜鼓传承保护中心为例.docx"
)


@dataclass(frozen=True)
class AcceptanceCase:
    """真实样本验收案例。"""

    name: str
    group: str
    mode: str
    school_profile: str
    description: str = ""
    baseline_path: str = ""
    source_path: str = ""
    cover_metadata_file: str = ""
    instruction_text: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "name": self.name,
            "group": self.group,
            "mode": self.mode,
            "school_profile": self.school_profile,
            "description": self.description,
            "baseline_path": self.baseline_path,
            "source_path": self.source_path,
            "cover_metadata_file": self.cover_metadata_file,
            "instruction_text": self.instruction_text,
        }


def _load_case_manifest(repo_root: Path) -> Dict[str, Any]:
    manifest_path = (repo_root / CASE_MANIFEST_PATH).resolve()
    if not manifest_path.exists():
        return {}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _resolve_manifest_path(repo_root: Path, raw_path: str = "") -> str:
    text = str(raw_path or "").strip()
    if not text:
        return ""
    candidate = Path(text).expanduser()
    if candidate.is_absolute():
        return str(candidate.resolve())
    return str((repo_root / candidate).resolve())


def list_registered_cases(repo_root: Path) -> List[AcceptanceCase]:
    manifest = _load_case_manifest(repo_root)
    results: List[AcceptanceCase] = []
    for group_name in ("format_truth", "problem_cases", "revision_cases"):
        group = dict(manifest.get(group_name, {}) or {})
        for case_name, payload in group.items():
            data = dict(payload or {})
            results.append(
                AcceptanceCase(
                    name=str(case_name),
                    group=group_name,
                    mode=str(data.get("mode", "") or "").strip() or "rebuild",
                    school_profile=str(data.get("school_profile", "") or "guokai_default"),
                    description=str(data.get("description", "") or ""),
                    baseline_path=_resolve_manifest_path(repo_root, str(data.get("baseline_path", "") or "")),
                    source_path=_resolve_manifest_path(repo_root, str(data.get("source_path", "") or "")),
                    cover_metadata_file=_resolve_manifest_path(repo_root, str(data.get("cover_metadata_file", "") or "")),
                    instruction_text=str(data.get("instruction_text", "") or ""),
                )
            )
    return results


def _resolve_case_definition(repo_root: Path, case_name: str = "") -> Optional[AcceptanceCase]:
    target = str(case_name or "").strip()
    if not target:
        return None
    for case in list_registered_cases(repo_root):
        if case.name == target:
            return case
    raise FileNotFoundError(f"未在案例清单中找到真实样本案例：{target}")


def _resolve_baseline_docx(explicit_path: str = "", case: AcceptanceCase | None = None) -> Path:
    candidate_path = str(explicit_path or "").strip() or str(getattr(case, "baseline_path", "") or "").strip()
    if candidate_path:
        candidate = Path(candidate_path).expanduser().resolve()
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"未找到范文路径：{candidate}")

    matches = sorted(BASELINE_DIR.glob(BASELINE_GLOB))
    if not matches:
        raise FileNotFoundError(
            f"未找到真实范文，请确认目录 {BASELINE_DIR} 下存在 {BASELINE_GLOB}"
        )
    return matches[0].resolve()


def _resolve_source_docx(repo_root: Path, explicit_path: str = "", case: AcceptanceCase | None = None) -> Path:
    candidate_path = str(explicit_path or "").strip() or str(getattr(case, "source_path", "") or "").strip()
    if candidate_path:
        candidate = Path(candidate_path).expanduser().resolve()
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"未找到问题样本：{candidate}")

    candidate = (repo_root / FENGHAO_RELATIVE).resolve()
    if not candidate.exists():
        raise FileNotFoundError(f"未找到默认问题样本：{candidate}")
    return candidate


def _resolve_cover_metadata_file(
    repo_root: Path,
    source_path: Path,
    explicit_path: str = "",
    case: AcceptanceCase | None = None,
) -> Path | None:
    candidate_path = str(explicit_path or "").strip() or str(getattr(case, "cover_metadata_file", "") or "").strip()
    if candidate_path:
        candidate = Path(candidate_path).expanduser().resolve()
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"未找到封面覆盖元数据文件：{candidate}")

    candidates = [
        source_path.with_suffix(".cover.json"),
        (repo_root / DEFAULT_METADATA_OVERRIDE_DIR / f"{source_path.stem}.json").resolve(),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    return None


def _load_cover_metadata_payload(path: Path | None) -> Dict[str, Any]:
    if path is None or not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_instruction_text(
    *,
    inline_text: str = "",
    instruction_file: str = "",
    case: AcceptanceCase | None = None,
) -> str:
    if str(inline_text or "").strip():
        return str(inline_text).strip()
    if str(instruction_file or "").strip():
        candidate = Path(instruction_file).expanduser().resolve()
        if not candidate.exists():
            raise FileNotFoundError(f"未找到导师意见文件：{candidate}")
        return candidate.read_text(encoding="utf-8").strip()
    if case is not None and str(case.instruction_text or "").strip():
        return str(case.instruction_text).strip()
    return ""


def _default_output_path(source_path: Path, mode: str) -> Path:
    normalized_mode = str(mode or "").strip() or "rebuild"
    return source_path.with_name(f"{source_path.stem}_acceptance_{normalized_mode}.docx")


def _default_acceptance_report_path(output_path: Path) -> Path:
    return output_path.with_suffix(".acceptance.json")


def _extract_missing_cover_fields_from_error(error: Exception) -> List[str]:
    message = str(error or "").strip()
    match = re.search(r"封面必填字段缺失[:：](.+)$", message)
    if not match:
        return []
    payload = match.group(1).strip()
    return [item.strip() for item in re.split(r"[、,，]", payload) if item.strip()]


def _result_to_dict(result: Any) -> Dict[str, Any]:
    if hasattr(result, "to_dict"):
        return dict(result.to_dict() or {})
    return dict(result or {})


def _summarize_artifacts(result_dict: Mapping[str, Any]) -> Dict[str, Any]:
    artifact_paths = dict(result_dict.get("artifact_paths", {}) or {})
    existing = {key: str(value) for key, value in artifact_paths.items() if Path(str(value)).exists()}
    missing = {key: str(value) for key, value in artifact_paths.items() if not Path(str(value)).exists()}
    return {
        "passed": bool(artifact_paths) and not missing,
        "artifact_count": len(artifact_paths),
        "existing": existing,
        "missing": missing,
    }


def _extract_verification_status_map(build_result: Mapping[str, Any]) -> Dict[str, str]:
    artifact_paths = dict(build_result.get("artifact_paths", {}) or {})
    verification_path = artifact_paths.get("docx_verification_path", "")
    if verification_path and Path(verification_path).exists():
        payload = json.loads(Path(verification_path).read_text(encoding="utf-8"))
        return {
            str(item.get("name", "") or ""): str(item.get("status", "") or "")
            for item in (payload.get("checks", []) or [])
        }
    return {}


def _build_gate_summary(
    *,
    output_comparison: Mapping[str, Any],
    build_result: Mapping[str, Any],
    artifact_summary: Mapping[str, Any],
) -> Dict[str, Any]:
    verification_status = _extract_verification_status_map(build_result)
    failed_checks = [
        name
        for name, status in verification_status.items()
        if status != "PASS"
    ]
    return {
        "layout_passed": bool(output_comparison.get("passed", False)),
        "artifact_passed": bool(artifact_summary.get("passed", False)),
        "verification_passed": str(build_result.get("overall_result", "")) == "PASS",
        "style_lint_passed": bool(build_result.get("style_lint_passed", verification_status.get("style_lint_passed") == "PASS")),
        "render_validation_passed": bool(build_result.get("render_validation_passed", True)),
        "reference_recency_passed": verification_status.get("reference_recency_compliant", "PASS") == "PASS",
        "verification_failed_checks": failed_checks,
    }


def _execute_revision_case(
    *,
    source_path: Path,
    school_profile: str,
    cover_metadata_file: Path | None,
    instruction_text: str,
) -> Dict[str, Any]:
    modifier = WordModifier(str(source_path), school_profile=school_profile)
    request = RevisionRequest(
        source_docx=str(source_path),
        school_profile=school_profile,
        instruction_text=instruction_text,
        metadata=_load_cover_metadata_payload(cover_metadata_file),
    )
    modifier.apply_revision_request(request)
    return _result_to_dict(modifier.save_revision_result(request, verify=True))


def run_real_sample_acceptance(
    *,
    baseline_path: Path,
    source_path: Path,
    output_path: Path,
    school_profile: str,
    cover_metadata_file: Path | None = None,
    mode: str = "rebuild",
    case_name: str = "",
    instruction_text: str = "",
) -> Dict[str, object]:
    """执行真实样本验收，并输出结构化报告。"""
    baseline_snapshot = build_docx_layout_snapshot(baseline_path)
    source_snapshot = build_docx_layout_snapshot(source_path)
    source_comparison = compare_docx_layout_to_baseline(source_path, baseline_path)
    acceptance_report_path = _default_acceptance_report_path(output_path)
    normalized_mode = str(mode or "").strip().lower() or "rebuild"

    try:
        if normalized_mode == "revision":
            build_result = _execute_revision_case(
                source_path=source_path,
                school_profile=school_profile,
                cover_metadata_file=cover_metadata_file,
                instruction_text=instruction_text,
            )
        else:
            build_result = _result_to_dict(
                rebuild_existing_docx(
                    source_path=source_path,
                    output_path=output_path,
                    school_profile=school_profile,
                    cover_metadata_override_path=cover_metadata_file,
                )
            )
    except RuntimeError as exc:
        missing_cover_fields = _extract_missing_cover_fields_from_error(exc)
        if not missing_cover_fields:
            raise

        suggested_paths = [
            str(source_path.with_suffix(".cover.json")),
            str((Path(__file__).resolve().parent / DEFAULT_METADATA_OVERRIDE_DIR / f"{source_path.stem}.json").resolve()),
        ]
        acceptance_report = {
            "case_name": case_name,
            "mode": normalized_mode,
            "baseline_path": str(baseline_path),
            "source_path": str(source_path),
            "output_path": str(output_path),
            "school_profile": school_profile,
            "instruction_text": instruction_text,
            "cover_metadata_file": str(cover_metadata_file) if cover_metadata_file else "",
            "blocked_by_source_metadata": True,
            "missing_cover_fields": missing_cover_fields,
            "block_reason": str(exc),
            "baseline_snapshot": baseline_snapshot.to_dict(),
            "source_snapshot": source_snapshot.to_dict(),
            "source_vs_baseline": source_comparison,
            "remediation": {
                "action": "provide_cover_metadata_file",
                "suggested_paths": suggested_paths,
                "cli_example": (
                    f'python verify_real_thesis_samples.py --mode {normalized_mode} --source "{source_path}" '
                    f'--cover-metadata-file "{suggested_paths[0]}"'
                ),
            },
        }
        acceptance_report["acceptance_report_path"] = _write_acceptance_report(
            acceptance_report,
            acceptance_report_path,
        )
        return acceptance_report

    final_output_path = Path(str(build_result.get("output_path", "") or output_path)).expanduser().resolve()
    output_snapshot = build_docx_layout_snapshot(final_output_path)
    output_comparison = compare_docx_layout_to_baseline(final_output_path, baseline_path)
    artifact_summary = _summarize_artifacts(build_result)
    gate_summary = _build_gate_summary(
        output_comparison=output_comparison,
        build_result=build_result,
        artifact_summary=artifact_summary,
    )

    acceptance_report = {
        "case_name": case_name,
        "mode": normalized_mode,
        "baseline_path": str(baseline_path),
        "source_path": str(source_path),
        "output_path": str(final_output_path),
        "school_profile": school_profile,
        "instruction_text": instruction_text,
        "cover_metadata_file": str(cover_metadata_file) if cover_metadata_file else "",
        "blocked_by_source_metadata": False,
        "baseline_snapshot": baseline_snapshot.to_dict(),
        "source_snapshot": source_snapshot.to_dict(),
        "output_snapshot": output_snapshot.to_dict(),
        "source_vs_baseline": source_comparison,
        "output_vs_baseline": output_comparison,
        "artifact_summary": artifact_summary,
        "gate_summary": gate_summary,
        "build_result": build_result,
    }
    acceptance_report["acceptance_report_path"] = _write_acceptance_report(
        acceptance_report,
        acceptance_report_path,
    )
    return acceptance_report


def _write_acceptance_report(payload: Dict[str, object], report_path: Path) -> str:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(report_path)

def main() -> None:
    parser = argparse.ArgumentParser(description="使用真实国开论文样本执行端到端验收。")
    parser.add_argument("--case", default=DEFAULT_CASE_NAME, help="真实样本案例名，默认使用封浩重建案例")
    parser.add_argument("--list-cases", action="store_true", help="列出已登记的真实样本案例")
    parser.add_argument("--mode", default="", help="验收模式：rebuild 或 revision，默认跟随案例")
    parser.add_argument("--baseline", default="", help="国开范文路径，默认按案例或 F:\\Data Set 自动查找")
    parser.add_argument("--source", default="", help="问题样本路径，默认按案例查找")
    parser.add_argument("--output", default="", help="输出路径")
    parser.add_argument("--school-profile", default="", help="学校格式档案名，默认跟随案例")
    parser.add_argument("--cover-metadata-file", default="", help="封面覆盖元数据 JSON 路径")
    parser.add_argument("--instruction", default="", help="导师意见或格式修订指令")
    parser.add_argument("--instruction-file", default="", help="导师意见文本文件路径")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent
    if args.list_cases:
        for item in list_registered_cases(repo_root):
            print(
                f"{item.name}\t{item.group}\t{item.mode}\t{item.school_profile}\t{item.description}"
            )
        return

    case = _resolve_case_definition(repo_root, args.case) if str(args.case or "").strip() else None
    mode = str(args.mode or "").strip() or str(getattr(case, "mode", "") or "rebuild")
    school_profile = str(args.school_profile or "").strip() or str(getattr(case, "school_profile", "") or "guokai_default")
    baseline_path = _resolve_baseline_docx(args.baseline, case=case)
    source_path = _resolve_source_docx(repo_root, args.source, case=case)
    cover_metadata_file = _resolve_cover_metadata_file(
        repo_root,
        source_path,
        args.cover_metadata_file,
        case=case,
    )
    instruction_text = _resolve_instruction_text(
        inline_text=args.instruction,
        instruction_file=args.instruction_file,
        case=case,
    )
    output_path = (
        Path(args.output).expanduser().resolve()
        if str(args.output or "").strip()
        else _default_output_path(source_path, mode)
    )

    report = run_real_sample_acceptance(
        baseline_path=baseline_path,
        source_path=source_path,
        output_path=output_path,
        school_profile=school_profile,
        cover_metadata_file=cover_metadata_file,
        mode=mode,
        case_name=str(getattr(case, "name", "") or ""),
        instruction_text=instruction_text,
    )

    print("=" * 60)
    print("真实样本验收完成")
    print("=" * 60)
    print(f"案例: {report.get('case_name', '') or '自定义'}")
    print(f"模式: {report['mode']}")
    print(f"范文: {report['baseline_path']}")
    print(f"问题样本: {report['source_path']}")
    print(f"输出文档: {report['output_path']}")
    print(f"验收报告: {report['acceptance_report_path']}")
    print(f"封面覆盖元数据: {report.get('cover_metadata_file', '') or '未提供'}")

    if report.get("blocked_by_source_metadata"):
        print("源样本阻断: BLOCKED")
        print("缺失封面字段: " + "、".join(report.get("missing_cover_fields", []) or []))
        print("修复建议: 提供 --cover-metadata-file 指向封面补充 JSON")
        raise SystemExit(1)

    build_result = dict(report.get("build_result", {}) or {})
    gate_summary = dict(report.get("gate_summary", {}) or {})
    layout_ok = bool(gate_summary.get("layout_passed", False))
    artifact_ok = bool(gate_summary.get("artifact_passed", False))
    verifier_ok = bool(gate_summary.get("verification_passed", False))
    render_ok = bool(gate_summary.get("render_validation_passed", True))
    style_ok = bool(gate_summary.get("style_lint_passed", False))
    references_ok = bool(gate_summary.get("reference_recency_passed", False))

    print(f"原问题样本对照结果: {'PASS' if report['source_vs_baseline']['passed'] else 'FAIL'}")
    print(f"输出版式对照结果: {'PASS' if layout_ok else 'FAIL'}")
    print(f"结构化验收结果: {'PASS' if verifier_ok else 'FAIL'}")
    print(f"artifact 完整性: {'PASS' if artifact_ok else 'FAIL'}")
    print(f"渲染空白页校验: {'PASS' if render_ok else 'FAIL'}")
    print(f"正文风格校验: {'PASS' if style_ok else 'FAIL'}")
    print(f"近五年参考文献占比: {'PASS' if references_ok else 'FAIL'}")
    if gate_summary.get("verification_failed_checks"):
        print("未通过的结构化检查: " + "、".join(gate_summary["verification_failed_checks"]))

    if layout_ok and artifact_ok and verifier_ok and render_ok and style_ok and references_ok:
        return
    raise SystemExit(1)


if __name__ == "__main__":
    main()
