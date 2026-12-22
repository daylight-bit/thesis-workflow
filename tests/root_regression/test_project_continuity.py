"""项目级连续记忆回归。"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.project_continuity import (
    continuity_guidance,
    load_continuity_state,
    refresh_project_continuity,
    validate_continuity_state,
)


def test_continuity_state_round_trip_and_hash_guard() -> None:
    with TemporaryDirectory(prefix="continuity_state_") as temp_dir:
        root = Path(temp_dir)
        quality_dir = root / "private_state" / "quality_issues"
        quality_dir.mkdir(parents=True)
        (quality_dir / "quality_demo.json").write_text(
            json.dumps(
                {
                    "issue_id": "quality_demo",
                    "status": "已复现",
                    "impact_scope": "major",
                    "affected_file": "论文.docx",
                    "location": "第六章",
                    "root_cause": "后半章内容空泛",
                    "project_fix": {"paths": ["src/core/style_lint.py"]},
                    "regression": {"tests": ["test_style"]},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        state = refresh_project_continuity(
            repo_root=root,
            school_scope_key="guokai",
            major_scope_key="water_resources",
            document_type="thesis",
            task_id="task-1",
            memory_bucket="guokai__water_resources__thesis",
            memory_hits=["rule_a"],
            task_status="planning",
        )
        assert validate_continuity_state(state)["passed"] is True
        loaded = load_continuity_state(root)
        assert loaded["last_task"]["task_id"] == "task-1"
        assert continuity_guidance(loaded)["open_issue_ids"] == ["quality_demo"]
        tampered = dict(loaded)
        tampered["last_task"] = {"task_id": "tampered"}
        assert validate_continuity_state(tampered)["passed"] is False

