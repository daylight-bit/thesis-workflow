from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from typing import Any, Dict, Iterable, List, Sequence

from docx import Document

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.optional_features import detect_optional_features, get_libreoffice_executable
from src.core.render_validator import validate_blank_numbered_pages
from src.utils.office_runtime import cleanup_new_office_processes, snapshot_office_processes
from src.utils.word_fields import best_effort_update_word_fields_result


DEFAULT_OVERALL_TIMEOUT_SECONDS = 1800
HEARTBEAT_SECONDS = 30


@dataclass(frozen=True)
class RegressionSuite:
    suite_name: str
    script_path: str
    timeout_sec: int


DEFAULT_LONG_REGRESSION_SUITES: List[RegressionSuite] = [
    RegressionSuite("test_rebuild_artifacts.py", "test_rebuild_artifacts.py", 240),
    RegressionSuite("test_rule_pack_final_build.py", "test_rule_pack_final_build.py", 360),
    RegressionSuite("test_document_pipeline_contract.py", "test_document_pipeline_contract.py", 420),
    RegressionSuite("test_word_modifier_revision_behaviors.py", "test_word_modifier_revision_behaviors.py", 900),
]


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _timestamped_print(message: str) -> None:
    print(f"[{_now_iso()}] {message}", flush=True)


