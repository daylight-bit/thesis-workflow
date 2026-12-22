from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from pathlib import Path

from src.core import render_validator


def test_libreoffice_accepts_single_new_pdf_when_chinese_output_name_is_truncated(tmp_path, monkeypatch) -> None:
    source = tmp_path / ("2545001" + "200671_周敏丽_preflight.docx")
    source.write_bytes(b"placeholder")
    output = tmp_path / "output"
    output.mkdir()

    class Completed:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(*_args, **_kwargs):
        (output / ("2545001" + "200671__preflight.pdf")).write_bytes(b"%PDF-1.4")
        return Completed()

    monkeypatch.setattr(render_validator, "get_libreoffice_executable", lambda: "soffice")
    monkeypatch.setattr(render_validator, "get_libreoffice_user_installation_uri", lambda: "file:///profile")
    monkeypatch.setattr(render_validator.subprocess, "run", fake_run)
    monkeypatch.setattr(render_validator, "snapshot_office_processes", lambda: set())
    monkeypatch.setattr(render_validator, "cleanup_new_office_processes", lambda _before: {})

    result = render_validator._export_pdf_via_libreoffice(source, output)
    assert result["success"] is True
    assert result["pdf_path"].endswith("2545001" + "200671__preflight.pdf")


def test_outline_heading_at_page_bottom_is_not_treated_as_orphan_body_heading() -> None:
    page_metrics = [
        {"text": "四、论文框架\n一、绪论\n（二）研究现状", "lines": []},
        {"text": "（三）研究内容与方法\n二、调查设计", "lines": []},
    ]
    issue = {"type": "orphan_heading_at_page_bottom", "text": "一、绪论", "page_number": 1}
    assert render_validator._is_continuous_proposal_heading(issue, page_metrics) is True


def test_libreoffice_retries_with_unique_profile_after_transient_failure(tmp_path, monkeypatch) -> None:
    source = tmp_path / "source.docx"
    source.write_bytes(b"placeholder")
    output = tmp_path / "output"
    output.mkdir()
    calls = []

    class Failed:
        returncode = 1
        stdout = ""
        stderr = "profile locked"

    class Succeeded:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(command, **_kwargs):
        calls.append(command)
        if len(calls) == 1:
            return Failed()
        (output / "source.pdf").write_bytes(b"%PDF-1.4")
        return Succeeded()

    monkeypatch.setattr(render_validator, "get_libreoffice_executable", lambda: "soffice")
    monkeypatch.setattr(render_validator, "get_libreoffice_user_installation_uri", lambda: "file:///fixed")
    monkeypatch.setattr(render_validator.subprocess, "run", fake_run)
    monkeypatch.setattr(render_validator, "snapshot_office_processes", lambda: set())
    monkeypatch.setattr(render_validator, "cleanup_new_office_processes", lambda _before: {})

    result = render_validator._export_pdf_via_libreoffice(source, output)
    assert result["success"] is True
    assert len(calls) == 2
    assert calls[0][2] == "-env:UserInstallation=file:///fixed"
    assert ".libreoffice-profile-" in calls[1][2]
