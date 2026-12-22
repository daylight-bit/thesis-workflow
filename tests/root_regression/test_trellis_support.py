from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from contextlib import contextmanager
import os
from pathlib import Path
from typing import Iterator


@contextmanager
def isolated_trellis_env(base_dir: Path) -> Iterator[None]:
    base = Path(base_dir).resolve()
    env_map = {
        "THESIS_TRELLIS_ROOT": str(base / ".trellis"),
        "THESIS_TRELLIS_RULE_PACK_MIRROR_ROOT": str(base / "rule_packs_mirror"),
        "THESIS_TRELLIS_WORKFLOW_STATE_MIRROR_ROOT": str(base / "workflow_states_mirror"),
        "THESIS_TRELLIS_DEV_LOG_PATH": str(base / ".claude" / "dev-log.md"),
    }
    backup = {key: os.environ.get(key) for key in env_map}
    try:
        for key, value in env_map.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