def _write_summary(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _detect_render_env() -> Dict[str, Any]:
    features = detect_optional_features()
    return {
        "libreoffice": bool(features.libreoffice),
        "win32com": bool(features.win32com),
        "soffice": str(get_libreoffice_executable() or ""),
    }


def _warmup_probe() -> Dict[str, Any]:
    with TemporaryDirectory(prefix="long_regression_probe_") as temp_dir:
        docx_path = Path(temp_dir) / "warmup.docx"
        doc = Document()
        doc.add_paragraph("长时回归 warm-up")
        doc.save(str(docx_path))

        word_fields_result = best_effort_update_word_fields_result(docx_path)
        render_validation_result = validate_blank_numbered_pages(docx_path)
        return {
            "word_fields": word_fields_result.to_payload(),
            "render_validation": render_validation_result.to_payload(),
        }


def _run_single_suite(
    suite: RegressionSuite,
    *,
    log_dir: Path,
    timeout_sec: int,
    timing_probe: Dict[str, Any],
    render_env: Dict[str, Any],
) -> Dict[str, Any]:
    script_path = Path(suite.script_path)
    if not script_path.is_absolute():
        script_path = (PROJECT_ROOT / script_path).resolve()
    stdout_log_path = log_dir / f"{suite.suite_name}.stdout.log"
    stderr_log_path = log_dir / f"{suite.suite_name}.stderr.log"
    started_at = _now_iso()
    suite_started_at = time.perf_counter()
    baseline_processes = snapshot_office_processes()
    _timestamped_print(f"开始执行 {suite.suite_name}，预算 {timeout_sec}s")

    try:
        with stdout_log_path.open("w", encoding="utf-8", errors="ignore") as stdout_file, stderr_log_path.open(
            "w", encoding="utf-8", errors="ignore"
        ) as stderr_file:
            process = subprocess.Popen(
                [sys.executable, str(script_path)],
                cwd=str(PROJECT_ROOT),
                stdout=stdout_file,
                stderr=stderr_file,
            )
            last_heartbeat_at = time.perf_counter()
            status = "passed"
            exit_code: int | None = None
            while True:
                exit_code = process.poll()
                if exit_code is not None:
                    status = "passed" if exit_code == 0 else "failed"
                    break
                elapsed_sec = time.perf_counter() - suite_started_at
                if elapsed_sec >= timeout_sec:
                    status = "timed_out"
                    process.kill()
                    try:
                        process.wait(timeout=15)
                    except Exception:
                        pass
                    exit_code = None
                    break
                if time.perf_counter() - last_heartbeat_at >= HEARTBEAT_SECONDS:
                    _timestamped_print(f"{suite.suite_name} 仍在执行中，已耗时 {int(elapsed_sec)}s")
                    last_heartbeat_at = time.perf_counter()
                time.sleep(1)
    except Exception as exc:
        cleanup = cleanup_new_office_processes(baseline_processes)
        elapsed_sec = round(time.perf_counter() - suite_started_at, 3)
        _timestamped_print(f"{suite.suite_name} 启动失败：{type(exc).__name__}: {exc}")
        return {
            "suite_name": suite.suite_name,
            "status": "crashed",
            "start_time": started_at,
            "end_time": _now_iso(),
            "elapsed_sec": elapsed_sec,
            "exit_code": None,
            "stdout_log_path": str(stdout_log_path.resolve()),
            "stderr_log_path": str(stderr_log_path.resolve()),
            "timing_probe": dict(timing_probe or {}),
            "render_env": dict(render_env or {}),
            "timeout_sec": timeout_sec,
            "office_cleanup": cleanup,
            "error": f"{type(exc).__name__}: {exc}",
        }

    cleanup = cleanup_new_office_processes(baseline_processes)
    elapsed_sec = round(time.perf_counter() - suite_started_at, 3)
    _timestamped_print(f"{suite.suite_name} 执行结束，状态 {status}，耗时 {elapsed_sec}s")
    return {
        "suite_name": suite.suite_name,
        "status": status,
        "start_time": started_at,
        "end_time": _now_iso(),
        "elapsed_sec": elapsed_sec,
        "exit_code": exit_code,
        "stdout_log_path": str(stdout_log_path.resolve()),
        "stderr_log_path": str(stderr_log_path.resolve()),
        "timing_probe": dict(timing_probe or {}),
        "render_env": dict(render_env or {}),
        "timeout_sec": timeout_sec,
        "office_cleanup": cleanup,
    }


def run_long_render_regressions(
    *,
    suites: Sequence[RegressionSuite] | None = None,
    summary_path: str | Path | None = None,
    log_dir: str | Path | None = None,
    overall_timeout_sec: int = DEFAULT_OVERALL_TIMEOUT_SECONDS,
    warmup_enabled: bool = True,
) -> Dict[str, Any]:
    selected_suites = list(suites or DEFAULT_LONG_REGRESSION_SUITES)
    resolved_summary_path = Path(summary_path or (PROJECT_ROOT / "workflow_states" / "long_regression_summary.json")).resolve()
    resolved_log_dir = Path(log_dir or (PROJECT_ROOT / "workflow_states" / "long_regression_logs")).resolve()
    resolved_log_dir.mkdir(parents=True, exist_ok=True)

    run_started_at = time.perf_counter()
    started_at = _now_iso()
    render_env = _detect_render_env()
    timing_probe = _warmup_probe() if warmup_enabled else {}
    results: List[Dict[str, Any]] = []

    summary: Dict[str, Any] = {
        "started_at": started_at,
        "finished_at": "",
        "elapsed_sec": 0.0,
        "overall_timeout_sec": overall_timeout_sec,
        "render_env": render_env,
        "timing_probe": timing_probe,
        "suites": results,
        "full_render_regression_confirmed": False,
        "overall_status": "running",
    }
    _write_summary(resolved_summary_path, summary)

    for suite in selected_suites:
        elapsed_so_far = time.perf_counter() - run_started_at
        remaining_budget = max(0, overall_timeout_sec - int(elapsed_so_far))
        if remaining_budget <= 0:
            result = {
                "suite_name": suite.suite_name,
                "status": "timed_out",
                "start_time": "",
                "end_time": _now_iso(),
                "elapsed_sec": 0.0,
                "exit_code": None,
                "stdout_log_path": "",
                "stderr_log_path": "",
                "timing_probe": dict(timing_probe or {}),
                "render_env": dict(render_env or {}),
                "timeout_sec": suite.timeout_sec,
                "office_cleanup": {},
                "error": "整体预算已耗尽，未启动该套件。",
            }
            results.append(result)
            summary["overall_status"] = "timed_out"
            _write_summary(resolved_summary_path, summary)
            continue

        suite_budget = min(int(suite.timeout_sec), remaining_budget)
        result = _run_single_suite(
            suite,
            log_dir=resolved_log_dir,
            timeout_sec=suite_budget,
            timing_probe=timing_probe,
            render_env=render_env,
        )
        results.append(result)
        summary["elapsed_sec"] = round(time.perf_counter() - run_started_at, 3)
        summary["overall_status"] = "running"
        _write_summary(resolved_summary_path, summary)

    all_passed = bool(results) and all(str(item.get("status", "")) == "passed" for item in results)
    summary["finished_at"] = _now_iso()
    summary["elapsed_sec"] = round(time.perf_counter() - run_started_at, 3)
    summary["full_render_regression_confirmed"] = all_passed
    summary["overall_status"] = "passed" if all_passed else "failed"
    _write_summary(resolved_summary_path, summary)
    return summary


def _resolve_selected_suites(names: Iterable[str] | None) -> List[RegressionSuite]:
    selected = [str(item or "").strip() for item in (names or []) if str(item or "").strip()]
    if not selected:
        return list(DEFAULT_LONG_REGRESSION_SUITES)
    suite_map = {item.suite_name: item for item in DEFAULT_LONG_REGRESSION_SUITES}
    missing = [item for item in selected if item not in suite_map]
    if missing:
        raise ValueError("未识别的长测套件：" + "、".join(missing))
    return [suite_map[item] for item in selected]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="串行执行国开长时集成回归并输出结构化 summary")
    parser.add_argument("--summary-path", default="", help="summary JSON 输出路径")
    parser.add_argument("--log-dir", default="", help="stdout/stderr 日志目录")
    parser.add_argument("--overall-timeout-sec", type=int, default=DEFAULT_OVERALL_TIMEOUT_SECONDS)
    parser.add_argument("--suite", action="append", default=[], help="仅执行指定套件，可重复传入")
    parser.add_argument("--skip-warmup", action="store_true", help="跳过 warm-up 探针")
    args = parser.parse_args(list(argv or []))

    suites = _resolve_selected_suites(args.suite)
    summary = run_long_render_regressions(
        suites=suites,
        summary_path=args.summary_path or None,
        log_dir=args.log_dir or None,
        overall_timeout_sec=int(args.overall_timeout_sec or DEFAULT_OVERALL_TIMEOUT_SECONDS),
        warmup_enabled=not bool(args.skip_warmup),
    )
    return 0 if bool(summary.get("full_render_regression_confirmed", False)) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
