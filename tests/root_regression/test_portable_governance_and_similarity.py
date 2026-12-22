"""可移植治理包与合规相似度审计回归。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from _bootstrap import ensure_repo_root_on_path

ROOT = ensure_repo_root_on_path()

from src.core.portable_governance import (
    build_governance_snapshot,
    build_privacy_safe_experience_patch,
    collect_private_identity_tokens,
    validate_governance_snapshot,
    validate_portable_tree,
)
from src.core.quality_issue_registry import record_quality_issue, validate_and_promote_issue
from src.core.similarity_audit import (
    SimilarityAuditError,
    audit_similarity,
    build_paragraph_signatures,
    build_rewrite_safety_report,
    require_similarity_audit,
)
from src.tools.build_portable_package import build_portable_package


def _paragraph(seed: str) -> str:
    return (seed + "基层公共服务协同需要明确部门责任、事项流转、信息共享、问题反馈和结果复核。"
            "如果责任边界不清，群众诉求会在不同环节重复流转，影响政策落实的可追溯性和及时性。")


def test_governance_snapshot_detects_template_change() -> None:
    snapshot = build_governance_snapshot(repo_root=ROOT)
    assert validate_governance_snapshot(snapshot, repo_root=ROOT)["passed"] is True
    tampered = dict(snapshot)
    tampered["required_template_hashes"] = {"templates/guokaida_template.docx": "tampered"}
    assert validate_governance_snapshot(tampered, repo_root=ROOT)["passed"] is False


def test_portable_package_contains_no_runtime_or_private_data() -> None:
    with TemporaryDirectory(prefix="portable_governance_") as temp_dir:
        result = build_portable_package(source_root=ROOT, destination=temp_dir)
        package_dir = Path(str(result["package_dir"]))
        assert package_dir.exists()
        assert Path(str(result["zip_path"])).exists()
        assert not (package_dir / "output").exists()
        assert not (package_dir / "data").exists()
        assert not (package_dir / "private_state").exists()
        assert validate_portable_tree(package_dir)["passed"] is True
        identity = json.loads((package_dir / "config" / "proposal_identity_profiles.json").read_text(encoding="utf-8"))
        assert identity["teachers"] == {}
        assert identity["student_assignments"] == []
        assert identity["approved_format_baselines"] == []
        assert "F:\\CodexData" not in (package_dir / "docs" / "CODEX_START_HERE.md").read_text(encoding="utf-8")
        assert not (package_dir / "desktop-monitor" / "log").exists()
        assert (package_dir / "requirements-test.txt").exists()
        assert (package_dir / "scripts" / "run_project_tests.ps1").exists()
        assert (package_dir / "src" / "core" / "local_chart_generator.py").exists()
        assert not (package_dir / "src" / "core" / "gemini_chart_generator.py").exists()
        portable_manifest = json.loads((package_dir / "PORTABLE_MANIFEST.json").read_text(encoding="utf-8"))
        assert portable_manifest["privacy"]["contains_student_data"] is False
        assert portable_manifest["privacy"]["content_scan_passed"] is True
        assert portable_manifest["supported_majors"]["formal_major_count"] == 9
        assert portable_manifest["supported_majors"]["all_required_rule_packs_present"] is True
        support_report = json.loads((package_dir / "SUPPORTED_MAJORS_REPORT.json").read_text(encoding="utf-8"))
        assert support_report["passed"] is True
        assert {item["display_name"] for item in support_report["supported_majors"]} >= {
            "行政管理", "护理学", "计算机科学与技术", "法学", "汉语言文学（师范方向）", "水利水电工程"
        }


def test_portable_content_scan_blocks_identity_credentials_and_private_databases() -> None:
    tokens = collect_private_identity_tokens(ROOT) or ["隐私" + "测试学生"]
    with TemporaryDirectory(prefix="portable_privacy_scan_") as temp_dir:
        root = Path(temp_dir)
        (root / "notes.md").write_text(f"学生：{tokens[0]}", encoding="utf-8")
        credential_payload = '{"' + "pass" + 'word":"' + "real-" + 'secret-value"}'
        student_id = "1234567" + "890123"
        (root / "accounts.json").write_text(credential_payload, encoding="utf-8")
        (root / "student.txt").write_text("账号：" + student_id, encoding="utf-8")
        (root / "monitor.sqlite").write_bytes(b"private")
        report = validate_portable_tree(root, sensitive_values=tokens)
        assert report["passed"] is False
        joined = "\n".join(report["violations"])
        assert "private_identity_token" in joined
        assert "non_placeholder_credential" in joined
        assert "13_digit_student_id" in joined
        assert "private_database" in joined


def test_exported_experience_patch_removes_user_report_and_paths() -> None:
    with TemporaryDirectory(prefix="portable_patch_") as temp_dir:
        issue = record_quality_issue(
            user_report="某学生 Word 的封面有问题。",
            evidence_paths=[r"F:\private\student.docx"],
            affected_file="proposal.docx",
            location="封面",
            root_cause="模板字段未验收。",
            impact_scope="school",
            task_id="student-a",
            registry_dir=temp_dir,
        )
        promoted = validate_and_promote_issue(
            issue["issue_id"],
            document_fix={"passed": True, "structure_passed": True, "render_passed": True},
            project_fix={"paths": ["src/core/proposal_verifier.py"]},
            regression={"failed_before": True, "passed_after": True, "tests": ["test_cover"], "normal_cases_replayed": ["normal"]},
            target_scope="task",
            registry_dir=temp_dir,
        )
        patch = build_privacy_safe_experience_patch(promoted)
        serialized = json.dumps(patch, ensure_ascii=False)
        assert "某学生" not in serialized
        assert "F:\\private" not in serialized
        assert patch["requires_maintainer_review"] is True


def test_similarity_audit_blocks_reused_paragraph_but_skips_law_title() -> None:
    repeated = _paragraph("第一段：")
    report = audit_similarity(body_text=repeated + "\n\n" + repeated)
    assert report["requires_rewrite_confirmation"] is True
    try:
        require_similarity_audit(report)
    except SimilarityAuditError:
        pass
    else:
        raise AssertionError("重复段落未确认时必须阻断")

    law = "《中华人民共和国农产品质量安全法》规定了农产品质量安全管理的基本制度。"
    law_report = audit_similarity(body_text=law + "\n\n" + law)
    assert law_report["high_risk_count"] == 0


def test_similarity_audit_compares_private_signatures_and_protects_facts() -> None:
    original = _paragraph("历史稿：")
    registry = [{
        "registry_id": "old-record",
        "student_name": "历史学生",
        "title": "历史论文",
        "body_similarity_signatures": build_paragraph_signatures(original),
        "body_paragraph_fingerprints": [],
    }]
    report = audit_similarity(body_text=original, registry_records=registry)
    assert report["high_risk_count"] == 1
    assert report["matches"][0]["scope"] == "approved_registry"

    safe = build_rewrite_safety_report(
        original_text="2026年依据《中华人民共和国农产品质量安全法》完成核验[1]。",
        revised_text="依据《中华人民共和国农产品质量安全法》，于2026年完成核验[1]。",
    )
    unsafe = build_rewrite_safety_report(
        original_text="2026年完成核验[1]。",
        revised_text="2025年完成核验[2]。",
    )
    assert safe["passed"] is True
    assert unsafe["passed"] is False
