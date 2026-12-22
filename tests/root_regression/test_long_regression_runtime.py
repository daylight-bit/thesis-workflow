from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from docx import Document

import src.core.render_validator as render_validator
from src.tools.run_long_render_regressions import RegressionSuite, run_long_render_regressions
import src.utils.word_fields as word_fields


def _write_docx(path: Path, text: str = "测试文档") -> None:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))


def test_word_fields_timeout_returns_structured_result() -> None:
    original_run_office_worker = word_fields.run_office_worker
    original_snapshot = word_fields.snapshot_office_processes
    original_cleanup = word_fields.cleanup_new_office_processes
    try:
        word_fields.run_office_worker = lambda *args, **kwargs: {
            "timed_out": True,
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "payload": {},
        }
        word_fields.snapshot_office_processes = lambda: []
        word_fields.cleanup_new_office_processes = lambda _baseline: {
            "new_process_count": 0,
            "terminated_pids": [],
            "failed_pids": [],
            "clean": True,
        }
        with TemporaryDirectory(prefix="word_fields_timeout_") as temp_dir:
            docx_path = Path(temp_dir) / "sample.docx"
            _write_docx(docx_path)
            result = word_fields.best_effort_update_word_fields_result(docx_path)
            assert result.success is False
            assert result.timed_out_stage == "word_fields_update"
            assert result.phase_timings["word_fields_update_sec"] >= 0
            assert result.cleanup["clean"] is True
    finally:
        word_fields.run_office_worker = original_run_office_worker
        word_fields.snapshot_office_processes = original_snapshot
        word_fields.cleanup_new_office_processes = original_cleanup


def test_render_validation_timeout_marks_stage() -> None:
    original_detect = render_validator.detect_optional_features
    original_word_export = render_validator._export_pdf_via_word_com
    try:
        render_validator.detect_optional_features = lambda: SimpleNamespace(libreoffice=False, win32com=True)
        render_validator._export_pdf_via_word_com = lambda _docx, _outdir, timeout_sec: {
            "backend": "word_com",
            "pdf_path": "",
            "available": True,
            "success": False,
            "message": "Word COM 导出 PDF 超时。",
            "timed_out_stage": "render_validation_total",
            "phase_timings": {"word_com_export_sec": 1.23},
            "stdout": "",
            "stderr": "",
            "cleanup": {"clean": True},
        }
        with TemporaryDirectory(prefix="render_timeout_") as temp_dir:
            docx_path = Path(temp_dir) / "sample.docx"
            _write_docx(docx_path)
            result = render_validator.validate_blank_numbered_pages(docx_path)
            assert result.available is True
            assert result.passed is False
            assert result.timed_out_stage == "render_validation_total"
            assert result.render_backend == "word_com"
            assert result.phase_timings["word_com_export_sec"] == 1.23
    finally:
        render_validator.detect_optional_features = original_detect
        render_validator._export_pdf_via_word_com = original_word_export


def test_long_regression_runner_writes_summary_for_passed_suites() -> None:
    with TemporaryDirectory(prefix="long_regression_runner_pass_") as temp_dir:
        base_dir = Path(temp_dir)
        script_path = base_dir / "pass_suite.py"
        script_path.write_text("print('PASS')\n", encoding="utf-8")
        summary_path = base_dir / "summary.json"
        suites = [
            RegressionSuite("suite_a", str(script_path), 30),
            RegressionSuite("suite_b", str(script_path), 30),
        ]
        summary = run_long_render_regressions(
            suites=suites,
            summary_path=summary_path,
            log_dir=base_dir / "logs",
            overall_timeout_sec=120,
            warmup_enabled=False,
        )
        assert summary["full_render_regression_confirmed"] is True
        assert len(summary["suites"]) == 2
        assert all(item["status"] == "passed" for item in summary["suites"])
        saved_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        assert saved_summary["full_render_regression_confirmed"] is True


def test_long_regression_runner_marks_timeout_suite() -> None:
    with TemporaryDirectory(prefix="long_regression_runner_timeout_") as temp_dir:
        base_dir = Path(temp_dir)
        script_path = base_dir / "slow_suite.py"
        script_path.write_text("import time\nprint('START')\ntime.sleep(5)\n", encoding="utf-8")
        summary = run_long_render_regressions(
            suites=[RegressionSuite("slow_suite", str(script_path), 1)],
            summary_path=base_dir / "summary.json",
            log_dir=base_dir / "logs",
            overall_timeout_sec=30,
            warmup_enabled=False,
        )
        assert summary["full_render_regression_confirmed"] is False
        assert summary["suites"][0]["status"] == "timed_out"


if __name__ == "__main__":
    test_word_fields_timeout_returns_structured_result()
    test_render_validation_timeout_marks_stage()
    test_long_regression_runner_writes_summary_for_passed_suites()
    test_long_regression_runner_marks_timeout_suite()
    print("test_long_regression_runtime: PASS")

