"""将明确绑定历史任务的专项脚本安全归档，不删除源代码。"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_legacy(path: Path) -> bool:
    if path.name.lower() == "archive_legacy_scripts.py":
        return False
    if "chaozhou" in path.name.lower() or "nursing" in path.name.lower():
        return True
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return "chaozhou" in text.lower() or "潮州智联" in text or "nursing_proposals_from_advisor" in text


def archive(project_root: str | Path) -> dict[str, object]:
    root = Path(project_root).expanduser().resolve()
    source_dir = root / "scripts"
    archive_dir = root / "archive" / "legacy_scripts" / datetime.now().strftime("%Y%m%d")
    archive_dir.mkdir(parents=True, exist_ok=True)
    moved: list[dict[str, object]] = []
    for source in sorted(source_dir.glob("*.py")):
        if not _is_legacy(source):
            continue
        relative = source.relative_to(root).as_posix()
        target = archive_dir / source.name
        if target.exists():
            raise FileExistsError(f"归档目标已存在，停止避免覆盖：{target}")
        digest = _sha256(source)
        shutil.move(str(source), str(target))
        moved.append(
            {
                "source": relative,
                "archived": target.relative_to(root).as_posix(),
                "sha256": digest,
                "size_bytes": target.stat().st_size,
            }
        )
    all_items: list[dict[str, object]] = []
    for archived in sorted(archive_dir.glob("*.py")):
        all_items.append(
            {
                "source": f"scripts/{archived.name}",
                "archived": archived.relative_to(root).as_posix(),
                "sha256": _sha256(archived),
                "size_bytes": archived.stat().st_size,
            }
        )
    manifest = {
        "schema_version": "1.0",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "purpose": "历史专项脚本归档，不进入默认论文流程",
        "items": all_items,
        "deletion": "本次未删除任何源文件；删除需另行确认。",
    }
    manifest_path = archive_dir / "ARCHIVE_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"archive_dir": str(archive_dir), "manifest": str(manifest_path), "count": len(moved), "items": moved}


def main() -> None:
    parser = argparse.ArgumentParser(description="归档历史专项脚本，不执行删除")
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    print(json.dumps(archive(args.root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
