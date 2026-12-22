from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

"""真实样本版式对照辅助逻辑测试。"""

from src.core.sample_acceptance import DocxLayoutSnapshot, compare_layout_snapshots


def _baseline_snapshot() -> DocxLayoutSnapshot:
    return DocxLayoutSnapshot(
        path="baseline.docx",
        section_count=3,
        page_break_count=2,
        toc_field_count=57,
        has_toc_field=True,
        page_number_field_count=32,
        page_number_start_values=[1, 1],
        has_reference_page_break_before_title=True,
        table_shapes=[[2, 6]],
        front_matter_headings=["目 录", "摘 要"],
        heading_level_counts={1: 8, 2: 20, 3: 4},
    )


def test_compare_layout_snapshots_flags_reference_page_issue() -> None:
    baseline = _baseline_snapshot()
    candidate = DocxLayoutSnapshot(
        path="candidate.docx",
        section_count=3,
        page_break_count=1,
        toc_field_count=58,
        has_toc_field=True,
        page_number_field_count=32,
        page_number_start_values=[1, 1],
        has_reference_page_break_before_title=False,
        table_shapes=[[2, 6]],
        front_matter_headings=["目 录", "摘 要"],
        heading_level_counts={1: 8, 2: 20, 3: 4},
    )

    report = compare_layout_snapshots(candidate, baseline)
    status_map = {item["name"]: item["status"] for item in report["checks"]}
    assert report["passed"] is False
    assert status_map["page_break_count"] == "FAIL"
    assert status_map["reference_section_new_page"] == "FAIL"


def test_compare_layout_snapshots_accepts_close_field_counts() -> None:
    baseline = _baseline_snapshot()
    candidate = DocxLayoutSnapshot(
        path="candidate_pass.docx",
        section_count=3,
        page_break_count=2,
        toc_field_count=59,
        has_toc_field=True,
        page_number_field_count=30,
        page_number_start_values=[1, 1],
        has_reference_page_break_before_title=True,
        table_shapes=[[2, 6]],
        front_matter_headings=["目 录", "摘 要"],
        heading_level_counts={1: 8, 2: 20, 3: 4},
    )

    report = compare_layout_snapshots(candidate, baseline)
    assert report["passed"] is True


def test_compare_layout_snapshots_accepts_lower_toc_field_count_from_wps() -> None:
    baseline = _baseline_snapshot()
    candidate = DocxLayoutSnapshot(
        path="candidate_wps.docx",
        section_count=3,
        page_break_count=2,
        toc_field_count=30,
        has_toc_field=True,
        page_number_field_count=32,
        page_number_start_values=[1, 1],
        has_reference_page_break_before_title=True,
        table_shapes=[[2, 6]],
        front_matter_headings=["目 录", "摘 要"],
        heading_level_counts={1: 8, 2: 20, 3: 4},
    )

    report = compare_layout_snapshots(candidate, baseline)
    status_map = {item["name"]: item["status"] for item in report["checks"]}
    assert status_map["toc_field_count_reasonable"] == "PASS"


if __name__ == "__main__":
    test_compare_layout_snapshots_flags_reference_page_issue()
    test_compare_layout_snapshots_accepts_close_field_counts()
    test_compare_layout_snapshots_accepts_lower_toc_field_count_from_wps()
    print("test_real_sample_acceptance: PASS")

