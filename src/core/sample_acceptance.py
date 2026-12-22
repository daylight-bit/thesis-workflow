"""
真实论文样本验收辅助工具。

用途：
1. 把国开范文提炼成可比较的版式快照。
2. 把重建/生成结果与范文做结构对照，而不是只凭肉眼检查。
3. 为真实样本验收脚本输出结构化差异报告。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence
import re

from .docx_parser import quick_parse_docx


@dataclass
class LayoutComparisonCheck:
    """单项版式比对结果。"""

    name: str
    status: str
    expected: object
    actual: object
    message: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "status": self.status,
            "expected": self.expected,
            "actual": self.actual,
            "message": self.message,
        }


@dataclass
class DocxLayoutSnapshot:
    """适合做范文对照的轻量布局快照。"""

    path: str
    section_count: int
    page_break_count: int
    toc_field_count: int
    has_toc_field: bool
    page_number_field_count: int
    page_number_start_values: List[int] = field(default_factory=list)
    has_reference_page_break_before_title: bool = False
    table_shapes: List[List[int]] = field(default_factory=list)
    front_matter_headings: List[str] = field(default_factory=list)
    heading_level_counts: Dict[int, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": self.path,
            "section_count": self.section_count,
            "page_break_count": self.page_break_count,
            "toc_field_count": self.toc_field_count,
            "has_toc_field": self.has_toc_field,
            "page_number_field_count": self.page_number_field_count,
            "page_number_start_values": self.page_number_start_values,
            "has_reference_page_break_before_title": self.has_reference_page_break_before_title,
            "table_shapes": self.table_shapes,
            "front_matter_headings": self.front_matter_headings,
            "heading_level_counts": self.heading_level_counts,
        }


def _is_body_heading(text: str) -> bool:
    normalized = str(text or "").strip()
    if not normalized:
        return False
    return bool(
        re.match(r"^(第[一二三四五六七八九十百千万零〇0-9]+章|[一二三四五六七八九十]+、|绪论|引言|前言)", normalized)
    )


def _collect_front_matter_headings(headings: Sequence[object]) -> List[str]:
    results: List[str] = []
    for heading in headings or []:
        text = str(getattr(heading, "text", "") or "").strip()
        if not text:
            continue
        if _is_body_heading(text):
            break
        if "参考文献" in text:
            continue
        results.append(text)
    return results


def build_docx_layout_snapshot(docx_path: str | Path) -> DocxLayoutSnapshot:
    """从 .docx 提取适合范文对照的版式快照。"""
    parsed = quick_parse_docx(docx_path)
    heading_level_counts: Dict[int, int] = {}
    for heading in parsed.headings:
        heading_level_counts[heading.level] = heading_level_counts.get(heading.level, 0) + 1
    table_shapes = [
        [int(table.row_count or 0), int(table.column_count or 0)]
        for table in parsed.tables or []
    ]
    return DocxLayoutSnapshot(
        path=str(Path(docx_path).expanduser().resolve()),
        section_count=int(parsed.section_count or 0),
        page_break_count=int(parsed.page_break_count or 0),
        toc_field_count=int(parsed.toc_field_count or 0),
        has_toc_field=bool(parsed.has_toc_field),
        page_number_field_count=int(parsed.page_number_field_count or 0),
        page_number_start_values=list(parsed.page_number_start_values or []),
        has_reference_page_break_before_title=bool(parsed.has_reference_page_break_before_title),
        table_shapes=table_shapes,
        front_matter_headings=_collect_front_matter_headings(parsed.headings),
        heading_level_counts=heading_level_counts,
    )


def compare_docx_layout_to_baseline(
    candidate_docx: str | Path,
    baseline_docx: str | Path,
    *,
    toc_field_tolerance: int = 6,
    page_number_field_tolerance: int = 6,
) -> Dict[str, object]:
    """把候选文档与范文做结构化版式比对。"""
    baseline = build_docx_layout_snapshot(baseline_docx)
    candidate = build_docx_layout_snapshot(candidate_docx)
    return compare_layout_snapshots(
        candidate,
        baseline,
        toc_field_tolerance=toc_field_tolerance,
        page_number_field_tolerance=page_number_field_tolerance,
    )


def compare_layout_snapshots(
    candidate: DocxLayoutSnapshot,
    baseline: DocxLayoutSnapshot,
    *,
    toc_field_tolerance: int = 6,
    page_number_field_tolerance: int = 6,
) -> Dict[str, object]:
    """使用两个快照对象执行结构化版式比对。"""
    checks: List[LayoutComparisonCheck] = []

    def add_check(
        name: str,
        passed: bool,
        expected: object,
        actual: object,
        message: str,
    ) -> None:
        checks.append(
            LayoutComparisonCheck(
                name=name,
                status="PASS" if passed else "FAIL",
                expected=expected,
                actual=actual,
                message=message,
            )
        )

    add_check(
        "cover_table_shape",
        candidate.table_shapes[:1] == baseline.table_shapes[:1],
        baseline.table_shapes[:1],
        candidate.table_shapes[:1],
        "封面表格形状应与范文一致。",
    )
    add_check(
        "front_matter_headings",
        candidate.front_matter_headings[:2] == baseline.front_matter_headings[:2],
        baseline.front_matter_headings[:2],
        candidate.front_matter_headings[:2],
        "前置页标题顺序应与范文保持一致。",
    )
    add_check(
        "section_count",
        candidate.section_count == baseline.section_count,
        baseline.section_count,
        candidate.section_count,
        "分节数量应与范文一致。",
    )
    add_check(
        "page_break_count",
        candidate.page_break_count == baseline.page_break_count,
        baseline.page_break_count,
        candidate.page_break_count,
        "分页控制数量应与范文一致。",
    )
    add_check(
        "page_number_start_values",
        candidate.page_number_start_values == baseline.page_number_start_values,
        baseline.page_number_start_values,
        candidate.page_number_start_values,
        "页码起始值应与范文一致。",
    )
    add_check(
        "toc_auto_field",
        candidate.has_toc_field == baseline.has_toc_field == True,
        True,
        candidate.has_toc_field,
        "必须保留自动目录域。",
    )
    add_check(
        "toc_field_count_reasonable",
        candidate.has_toc_field
        and candidate.toc_field_count >= max(1, int(baseline.toc_field_count * 0.5))
        and (
            baseline.toc_field_count <= 0
            or abs(candidate.toc_field_count - baseline.toc_field_count) <= toc_field_tolerance
            or candidate.toc_field_count <= baseline.toc_field_count
        ),
        baseline.toc_field_count,
        candidate.toc_field_count,
        "目录域数量应保持在合理区间，避免因 Word/WPS 域拆分差异误判。",
    )
    add_check(
        "page_number_field_count_reasonable",
        candidate.page_number_field_count > 0
        and abs(candidate.page_number_field_count - baseline.page_number_field_count) <= page_number_field_tolerance,
        baseline.page_number_field_count,
        candidate.page_number_field_count,
        "页码域数量应接近范文范围。",
    )
    add_check(
        "reference_section_new_page",
        candidate.has_reference_page_break_before_title == baseline.has_reference_page_break_before_title,
        baseline.has_reference_page_break_before_title,
        candidate.has_reference_page_break_before_title,
        "参考文献必须和范文一样另起一页。",
    )

    passed = all(item.status == "PASS" for item in checks)
    return {
        "passed": passed,
        "baseline": baseline.to_dict(),
        "candidate": candidate.to_dict(),
        "checks": [item.to_dict() for item in checks],
    }
