"""交付目录组织规则回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory
import json

from src.core.output_organization import (
    artifact_directory_for_output,
    build_delivery_filename,
    get_project_paths,
    normalize_student_folder_name,
    route_output_path_to_student_dir,
    publish_submission_copy,
    publish_official_proposal,
    sync_published_thesis_evidence,
)
from src.core.publication_evidence import formal_publication_session


def test_normalize_student_folder_name_keeps_readable_name() -> None:
    assert normalize_student_folder_name(" 岳  河川 ") == "岳 河川"
    assert normalize_student_folder_name('岳河川:论文') == "岳河川_论文"


def test_artifacts_are_grouped_under_hidden_artifacts_root() -> None:
    with TemporaryDirectory(prefix="output_organization_") as temp_dir:
        output_path = Path(temp_dir) / "岳河川" / "行政管理论文.docx"
        artifact_dir = artifact_directory_for_output(output_path)
        assert artifact_dir == output_path.parent / "_artifacts" / "行政管理论文"
        assert artifact_dir.exists()


def test_root_output_file_is_routed_to_student_folder() -> None:
    output_root = get_project_paths().output_dir.resolve()
    routed = route_output_path_to_student_dir(output_root / "行政管理论文.docx", "岳河川")
    assert routed == output_root / "岳河川" / "行政管理论文.docx"


def test_delivery_filename_keeps_full_title_and_document_kind() -> None:
    arguments = {
        "student_id": "2545001202074",
        "student_name": "岳河川",
        "major": "行政管理",
        "thesis_title": "乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例",
    }
    filename = build_delivery_filename(
        **arguments,
        document_label="论文",
    )
    assert filename == "2545001202074_岳河川_行政管理_乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例（正文）.docx"
    proposal_filename = build_delivery_filename(**arguments, document_label="开题报告")
    assert proposal_filename == "2545001202074_岳河川_行政管理_乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例（开题报告）.docx"


def test_published_thesis_reports_bind_to_delivery_word() -> None:
    with TemporaryDirectory(prefix="submission_evidence_") as temp_dir:
        root = Path(temp_dir)
        source = root / "candidate.docx"
        target = root / "正式论文.docx"
        source.write_bytes(b"verified-word")
        target.write_bytes(source.read_bytes())
        source_dir = artifact_directory_for_output(source)
        for name, report in {
            "docx_verification.json": {"overall_result": "PASS", "thesis_path": str(source)},
            "quality_gate_report.json": {"delivery_status": "final_eligible", "output_path": str(source)},
            "delivery_gate_report.json": {"delivery_status": "formal_eligible", "source_docx": str(source)},
            "run_summary.json": {"output": {"thesis_path": str(source)}},
        }.items():
            (source_dir / name).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        paths = sync_published_thesis_evidence(source, target)
        reports = {name: json.loads(Path(path).read_text(encoding="utf-8")) for name, path in paths.items()}
        assert reports["docx_verification.json"]["thesis_path"] == str(target)
        assert reports["quality_gate_report.json"]["output_path"] == str(target)
        assert reports["delivery_gate_report.json"]["source_docx"] == str(target)
        assert reports["run_summary.json"]["output"]["thesis_path"] == str(target)
        target.write_bytes(b"changed")
        try:
            sync_published_thesis_evidence(source, target)
        except RuntimeError:
            pass
        else:
            raise AssertionError("交付 Word 发生变化时必须阻断报告绑定")


def test_production_publication_keeps_one_visible_submission_word() -> None:
    with TemporaryDirectory(prefix="submission_publication_") as temp_dir:
        student_dir = Path(temp_dir) / "岳河川"
        student_dir.mkdir(parents=True)
        final = student_dir / "生成终稿.docx"
        old = student_dir / "历史修订版.docx"
        approved_proposal = student_dir / "已通过开题报告.docx"
        final.write_bytes(b"final")
        old.write_bytes(b"old")
        approved_proposal.write_bytes(b"proposal")
        source_artifacts = artifact_directory_for_output(final)
        (source_artifacts / "quality_gate_report.json").write_text('{"delivery_status":"final_eligible"}', encoding="utf-8")
        with formal_publication_session():
            published, report = publish_submission_copy(
                final,
                production=True,
                delivery_dir=student_dir,
                student_id="2545001202074",
                student_name="岳河川",
                major="行政管理",
                thesis_title="乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例",
            )
        assert report["published"] is True
        assert published.name == "2545001202074_岳河川_行政管理_乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例（正文）.docx"
        assert published.read_bytes() == b"final"
        assert not old.exists()
        assert (student_dir / "_history" / old.name).exists()
        assert approved_proposal.exists()
        assert approved_proposal.read_bytes() == b"proposal"
        copied_quality = student_dir / "_artifacts" / published.stem / "quality_gate_report.json"
        assert copied_quality.exists()


def test_external_staging_file_is_published_to_project_student_folder(monkeypatch) -> None:
    """正式发布不得把外部暂存目录误当成学生交付目录。"""
    with TemporaryDirectory(prefix="external_staging_") as temp_dir:
        root = Path(temp_dir)
        output_root = root / "project" / "output"
        staging = root / "staging"
        staging.mkdir(parents=True)
        source = staging / "生成终稿.docx"
        source.write_bytes(b"verified-final")
        source_artifacts = artifact_directory_for_output(source)
        (source_artifacts / "quality_gate_report.json").write_text(
            '{"delivery_status":"final_eligible"}',
            encoding="utf-8",
        )

        class Paths:
            output_dir = output_root

        monkeypatch.setattr("src.core.output_organization.get_project_paths", lambda: Paths())
        with formal_publication_session():
            published, report = publish_submission_copy(
                source,
                production=True,
                student_id="2445001250595",
                student_name="潘涵",
                major="会计学",
                thesis_title="广西柳工机械股份有限公司存货核算与管理问题研究",
            )

        assert report["published"] is True
        assert published.parent == output_root / "潘涵"
        assert published.read_bytes() == b"verified-final"
        assert source.exists()


def test_guokai_production_publication_requires_task_contract_artifacts() -> None:
    with TemporaryDirectory(prefix="submission_contract_gate_") as temp_dir:
        final = Path(temp_dir) / "生成终稿.docx"
        final.write_bytes(b"final")
        source_artifacts = artifact_directory_for_output(final)
        (source_artifacts / "quality_gate_report.json").write_text(
            json.dumps(
                {
                    "delivery_status": "quality_gate_passed_pending_publication",
                    "rule_pack": {"profile_name": "guokai_guangxi_administration_undergrad"},
                    "task_contract_validation": {"passed": True},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        try:
            with formal_publication_session():
                publish_submission_copy(
                    final,
                    production=True,
                    student_id="2545001202074",
                    student_name="岳河川",
                    major="行政管理",
                    thesis_title="乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例",
                )
        except RuntimeError as exc:
            assert "任务合同验收证据" in str(exc)
            return
        raise AssertionError("国开广西行政管理终稿缺少任务合同 artifacts 时必须阻断发布")


def test_official_proposal_publication_uses_student_filename_and_archives_candidate() -> None:
    with TemporaryDirectory(prefix="proposal_publication_") as temp_dir:
        student_dir = Path(temp_dir) / "腾德飞"
        student_dir.mkdir(parents=True)
        candidate = student_dir / "开题报告导师修订候选.docx"
        candidate.write_bytes(b"proposal")
        candidate_artifacts = artifact_directory_for_output(candidate)
        gate = {"delivery_status": "formal_eligible"}
        (candidate_artifacts / "delivery_gate_report.json").write_text(
            json.dumps(gate, ensure_ascii=False), encoding="utf-8"
        )
        with formal_publication_session():
            published, report = publish_official_proposal(
                candidate,
                delivery_gate_report=gate,
                student_id="2545001202073",
                student_name="腾德飞",
                major="行政管理",
                thesis_title="乡村振兴背景下高标准农田建后管护协同机制研究——以南宁市隆安县为例",
            )
        assert report["published"] is True
        assert published.name == "2545001202073_腾德飞_行政管理_乡村振兴背景下高标准农田建后管护协同机制研究——以南宁市隆安县为例（开题报告）.docx"
        assert published.read_bytes() == b"proposal"
        assert not candidate.exists()
        assert (student_dir / "_history" / candidate.name).exists()


if __name__ == "__main__":
    test_normalize_student_folder_name_keeps_readable_name()
    test_artifacts_are_grouped_under_hidden_artifacts_root()
    test_root_output_file_is_routed_to_student_folder()
    test_delivery_filename_keeps_full_title_and_document_kind()
    test_production_publication_keeps_one_visible_submission_word()
    test_guokai_production_publication_requires_task_contract_artifacts()
    test_official_proposal_publication_uses_student_filename_and_archives_candidate()
    print("test_output_organization: PASS")
