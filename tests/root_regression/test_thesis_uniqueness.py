from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.thesis_uniqueness import (
    ThesisUniquenessError,
    append_approved_thesis_record,
    audit_batch_uniqueness,
    build_approval_report,
    extract_outline_headings,
    load_approved_thesis_registry,
)


BODY_MARKDOWN = """# 摘要
摘要内容

# 绪论
正文内容

## 研究背景
正文内容

# 现状与问题分析
正文内容

## 数字政务协同不足
正文内容

# 对策建议
正文内容

# 结论
正文内容

# 参考文献
[1] 文献
"""


def _approval(title: str, headings: list[str]) -> dict[str, object]:
    return {
        "approved_title": title,
        "approved_outline": headings,
        "confirmed_at": "2026-07-19T10:00:00+08:00",
        "confirmation_note": "用户在聊天中确认该题目和该版大纲。",
    }


def test_outline_extract_excludes_front_and_back_matter() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    assert headings == [
        "1:绪论",
        "2:研究背景",
        "1:现状与问题分析",
        "2:数字政务协同不足",
        "1:对策建议",
        "1:结论",
    ]


def test_approval_requires_exact_confirmed_title_and_outline() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    report = build_approval_report(
        metadata={"approval": _approval("广西县域政务服务协同优化研究", headings)},
        thesis_title="广西县域政务服务协同优化研究",
        outline_headings=headings,
    )
    assert report["approved"] is True

    try:
        build_approval_report(
            metadata={"approval": _approval("另一论文题目", headings)},
            thesis_title="广西县域政务服务协同优化研究",
            outline_headings=headings,
        )
    except ThesisUniquenessError as exc:
        assert "题目" in str(exc)
    else:
        raise AssertionError("题目不一致必须阻断")


def test_batch_audit_blocks_similar_title() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    existing = [{
        "registry_id": "old",
        "student_name": "甲",
        "major": "行政管理",
        "title": "数字政府背景下广西县域政务服务协同优化研究",
        "outline_headings": headings,
        "evidence_urls": ["www.gxzf.gov.cn/a"],
    }]
    report = audit_batch_uniqueness(
        thesis_title="数字政府背景下广西县域政务服务协同优化研究——以A县为例",
        major="行政管理",
        outline_headings=headings,
        source_evidence=[{"url": "https://www.gxzf.gov.cn/a"}],
        registry_records=existing,
    )
    assert report["passed"] is False
    assert report["blockers"][0]["reason"] == "title_similarity"


def test_batch_audit_allows_shared_framework_with_distinct_case_and_evidence() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    existing = [{
        "registry_id": "old",
        "student_name": "甲",
        "major": "行政管理",
        "title": "广西甲市社区网格化治理协同机制研究",
        "outline_headings": headings,
        "evidence_urls": ["www.example.gov.cn/a", "www.example.gov.cn/b"],
    }]
    report = audit_batch_uniqueness(
        thesis_title="广西乙市老旧小区物业治理协同机制研究",
        major="行政管理",
        outline_headings=headings,
        source_evidence=[{"url": "https://www.other.gov.cn/c"}],
        registry_records=existing,
    )
    assert report["passed"] is True


def test_batch_audit_excludes_same_student_but_not_same_name_with_different_id() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    existing = [{
        "registry_id": "old",
        "student_name": "甲",
        "student_id": "20260001",
        "major": "行政管理",
        "title": "数字政府背景下广西县域政务服务协同优化研究",
        "outline_headings": headings,
        "evidence_urls": ["www.gxzf.gov.cn/a"],
    }]
    same_student = audit_batch_uniqueness(
        thesis_title=existing[0]["title"],
        major="行政管理",
        outline_headings=headings,
        source_evidence=[{"url": "https://www.gxzf.gov.cn/a"}],
        registry_records=existing,
        student_name="甲",
        student_id="20260001",
    )
    assert same_student["passed"] is True
    assert same_student["compared_record_count"] == 0

    different_student = audit_batch_uniqueness(
        thesis_title=existing[0]["title"],
        major="行政管理",
        outline_headings=headings,
        source_evidence=[{"url": "https://www.gxzf.gov.cn/a"}],
        registry_records=existing,
        student_name="甲",
        student_id="20260002",
    )
    assert different_student["passed"] is False


