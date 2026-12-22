"""仅供 Codex 工作流调用的论文进度写入入口，用户无需运行此脚本。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.monitor_status import write_monitor_status


def _load_metadata(path: Path) -> dict:
    content = path.read_text(encoding="utf-8")
    payload = json.loads(content) if path.suffix.lower() == ".json" else yaml.safe_load(content)
    if not isinstance(payload, dict):
        raise ValueError("元数据必须是 JSON 或 YAML 对象。")
    student = dict(payload.get("student") or {})
    return {
        "student_name": payload.get("student_name") or student.get("name") or student.get("student_name"),
        "student_id": payload.get("student_id") or student.get("student_id") or student.get("id"),
        "major": payload.get("major") or student.get("major"),
        "thesis_title": payload.get("thesis_title") or dict(payload.get("thesis") or {}).get("title"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="写入论文本地进度监控状态。")
    parser.add_argument("--metadata-file", required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--status", required=True)
    parser.add_argument("--reason", action="append", default=[])
    parser.add_argument("--output-path")
    parser.add_argument("--submission-path")
    args = parser.parse_args()
    path = write_monitor_status(
        _load_metadata(Path(args.metadata_file).expanduser().resolve()),
        local_stage=args.stage,
        local_status=args.status,
        blocking_reasons=args.reason,
        output_path=args.output_path,
        submission_path=args.submission_path,
    )
    print(json.dumps({"success": True, "status_path": str(path), "local_status": args.status}, ensure_ascii=False))


if __name__ == "__main__":
    main()
