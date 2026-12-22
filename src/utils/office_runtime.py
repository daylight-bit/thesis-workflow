from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence


OFFICE_PROCESS_IMAGE_NAMES = ("WINWORD.EXE", "soffice.exe", "soffice.bin")


def snapshot_office_processes(
    image_names: Sequence[str] = OFFICE_PROCESS_IMAGE_NAMES,
) -> List[Dict[str, Any]]:
    """读取当前 Office 相关进程快照，仅返回后续清理需要的最小字段。"""
    normalized = {str(name or "").strip().lower() for name in image_names if str(name or "").strip()}
    if not normalized:
        return []

    try:
        completed = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=15,
        )
    except Exception:
        return []

    if completed.returncode != 0:
        return []

    records: List[Dict[str, Any]] = []
    reader = csv.reader((line for line in completed.stdout.splitlines() if line.strip()))
    for row in reader:
        if len(row) < 2:
            continue
        image_name = str(row[0] or "").strip()
        if image_name.lower() not in normalized:
            continue
        pid_text = str(row[1] or "").replace(",", "").strip()
        try:
            pid = int(pid_text)
        except Exception:
            continue
        records.append({"image_name": image_name, "pid": pid})
    return records


def cleanup_new_office_processes(
    before_snapshot: Sequence[Mapping[str, Any]],
    *,
    image_names: Sequence[str] = OFFICE_PROCESS_IMAGE_NAMES,
) -> Dict[str, Any]:
    """比较前后快照，尽量清理本次阶段新出现的 Office 进程。"""
    before_pids = {
        int(item.get("pid"))
        for item in before_snapshot or []
        if str(item.get("pid", "")).strip().isdigit()
    }
    after_snapshot = snapshot_office_processes(image_names=image_names)
    new_processes = [
        {"image_name": str(item.get("image_name", "") or ""), "pid": int(item.get("pid"))}
        for item in after_snapshot
        if int(item.get("pid")) not in before_pids
    ]
    terminated: List[int] = []
    failed: List[int] = []
    for process in new_processes:
        pid = int(process["pid"])
        try:
            completed = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                check=False,
                timeout=15,
            )
        except Exception:
            failed.append(pid)
            continue
        if completed.returncode == 0:
            terminated.append(pid)
        else:
            failed.append(pid)
    return {
        "before_count": len(list(before_snapshot or [])),
        "after_count": len(after_snapshot),
        "new_process_count": len(new_processes),
        "new_processes": new_processes,
        "terminated_pids": terminated,
        "failed_pids": failed,
        "clean": not new_processes or len(failed) == 0,
    }


def run_office_worker(
    action: str,
    *,
    args: Sequence[str] | None = None,
    timeout_sec: int,
) -> Dict[str, Any]:
    """以独立 Python 子进程执行 Office 相关动作，避免主进程直接被 COM 卡死。"""
    worker_path = Path(__file__).with_name("office_subprocess_worker.py")
    command = [sys.executable, str(worker_path), str(action or "").strip(), *(str(item) for item in (args or []))]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=int(timeout_sec),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "timed_out": True,
            "returncode": None,
            "stdout": str(exc.stdout or ""),
            "stderr": str(exc.stderr or ""),
            "payload": {},
            "command": command,
        }
    payload: Dict[str, Any] = {}
    stdout_text = str(completed.stdout or "").strip()
    if stdout_text:
        try:
            payload = json.loads(stdout_text)
        except Exception:
            payload = {}
    return {
        "timed_out": False,
        "returncode": completed.returncode,
        "stdout": str(completed.stdout or ""),
        "stderr": str(completed.stderr or ""),
        "payload": payload,
        "command": command,
    }