def test_batch_audit_blocks_reused_long_body_paragraphs_even_when_title_differs() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    reused = "基层政务服务协同机制的运行基础需要由事项流转、数据共享、责任衔接和群众反馈共同构成闭环，任何一个环节长期缺位都会使跨部门协同停留在形式层面。"
    first = append_approved_thesis_record
    existing = [{
        "registry_id": "old",
        "student_name": "甲",
        "major": "行政管理",
        "title": "广西县域政务服务协同机制研究",
        "outline_headings": headings,
        "evidence_urls": ["www.example.gov.cn/a"],
        "body_paragraph_fingerprints": [],
    }]
    # 使用真实登记函数生成的指纹格式，避免测试依赖内部哈希实现。
    with TemporaryDirectory(prefix="body_overlap_registry_") as temp_dir:
        registry = Path(temp_dir) / "registry.json"
        approval = build_approval_report(
            metadata={"approval": _approval("广西县域政务服务协同机制研究", headings)},
            thesis_title="广西县域政务服务协同机制研究",
            outline_headings=headings,
        )
        first(
            thesis_title="广西县域政务服务协同机制研究",
            major="行政管理",
            student_name="甲",
            output_path=Path(temp_dir) / "old.docx",
            approval_report=approval,
            source_evidence=[{"url": "https://www.example.gov.cn/a"}],
            body_text=reused,
            registry_file=registry,
        )
        report = audit_batch_uniqueness(
            thesis_title="广西公共服务数字化转型研究",
            major="行政管理",
            outline_headings=["1:绪论", "1:分析框架", "1:结论"],
            source_evidence=[{"url": "https://www.other.gov.cn/b"}],
            body_text=reused,
            registry_records=load_approved_thesis_registry(registry),
        )
    assert report["passed"] is False
    assert report["blockers"][0]["reason"] == "body_paragraph_similarity"


def test_registry_only_records_completed_production_output() -> None:
    headings = extract_outline_headings(BODY_MARKDOWN)
    approval = build_approval_report(
        metadata={"approval": _approval("广西县域政务服务协同优化研究", headings)},
        thesis_title="广西县域政务服务协同优化研究",
        outline_headings=headings,
    )
    with TemporaryDirectory(prefix="thesis_registry_") as temp_dir:
        registry = Path(temp_dir) / "registry.json"
        result = append_approved_thesis_record(
            thesis_title="广西县域政务服务协同优化研究",
            major="行政管理",
            student_name="甲",
            student_id="20260001",
            output_path=Path(temp_dir) / "final.docx",
            approval_report=approval,
            source_evidence=[{"url": "https://www.example.gov.cn/a"}],
            registry_file=registry,
        )
        assert result["registered"] is True
        records = load_approved_thesis_registry(registry)
        assert len(records) == 1
        assert records[0]["outline_headings"] == headings
        assert records[0]["student_id"] == "20260001"

        updated = append_approved_thesis_record(
            thesis_title="广西县域政务服务协同优化研究",
            major="行政管理",
            student_name="甲",
            student_id="20260001",
            output_path=Path(temp_dir) / "final.docx",
            approval_report=approval,
            source_evidence=[{"url": "https://www.example.gov.cn/updated"}],
            registry_file=registry,
        )
        assert updated["registered"] is True
        assert updated["updated"] is True
        records = load_approved_thesis_registry(registry)
        assert len(records) == 1
        assert records[0]["evidence_urls"] == ["www.example.gov.cn/updated"]


if __name__ == "__main__":
    test_outline_extract_excludes_front_and_back_matter()
    test_approval_requires_exact_confirmed_title_and_outline()
    test_batch_audit_blocks_similar_title()
    test_batch_audit_allows_shared_framework_with_distinct_case_and_evidence()
    test_batch_audit_excludes_same_student_but_not_same_name_with_different_id()
    test_registry_only_records_completed_production_output()
    print("test_thesis_uniqueness: PASS")
