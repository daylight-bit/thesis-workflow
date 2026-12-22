"""交付隔离与当前文件证据绑定回归。"""
import hashlib
import json
from types import SimpleNamespace

import pytest
from docx import Document
from src.core import template_contract as staging
from src.core.publication_evidence import (
    formal_publication_session, require_formal_session, require_publication_evidence,
)


def test_scope_resets_after_exception():
    with pytest.raises(ValueError):
        with formal_publication_session():
            require_formal_session()
            raise ValueError("构建失败")
    with pytest.raises(RuntimeError):
        require_formal_session()


def test_candidate_is_unique_and_not_in_delivery_root(tmp_path, monkeypatch):
    monkeypatch.setattr(staging, "get_project_paths",
                        lambda: SimpleNamespace(output_dir=tmp_path / "output"))
    a = staging.stage_output_path(tmp_path / "终稿.docx", "测试学生")
    b = staging.stage_output_path(tmp_path / "终稿.docx", "测试学生")
    assert a != b
    assert "blocked_drafts" in a.parts
    assert a.name == "candidate.docx"
    assert not list((tmp_path / "output" / "测试学生").glob("*.docx"))
    with pytest.raises(staging.TemplateContractError):
        staging.stage_output_path(tmp_path / "x.docx", "../另一个学生")


def test_pass_string_cannot_publish(tmp_path):
    with pytest.raises(staging.TemplateContractError):
        staging.publish_if_formal_eligible(
            tmp_path / "x.docx", tmp_path / "终稿.docx",
            result={"overall_result": "PASS"}, contract={})
    assert not (tmp_path / "终稿.docx").exists()


