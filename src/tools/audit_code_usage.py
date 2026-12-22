"""审计项目代码的静态、动态入口和发布清单引用。

该工具只生成审计报告，不删除、移动或修改被审计代码。
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any


DEFAULT_PATTERNS = (
    "src/tools/export_governance_patch.py",
    "src/tools/fix_thesis_state.py",
    "src/tools/rebuild_existing_thesis_docx.py",
    "src/tools/review_cross_major_samples.py",
    "src/tools/run_long_render_regressions.py",
    "src/tools/run_offline_quality_regressions.py",
    "src/tools/apply_wang_shuhang_feedback.py",
    "scripts/chaozhou_preserve_layout_final.py",
    "scripts/final_chaozhou_safe_revision.py",
    "scripts/natural_similarity_reduction_pass.py",
    "scripts/revise_nursing_proposals_from_advisor_20260818.py",
    "scripts/revise_nursing_proposals_from_advisor_20260822.py",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _text_files(root: Path) -> list[Path]:
    excluded = {"output", "release", "_archive", "archive", "audits", "__pycache__", ".git", "node_modules"}
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and not excluded.intersection(path.relative_to(root).parts)
        and path.suffix.lower() in {".py", ".ps1", ".md", ".json", ".yaml", ".yml", ".toml"}
    )


def _ast_hits(path: Path, needle: str) -> list[str]:
    if path.suffix.lower() != ".py":
        return []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [f"{node.module or ''}.{item.name}" for item in node.names]
        else:
            continue
        if any(needle in name for name in names):
            hits.append(f"line:{getattr(node, 'lineno', 0)}:{'|'.join(names)}")
    return hits


def audit(root: str | Path, patterns: tuple[str, ...] = DEFAULT_PATTERNS) -> dict[str, Any]:
    project_root = Path(root).expanduser().resolve()
    files = _text_files(project_root)
    reports: list[dict[str, Any]] = []
    for relative in patterns:
        target = project_root / relative
        if not target.exists():
            reports.append({"path": relative, "exists": False, "classification": "missing"})
            continue
        stem = target.stem
        text_hits: list[dict[str, Any]] = []
        ast_hits: list[dict[str, Any]] = []
        for path in files:
            if path.resolve() in {target.resolve(), Path(__file__).resolve()}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if relative in text or stem in text:
                text_hits.append({"path": path.relative_to(project_root).as_posix(), "kind": "text"})
            for hit in _ast_hits(path, stem):
                ast_hits.append({"path": path.relative_to(project_root).as_posix(), "kind": "ast", "detail": hit})
        release_hits = [item for item in text_hits if item["path"].startswith("release/")]
        test_hits = [item for item in text_hits if item["path"].startswith("tests/")]
        dynamic_signals = [
            item for item in text_hits
            if any(token in Path(item["path"]).name.lower() for token in ("manifest", "config", "workflow", "runner", "launcher"))
        ]
        classification = "candidate_for_deletion"
        if ast_hits or test_hits or release_hits or dynamic_signals:
            classification = "retain_or_migrate"
        elif text_hits:
            classification = "archive_then_review"
        reports.append(
            {
                "path": relative,
                "exists": True,
                "sha256": _sha256(target),
                "size_bytes": target.stat().st_size,
                "static_text_hits": text_hits,
                "ast_import_hits": ast_hits,
                "release_manifest_hits": release_hits,
                "test_hits": test_hits,
                "dynamic_reference_signals": dynamic_signals,
                "classification": classification,
            }
        )
    return {
        "schema_version": "1.0",
        "project_root": str(project_root),
        "scope": "src、scripts、tests、docs、config（排除 output/release/archive）",
        "reports": reports,
        "deletion_policy": "仅当静态、AST、动态信号、测试、发布清单和历史复现需求全部确认无引用后，才允许人工确认删除。",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="审计论文项目旧代码引用，不执行删除或移动")
    parser.add_argument("--root", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = audit(args.root)
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output), "items": len(report["reports"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
