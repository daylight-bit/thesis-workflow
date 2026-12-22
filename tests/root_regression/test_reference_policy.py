"""同一法律或政策拆分计数的无依赖回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.reference_policy import (
    audit_reference_diversity,
    canonical_policy_document_title,
    find_split_policy_documents,
)


def test_law_clause_titles_share_one_document_key() -> None:
    first = canonical_policy_document_title("中华人民共和国农产品质量安全法：生产记录条款")
    second = canonical_policy_document_title("中华人民共和国农产品质量安全法：承诺达标合格证条款")
    assert first == second == "中华人民共和国农产品质量安全法"


def test_split_law_is_detected_even_when_urls_differ() -> None:
    records = [
        {"title": "中华人民共和国农产品质量安全法：生产记录条款", "reference_numbers": [1]},
        {"title": "中华人民共和国农产品质量安全法：收购条款", "reference_numbers": [2]},
        {"title": "隆安县高标准农田建设实施方案", "reference_numbers": [3]},
    ]
    assert find_split_policy_documents(records) == {"中华人民共和国农产品质量安全法": [1, 2]}


def test_reference_diversity_rejects_same_bureau_reply_padding() -> None:
    records = [
        {
            "title": f"南宁市农业农村局关于市十五届人大七次会议第DH{index:03d}号代表建议的答复",
            "issuer": "南宁市农业农村局",
            "source_kind": "建议答复",
            "reference_numbers": [index],
        }
        for index in range(1, 7)
    ]
    report = audit_reference_diversity(
        records,
        reference_lines=[f"[{index}] 南宁市农业农村局. 建议答复[EB/OL]. 2026." for index in range(1, 7)],
        policy={
            "min_distinct_issuers": 3,
            "max_same_issuer_references": 3,
            "max_representative_reply_references": 2,
            "max_same_publication_year_references": 5,
            "min_academic_reference_count": 1,
        },
    )
    assert report["passed"] is False
    assert any("同一发布主体" in item for item in report["failures"])
    assert any("建议答复" in item for item in report["failures"])


def test_reference_diversity_accepts_mixed_evidence_structure() -> None:
    records = [
        {"title": "隆安县高标准农田项目公示", "issuer": "隆安县农业农村局", "source_kind": "本地项目资料", "reference_numbers": [1]},
        {"title": "南宁市高标准农田工程设施管护办法", "issuer": "南宁市农业农村局", "source_kind": "政策文件", "reference_numbers": [2]},
        {"title": "广西高标准农田建设实施办法", "issuer": "广西壮族自治区农业农村厅", "source_kind": "政策文件", "reference_numbers": [3]},
        {"title": "中华人民共和国粮食安全保障法", "issuer": "全国人民代表大会常务委员会", "source_kind": "法律", "reference_numbers": [4]},
        {"title": "高标准农田建后管护协同研究", "issuer": "中国农村经济", "source_kind": "学术期刊", "reference_numbers": [5]},
        {"title": "农田设施长效管护机制研究", "issuer": "农业经济问题", "source_kind": "学术期刊", "reference_numbers": [6]},
    ]
    report = audit_reference_diversity(
        records,
        reference_lines=[
            "[1] 隆安县农业农村局. 隆安县高标准农田项目公示[EB/OL]. 2024.",
            "[2] 南宁市农业农村局. 南宁市高标准农田工程设施管护办法[EB/OL]. 2024.",
            "[3] 广西壮族自治区农业农村厅. 广西高标准农田建设实施办法[EB/OL]. 2023.",
            "[4] 全国人民代表大会常务委员会. 中华人民共和国粮食安全保障法[Z]. 2023.",
            "[5] 张三. 高标准农田建后管护协同研究[J]. 中国农村经济, 2024(2): 1-10.",
            "[6] 李四. 农田设施长效管护机制研究[J]. 农业经济问题, 2025(3): 1-10.",
        ],
        policy={
            "min_distinct_issuers": 5,
            "max_same_issuer_references": 3,
            "max_representative_reply_references": 2,
            "max_same_publication_year_references": 3,
            "min_academic_reference_count": 2,
        },
    )
    assert report["passed"] is True


if __name__ == "__main__":
    test_law_clause_titles_share_one_document_key()
    test_split_law_is_detected_even_when_urls_differ()
    test_reference_diversity_rejects_same_bureau_reply_padding()
    test_reference_diversity_accepts_mixed_evidence_structure()
    print("test_reference_policy: PASS")