def _proposal_evidence(tmp_path):
    source = tmp_path / "candidate.docx"
    Document().save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    pdf = tmp_path / "wps.pdf"
    pdf.write_bytes(b"%PDF-test")
    lo_pdf = tmp_path / "libreoffice.pdf"
    lo_pdf.write_bytes(b"%PDF-lo-test")
    (tmp_path / "proposal_verification_report.json").write_text(
        json.dumps({"overall_result": "PASS", "source_sha256": digest}), encoding="utf-8")
    render = {"passed": True, "source_sha256": digest,
              "wps": {"success": True, "pdf_path": str(pdf),
                      "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()},
              "libreoffice": {"pdf_export_succeeded": True, "output_pdf_path": str(lo_pdf),
                              "pdf_sha256": hashlib.sha256(lo_pdf.read_bytes()).hexdigest()}}
    return source, render


@pytest.mark.parametrize("failure", ["missing_wps", "stale_hash", "failed", "missing_lo",
                                     "deleted_lo_pdf", "changed_wps_pdf", "changed_lo_pdf"])
def test_bad_render_evidence_blocks(tmp_path, failure):
    source, render = _proposal_evidence(tmp_path)
    if failure == "missing_wps":
        render["wps"]["success"] = False
    elif failure == "stale_hash":
        render["source_sha256"] = "old"
    elif failure == "failed":
        render["passed"] = False
    elif failure == "missing_lo":
        render["libreoffice"]["pdf_export_succeeded"] = False
    elif failure == "deleted_lo_pdf":
        (tmp_path / "libreoffice.pdf").unlink()
    elif failure == "changed_wps_pdf":
        (tmp_path / "wps.pdf").write_bytes(b"changed")
    else:
        (tmp_path / "libreoffice.pdf").write_bytes(b"changed")
    (tmp_path / "wps_render_validation.json").write_text(json.dumps(render), encoding="utf-8")
    with formal_publication_session(), pytest.raises(RuntimeError):
        require_publication_evidence(source, tmp_path, proposal=True)


def test_complete_evidence_and_current_hash_pass_unit_contract(tmp_path):
    # 本测试仅验证证据协议，合成 PDF 不能用作真实论文渲染证据。
    source, render = _proposal_evidence(tmp_path)
    (tmp_path / "wps_render_validation.json").write_text(json.dumps(render), encoding="utf-8")
    with formal_publication_session():
        result = require_publication_evidence(source, tmp_path, proposal=True)
    assert result["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()


def test_direct_service_is_rejected_before_reading_inputs():
    from src.core.final_build_service import build_final_document
    with pytest.raises(RuntimeError, match="formal_entry"):
        build_final_document(rule_pack_path="missing", content_path="missing",
                             metadata_path="missing", output_path="bad.docx")


def test_old_structure_report_cannot_release_current_docx(tmp_path):
    source, render = _proposal_evidence(tmp_path)
    (tmp_path / "wps_render_validation.json").write_text(json.dumps(render), encoding="utf-8")
    (tmp_path / "proposal_verification_report.json").write_text(
        json.dumps({"overall_result": "PASS", "source_sha256": "old"}), encoding="utf-8")
    with formal_publication_session(), pytest.raises(RuntimeError, match="不属于当前"):
        require_publication_evidence(source, tmp_path, proposal=True)


def test_missing_template_never_creates_blank_word(tmp_path, monkeypatch):
    from src.core import docx_builder
    monkeypatch.setattr(docx_builder, "resolve_template_path",
                        lambda _: tmp_path / "missing.docx")
    with pytest.raises(FileNotFoundError, match="禁止回退空白"):
        docx_builder.DocxBuilder.create_thesis_builder()


def test_demo_cannot_enter_formal_delivery(tmp_path):
    from src.core.formal_entry import build_formal_thesis, FormalEntryError
    meta = tmp_path / "metadata.json"
    meta.write_text(json.dumps({"student_name": "测试", "quality_profile": "demo"}), encoding="utf-8")
    with pytest.raises(FormalEntryError, match="demo"):
        build_formal_thesis(rule_pack_path="missing", content_path="missing",
                            metadata_path=meta, output_path=tmp_path / "output.docx")


def test_formal_entry_write_preflight_creates_directory_without_leaving_probe(tmp_path):
    from src.core.formal_entry import _preflight_write_access

    target = tmp_path / "student" / "paper.docx"
    _preflight_write_access(target)
    assert target.parent.is_dir()
    assert not list(target.parent.glob(".formal_entry_*.probe"))


def test_formal_entry_write_preflight_reports_directory_permission_error(tmp_path, monkeypatch):
    from pathlib import Path
    from src.core.formal_entry import FormalEntryError, _preflight_write_access

    blocked = tmp_path / "blocked"
    original_mkdir = Path.mkdir

    def deny_blocked_directory(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("access denied")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", deny_blocked_directory)
    with pytest.raises(FormalEntryError, match="目录不可写"):
        _preflight_write_access(blocked / "paper.docx")


def test_formal_entry_checks_artifacts_and_project_write_locations(tmp_path, monkeypatch):
    from pathlib import Path
    from src.core import formal_entry
    from src.core.project_paths import ProjectPaths

    project = ProjectPaths(
        repo_root=tmp_path, src_root=tmp_path / "src", config_dir=tmp_path / "config",
        templates_dir=tmp_path / "templates", docs_dir=tmp_path / "docs",
        output_dir=tmp_path / "output", data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs", workflow_states_dir=tmp_path / "workflow_states",
        prompts_dir=tmp_path / "prompts", user_content_dir=tmp_path / "content",
        user_references_dir=tmp_path / "references",
    )
    monkeypatch.setattr(formal_entry, "get_project_paths", lambda: project)
    monkeypatch.setattr(formal_entry, "private_state_root", lambda *_: tmp_path / "private_state")
    target = project.output_dir / "student" / "paper.docx"
    formal_entry._preflight_formal_write_locations(target)

    expected = (
        target.parent, target.parent / "_artifacts", project.output_dir,
        project.data_dir, project.logs_dir, project.workflow_states_dir,
        tmp_path / "private_state",
    )
    assert all(directory.is_dir() for directory in expected)
    assert not list(tmp_path.rglob(".formal_entry_*.probe"))


def test_formal_entry_blocks_unwritable_artifacts_before_build(tmp_path, monkeypatch):
    from pathlib import Path
    from src.core import formal_entry

    target = tmp_path / "output" / "student" / "paper.docx"
    blocked = target.parent / "_artifacts"
    original_mkdir = Path.mkdir

    def deny_artifacts(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("access denied")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", deny_artifacts)
    with pytest.raises(formal_entry.FormalEntryError, match="目录不可写.*_artifacts"):
        formal_entry._preflight_formal_write_locations(target)


def test_formal_entry_public_preflight_returns_evidence(tmp_path):
    from src.core.formal_entry import preflight_formal_write_locations

    target = tmp_path / "output" / "student" / "paper.docx"
    evidence = preflight_formal_write_locations(target)
    assert evidence["status"] == "ok"
    assert evidence["output_path"] == str(target.resolve())
