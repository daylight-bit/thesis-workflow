from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import time
from typing import Any, Dict

from .office_runtime import cleanup_new_office_processes, run_office_worker, snapshot_office_processes


WORD_FIELDS_TIMEOUT_SECONDS = 120


@dataclass
class WordFieldUpdateResult:
    available: bool
    success: bool
    backend: str
    message: str
    elapsed_sec: float
    timed_out_stage: str = ""
    phase_timings: Dict[str, float] = field(default_factory=dict)
    cleanup: Dict[str, Any] = field(default_factory=dict)
    returncode: int | None = None

    def to_payload(self) -> Dict[str, Any]:
        return {
            "available": self.available,
            "success": self.success,
            "backend": self.backend,
            "message": self.message,
            "elapsed_sec": self.elapsed_sec,
            "timed_out_stage": self.timed_out_stage,
            "phase_timings": dict(self.phase_timings or {}),
            "cleanup": dict(self.cleanup or {}),
            "returncode": self.returncode,
        }


def best_effort_update_word_fields_result(docx_path: str | Path) -> WordFieldUpdateResult:
    """
    在独立子进程里尝试使用 Word COM 更新目录、页码和其他域。
    失败或超时时返回结构化结果，由调用方自行决定是否拦截。
    """
    path = Path(docx_path).expanduser().resolve()
    if not path.exists():
        return WordFieldUpdateResult(
            available=False,
            success=False,
            backend="word_com",
            message=f"目标文档不存在：{path}",
            elapsed_sec=0.0,
            phase_timings={"word_fields_update_sec": 0.0},
        )

    baseline_processes = snapshot_office_processes()
    started_at = time.perf_counter()
    worker_result = run_office_worker(
        "update_word_fields",
        args=[str(path)],
        timeout_sec=WORD_FIELDS_TIMEOUT_SECONDS,
    )
    cleanup = cleanup_new_office_processes(baseline_processes)
    elapsed_sec = round(time.perf_counter() - started_at, 3)

    if worker_result.get("timed_out", False):
        return WordFieldUpdateResult(
            available=True,
            success=False,
            backend="word_com",
            message="Word 字段更新超时，已中断子进程并执行残留进程检查。",
            elapsed_sec=elapsed_sec,
            timed_out_stage="word_fields_update",
            phase_timings={"word_fields_update_sec": elapsed_sec},
            cleanup=cleanup,
            returncode=None,
        )

    payload = dict(worker_result.get("payload", {}) or {})
    message = str(payload.get("message", "") or "").strip() or "Word 字段更新未返回可用消息。"
    return WordFieldUpdateResult(
        available=bool(payload.get("available", False)),
        success=bool(payload.get("success", False)),
        backend=str(payload.get("backend", "word_com") or "word_com"),
        message=message,
        elapsed_sec=elapsed_sec,
        timed_out_stage=str(payload.get("timed_out_stage", "") or ""),
        phase_timings={"word_fields_update_sec": elapsed_sec},
        cleanup=cleanup,
        returncode=worker_result.get("returncode"),
    )


def best_effort_update_word_fields(docx_path: str | Path) -> bool:
    """
    兼容旧接口，仅返回字段更新是否成功。
    """
    return best_effort_update_word_fields_result(docx_path).success
